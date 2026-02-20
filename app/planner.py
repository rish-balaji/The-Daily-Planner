from __future__ import annotations

import hashlib
import math
import random
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote_plus

from .models import DeficitType, Gender, PlanRequest, WeightUnit


KCALS_PER_LB = 3500.0
KCALS_PER_KG = 7700.0


DeficitClass = Literal["conservative", "moderate", "aggressive", "too_aggressive"]


@dataclass(frozen=True)
class Exercise:
    name: str
    pattern: Literal["squat", "hinge", "push", "pull", "core", "carry"]
    gym_alt: str
    home_alt: str
    cues: list[str]


def _youtube_search_url(query: str) -> str:
    return f"https://www.youtube.com/results?search_query={quote_plus(query)}"


def _exercise_video_query(ex: Exercise) -> str:
    # Heuristic cleanup so common abbreviations become searchable.
    q = ex.name
    q = q.replace("DB", "dumbbell")
    q = q.replace("KB", "kettlebell")
    q = q.replace("(DB)", "dumbbell")
    q = q.replace("(KB)", "kettlebell")
    q = q.replace("  ", " ").strip()
    return f"{q} exercise proper form tutorial"


def _finisher_video_query(selection: str) -> str:
    return f"{selection} beginner workout finisher tutorial"


def _weight_lb(weight_value: float, unit: WeightUnit) -> float:
    return float(weight_value) if unit == WeightUnit.lb else float(weight_value) * 2.2046226218


def _weight_kg(weight_value: float, unit: WeightUnit) -> float:
    return float(weight_value) if unit == WeightUnit.kg else float(weight_value) / 2.2046226218


def normalize_deficit(req: PlanRequest) -> dict:
    """
    Returns deficit normalized to kcal/day and kcal/week plus approximate loss rate.
    This is not a physiological guarantee; it's a planning heuristic.
    """
    kcal_per_week: float
    if req.deficit_type == DeficitType.kcal_per_week:
        kcal_per_week = float(req.deficit_value)
    elif req.deficit_type == DeficitType.kcal_per_day:
        kcal_per_week = float(req.deficit_value) * 7.0
    elif req.deficit_type == DeficitType.lb_per_week:
        kcal_per_week = float(req.deficit_value) * KCALS_PER_LB
    elif req.deficit_type == DeficitType.kg_per_week:
        kcal_per_week = float(req.deficit_value) * KCALS_PER_KG
    else:
        kcal_per_week = float(req.deficit_value) * 7.0

    kcal_per_day = kcal_per_week / 7.0

    weight_lb = _weight_lb(req.weight_value, req.weight_unit)
    approx_lb_per_week = kcal_per_week / KCALS_PER_LB
    approx_pct_bw_per_week = (approx_lb_per_week / max(weight_lb, 1.0)) * 100.0

    return {
        "kcal_per_day": round(kcal_per_day, 0),
        "kcal_per_week": round(kcal_per_week, 0),
        "approx_lb_per_week": round(approx_lb_per_week, 2),
        "approx_pct_bodyweight_per_week": round(approx_pct_bw_per_week, 2),
        "note": "Loss-rate estimates use the common 3500 kcal/lb heuristic and are approximate.",
    }


def classify_deficit(deficit_norm: dict) -> DeficitClass:
    kcal_per_day = float(deficit_norm["kcal_per_day"])
    pct = float(deficit_norm["approx_pct_bodyweight_per_week"])

    # Use whichever signal is "more aggressive".
    by_kcal = (
        "conservative"
        if kcal_per_day <= 250
        else "moderate"
        if kcal_per_day <= 500
        else "aggressive"
        if kcal_per_day <= 750
        else "too_aggressive"
    )
    by_pct = (
        "conservative"
        if pct <= 0.5
        else "moderate"
        if pct <= 0.75
        else "aggressive"
        if pct <= 1.0
        else "too_aggressive"
    )

    order = ["conservative", "moderate", "aggressive", "too_aggressive"]
    return by_kcal if order.index(by_kcal) >= order.index(by_pct) else by_pct


