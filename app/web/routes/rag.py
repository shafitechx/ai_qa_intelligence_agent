from datetime import datetime

import structlog
from fastapi import APIRouter, BackgroundTasks, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse

from app.web.flash import set_flash
from app.web.templates_config import render

log = structlog.get_logger()
router = APIRouter()

_COLLECTIONS = ["github_backend", "github_frontend", "confluence_docs", "qa_docs", "jira_history"]


@router.get("/", response_class=HTMLResponse)
async def rag_page(request: Request) -> HTMLResponse:
    repos: list[dict] = []
    recent_jobs: list[dict] = []
    collection_stats: list[dict] = []

    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import GitHubRepo, IndexJob

        async with AsyncSessionLocal() as db:
            r = await db.execute(select(GitHubRepo).order_by(GitHubRepo.created_at.desc()))
            repos = [_repo_to_dict(row) for row in r.scalars().all()]

            r = await db.execute(
                select(IndexJob).order_by(IndexJob.created_at.desc()).limit(15)
            )
            recent_jobs = [_job_to_dict(row) for row in r.scalars().all()]
    except Exception:
        pass

    # Collection stats from Qdrant
    collection_stats = await _get_collection_stats()

    return await render(request, "rag/index.html", {
        "repos": repos,
        "recent_jobs": recent_jobs,
        "collection_stats": collection_stats,
    })


@router.post("/repos/add")
async def add_repo(
    request: Request,
    name: str = Form(...),
    collection: str = Form(...),
    branch: str = Form("main"),
) -> RedirectResponse:
    name = name.strip().strip("/")
    if "/" not in name:
        resp = RedirectResponse("/rag", status_code=302)
        set_flash(resp, "Repo must be in 'org/repo-name' format.", "error")
        return resp

    try:
        from app.db.session import AsyncSessionLocal
        from app.db.models import GitHubRepo

        display = name.split("/")[-1]
        async with AsyncSessionLocal() as db:
            repo = GitHubRepo(name=name, display_name=display, collection=collection, branch=branch)
            db.add(repo)
            await db.commit()
        resp = RedirectResponse("/rag", status_code=302)
        set_flash(resp, f"Repo '{name}' added. Click Index to start indexing.", "success")
        return resp
    except Exception as exc:
        resp = RedirectResponse("/rag", status_code=302)
        set_flash(resp, f"Error adding repo: {exc}", "error")
        return resp


@router.post("/repos/{repo_id}/delete")
async def delete_repo(repo_id: str) -> RedirectResponse:
    try:
        from sqlalchemy import select, delete
        from app.db.session import AsyncSessionLocal
        from app.db.models import GitHubRepo

        async with AsyncSessionLocal() as db:
            await db.execute(delete(GitHubRepo).where(GitHubRepo.id == repo_id))
            await db.commit()
        resp = RedirectResponse("/rag", status_code=302)
        set_flash(resp, "Repo removed.", "success")
        return resp
    except Exception as exc:
        resp = RedirectResponse("/rag", status_code=302)
        set_flash(resp, f"Error: {exc}", "error")
        return resp


@router.post("/index/{source}")
async def trigger_index(source: str, background_tasks: BackgroundTasks, repo_id: str = "") -> JSONResponse:
    valid = {"github", "confluence", "jira", "qa_docs"}
    if source not in valid:
        return JSONResponse({"ok": False, "message": f"Unknown source: {source}"}, status_code=400)

    job_id = await _create_job(source, repo_id or None)
    background_tasks.add_task(_run_index_job, job_id, source, repo_id or None)
    return JSONResponse({"ok": True, "job_id": job_id, "message": f"Indexing {source} started"})


@router.get("/jobs/{job_id}/status", response_class=JSONResponse)
async def job_status(job_id: str) -> JSONResponse:
    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import IndexJob

        async with AsyncSessionLocal() as db:
            r = await db.execute(select(IndexJob).where(IndexJob.id == job_id))
            job = r.scalar_one_or_none()
            if not job:
                return JSONResponse({"ok": False, "message": "Job not found"}, status_code=404)
            return JSONResponse(_job_to_dict(job))
    except Exception as exc:
        return JSONResponse({"ok": False, "message": str(exc)}, status_code=500)


# ── Background indexing ───────────────────────────────────────────────────────

