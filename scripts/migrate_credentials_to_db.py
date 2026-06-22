#!/usr/bin/env python3
"""
One-time migration: move credentials out of .env into the (encrypted) DB, then
clean .env.

What it does, in order:
  1. Seeds the DB from the current .env values:
        - Tier-2 connection creds  → app_credential  (Jira/Confluence/GitHub/Qdrant)
        - LLM provider keys        → llm_provider     (Groq/Anthropic)
     (Both are Fernet-encrypted at rest. Seeding is idempotent — safe to re-run.)
  2. VERIFIES every non-empty migrated key is readable back from the DB.
  3. Only if verification passes (and you pass --apply): backs up .env to
     .env.bak.<timestamp> and removes the now-redundant keys, preserving
     comments, ordering, and everything else (Tier-1 infra, QMetry, models).

Run it INSIDE the environment that can reach Postgres (e.g. your Docker app
container or a shell with the real POSTGRES_URL):

    python scripts/migrate_credentials_to_db.py            # dry-run, shows the plan
    python scripts/migrate_credentials_to_db.py --apply    # seed + verify + clean .env

Nothing is removed from .env unless --apply is given AND verification succeeds.
"""
import argparse
import asyncio
import sys
from datetime import datetime
from pathlib import Path

# Keys that move to the DB and can therefore be dropped from .env.
LLM_KEYS = ["GROQ_API_KEY", "ANTHROPIC_API_KEY"]


def _env_path() -> Path:
    return Path(__file__).resolve().parent.parent / ".env"


def _read_env_values(path: Path) -> dict[str, str]:
    from dotenv import dotenv_values
    return {k: (v or "") for k, v in dotenv_values(str(path)).items()}


async def _run(apply: bool) -> int:
    env_path = _env_path()
    if not env_path.exists():
        print(f"✗ No .env found at {env_path}")
        return 1

    from app.qa_engine.credentials import TIER2_KEYS, hydrate_settings, get_all
    from app.qa_engine.llm_providers import list_providers

    env_before = _read_env_values(env_path)

    # ── 1. Seed the DB from .env (idempotent) ────────────────────────────────
    print("→ Seeding DB from .env (encrypting at rest)…")
    await hydrate_settings()              # seeds + reads back Tier-2 creds
    providers = await list_providers()    # seeds + reads back LLM providers
    db_creds = await get_all()            # {ENV_KEY: decrypted plaintext}

    # ── 2. Verify every non-empty migrated key round-trips from the DB ───────
    removable: list[str] = []
    problems: list[str] = []

    for key in TIER2_KEYS:
        env_val = env_before.get(key, "")
        if not env_val:
            continue  # nothing to migrate for this key
        if db_creds.get(key, "") == env_val:
            removable.append(key)
        else:
            problems.append(f"  {key}: in .env but NOT verified in DB")

    # LLM keys: confirm the exact key value is present (decrypted) on some provider.
    provider_keys_present = await _llm_keys_in_db()
    for key in LLM_KEYS:
        env_val = env_before.get(key, "")
        if not env_val:
            continue
        if env_val in provider_keys_present:
            removable.append(key)
        else:
            problems.append(f"  {key}: in .env but NOT found among {len(providers)} DB providers")

    print(f"\nVerified {len(removable)} key(s) safely stored in DB:")
    for k in removable:
        print(f"  ✓ {k}")
    if problems:
        print("\n✗ Verification problems — these will NOT be removed:")
        print("\n".join(problems))

    if not removable:
        print("\nNothing to clean.")
        return 0 if not problems else 1

    # ── 3. Clean .env (only with --apply) ────────────────────────────────────
    if not apply:
        print("\n[dry-run] Re-run with --apply to back up .env and remove the verified keys above.")
        return 0

    if problems:
        print("\n✗ Refusing to modify .env while verification problems exist. Resolve them first.")
        return 1

    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    backup = env_path.with_suffix(f".bak.{stamp}")
    original = env_path.read_text(encoding="utf-8")
    backup.write_text(original, encoding="utf-8")

    cleaned = _strip_keys(original, set(removable))
    env_path.write_text(cleaned, encoding="utf-8")

    print(f"\n✓ Backed up original to {backup.name}")
    print(f"✓ Removed {len(removable)} key(s) from .env — they now live (encrypted) in the DB.")
    print("  Tier-1 infra (POSTGRES_URL, REDIS_URL, APP_*, ADMIN_PASSWORD), QMetry, and model names were kept.")
    return 0


async def _llm_keys_in_db() -> set[str]:
    """Decrypted api_key values across all providers (for verification)."""
    from sqlalchemy import select
    from app.db.session import AsyncSessionLocal
    from app.db.models import LLMProvider
    from app.security.crypto import decrypt
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(LLMProvider))).scalars().all()
        return {decrypt(r.api_key) for r in rows if r.api_key}


def _strip_keys(text: str, keys: set[str]) -> str:
    """Drop `KEY=...` lines for keys in the set; keep comments/blanks/other lines."""
    out = []
    for line in text.splitlines(keepends=True):
        stripped = line.lstrip()
        if stripped and not stripped.startswith("#") and "=" in stripped:
            name = stripped.split("=", 1)[0].strip()
            if name in keys:
                continue
        out.append(line)
    return "".join(out)


def main() -> None:
    ap = argparse.ArgumentParser(description="Migrate credentials from .env into the encrypted DB, then clean .env.")
    ap.add_argument("--apply", action="store_true", help="Actually back up and rewrite .env (default is dry-run).")
    args = ap.parse_args()
    # Ensure the project root is importable when run as `python scripts/...`
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
    raise SystemExit(asyncio.run(_run(args.apply)))


if __name__ == "__main__":
    main()
