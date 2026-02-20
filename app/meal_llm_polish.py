from __future__ import annotations

import os
from typing import Any, Optional


def _has_openai_key() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def polish_meal_plan_text(result: dict[str, Any]) -> Optional[str]:
    """
    Optional LLM layer: produces a culturally respectful, coach-like kickoff.
    It must not change the underlying meal plan structure or add medical claims.
    """
    if not _has_openai_key():
        return None

    try:
        from openai import OpenAI
    except Exception:
        return None

    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"

    plan = result.get("plan", {})
    conf = plan.get("confirmation_summary", {})
    warnings = result.get("warnings", [])
    week = plan.get("week", [])

    compact = []
    for d in week:
        compact.append(f"{d.get('day')}: cuisine={d.get('cuisine_focus')} | breakfast={d.get('breakfast', {}).get('choose_1_of', [])[:2]} | lunch={d.get('lunch', {}).get('choose_1_of', [])[:2]}")

    prompt = f"""
You are a friendly, culturally respectful nutrition coach.

Non-negotiable rules:
- Do NOT provide medical advice, diagnoses, or treatment.
- Do NOT make medical claims (e.g., "this will lower A1C").
- Do NOT change the meal plan options; you can only explain how to use them.
- Keep it enjoyable and sustainable (no shame, no extreme restriction).

User inputs (confirmation):
{conf}

Warnings to reflect (if any):
{warnings}

Week preview (do not change; just reference):
{compact}

Write:
1) A 6–10 sentence "How to use this week" kickoff.
2) A short bullet list titled "Your 3 easy wins" (exactly 3 bullets).
3) A one-line “comfort + treat” reminder that normalizes enjoyment and portioning.

Format as plain text with line breaks.
""".strip()

    client = OpenAI(timeout=12.0)
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You are an expert nutrition product designer and coach-like writer."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.6,
        max_tokens=600,
    )
    text = (resp.choices[0].message.content or "").strip()
    return text or None

