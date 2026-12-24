"""Removes a group's access to a document.

    python -m app.access remove ma-plan.md executives

This changes only document_access. The secure version obeys it on the next
question. The leaky version keeps using its stale copy until the documents
are loaded again.
"""

import argparse
import sys

import psycopg

from app.config import load_settings


def remove_access(conn: psycopg.Connection, file_name: str, group: str) -> bool:
    """False if that group had no access to begin with."""
    result = conn.execute(
        "DELETE FROM document_access USING documents"
        " WHERE documents.id = document_access.document_id"
        " AND documents.file_name = %s AND document_access.group_id = %s",
        (file_name, group),
    )
    return result.rowcount == 1


def main() -> int:
    parser = argparse.ArgumentParser(description="Change who can read a document.")
    parser.add_argument("action", choices=["remove"])
    parser.add_argument("file_name")
    parser.add_argument("group")
    options = parser.parse_args()
    with psycopg.connect(load_settings().ingest_dsn, autocommit=True) as conn:
        removed = remove_access(conn, options.file_name, options.group)
    if not removed:
        print(f"{options.group} has no access to {options.file_name}.", file=sys.stderr)
        return 1
    print(f"{options.group} can no longer read {options.file_name}.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
