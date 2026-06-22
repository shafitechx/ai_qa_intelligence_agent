from datetime import datetime
from typing import Optional
from uuid import uuid4

from sqlalchemy import Boolean, DateTime, Float, Integer, JSON, String, Text, UniqueConstraint
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column



class Base(DeclarativeBase):
    pass


class QAReport(Base):
    __tablename__ = "qa_reports"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    ticket_id: Mapped[str] = mapped_column(String(50), index=True)
    parent_ticket_id: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    report_md: Mapped[str] = mapped_column(Text, default="")
    report_json: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    acceptance_criteria_parsed: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    unleash_flags: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)
    ticket_title: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)          # Jira ticket title
    qmetry_folder_id: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)          # QMetry folder for this ticket
    qmetry_folder_name: Mapped[Optional[str]] = mapped_column(String(400), nullable=True)    # e.g. "BT-9557 [CT] title"
    provider: Mapped[str] = mapped_column(String(20), default="")
    jira_pushed: Mapped[bool] = mapped_column(Boolean, default=False)
    jira_comment_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    jira_posted_to: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)
    duration_seconds: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    input_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    output_tokens: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    cost_usd: Mapped[Optional[float]] = mapped_column(Float, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class QATestFeedback(Base):
    __tablename__ = "qa_test_feedback"
    __table_args__ = (
        UniqueConstraint("report_id", "layer", "category", "test_index", name="uq_feedback_per_test"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    report_id: Mapped[str] = mapped_column(String(36), index=True)
    layer: Mapped[str] = mapped_column(String(20))       # "frontend" | "backend"
    category: Mapped[str] = mapped_column(String(20))    # "positive" | "negative" | "edge_cases"
    test_index: Mapped[int] = mapped_column(Integer)
    test_text: Mapped[str] = mapped_column(Text, default="")
    rating: Mapped[str] = mapped_column(String(10))      # "up" | "down"
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class QATestReview(Base):
    """Per-test-case review decision — replaces QATestFeedback for v1.0 workflow."""
    __tablename__ = "qa_test_review"
    __table_args__ = (
        UniqueConstraint("report_id", "layer", "category", "test_index", name="uq_review_per_test"),
    )

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    report_id: Mapped[str] = mapped_column(String(36), index=True)
    layer: Mapped[str] = mapped_column(String(20))         # frontend | backend
    category: Mapped[str] = mapped_column(String(20))      # positive | negative | edge_cases
    test_index: Mapped[int] = mapped_column(Integer)
    test_text: Mapped[str] = mapped_column(Text, default="")
    maps_to_ac: Mapped[Optional[list]] = mapped_column(JSON, nullable=True)    # ["AC 1", "AC 2"]
    status: Mapped[str] = mapped_column(String(30), default="pending")         # pending|approved|needs_clarification|rejected
    automation_candidate: Mapped[bool] = mapped_column(Boolean, default=False)
    automation_hint: Mapped[str] = mapped_column(String(20), default="")       # api|ui|db|manual
    clarification_note: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    qmetry_test_id: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    qmetry_pushed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    reviewed_by: Mapped[str] = mapped_column(String(100), default="")
    reviewed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class LLMProvider(Base):
    """A configurable LLM provider. Exactly one row is active and used by the engine.

    provider_type drives the engine path:
      'openai'    → OpenAI-compatible (OpenAI, Groq, Together, OpenRouter, Ollama, …) via base_url
      'anthropic' → Anthropic native SDK
    """
    __tablename__ = "llm_provider"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(100))                 # display name, e.g. "Groq"
    provider_type: Mapped[str] = mapped_column(String(20), default="openai")  # openai | anthropic
    base_url: Mapped[str] = mapped_column(String(300), default="")  # e.g. https://api.groq.com/openai/v1
    api_key: Mapped[str] = mapped_column(Text, default="")
    model: Mapped[str] = mapped_column(String(150), default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    input_price: Mapped[float] = mapped_column(Float, default=0.0)   # USD per 1M input tokens
    output_price: Mapped[float] = mapped_column(Float, default=0.0)  # USD per 1M output tokens
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class QAPromptVersion(Base):
    """Version history of the QA system prompt. The active row mirrors config/system_prompt.txt."""
    __tablename__ = "qa_prompt_version"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    version_no: Mapped[int] = mapped_column(Integer, index=True)
    prompt_text: Mapped[str] = mapped_column(Text)
    note: Mapped[str] = mapped_column(Text, default="")
    is_active: Mapped[bool] = mapped_column(Boolean, default=False)
    created_by: Mapped[str] = mapped_column(String(100), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class GitHubRepo(Base):
    __tablename__ = "github_repos"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    name: Mapped[str] = mapped_column(String(200), unique=True)
    display_name: Mapped[str] = mapped_column(String(200), default="")
    collection: Mapped[str] = mapped_column(String(50))  # github_backend | github_frontend
    branch: Mapped[str] = mapped_column(String(100), default="main")
    is_indexed: Mapped[bool] = mapped_column(Boolean, default=False)
    last_indexed_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    chunks_indexed: Mapped[int] = mapped_column(Integer, default=0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class IndexJob(Base):
    __tablename__ = "index_jobs"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    source: Mapped[str] = mapped_column(String(50))  # github | confluence | jira | qa_docs
    repo_name: Mapped[Optional[str]] = mapped_column(String(200), nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="pending")  # pending|running|done|failed
    chunks_indexed: Mapped[int] = mapped_column(Integer, default=0)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    started_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[Optional[datetime]] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)


class AppCredential(Base):
    """Tier-2 connection credential (Jira/Confluence/GitHub/Qdrant), key/value.

    `key` matches the .env variable name (e.g. "JIRA_API_TOKEN"); `value` is
    Fernet-encrypted at rest (see app/security/crypto.py). These overlay the
    `settings` singleton at startup, so the rest of the app keeps reading
    settings.* unchanged. Tier-1 infra config (POSTGRES_URL, etc.) stays in .env.
    """
    __tablename__ = "app_credential"

    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[str] = mapped_column(Text, default="")        # encrypted
    updated_by: Mapped[str] = mapped_column(String(100), default="")
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


class WebhookEvent(Base):
    __tablename__ = "webhook_events"

    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=lambda: str(uuid4()))
    ticket_id: Mapped[str] = mapped_column(String(50), index=True)
    event_type: Mapped[str] = mapped_column(String(100), default="")
    ticket_status: Mapped[str] = mapped_column(String(100), default="")
    processed: Mapped[bool] = mapped_column(Boolean, default=False)
    processing_error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    payload: Mapped[Optional[dict]] = mapped_column(JSON, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
