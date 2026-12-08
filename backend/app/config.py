"""Application settings, read from environment variables (or a .env file)."""

from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # --- Storage -------------------------------------------------------------
    database_url: str = "postgresql+psycopg://docqa:docqa@localhost:5432/docqa"
    upload_dir: Path = Path("./data/uploads")
    max_upload_mb: int = 50

    # --- Embeddings & reranking (local ONNX models via fastembed) -------------
    embedding_model: str = "BAAI/bge-small-en-v1.5"
    embedding_dim: int = 384
    reranker_model: str = "Xenova/ms-marco-MiniLM-L-6-v2"
    model_cache_dir: Path | None = None

    # --- Chunking ------------------------------------------------------------
    chunk_size: int = 900  # characters
    chunk_overlap: int = 150

    # --- Retrieval -----------------------------------------------------------
    vector_top_k: int = 25
    keyword_top_k: int = 25
    rrf_k: int = 60  # Reciprocal Rank Fusion constant
    rerank_candidates: int = 20  # fused candidates passed to the cross-encoder
    final_top_k: int = 6  # passages given to the LLM
    min_rerank_score: float = 0.02  # drop passages the reranker finds irrelevant

    # --- OCR -----------------------------------------------------------------
    ocr_enabled: bool = True
    ocr_min_chars: int = 40  # pages with less extractable text than this get OCR'd
    ocr_dpi: int = 300
    ocr_language: str = "eng"

    # --- LLM (Claude) --------------------------------------------------------
    anthropic_api_key: str | None = None
    llm_model: str = "claude-opus-5-5"
    llm_effort: str = "medium"  # low | medium | high | xhigh | max
    llm_max_tokens: int = 16000
    llm_refusal_fallback: bool = True  # server-side fallback model on a policy refusal
    history_turns: int = 6  # previous messages used to resolve follow-up questions

    @property
    def llm_enabled(self) -> bool:
        return bool(self.anthropic_api_key)


@lru_cache
def get_settings() -> Settings:
    return Settings()
