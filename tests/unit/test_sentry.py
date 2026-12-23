"""What reports to Sentry (server/sentry.py) leave out. The tests go through the real SDK, with the
reports kept here instead of sent. test_application.py tests which environments report."""
import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import flask
import pytest
import requests
import sentry_sdk
from flask import request
from sentry_sdk.transport import Transport

from server import sentry
from server.sentry import init_sentry
from server.services.email import smtp


# In two parts, as reports quote the source lines around an error.
SID = "303" + "1234567"


class Reports(Transport):
    def __init__(self, options=None):
        super().__init__(options)
        self.sent = []
        self.headers = []

    def capture_envelope(self, envelope):
        self.headers.append(envelope.headers)
        self.sent += [(item.type, item.payload.json) for item in envelope.items
                      if item.type in ("event", "transaction")]

    def of(self, kind):
        return [report for type_, report in self.sent if type_ == kind]


@pytest.fixture()
def reports(monkeypatch):
    transport = Reports()
    real_init = sentry_sdk.init
    monkeypatch.setattr(sentry_sdk, "init", lambda **options: real_init(**options, transport=transport))
    monkeypatch.setenv("SENTRY_DSN", "https://key@o1.ingest.sentry.io/1")
    monkeypatch.setattr(sentry, "TRACE_RATE", 1.0)
    yield transport
    sentry_sdk.get_client().close()
    sentry_sdk.get_global_scope().set_client(None)


@pytest.fixture()
def app(reports):
    app = flask.Flask(__name__)
    app.config["FLASK_ENV"] = "production"
    init_sentry(app)

    @app.route("/ok", methods=["GET", "POST"])
    def ok():
        return "ok"

    @app.route("/crash", methods=["GET", "POST"])
    def crash():
        access_token = "TOKEN" + "123"
        app.logger.warning("%s signed in", "oski" + "@berkeley.edu")
        raise ValueError(f"no such student: {request.values['email']}", len(access_token))

    return app


def test_a_crash_is_reported_without_what_was_submitted(app, reports, caplog):
    response = app.test_client().post(
        "/crash?code=CODE123", data={"email": "oski@berkeley.edu", "sid": "3031234567"},
        headers={"Referer": "https://localhost/authorized/?code=CODE123", "Forwarded": "for=192.0.2.1"})
    assert response.status_code == 500
    [error] = reports.of("event")
    [exception] = error["exception"]["values"]
    assert exception["type"] == "ValueError"
    assert not exception.get("value")
    assert exception["stacktrace"]["frames"][-1]["function"] == "crash"
    assert error["request"] == {"method": "POST", "url": "http://localhost/crash"}
    assert f"to Sentry, as event {error['event_id']}" in caplog.text
    [trace] = reports.of("transaction")
    assert trace["request"] == error["request"]
    for report in (error, trace):
        assert not (report.get("breadcrumbs") or {}).get("values")
    for secret in ("TOKEN123", "CODE123", "oski@berkeley.edu", "3031234567", "192.0.2.1"):
        assert secret not in json.dumps(reports.sent)


def test_a_traced_request_leaves_out_what_was_submitted(app, reports):
    app.test_client().post("/ok?code=CODE123", json={"email": "oski@berkeley.edu"})
    assert reports.of("event") == []
    [trace] = reports.of("transaction")
    assert "CODE123" not in json.dumps(trace)
    assert "oski@berkeley.edu" not in json.dumps(trace)


def test_a_logged_error_is_reported_by_where_it_was_logged(app, reports):
    def send_email():
        app.logger.error("Couldn't email " + "oski" + "@berkeley.edu", extra={"sid": SID})

    with app.test_request_context():
        send_email()
    [error] = reports.of("event")
    assert error["logentry"] == {"message": "Error logged by send_email in test_sentry.py"}
    assert "oski@berkeley.edu" not in json.dumps(error)
    assert SID not in json.dumps(error)


def test_a_logged_exception_is_reported_without_the_log_message(app, reports):
    # Flask-Session, for one, logs database errors with their text in the message.
    with app.test_request_context():
        try:
            raise ValueError("TOKEN" + "123")
        except ValueError as error:
            app.logger.exception(f"Couldn't save ({error})")
    [error] = reports.of("event")
    assert error["exception"]["values"][0]["type"] == "ValueError"
    assert "logentry" not in error
    assert "TOKEN123" not in json.dumps(error)


