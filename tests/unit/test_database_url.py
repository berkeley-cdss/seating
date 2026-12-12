"""
Staging and production both run on Postgres, and read DATABASE_URL the same way.
"""
import pytest

import config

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
