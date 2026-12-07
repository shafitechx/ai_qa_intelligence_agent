"""
LLM provider registry — fully DB-driven and dynamic.

Any OpenAI-compatible provider (OpenAI, Groq, Together, Fireworks, OpenRouter,
Mistral, DeepSeek, xAI, Ollama, LM Studio, …) is supported by storing its
base_url + key + model. Anthropic uses its native SDK. The engine reads the
active provider fresh on every analysis, so switching is live (no restart).

On first use, the table is seeded from any GROQ_API_KEY / ANTHROPIC_API_KEY in
.env so the system keeps working without manual setup.
"""
import structlog

log = structlog.get_logger()


def _mask(key: str) -> str:
    if not key:
        return ""
    if len(key) <= 10:
        return "•" * len(key)
    dots = len(key) - 8
    if dots > 48:           # cap very long keys (e.g. Anthropic) to ~56 chars displayed
        dots = 48
    return key[:4] + "•" * dots + key[-4:]


def _summary(p) -> dict:
    """Provider dict for the UI — key decrypted then masked."""
    from app.security.crypto import decrypt
    key = decrypt(p.api_key)
    return {
        "id":            p.id,
        "name":          p.name,
        "provider_type": p.provider_type,
        "base_url":      p.base_url,
        "api_key_masked": _mask(key),
        "has_key":       bool(key),
        "model":         p.model,
        "is_active":     p.is_active,
        "input_price":   p.input_price,
        "output_price":  p.output_price,
    }


async def _seed_from_env(db) -> None:
    """Seed providers from .env keys on first run, and encrypt any legacy
    plaintext keys in place (one-time migration). API keys are stored
    Fernet-encrypted at rest — see app/security/crypto.py."""
    from sqlalchemy import select, func
    from app.db.models import LLMProvider
    from app.security.crypto import encrypt
    from app.config import settings

    count = (await db.execute(select(func.count()).select_from(LLMProvider))).scalar_one()
    if count:
        await _encrypt_legacy_keys(db)
        return

    seeded = []
    if getattr(settings, "groq_api_key", ""):
        seeded.append(LLMProvider(
            name="Groq", provider_type="openai",
            base_url="https://api.groq.com/openai/v1",
            api_key=encrypt(settings.groq_api_key), model=settings.groq_model,
            input_price=0.0, output_price=0.0,
            is_active=True,   # Groq was the working default
        ))
    if getattr(settings, "anthropic_api_key", ""):
        seeded.append(LLMProvider(
            name="Anthropic", provider_type="anthropic",
            base_url="https://api.anthropic.com",
            api_key=encrypt(settings.anthropic_api_key), model=settings.claude_model,
            input_price=3.0, output_price=15.0,
            is_active=not seeded,  # active only if Groq wasn't seeded
        ))
    if seeded:
        for p in seeded:
            db.add(p)
        await db.commit()
        log.info("llm_providers.seeded", count=len(seeded))


async def _encrypt_legacy_keys(db) -> None:
    """Encrypt any api_key rows still stored as plaintext (pre-encryption migration).
    decrypt() passes plaintext through, so reads work before this runs; this just
    moves existing rows to ciphertext at rest. Idempotent."""
    from sqlalchemy import select
    from app.db.models import LLMProvider
    from app.security.crypto import encrypt, is_encrypted

    rows = (await db.execute(select(LLMProvider))).scalars().all()
    changed = 0
    for p in rows:
        if p.api_key and not is_encrypted(p.api_key):
            p.api_key = encrypt(p.api_key)
            changed += 1
    if changed:
        await db.commit()
        log.info("llm_providers.keys_encrypted", count=changed)


# ── Read ──────────────────────────────────────────────────────────────────────

async def list_providers() -> list[dict]:
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import LLMProvider
    async with AsyncSessionLocal() as db:
        await _seed_from_env(db)
        r = await db.execute(select(LLMProvider).order_by(LLMProvider.created_at.asc()))
        return [_summary(p) for p in r.scalars().all()]


async def get_active_provider():
    """Return the active LLMProvider with its key DECRYPTED, or None.

    Reads the active provider from the DB (seeding it from .env on first run).
    If the DB is unreachable — e.g. the CLI runner on a host without Postgres up —
    fall back to building a provider straight from .env keys so analysis still
    works with just an API key configured.
    """
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import LLMProvider
    from app.security.crypto import decrypt
    try:
        async with AsyncSessionLocal() as db:
            await _seed_from_env(db)
            r = await db.execute(select(LLMProvider).where(LLMProvider.is_active == True))  # noqa: E712
            p = r.scalar_one_or_none()
            if p and p.api_key:
                p.api_key = decrypt(p.api_key)
            if p:
                return p
    except Exception as exc:
        log.warning("llm_providers.db_unavailable_env_fallback", error=str(exc))
    return _provider_from_env()


