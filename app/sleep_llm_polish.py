from __future__ import annotations

import os
from typing import Any, Optional


def _has_openai_key() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def polish_sleep_plan_text(result: dict[str, Any]) -> Optional[str]:
    """
    Optional LLM layer: produces a coach-like kickoff + adherence framing.
    It must not change the underlying schedule, and must avoid medical advice.
    """
    if not _has_openai_key():
        return None

    try:
        from openai import OpenAI
    except Exception:
        return None

    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"

    inputs_used = result.get("inputs_used", {})
    plan = result.get("plan", {})
    sched = plan.get("recommended_schedule", {})
    ramp = plan.get("ramp_plan", {})
    warnings = result.get("warnings", [])

    prompt = f"""
You are a friendly, practical sleep coach.

Non-negotiable rules:
- Do NOT provide medical advice, diagnoses, or treatment.
- Do NOT change the sleep schedule (wake/bed times) or ramp steps.
- Keep it realistic and behavior-focused. No guilt. No perfectionism.

Inputs:
{inputs_used}

Recommended schedule (do not change):
{sched}

Ramp plan (do not change):
{ramp}

Warnings / red flags to reflect gently (if any):
{warnings}

Write:
1) A 6–10 sentence "Coach kickoff" explaining the wake-time anchor + gradual shift idea.
2) Exactly 3 bullets titled "Your 3 non-negotiables this week".
3) A short reassurance line for a bad night (1–2 sentences).

Format as plain text with line breaks.
""".strip()

    client = OpenAI(timeout=12.0)
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You are an expert sleep coach and product writer."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.6,
        max_tokens=600,
    )
    text = (resp.choices[0].message.content or "").strip()
    return text or None

