"""Local embedding and reranking models (ONNX via fastembed, no GPU or torch).

Models are downloaded on first use and cached; both loaders are memoised so
each process holds a single copy.
"""

from __future__ import annotations

import math
import threading
from functools import lru_cache

from app.config import get_settings

_lock = threading.Lock()  # ONNX sessions are shared across request threads


@lru_cache
def _embedder():
    from fastembed import TextEmbedding  # noqa: PLC0415

    s = get_settings()
    return TextEmbedding(
        model_name=s.embedding_model,
        cache_dir=str(s.model_cache_dir) if s.model_cache_dir else None,
    )


@lru_cache
def _reranker():
    from fastembed.rerank.cross_encoder import TextCrossEncoder  # noqa: PLC0415

    s = get_settings()
    return TextCrossEncoder(
        model_name=s.reranker_model,
        cache_dir=str(s.model_cache_dir) if s.model_cache_dir else None,
    )


def embed_documents(texts: list[str], batch_size: int = 64) -> list[list[float]]:
    with _lock:
        return [v.tolist() for v in _embedder().embed(texts, batch_size=batch_size)]


def embed_query(text: str) -> list[float]:
    # query_embed applies the model's query instruction prefix (BGE uses one).
    with _lock:
        return next(iter(_embedder().query_embed(text))).tolist()


def rerank(query: str, passages: list[str]) -> list[float]:
    """Cross-encoder relevance of each passage to the query, squashed to 0..1."""
    if not passages:
        return []
    with _lock:
        logits = list(_reranker().rerank(query, passages))
    return [1.0 / (1.0 + math.exp(-float(x))) for x in logits]


def warm_up() -> None:
    """Load both models (downloads them on first run)."""
    embed_query("warm up")
    rerank("warm up", ["warm up"])
