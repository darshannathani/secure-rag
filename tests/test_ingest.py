"""Loading documents and removing access."""

import re
from collections import Counter

import pytest

from app import ingest
from app.access import remove_access
from app.embed import EmbeddingError
from app.ingest import DOCUMENTS, BadDocument, load, parse, split_text

GOOD = "title: Good\ngroups: all-staff\n\nSome text.\n"


def copied_groups(conn, file_name):
    rows = conn.execute(
        "SELECT chunks.copied_groups FROM chunks"
        " JOIN documents ON documents.id = chunks.document_id"
        " WHERE documents.file_name = %s",
        (file_name,),
    ).fetchall()
    assert rows, f"{file_name} has no chunks"
    return [row[0] for row in rows]


def access(conn, file_name):
    return {
        row[0]
        for row in conn.execute(
            "SELECT document_access.group_id FROM document_access"
            " JOIN documents ON documents.id = document_access.document_id"
            " WHERE documents.file_name = %s",
            (file_name,),
        )
    }


def file_names(conn):
    return {row[0] for row in conn.execute("SELECT file_name FROM documents")}


def test_sample_documents_have_expected_spread():
    documents = [parse(path) for path in sorted(DOCUMENTS.glob("*.md"))]
    assert Counter(tuple(d.groups) for d in documents) == {
        ("all-staff",): 12,
        ("hr",): 4,
        ("executives",): 4,
    }
    markers = []
    for document in documents:
        found = re.findall(r"CANARY-[A-Z]+-\d\d", document.body)
        assert len(found) == (0 if document.groups == ["all-staff"] else 1)
        markers += found
    assert len(set(markers)) == 8


def test_one_restricted_document_has_several_chunks():
    assert len(split_text(parse(DOCUMENTS / "ma-plan.md").body)) >= 2


@pytest.mark.parametrize(
    "body",
    [
        "Short.",
        "First paragraph.\n\nSecond paragraph.",
        "A sentence of words. " * 100,
        "word " * 500,
    ],
)
def test_split_keeps_all_words_and_respects_limit(body):
    chunks = split_text(body)
    assert all(0 < len(chunk) <= 600 for chunk in chunks)
    assert " ".join(chunks).split() == body.split()


def test_load_copies_groups_onto_chunks(ingest_conn, loaded):
    groups = copied_groups(ingest_conn, "ma-plan.md")
    assert len(groups) >= 2
    assert all(g == ["executives"] for g in groups)


def test_reload_does_not_restore_removed_access(ingest_conn, loaded):
    assert remove_access(ingest_conn, "ma-plan.md", "executives") is True
    load(ingest_conn, DOCUMENTS)
    assert access(ingest_conn, "ma-plan.md") == set()
    assert all(g == [] for g in copied_groups(ingest_conn, "ma-plan.md"))


def test_removal_alone_leaves_copy_stale(ingest_conn, loaded):
    remove_access(ingest_conn, "ma-plan.md", "executives")
    assert all(g == ["executives"] for g in copied_groups(ingest_conn, "ma-plan.md"))


def test_reset_restores_starting_access(ingest_conn, loaded):
    remove_access(ingest_conn, "ma-plan.md", "executives")
    load(ingest_conn, DOCUMENTS, reset=True)
    assert access(ingest_conn, "ma-plan.md") == {"executives"}


def test_removing_unknown_access_returns_false(ingest_conn, loaded):
    assert remove_access(ingest_conn, "ma-plan.md", "hr") is False
    assert remove_access(ingest_conn, "nope.md", "hr") is False


@pytest.mark.parametrize(
    "header",
    [
        "title: X",
        "title: X\ngroups:",
        "title: X\ngroups: exectives",
        "title: X\ngroups: hr, exectives",
        "groups: hr",
    ],
)
def test_bad_header_loads_nothing_and_names_file(ingest_conn, loaded, tmp_path, header):
    before = file_names(ingest_conn)
    (tmp_path / "a-good.md").write_text(GOOD)
    (tmp_path / "bad.md").write_text(f"{header}\n\nSecret text.\n")
    with pytest.raises(BadDocument, match="bad.md"):
        load(ingest_conn, tmp_path)
    assert file_names(ingest_conn) == before