def test_requests_to_other_services_are_not_recorded(app, reports):
    received = []

    class Service(BaseHTTPRequestHandler):
        def do_GET(self):
            received.append(dict(self.headers))
            self.send_response(204)
            self.end_headers()

        def log_message(self, *args):
            pass

    with HTTPServer(("127.0.0.1", 0), Service) as service:
        thread = threading.Thread(target=service.handle_request)
        thread.start()

        @app.route("/photo")
        def photo():
            requests.get(f"http://127.0.0.1:{service.server_port}/photo/" + SID, timeout=5)
            raise ValueError("bad photo")

        app.test_client().get("/photo")
        thread.join()
    assert len(reports.of("event")) == len(reports.of("transaction")) == 1
    assert SID not in json.dumps(reports.sent)
    [headers] = received
    assert not {"sentry-trace", "baggage"} & {name.lower() for name in headers}


def test_requests_cannot_ask_to_be_traced(app, reports, monkeypatch):
    # The SDK follows both headers, given our organization's ID (the DSN's "o1").
    monkeypatch.setattr(sentry, "TRACE_RATE", 0.2)
    monkeypatch.setattr(sentry.random, "random", lambda: 0.5)
    app.test_client().get("/ok", headers={
        "sentry-trace": "a" * 32 + "-" + "b" * 16 + "-1",
        "baggage": "sentry-org_id=1,sentry-sample_rand=0.000001,sentry-trace_id=" + "a" * 32})
    assert reports.sent == []


@pytest.mark.parametrize("path", ["/health/", "/health/db"])
def test_health_checks_are_not_traced(app, reports, path):
    app.test_client().get(path)
    assert reports.sent == []


def test_only_errors_wait_for_their_report_to_be_sent(app, monkeypatch):
    flushes = []
    monkeypatch.setattr(sentry_sdk, "flush", lambda **options: flushes.append(options))
    client = app.test_client()
    client.get("/ok")
    assert flushes == []
    client.get("/crash?email=oski@berkeley.edu")
    assert flushes == [{"timeout": 2}]


def test_one_request_at_a_time_waits_for_reports(app, monkeypatch):
    flushes = []
    monkeypatch.setattr(sentry_sdk, "flush", lambda **options: flushes.append(options))
    with sentry.sending:
        assert app.test_client().get("/crash?email=oski@berkeley.edu").status_code == 500
    assert flushes == []


def test_the_database_is_released_before_waiting_for_reports(app, monkeypatch):
    events = []
    monkeypatch.setattr(sentry_sdk, "flush", lambda **options: events.append("wait"))
    # As Flask-SQLAlchemy does, when the app calls init_app after init_sentry.
    app.teardown_appcontext(lambda error: events.append("release"))
    app.test_client().get("/crash?email=oski@berkeley.edu")
    assert events == ["release", "wait"]


def test_traces_say_how_many_requests_are_traced(app, reports, monkeypatch):
    monkeypatch.setattr(sentry, "TRACE_RATE", 0.2)
    monkeypatch.setattr(sentry.random, "random", lambda: 0.1)
    app.test_client().get("/ok")
    [headers] = reports.headers
    assert headers["trace"]["sample_rate"] == "0.2"


def test_email_failures_are_reported_apart(app, reports, monkeypatch):
    # Sentry groups reports by their type and traceback, which each failure needs to have.
    class BrokenServer:
        def quit(self):
            raise ConnectionError

    def fail(**options):
        raise ValueError

    config = smtp.SMTPConfig("127.0.0.1", 1, "user", "password", "seating@example.edu")
    message = smtp.construct_email(from_addr="a@example.edu", to_addr="b@example.edu", subject="s", body="b")
    with app.test_request_context():
        monkeypatch.setattr(smtp, "SMTP", lambda *args: fail())
        assert smtp.construct_smtp_server(config) is None
        monkeypatch.setattr(smtp, "construct_smtp_server", lambda config: BrokenServer())
        monkeypatch.setattr(smtp, "send_email_batch", fail)
        assert smtp.send_emails(smtp=config, messages=[message])[1][0][0] is message
    failures = [error["exception"]["values"][-1] for error in reports.of("event")]
    assert [(failure["type"], failure["stacktrace"]["frames"][-1]["function"]) for failure in failures] == [
        ("ValueError", "fail"), ("ValueError", "fail"), ("ConnectionError", "quit")]
