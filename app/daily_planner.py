from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Optional

from .models import DeficitType, Gender, MealPlanRequest, PlanRequest, SleepPlanRequest, WeightUnit
from .meal_planner import generate_meal_plan
from .planner import generate_plan
from .sleep_planner import generate_sleep_plan


@dataclass(frozen=True)
class DailyPlannerInputSummary:
    deficit_defaulted: bool
    workout_days_adjusted: bool
    workouts_per_week_input: int
    workouts_per_week_used: int


def _safe_default_deficit() -> tuple[DeficitType, float]:
    # Conservative default if user doesn't provide deficit.
    return (DeficitType.kcal_per_day, 250.0)


def _tired_recovery_flag(sleep_result: dict) -> bool:
    # Simple v1 heuristic.
    warnings = (sleep_result.get("warnings") or [])
    ramp_needed = bool((sleep_result.get("plan") or {}).get("ramp_plan", {}).get("needed"))
    has_daytime_sleepiness = "daytime sleepiness" in (sleep_result.get("inputs_used", {}).get("sleep_problems") or [])
    return ramp_needed or has_daytime_sleepiness or any("daytime sleepiness" in w.lower() for w in warnings)


def _enforce_recovery_conflicts(
    workout_result: dict,
    meal_result: dict,
    sleep_result: dict,
    inputs: DailyPlannerInputSummary,
) -> dict[str, Any]:
    notes: list[str] = []
    deficit_class = (workout_result.get("plan") or {}).get("deficit", {}).get("class")

    if inputs.deficit_defaulted:
        notes.append("Deficit target wasn’t provided, so I used a conservative default (250 kcal/day). You can change this anytime.")

    if inputs.workout_days_adjusted:
        notes.append(
            "To protect recovery (especially when cutting), I reduced workout frequency slightly. You can increase again once sleep and energy feel stable."
        )

    if deficit_class in ("aggressive", "too_aggressive"):
        notes.append("Deficit is on the aggressive side, so the plan stays recovery-forward: lower impact finishers, conservative progression, and more consistency focus.")

    tired = _tired_recovery_flag(sleep_result)
    if tired:
        notes.append("Sleep looks like the priority lever this week. Workouts stay effective but easier to recover from.")
        # Make finishers low-arousal / low-impact (post-process workout plan).
        weekly = (workout_result.get("plan") or {}).get("weekly_schedule") or []
        for d in weekly:
            if d.get("type") != "workout":
                continue
            session = d.get("session") or {}
            fin = session.get("finisher") or {}
            if not fin:
                continue
            fin["selection"] = "Incline walk intervals (easy-moderate)"
            fin["category"] = "fun_cardio"
            fin["scaling"] = "Keep it easy (talk-test). The goal is circulation, not exhaustion."
            session["finisher"] = fin
            d["session"] = session

    # Meal module stays cuisine-first; we only add coordinator notes.
    if (meal_result.get("plan") or {}).get("week"):
        notes.append("Meals are built as flexible rotations. Pick one option per meal and keep the comfort+treat rituals (that’s how this stays sustainable).")

    # Sleep vs caffeine: add a top-level reminder (sleep module already includes guardrails).
    if (sleep_result.get("inputs_used") or {}).get("caffeine_latest_time"):
        notes.append("If sleep is the goal, caffeine timing is the easiest knob: move the last caffeine earlier in small steps (30–60 minutes).")

    return {"notes": notes}


def _daily_bedtime_targets(sleep_result: dict) -> dict[str, str]:
    """
    Map Mon–Sun to bedtime targets (uses ramp steps if present).
    """
    plan = sleep_result.get("plan") or {}
    ramp = (plan.get("ramp_plan") or {})
    weekday_bed = (plan.get("recommended_schedule") or {}).get("weekday", {}).get("bedtime")
    if not ramp.get("needed"):
        return {d: weekday_bed for d in ["Mon", "Tue", "Wed", "Thu", "Fri"]} | {"Sat": (plan.get("recommended_schedule") or {}).get("weekend", {}).get("bedtime"), "Sun": (plan.get("recommended_schedule") or {}).get("weekend", {}).get("bedtime")}

    steps = ramp.get("steps") or []

    def step_for_day_index(day_index_1_to_7: int) -> Optional[str]:
        # Steps are ordered: Days 1–2, 3–4, ...
        for s in steps:
            label = str(s.get("days", ""))
            if not label.lower().startswith("days"):
                continue
            # parse simple "Days a–b"
            parts = label.replace("Days", "").strip().split("–")
            if len(parts) != 2:
                continue
            try:
                a = int(parts[0].strip())
                b = int(parts[1].strip())
            except Exception:
                continue
            if a <= day_index_1_to_7 <= b:
                return s.get("bedtime")
        return None

    mapping: dict[str, str] = {}
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    for idx, day in enumerate(days, start=1):
        bt = step_for_day_index(idx) or weekday_bed
        # Weekend bedtime comes from weekend schedule if ramp doesn't specify (keep consistent)
        if day in ("Sat", "Sun"):
            bt = (plan.get("recommended_schedule") or {}).get("weekend", {}).get("bedtime") or bt
        mapping[day] = bt
    return mapping


