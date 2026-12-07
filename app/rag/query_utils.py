"""
Shared query builders for RAG + live code retrieval.

These were originally private helpers on RAGRetriever; they now live here so the
live-code retriever and the Qdrant retriever build queries the exact same way
(single source of truth), without a circular import between the two modules.
"""
import re


def extract_identifiers(ticket: dict) -> list[str]:
    """Pull code-ish tokens from a ticket: CamelCase, snake_case, /paths, "quoted"."""
    text = " ".join([
        ticket.get("title", "") or "",
        (ticket.get("acceptance_criteria", "") or "")[:600],
        (ticket.get("description", "") or "")[:600],
    ])
    ids: set[str] = set()
    ids |= set(re.findall(r"\b[A-Z][a-z0-9]+(?:[A-Z][a-z0-9]+)+\b", text))   # CamelCase
    ids |= set(re.findall(r"\b[a-z][a-z0-9]+_[a-z0-9_]+\b", text))            # snake_case
    ids |= set(re.findall(r"/[a-zA-Z0-9_/{}-]{2,}", text))                    # /route/paths
    ids |= set(m for m in re.findall(r'"([^"]{2,40})"', text))               # "quoted labels"
    return list(ids)[:20]


def build_code_query(ticket: dict) -> str:
    """Code query: what implements the ticket — title + labels + identifiers."""
    parts = [
        ticket.get("title", ""),
        " ".join(ticket.get("labels", []) or []),
        " ".join(extract_identifiers(ticket)),
    ]
    return " ".join(p for p in parts if p).strip()[:600]


# Stop-words we never want to use as a GitHub code-search term (too generic to
# find the right file, and they burn the per-repo search budget).
_STOP = {
    "the", "and", "for", "with", "from", "this", "that", "when", "then", "should",
    "user", "users", "page", "form", "button", "field", "add", "new", "update",
    "create", "delete", "edit", "view", "list", "test", "fix", "bug", "issue",
    "feature", "support", "able", "allow", "display", "show", "click", "select",
}


def search_terms(ticket: dict, limit: int) -> list[str]:
    """Ordered, de-duplicated terms to feed GitHub code search.

    Identifiers first (most specific → best precision), then notable title tokens.
    """
    terms: list[str] = []
    seen: set[str] = set()

    def _add(t: str) -> None:
        key = t.lower()
        if key and key not in seen and len(t) > 2:
            seen.add(key)
            terms.append(t)

    for ident in extract_identifiers(ticket):
        # strip a leading slash from route paths so search matches the segment
        _add(ident.lstrip("/").split("/")[0] if ident.startswith("/") else ident)

    for tok in re.findall(r"[A-Za-z][A-Za-z0-9]{3,}", ticket.get("title", "") or ""):
        if tok.lower() not in _STOP:
            _add(tok)

    return terms[:limit]
