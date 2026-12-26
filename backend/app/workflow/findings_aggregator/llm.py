import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_groq import ChatGroq

from app.services.groq_client import clean_api_key, reload_env_if_changed

from .schemas import ConsolidatedRCAReport

for _env_path in (
    Path(__file__).resolve().parents[3] / ".env",
    Path(__file__).resolve().parents[4] / ".env",
    None,
):
    load_dotenv(_env_path, override=True)


def get_structured_aggregator_llm(
    api_key_override: str | None = None,
    model_override: str | None = None,
):
    """Creates the structured Groq LLM client using environment configuration."""
    reload_env_if_changed()
    api_key = (
        clean_api_key(api_key_override or "")
        or clean_api_key(os.getenv("AGGREGATOR_GROQ_API_KEY", ""))
        or clean_api_key(os.getenv("GROQ_API_KEY", ""))
    )
    model = (
        (model_override or "").strip()
        or os.getenv("AGGREGATOR_GROQ_MODEL", "").strip()
        or os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
    )
    llm_kwargs = {
        "model": model,
        "temperature": 0,
        "max_tokens": 8192,
        "api_key": api_key,
    }
    if "gpt-oss" in model.lower():
        llm_kwargs["reasoning_effort"] = "low"

    llm = ChatGroq(**llm_kwargs)
    return llm.with_structured_output(
        ConsolidatedRCAReport,
        method="json_schema",
    )
