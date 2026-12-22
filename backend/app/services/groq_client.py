"""Shared Groq JSON chat-completion client."""

import json
import os
import re
import time
from pathlib import Path
from typing import Any, Dict, Optional

import httpx
from dotenv import load_dotenv

_ENV_PATHS = (
    Path(__file__).resolve().parents[2] / ".env",
    Path(__file__).resolve().parents[3] / ".env",
)
_ENV_MTIMES: Dict[Path, float] = {}

for _env_path in _ENV_PATHS:
    if _env_path.is_file():
        _ENV_MTIMES[_env_path] = _env_path.stat().st_mtime
        load_dotenv(_env_path, override=True)
load_dotenv(override=True)


def reload_env_if_changed() -> None:
    """Reload .env files only if their modification time changed on disk."""
    for env_path in _ENV_PATHS:
        try:
            if not env_path.is_file():
                continue
            mtime = env_path.stat().st_mtime
            if _ENV_MTIMES.get(env_path) != mtime:
                _ENV_MTIMES[env_path] = mtime
                load_dotenv(env_path, override=True)
        except OSError:
            continue


class GroqClientError(RuntimeError):
    """Raised when Groq LLM is unconfigured, unreachable, or returns invalid JSON."""


def _rate_limit_wait_seconds(resp: httpx.Response) -> float:
    header_val = resp.headers.get("retry-after")
    if header_val:
        try:
            return min(max(float(header_val) + 1.0, 2.0), 30.0)
        except ValueError:
            pass
    match = re.search(r"try again in\s*([0-9.]+)s", resp.text, re.IGNORECASE)
    if match:
        return min(max(float(match.group(1)) + 2.0, 2.0), 30.0)
    return 15.0


def clean_api_key(raw: str) -> str:
    """Normalize an API key and treat placeholder strings like <your_key> as unset."""
    cleaned = (raw or "").strip().strip('"').strip("'")
    if cleaned.startswith("<") and cleaned.endswith(">"):
        return ""
    return cleaned


def is_rate_limit_error(message: Any) -> bool:
    """Return True when an error string indicates Groq rate/token/quota exhaustion."""
    text = str(message or "").lower()
    if not text:
        return False
    markers = (
        "429",
        "413",
        "rate_limit",
        "rate limit",
        "tokens per minute",
        "tokens per day",
        "requests per minute",
        "requests per day",
        "tpm",
        "tpd",
        "rpd",
        "quota",
        "too large for model",
    )
    return any(marker in text for marker in markers)


def format_rate_limit_notice(stage: str, error_detail: Any) -> str:
    """Create a user-facing notification when Groq API rate/token limits are hit."""
    detail = str(error_detail or "").strip()
    if len(detail) > 260:
        detail = detail[:260] + "..."
    return f"[{stage}] Groq API limit reached: {detail}"


def call_groq_json(
    system_prompt: str,
    user_prompt: str,
    *,
    temperature: float = 0.1,
    timeout: float = 60.0,
    model_override: Optional[str] = None,
    api_key_override: Optional[str] = None,
) -> Dict[str, Any]:
    """Calls Groq chat completions API requesting JSON output and returns parsed dict."""
    reload_env_if_changed()
    api_key = clean_api_key(api_key_override or "") or clean_api_key(os.getenv("GROQ_API_KEY", ""))
    if not api_key:
        raise GroqClientError("GROQ_API_KEY is not configured.")

    model = (model_override or os.getenv("GROQ_MODEL", "llama-3.3-70b-versatile")).strip()
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    payload: Dict[str, Any] = {
        "model": model,
        "messages": [
            {"role": "system", "content": system_prompt},
            {"role": "user", "content": user_prompt},
        ],
        "response_format": {"type": "json_object"},
        "temperature": temperature,
        "max_completion_tokens": 8192,
    }
    if "gpt-oss" in model.lower():
        payload["reasoning_effort"] = "low"

    for attempt in range(3):
        try:
            resp = httpx.post(
                "https://api.groq.com/openai/v1/chat/completions",
                headers=headers,
                json=payload,
                timeout=timeout,
            )
        except Exception as exc:
            raise GroqClientError(f"Groq API request failed: {exc}") from exc

        if resp.status_code == 429 and attempt < 2:
            time.sleep(_rate_limit_wait_seconds(resp))
            continue
        if resp.status_code == 400 and "json_validate_failed" in resp.text and attempt < 2:
            continue
        break

    if resp.status_code != 200:
        raise GroqClientError(f"Groq API returned {resp.status_code}: {resp.text}")

    try:
        body = resp.json()
        content = body["choices"][0]["message"]["content"]
        parsed = json.loads(content)
    except Exception as exc:
        raise GroqClientError(f"Invalid JSON payload returned by Groq: {exc}") from exc

    if not isinstance(parsed, dict):
        raise GroqClientError("Groq response JSON root must be an object.")

    usage = body.get("usage")
    if isinstance(usage, dict) and "_usage" not in parsed:
        parsed["_usage"] = usage

    return parsed
