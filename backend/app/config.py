import os
from dataclasses import dataclass
from dotenv import load_dotenv

load_dotenv()


def _default_db_path() -> str:
    explicit = os.getenv("DATABASE_PATH", "").strip()
    if explicit:
        return explicit
    return "/tmp/assessment.db" if os.getenv("VERCEL") else "./data/assessment.db"


@dataclass
class Settings:
    local_base_url: str = os.getenv("LOCAL_BASE_URL", "http://localhost:11434/v1")
    local_api_key: str = os.getenv("LOCAL_API_KEY", "ollama")
    local_model: str = os.getenv("LOCAL_MODEL", "qwen2.5:7b-instruct")
    hosted_api_key: str = os.getenv("HOSTED_API_KEY", "")
    hosted_base_url: str = os.getenv("HOSTED_BASE_URL", "https://api.openai.com/v1")
    hosted_model: str = os.getenv("HOSTED_MODEL", "gpt-4o-mini")
    database_path: str = _default_db_path()
    timeout_seconds: float = float(os.getenv("REQUEST_TIMEOUT_SECONDS", "30"))
    max_input_chars: int = int(os.getenv("MAX_INPUT_CHARS", "12000"))
    max_steps: int = int(os.getenv("MAX_STEPS", "4"))
    max_retries: int = int(os.getenv("MAX_RETRIES", "2"))
    # Supported values: "json_schema" (default), "gbnf" (grammar constraint via extra_body), "json_object"
    json_constraint_mode: str = os.getenv("JSON_CONSTRAINT_MODE", "json_schema").strip().lower()


settings = Settings()