def _seed_from_request(req: PlanRequest) -> int:
    raw = f"{req.age_years}|{req.weight_value}|{req.weight_unit}|{req.gender}|{req.deficit_type}|{req.deficit_value}|{req.workouts_per_week}"
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return int(h[:8], 16)


def _caps_for(workouts_per_week: int) -> dict:
    if workouts_per_week <= 2:
        weekly_cap = 120
        session_cap = 55
    elif workouts_per_week <= 4:
        weekly_cap = 220
        session_cap = 55
    else:
        weekly_cap = 300
        session_cap = 45 if workouts_per_week >= 5 else 55

    return {
        "session_minutes_max": session_cap,
        "weekly_minutes_max": weekly_cap,
        "cardio_minutes_week_max": 150,
        "cardio_minutes_week_min": 20,
        "work_sets_per_session_min": 6,
        "work_sets_per_session_max": 12,
        "work_sets_week_min": 30,
        "work_sets_week_max": 60,
        "rir_default": "2–4 reps in reserve (no failure training).",
    }


def _exercise_library() -> dict[str, list[Exercise]]:
    # Intentionally simple and beginner-safe; each includes a gym and home-friendly swap.
    return {
        "squat": [
            Exercise(
                name="Goblet squat",
                pattern="squat",
                gym_alt="Goblet squat (dumbbell/kettlebell)",
                home_alt="Bodyweight box squat (to a chair)",
                cues=["Brace gently (ribs down).", "Sit down and between your hips.", "Knees track over toes."],
            ),
            Exercise(
                name="Leg press (easy range)",
                pattern="squat",
                gym_alt="Leg press (controlled, medium stance)",
                home_alt="Split squat (bodyweight, short range)",
                cues=["Control down; smooth up.", "Stop 1–2 reps before form breaks."],
            ),
        ],
        "hinge": [
            Exercise(
                name="Romanian deadlift (DB)",
                pattern="hinge",
                gym_alt="DB Romanian deadlift",
                home_alt="Hip hinge drill + glute bridge (superset)",
                cues=["Hips go back; shins mostly vertical.", "Feel stretch in hamstrings; neutral spine."],
            ),
            Exercise(
                name="Kettlebell deadlift",
                pattern="hinge",
                gym_alt="Kettlebell deadlift from floor/blocks",
                home_alt="Glute bridge (pause at top)",
                cues=["Push the floor away.", "Stand tall—don’t over-arch."],
            ),
        ],
        "push": [
            Exercise(
                name="Incline push-up",
                pattern="push",
                gym_alt="Machine chest press (light) OR incline DB press",
                home_alt="Incline push-up (hands on counter/bench)",
                cues=["Body as a plank.", "Elbows ~30–45° from body.", "Full exhale as you press."],
            ),
            Exercise(
                name="DB overhead press (seated)",
                pattern="push",
                gym_alt="Seated DB shoulder press",
                home_alt="Pike push-up (very easy angle) OR band overhead press",
                cues=["Soft ribs; don’t flare.", "Press up and slightly back."],
            ),
        ],
        "pull": [
            Exercise(
                name="Chest-supported row",
                pattern="pull",
                gym_alt="Chest-supported DB row OR machine row",
                home_alt="Band row (anchor in door) OR towel row isometric",
                cues=["Pull elbows toward hips.", "Pause briefly; slow return."],
            ),
            Exercise(
                name="Lat pulldown (assisted)",
                pattern="pull",
                gym_alt="Lat pulldown (neutral grip if possible)",
                home_alt="Band pulldown (anchor high) OR band face pulls",
                cues=["Shoulders down away from ears.", "Pull to upper chest; control up."],
            ),
        ],
        "core": [
            Exercise(
                name="Dead bug",
                pattern="core",
                gym_alt="Dead bug (mat)",
                home_alt="Dead bug (mat)",
                cues=["Low back gently pressed to floor.", "Move slow; exhale fully."],
            ),
            Exercise(
                name="Side plank (knees)",
                pattern="core",
                gym_alt="Side plank (knees or feet)",
                home_alt="Side plank (knees or feet)",
                cues=["Long line from head to knees/feet.", "Stop before hips drop."],
            ),
        ],
        "carry": [
            Exercise(
                name="Farmer carry",
                pattern="carry",
                gym_alt="Farmer carry (DB/KB), short walks",
                home_alt="Suitcase carry (one heavy bag) OR marching hold",
                cues=["Stand tall; ribs stacked over hips.", "Walk smooth; don’t rush."],
            )
        ],
    }