def _provider_from_env():
    """Build an unsaved LLMProvider from .env keys (Groq priority, else Anthropic).

    Used as a DB-less fallback. The key is set in plaintext (never persisted).
    """
    from app.db.models import LLMProvider
    from app.config import settings

    if getattr(settings, "groq_api_key", ""):
        return LLMProvider(
            name="Groq", provider_type="openai",
            base_url="https://api.groq.com/openai/v1",
            api_key=settings.groq_api_key, model=settings.groq_model,
            input_price=0.0, output_price=0.0, is_active=True,
        )
    if getattr(settings, "anthropic_api_key", ""):
        return LLMProvider(
            name="Anthropic", provider_type="anthropic",
            base_url="https://api.anthropic.com",
            api_key=settings.anthropic_api_key, model=settings.claude_model,
            input_price=3.0, output_price=15.0, is_active=True,
        )
    return None


# ── Write ─────────────────────────────────────────────────────────────────────

async def create_provider(data: dict) -> dict:
    from app.db.session import AsyncSessionLocal
    from app.db.models import LLMProvider
    from app.security.crypto import encrypt
    async with AsyncSessionLocal() as db:
        await _seed_from_env(db)
        p = LLMProvider(
            name=(data.get("name") or "Unnamed").strip(),
            provider_type=(data.get("provider_type") or "openai").strip(),
            base_url=(data.get("base_url") or "").strip(),
            api_key=encrypt((data.get("api_key") or "").strip()),
            model=(data.get("model") or "").strip(),
            input_price=float(data.get("input_price") or 0),
            output_price=float(data.get("output_price") or 0),
            is_active=False,
        )
        db.add(p)
        await db.commit()
        return _summary(p)


async def update_provider(provider_id: str, data: dict) -> dict | None:
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import LLMProvider
    async with AsyncSessionLocal() as db:
        r = await db.execute(select(LLMProvider).where(LLMProvider.id == provider_id))
        p = r.scalar_one_or_none()
        if not p:
            return None
        if "name" in data:          p.name = (data["name"] or p.name).strip()
        if "provider_type" in data: p.provider_type = (data["provider_type"] or p.provider_type).strip()
        if "base_url" in data:      p.base_url = (data["base_url"] or "").strip()
        if "model" in data:         p.model = (data["model"] or "").strip()
        if "input_price" in data:   p.input_price = float(data["input_price"] or 0)
        if "output_price" in data:  p.output_price = float(data["output_price"] or 0)
        # Only replace the key if a new, non-masked one was supplied
        new_key = (data.get("api_key") or "").strip()
        if new_key and "•" not in new_key:
            from app.security.crypto import encrypt
            p.api_key = encrypt(new_key)
        await db.commit()
        return _summary(p)


async def delete_provider(provider_id: str) -> bool:
    from sqlalchemy import select, delete as sa_delete
    from app.db.session import AsyncSessionLocal
    from app.db.models import LLMProvider
    async with AsyncSessionLocal() as db:
        await db.execute(sa_delete(LLMProvider).where(LLMProvider.id == provider_id))
        await db.commit()
        return True


async def set_active(provider_id: str) -> dict | None:
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import LLMProvider
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(LLMProvider))).scalars().all()
        target = None
        for row in rows:
            row.is_active = (row.id == provider_id)
            if row.id == provider_id:
                target = row
        if target is None:
            return None
        await db.commit()
        return _summary(target)


# ── Live provider probes (stateless — used by the add/edit form) ───────────────

async def list_models(provider_type: str, base_url: str, api_key: str) -> dict:
    """Fetch available model IDs from a provider. Doubles as a connection test."""
    try:
        if provider_type == "anthropic":
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=api_key)
            resp = await client.models.list(limit=100)
            models = [m.id for m in resp.data]
        else:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=api_key, base_url=base_url or None)
            resp = await client.models.list()
            models = sorted(m.id for m in resp.data)
        return {"ok": True, "models": models, "message": f"Connected — {len(models)} models available"}
    except Exception as exc:
        return {"ok": False, "models": [], "message": _err(exc)}


async def probe_usability(provider_type: str, base_url: str, api_key: str, model: str) -> dict:
    """Make a tiny real call to confirm the key can actually be used right now."""
    try:
        if provider_type == "anthropic":
            import anthropic
            client = anthropic.AsyncAnthropic(api_key=api_key)
            await client.messages.create(
                model=model, max_tokens=5,
                messages=[{"role": "user", "content": "ping"}],
            )
        else:
            from openai import AsyncOpenAI
            client = AsyncOpenAI(api_key=api_key, base_url=base_url or None)
            await client.chat.completions.create(
                model=model, max_tokens=5,
                messages=[{"role": "user", "content": "ping"}],
            )
        return {"ok": True, "message": "Usable — the key made a successful call (has credit/quota)."}
    except Exception as exc:
        return {"ok": False, "message": _err(exc)}


def _err(exc: Exception) -> str:
    """Map provider exceptions to a short, honest reason."""
    msg = str(exc)
    low = msg.lower()
    if "credit balance is too low" in low:
        return "Blocked — credit balance too low. Add credits in the provider's billing console."
    if "insufficient_quota" in low or "exceeded your current quota" in low:
        return "Blocked — quota/credit exhausted for this key."
    if "authentication" in low or "invalid api key" in low or "incorrect api key" in low or "401" in low:
        return "Invalid API key."
    if "model" in low and ("not found" in low or "does not exist" in low):
        return "Model not found for this provider — pick a valid model."
    return msg[:300]
