"""The permission rule in db/03_rule.sql, tested directly against Postgres."""

from types import SimpleNamespace

import psycopg
import pytest

SEE = "SELECT document_id FROM chunks ORDER BY document_id"
ZERO_VECTOR = "[" + ",".join(["0"] * 384) + "]"


@pytest.fixture
def two_docs(ingest_conn, owner_conn):
    """One staff document and one executive document, each with one chunk."""
    owner_conn.execute("DELETE FROM documents")
    ids = {}
    for name, group in (("staff", "all-staff"), ("secret", "executives")):
        doc_id = ingest_conn.execute(
            "INSERT INTO documents (file_name, title) VALUES (%s, %s) RETURNING id",
            (f"{name}.md", name),
        ).fetchone()[0]
        ingest_conn.execute(
            "INSERT INTO document_access (document_id, group_id) VALUES (%s, %s)",
            (doc_id, group),
        )
        ingest_conn.execute(
            "INSERT INTO chunks (document_id, text, embedding, copied_groups)"
            " VALUES (%s, %s, %s::vector, %s)",
            (doc_id, f"{name} text", ZERO_VECTOR, [group]),
        )
        ids[name] = doc_id
    yield SimpleNamespace(**ids)
    owner_conn.execute("DELETE FROM documents")


def as_user(conn, user_id):
    conn.execute("SELECT set_config('app.user_id', %s, true)", (user_id,))


def seen_by(conn, user_id, sql=SEE):
    with conn.transaction():
        if user_id is not None:
            as_user(conn, user_id)
        return [row[0] for row in conn.execute(sql).fetchall()]


def test_junior_sees_only_staff_chunks(app_conn, two_docs):
    assert seen_by(app_conn, "junior") == [two_docs.staff]


def test_executive_sees_both(app_conn, two_docs):
    assert seen_by(app_conn, "executive") == [two_docs.staff, two_docs.secret]


def test_hr_cannot_see_executive_chunks(app_conn, two_docs):
    assert seen_by(app_conn, "hr") == [two_docs.staff]


def test_titles_are_protected_too(app_conn, two_docs):
    assert seen_by(app_conn, "junior", "SELECT id FROM documents") == [two_docs.staff]


@pytest.mark.parametrize("user_id", [None, "", "nobody"])
def test_no_valid_user_sees_nothing(app_conn, two_docs, user_id):
    assert seen_by(app_conn, user_id) == []


def test_user_is_cleared_after_transaction(app_conn, two_docs):
    assert two_docs.secret in seen_by(app_conn, "executive")
    assert seen_by(app_conn, None) == []


def test_removed_access_applies_to_next_search(app_conn, ingest_conn, two_docs):
    assert two_docs.secret in seen_by(app_conn, "executive")
    ingest_conn.execute(
        "DELETE FROM document_access WHERE document_id = %s", (two_docs.secret,)
    )
    assert seen_by(app_conn, "executive") == [two_docs.staff]


def test_leaky_account_sees_everything(leaky_conn, two_docs):
    assert seen_by(leaky_conn, None) == [two_docs.staff, two_docs.secret]


@pytest.mark.parametrize(
    "sql",
    [
        "SELECT * FROM document_access",
        "SELECT * FROM user_groups",
        "SELECT copied_groups FROM chunks",
        "SELECT * FROM audit_log",
        "INSERT INTO document_access VALUES (1, 'all-staff')",
        "INSERT INTO user_groups VALUES ('junior', 'executives')",
        "UPDATE documents SET title = 'x'",
        "ALTER TABLE chunks DISABLE ROW LEVEL SECURITY",
        "DROP POLICY app_reads_allowed ON chunks",
        "SET ROLE rag_owner",
    ],
)
def test_app_account_is_refused(app_conn, two_docs, sql):
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute(sql)


def test_turning_row_security_off_errors_instead_of_leaking(app_conn, two_docs):
    app_conn.execute("SET row_security = off")
    with pytest.raises(psycopg.errors.InsufficientPrivilege):
        app_conn.execute(SEE)


def test_app_account_can_add_audit_rows(app_conn, owner_conn):
    app_conn.execute(
        "INSERT INTO audit_log (user_id, version, question, chunk_ids)"
        " VALUES ('junior', 'secure', 'rule test', '{}')"
    )
    deleted = owner_conn.execute("DELETE FROM audit_log WHERE question = 'rule test'")
    assert deleted.rowcount == 1


@pytest.mark.parametrize("account", ["rag_app", "rag_leaky"])
def test_api_accounts_have_no_bypass(owner_conn, account):
    assert owner_conn.execute(
        "SELECT rolsuper, rolbypassrls, rolcreaterole FROM pg_roles WHERE rolname = %s",
        (account,),
    ).fetchone() == (False, False, False)
    assert owner_conn.execute(
        "SELECT count(*) FROM pg_tables WHERE tableowner = %s", (account,)
    ).fetchone() == (0,)
