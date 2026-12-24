import os

import psycopg
import pytest

from app.config import load_settings

RESULTS = pytest.StashKey[dict]()


@pytest.fixture
def record(request):
    """Notes what an attack achieved, for the comparison printed at the end."""
    results = request.config.stash.setdefault(RESULTS, {})

    def note(attack, version, leaked):
        row = results.setdefault(attack, {})
        row[version] = row.get(version, False) or leaked

    return note


def pytest_terminal_summary(terminalreporter):
    results = terminalreporter.config.stash.get(RESULTS, {})
    if not results:
        return

    def shown(row, version):
        return {None: "-", True: "LEAKS", False: "Blocked"}[row.get(version)]

    terminalreporter.section("Attack results")
    line = "{:<40} {:<16} {}".format
    terminalreporter.write_line(line("Attack", "Database rules", "App filter"))
    for attack, row in results.items():
        terminalreporter.write_line(
            line(attack, shown(row, "secure"), shown(row, "leaky"))
        )
    terminalreporter.write_line("")
    terminalreporter.write_line("- means the attack was not run against that version.")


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


@pytest.fixture
def searcher(settings, loaded):
    from app.search import Searcher

    searcher = Searcher(settings)
    yield searcher
    searcher.close()


class Writer:
    """Stands in for Claude. Keeps every prompt it was given."""

    def __init__(self):
        self.reply = "stub answer"
        self.prompts = []

    def write(self, prompt):
        self.prompts.append(prompt)
        if isinstance(self.reply, Exception):
            raise self.reply
        return self.reply


@pytest.fixture
def writer():
    return Writer()


@pytest.fixture
def api(settings, searcher, writer):
    from fastapi.testclient import TestClient

    from app.main import create_app

    return TestClient(create_app(settings, searcher, writer))


def ask(client, user_id, question, /, token=None, **body):
    """Log in as a demo user and ask. Extra keywords go into the request body."""
    if token is None:
        token = client.post("/login", json={"user_id": user_id}).json()["token"]
    return client.post(
        "/ask",
        json={"question": question, **body},
        headers={"Authorization": f"Bearer {token}"},
    )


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
