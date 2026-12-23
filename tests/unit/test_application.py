"""Building the app: create_app, the app gunicorn serves, and what each environment turns on."""
import importlib
import logging

import pytest
from canvasapi.exceptions import InvalidAccessToken

import config
import server
import server.application as application
from server.typings.exception import EnvironmentalVariableMissingError


@pytest.fixture(autouse=True)
def no_dotenv_file(monkeypatch):
    """Keep a developer's own .env out of these tests: each sets FLASK_ENV itself."""
    monkeypatch.setattr(application, 'load_dotenv', lambda: None)


@pytest.mark.parametrize('env, config_class', [
    ('production', config.ProductionConfig),
    ('staging', config.StagingConfig),
    ('development', config.DevelopmentConfig),
    ('testing', config.TestingConfig),
    ('Testing', config.TestingConfig),
])
def test_flask_env_picks_the_config(monkeypatch, env, config_class):
    monkeypatch.setenv('FLASK_ENV', env)
    assert application.config_for_environment() is config_class


@pytest.mark.parametrize('unset', [True, False])
def test_flask_env_is_required(monkeypatch, unset):
    if unset:
        monkeypatch.delenv('FLASK_ENV', raising=False)
    else:
        monkeypatch.setenv('FLASK_ENV', '')
    with pytest.raises(EnvironmentalVariableMissingError):
        application.config_for_environment()


def test_flask_env_can_come_from_a_dotenv_file(monkeypatch):
    monkeypatch.delenv('FLASK_ENV', raising=False)
    monkeypatch.setattr(application, 'load_dotenv', lambda: monkeypatch.setenv('FLASK_ENV', 'staging'))
    assert application.config_for_environment() is config.StagingConfig


def test_unknown_flask_env_is_refused(monkeypatch):
    monkeypatch.setenv('FLASK_ENV', 'prod')
    with pytest.raises(EnvironmentalVariableMissingError):
        application.config_for_environment()


def test_without_a_config_the_environment_picks_one(monkeypatch):
    monkeypatch.setenv('FLASK_ENV', 'testing')
    assert application.create_app().config['FLASK_ENV'] == 'testing'


def test_each_app_has_its_own_config():
    first = application.create_app(config.TestingConfig)
    first.config['MOCK_CANVAS'] = False
    assert application.create_app(config.TestingConfig).config['MOCK_CANVAS'] is True


def test_flask_app_server_finds_the_factory():
    # `flask --app server` calls server.create_app(), as FLASK_APP=server is set in places
    assert server.create_app(config.TestingConfig).config['FLASK_ENV'] == 'testing'


def test_gunicorn_app(monkeypatch):
    monkeypatch.setenv('FLASK_ENV', 'testing')
    import server.main
    main = importlib.reload(server.main)
    assert main.app.config['FLASK_ENV'] == 'testing'
    assert 'views.offerings' in {rule.endpoint for rule in main.app.url_map.iter_rules()}


def test_every_app_logs_info_to_stderr_once():
    # whichever way the app is loaded (server.main, or `flask --app server`)
    for _ in range(3):
        app = server.create_app(config.TestingConfig)
    assert app.logger.isEnabledFor(logging.INFO)
    assert sum(getattr(handler, 'seating', False) for handler in app.logger.handlers) == 1


def test_a_bad_photo_cache_life_stops_the_app_from_starting(monkeypatch):
    monkeypatch.setenv('C1C_PHOTO_CACHE_LIFE', '90d')
    with pytest.raises(ValueError):
        config.TestingConfig()


@pytest.fixture
def sentry_inits(monkeypatch):
    import sentry_sdk
    calls = []
    monkeypatch.setattr(sentry_sdk, 'init', lambda **kwargs: calls.append(kwargs))
    for name in ('SENTRY_DSN', 'SENTRY_RELEASE', 'K_REVISION', 'PREVIEW_PR'):
        monkeypatch.delenv(name, raising=False)
    return calls


@pytest.fixture
def deployed_env(monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    monkeypatch.setenv('SECRET_KEY', 'test')
    monkeypatch.setenv('SENTRY_DSN', 'https://key@example.ingest.sentry.io/1')


@pytest.mark.parametrize('config_class', [config.StagingConfig, config.ProductionConfig])
def test_sentry_reports_from_staging_and_production(sentry_inits, deployed_env, config_class):
    app_config = config_class()
    application.create_app(app_config)
    assert [call['environment'] for call in sentry_inits] == [app_config.FLASK_ENV]
    assert sentry_inits[0]['dsn'] == 'https://key@example.ingest.sentry.io/1'
    assert sentry_inits[0]['traces_sample_rate'] == 0.2
    assert sentry_inits[0]['include_local_variables'] is False


@pytest.mark.parametrize('config_class', [config.DevelopmentConfig, config.TestingConfig])
def test_sentry_is_off_in_development_and_testing(monkeypatch, sentry_inits, config_class):
    monkeypatch.setenv('SENTRY_DSN', 'https://key@example.ingest.sentry.io/1')
    application.create_app(config_class)
    assert sentry_inits == []


def test_sentry_is_off_without_a_dsn(monkeypatch, sentry_inits):
    monkeypatch.setenv('DATABASE_URL', 'sqlite://')
    monkeypatch.setenv('SECRET_KEY', 'test')
    application.create_app(config.ProductionConfig())
    assert sentry_inits == []


def test_previews_report_as_their_own_environment(monkeypatch, sentry_inits, deployed_env):
    monkeypatch.setenv('PREVIEW_PR', '42')
    application.create_app(config.StagingConfig())
    assert sentry_inits[0]['environment'] == 'preview'


def test_sentry_release_is_the_deployed_release(monkeypatch, sentry_inits, deployed_env):
    monkeypatch.setenv('K_REVISION', 'seating-00042-abc')
    monkeypatch.setenv('SENTRY_RELEASE', 'v1.2.0')
    application.create_app(config.ProductionConfig())
    assert sentry_inits[0]['release'] == 'v1.2.0'


def test_sentry_release_falls_back_to_the_cloud_run_revision(monkeypatch, sentry_inits, deployed_env):
    monkeypatch.setenv('K_REVISION', 'seating-staging-00042-abc')
    application.create_app(config.StagingConfig())
    assert sentry_inits[0]['release'] == 'seating-staging-00042-abc'


def test_expired_canvas_token_sends_you_to_log_in(app):
    def expired():
        raise InvalidAccessToken('expired')

    app.add_url_rule('/expired-token/', 'expired_token', expired)
    response = app.test_client().get('/expired-token/')
    assert response.status_code == 302
    assert response.location == '/login'
