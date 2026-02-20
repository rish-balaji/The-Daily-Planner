from __future__ import annotations

import os
from typing import Any, Optional


def _has_openai_key() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def polish_daily_plan_text(result: dict[str, Any]) -> Optional[str]:
    """
    Optional LLM layer: a motivating kickoff + how to use the dashboard.
    Must not change the underlying plans or introduce medical advice.
    """
    if not _has_openai_key():
        return None

    try:
        from openai import OpenAI
    except Exception:
        return None

    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"

    coord = result.get("coordinator_notes", [])
    dash = result.get("weekly_dashboard", {})
    sleep = (dash.get("sleep") or {}).get("weekday", {})
    deficit = (dash.get("workout") or {}).get("deficit", {})
    cuisines = [x.get("cuisine_focus") for x in (dash.get("meals") or {}).get("cuisine_rotation", []) if x.get("cuisine_focus")]

    prompt = f"""
You are a friendly, practical coach who coordinates workouts + meals + sleep.

Non-negotiable rules:
- Do NOT provide medical advice, diagnoses, or treatment.
- Do NOT change the schedule, meal options, or workout plan.
- Keep it realistic and beginner-friendly; avoid guilt/shame.

Key week facts (do not change):
- Weekday wake: {sleep.get('wake_time')}
- Weekday bed: {sleep.get('bedtime')}
- Deficit class: {deficit.get('class')}
- Cuisines this week: {cuisines[:4]}

Coordinator notes to reflect:
{coord}

Write:
1) A 7–10 sentence kickoff that explains the “one coordinated system” idea (sleep anchor → recovery → training; meals for adherence).
2) Exactly 3 bullets titled "Your 3 priorities this week".
3) A short "Busy day fallback" (2–3 sentences) that preserves the plan spirit.

Format as plain text with line breaks.
""".strip()

    client = OpenAI(timeout=12.0)
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You are an expert health coach and product writer."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.6,
        max_tokens=650,
    )
    text = (resp.choices[0].message.content or "").strip()
    return text or None