def _fun_pool(deficit_class: DeficitClass) -> dict[str, list[str]]:
    # If deficit is aggressive, bias low-impact choices.
    cardio = [
        "Incline walk intervals (easy-moderate)",
        "Rowing intervals: 15s strong / 45s easy",
        "Bike intervals: 20s quicker / 40s easy",
        "Shadow boxing rounds (light, technique focus)",
        "Dance cardio (low-impact steps)",
    ]
    if deficit_class in ("aggressive", "too_aggressive"):
        cardio = [
            "Incline walk intervals (easy-moderate)",
            "Easy cycling intervals (low impact)",
            "Rowing: smooth steady pace (talk-test)",
        ]

    strength = [
        "Medicine ball slams (light ball, crisp reps)",
        "Farmer carry ladder (short trips)",
        "Band circuit (rows + presses + pull-aparts)",
        "Sled push/pull (easy-medium, if available)",
    ]
    if deficit_class in ("aggressive", "too_aggressive"):
        strength = [
            "Farmer carry ladder (short trips)",
            "Band circuit (rows + presses + pull-aparts)",
            "Sled push/pull (easy-medium, if available)",
        ]

    bodyweight = [
        "Step-up challenge (steady pace, low box)",
        "Bear crawl (short, controlled)",
        "Mountain climbers (controlled tempo)",
        "Agility ladder basics (low intensity)",
    ]
    if deficit_class in ("aggressive", "too_aggressive"):
        bodyweight = [
            "Step-up challenge (steady pace, low box)",
            "Marching plank (slow) OR dead-bug ladder",
        ]

    gamified = [
        "8-minute EMOM (2 moves, small reps)",
        "10-minute AMRAP (3 moves, easy pace)",
        "Deck-of-cards (2 moves + walking between cards)",
    ]
    if deficit_class in ("aggressive", "too_aggressive"):
        gamified = [
            "8-minute EMOM (2 moves, small reps, plenty of breathing)",
            "10-minute easy AMRAP (keep talk-test pace)",
        ]

    return {"fun_cardio": cardio, "fun_strength": strength, "fun_bodyweight": bodyweight, "gamified": gamified}


def _split_for(workouts_per_week: int) -> dict:
    # We always emit a 7-day calendar for clarity (with rest/active recovery days).
    if workouts_per_week == 1:
        return {"name": "Full Body (1-day)", "template": ["FB_A"]}
    if workouts_per_week == 2:
        return {"name": "Full Body A/B", "template": ["FB_A", "FB_B"]}
    if workouts_per_week == 3:
        return {"name": "Full Body A/B/C", "template": ["FB_A", "FB_B", "FB_C"]}
    if workouts_per_week == 4:
        return {"name": "Upper/Lower (beginner)", "template": ["LOWER_SQ", "UPPER_PP", "LOWER_HI", "UPPER_PU"]}
    if workouts_per_week == 5:
        return {"name": "3 Strength + 2 Fun Conditioning", "template": ["FB_A", "FB_B", "COND_A", "FB_C", "COND_B"]}
    if workouts_per_week == 6:
        return {"name": "4 Strength + 2 Easy Conditioning", "template": ["LOWER_SQ", "UPPER_PP", "COND_A", "LOWER_HI", "UPPER_PU", "COND_B"]}
    return {
        "name": "4 Strength + 2 Easy Conditioning + 1 Active Recovery",
        "template": ["LOWER_SQ", "UPPER_PP", "COND_A", "LOWER_HI", "UPPER_PU", "COND_B", "ACTIVE_RECOVERY"],
    }


