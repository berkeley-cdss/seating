"""
Refuses requests while the database's schema doesn't match the code's migrations, with a
message saying why, instead of failing on the first query that uses a missing column.

The usual cause is a PR preview whose PR adds a migration: previews share the staging
database and never run migrations (see the Dockerfile), so the migration only reaches that
database once the PR is merged and staging deploys.
"""
import os
import time

from alembic.migration import MigrationContext
from alembic.script import ScriptDirectory
from flask import Response, current_app

from server.application import add_security_headers
from server.models import db

# How long to trust a result, so most requests don't query the database for it.
CACHE_SECONDS = 60
# How long to wait after the check itself fails (say the database is unreachable) before trying again.
RETRY_SECONDS = 10


def schema_problem(migrations_dir):
    """Why requests should be refused because the database doesn't match the code's migrations,
    or None if they can be served."""
    script = ScriptDirectory(migrations_dir)
    code_heads = set(script.get_heads())
    with db.engine.connect() as connection:
        db_heads = set(MigrationContext.configure(connection).get_current_heads())
    if db_heads == code_heads:
        return None

    known = {revision.revision for revision in script.walk_revisions()}
    pr = os.getenv('PREVIEW_PR')
    db_names = ', '.join(sorted(db_heads)) or 'none'
    code_names = ', '.join(sorted(code_heads))
    if db_heads - known:
        # The database has a migration this code doesn't know about.
        if pr:
            return (f'This is a preview of PR #{pr}, whose branch is older than the staging database '
                    f'(at migration {db_names}). Merge main into the PR\'s branch to update the preview.')
        # Outside previews this is the old version still serving while a deploy's new version
        # migrates (RUN_MIGRATIONS), after a new version failed to start, or after a rollback.
        # Migrations should leave the old code working (docs/migrations.md), so keep serving
        # rather than take the site down.
        current_app.logger.warning(
            'The database is at migration %s, which this version doesn\'t have; serving anyway', db_names)
        return None
    if pr:
        return (f'This is a preview of PR #{pr}, which adds a database migration ({code_names}). '
                f'PR previews share the staging database and never run migrations, so this preview '
                f'can\'t run. Merge the PR to see its changes on staging.')
    return (f'The database is at migration {db_names}, but this version of Seating expects {code_names}. '
            f'Run `flask db upgrade` from the repository root.')


def check_schema_before_requests(app, migrations_dir):
    """Refuses every request but static files while schema_problem finds one.

    Wraps app.wsgi_app rather than adding a before_request hook: Flask runs the URL converters
    (server/controllers/__init__.py) while it matches the URL, before any before_request hook, and
    they load the signed-in user and query the offering, exam or student. A table they use that
    doesn't match the code would fail with a 500 before a hook could explain why.
    """
    cached = {'expires_at': None, 'problem': None}

    def current_problem():
        now = time.monotonic()
        if cached['expires_at'] is None or now >= cached['expires_at']:
            try:
                cached['problem'] = schema_problem(migrations_dir)
                cached['expires_at'] = now + CACHE_SECONDS
            except Exception:
                # Can't tell (say the database is unreachable): let requests run and report their
                # own errors, and wait a little before trying again, so an outage doesn't log a
                # failed check for every request.
                current_app.logger.exception('Couldn\'t compare the database schema with the migrations')
                cached['problem'] = None
                cached['expires_at'] = now + RETRY_SECONDS
        return cached['problem']

    static_prefix = (app.static_url_path or '').rstrip('/') + '/'
    wsgi_app = app.wsgi_app

    def refuse_mismatched_schema(environ, start_response):
        if not environ.get('PATH_INFO', '').startswith(static_prefix):
            with app.app_context():
                problem = current_problem()
            if problem is not None:
                response = add_security_headers(Response(problem, 503, content_type='text/plain; charset=utf-8'))
                return response(environ, start_response)
        return wsgi_app(environ, start_response)

    app.wsgi_app = refuse_mismatched_schema
