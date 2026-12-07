from pydantic_settings import BaseSettings, SettingsConfigDict
from pydantic import Field


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Anthropic
    anthropic_api_key: str = ""
    claude_model: str = "claude-sonnet-4-6"

    # Groq (free — used when GROQ_API_KEY is set, takes priority over Anthropic)
    groq_api_key: str = ""
    groq_model: str = "llama-3.3-70b-versatile"

    # Embeddings (fastembed — no API key required)
    fastembed_model: str = "BAAI/bge-small-en-v1.5"
    fastembed_dimensions: int = 384

    # Jira
    # Tier-2 connection credentials default to "" — they are stored in the DB
    # (app_credential table) and overlaid onto this singleton at startup. .env
    # is only a fallback / one-time seed source. See app/qa_engine/credentials.py.
    jira_url: str = ""
    jira_email: str = ""
    jira_api_token: str = ""
    jira_webhook_secret: str = ""
    jira_trigger_statuses: str = "Ready For QA,QA Review,Development Complete"

    # Confluence
    confluence_url: str = ""
    confluence_api_token: str = ""  # defaults to jira token

    # GitHub
    github_pat: str = ""
    github_backend_repo: str = ""
    github_frontend_repo: str = ""
    github_qa_repo: str = ""

    # Code retrieval mode:
    #   "live"   → read code straight from GitHub per ticket (always fresh, READ-ONLY).
    #   "qdrant" → use the pre-indexed github_backend/github_frontend vector collections
    #              (the old clone-and-embed path; kept for fallback).
    code_retrieval_mode: str = "live"
    live_code_max_files: int = 6          # files fetched per repo per ticket
    live_code_max_searches: int = 3       # code-search calls per repo (rate-limit budget)
    live_code_file_char_limit: int = 3000 # chars kept per fetched file (parity with old chunks)
    live_code_search_delay: float = 2.0   # seconds between GitHub code-search calls
                                          # (search has a strict secondary concurrency limit)

    # Qdrant
    # Set QDRANT_PATH for local file mode (no server/Docker needed).
    # Leave empty to use QDRANT_URL (server mode) instead.
    qdrant_path: str = ""
    qdrant_url: str = "http://localhost:6333"
    qdrant_api_key: str = ""

    # PostgreSQL
    postgres_url: str = "postgresql+asyncpg://postgres:password@localhost:5432/qa_intelligence"

    # Redis
    redis_url: str = "redis://localhost:6379/0"

    # App
    app_env: str = "development"
    app_port: int = 8000
    log_level: str = "INFO"

    # Web dashboard
    admin_password: str = "admin"
    secret_key: str = "change-me-in-production"

    # Security
    allowed_origins: str = ""          # Comma-separated allowed CORS origins; empty = localhost only
    qa_api_key: str = ""               # If set, required as X-API-Key header on POST /qa/analyze
    credential_enc_key: str = ""       # Source for encrypting DB-stored credentials; falls back to secret_key

    # QMetry
    qmetry_api_key: str = ""
    qmetry_project_key: str = "BT"
    qmetry_folder_id: int = 0          # Default folder ID for AI-generated test cases

    @property
    def trigger_statuses(self) -> list[str]:
        return [s.strip() for s in self.jira_trigger_statuses.split(",")]

    @property
    def effective_confluence_token(self) -> str:
        return self.confluence_api_token or self.jira_api_token


settings = Settings()  # type: ignore[call-arg]
