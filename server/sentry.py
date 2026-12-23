"""Error reports and performance traces, sent to Sentry, as in sections and oh.

Only staging, PR previews and production report, and only with SENTRY_DSN set:
development and the tests never do.

Errors the app handles are reported too, if it logs them (logger.error or
logger.exception).

Reports must not hold access tokens, session IDs or students' details. An error's
message, or a log message, can quote any of them, so reports have only what is
listed here: an error's type and traceback, or where an error without one was
logged, and the request's method and address. The rest is in the logs, next to a
line with the report's ID.
"""

import logging
import os
import random
import threading

import flask

from server.typings.enum import AppEnvironment

REPORTING_ENVIRONMENTS = (AppEnvironment.STAGING.value, AppEnvironment.PRODUCTION.value)
# The share of requests traced for performance.
TRACE_RATE = 0.2

logger = logging.getLogger(__name__)
# Held by the request that is waiting for error reports to be sent.
sending = threading.Lock()


def clean_request(event, hint=None):
    """Only the method and the address without its query string: Canvas's sign-in
    codes come back in the query string, and headers can repeat it."""
    sent = event.get("request") or {}
    event["request"] = {name: sent[name] for name in ("method", "url") if name in sent}
    return event


def clean_trace(event, hint=None):
    """clean_request, and the share of requests traced, for Sentry to scale its
    totals by: it takes should_trace's yes or no for a rate of 100%."""
    trace = event.get("contexts", {}).get("trace", {})
    if "dynamic_sampling_context" in trace:
        trace["dynamic_sampling_context"]["sample_rate"] = str(TRACE_RATE)
    return clean_request(event)


def clean_error(event, hint=None):
    """An error's type and traceback, without its message, or where it was logged
    if it has none. Called while the error is being reported, during the request."""
    for exception in (event.get("exception") or {}).get("values") or []:
        exception["value"] = None
    event.pop("logentry", None)
    record = (hint or {}).get("log_record")
    if record and not event.get("exception"):
        event["logentry"] = {"message": f"Error logged by {record.funcName} in {record.filename}"}
    # Values passed to the logger.
    event.pop("extra", None)
    if flask.has_request_context():
        flask.g.sentry_error_reported = True
    logger.warning("Reported the error logged next to this to Sentry, as event %s", event["event_id"])
    return clean_request(event)


def send_errors_before_answering(error=None):
    """Sentry sends from a background thread, which Cloud Run gives almost no CPU
    once the response is sent, so wait for an error's report to go. Traces
    aren't worth the wait: some may be lost."""
    if not flask.g.pop("sentry_error_reported", False):
        return
    # One request at a time: the SDK has them wait in turn, so if Sentry is slow
    # while many requests fail, they'd hold up every thread.
    if sending.acquire(blocking=False):
        import sentry_sdk

        try:
            sentry_sdk.flush(timeout=2)
        finally:
            sending.release()


def should_trace(context):
    """Whether to trace a request. Decided here rather than by giving Sentry the
    rate, which lets a request's own headers decide."""
    path = context.get("wsgi_environ", {}).get("PATH_INFO", "")
    return not path.startswith("/health") and random.random() < TRACE_RATE


def init_sentry(app: flask.Flask):
    environment = app.config.get("FLASK_ENV")
    dsn = os.getenv("SENTRY_DSN")
    if environment not in REPORTING_ENVIRONMENTS or not dsn:
        return

    import sentry_sdk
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
        traces_sampler=should_trace,
        profiles_sample_rate=1.0,
        # Don't join traces started outside our Sentry organization, or send ours
        # to other services.
        strict_trace_continuation=True,
        trace_propagation_targets=[],
        # Variables can hold Canvas access tokens, and forms students' details.
        include_local_variables=False,
        max_request_body_size="never",
        before_send=clean_error,
        before_send_transaction=clean_trace,
        # What led up to an error: log lines, which can name people, and SQL.
        max_breadcrumbs=0,
        # Records the address of each request to another service,
        # which for a Cal 1 Card photo has the student's ID number.
        disabled_integrations=[StdlibIntegration],
    )
    # Teardown functions run last to first, so with this called before the
    # database is set up, the wait comes after a failed request's transaction and
    # locks are released.
    app.teardown_appcontext(send_errors_before_answering)
