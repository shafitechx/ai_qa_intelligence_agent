"""
QA Intelligence Engine: sends structured context to an LLM and parses the response.

Provider priority (first key found wins):
  1. Groq  — GROQ_API_KEY   (free, fast, llama-3.1-70b-versatile)
  2. Anthropic — ANTHROPIC_API_KEY  (claude-sonnet-4-6)
"""
import json
import structlog

from app.config import settings
from app.qa_engine.prompts import build_system_prompt, build_user_prompt

log = structlog.get_logger()


def _active_provider() -> str:
    if settings.groq_api_key:
        return "groq"
    if settings.anthropic_api_key:
        return "anthropic"
    raise RuntimeError(
        "No LLM API key configured. Set GROQ_API_KEY or ANTHROPIC_API_KEY in .env"
    )


class QAIntelligenceEngine:
    async def generate(self, context: dict) -> dict:
        provider = _active_provider()
        system_prompt = build_system_prompt()
        user_prompt = build_user_prompt(context)

        log.info("qa_engine.generate.start", ticket=context["ticket_id"], provider=provider)

        if provider == "groq":
            raw = await self._call_groq(system_prompt, user_prompt)
        else:
            raw = await self._call_anthropic(system_prompt, user_prompt)

        log.info("qa_engine.generate.done", ticket=context["ticket_id"], provider=provider)
        return self._parse_response(raw)

    async def _call_groq(self, system_prompt: str, user_prompt: str) -> str:
        from groq import AsyncGroq
        client = AsyncGroq(api_key=settings.groq_api_key)
        response = await client.chat.completions.create(
            model=settings.groq_model,
            max_tokens=8192,
            temperature=0.2,   # low = consistent, specific output; high = creative/generic
            messages=[
                {"role": "system", "content": system_prompt},
                {"role": "user",   "content": user_prompt},
            ],
        )
        return response.choices[0].message.content

    async def _call_anthropic(self, system_prompt: str, user_prompt: str) -> str:
        import anthropic
        client = anthropic.AsyncAnthropic(api_key=settings.anthropic_api_key)
        message = await client.messages.create(
            model=settings.claude_model,
            max_tokens=8192,
            system=system_prompt,
            messages=[{"role": "user", "content": user_prompt}],
        )
        return message.content[0].text

    def _parse_response(self, raw: str) -> dict:
        try:
            start = raw.find("{")
            end = raw.rfind("}") + 1
            if start >= 0 and end > start:
                return json.loads(raw[start:end])
        except json.JSONDecodeError:
            pass

        log.warning("qa_engine.parse.fallback", reason="non-json response")
        return {
            "feature_summary": raw[:200],
            "impacted_modules": [],
            "business_rules": [],
            "functional_coverage": [],
            "validation_coverage": [],
            "ui_coverage": [],
            "api_coverage": [],
            "risk_areas": [],
            "missing_validations": [],
            "regression_recommendations": [],
            "related_documentation": [],
        }
