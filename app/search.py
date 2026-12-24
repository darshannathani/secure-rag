"""Finds the chunks closest in meaning to a question, in two versions.

secure  Postgres hides every chunk the user may not read (db/03_rule.sql).
        The SQL below contains no permission filter, so there is none to forget.
leaky   DELIBERATELY INSECURE, for comparison. The database account sees every
        chunk, and the app has to remember to filter.
"""

from dataclasses import dataclass
from typing import Literal

import psycopg
from psycopg_pool import ConnectionPool

from app.config import Settings
from app.embed import embed, to_sql

Version = Literal["secure", "leaky"]

# <=> is cosine distance, so 1 - distance is similarity.
SEARCH_SQL = """
SELECT c.id, c.document_id, d.title, c.text
FROM chunks c
JOIN documents d ON d.id = c.document_id
WHERE 1 - (c.embedding <=> %(vector)s::vector) >= %(min_similarity)s
"""

CLOSEST_FIRST = """
ORDER BY c.embedding <=> %(vector)s::vector, c.id
LIMIT %(top_k)s
"""

# DELIBERATELY INSECURE: relies on being remembered, and on a copy of the
# access list that goes stale.
LEAKY_FILTER = "AND c.copied_groups && %(groups)s"


@dataclass(frozen=True)
class Chunk:
    id: int
    document_id: int
    title: str
    text: str


class Searcher:
    def __init__(self, settings: Settings, pool_size: int = 4, timeout_s: float = 5):
        self._settings = settings
        self._pools = {
            version: ConnectionPool(
                dsn, min_size=1, max_size=pool_size, timeout=timeout_s, open=True
            )
            for version, dsn in (
                ("secure", settings.app_dsn),
                ("leaky", settings.leaky_dsn),
            )
        }

    def close(self) -> None:
        for pool in self._pools.values():
            pool.close()

    def is_ready(self) -> bool:
        try:
            for pool in self._pools.values():
                with pool.connection() as conn:
                    conn.execute("SELECT 1")
        except psycopg.OperationalError:
            return False
        return True

    def search(
        self,
        user_id: str | None,
        question: str,
        version: Version,
        forget_filter: bool = False,
    ) -> list[Chunk]:
        params = {
            "vector": to_sql(embed(question)),
            "min_similarity": self._settings.min_similarity,
            "top_k": self._settings.top_k,
        }
        # One transaction: who is asking, the search, and the audit row. The
        # user is forgotten when it ends, before the connection is reused.
        with self._pools[version].connection() as conn, conn.transaction():
            if version == "secure":
                chunks = self._secure(conn, user_id, params)
            else:
                chunks = self._leaky(conn, user_id, params, forget_filter)
            conn.execute(
                "INSERT INTO audit_log (user_id, version, question, chunk_ids)"
                " VALUES (%s, %s, %s, %s::int[])",
                (user_id or "", version, question, [chunk.id for chunk in chunks]),
            )
        return chunks

    def _secure(self, conn, user_id, params):
        if user_id is not None:
            # true = for this transaction only
            conn.execute("SELECT set_config('app.user_id', %s, true)", (user_id,))
        return _chunks(conn.execute(SEARCH_SQL + CLOSEST_FIRST, params))

    def _leaky(self, conn, user_id, params, forget_filter):
        """DELIBERATELY INSECURE. Do not copy."""
        if forget_filter:
            return _chunks(conn.execute(SEARCH_SQL + CLOSEST_FIRST, params))
        groups = [
            row[0]
            for row in conn.execute(
                "SELECT group_id FROM user_groups WHERE user_id = %s", (user_id,)
            )
        ]
        return _chunks(
            conn.execute(
                SEARCH_SQL + LEAKY_FILTER + CLOSEST_FIRST, {**params, "groups": groups}
            )
        )


def _chunks(rows) -> list[Chunk]:
    return [Chunk(*row) for row in rows]
