from __future__ import annotations

import hashlib
import math
import random
from typing import Any, Literal, Optional

from .models import ShiftWork, SleepPlanRequest, SleepProblem, YesNo


Minute = int


def _seed_from_request(req: SleepPlanRequest) -> int:
    raw = "|".join(
        [
            str(req.age_years or ""),
            req.current_bedtime,
            req.wake_time_weekday,
            str(req.wake_time_weekend or ""),
            str(req.sleep_duration_estimate_hours or ""),
            str(req.work_school_start_time or ""),
            str(req.commute_minutes or ""),
            req.shift_work.value,
            str(req.caffeine_type or ""),
            str(req.caffeine_latest_time or ""),
            req.naps.value,
            str(req.nap_time or ""),
            str(req.nap_duration_minutes or ""),
            req.screen_last_hour.value,
            ",".join([p.value for p in req.sleep_problems]),
        ]
    )
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return int(h[:8], 16)


def _parse_hhmm(value: str) -> Minute:
    """
    Expects 24h 'HH:MM' (from <input type="time">).
    """
    hh, mm = value.strip().split(":")
    return int(hh) * 60 + int(mm)


def _fmt_hhmm(m: Minute) -> str:
    m = m % (24 * 60)
    hh = m // 60
    mm = m % 60
    return f"{hh:02d}:{mm:02d}"


def _duration_minutes(start: Minute, end: Minute) -> Minute:
    """
    Duration from start to end assuming sleep crosses midnight if needed.
    """
    if end >= start:
        return end - start
    return (24 * 60 - start) + end


def _subtract_minutes(t: Minute, minutes: int) -> Minute:
    return (t - minutes) % (24 * 60)


def _add_minutes(t: Minute, minutes: int) -> Minute:
    return (t + minutes) % (24 * 60)


def _sleep_target_by_age(age_years: Optional[int]) -> dict[str, Any]:
    # General guidance; not medical advice.
    if age_years is None:
        return {"range_hours": "7–9", "target_hours": 8.0, "note": "General adult guidance; we’ll tune based on your consistency and energy."}
    if age_years <= 13:
        return {"range_hours": "9–11", "target_hours": 10.0, "note": "Younger teens usually need more sleep."}
    if age_years <= 17:
        return {"range_hours": "8–10", "target_hours": 9.0, "note": "Teen sleep needs are often higher."}
    if age_years <= 64:
        return {"range_hours": "7–9", "target_hours": 8.0, "note": "Most adults do best around 7–9 hours."}
    return {"range_hours": "7–8", "target_hours": 7.5, "note": "Older adults often do well with 7–8 hours and strong routine consistency."}


def _weekday_anchor_wake(req: SleepPlanRequest, wake_weekday: Minute) -> tuple[Minute, list[str]]:
    """
    Choose a stable wake-time anchor.
    - If a start time is given, compute a "required wake" = start - commute - prep buffer.
    - Anchor is the earlier of user weekday wake and required wake.
    """
    notes: list[str] = []
    if req.shift_work == ShiftWork.yes:
        notes.append("Shift work detected: we’ll keep the plan conservative and focus on the most stable wake-time you can maintain.")
        return wake_weekday, notes

    if not req.work_school_start_time:
        return wake_weekday, notes

    start = _parse_hhmm(req.work_school_start_time)
    commute = int(req.commute_minutes or 0)
    prep_buffer = 60  # minutes to get ready + a little margin
    required_wake = _subtract_minutes(start, commute + prep_buffer)
    # pick earlier (more conservative) wake anchor
    anchor = required_wake if required_wake < wake_weekday else wake_weekday
    notes.append(f"Wake-time anchor is based on your schedule: {_fmt_hhmm(anchor)}.")
    return anchor, notes


def _cap_weekend_drift(anchor_wake: Minute, weekend_wake: Minute) -> tuple[Minute, list[str]]:
    notes: list[str] = []
    # Compute drift in minutes in the "later" direction only.
    drift = (weekend_wake - anchor_wake) % (24 * 60)
    if drift > 12 * 60:
        drift = 0  # weekend earlier than anchor; that's fine

    if drift <= 60:
        return weekend_wake, notes
    if drift <= 90:
        notes.append("Weekend wake-time is a bit later than weekdays. That’s okay—try to keep it within ~60 minutes when possible.")
        return weekend_wake, notes

    capped = _add_minutes(anchor_wake, 60)
    notes.append("Big weekend sleep-in detected. To reduce Monday ‘jet lag’, we’ll cap weekend wake-time to ~60 minutes later than weekdays.")
    return capped, notes


