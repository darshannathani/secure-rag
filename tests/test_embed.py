"""The embedding service, through app/embed.py."""

import time

import httpx
import pytest

from app import embed as embed_module
from app.embed import EmbeddingError, embed, to_sql, wait_ready


def dot(a, b):
    return sum(x * y for x, y in zip(a, b))


def test_vector_has_384_numbers_and_unit_length():
    vector = embed("The office opens in May.")
    assert len(vector) == 384
    assert dot(vector, vector) == pytest.approx(1, abs=1e-3)


def test_similar_text_scores_higher_than_unrelated():
    deal = embed("The company is buying a competitor")
    assert dot(deal, embed("We plan an acquisition")) > dot(
        deal, embed("How do volcanoes form?")
    )


def test_text_longer_than_the_model_reads_is_accepted():
    assert len(embed("word " * 1000)) == 384


def test_service_down_raises_embedding_error(monkeypatch):
    monkeypatch.setenv("EMBEDDINGS_URL", "http://127.0.0.1:9")
    start = time.monotonic()
    with pytest.raises(EmbeddingError):
        embed("anything")
    with pytest.raises(EmbeddingError):
        wait_ready(timeout_s=1)
    assert time.monotonic() - start < 5


@pytest.mark.parametrize("reply", [[[0.1, 0.2, 0.3]], [], {"error": "no"}])
def test_unexpected_reply_raises_embedding_error(monkeypatch, reply):
    def fake_post(url, **kwargs):
        return httpx.Response(200, json=reply, request=httpx.Request("POST", url))

    monkeypatch.setattr(embed_module.httpx, "post", fake_post)
    with pytest.raises(EmbeddingError):
        embed(f"never embedded before: {reply}")


def test_to_sql():
    assert to_sql([1.0, -0.5]) == "[1.0,-0.5]"