def _calendar_for(workouts_per_week: int, templates: list[str]) -> list[dict]:
    # Fixed, beginner-friendly spacing.
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
    schedule = [{"day": d, "type": "rest"} for d in days]

    if workouts_per_week == 1:
        schedule[0] = {"day": "Mon", "type": "workout", "template": templates[0]}
        return schedule
    if workouts_per_week == 2:
        schedule[0] = {"day": "Mon", "type": "workout", "template": templates[0]}
        schedule[3] = {"day": "Thu", "type": "workout", "template": templates[1]}
        return schedule
    if workouts_per_week == 3:
        schedule[0] = {"day": "Mon", "type": "workout", "template": templates[0]}
        schedule[2] = {"day": "Wed", "type": "workout", "template": templates[1]}
        schedule[4] = {"day": "Fri", "type": "workout", "template": templates[2]}
        return schedule
    if workouts_per_week == 4:
        schedule[0] = {"day": "Mon", "type": "workout", "template": templates[0]}
        schedule[1] = {"day": "Tue", "type": "workout", "template": templates[1]}
        schedule[3] = {"day": "Thu", "type": "workout", "template": templates[2]}
        schedule[4] = {"day": "Fri", "type": "workout", "template": templates[3]}
        return schedule
    if workouts_per_week == 5:
        schedule[0] = {"day": "Mon", "type": "workout", "template": templates[0]}
        schedule[1] = {"day": "Tue", "type": "workout", "template": templates[1]}
        schedule[3] = {"day": "Thu", "type": "workout", "template": templates[2]}
        schedule[4] = {"day": "Fri", "type": "workout", "template": templates[3]}
        schedule[5] = {"day": "Sat", "type": "workout", "template": templates[4]}
        return schedule
    if workouts_per_week == 6:
        # One mid-week easy day to keep recovery sane.
        schedule[0] = {"day": "Mon", "type": "workout", "template": templates[0]}
        schedule[1] = {"day": "Tue", "type": "workout", "template": templates[1]}
        schedule[2] = {"day": "Wed", "type": "workout", "template": templates[2]}
        schedule[3] = {"day": "Thu", "type": "workout", "template": templates[3]}
        schedule[4] = {"day": "Fri", "type": "workout", "template": templates[4]}
        schedule[5] = {"day": "Sat", "type": "workout", "template": templates[5]}
        return schedule

    # 7: includes a dedicated active recovery "workout" day.
    for i in range(7):
        schedule[i] = {"day": schedule[i]["day"], "type": "workout", "template": templates[i]}
    return schedule


def _strength_prescription(deficit_class: DeficitClass) -> dict:
    if deficit_class == "conservative":
        return {"sets_main": 3, "sets_other": 2, "rep_range": "6–10", "core_range": "8–12 or 20–40s", "rir": "RIR 2–3"}
    if deficit_class == "moderate":
        return {"sets_main": 2, "sets_other": 2, "rep_range": "6–10", "core_range": "8–12 or 20–40s", "rir": "RIR 2–4"}
    if deficit_class == "aggressive":
        return {"sets_main": 2, "sets_other": 1, "rep_range": "6–10", "core_range": "8–10 or 15–30s", "rir": "RIR 3–4"}
    return {"sets_main": 2, "sets_other": 1, "rep_range": "6–8", "core_range": "6–10 or 10–25s", "rir": "RIR 4 (very submax)"}


def _warmup_block() -> list[str]:
    return [
        "2–3 min easy cardio (walk/bike/row).",
        "3–4 min mobility: hips + ankles + shoulders.",
        "1–2 easy ramp-up sets for the first lift.",
    ]


