from pathlib import Path

import httpx
from fastapi import APIRouter, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.web.flash import set_flash
from app.web.templates_config import render

router = APIRouter()
ENV_FILE = Path(".env")

_FIELDS = [
    # (env_key, label, section, is_secret, description)
    # LLM keys are managed in the "LLM Providers" tab (DB-backed), not here.
    ("JIRA_URL",           "Jira URL",            "Jira",       False, "https://your-org.atlassian.net"),
    ("JIRA_EMAIL",         "Jira Email",          "Jira",       False, ""),
    ("JIRA_API_TOKEN",     "Jira API Token",      "Jira",       True,  ""),
    ("JIRA_WEBHOOK_SECRET","Webhook Secret",      "Jira",       True,  ""),
    ("JIRA_TRIGGER_STATUSES","Trigger Statuses",  "Jira",       False, "Ready For QA,QA Review"),
    ("CONFLUENCE_URL",     "Confluence URL",      "Confluence", False, "https://your-org.atlassian.net/wiki"),
    ("CONFLUENCE_API_TOKEN","Confluence Token",   "Confluence", True,  "leave empty to reuse Jira token"),
    ("GITHUB_PAT",         "GitHub PAT",          "GitHub",     True,  "repo:read scope"),
    ("QDRANT_PATH",        "Qdrant Local Path",   "Qdrant",     False, "./qdrant_storage"),
    ("QDRANT_URL",         "Qdrant Server URL",   "Qdrant",     False, "http://localhost:6333"),
    ("POSTGRES_URL",       "PostgreSQL URL",      "Database",   True,  ""),
    ("REDIS_URL",          "Redis URL",           "Database",   False, ""),
    ("ADMIN_PASSWORD",     "Dashboard Password",  "App",        True,  ""),
    ("APP_PORT",           "App Port",            "App",        False, "8000"),
    ("LOG_LEVEL",          "Log Level",           "App",        False, "INFO"),
]


def _read_env() -> dict[str, str]:
    if not ENV_FILE.exists():
        return {}
    from dotenv import dotenv_values
    return dict(dotenv_values(str(ENV_FILE)))


def _mask(val: str) -> str:
    if not val or len(val) <= 8:
        return "•" * 8 if val else ""
    return val[:4] + "•" * (len(val) - 8) + val[-4:]


@router.get("", response_class=HTMLResponse)
async def settings_page(request: Request) -> HTMLResponse:
    from app.qa_engine.credentials import is_tier2, get_all
    env_vals = _read_env()
    db_creds = await get_all()  # decrypted Tier-2 values (DB is source of truth)
    sections: dict[str, list[dict]] = {}
    for key, label, section, is_secret, desc in _FIELDS:
        tier2 = is_tier2(key)
        raw = db_creds.get(key, "") if tier2 else env_vals.get(key, "")
        sections.setdefault(section, []).append({
            "key": key,
            "label": label,
            "value": raw,
            "display": _mask(raw) if (is_secret and raw) else raw,
            "is_secret": is_secret,
            "description": desc,
            "is_set": bool(raw),
            "db_backed": tier2,
        })
    return await render(request, "settings/index.html", {"sections": sections})


@router.post("/save")
async def save_settings(request: Request) -> RedirectResponse:
    from dotenv import set_key
    from app.qa_engine.credentials import is_tier2, set_many, hydrate_settings
    form = await request.form()
    ENV_FILE.touch(exist_ok=True)

    secret_keys = {k for k, _, _, is_secret, _ in _FIELDS if is_secret}
    db_updates: dict[str, str] = {}   # Tier-2 → DB
    env_saved = 0

    for key, *_ in _FIELDS:
        val = form.get(key)
        if val is None:
            continue
        val = str(val)
        # A secret submitted empty means "leave unchanged" (the input renders blank
        # with a masked placeholder) — never clobber a stored secret with "".
        if key in secret_keys and not val.strip():
            continue
        if is_tier2(key):
            db_updates[key] = val
        else:
            set_key(str(ENV_FILE), key, val)
            env_saved += 1

    # Tier-2 → DB (encrypted), then overlay onto the live settings singleton
    db_saved = await set_many(db_updates, updated_by=_current_user(request)) if db_updates else 0
    if db_saved:
        await hydrate_settings()

    # Tier-1 lives in .env — reload so process picks up changed infra values
    if env_saved:
        import importlib
        import app.config as cfg_module
        importlib.reload(cfg_module)

    resp = RedirectResponse("/settings", status_code=302)
    note = f"Settings saved ({db_saved} credentials applied live, {env_saved} env values updated)."
    if env_saved:
        note += " Restart the server to apply env changes."
    set_flash(resp, note, "success")
    return resp


# ── Connection test endpoints (JSON) ─────────────────────────────────────────

