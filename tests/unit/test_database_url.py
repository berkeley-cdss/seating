"""
Staging and production both run on Postgres: through the Cloud SQL connector when
CLOUD_SQL_INSTANCE is set, and otherwise from DATABASE_URL.
"""
import pytest

import config
from server.typings.exception import EnvironmentalVariableMissingError

DEPLOYED_CONFIGS = [config.StagingConfig, config.ProductionConfig]


@pytest.mark.parametrize('config_class', DEPLOYED_CONFIGS)
@pytest.mark.parametrize('url', [
    'postgres://user:pw@host:5432/seating',
    'postgresql://user:pw@host:5432/seating',
])
def test_deployments_connect_to_postgres_through_psycopg2(config_class, url, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', url)
    assert config_class().SQLALCHEMY_DATABASE_URI == 'postgresql+psycopg2://user:pw@host:5432/seating'


@pytest.mark.parametrize('config_class', DEPLOYED_CONFIGS)
def test_deployments_keep_a_url_that_already_names_its_driver(config_class, monkeypatch):
    monkeypatch.setenv('DATABASE_URL', 'postgresql+psycopg2://user@host/seating')
    assert config_class().SQLALCHEMY_DATABASE_URI == 'postgresql+psycopg2://user@host/seating'


@pytest.mark.parametrize('config_class', DEPLOYED_CONFIGS)
def test_deployments_log_in_to_cloud_sql_as_their_own_account(config_class, monkeypatch):
    creators = []
    monkeypatch.setattr(config, '_cloud_sql_creator', lambda *args: creators.append(args) or 'creator')
    monkeypatch.setenv('CLOUD_SQL_INSTANCE', 'project:region:instance')
    monkeypatch.setenv('DB_USER', 'seating-app@project.iam')
    monkeypatch.setenv('DB_NAME', 'seating')
    # Cloud SQL wins over a DATABASE_URL left in the environment.
    monkeypatch.setenv('DATABASE_URL', 'postgres://user:pw@host:5432/seating')
    deployed = config_class()
    assert deployed.SQLALCHEMY_DATABASE_URI == 'postgresql+pg8000://'
    assert deployed.SQLALCHEMY_ENGINE_OPTIONS == {'creator': 'creator'}
    assert creators == [('project:region:instance', 'seating-app@project.iam', 'seating')]


@pytest.mark.parametrize('config_class', DEPLOYED_CONFIGS)
def test_cloud_sql_needs_a_user_and_database(config_class, monkeypatch):
    monkeypatch.setattr(config, '_cloud_sql_creator', lambda *args: 'creator')
    monkeypatch.setenv('CLOUD_SQL_INSTANCE', 'project:region:instance')
    monkeypatch.delenv('DB_USER', raising=False)
    monkeypatch.setenv('DB_NAME', 'seating')
    with pytest.raises(EnvironmentalVariableMissingError):
        config_class().SQLALCHEMY_ENGINE_OPTIONS


@pytest.mark.parametrize('config_class', DEPLOYED_CONFIGS)
def test_a_database_url_needs_no_engine_options(config_class, monkeypatch):
    monkeypatch.delenv('CLOUD_SQL_INSTANCE', raising=False)
    monkeypatch.setenv('DATABASE_URL', 'postgres://user:pw@host:5432/seating')
    assert config_class().SQLALCHEMY_ENGINE_OPTIONS == {}
