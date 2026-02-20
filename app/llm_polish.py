from __future__ import annotations

import os
from typing import Any, Optional


def _has_openai_key() -> bool:
    return bool(os.getenv("OPENAI_API_KEY", "").strip())


def polish_plan_text(result: dict[str, Any]) -> Optional[str]:
    """
    Optional LLM layer: produces coach-like encouragement + focus cues.
    It must not change the underlying plan structure, exercises, or guardrails.
    """
    if not _has_openai_key():
        return None

    try:
        from openai import OpenAI  # imported lazily so rule-based mode has zero dependency cost
    except Exception:
        return None

    model = os.getenv("OPENAI_MODEL", "gpt-4.1-mini").strip() or "gpt-4.1-mini"

    inputs_used = result.get("inputs_used", {})
    plan = result.get("plan", {})
    deficit = plan.get("deficit", {})
    caps = plan.get("caps", {})
    warnings = result.get("warnings", [])
    schedule = plan.get("weekly_schedule", [])

    schedule_compact = []
    for d in schedule:
        if d.get("type") != "workout":
            schedule_compact.append(f"{d.get('day')}: rest")
            continue
        session = d.get("session", {})
        fin = (session.get("finisher") or {}).get("selection", "fun finisher")
        schedule_compact.append(f"{d.get('day')}: {session.get('title', 'Workout')} (~{session.get('estimated_minutes', '?')} min) + finisher: {fin}")

    prompt = f"""
You are a friendly, motivating fitness coach writing a short plan briefing for a true beginner.

Non-negotiable rules:
- Do NOT give medical advice or diagnose conditions.
- Do NOT change the workout plan, exercises, sets/reps, or schedule.
- Do NOT add extra workouts, extra time, or "bonus" volume.
- Keep everything beginner-safe and sustainable.
- Use plain language (no heavy jargon). Keep it engaging, not cringe.

Context (inputs):
{inputs_used}

Deficit classification:
- kcal/day ~ {deficit.get('kcal_per_day')}
- class: {deficit.get('class')}

Guardrails:
- session_minutes_max: {caps.get('session_minutes_max')}
- weekly_minutes_max: {caps.get('weekly_minutes_max')}
- rir_default: {caps.get('rir_default')}

Coach notes / warnings to reflect (if any):
{warnings}

Weekly schedule (do not change; just reference):
{schedule_compact}

Write:
1) A 6–10 sentence "Coach kickoff" message that explains what this week is about.
2) A short bullet list titled "Your 3 focus rules" (exactly 3 bullets).
3) A one-line hype/intent cue for each workout day (e.g., "Mon — smooth reps, leave 2–4 in the tank").

Format as plain text with line breaks.
""".strip()

    client = OpenAI(timeout=12.0)
    resp = client.chat.completions.create(
        model=model,
        messages=[
            {"role": "system", "content": "You are an expert beginner fitness coach and product writer."},
            {"role": "user", "content": prompt},
        ],
        temperature=0.6,
        max_tokens=600,
    )
    text = (resp.choices[0].message.content or "").strip()
    return text or None

