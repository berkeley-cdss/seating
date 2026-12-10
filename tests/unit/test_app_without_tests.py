"""
The deployed image leaves out tests/ (see .dockerignore), so the app must start without it.

Each check runs in a fresh Python process with the tests package blocked: this one has
already imported tests.fixtures, which would hide an import of it at startup.
"""
import os
import subprocess
import sys
import textwrap

REPO_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run_without_tests_package(code):
    script = textwrap.dedent("""
        import sys
        # an import of tests, or anything in it, fails as it would where tests/ isn't there
        sys.modules['tests'] = None
        from config import TestingConfig
        from server.application import create_app
        app = create_app(TestingConfig)
    """) + textwrap.dedent(code)
    return subprocess.run([sys.executable, '-c', script], cwd=REPO_ROOT, capture_output=True, text=True,
                          env={**os.environ, 'CANVAS_SERVER_URL': 'https://canvas.example.edu/',
                               'CANVAS_CLIENT_ID': 'id', 'CANVAS_CLIENT_SECRET': 'secret'})


def test_the_app_starts_without_the_tests_package():
    result = run_without_tests_package("""
        assert 'seeddb' in app.cli.commands
    """)
    assert result.returncode == 0, result.stderr


def test_seeddb_says_it_needs_the_fixtures_without_the_tests_package():
    result = run_without_tests_package("""
        result = app.test_cli_runner().invoke(args=['seeddb'])
        print(result.output)
        sys.exit(result.exit_code)
    """)
    assert result.returncode == 1, result.stderr
    assert 'Seeding needs the test fixtures' in result.stdout
