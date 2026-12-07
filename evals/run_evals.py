#!/usr/bin/env python3
"""
Phase 0 — eval harness for test-coverage quality.

Runs the real QA pipeline for each ticket in eval_set.json and scores the output on
three quality signals, so changes (relevance gate, deeper Jira, targeted retrieval,
prompt versions) can be measured before/after instead of judged by feel:

  - AC coverage %      : of the gold ACs, how many are referenced by >=1 test (maps_to_ac)
  - Entity hit %       : of the gold real-entity names, how many appear in some test text
  - Placeholder count  : number of [Bracketed] placeholders left in test text (lower = more grounded)

Run inside the app environment (it needs Jira creds, the active LLM provider, Qdrant):

    docker compose exec app python evals/run_evals.py
    docker compose exec app python evals/run_evals.py --ticket BT-9557 --ticket AIP-478

Results are written timestamped to evals/results/<ts>.json for before/after comparison.

NOTE: analyze() persists a row to qa_reports as a side effect (same as a normal run).
That's expected — eval runs are real analyses.
"""
import argparse
import asyncio
import json
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
EVAL_SET = HERE / "eval_set.json"
RESULTS_DIR = HERE / "results"

# Matches [ComponentName] / [/api/endpoint] style placeholders in test text.
PLACEHOLDER_RE = re.compile(r"\[[^\]\n]{2,60}\]")


def _collect_tests(result: dict) -> list[dict]:
    tests: list[dict] = []
    for layer in ("frontend", "backend"):
        layer_obj = result.get(layer) or {}
        for cat in ("positive", "negative", "edge_cases"):
            for t in (layer_obj.get(cat) or []):
                if isinstance(t, dict):
                    tests.append(t)
    return tests


def _score(result: dict, expected_entities: list[str], expected_acs: list[str]) -> dict:
    tests = _collect_tests(result)
    texts = [str(t.get("text", "")) for t in tests]
    joined = "\n".join(texts).lower()

    covered: set[str] = set()
    for t in tests:
        for ac in (t.get("maps_to_ac") or []):
            covered.add(str(ac).strip())

    exp_acs = [str(a).strip() for a in expected_acs]
    acs_missing = [a for a in exp_acs if a not in covered]
    ac_pct = round(100 * (len(exp_acs) - len(acs_missing)) / len(exp_acs), 1) if exp_acs else None

    ents_missing = [e for e in expected_entities if e.lower() not in joined]
    ent_pct = round(100 * (len(expected_entities) - len(ents_missing)) / len(expected_entities), 1) if expected_entities else None

    placeholders = sum(len(PLACEHOLDER_RE.findall(tx)) for tx in texts)

    return {
        "total_tests": len(tests),
        "ac_coverage_pct": ac_pct,
        "acs_expected": len(exp_acs),
        "acs_missing": acs_missing,
        "entity_hit_pct": ent_pct,
        "entities_expected": len(expected_entities),
        "entities_missing": ents_missing,
        "placeholder_count": placeholders,
    }


async def _analyze(ticket_id: str) -> dict:
    from app.agents.qa_agent import QAIntelligenceAgent
    return await QAIntelligenceAgent().analyze(ticket_id, post_to_jira=False)


async def main(only: list[str] | None) -> int:
    data = json.loads(EVAL_SET.read_text(encoding="utf-8"))
    tickets = [t for t in data.get("tickets", []) if isinstance(t, dict) and t.get("ticket_id")]
    if only:
        tickets = [t for t in tickets if t["ticket_id"] in set(only)]
    if not tickets:
        print("No tickets to run (check eval_set.json / --ticket).")
        return 1

    results = []
    for t in tickets:
        tid = t["ticket_id"]
        print(f"-> {tid} ...", flush=True)
        try:
            res = await _analyze(tid)
            score = _score(res, t.get("expected_entities", []), t.get("expected_acs", []))
            score["error"] = None
        except Exception as exc:
            score = {"error": str(exc)}
        score["ticket_id"] = tid
        results.append(score)
        print("   ", {k: score.get(k) for k in ("ac_coverage_pct", "entity_hit_pct", "placeholder_count", "total_tests", "error")})

    RESULTS_DIR.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    out_path = RESULTS_DIR / f"{stamp}.json"
    out_path.write_text(json.dumps({"run_at": stamp, "results": results}, indent=2), encoding="utf-8")

    scored = [r for r in results if not r.get("error")]

    def _avg(key: str):
        vals = [r[key] for r in scored if r.get(key) is not None]
        return round(sum(vals) / len(vals), 1) if vals else None

    print("\n=== SUMMARY ===")
    print(f"tickets run        : {len(results)} ({len(scored)} ok, {len(results) - len(scored)} failed)")
    print(f"avg AC coverage %  : {_avg('ac_coverage_pct')}")
    print(f"avg entity hit %   : {_avg('entity_hit_pct')}")
    print(f"total placeholders : {sum(r.get('placeholder_count', 0) for r in scored)}")
    print(f"saved              : {out_path}")
    return 0


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    ap = argparse.ArgumentParser(description="Run the QA-coverage eval set and score the output.")
    ap.add_argument("--ticket", action="append", help="Only run these ticket id(s). Repeatable.")
    args = ap.parse_args()
    raise SystemExit(asyncio.run(main(args.ticket)))