async def _create_job(source: str, repo_name: str | None = None) -> str:
    try:
        from app.db.session import AsyncSessionLocal
        from app.db.models import IndexJob
        async with AsyncSessionLocal() as db:
            job = IndexJob(source=source, repo_name=repo_name, status="running", started_at=datetime.utcnow())
            db.add(job)
            await db.commit()
            await db.refresh(job)
            return job.id
    except Exception:
        return "no-db"


async def _update_job(job_id: str, status: str, chunks: int = 0, error: str | None = None) -> None:
    if job_id == "no-db":
        return
    try:
        from sqlalchemy import select
        from app.db.session import AsyncSessionLocal
        from app.db.models import IndexJob
        async with AsyncSessionLocal() as db:
            r = await db.execute(select(IndexJob).where(IndexJob.id == job_id))
            job = r.scalar_one_or_none()
            if job:
                job.status = status
                job.chunks_indexed = chunks
                job.error = error
                job.finished_at = datetime.utcnow()
                await db.commit()

                # Update GitHubRepo if applicable
                if status == "done" and job.repo_name:
                    from app.db.models import GitHubRepo
                    from sqlalchemy import select as sel
                    rr = await db.execute(sel(GitHubRepo).where(GitHubRepo.name == job.repo_name))
                    repo = rr.scalar_one_or_none()
                    if repo:
                        repo.is_indexed = True
                        repo.last_indexed_at = datetime.utcnow()
                        repo.chunks_indexed = chunks
                        await db.commit()
    except Exception as exc:
        log.warning("rag.update_job_failed", job_id=job_id, error=str(exc))


async def _run_index_job(job_id: str, source: str, repo_name: str | None) -> None:
    chunks = 0
    try:
        if source == "github":
            from app.rag.indexers.github_indexer import GitHubIndexer
            from app.config import settings
            from app.rag.indexers.github_indexer import REPOS
            indexer = GitHubIndexer()
            if repo_name:
                cfg = next((r for r in REPOS if r["name"] == repo_name), None)
                if cfg:
                    chunks = await indexer.index_repo(cfg) or 0
            else:
                chunks = await indexer.index_all() or 0
        elif source == "confluence":
            from app.rag.indexers.confluence_indexer import ConfluenceIndexer
            indexer = ConfluenceIndexer()
            chunks = await indexer.index_all() or 0
        elif source == "jira":
            from app.rag.indexers.jira_indexer import JiraIndexer
            indexer = JiraIndexer()
            chunks = await indexer.index_all() or 0
        elif source == "qa_docs":
            from app.rag.indexers.qa_docs_indexer import QADocsIndexer
            indexer = QADocsIndexer()
            chunks = await indexer.index_all() or 0

        await _update_job(job_id, "done", chunks)
        log.info("rag.index_job.done", source=source, chunks=chunks)
    except Exception as exc:
        log.error("rag.index_job.failed", source=source, error=str(exc))
        await _update_job(job_id, "failed", error=str(exc))


async def _get_collection_stats() -> list[dict]:
    stats = []
    try:
        from app.rag.qdrant_factory import get_qdrant_client
        client = await get_qdrant_client()
        collections = await client.get_collections()
        existing = {c.name for c in collections.collections}
        for name in _COLLECTIONS:
            if name in existing:
                info = await client.get_collection(name)
                stats.append({
                    "name": name,
                    "count": info.points_count or 0,
                    "status": "indexed",
                })
            else:
                stats.append({"name": name, "count": 0, "status": "empty"})
    except Exception:
        stats = [{"name": n, "count": 0, "status": "unknown"} for n in _COLLECTIONS]
    return stats


def _repo_to_dict(row) -> dict:
    return {
        "id": row.id,
        "name": row.name,
        "display_name": row.display_name,
        "collection": row.collection,
        "branch": row.branch,
        "is_indexed": row.is_indexed,
        "last_indexed_at": row.last_indexed_at,
        "chunks_indexed": row.chunks_indexed,
        "created_at": row.created_at,
    }


def _job_to_dict(row) -> dict:
    return {
        "id": row.id,
        "source": row.source,
        "repo_name": row.repo_name,
        "status": row.status,
        "chunks_indexed": row.chunks_indexed,
        "error": row.error,
        "started_at": row.started_at.isoformat() if row.started_at else None,
        "finished_at": row.finished_at.isoformat() if row.finished_at else None,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }
