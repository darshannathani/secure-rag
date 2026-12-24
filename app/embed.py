"""Text to vectors, using the embeddings container."""

import time
from functools import lru_cache

import httpx

from app.config import load_settings

DIMENSIONS = 384


class EmbeddingError(Exception):
    """The embedding service is unavailable or gave an unusable reply."""


def embed(text: str) -> list[float]:
    return list(_embed(load_settings().embeddings_url, text))


@lru_cache(maxsize=2048)
def _embed(url: str, text: str) -> tuple[float, ...]:
    try:
        # truncate: the model reads about 250 words and ignores the rest.
        reply = httpx.post(
            f"{url}/embed", json={"inputs": text, "truncate": True}, timeout=10
        )
        reply.raise_for_status()
        vector = reply.json()[0]
    except (httpx.HTTPError, ValueError, LookupError) as error:
        raise EmbeddingError("The embedding service is unavailable.") from error
    if len(vector) != DIMENSIONS:
        raise EmbeddingError(f"Expected {DIMENSIONS} numbers, got {len(vector)}.")
    return tuple(vector)


def wait_ready(timeout_s: float = 60) -> None:
    url = load_settings().embeddings_url
    deadline = time.monotonic() + timeout_s
    while True:
        try:
            httpx.get(f"{url}/health", timeout=2).raise_for_status()
            return
        except httpx.HTTPError as error:
            if time.monotonic() >= deadline:
                raise EmbeddingError(
                    "The embedding service did not become ready."
                ) from error
            time.sleep(0.25)


def to_sql(vector: list[float]) -> str:
    """pgvector's text form: [1,2,3]"""
    return "[" + ",".join(map(str, vector)) + "]"
