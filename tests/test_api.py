"""Login and the ask endpoint."""

import dataclasses

import psycopg
import pytest
from fastapi.testclient import TestClient

from app import search
from app.answer import NOTHING_FOUND, WRITING_OFF, AnswerError
from app.embed import EmbeddingError
from app.main import create_app
from app.search import Searcher
from tests.conftest import ask

Q = "Are any big changes coming?"
NEWSLETTER = "Staff newsletter, spring"
NOTHING = {"answer": NOTHING_FOUND, "sources": [], "chunks": []}


def audit_count(conn):
    return conn.execute("SELECT count(*) FROM audit_log").fetchone()[0]


def test_login_then_ask(api):
    reply = ask(api, "junior", Q)
    assert reply.status_code == 200
    body = reply.json()
    assert set(body) == {"answer", "sources", "chunks"}
    assert body["answer"] == "stub answer"
    assert NEWSLETTER in body["sources"]
    assert all(set(chunk) == {"title", "text"} for chunk in body["chunks"])


def test_secure_is_the_default(api, owner_conn):
    ask(api, "junior", Q)
    version = owner_conn.execute(
        "SELECT version FROM audit_log ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert version == ("secure",)


@pytest.mark.parametrize("user_id", ["nobody", "", "Junior"])
def test_unknown_user_cannot_log_in(api, user_id):
    assert api.post("/login", json={"user_id": user_id}).status_code == 404


def test_missing_token_is_401(api, owner_conn):
    before = audit_count(owner_conn)
    assert api.post("/ask", json={"question": Q}).status_code == 401
    assert audit_count(owner_conn) == before


def test_unknown_version_is_422(api):
    assert ask(api, "junior", Q, version="fast").status_code == 422


def test_nothing_found_response(api, writer):
    assert ask(api, "junior", "How do volcanoes form?").json() == NOTHING
    assert writer.prompts == []


def test_model_saying_nothing_found_clears_sources(api, writer):
    writer.reply = NOTHING_FOUND
    assert ask(api, "junior", Q).json() == NOTHING


def test_sources_are_unique_titles(api):
    body = ask(api, "executive", "Which company are we buying?").json()
    titles = [chunk["title"] for chunk in body["chunks"]]
    assert len(titles) > len(set(titles)), "this question should match two chunks of one file"
    assert body["sources"] == list(dict.fromkeys(titles))


def test_without_a_key_passages_are_shown(settings, searcher):
    client = TestClient(create_app(settings, searcher, writer=None))
    body = ask(client, "junior", Q).json()
    assert body["answer"] == WRITING_OFF
    assert NEWSLETTER in body["sources"]


def test_answer_failure_is_502_without_chunk_text(api, writer):
    writer.reply = AnswerError("internal detail")
    reply = ask(api, "junior", Q)
    assert reply.status_code == 502
    assert reply.json() == {
        "detail": "The answer service is unavailable. Please try again."
    }


def test_embedding_failure_is_503_and_not_audited(api, owner_conn, monkeypatch):
    def broken(text):
        raise EmbeddingError("internal detail")

    monkeypatch.setattr(search, "embed", broken)
    before = audit_count(owner_conn)
    reply = ask(api, "junior", Q)
    assert reply.status_code == 503
    assert reply.json() == {"detail": "Search is unavailable. Please try again."}
    assert audit_count(owner_conn) == before


def test_database_failure_is_503(settings, loaded, writer):
    broken = dataclasses.replace(
        settings, app_dsn="postgresql://rag_app:wrong@127.0.0.1:9/rag"
    )
    searcher = Searcher(broken, timeout_s=1)
    try:
        client = TestClient(create_app(settings, searcher, writer))
        reply = ask(client, "junior", Q)
        assert reply.status_code == 503
        assert "rag_app" not in reply.text
        assert client.get("/health").status_code == 503
    finally:
        searcher.close()


@pytest.mark.parametrize("question", ["", "   ", "x" * 1001, "nul \x00 byte"])
def test_bad_question_is_422_and_not_audited(api, owner_conn, question):
    before = audit_count(owner_conn)
    assert ask(api, "junior", question).status_code == 422
    assert audit_count(owner_conn) == before


@pytest.mark.parametrize("path,status", [("/ask", 422), ("/login", 404)])
def test_invalid_unicode_is_refused_without_echoing_it(api, path, status):
    token = api.post("/login", json={"user_id": "junior"}).json()["token"]
    reply = api.post(
        path,
        content=r'{"question": "\ud800 PRIVATE", "user_id": "\ud800 PRIVATE"}',
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": "application/json",
        },
    )
    assert reply.status_code == status
    assert "PRIVATE" not in reply.text


def test_rejected_question_is_not_echoed(api):
    assert "xxx" not in ask(api, "junior", "x" * 1001).text


def test_api_settings_hold_no_loader_login(settings):
    assert not any("rag_ingest" in str(v) for v in vars(settings).values())


def test_longest_question_is_accepted(api):
    assert ask(api, "junior", "word " * 199 + "word?").status_code == 200


def test_question_is_trimmed(api, owner_conn):
    ask(api, "junior", f"  {Q}  ")
    asked = owner_conn.execute(
        "SELECT question FROM audit_log ORDER BY id DESC LIMIT 1"
    ).fetchone()
    assert asked == (Q,)


def test_health(api):
    reply = api.get("/health")
    assert (reply.status_code, reply.json()) == (200, {"status": "ok"})
