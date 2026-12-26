"""Runtime configuration, read from the environment with safe demo defaults."""
from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


def _int(name: str, default: int) -> int:
    try:
        return int(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    database_url: str = field(
        default_factory=lambda: os.environ.get(
            "DATABASE_URL", "postgresql://helpdesk:helpdesk@localhost:5432/helpdesk"
        )
    )
    policies_dir: Path = field(default_factory=lambda: Path(os.environ.get("POLICIES_DIR", ROOT / "policies")))
    top_k: int = field(default_factory=lambda: _int("RETRIEVAL_TOP_K", 4))
    # Below this cosine similarity the agent treats the corpus as not covering the question.
    min_relevance: float = field(default_factory=lambda: _float("RETRIEVAL_MIN_RELEVANCE", 0.47))
    # Guardrail thresholds
    injection_block_score: float = field(default_factory=lambda: _float("INJECTION_BLOCK_SCORE", 3.0))
    mcp_timeout_seconds: float = field(default_factory=lambda: _float("MCP_TIMEOUT_SECONDS", 20.0))
    # Optional LLM composer. Unset in the public demo on purpose: no paid API is used.
    llm_provider: str = field(default_factory=lambda: os.environ.get("LLM_PROVIDER", "").strip().lower())
    llm_model: str = field(default_factory=lambda: os.environ.get("LLM_MODEL", "").strip())
    llm_api_key: str = field(default_factory=lambda: os.environ.get("LLM_API_KEY", "").strip())
    demo_mode: bool = field(default_factory=lambda: os.environ.get("DEMO_MODE", "1") == "1")


settings = Settings()
