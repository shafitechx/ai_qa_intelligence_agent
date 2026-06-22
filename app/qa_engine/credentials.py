"""
DB-backed connection credentials (Tier-2) — Jira, Confluence, GitHub, Qdrant.

Mirrors the LLM-provider pattern: values live in the `app_credential` table
(encrypted at rest), are seeded once from .env, and are overlaid onto the
`settings` singleton at startup + after every save. The rest of the codebase
keeps reading `settings.jira_url` etc. synchronously and unchanged.

Tier-1 infra config (POSTGRES_URL, REDIS_URL, ADMIN_PASSWORD, APP_PORT,
LOG_LEVEL, SECRET_KEY) deliberately stays in .env — it bootstraps the DB and
auth before this table is reachable.
"""
import structlog

log = structlog.get_logger()

# env-var name → Settings attribute. The key IS the .env name; the attr is its
# lowercase form on the pydantic Settings model. Order = display/seed order.
#
# These are external-service credentials with NO docker-compose `environment:`
# override. Infra connection config (POSTGRES_URL, REDIS_URL, QDRANT_URL,
# QDRANT_PATH) is deliberately EXCLUDED: docker-compose overrides those per
# deployment (e.g. QDRANT_URL=http://qdrant:6333), and DB hydration would clobber
# that override at runtime and break in-container connectivity. Infra stays in env.
TIER2_KEYS: dict[str, str] = {
    "JIRA_URL":              "jira_url",
    "JIRA_EMAIL":            "jira_email",
    "JIRA_API_TOKEN":        "jira_api_token",
    "JIRA_WEBHOOK_SECRET":   "jira_webhook_secret",
    "JIRA_TRIGGER_STATUSES": "jira_trigger_statuses",
    "CONFLUENCE_URL":        "confluence_url",
    "CONFLUENCE_API_TOKEN":  "confluence_api_token",
    "GITHUB_PAT":            "github_pat",
}


def is_tier2(key: str) -> bool:
    return key in TIER2_KEYS


async def _seed_from_env(db) -> None:
    """One-time migration: copy any Tier-2 .env values into the DB (encrypted)."""
    from sqlalchemy import select, func
    from app.db.models import AppCredential
    from app.security.crypto import encrypt
    from app.config import settings

    count = (await db.execute(select(func.count()).select_from(AppCredential))).scalar_one()
    if count:
        return

    seeded = 0
    for key, attr in TIER2_KEYS.items():
        val = getattr(settings, attr, "") or ""
        if val:
            db.add(AppCredential(key=key, value=encrypt(val), updated_by="system"))
            seeded += 1
    if seeded:
        await db.commit()
        log.info("credentials.seeded", count=seeded)


async def get_all() -> dict[str, str]:
    """All stored Tier-2 credentials, decrypted. {ENV_KEY: plaintext}."""
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import AppCredential
    from app.security.crypto import decrypt

    async with AsyncSessionLocal() as db:
        await _seed_from_env(db)
        rows = (await db.execute(select(AppCredential))).scalars().all()
        return {r.key: decrypt(r.value) for r in rows if r.key in TIER2_KEYS}


async def set_many(values: dict[str, str], updated_by: str = "") -> int:
    """Upsert Tier-2 credentials (encrypting each). Ignores non-Tier-2 keys.

    A None value is skipped (field not submitted); an empty string clears it.
    Returns the number of keys written.
    """
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import AppCredential
    from app.security.crypto import encrypt

    written = 0
    async with AsyncSessionLocal() as db:
        await _seed_from_env(db)
        existing = {c.key: c for c in (await db.execute(select(AppCredential))).scalars().all()}
        for key, val in values.items():
            if key not in TIER2_KEYS or val is None:
                continue
            enc = encrypt(str(val))
            if key in existing:
                existing[key].value = enc
                existing[key].updated_by = updated_by
            else:
                db.add(AppCredential(key=key, value=enc, updated_by=updated_by))
            written += 1
        if written:
            await db.commit()
    log.info("credentials.saved", count=written, by=updated_by)
    return written


async def hydrate_settings() -> int:
    """Overlay stored Tier-2 credentials onto the live `settings` singleton.

    Non-empty DB values win over .env/defaults so the whole app reads them via
    `settings.*`. Called at startup and after each save (live, no restart).
    """
    from app.config import settings

    creds = await get_all()
    applied = 0
    for key, attr in TIER2_KEYS.items():
        val = creds.get(key)
        if val:
            setattr(settings, attr, val)
            applied += 1
    log.info("credentials.hydrated", count=applied)
    return applied
