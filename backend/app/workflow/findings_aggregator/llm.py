import os
from pathlib import Path

from dotenv import load_dotenv
from langchain_groq import ChatGroq

from .schemas import ConsolidatedRCAReport

for _env_path in (
    Path(__file__).resolve().parents[3] / ".env",
    Path(__file__).resolve().parents[4] / ".env",
    None,
):
    load_dotenv(_env_path, override=False)


def get_structured_aggregator_llm():
    """Creates the structured Groq LLM client using environment configuration."""
    api_key = os.getenv("GROQ_API_KEY", "").strip().strip('"').strip("'")
    model = os.getenv("GROQ_MODEL", "openai/gpt-oss-120b").strip()
    llm = ChatGroq(
        model=model,
        temperature=0,
        api_key=api_key,
    )
    return llm.with_structured_output(
        ConsolidatedRCAReport,
        method="json_schema",
    )