def _bedtime_logic(
    req: SleepPlanRequest,
    current_bed: Minute,
    anchor_wake: Minute,
    target_hours: float,
) -> dict[str, Any]:
    target_sleep_min = int(round(target_hours * 60))
    ideal_bed = _subtract_minutes(anchor_wake, target_sleep_min)

    # Problem-specific gentle adjustments.
    problems = set(req.sleep_problems)

    # For sleep-onset issues, avoid pushing bedtime earlier immediately.
    if SleepProblem.trouble_falling_asleep in problems:
        if _duration_minutes(current_bed, anchor_wake) > target_sleep_min + 60:
            # If time-in-bed is much longer than target, start closer to "ideal" but not earlier than current.
            ideal_bed = max(ideal_bed, current_bed)
        else:
            ideal_bed = max(ideal_bed, current_bed)

    # For early waking, nudge bedtime earlier (but still gradual).
    if SleepProblem.early_waking in problems:
        ideal_bed = _subtract_minutes(ideal_bed, 15)

    # Final recommended bedtime (still subject to ramp).
    return {
        "ideal_bedtime": ideal_bed,
        "target_sleep_minutes": target_sleep_min,
        "notes": [
            "We anchor wake time first, then place bedtime to match a reasonable sleep target.",
            "If you struggle to fall asleep, we avoid forcing an earlier bedtime—consistency beats time-in-bed.",
        ],
    }


def _ramp_plan(current_bed: Minute, target_bed: Minute) -> dict[str, Any]:
    """
    Gradual bedtime adjustment:
    - Max 15–30 min change every 2–3 days
    - Build a 2-week ramp if the shift is large (>60 min).
    """
    # Compute shift as signed minutes in [-720, 720] (shortest direction)
    diff = (target_bed - current_bed) % (24 * 60)
    if diff > 12 * 60:
        diff -= 24 * 60  # negative shift (earlier)

    abs_diff = abs(diff)
    if abs_diff <= 30:
        return {
            "needed": False,
            "summary": "No big shift needed—keep bedtime consistent.",
            "steps": [],
            "max_step_minutes": 30,
        }

    step = 15 if abs_diff > 90 else 20
    days_per_step = 2
    steps_needed = int(math.ceil(abs_diff / step))

    steps = []
    bed = current_bed
    direction = 1 if diff > 0 else -1  # later if positive, earlier if negative

    for i in range(min(steps_needed, 7)):  # cap to ~2 weeks (7 steps × 2 days = 14 days)
        bed = (bed + direction * step) % (24 * 60)
        steps.append(
            {
                "days": f"Days {i*days_per_step+1}–{i*days_per_step+days_per_step}",
                "bedtime": _fmt_hhmm(bed),
                "note": "Keep wake time fixed. If you miss a day, just resume—don’t ‘double shift’.",
            }
        )

    return {
        "needed": True,
        "summary": "We’ll shift bedtime gradually (15–20 min every 2 days) until you’re on the target schedule.",
        "steps": steps,
        "max_step_minutes": step,
        "days_per_step": days_per_step,
    }


def _wind_down_system(req: SleepPlanRequest) -> dict[str, Any]:
    vibe_options = [
        "Reading (paper or e-ink) + warm light",
        "Light stretching + breathing",
        "Guided meditation (short)",
        "Calm playlist + tidy-up reset",
        "Quick journal dump (3 lines) + next-day top 1 task",
    ]

    screen_note = None
    if req.screen_last_hour == YesNo.yes:
        screen_note = "You said screens happen in the last hour. We’ll keep it realistic: start by making the last 10 minutes screen-free, then grow it."

    return {
        "two_min": [
            "Dim the lights.",
            "10 slow breaths (long exhale).",
            "Pick tomorrow’s first tiny task (1 sentence).",
        ],
        "ten_min": [
            "5 minutes: choose your vibe (reading/stretching/meditation).",
            "2 minutes: prep your sleep environment (cooler room, water nearby).",
            "3 minutes: slow breathing + ‘brain dump’ note if thoughts loop.",
        ],
        "twenty_min": [
            "10 minutes: vibe activity (reading or guided meditation).",
            "5 minutes: gentle mobility (neck/hips/hamstrings) OR warm shower.",
            "5 minutes: journal dump + gratitude/‘done list’ (reduce mental load).",
        ],
        "choose_your_vibe": vibe_options,
        "screen_note": screen_note,
    }


