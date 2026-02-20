from __future__ import annotations

from enum import Enum
from typing import Literal, Optional

from pydantic import BaseModel, Field, PositiveFloat, field_validator


class WeightUnit(str, Enum):
    lb = "lb"
    kg = "kg"


class Gender(str, Enum):
    male = "male"
    female = "female"
    nonbinary = "nonbinary"
    prefer_not_to_say = "prefer_not_to_say"


class DeficitType(str, Enum):
    kcal_per_week = "kcal_per_week"
    kcal_per_day = "kcal_per_day"
    lb_per_week = "lb_per_week"
    kg_per_week = "kg_per_week"


class PlanRequest(BaseModel):
    age_years: int = Field(..., ge=10, le=90)
    weight_value: PositiveFloat
    weight_unit: WeightUnit
    gender: Gender

    deficit_type: DeficitType
    deficit_value: PositiveFloat

    workouts_per_week: int = Field(..., ge=1, le=7)

    @field_validator("age_years")
    @classmethod
    def _age_reasonable(cls, v: int) -> int:
        return v


class PlanResponse(BaseModel):
    inputs_used: dict
    warnings: list[str] = Field(default_factory=list)
    plan: dict
    progression: dict
    checklist_passed: bool
    checklist: dict


# -------------------------
# Meal planner models
# -------------------------


class DietaryPreference(str, Enum):
    veg = "veg"
    vegan = "vegan"
    eggitarian = "eggitarian"
    non_veg = "non-veg"


class CookingAccess(str, Enum):
    home_kitchen = "home kitchen"
    eating_out_often = "eating out often"


class SpiceTolerance(str, Enum):
    mild = "mild"
    medium = "medium"
    spicy = "spicy"


class HealthCondition(str, Enum):
    obesity = "Obesity"
    diabetes_type_1 = "Diabetes (Type 1)"
    diabetes_type_2 = "Diabetes (Type 2)"
    prediabetes = "Prediabetes"
    hypertension = "Hypertension"
    cardiovascular = "Cardiovascular conditions"
    copd = "COPD"
    high_cholesterol = "High cholesterol"
    thyroid = "Thyroid issues"
    menopause = "Menopause"
    mental_health = "Mental health considerations (stress, anxiety, depression)"
    none = "None / Prefer not to say"


class MealPlanRequest(BaseModel):
    preferred_cuisines: list[str] = Field(..., min_length=1)
    health_conditions: list[HealthCondition] = Field(default_factory=list)

    dietary_preference: Optional[DietaryPreference] = None
    allergies_intolerances: list[str] = Field(default_factory=list)
    cooking_access: Optional[CookingAccess] = None
    spice_tolerance: Optional[SpiceTolerance] = None


class MealPlanResponse(BaseModel):
    inputs_used: dict
    warnings: list[str] = Field(default_factory=list)
    plan: dict
    checklist_passed: bool
    checklist: dict


# -------------------------
# Sleep planner models
# -------------------------


class ShiftWork(str, Enum):
    yes = "yes"
    no = "no"


class YesNo(str, Enum):
    yes = "yes"
    no = "no"


class SleepProblem(str, Enum):
    trouble_falling_asleep = "trouble falling asleep"
    waking_at_night = "waking at night"
    early_waking = "early waking"
    snoring = "snoring"
    daytime_sleepiness = "daytime sleepiness"
    anxiety_stress_at_night = "anxiety/stress at night"


class SleepPlanRequest(BaseModel):
    # Optional physiology context (can be used for targets, but never for stereotypes).
    age_years: Optional[int] = Field(default=None, ge=10, le=90)
    weight_value: Optional[PositiveFloat] = None
    weight_unit: Optional[WeightUnit] = None
    gender: Optional[Gender] = None
    workouts_per_week: Optional[int] = Field(default=None, ge=0, le=7)
    calorie_deficit_target: Optional[str] = None

    # Sleep-specific (core)
    current_bedtime: str  # "HH:MM"
    wake_time_weekday: str  # "HH:MM"
    wake_time_weekend: Optional[str] = None  # "HH:MM"
    sleep_duration_estimate_hours: Optional[float] = Field(default=None, ge=1.0, le=14.0)

    work_school_start_time: Optional[str] = None  # "HH:MM"
    commute_minutes: Optional[int] = Field(default=None, ge=0, le=180)
    shift_work: ShiftWork = ShiftWork.no

    caffeine_type: Optional[str] = None
    caffeine_latest_time: Optional[str] = None  # "HH:MM"

    naps: YesNo = YesNo.no
    nap_time: Optional[str] = None  # "HH:MM"
    nap_duration_minutes: Optional[int] = Field(default=None, ge=0, le=240)

    screen_last_hour: YesNo = YesNo.yes
    sleep_problems: list[SleepProblem] = Field(default_factory=list)


class SleepPlanResponse(BaseModel):
    inputs_used: dict
    warnings: list[str] = Field(default_factory=list)
    plan: dict
    checklist_passed: bool
    checklist: dict