def _micro_habits(workout_result: dict, meal_result: dict, sleep_result: dict) -> list[str]:
    habits: list[str] = []
    deficit_class = (workout_result.get("plan") or {}).get("deficit", {}).get("class")
    tired = _tired_recovery_flag(sleep_result)

    if tired:
        habits.append("10-minute wind-down (choose your vibe) tonight.")
    else:
        habits.append("2-minute wind-down minimum (lights dim + slow breathing).")

    if deficit_class in ("aggressive", "too_aggressive"):
        habits.append("Add one easy walk (10–20 min) on a rest day to support recovery without frying you.")

    # Meal adherence lever
    habits.append("Protein+fiber anchor: add ONE extra veg or dal/beans portion to a main meal.")

    return habits[:2]


def generate_daily_plan(
    workout_req: PlanRequest,
    meal_req: MealPlanRequest,
    sleep_req: SleepPlanRequest,
    workouts_per_week_input: int,
    deficit_defaulted: bool,
) -> dict[str, Any]:
    # 1) Run sleep first to detect recovery risk.
    sleep_result = generate_sleep_plan(sleep_req)

    # 2) Decide if we should slightly downshift workout frequency.
    workout_days_used = workout_req.workouts_per_week
    workout_days_adjusted = False

    tired = _tired_recovery_flag(sleep_result)
    # Conservative coordinator rule: if user is tired AND wants 6–7 days, pull back.
    if tired and workout_days_used >= 6:
        workout_days_used = 5
        workout_days_adjusted = True

    # If deficit looks too aggressive and frequency is high, protect recovery.
    # We don't know deficit class until we generate; use a heuristic based on deficit value when possible.
    # If user entered a huge kcal/day equivalent via the workout module, the workout generator will also warn;
    # the orchestrator adds one additional recovery safeguard.
    # (This avoids circular dependency.)
    # For simplicity, treat kcal/day > 750 as too aggressive when provided directly.
    if workout_req.deficit_type == DeficitType.kcal_per_day and workout_req.deficit_value > 750 and workout_days_used >= 5:
        workout_days_used = 4
        workout_days_adjusted = True

    if workout_days_used != workout_req.workouts_per_week:
        workout_req = PlanRequest(**{**workout_req.model_dump(), "workouts_per_week": workout_days_used})

    workout_result = generate_plan(workout_req)
    meal_result = generate_meal_plan(meal_req)

    inputs_summary = DailyPlannerInputSummary(
        deficit_defaulted=deficit_defaulted,
        workout_days_adjusted=workout_days_adjusted,
        workouts_per_week_input=workouts_per_week_input,
        workouts_per_week_used=workout_days_used,
    )

    coordinator = _enforce_recovery_conflicts(workout_result, meal_result, sleep_result, inputs_summary)
    bedtime_targets = _daily_bedtime_targets(sleep_result)

    # Build daily templates by day.
    workout_by_day = {d["day"]: d for d in (workout_result.get("plan") or {}).get("weekly_schedule", [])}
    meal_week = (meal_result.get("plan") or {}).get("week", [])
    meal_by_day = {d.get("day"): d for d in meal_week}

    sleep_sched = (sleep_result.get("plan") or {}).get("recommended_schedule", {})
    weekday_wake = (sleep_sched.get("weekday") or {}).get("wake_time")
    weekend_wake = (sleep_sched.get("weekend") or {}).get("wake_time")

    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    daily_templates: list[dict[str, Any]] = []
    for day in days:
        w = workout_by_day.get(day, {"day": day, "type": "rest"})
        m = meal_by_day.get(day, {})
        wake = weekend_wake if day in ("Sat", "Sun") else weekday_wake
        bed = bedtime_targets.get(day)

        session = (w.get("session") or {}) if w.get("type") == "workout" else None
        caps = (workout_result.get("plan") or {}).get("caps") or {}

        daily_templates.append(
            {
                "day": day,
                "sleep": {
                    "wake_time": wake,
                    "bedtime_target": bed,
                    "wind_down_pick": "10 minutes" if tired else "2 minutes",
                },
                "workout": {
                    "type": w.get("type"),
                    "title": (w.get("session") or {}).get("title") if w.get("type") == "workout" else "Rest / active recovery",
                    "estimated_minutes": (w.get("session") or {}).get("estimated_minutes") if w.get("type") == "workout" else None,
                    "quick_note": "Keep it smooth; stop with reps in the tank." if w.get("type") == "workout" else "Optional easy walk + mobility.",
                    "session": session,
                    "rir_default": caps.get("rir_default"),
                },
                "meals": {
                    "cuisine_focus": m.get("cuisine_focus"),
                    "breakfast": (m.get("breakfast") or {}).get("choose_1_of", []),
                    "lunch": (m.get("lunch") or {}).get("choose_1_of", []),
                    "dinner": (m.get("dinner") or {}).get("choose_1_of", []),
                    "snacks": (m.get("snacks") or {}).get("choose_1_of", []),
                    "drinks": (m.get("drinks") or {}).get("choose_1_of", []),
                    "comfort": ((m.get("fun_food") or {}).get("comfort_item")),
                    "treat": ((m.get("fun_food") or {}).get("treat_slot")),
                    "beverage_ritual": ((m.get("fun_food") or {}).get("beverage_ritual")),
                },
                "micro_habits": _micro_habits(workout_result, meal_result, sleep_result),
            }
        )

    weekly_dashboard = {
        "sleep": {
            "weekday": sleep_sched.get("weekday"),
            "weekend": sleep_sched.get("weekend"),
            "ramp_plan": (sleep_result.get("plan") or {}).get("ramp_plan"),
        },
        "workout": {
            "split": (workout_result.get("plan") or {}).get("split"),
            "deficit": (workout_result.get("plan") or {}).get("deficit"),
            "weekly_schedule": (workout_result.get("plan") or {}).get("weekly_schedule"),
        },
        "meals": {
            "cuisine_rotation": [{"day": d.get("day"), "cuisine_focus": d.get("cuisine_focus")} for d in meal_week],
            "week": meal_week,
        },
        "key_habits": coordinator["notes"][:3],
    }

    return {
        "inputs_used": {
            "workout": workout_result.get("inputs_used"),
            "meals": meal_result.get("inputs_used"),
            "sleep": sleep_result.get("inputs_used"),
            "orchestrator": {
                "deficit_defaulted": deficit_defaulted,
                "workouts_per_week_input": workouts_per_week_input,
                "workouts_per_week_used": workout_days_used,
            },
        },
        "warnings": [*(workout_result.get("warnings") or []), *(meal_result.get("warnings") or []), *(sleep_result.get("warnings") or [])],
        "coordinator_notes": coordinator["notes"],
        "weekly_dashboard": weekly_dashboard,
        "daily_templates": daily_templates,
        "modules": {"workout": workout_result, "meals": meal_result, "sleep": sleep_result},
    }