def _caffeine_nap_guardrails(req: SleepPlanRequest, bedtime: Minute) -> dict[str, Any]:
    guardrails: list[str] = []
    if req.caffeine_latest_time:
        latest = _parse_hhmm(req.caffeine_latest_time)
        hours_before_bed = _duration_minutes(latest, bedtime) / 60.0
        if hours_before_bed < 8:
            guardrails.append("Caffeine cutoff: aim for last caffeine at least ~8 hours before bedtime (start by moving it 60 minutes earlier).")
        else:
            guardrails.append("Caffeine timing looks reasonable; keep it consistent day to day.")
    else:
        guardrails.append("If caffeine affects you, a simple rule is: keep it earlier in the day and avoid it in the last ~8 hours before bed.")

    if req.naps == YesNo.yes:
        dur = int(req.nap_duration_minutes or 0)
        if dur > 30:
            guardrails.append("Nap cap: keep naps to ~10–30 minutes to protect nighttime sleep.")
        if req.nap_time:
            nt = _parse_hhmm(req.nap_time)
            # after 3pm
            if nt >= 15 * 60:
                guardrails.append("Nap timing: try to keep naps before ~3pm when possible.")
    else:
        guardrails.append("No naps is totally fine. If you do nap, keep it short and early.")

    return {"guardrails": guardrails}


def _red_flags(req: SleepPlanRequest) -> list[str]:
    problems = set(req.sleep_problems)
    flags: list[str] = []

    if SleepProblem.snoring in problems and SleepProblem.daytime_sleepiness in problems:
        flags.append("Snoring + daytime sleepiness can be a sign of a sleep-breathing issue. Consider discussing this with a clinician or sleep specialist.")

    if SleepProblem.daytime_sleepiness in problems and SleepProblem.trouble_falling_asleep in problems and SleepProblem.waking_at_night in problems:
        flags.append("Multiple significant sleep problems selected. If this has been persistent or severe, consider professional support while you also try the routine changes.")

    if SleepProblem.anxiety_stress_at_night in problems:
        flags.append("If anxiety/stress at night feels severe or is worsening, consider talking to a qualified mental health professional. We’ll keep routines gentle and supportive.")

    return flags


def _troubleshooting(req: SleepPlanRequest) -> list[dict[str, Any]]:
    rules: list[dict[str, Any]] = []
    problems = set(req.sleep_problems)

    rules.append(
        {
            "if": "You had a bad night",
            "then": [
                "Keep wake time the same.",
                "Avoid compensating with a huge sleep-in.",
                "If needed, take a short early nap (10–20 min) instead of a long one.",
            ],
        }
    )

    if SleepProblem.trouble_falling_asleep in problems:
        rules.append(
            {
                "if": "You’re not sleepy at bedtime",
                "then": [
                    "Do a 10-minute wind-down routine and reassess.",
                    "If still wide awake, do something calm in dim light (reading) until sleepy—then bed.",
                    "Keep wake time fixed the next morning.",
                ],
            }
        )

    if SleepProblem.waking_at_night in problems:
        rules.append(
            {
                "if": "You wake up at night",
                "then": [
                    "Keep lights dim; avoid clock-watching.",
                    "Try 5 slow breaths + a body scan.",
                    "If awake > ~20 minutes, get up briefly for a calm activity, then return when sleepy.",
                ],
            }
        )

    if SleepProblem.early_waking in problems:
        rules.append(
            {
                "if": "You wake up too early",
                "then": [
                    "Stay consistent with wake time (don’t chase sleep).",
                    "Get bright light exposure earlier in the day if possible.",
                    "Keep bedtime shifts gradual; don’t move bedtime earlier by hours overnight.",
                ],
            }
        )

    if SleepProblem.daytime_sleepiness in problems:
        rules.append(
            {
                "if": "You feel sleepy during the day",
                "then": [
                    "Prioritize a consistent wake time and enough time-in-bed to hit your target range.",
                    "Use short early naps if needed; avoid long late naps.",
                ],
            }
        )

    return rules


def reasonableness_check(plan: dict[str, Any]) -> dict[str, Any]:
    wk = plan.get("recommended_schedule", {}).get("weekday", {})
    wd_bed = wk.get("bedtime")
    wd_wake = wk.get("wake_time")
    ok_shift = plan.get("ramp_plan", {}).get("max_step_minutes", 30) <= 30

    checklist = {
        "wake_time_anchor_present": bool(wd_wake),
        "bedtime_present": bool(wd_bed),
        "no_instant_multi_hour_shift": ok_shift,
        "includes_wind_down_routine": bool(plan.get("wind_down")),
        "includes_troubleshooting_rules": bool(plan.get("troubleshooting")),
        "red_flags_checked": True,
    }
    passed = all(checklist.values())
    return {"passed": passed, "details": checklist}


