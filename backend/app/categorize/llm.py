"""Optional local LLM fallback via Ollama (off by default, spec section 5 step 5).

Only talks to the Ollama server on this machine. If Ollama is not running, slow, or
answers with something unusable, the categorizer simply leaves rows uncategorized.
"""

from __future__ import annotations

import json
import logging

import httpx

from .. import config

LLM_CONFIDENCE = 0.6
TIMEOUT_SECONDS = 10.0
BATCH_SIZE = 40

log = logging.getLogger(__name__)


def _is_local(url: str) -> bool:
    host = httpx.URL(url).host
    return host in {"127.0.0.1", "localhost", "::1"}


def status(model: str) -> dict[str, object]:
    if not _is_local(config.OLLAMA_URL):
        return {"available": False, "reason": "Ollama URL is not local; refusing to connect."}
    try:
        response = httpx.get(f"{config.OLLAMA_URL}/api/tags", timeout=2.0)
        response.raise_for_status()
        models = [m.get("name", "") for m in response.json().get("models", [])]
    except (httpx.HTTPError, ValueError) as exc:
        return {
            "available": False,
            "reason": f"Ollama is not reachable ({exc.__class__.__name__}).",
        }
    return {"available": True, "models": models, "model_installed": model in models}


def suggest(merchants: list[str], category_paths: list[str], model: str) -> dict[str, str]:
    """Ask Ollama for a category per merchant. Returns ``{merchant: "Top > Sub"}``."""
    if not merchants or not _is_local(config.OLLAMA_URL):
        return {}
    allowed = set(category_paths)
    result: dict[str, str] = {}
    for start in range(0, len(merchants), BATCH_SIZE):
        batch = merchants[start : start + BATCH_SIZE]
        prompt = (
            "You categorize bank transactions. For each merchant name, pick exactly one "
            "category from this list, or null if unsure.\n"
            f"Categories: {json.dumps(category_paths, ensure_ascii=False)}\n"
            f"Merchants: {json.dumps(batch, ensure_ascii=False)}\n"
            'Answer only with JSON: {"MERCHANT": "Category > Subcategory" or null, ...}'
        )
        try:
            response = httpx.post(
                f"{config.OLLAMA_URL}/api/generate",
                json={"model": model, "prompt": prompt, "format": "json", "stream": False},
                timeout=TIMEOUT_SECONDS,
            )
            response.raise_for_status()
            answer = json.loads(response.json().get("response", "{}"))
        except (httpx.HTTPError, ValueError) as exc:
            log.info("Ollama unavailable, skipping LLM step: %s", exc)
            return result
        if not isinstance(answer, dict):
            continue
        for merchant, path in answer.items():
            if merchant in batch and isinstance(path, str) and path in allowed:
                result[merchant] = path
    return result