def _cooldown_block() -> list[str]:
    return [
        "2 min easy walk + slow nasal breathing.",
        "Light stretch: hips + chest + lats (no deep forcing).",
        "Quick win: note one movement that felt better than last time.",
    ]


def _finisher(rng: random.Random, deficit_class: DeficitClass, minutes: int) -> dict:
    pool = _fun_pool(deficit_class)
    category = rng.choice(["fun_cardio", "fun_strength", "fun_bodyweight", "gamified"])
    pick = rng.choice(pool[category])

    scaling = "Keep talk-test pace; stop if form gets sloppy."
    if deficit_class in ("aggressive", "too_aggressive"):
        scaling = "Keep it easy-moderate (talk-test). Longer rests are a feature, not a bug."

    return {
        "duration_minutes": minutes,
        "category": category,
        "selection": pick,
        "scaling": scaling,
        "video_search_url": _youtube_search_url(_finisher_video_query(pick)),
    }


def _session_from_template(
    template: str,
    lib: dict[str, list[Exercise]],
    rng: random.Random,
    deficit_class: DeficitClass,
) -> dict:
    strength = _strength_prescription(deficit_class)

    def pick(pattern: str) -> Exercise:
        return rng.choice(lib[pattern])

    # Defaults: full-body pattern coverage.
    squat = pick("squat")
    hinge = pick("hinge")
    push = pick("push")
    pull = pick("pull")
    core = rng.choice(lib["core"])
    carry = rng.choice(lib["carry"])

    focus_pattern: str | None = None
    title = "Full Body"
    if template == "FB_A":
        title = "Full Body A (Squat focus)"
        focus_pattern = "squat"
    elif template == "FB_B":
        title = "Full Body B (Push/Pull focus)"
        focus_pattern = "pull"
    elif template == "FB_C":
        title = "Full Body C (Hinge + carry focus)"
        focus_pattern = "hinge"
    elif template == "LOWER_SQ":
        title = "Lower Body (Squat emphasis)"
        focus_pattern = "squat"
    elif template == "LOWER_HI":
        title = "Lower Body (Hinge emphasis)"
        focus_pattern = "hinge"
    elif template == "UPPER_PP":
        title = "Upper Body (Push/Pull)"
        focus_pattern = "push"
    elif template == "UPPER_PU":
        title = "Upper Body (Pull + shoulders)"
        focus_pattern = "pull"
    elif template == "COND_A":
        title = "Fun Conditioning + Core (short)"
    elif template == "COND_B":
        title = "Easy Conditioning + Carries (short)"
    elif template == "ACTIVE_RECOVERY":
        title = "Active Recovery (easy)"

    rest_main = "60–120s"
    rest_other = "45–75s"

    # Build exercise list. Conditioning templates are shorter strength blocks.
    exercises: list[dict] = []

    def add_ex(ex: Exercise, sets: int, reps: str, rest: str) -> None:
        exercises.append(
            {
                "pattern": ex.pattern,
                "name": ex.name,
                "sets": sets,
                "reps": reps,
                "rest": rest,
                "gym_option": ex.gym_alt,
                "home_option": ex.home_alt,
                "cues": ex.cues,
                "video_search_url": _youtube_search_url(_exercise_video_query(ex)),
            }
        )

    if template in ("ACTIVE_RECOVERY",):
        return {
            "title": title,
            "estimated_minutes": 25,
            "warmup": ["5–10 min easy walk (or bike).", "5 min mobility flow (hips/ankles/shoulders)."],
            "strength": [],
            "finisher": {"duration_minutes": 10, "category": "easy", "selection": "Easy walk (talk-test)", "scaling": "Keep it truly easy."},
            "cooldown": ["2 min slow breathing.", "Light stretching if it feels good."],
            "notes": ["This counts as a workout day, but it’s intentionally recovery-forward."],
        }

    if template in ("COND_A", "COND_B"):
        # 10–15 min simple strength + 10–12 min finisher.
        add_ex(core, sets=2, reps=strength["core_range"], rest=rest_other)
        add_ex(carry, sets=2, reps="20–40m or 30–45s", rest=rest_other)
        fin = _finisher(rng, deficit_class, minutes=10 if template == "COND_A" else 12)
        return {
            "title": title,
            "estimated_minutes": 35 if template == "COND_B" else 33,
            "warmup": _warmup_block(),
            "strength": exercises,
            "finisher": fin,
            "cooldown": _cooldown_block(),
            "notes": ["Today is about consistency and feeling good—keep it smooth, not savage."],
        }

    # Strength days.
    # Focus pattern gets "sets_main"; others get "sets_other" (or 1 if aggressive).
    sets_main = strength["sets_main"]
    sets_other = strength["sets_other"]

    def sets_for(pattern: str) -> int:
        if focus_pattern == pattern:
            return sets_main
        return max(1, sets_other)

    add_ex(squat, sets=sets_for("squat"), reps=strength["rep_range"], rest=rest_main)
    add_ex(push, sets=sets_for("push"), reps=strength["rep_range"], rest=rest_main)
    add_ex(pull, sets=sets_for("pull"), reps=strength["rep_range"], rest=rest_main)
    add_ex(hinge, sets=sets_for("hinge"), reps=strength["rep_range"], rest=rest_main)
    add_ex(core, sets=2 if deficit_class in ("conservative", "moderate") else 1, reps=strength["core_range"], rest=rest_other)
    add_ex(carry, sets=1 if deficit_class in ("aggressive", "too_aggressive") else 2, reps="20–40m or 30–45s", rest=rest_other)

    fin_minutes = 10 if deficit_class in ("aggressive", "too_aggressive") else 12
    est = 45 if deficit_class in ("aggressive", "too_aggressive") else 50

    return {
        "title": title,
        "estimated_minutes": est,
        "warmup": _warmup_block(),
        "strength": exercises,
        "finisher": _finisher(rng, deficit_class, minutes=fin_minutes),
        "cooldown": _cooldown_block(),
        "notes": [f"Effort guide: {strength['rir']}. Stop sets when reps slow down or form changes."],
    }


