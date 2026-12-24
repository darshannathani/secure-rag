import os

import psycopg
import pytest

from app.config import load_settings


@pytest.fixture(scope="session")
def settings():
    return load_settings()


def _connection(dsn):
    with psycopg.connect(dsn, autocommit=True) as conn:
        yield conn


@pytest.fixture
def owner_conn():
    """Superuser. For test setup and inspection only."""
    yield from _connection(os.environ["TEST_OWNER_DSN"])


@pytest.fixture
def app_conn(settings):
    yield from _connection(settings.app_dsn)


@pytest.fixture
def leaky_conn(settings):
    yield from _connection(settings.leaky_dsn)


@pytest.fixture
def ingest_conn(settings):
    yield from _connection(settings.ingest_dsn)
