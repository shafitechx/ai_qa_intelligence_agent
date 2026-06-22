# QA System Prompt — Versioning

> **The live operational source of truth is in the app, not this directory.**
> As of the prompt-versioning feature, every deployed prompt is recorded in the database
> (`qa_prompt_version` table) and managed from **Settings → QA System Prompt**:
> *Update New Prompt* (deploy a version) · *History of Prompts* (list, view, restore).
> That in-app history is the authoritative record of *what was live, when, and by whom*,
> with one-click restore.
>
> **This `docs/prompts/` directory is the curated design archive** — the human-authored
> rationale, change-tags, and test plans behind each major version (e.g. `prompt_v0.md`,
> `prompt_v1.md`). Use it to reason about *why* a prompt changed; use the in-app history
> to see and restore *what* is/was deployed.

The *live* prompt is stored at `config/system_prompt.txt` (mirrors the active DB version,
read fresh on every analysis — no rebuild, no restart).

Each `prompt_vN.md` here is a complete, paste-ready prompt plus a changelog of what it targets.
We iterate version by version until the output quality satisfies us.

---

## Workflow (per iteration)

1. Open the latest `prompt_vN.md`, copy everything inside the prompt block.
2. **Settings → QA System Prompt → Update New Prompt** → paste it → add a note → Save (active immediately, recorded in the in-app history).
3. Run 3–5 representative tickets (mix of FE-only, BE-only, and full-stack; include one high-risk).
4. Record what you observed in the **Version Log** table below (good / bad / empty reports / hallucinated names / totals).
5. Decide:
   - **Satisfied** → mark that version `Active`, optionally bake it into `prompts.py` as the new default.
   - **Not satisfied** → create `prompt_v{N+1}.md`, change ONE cluster of things, repeat.

> Change one thing at a time between versions. If you change five things and quality moves, you won't know which change did it.

---

## Naming & status

- Files: `prompt_v1.md`, `prompt_v2.md`, … (sortable, immutable once tested — never edit a tested version in place; make the next one).
- Status values: `Draft` · `Testing` · `Active` (currently live) · `Superseded` · `Rejected`.

---

## Version Log

| Version | Date | Base | Targets / Changes | Status | Result observed |
|---------|------|------|-------------------|--------|-----------------|
| [v0](prompt_v0.md) | 2026-06-17 | — | Frozen baseline = original `DEFAULT_SYSTEM_PROMPT` in `app/qa_engine/prompts.py` (verbatim) | Baseline / built-in default | Occasional empty reports on Groq (truncation); `[ComponentName]` placeholders leaking; risk_score ambiguous |
| [**v1**](prompt_v1.md) | 2026-06-17 | v0 | Budget hard-cap ≤45 (anti-truncation); risk_score = total/5 defined; concrete schema examples (kill placeholder leak); `maps_to_ac: []` when no ACs; conditional FE/BE split; consolidation relaxes at risk≥7; AC-coverage self-check; stronger anti-hallucination framing; STATUS simplified | **Testing** | _(fill in after running tickets)_ |

---

## Roll back

- **Fastest:** Settings → QA System Prompt → **History of Prompts** → open the version → **Restore this version** (one click, applied live).
- From this archive: open the relevant `prompt_vN.md`, copy its block, and deploy it via **Update New Prompt**.
- To the built-in code default: Settings → QA System Prompt → **Reset to default** (deactivates all versions; engine falls back to `DEFAULT_SYSTEM_PROMPT`).

---

## What this prompt does NOT control (needs code, not prompt)

These are runtime/post-processing mechanics — no prompt wording can change them. Tracked separately
in `docs/POC_v1.0_qmetry_pipeline.md`:

- **Groq JSON mode** (`response_format`) — forces valid JSON; biggest anti-empty-report lever. *Recommended 1-line code change.*
- **Test-count computation** — `total_tests`/`test_distribution.total` are recomputed in code so they always match the visible tests. *Optional.*
- **`_parse_response` deepcopy** — robustness when the model returns a partial object. *Optional.*

Until JSON mode is added, the v1 budget cap is what keeps Groq from truncating — so do not raise the 45-test ceiling while on Groq.