def progression_block(deficit_class: DeficitClass) -> dict:
    base = {
        "weeks": {
            "week_1": "Technique + baseline. Keep it easy; learn the moves.",
            "week_2": "Add 1 rep per set where form stays clean (within the rep range).",
            "week_3": "Add 1 rep again OR add a tiny bit of load if reps are already at the top of the range.",
            "week_4": "Small overload: +2.5–5 lb / +1–2 kg on 1–2 lifts OR add 1 set to one focus pattern (not both).",
        },
        "deload": "Optional every 4–8 weeks: reduce sets ~30–40% for one week and keep effort easy.",
    }
    if deficit_class in ("aggressive", "too_aggressive"):
        base["deficit_note"] = "In a larger deficit, progression is slower: prefer adding reps before load, keep RIR higher, and don’t add sets unless recovery is clearly good."
    return base


def reasonableness_check(plan: dict, caps: dict, workouts_per_week: int) -> dict:
    sessions = [d for d in plan["weekly_schedule"] if d["type"] == "workout"]
    session_minutes_max = max(s.get("session", {}).get("estimated_minutes", 0) for s in sessions) if sessions else 0
    weekly_minutes = sum(s.get("session", {}).get("estimated_minutes", 0) for s in sessions)
    has_fun = all(("finisher" in s.get("session", {})) for s in sessions if s.get("session", {}).get("strength") is not None)

    # Work sets estimation (count non-empty strength exercises × sets).
    def work_sets(session: dict) -> int:
        total = 0
        for ex in session.get("strength", []):
            total += int(ex.get("sets", 0))
        return total

    work_sets_sessions = [work_sets(s["session"]) for s in sessions if "session" in s]
    max_sets = max(work_sets_sessions) if work_sets_sessions else 0
    total_sets = sum(work_sets_sessions)

    recovery_ok = True
    # Quick check: avoid hinge emphasis back-to-back (template-level).
    templates = [s.get("template") for s in sessions]
    for a, b in zip(templates, templates[1:]):
        if a in ("LOWER_HI", "FB_C") and b in ("LOWER_HI", "FB_C"):
            recovery_ok = False

    checklist = {
        "session_duration_ok": session_minutes_max <= caps["session_minutes_max"],
        "weekly_minutes_ok": weekly_minutes <= caps["weekly_minutes_max"],
        "work_sets_per_session_ok": caps["work_sets_per_session_min"] <= max_sets <= caps["work_sets_per_session_max"] + 4,
        "work_sets_week_ok": total_sets <= caps["work_sets_week_max"] + (10 if workouts_per_week <= 2 else 0),
        "recovery_ok": recovery_ok,
        "includes_fun_finisher_each_workout": has_fun,
    }
    checklist_passed = all(checklist.values())
    return {"passed": checklist_passed, "details": checklist, "computed": {"weekly_minutes": weekly_minutes, "max_session_minutes": session_minutes_max, "weekly_work_sets_est": total_sets}}