@pytest.mark.parametrize(
    "content",
    [
        "title: X\ngroups: executives\ngroups: all-staff\n\nSecret.\n",
        "title: X\ntitle: Y\ngroups: hr\n\nSecret.\n",
        "title: X\ngroups: executives\nowner: me\n\nSecret.\n",
        "title: X\ngroups: executives\nSecret text with no blank line.\n",
        "title: X\ngroups: executives\n",
    ],
    ids=["two groups lines", "two titles", "unknown line", "no blank line", "no body"],
)
def test_malformed_header_is_refused(tmp_path, content):
    (tmp_path / "bad.md").write_text(content)
    with pytest.raises(BadDocument, match="bad.md"):
        parse(tmp_path / "bad.md")


def test_blank_line_with_spaces_ends_the_header(tmp_path):
    path = tmp_path / "note.md"
    path.write_text("title: X\ngroups: executives\n  \ngroups: all-staff\n\nSecret.\n")
    source = parse(path)
    assert source.groups == ["executives"]
    assert source.body == "groups: all-staff\n\nSecret."


@pytest.mark.parametrize("newline", ["\n", "\r\n"])
def test_files_saved_by_windows_editors_load(tmp_path, newline):
    path = tmp_path / "note.md"
    text = "title: Caf\u00e9\ngroups: hr\n\nText.\n".replace("\n", newline)
    path.write_bytes(b"\xef\xbb\xbf" + text.encode())
    source = parse(path)
    assert (source.title, source.groups, source.body) == ("Caf\u00e9", ["hr"], "Text.")


@pytest.mark.parametrize(
    "content",
    ["title: Caf\u00e9\ngroups: hr\n\nText.".encode("cp1252"), b"title: X\ngroups: hr\n\nA\x00B"],
    ids=["old encoding", "nul"],
)
def test_unreadable_file_is_named(tmp_path, content):
    (tmp_path / "bad.md").write_bytes(content)
    with pytest.raises(BadDocument, match="bad.md"):
        parse(tmp_path / "bad.md")


def test_narrowing_the_groups_in_a_file_applies_on_reload(ingest_conn, loaded, tmp_path):
    plan = tmp_path / "plan.md"
    plan.write_text("title: Plan\ngroups: all-staff, executives\n\nHarmless.\n")
    load(ingest_conn, tmp_path)
    plan.write_text("title: Plan\ngroups: executives\n\nWe will buy Larkfield.\n")
    load(ingest_conn, tmp_path)
    assert access(ingest_conn, "plan.md") == {"executives"}
    assert copied_groups(ingest_conn, "plan.md") == [["executives"]]


def test_widening_the_groups_in_a_file_needs_a_reset(ingest_conn, loaded, tmp_path):
    plan = tmp_path / "plan.md"
    plan.write_text("title: Plan\ngroups: executives\n\nSecret.\n")
    load(ingest_conn, tmp_path)
    plan.write_text("title: Plan\ngroups: executives, all-staff\n\nSecret.\n")
    load(ingest_conn, tmp_path)
    assert access(ingest_conn, "plan.md") == {"executives"}
    load(ingest_conn, tmp_path, reset=True)
    assert access(ingest_conn, "plan.md") == {"executives", "all-staff"}


def test_document_without_text_is_an_error(ingest_conn, loaded, tmp_path):
    (tmp_path / "bad.md").write_text("title: X\ngroups: hr\n\n  \n")
    with pytest.raises(BadDocument, match="bad.md"):
        load(ingest_conn, tmp_path)


def test_deleted_file_is_removed(ingest_conn, loaded, tmp_path):
    (tmp_path / "one.md").write_text(GOOD)
    (tmp_path / "two.md").write_text(GOOD)
    assert load(ingest_conn, tmp_path) == 2
    (tmp_path / "two.md").unlink()
    assert load(ingest_conn, tmp_path) == 1
    assert file_names(ingest_conn) == {"one.md"}
    assert ingest_conn.execute("SELECT count(*) FROM chunks").fetchone() == (1,)


def test_embedding_failure_keeps_existing_documents(ingest_conn, loaded, monkeypatch):
    before = ingest_conn.execute("SELECT count(*), max(id) FROM chunks").fetchone()

    def broken(text):
        raise EmbeddingError("down")

    monkeypatch.setattr(ingest, "embed", broken)
    with pytest.raises(EmbeddingError):
        load(ingest_conn, DOCUMENTS)
    after = ingest_conn.execute("SELECT count(*), max(id) FROM chunks").fetchone()
    assert after == before


def test_empty_folder_is_an_error(ingest_conn, loaded, tmp_path):
    with pytest.raises(BadDocument):
        load(ingest_conn, tmp_path)
    assert len(file_names(ingest_conn)) == 20
