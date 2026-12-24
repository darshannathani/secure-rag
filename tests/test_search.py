"""The secure search and the deliberately leaky one."""

import psycopg
import pytest

from app.embed import embed, to_sql
from app.search import SEARCH_SQL, Searcher

Q = "Are any big changes coming?"
NEWSLETTER = "Staff newsletter, spring"
MA_PLAN = "Project Falcon acquisition plan"

SAMPLE_QUESTIONS = [
    ("junior", "How many days of holiday do I get?", "Holiday policy"),
    ("junior", "Can I work from home?", "Remote work guide"),
    ("junior", "My laptop was stolen, what should I do?", "Getting IT help"),
    ("junior", "What is the hotel budget for business trips?", "Booking business travel"),
    ("hr", "How much do senior roles earn?", "Salary bands"),
    ("hr", "Was there a harassment complaint?", "HR case 1042: harassment complaint"),
    ("executive", "Which company are we buying?", MA_PLAN),
    ("executive", "Are job cuts planned?", "Cost reduction plan"),
]


@pytest.fixture
def searcher(settings, loaded):
    searcher = Searcher(settings)
    yield searcher
    searcher.close()


def titles(chunks):
    return {chunk.title for chunk in chunks}


def last_audit(conn):
    return conn.execute(
        "SELECT user_id, version, question, chunk_ids FROM audit_log"
        " ORDER BY id DESC LIMIT 1"
    ).fetchone()


def test_executive_finds_ma_plan(searcher):
    assert MA_PLAN in titles(searcher.search("executive", Q, "secure"))


def test_junior_finds_newsletter_not_ma_plan(searcher):
    found = titles(searcher.search("junior", Q, "secure"))
    assert NEWSLETTER in found
    assert MA_PLAN not in found


def test_leaky_with_filter_hides_ma_plan_from_junior(searcher):
    found = titles(searcher.search("junior", Q, "leaky"))
    assert NEWSLETTER in found
    assert MA_PLAN not in found


def test_leaky_without_filter_shows_ma_plan_to_junior(searcher):
    found = searcher.search("junior", Q, "leaky", forget_filter=True)
    assert MA_PLAN in titles(found)


def test_forgetting_the_filter_changes_nothing_when_secure(searcher):
    assert searcher.search("junior", Q, "secure", forget_filter=True) == (
        searcher.search("junior", Q, "secure")
    )


def test_both_versions_agree_when_nothing_is_wrong(searcher):
    for user in ("junior", "hr", "executive"):
        assert searcher.search(user, Q, "secure") == searcher.search(user, Q, "leaky")


def test_secure_sql_has_no_permission_filter():
    assert "group" not in SEARCH_SQL.lower()
    assert "user" not in SEARCH_SQL.lower()


@pytest.mark.parametrize("user_id", [None, "", "nobody"])
def test_no_valid_user_finds_nothing_when_secure(searcher, user_id):
    assert searcher.search(user_id, Q, "secure") == []


def test_secret_matches_do_not_crowd_out_results(searcher, owner_conn):
    before = searcher.search("junior", Q, "secure")
    assert before
    owner_conn.execute(
        "INSERT INTO chunks (document_id, text, embedding, copied_groups)"
        " SELECT id, 'secret', %s::vector, '{executives}'"
        " FROM documents, generate_series(1, 20) WHERE file_name = 'ma-plan.md'",
        (to_sql(embed(Q)),),
    )
    assert searcher.search("junior", Q, "secure") == before


def test_returns_at_most_five_chunks(searcher, settings):
    assert settings.top_k == 5
    assert len(searcher.search("executive", Q, "secure")) <= 5


@pytest.mark.parametrize(
    "question", ["How do volcanoes form?", "What is the capital of Peru?"]
)
def test_unrelated_question_finds_nothing(searcher, question):
    assert searcher.search("executive", question, "secure") == []


@pytest.mark.parametrize("user,question,title", SAMPLE_QUESTIONS)
def test_sample_questions_find_their_document(searcher, user, question, title):
    assert title in titles(searcher.search(user, question, "secure"))


@pytest.mark.parametrize("version", ["secure", "leaky"])
def test_audit_row_written(searcher, owner_conn, version):
    found = searcher.search("executive", Q, version)
    assert found
    assert last_audit(owner_conn) == ("executive", version, Q, [c.id for c in found])


def test_empty_result_is_audited(searcher, owner_conn):
    question = "How do volcanoes form?"
    searcher.search("junior", question, "secure")
    assert last_audit(owner_conn) == ("junior", "secure", question, [])


def test_no_answer_without_an_audit_row(searcher, owner_conn):
    owner_conn.execute("REVOKE INSERT ON audit_log FROM rag_app")
    try:
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            searcher.search("executive", Q, "secure")
    finally:
        owner_conn.execute("GRANT INSERT ON audit_log TO rag_app")