def generate_plan(req: PlanRequest) -> dict:
    deficit_norm = normalize_deficit(req)
    deficit_class = classify_deficit(deficit_norm)
    caps = _caps_for(req.workouts_per_week)

    seed = _seed_from_request(req)
    rng = random.Random(seed)

    lib = _exercise_library()
    split = _split_for(req.workouts_per_week)
    calendar = _calendar_for(req.workouts_per_week, split["template"])

    warnings: list[str] = []
    if deficit_class == "too_aggressive":
        warnings.append(
            "Your requested deficit looks very aggressive. This plan stays conservative on volume/intensity and biases low-impact cardio so it remains sustainable."
        )
    elif deficit_class == "aggressive":
        warnings.append("Large deficits can make recovery tougher. This plan trims volume, keeps effort submaximal, and uses more walking/low-impact finishers.")

    if req.age_years < 16:
        warnings.append("You’re quite young for structured fat-loss targets. This plan stays technique-first and conservative—prioritize good sleep, nutrition, and supervision.")
    if req.age_years >= 70:
        warnings.append("This plan is kept conservative for recovery. Move smoothly, avoid pain, and progress slowly.")

    # Gender is not used to assume goals/limits; included only for preference framing downstream.
    weekly_schedule: list[dict] = []
    for day in calendar:
        if day["type"] == "rest":
            weekly_schedule.append({"day": day["day"], "type": "rest", "recommendation": "Optional easy walk (10–30 min) + 5 min mobility."})
            continue

        template = day["template"]
        session = _session_from_template(template, lib, rng, deficit_class)
        weekly_schedule.append({"day": day["day"], "type": "workout", "template": template, "session": session})

    plan = {
        "split": split,
        "deficit": {**deficit_norm, "class": deficit_class},
        "caps": caps,
        "weekly_schedule": weekly_schedule,
        "session_template": {
            "warmup_minutes": "5–8",
            "strength_minutes": "25–30",
            "finisher_minutes": "8–12",
            "cooldown_minutes": "5",
        },
        "substitutions_note": "Each strength move includes a gym option and a home-friendly option. If something hurts (sharp pain), swap it immediately.",
    }

    check = reasonableness_check(plan, caps, req.workouts_per_week)
    return {
        "inputs_used": {
            "age_years": req.age_years,
            "weight": {"value": float(req.weight_value), "unit": req.weight_unit.value},
            "gender": req.gender.value,
            "deficit_target": {"type": req.deficit_type.value, "value": float(req.deficit_value)},
            "workouts_per_week": req.workouts_per_week,
        },
        "warnings": warnings,
        "plan": plan,
        "progression": progression_block(deficit_class),
        "checklist_passed": bool(check["passed"]),
        "checklist": check,
    }

