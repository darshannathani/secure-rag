"""Settings, read from the environment, and the three demo users."""

import os
import secrets
from dataclasses import dataclass, field

DEMO_USERS = {
    "junior": "Junior employee",
    "hr": "HR partner",
    "executive": "Executive",
}


@dataclass(frozen=True)
class Settings:
    app_dsn: str = field(repr=False)
    leaky_dsn: str = field(repr=False)
    ingest_dsn: str = field(repr=False)
    jwt_secret: str = field(repr=False)
    anthropic_api_key: str | None = field(repr=False)
    claude_model: str
    embeddings_url: str
    min_similarity: float
    top_k: int = 5


def load_settings() -> Settings:
    env = os.environ
    host = env.get("DB_HOST", "db")

    # Fixed demo passwords, set in db/02_accounts.sql. The database port is
    # never published outside Docker.
    def dsn(account: str) -> str:
        return f"postgresql://rag_{account}:demo-{account}@{host}/rag"

    return Settings(
        app_dsn=dsn("app"),
        leaky_dsn=dsn("leaky"),
        ingest_dsn=dsn("ingest"),
        jwt_secret=env.get("JWT_SECRET") or secrets.token_hex(32),
        anthropic_api_key=env.get("ANTHROPIC_API_KEY") or None,
        claude_model=env.get("CLAUDE_MODEL") or "claude-opus-5-6",
        embeddings_url=env.get("EMBEDDINGS_URL") or "http://embeddings",
        # Unrelated questions score up to about 0.13 on the sample documents, and
        # the weakest match the demo relies on scores about 0.26.
        min_similarity=float(env.get("MIN_SIMILARITY") or 0.20),
    )
