"""Runtime settings. Everything stays on this machine."""

from __future__ import annotations

import os
from pathlib import Path

HOST = "127.0.0.1"
PORT = int(os.environ.get("COST_ANALYZER_PORT", "8000"))


def data_dir() -> Path:
    """Directory holding the SQLite database (``~/.cost-analyzer`` by default)."""
    path = Path(os.environ.get("COST_ANALYZER_DATA_DIR", Path.home() / ".cost-analyzer"))
    path.mkdir(mode=0o700, parents=True, exist_ok=True)
    return path


def database_url() -> str:
    return os.environ.get("COST_ANALYZER_DB_URL", f"sqlite:///{data_dir() / 'data.db'}")


FRONTEND_DIST = Path(__file__).resolve().parents[2] / "frontend" / "dist"
MAX_UPLOAD_BYTES = 20 * 1024 * 1024
OLLAMA_URL = os.environ.get("COST_ANALYZER_OLLAMA_URL", "http://127.0.0.1:11434")