def build_requests_from_daily_form(
    *,
    age_years: Optional[int],
    weight_value: float,
    weight_unit: WeightUnit,
    gender: Gender,
    workouts_per_week: int,
    deficit_type: Optional[DeficitType],
    deficit_value: Optional[float],
    preferred_cuisines: list[str],
    health_conditions: list[Any],
    dietary_preference: Any,
    allergies_intolerances: list[str],
    cooking_access: Any,
    spice_tolerance: Any,
    sleep_req: SleepPlanRequest,
) -> tuple[PlanRequest, MealPlanRequest, SleepPlanRequest, bool]:
    if deficit_type is None or deficit_value is None:
        dt, dv = _safe_default_deficit()
        deficit_type = dt
        deficit_value = dv
        deficit_defaulted = True
    else:
        deficit_defaulted = False

    workout_req = PlanRequest(
        age_years=age_years or 30,
        weight_value=weight_value,
        weight_unit=weight_unit,
        gender=gender,
        deficit_type=deficit_type,
        deficit_value=float(deficit_value),
        workouts_per_week=workouts_per_week,
    )

    meal_req = MealPlanRequest(
        preferred_cuisines=preferred_cuisines,
        health_conditions=health_conditions,
        dietary_preference=dietary_preference,
        allergies_intolerances=allergies_intolerances,
        cooking_access=cooking_access,
        spice_tolerance=spice_tolerance,
    )

    return workout_req, meal_req, sleep_req, deficit_defaulted

