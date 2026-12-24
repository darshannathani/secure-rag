"""Loads documents/ into the database.

    python -m app.ingest            add, update and remove documents
    python -m app.ingest --reset    also restore the starting access

A file's groups are granted only the first time it is loaded. After that,
loading again can take access away, when the file no longer lists a group, but
never gives it. So access that someone removed does not come back.
"""

import argparse
import re
import sys
import textwrap
from dataclasses import dataclass
from pathlib import Path

import psycopg

from app.config import ingest_dsn
from app.embed import EmbeddingError, embed, to_sql, wait_ready

DOCUMENTS = Path(__file__).parent.parent / "documents"


class BadDocument(Exception):
    """A document cannot be loaded safely. Nothing is changed."""


@dataclass(frozen=True)
class SourceFile:
    file_name: str
    title: str
    groups: list[str]
    body: str


def parse(path: Path) -> SourceFile:
    """Read one file. Anything unexpected is refused rather than guessed at."""
    try:
        # utf-8-sig also accepts the invisible mark some Windows editors add.
        text = path.read_bytes().decode("utf-8-sig")
    except UnicodeDecodeError:
        raise BadDocument(f"{path.name}: save this file as UTF-8 text.") from None
    if "\x00" in text:
        raise BadDocument(f"{path.name}: this does not look like a text file.")

    text = text.replace("\r\n", "\n")
    parts = re.split(r"\n[ \t]*\n", text, maxsplit=1)
    if len(parts) != 2:
        raise BadDocument(f"{path.name}: there is no blank line after the groups.")
    header, body = parts
    fields = {}
    for line in header.splitlines():
        key, _, value = line.partition(":")
        key = key.strip()
        if key not in ("title", "groups") or key in fields:
            raise BadDocument(
                f"{path.name}: the top must be one title line and one groups line."
            )
        fields[key] = value.strip()
    groups = [g.strip() for g in fields.get("groups", "").split(",") if g.strip()]

    if not fields.get("title"):
        raise BadDocument(f"{path.name}: the title is missing.")
    if not groups:
        # Never fall back to "everyone": a forgotten line must not publish a secret.
        raise BadDocument(f"{path.name}: the groups allowed to read it are missing.")
    if not body.strip():
        raise BadDocument(f"{path.name}: there is no text.")
    return SourceFile(path.name, fields["title"], groups, body.strip())


def split_text(body: str, max_chars: int = 600) -> list[str]:
    """Pack whole paragraphs into chunks; split only what is too long."""
    chunks = []
    current = ""
    for separator, piece in _pieces(body, max_chars):
        if current and len(current) + len(separator) + len(piece) <= max_chars:
            current += separator + piece
        else:
            if current:
                chunks.append(current)
            current = piece
    if current:
        chunks.append(current)
    return chunks


def _pieces(body, max_chars):
    for paragraph in re.split(r"\n\s*\n", body.strip()):
        paragraph = " ".join(paragraph.split())
        if len(paragraph) <= max_chars:
            yield "\n\n", paragraph
            continue
        separator = "\n\n"
        for sentence in re.split(r"(?<=[.!?]) ", paragraph):
            for part in textwrap.wrap(sentence, max_chars, break_on_hyphens=False):
                yield separator, part
                separator = " "


def load(conn: psycopg.Connection, folder: Path, reset: bool = False) -> int:
    """Make the database match the folder. All or nothing."""
    sources = [parse(path) for path in sorted(folder.glob("*.md"))]
    if not sources:
        raise BadDocument(f"No documents found in {folder}.")

    with conn.transaction():
        known = {row[0] for row in conn.execute("SELECT id FROM groups")}
        for source in sources:
            unknown = sorted(set(source.groups) - known)
            if unknown:
                raise BadDocument(
                    f"{source.file_name}: unknown group: {', '.join(unknown)}."
                )

        keep = [] if reset else [source.file_name for source in sources]
        conn.execute("DELETE FROM documents WHERE file_name <> ALL(%s::text[])", (keep,))
        for source in sources:
            _load_one(conn, source)
    return len(sources)


def _load_one(conn, source):
    row = conn.execute(
        "UPDATE documents SET title = %s WHERE file_name = %s RETURNING id",
        (source.title, source.file_name),
    ).fetchone()
    if row is None:
        row = conn.execute(
            "INSERT INTO documents (file_name, title) VALUES (%s, %s) RETURNING id",
            (source.file_name, source.title),
        ).fetchone()
        for group in dict.fromkeys(source.groups):
            conn.execute(
                "INSERT INTO document_access (document_id, group_id) VALUES (%s, %s)",
                (row[0], group),
            )
    document_id = row[0]
    # A group taken out of the file must not get to read its new text.
    conn.execute(
        "DELETE FROM document_access"
        " WHERE document_id = %s AND group_id <> ALL(%s::text[])",
        (document_id, source.groups),
    )

    conn.execute("DELETE FROM chunks WHERE document_id = %s", (document_id,))
    for text in split_text(source.body):
        conn.execute(
            "INSERT INTO chunks (document_id, text, embedding, copied_groups)"
            " VALUES (%s, %s, %s::vector, ARRAY("
            "   SELECT group_id FROM document_access"
            "   WHERE document_id = %s ORDER BY group_id))",
            (document_id, text, to_sql(embed(text)), document_id),
        )


def main() -> int:
    parser = argparse.ArgumentParser(description="Load documents/ into the database.")
    parser.add_argument(
        "--reset", action="store_true", help="start over with the access in the files"
    )
    options = parser.parse_args()
    try:
        wait_ready(timeout_s=180)
        with psycopg.connect(ingest_dsn(), autocommit=True) as conn:
            count = load(conn, DOCUMENTS, reset=options.reset)
    except (BadDocument, EmbeddingError) as error:
        print(f"Nothing was loaded. {error}", file=sys.stderr)
        return 1
    print(f"{count} documents loaded.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
