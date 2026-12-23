"""Error reports and performance traces, sent to Sentry, as in sections and oh.

Only staging, PR previews and production report, and only with SENTRY_DSN set:
development and the tests never do.

Errors the app handles are reported too, if it logs them (logger.error or
logger.exception).

Reports must not hold access tokens, session IDs or students' details, which
Sentry's own filter mostly misses. So they leave out variables, forms, query
strings, log lines and the addresses of requests to other services, and error
messages are redacted. The database's errors leave out the statement's values
because of hide_parameters, in config.py.
"""

import os
import re

import flask

from server.typings.enum import AppEnvironment

REPORTING_ENVIRONMENTS = (AppEnvironment.STAGING.value, AppEnvironment.PRODUCTION.value)
# The share of requests traced for performance.
TRACE_RATE = 0.2

# An email address, wherever it's written.
EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
# The row or key a Postgres error quotes, as psycopg2 ("DETAIL: ...", up to
# SQLAlchemy's "[SQL: ...]") and pg8000 (a dict's "D") write it.
PSYCOPG2_DETAIL = re.compile(r"DETAIL:.*?(?=\n\[SQL:|\Z)", re.DOTALL)
PG8000_DETAIL = re.compile(r"""'D': (?:'(?:[^'\\]|\\.)*'|"(?:[^"\\]|\\.)*")""", re.DOTALL)


def redact(text):
    """``text`` without email addresses or the values in a Postgres error."""
    if not isinstance(text, str):
        return text
    text = PSYCOPG2_DETAIL.sub("DETAIL: [Filtered]", text)
    text = PG8000_DETAIL.sub("'D': '[Filtered]'", text)
    return EMAIL.sub("[email]", text)


def without_query_string(event, hint=None):
    """Canvas's sign-in codes come back in the query string."""
    event.get("request", {}).pop("query_string", None)
    return event


def clean_error(event, hint=None):
    """What an error report leaves out. Called while the error is being reported,
    during the request."""
    for exception in (event.get("exception") or {}).get("values") or []:
        exception["value"] = redact(exception.get("value"))
    log = event.get("logentry")
    if log:
        for name in ("message", "formatted"):
            if name in log:
                log[name] = redact(log[name])
        # Already in "formatted".
        log.pop("params", None)
    if flask.has_request_context():
        flask.g.sentry_error_reported = True
    return without_query_string(event)


def send_errors_before_answering(error=None):
    """Sentry sends from a background thread, which Cloud Run gives almost no CPU
    once the response is sent, so wait for an error's report to go. Traces
    aren't worth the wait: some may be lost."""
    if flask.g.pop("sentry_error_reported", False):
        import sentry_sdk

        sentry_sdk.flush(timeout=2)


def trace_rate(context):
    """How often to trace a request. As a function rather than
    traces_sample_rate, which lets a request's own headers decide."""
    path = context.get("wsgi_environ", {}).get("PATH_INFO", "")
    return 0 if path == "/health" else TRACE_RATE


def init_sentry(app: flask.Flask):
    environment = app.config.get("FLASK_ENV")
    dsn = os.getenv("SENTRY_DSN")
    if environment not in REPORTING_ENVIRONMENTS or not dsn:
        return

    import sentry_sdk
    from sentry_sdk.integrations.logging import LoggingIntegration
    from sentry_sdk.integrations.stdlib import StdlibIntegration

    # Staging and PR previews both run as staging, so previews report as "preview"
    # to keep them apart from staging itself in Sentry.
    if os.getenv("PREVIEW_PR"):
        environment = "preview"
    sentry_sdk.init(
        # Names the Sentry project to report to.
        dsn=dsn,
        environment=environment,
        # Production sets SENTRY_RELEASE to the release tag and previews to the
        # PR's commit, so an error can be traced to the deploy that brought it.
        # Otherwise Cloud Run's revision name (K_REVISION) still tells deploys apart.
        release=os.getenv("SENTRY_RELEASE") or os.getenv("K_REVISION"),
        # Every error is reported; only performance data is sampled, as tracing
        # and profiling cost some latency and memory. Each traced request is profiled.
        traces_sampler=trace_rate,
        profiles_sample_rate=1.0,
        # Don't join traces started outside our Sentry organization, or send ours
        # to other services.
        strict_trace_continuation=True,
        trace_propagation_targets=[],
        # Variables can hold Canvas access tokens, and forms students' details.
        include_local_variables=False,
        max_request_body_size="never",
        before_send=clean_error,
        before_send_transaction=without_query_string,
        # Without the log lines before an error, as some name people.
        integrations=[LoggingIntegration(level=None)],
        # Records the address of each request to another service,
        # which for a Cal 1 Card photo has the student's ID number.
        disabled_integrations=[StdlibIntegration],
    )
    app.teardown_request(send_errors_before_answering)