def generate_sleep_plan(req: SleepPlanRequest) -> dict[str, Any]:
    seed = _seed_from_request(req)
    rng = random.Random(seed)

    current_bed = _parse_hhmm(req.current_bedtime)
    wake_weekday = _parse_hhmm(req.wake_time_weekday)
    wake_weekend = _parse_hhmm(req.wake_time_weekend) if req.wake_time_weekend else _add_minutes(wake_weekday, 60)

    target = _sleep_target_by_age(req.age_years)
    anchor_wake, anchor_notes = _weekday_anchor_wake(req, wake_weekday)
    capped_weekend, weekend_notes = _cap_weekend_drift(anchor_wake, wake_weekend)

    bedtime_logic = _bedtime_logic(req, current_bed, anchor_wake, float(target["target_hours"]))
    ideal_bed = int(bedtime_logic["ideal_bedtime"])
    ramp = _ramp_plan(current_bed, ideal_bed)

    # Caffeine + nap rules depend on recommended bedtime (ideal).
    guard = _caffeine_nap_guardrails(req, ideal_bed)

    warnings = _red_flags(req)
    if req.shift_work == ShiftWork.yes:
        warnings.append("Shift work can make sleep planning trickier. This plan focuses on stability and small wins; customize based on your actual shifts.")

    if req.sleep_duration_estimate_hours is not None and req.sleep_duration_estimate_hours < 6:
        warnings.append("You reported short sleep. Start with consistency and gradual adjustments—if severe or persistent, consider professional support.")

    current_duration = _duration_minutes(current_bed, wake_weekday)

    plan = {
        "intake_normalized": {
            "current_bedtime": req.current_bedtime,
            "wake_time_weekday": req.wake_time_weekday,
            "wake_time_weekend": req.wake_time_weekend or _fmt_hhmm(wake_weekend),
            "weekday_sleep_window_minutes": current_duration,
            "weekend_weekday_wake_diff_minutes": (_parse_hhmm(req.wake_time_weekend) - wake_weekday) % (24 * 60) if req.wake_time_weekend else 60,
            "caffeine_latest_time": req.caffeine_latest_time,
            "naps": req.naps.value,
            "screen_last_hour": req.screen_last_hour.value,
            "sleep_problems": [p.value for p in req.sleep_problems],
        },
        "validation_guardrails": {
            "sleep_target_range_hours": target["range_hours"],
            "sleep_target_hours": target["target_hours"],
            "shift_limits": "Adjust bedtime by ~15–30 minutes every 2–3 days (not hours overnight).",
            "caffeine_guardrails": guard["guardrails"],
            "nap_guardrails": "If napping: keep 10–30 min and earlier in the day when possible.",
            "red_flags": "If snoring + daytime sleepiness or severe insomnia, consider professional evaluation.",
        },
        "recommended_schedule": {
            "weekday": {
                "wake_time": _fmt_hhmm(anchor_wake),
                "bedtime": _fmt_hhmm(ideal_bed),
                "time_in_bed_target": f"{target['range_hours']} hours (aim ~{target['target_hours']:.1f})",
            },
            "weekend": {
                "wake_time": _fmt_hhmm(capped_weekend),
                "bedtime": _fmt_hhmm(_subtract_minutes(capped_weekend, int(round(float(target['target_hours']) * 60)))),
                "note": "Keep weekend wake within ~60 minutes of weekdays to reduce Monday ‘jet lag’.",
            },
        },
        "ramp_plan": ramp,
        "wind_down": _wind_down_system(req),
        "troubleshooting": _troubleshooting(req),
        "weekly_check_in_metrics": [
            {"metric": "Sleep latency", "how": "How long it took to fall asleep (minutes)."},
            {"metric": "Night wakeups", "how": "How many times you woke up and roughly how long."},
            {"metric": "Energy score", "how": "Rate your daytime energy 1–10."},
            {"metric": "Consistency", "how": "How close you stayed to your wake-time anchor (± minutes)."},
        ],
        "coach_notes": [*anchor_notes, *weekend_notes, *bedtime_logic["notes"]],
    }

    check = reasonableness_check(plan)

    inputs_used = {
        "age_years": req.age_years,
        "current_bedtime": req.current_bedtime,
        "wake_time_weekday": req.wake_time_weekday,
        "wake_time_weekend": req.wake_time_weekend,
        "work_school_start_time": req.work_school_start_time,
        "commute_minutes": req.commute_minutes,
        "shift_work": req.shift_work.value,
        "caffeine_type": req.caffeine_type,
        "caffeine_latest_time": req.caffeine_latest_time,
        "naps": req.naps.value,
        "nap_time": req.nap_time,
        "nap_duration_minutes": req.nap_duration_minutes,
        "screen_last_hour": req.screen_last_hour.value,
        "sleep_problems": [p.value for p in req.sleep_problems],
    }

    return {
        "inputs_used": inputs_used,
        "warnings": warnings,
        "plan": plan,
        "checklist_passed": bool(check["passed"]),
        "checklist": check,
    }

