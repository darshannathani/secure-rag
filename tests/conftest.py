import os

import psycopg
import pytest

from app.config import load_settings


@pytest.fixture(scope="session")
def settings():
    return load_settings()


@pytest.fixture(scope="session")
def embeddings_ready():
    from app.embed import wait_ready

    wait_ready()


@pytest.fixture
def loaded(ingest_conn, embeddings_ready):
    """The sample documents, freshly loaded with their starting access."""
    from app.ingest import DOCUMENTS, load

    load(ingest_conn, DOCUMENTS, reset=True)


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
