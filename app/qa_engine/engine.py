"""
QA Intelligence Engine: sends structured context to an LLM and parses the response.

Provider is chosen from the DB-backed registry (app/qa_engine/llm_providers.py).
Exactly one provider is active; the engine reads it fresh on every call so
switching providers is live (no restart). Two code paths cover everything:
  - provider_type 'anthropic' → Anthropic native SDK
  - provider_type 'openai'    → OpenAI-compatible SDK (OpenAI, Groq, Together, …)

Jira ticket guard: LLM calls are blocked unless context["ticket_id"] matches
a real Jira key pattern (e.g. BT-9367, NLTS-201).

Returns: (result_dict, usage_dict) — caller must unpack both.
usage_dict keys: input_tokens, output_tokens, cost_usd, provider, model
"""
import json
import re
import structlog

from app.qa_engine.prompts import build_system_prompt, build_user_prompt

log = structlog.get_logger()

_JIRA_TICKET_RE = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")


def _calc_cost(input_tokens: int, output_tokens: int, in_price: float, out_price: float) -> float:
    return round(
        (input_tokens / 1_000_000 * (in_price or 0.0))
        + (output_tokens / 1_000_000 * (out_price or 0.0)),
        6,
    )

_EMPTY_RESULT: dict = {
    "feature_analysis": {
        "feature_type": "",
        "test_budget": "",
        "risk_score": "",
        "risk_breakdown": {
            "data_loss_potential": 0,
            "security_impact": 0,
            "user_impact_pct": 0,
            "rollback_complexity": 0,
            "integration_complexity": 0,
            "total": "0/50",
        },
        "blast_radius": {"services": [], "regressions": [], "users": "", "rollback": ""},
        "test_distribution": {
            "frontend_positive": 0,
            "frontend_negative": 0,
            "frontend_edge": 0,
            "backend_positive": 0,
            "backend_negative": 0,
            "backend_edge": 0,
            "total": 0,
        },
        "justification": "",
    },
    "frontend": {
        "positive":    [],  # each item: {"text": "...", "maps_to_ac": [], "automation_hint": "ui"}
        "negative":    [],
        "edge_cases":  [],
    },
    "backend": {
        "positive":    [],  # each item: {"text": "...", "maps_to_ac": [], "automation_hint": "api"}
        "negative":    [],
        "edge_cases":  [],
    },
    "regression_impact": [],
    "risk_areas": [],
    "coverage_gaps": [],
    "assumptions": [],
    "deployment_readiness": {
        "feature_flag": "",
        "rollback_mechanism": "",
        "deployment_risk": "",
        "pre_deployment_checklist": [],
    },
    "self_review": {
        "total_tests": 0,
        "frontend_count": 0,
        "backend_count": 0,
        "budget_status": "",
        "final_assessment": "",
    },
}

_ZERO_USAGE: dict = {
    "input_tokens": 0,
    "output_tokens": 0,
    "cost_usd": 0.0,
    "provider": "",
    "model": "",
}


class QAIntelligenceEngine:
    async def generate(self, context: dict) -> tuple[dict, dict]:
        """
        Returns (result, usage) where:
          result — parsed QA coverage dict
          usage  — {input_tokens, output_tokens, cost_usd, provider, model}
        """
        ticket_id = context.get("ticket_id", "")

        if not _JIRA_TICKET_RE.match(ticket_id):
            log.error(
                "qa_engine.blocked",
                reason="invalid_ticket_id",
                ticket_id=ticket_id,
                detail="Ticket ID must match Jira key format (e.g. BT-9367). LLM call blocked.",
            )
            raise ValueError(
                f"Invalid ticket ID '{ticket_id}'. "
                "Must be a real Jira key (e.g. BT-9367, NLTS-201). "
                "LLM calls are only permitted for real Jira tickets."
            )

        from app.qa_engine.llm_providers import get_active_provider
        provider = await get_active_provider()
        if provider is None:
            raise RuntimeError(
                "No active LLM provider. Add one and click 'Use' in Settings → LLM Providers."
            )
        if not provider.api_key or not provider.model:
            raise RuntimeError(
                f"Provider '{provider.name}' is missing an API key or model. Configure it in Settings."
            )

        system_prompt = build_system_prompt()
        user_prompt = build_user_prompt(context)

        log.info("qa_engine.generate.start", ticket=ticket_id,
                 provider=provider.name, type=provider.provider_type, model=provider.model)

        if provider.provider_type == "anthropic":
            raw, usage = await self._call_anthropic(provider, system_prompt, user_prompt)
        else:
            raw, usage = await self._call_openai_compatible(provider, system_prompt, user_prompt)

        log.info(
            "qa_engine.generate.done",
            ticket=ticket_id,
            provider=provider.name,
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            cost_usd=usage["cost_usd"],
        )
        return self._parse_response(raw), usage

    async def _call_openai_compatible(self, provider, system_prompt: str, user_prompt: str) -> tuple[str, dict]:
        """OpenAI, Groq, Together, OpenRouter, Ollama, … — anything OpenAI-compatible."""
        from openai import AsyncOpenAI
        client = AsyncOpenAI(api_key=provider.api_key, base_url=provider.base_url or None)
        response = await client.chat.completions.create(
            model=provider.model,
            max_tokens=8192,
            temperature=0.2,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_prompt},
            ],
        )
        usage = response.usage
        in_tok  = usage.prompt_tokens if usage else 0
        out_tok = usage.completion_tokens if usage else 0
        return response.choices[0].message.content, {
            "input_tokens":  in_tok,
            "output_tokens": out_tok,
            "cost_usd":      _calc_cost(in_tok, out_tok, provider.input_price, provider.output_price),
            "provider":      provider.name,
            "model":         provider.model,
        }

    async def _call_anthropic(self, provider, system_prompt: str, user_prompt: str) -> tuple[str, dict]:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=provider.api_key)
        message = await client.messages.create(
            model=provider.model,
            max_tokens=16000,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        in_tok  = message.usage.input_tokens
        out_tok = message.usage.output_tokens
        return message.content[0].text, {
            "input_tokens":  in_tok,
            "output_tokens": out_tok,
            "cost_usd":      _calc_cost(in_tok, out_tok, provider.input_price, provider.output_price),
            "provider":      provider.name,
            "model":         provider.model,
        }

    def _parse_response(self, raw: str) -> dict:
        try:
            start = raw.find("{")
            end = raw.rfind("}") + 1
            if start >= 0 and end > start:
                parsed = json.loads(raw[start:end])
                result = dict(_EMPTY_RESULT)
                result.update(parsed)
                return result
        except json.JSONDecodeError:
            pass

        log.warning("qa_engine.parse.fallback", reason="non-json response")
        return dict(_EMPTY_RESULT) | {"feature_summary": raw[:500]}
