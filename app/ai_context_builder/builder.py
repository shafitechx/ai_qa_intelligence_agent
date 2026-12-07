"""
AI Context Builder: consolidates Jira ticket + RAG retrievals into structured
context ready for the QA Intelligence Engine.

Key rule: when the ticket is a sub-task with no description, the parent ticket's
full AC and description are fetched and injected so the LLM always has rich context.
"""
import structlog

log = structlog.get_logger()

_EMPTY_AC = "<Define the high level requirements / conditions that must be met before the deliverables are accepted.>"


class AIContextBuilder:
    async def build(self, ticket: dict, rag_chunks: list[dict], large_context: bool = False) -> dict:
        # large_context=True for big-window providers (e.g. Anthropic 200k).
        # Otherwise use conservative budgets safe for ~12k-limit providers (e.g. Groq).
        _biz  = 6000 if large_context else 4000
        _tech = 8000 if large_context else 5000
        _qa   = 4000 if large_context else 2000
        _hist = 4000 if large_context else 2000

        business_chunks  = [c for c in rag_chunks if c["source"] == "confluence_docs"]
        technical_chunks = [c for c in rag_chunks if c["source"] in ("github_backend", "github_frontend")]
        qa_chunks        = [c for c in rag_chunks if c["source"] == "qa_docs"]
        historical_chunks = [c for c in rag_chunks if c["source"] in ("jira_history", "historical_bugs")]

        # ── Enrich sub-tasks that have no description ─────────────────────────
        # Sub-tasks typically carry no description themselves — the full AC lives
        # on the parent story. Fetch it so the LLM has real requirements to work from.
        description      = ticket.get("description", "").strip()
        acceptance_criteria = ticket.get("acceptance_criteria", "").strip()
        parent_full      = None

        is_empty_ac = not acceptance_criteria or acceptance_criteria.startswith("<Define")
        is_sub_task = ticket.get("issue_type", "").lower() in ("sub-task", "subtask")

        # Always pull the parent (story) when one exists, so its AC/description is
        # available as supplementary scope — not only for empty-AC sub-tasks.
        if ticket.get("parent"):
            parent_full = await self._fetch_parent(ticket)

        parent_description = ""
        parent_ac          = ""
        if parent_full:
            parent_description = parent_full.get("description", "").strip()
            parent_ac = parent_full.get("acceptance_criteria", "").strip()
            if parent_ac.startswith("<Define"):
                parent_ac = ""

        # Build the effective description/AC the LLM will reason over
        effective_description = description or parent_description or "Not provided"
        effective_ac = (
            acceptance_criteria if not is_empty_ac
            else parent_ac or parent_description[:800] or "Not provided"
        )

        # ── Parent summary line ───────────────────────────────────────────────
        parent_meta = ticket.get("parent")
        parent_context = None
        if parent_meta:
            parent_context = (
                f"{parent_meta['id']} — {parent_meta.get('title', '')} "
                f"[{parent_meta.get('type', '')} | {parent_meta.get('status', '')}]"
            )
            if parent_full:
                # Append first 400 chars of parent description for extra signal
                snippet = (parent_full.get("description") or "")[:1500].strip()
                if snippet:
                    parent_context += f"\n\nParent description excerpt:\n{snippet}"

        # Related issues for regression context (CONTEXT, never test scope):
        #   - linked issues (relates/blocks/depends/duplicates)
        #   - sibling sub-tasks under the same parent (parent's other children)
        related = list(ticket.get("linked_issues") or [])
        # sibling sub-tasks (parent's other children)
        for ch in (parent_full or {}).get("children", []) or []:
            if ch.get("id") and ch["id"] != ticket["id"]:
                related.append({
                    "key": ch.get("id", ""),
                    "type": "sibling sub-task",
                    "summary": ch.get("title", ""),
                    "status": ch.get("status", ""),
                })
        # sibling stories under the same epic (JQL-fetched in fetch_ticket)
        for s in (ticket.get("sibling_issues") or []):
            related.append({
                "key": s.get("key", ""),
                "type": (f"sibling {s.get('type', '')}".strip() or "sibling"),
                "summary": s.get("summary", ""),
                "status": s.get("status", ""),
            })
        linked_issues_context = self._format_linked_issues(related)
        parent_scope_context  = self._format_parent_scope(parent_full, ticket.get("epic"))

        context = {
            "ticket_id":           ticket["id"],
            "feature_title":       ticket["title"],
            "description":         effective_description,
            "acceptance_criteria": effective_ac,
            "priority":            ticket.get("priority", ""),
            "labels":              ticket.get("labels", []),
            "parent_context":      parent_context,
            "epic_context":        ticket.get("epic"),
            "linked_issues_context": linked_issues_context,
            "parent_scope_context":  parent_scope_context,
            "recent_comments":     self._normalise_comments(ticket.get("comments", [])),

            # Retrieved organisational knowledge
            "business_context":    self._join_chunks(business_chunks,   max_chars=_biz),
            "technical_context":   self._join_chunks(technical_chunks,  max_chars=_tech),
            "existing_qa_patterns": self._join_chunks(qa_chunks,        max_chars=_qa),
            "historical_risks":    self._join_chunks(historical_chunks,  max_chars=_hist),
        }

        log.info(
            "context_builder.built",
            ticket=ticket["id"],
            business=len(business_chunks),
            technical=len(technical_chunks),
            qa=len(qa_chunks),
            historical=len(historical_chunks),
            parent_fetched=parent_full is not None,
            linked_issues=len(ticket.get("linked_issues") or []),
        )
        return context

    def _format_linked_issues(self, linked: list[dict]) -> str:
        """Flatten linked/related issues into a regression-risk list (deduped by key)."""
        if not linked:
            return ""
        lines = []
        seen: set[str] = set()
        for l in linked:
            key = l.get("key", "")
            if not key or key in seen:
                continue
            seen.add(key)
            rel = l.get("type") or "linked"
            summary = (l.get("summary") or "")[:140]
            status = l.get("status") or ""
            lines.append(f"- {key} [{rel}] — {summary} ({status})")
            if len(lines) >= 15:
                break
        return "\n".join(lines)

    def _format_parent_scope(self, parent_full: dict | None, epic) -> str:
        """Parent story AC/description + epic title, labelled as supplementary scope."""
        parts: list[str] = []
        if parent_full:
            pid = parent_full.get("id", "")
            ptitle = parent_full.get("title", "")
            if pid or ptitle:
                parts.append(f"Parent story {pid}: {ptitle}".strip())
            pac = (parent_full.get("acceptance_criteria") or "").strip()
            if pac.startswith("<Define"):
                pac = ""
            pdesc = (parent_full.get("description") or "").strip()
            if pac:
                parts.append(f"Parent acceptance criteria:\n{pac[:1200]}")
            elif pdesc:
                parts.append(f"Parent description:\n{pdesc[:1000]}")
        etitle = (epic.get("title") if isinstance(epic, dict) else epic) or ""
        if etitle:
            parts.append(f"Epic: {etitle}")
        return "\n\n".join(parts)

    async def _fetch_parent(self, ticket: dict) -> dict | None:
        parent_meta = ticket.get("parent")
        if not parent_meta:
            return None
        try:
            from app.integrations.jira.client import JiraClient
            parent_full = await JiraClient().get_ticket_with_hierarchy(parent_meta["id"])
            log.info("context_builder.parent_fetched", parent=parent_meta["id"])
            return parent_full
        except Exception as exc:
            log.warning("context_builder.parent_fetch_failed", error=str(exc))
            return None

    def _normalise_comments(self, comments: list) -> list[str]:
        result = []
        for c in comments:
            if isinstance(c, dict):
                author = c.get("author", "")
                body   = c.get("body", "")[:500]
                result.append(f"{author}: {body}".strip())
            else:
                result.append(str(c))
        return result

    def _join_chunks(self, chunks: list[dict], max_chars: int) -> str:
        combined = "\n\n---\n\n".join(
            f"[{c['source']} | score={c['score']:.2f}]\n{c['content']}"
            for c in chunks
        )
        return combined[:max_chars]
