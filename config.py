import os
import re
from datetime import timedelta
from typing import Optional

from server.typings.exception import EnvironmentalVariableMissingError
from server.typings.enum import AppEnvironment, GcpSaCredType


class ConfigBase(object):
    """
    Settings read from the environment when the config is created, not when this module is
    imported, so an app built later (or in a test) sees the environment as it is then.
    """

    @staticmethod
    def getenv(key, default: Optional[str] = None, *, optional=False):
        val = os.getenv(key, default)
        if not optional and val is None:
            raise EnvironmentalVariableMissingError(key)
        return val

    FLASK_APP = "server.main"
    BASE_DIR = os.path.abspath(os.path.dirname(__file__))
    FIXTURES_DIRS = [os.path.join('tests', 'fixtures')]

    SQLALCHEMY_TRACK_MODIFICATIONS = False

    # Both cookies are HttpOnly by default. Lax still sends them on the top-level redirect back
    # from Canvas to /authorized/, but not on cross-site POSTs, fetches or embeds. (Strict would
    # drop the session on that redirect and break login.)
    SESSION_COOKIE_SAMESITE = 'Lax'
    REMEMBER_COOKIE_SAMESITE = 'Lax'
    # Sessions end after this long without a request. Sign-ins also expire after
    # SIGN_IN_MAX_AGE (server/services/auth), so Canvas roles are read again.
    PERMANENT_SESSION_LIFETIME = timedelta(hours=2)
    # The remember cookie is no longer set. Any left in browsers are refused (see
    # sign_in_expired), and logging out deletes them; until then they keep the flags above.

    # Uploads (rooms, students, layout previews) are read into memory, so refuse a request
    # larger than this with 413. A roster of thousands of students is well under 1 MB.
    MAX_CONTENT_LENGTH = 5 * 1024 * 1024

    def __init__(self):
        getenv = self.getenv
        self.SERVER_BASE_URL = getenv('SERVER_BASE_URL', "http://localhost:5000/")
        self.DOCS_URL = getenv('DOCS_URL', "https://github.com/berkeley-cdss/seating/blob/main/docs/README.md")

        # Coogle Service Account Cred setup
        self.GCP_SA_CRED_TYPE = getenv('GCP_SA_CRED_TYPE', GcpSaCredType.FILE.value)
        self.GCP_SA_CRED_FILE = getenv('GCP_SA_CRED_FILE', optional=True)
        self.GCP_SA_CRED_VALUE = getenv('GCP_SA_CRED_VALUE', optional=True)
        # the Google account's email, shown on the import page so staff know who to share a sheet with
        self.GCP_SA_EMAIL = getenv('GCP_SA_EMAIL', optional=True)

        # Canvas API setup
        self.CANVAS_SERVER_URL = getenv('CANVAS_SERVER_URL')
        self.CANVAS_CLIENT_ID = getenv('CANVAS_CLIENT_ID')
        self.CANVAS_CLIENT_SECRET = getenv('CANVAS_CLIENT_SECRET')

        self.MOCK_CANVAS = getenv('MOCK_CANVAS', 'false').lower() == 'true'

        # Email setup.
        self.EMAIL_SERVER = getenv('EMAIL_SERVER', optional=True)
        self.EMAIL_PORT = getenv('EMAIL_PORT', optional=True)
        self.EMAIL_USERNAME = getenv('EMAIL_USERNAME', optional=True)
        self.EMAIL_PASSWORD = getenv('EMAIL_PASSWORD', optional=True)
        self.EMAIL_SENDER = getenv('EMAIL_SENDER', optional=True)

        # C1C API setup
        self.MOCK_C1C = getenv('MOCK_C1C', 'false').lower() == 'true'
        self.C1C_API_DOMAIN = getenv('C1C_API_DOMAIN', optional=True)
        self.C1C_API_USERNAME = getenv('C1C_API_USERNAME', optional=True)
        self.C1C_API_PASSWORD = getenv('C1C_API_PASSWORD', optional=True)
        self.C1C_PHOTO_CACHE_LIFE = int(getenv('C1C_PHOTO_CACHE_LIFE', 3600 * 24 * 90))

        # Standard room sheet
        self.STANDARD_ROOM_SHEET_URL = getenv('STANDARD_ROOM_SHEET_URL', optional=True)

        # How long a Canvas sign-in is trusted, in seconds, before the user must sign in again
        sign_in_max_age = getenv('SIGN_IN_MAX_AGE', optional=True)
        if sign_in_max_age:
            self.SIGN_IN_MAX_AGE = int(sign_in_max_age)


def _cloud_sql_creator(instance, user, db):
    """
    Connects to Cloud SQL with IAM database authentication, as the account the app runs as, so
    no database password is stored. Cloud Run's built-in /cloudsql socket can't do IAM login,
    hence the connector.
    """
    from google.cloud.sql.connector import Connector

    # Lazy refresh suits Cloud Run, where CPU is throttled between requests.
    connector = Connector(refresh_strategy='lazy')
    return lambda: connector.connect(instance, 'pg8000', user=user, db=db, enable_iam_auth=True)


def deployed_database_uri():
    """
    Staging and production both run on Postgres. With CLOUD_SQL_INSTANCE set, they connect as
    DB_USER through the connector (deployed_engine_options), so the URI only names the driver.
    Otherwise they read DATABASE_URL, which may say postgres://, which SQLAlchemy 2 refuses, or
    postgresql://; either way, name the psycopg2 driver explicitly.
    """
    if ConfigBase.getenv('CLOUD_SQL_INSTANCE', optional=True):
        return 'postgresql+pg8000://'
    return re.sub(r'^postgres(ql)?://', 'postgresql+psycopg2://', ConfigBase.getenv('DATABASE_URL'))


def deployed_engine_options():
    """
    Caps each gunicorn worker's connections at one per thread (Dockerfile), which the connection
    budget in docs/deploying.md's "Production Scaling" counts on; SQLAlchemy's default allows 15.
    A request uses one connection at a time: schema_check's closes before the request's own session
    opens one, so there's no overflow. SQLite (a DATABASE_URL in tests) picks its own pool, which may
    not take a size.

    hide_parameters leaves a failed statement's values, which can be Canvas access tokens or students'
    details, out of the error SQLAlchemy logs. Postgres's own message can still quote a row or key.
    """
    getenv = ConfigBase.getenv
    instance = getenv('CLOUD_SQL_INSTANCE', optional=True)
    if not instance and deployed_database_uri().startswith('sqlite'):
        return {'hide_parameters': True}
    options = {'hide_parameters': True, 'pool_size': int(getenv('GUNICORN_THREADS', optional=True) or 8), 'max_overflow': 0}
    if instance:
        options['creator'] = _cloud_sql_creator(instance, getenv('DB_USER'), getenv('DB_NAME'))
    return options


class ProductionConfig(ConfigBase):
    FLASK_ENV = AppEnvironment.PRODUCTION.value
    # served over HTTPS only, so never send the session or remember cookie over plain HTTP
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True

    def __init__(self):
        super().__init__()
        self.MOCK_CANVAS = False

    @property
    def SECRET_KEY(self):
        return ConfigBase.getenv('SECRET_KEY')

    @property
    def SQLALCHEMY_DATABASE_URI(self):
        return deployed_database_uri()

    @property
    def SQLALCHEMY_ENGINE_OPTIONS(self):
        return deployed_engine_options()


class StagingConfig(ConfigBase):
    FLASK_ENV = AppEnvironment.STAGING.value
    # the PR previews are served over HTTPS only, like production
    SESSION_COOKIE_SECURE = True
    REMEMBER_COOKIE_SECURE = True

    def __init__(self):
        super().__init__()
        # Staging talks to real Canvas, so the dev login is never available here.
        self.MOCK_CANVAS = False

    # from the environment, as in production: staging signs in real Canvas users
    @property
    def SECRET_KEY(self):
        return ConfigBase.getenv('SECRET_KEY')

    @property
    def SQLALCHEMY_DATABASE_URI(self):
        return deployed_database_uri()

    @property
    def SQLALCHEMY_ENGINE_OPTIONS(self):
        return deployed_engine_options()


class DevelopmentConfig(ConfigBase):
    FLASK_ENV = AppEnvironment.DEVELOPMENT.value
    SECRET_KEY = 'development'

    def __init__(self):
        super().__init__()
        # Outside staging and production the fake Canvas is the default, so a fresh
        # checkout can be signed into through /dev_login without any Canvas
        # credentials. Set MOCK_CANVAS=false to point a dev server at real Canvas.
        self.MOCK_CANVAS = self.getenv('MOCK_CANVAS', 'true').lower() == 'true'

    @property
    def SQLALCHEMY_DATABASE_URI(self):
        return 'sqlite:///' + os.path.join(self.BASE_DIR, 'seating_app_{}.db'.format(self.FLASK_ENV))


class TestingConfig(ConfigBase):
    FLASK_ENV = AppEnvironment.TESTING.value
    SECRET_KEY = 'testing'

    def __init__(self):
        super().__init__()
        self.MOCK_CANVAS = True
        self.EMAIL_SENDER = 'seating@example.edu'

    @property
    def SQLALCHEMY_DATABASE_URI(self):
        return 'sqlite:///' + os.path.join(self.BASE_DIR, 'seating_app_{}.db'.format(self.FLASK_ENV))