@router.post("/test/qmetry", response_class=JSONResponse)
async def test_qmetry() -> JSONResponse:
    try:
        from app.integrations.qmetry.client import QMetryClient
        from app.config import settings
        client = QMetryClient()
        await client.ping()
        return JSONResponse({
            "ok": True,
            "message": f"QMetry connected — project: {settings.qmetry_project_key}, folder: {settings.qmetry_folder_id}",
        })
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/test/jira", response_class=JSONResponse)
async def test_jira() -> JSONResponse:
    try:
        from app.config import settings
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                f"{settings.jira_url}/rest/api/3/myself",
                auth=(settings.jira_email, settings.jira_api_token),
            )
        r.raise_for_status()
        data = r.json()
        return JSONResponse({"ok": True, "message": f"Connected as {data.get('displayName', 'unknown')}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/test/confluence", response_class=JSONResponse)
async def test_confluence() -> JSONResponse:
    try:
        from app.config import settings
        token = settings.effective_confluence_token
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                f"{settings.confluence_url}/rest/api/space?limit=1",
                auth=(settings.jira_email, token),
            )
        r.raise_for_status()
        return JSONResponse({"ok": True, "message": "Confluence connection successful"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/test/github", response_class=JSONResponse)
async def test_github() -> JSONResponse:
    try:
        from app.config import settings
        async with httpx.AsyncClient(timeout=8) as c:
            r = await c.get(
                "https://api.github.com/user",
                headers={"Authorization": f"token {settings.github_pat}"},
            )
        r.raise_for_status()
        data = r.json()
        return JSONResponse({"ok": True, "message": f"GitHub connected as {data.get('login', 'unknown')}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/test/anthropic", response_class=JSONResponse)
async def test_anthropic() -> JSONResponse:
    try:
        from app.config import settings
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        await client.messages.create(
            model=settings.claude_model,
            max_tokens=5,
            messages=[{"role": "user", "content": "ping"}],
        )
        return JSONResponse({"ok": True, "message": f"Anthropic connected — model: {settings.claude_model}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


# ── QA System Prompt endpoints ────────────────────────────────────────────────

@router.get("/prompt", response_class=JSONResponse)
async def get_prompt() -> JSONResponse:
    from app.qa_engine.prompts import get_current_prompt, is_custom_prompt_active
    from app.qa_engine.prompt_versions import get_active_version_no
    return JSONResponse({
        "prompt": get_current_prompt(),
        "is_custom": is_custom_prompt_active(),
        "active_version": await get_active_version_no(),
    })


@router.post("/prompt", response_class=JSONResponse)
async def save_prompt(request: Request) -> JSONResponse:
    try:
        body = await request.json()
        text = (body.get("prompt") or "").strip()
        if not text:
            return JSONResponse({"ok": False, "message": "Prompt cannot be empty."})
        from app.qa_engine.prompts import save_custom_prompt
        save_custom_prompt(text)
        return JSONResponse({"ok": True, "message": "Custom prompt saved. Active immediately."})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.post("/prompt/reset", response_class=JSONResponse)
async def reset_prompt() -> JSONResponse:
    try:
        from app.qa_engine.prompts import reset_prompt_to_default, DEFAULT_SYSTEM_PROMPT
        from app.qa_engine.prompt_versions import deactivate_all_versions
        reset_prompt_to_default()
        await deactivate_all_versions()  # keep version table consistent — no active version
        return JSONResponse({
            "ok": True,
            "message": "Reset to default prompt.",
            "prompt": DEFAULT_SYSTEM_PROMPT,
        })
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


# ── Prompt version history ────────────────────────────────────────────────────

def _current_user(request: Request) -> str:
    from app.web.auth import get_session_user
    return get_session_user(request.cookies.get("qa_session", "")) or "admin"


@router.post("/prompt/version", response_class=JSONResponse)
async def create_prompt_version(request: Request) -> JSONResponse:
    """Deploy a new prompt version (the 'Update New Prompt' popup save)."""
    try:
        body = await request.json()
        text = (body.get("prompt") or "").strip()
        note = (body.get("note") or "").strip()
        if not text:
            return JSONResponse({"ok": False, "message": "Prompt cannot be empty."})
        from app.qa_engine.prompt_versions import create_version
        version_no = await create_version(text, note, _current_user(request))
        return JSONResponse({
            "ok": True,
            "version_no": version_no,
            "message": f"Prompt version {version_no} saved and active immediately.",
        })
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


@router.get("/prompt/history", response_class=JSONResponse)
async def prompt_history() -> JSONResponse:
    from app.qa_engine.prompt_versions import list_versions
    return JSONResponse({"versions": await list_versions()})


@router.get("/prompt/history/{version_id}/view", response_class=HTMLResponse)
async def prompt_version_view(request: Request, version_id: str) -> HTMLResponse:
    from app.qa_engine.prompt_versions import get_version
    v = await get_version(version_id)
    if not v:
        return RedirectResponse("/settings", status_code=302)
    return await render(request, "settings/prompt_view.html", {"v": v})


@router.post("/prompt/history/{version_id}/restore", response_class=JSONResponse)
async def restore_prompt_version(version_id: str) -> JSONResponse:
    try:
        from app.qa_engine.prompt_versions import restore_version
        result = await restore_version(version_id)
        if not result:
            return JSONResponse({"ok": False, "message": "Version not found."}, status_code=404)
        return JSONResponse({
            "ok": True,
            "version_no": result["version_no"],
            "message": f"Version {result['version_no']} restored and active immediately.",
        })
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})


# ── LLM Providers (dynamic, DB-backed) ────────────────────────────────────────

@router.get("/llm/providers", response_class=JSONResponse)
async def llm_list_providers() -> JSONResponse:
    from app.qa_engine.llm_providers import list_providers
    return JSONResponse({"providers": await list_providers()})


@router.post("/llm/providers", response_class=JSONResponse)
async def llm_create_provider(request: Request) -> JSONResponse:
    from app.qa_engine.llm_providers import create_provider
    try:
        data = await request.json()
        if not (data.get("name") or "").strip():
            return JSONResponse({"ok": False, "message": "Name is required."}, status_code=400)
        return JSONResponse({"ok": True, "provider": await create_provider(data)})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@router.post("/llm/providers/{provider_id}/update", response_class=JSONResponse)
async def llm_update_provider(provider_id: str, request: Request) -> JSONResponse:
    from app.qa_engine.llm_providers import update_provider
    try:
        data = await request.json()
        result = await update_provider(provider_id, data)
        if not result:
            return JSONResponse({"ok": False, "message": "Provider not found."}, status_code=404)
        return JSONResponse({"ok": True, "provider": result})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@router.post("/llm/providers/{provider_id}/delete", response_class=JSONResponse)
async def llm_delete_provider(provider_id: str) -> JSONResponse:
    from app.qa_engine.llm_providers import delete_provider
    try:
        await delete_provider(provider_id)
        return JSONResponse({"ok": True})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@router.post("/llm/providers/{provider_id}/activate", response_class=JSONResponse)
async def llm_activate_provider(provider_id: str) -> JSONResponse:
    from app.qa_engine.llm_providers import set_active
    try:
        result = await set_active(provider_id)
        if not result:
            return JSONResponse({"ok": False, "message": "Provider not found."}, status_code=404)
        return JSONResponse({"ok": True, "provider": result, "message": f"'{result['name']}' is now the active provider."})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


@router.post("/llm/models", response_class=JSONResponse)
async def llm_list_models(request: Request) -> JSONResponse:
    """Stateless — fetch model list for a given key/base_url (connection test + dropdown source).
    If api_key is blank or masked, falls back to the saved provider's key (by id)."""
    from app.qa_engine.llm_providers import list_models, get_active_provider
    data = await request.json()
    api_key = (data.get("api_key") or "").strip()
    # Allow editing a saved provider without re-typing the key
    if (not api_key or "•" in api_key) and data.get("provider_id"):
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import LLMProvider
        async with AsyncSessionLocal() as db:
            r = await db.execute(select(LLMProvider).where(LLMProvider.id == data["provider_id"]))
            p = r.scalar_one_or_none()
            if p:
                from app.security.crypto import decrypt
                api_key = decrypt(p.api_key)
    return JSONResponse(await list_models(
        (data.get("provider_type") or "openai").strip(),
        (data.get("base_url") or "").strip(),
        api_key,
    ))


@router.post("/llm/usability", response_class=JSONResponse)
async def llm_usability(request: Request) -> JSONResponse:
    """Stateless — tiny real call to confirm the key is usable (has credit/quota)."""
    from app.qa_engine.llm_providers import probe_usability
    data = await request.json()
    api_key = (data.get("api_key") or "").strip()
    if (not api_key or "•" in api_key) and data.get("provider_id"):
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import LLMProvider
        async with AsyncSessionLocal() as db:
            r = await db.execute(select(LLMProvider).where(LLMProvider.id == data["provider_id"]))
            p = r.scalar_one_or_none()
            if p:
                from app.security.crypto import decrypt
                api_key = decrypt(p.api_key)
    return JSONResponse(await probe_usability(
        (data.get("provider_type") or "openai").strip(),
        (data.get("base_url") or "").strip(),
        api_key,
        (data.get("model") or "").strip(),
    ))


@router.get("/feedback", response_class=JSONResponse)
async def get_feedback_stats() -> JSONResponse:
    from app.qa_engine.feedback_learner import get_feedback_stats
    return JSONResponse(await get_feedback_stats())


@router.post("/test/qdrant", response_class=JSONResponse)
async def test_qdrant() -> JSONResponse:
    try:
        from app.config import settings
        if settings.qdrant_path:
            from pathlib import Path
            exists = Path(settings.qdrant_path).exists()
            return JSONResponse({
                "ok": True,
                "message": f"Local mode — path {'exists' if exists else 'will be created on first index'}",
            })
        async with httpx.AsyncClient(timeout=5) as c:
            r = await c.get(f"{settings.qdrant_url}/healthz")
        r.raise_for_status()
        return JSONResponse({"ok": True, "message": f"Qdrant server reachable at {settings.qdrant_url}"})
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)})
