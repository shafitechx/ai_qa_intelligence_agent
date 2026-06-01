"""
QA Intelligence Engine: sends structured context to an LLM and parses the response.

Provider priority (first key found wins):
  1. Groq  — GROQ_API_KEY   (free, fast, llama-3.3-70b-versatile)
  2. Anthropic — ANTHROPIC_API_KEY  (claude-sonnet-4-6)

Jira ticket guard: LLM calls are blocked unless context["ticket_id"] matches
a real Jira key pattern (e.g. BT-9367, NLTS-201). Never call the LLM for demo
or test runs — every token must be backed by a real ticket.

Returns: (result_dict, usage_dict) — caller must unpack both.
usage_dict keys: input_tokens, output_tokens, cost_usd, provider, model
"""
import json
import re
import structlog

from app.config import settings
from app.qa_engine.prompts import build_system_prompt, build_user_prompt

log = structlog.get_logger()

_JIRA_TICKET_RE = re.compile(r"^[A-Z][A-Z0-9]+-\d+$")

# Pricing per million tokens (USD) — Anthropic published rates
_ANTHROPIC_PRICING: dict[str, dict[str, float]] = {
    "claude-sonnet-4-6":           {"input": 3.00,  "output": 15.00},
    "claude-sonnet-4-5":           {"input": 3.00,  "output": 15.00},
    "claude-opus-4-7":             {"input": 15.00, "output": 75.00},
    "claude-haiku-4-5-20251001":   {"input": 0.80,  "output": 4.00},
}
_ANTHROPIC_DEFAULT_PRICING = {"input": 3.00, "output": 15.00}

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
        "positive": [],
        "negative": [],
        "edge_cases": [],
    },
    "backend": {
        "positive": [],
        "negative": [],
        "edge_cases": [],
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


def _active_provider() -> str:
    if settings.groq_api_key:
        return "groq"
    if settings.anthropic_api_key:
        return "anthropic"
    raise RuntimeError(
        "No LLM API key configured. Set GROQ_API_KEY or ANTHROPIC_API_KEY in .env"
    )


def _calc_anthropic_cost(model: str, input_tokens: int, output_tokens: int) -> float:
    pricing = _ANTHROPIC_PRICING.get(model, _ANTHROPIC_DEFAULT_PRICING)
    return round(
        (input_tokens / 1_000_000 * pricing["input"])
        + (output_tokens / 1_000_000 * pricing["output"]),
        6,
    )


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

        provider = _active_provider()
        system_prompt = build_system_prompt()
        user_prompt = build_user_prompt(context)

        log.info("qa_engine.generate.start", ticket=ticket_id, provider=provider)

        if provider == "groq":
            raw, usage = await self._call_groq(system_prompt, user_prompt)
        else:
            raw, usage = await self._call_anthropic(system_prompt, user_prompt)

        log.info(
            "qa_engine.generate.done",
            ticket=ticket_id,
            provider=provider,
            input_tokens=usage["input_tokens"],
            output_tokens=usage["output_tokens"],
            cost_usd=usage["cost_usd"],
        )
        return self._parse_response(raw), usage

    async def _call_groq(self, system_prompt: str, user_prompt: str) -> tuple[str, dict]:
        from groq import AsyncGroq
        client = AsyncGroq(api_key=settings.groq_api_key)
        response = await client.chat.completions.create(
            model=settings.groq_model,
            max_tokens=8192,
            temperature=0.2,
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_prompt},
            ],
        )
        usage = response.usage
        return response.choices[0].message.content, {
            "input_tokens":  usage.prompt_tokens if usage else 0,
            "output_tokens": usage.completion_tokens if usage else 0,
            "cost_usd":      0.0,  # Groq free tier
            "provider":      "groq",
            "model":         settings.groq_model,
        }

    async def _call_anthropic(self, system_prompt: str, user_prompt: str) -> tuple[str, dict]:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        message = await client.messages.create(
            model=settings.claude_model,
            max_tokens=16000,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        input_tok  = message.usage.input_tokens
        output_tok = message.usage.output_tokens
        return message.content[0].text, {
            "input_tokens":  input_tok,
            "output_tokens": output_tok,
            "cost_usd":      _calc_anthropic_cost(settings.claude_model, input_tok, output_tok),
            "provider":      "anthropic",
            "model":         settings.claude_model,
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
