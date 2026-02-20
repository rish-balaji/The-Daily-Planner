from __future__ import annotations

import os

from dotenv import load_dotenv
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

from .models import (
    CookingAccess,
    DeficitType,
    DietaryPreference,
    Gender,
    HealthCondition,
    MealPlanRequest,
    PlanRequest,
    SpiceTolerance,
    WeightUnit,
)
from .llm_polish import polish_plan_text
from .planner import generate_plan
from .meal_llm_polish import polish_meal_plan_text
from .meal_planner import generate_meal_plan
from .sleep_llm_polish import polish_sleep_plan_text
from .sleep_planner import generate_sleep_plan
from .daily_llm_polish import polish_daily_plan_text
from .daily_planner import build_requests_from_daily_form, generate_daily_plan
from .pdf_export import render_daily_planner_pdf
from .store import daily_plan_store
from .whatsapp import WhatsAppError, meta_send_document, meta_upload_pdf
from .twilio_whatsapp import TwilioWhatsAppError, send_whatsapp_document_via_twilio


load_dotenv()

app = FastAPI(title="Workout Planner Agent", version="0.1.0")

BASE_DIR = os.path.dirname(os.path.dirname(__file__))
templates = Jinja2Templates(directory=os.path.join(BASE_DIR, "templates"))
app.mount("/static", StaticFiles(directory=os.path.join(BASE_DIR, "static")), name="static")


@app.get("/", response_class=HTMLResponse)
def home(request: Request):
    return templates.TemplateResponse("home.html", {"request": request})


@app.get("/daily", response_class=HTMLResponse)
def daily(request: Request):
    return templates.TemplateResponse(
        "daily.html",
        {
            "request": request,
            "weight_units": [u.value for u in WeightUnit],
            "genders": [g.value for g in Gender],
            "deficit_types": [d.value for d in DeficitType],
            "conditions": [
                "Obesity",
                "Diabetes (Type 1)",
                "Diabetes (Type 2)",
                "Prediabetes",
                "Hypertension",
                "Cardiovascular conditions",
                "COPD",
                "High cholesterol",
                "Thyroid issues",
                "Menopause",
                "Mental health considerations (stress, anxiety, depression)",
                "None / Prefer not to say",
            ],
            "dietary_preferences": ["veg", "vegan", "eggitarian", "non-veg"],
            "cooking_access_options": ["home kitchen", "eating out often"],
            "spice_tolerance_options": ["mild", "medium", "spicy"],
            "sleep_problems": [
                "trouble falling asleep",
                "waking at night",
                "early waking",
                "snoring",
                "daytime sleepiness",
                "anxiety/stress at night",
            ],
        },
    )


@app.post("/daily/plan", response_class=HTMLResponse)
def daily_plan(
    request: Request,
    age_years: int = Form(...),
    weight_value: float = Form(...),
    weight_unit: str = Form(...),
    gender: str = Form(...),
    workouts_per_week: int = Form(...),
    deficit_type: str = Form(""),
    deficit_value: str = Form(""),
    preferred_cuisines: str = Form(...),
    health_conditions: list[str] = Form(default_factory=list),
    dietary_preference: str = Form(""),
    allergies: str = Form(""),
    cooking_access: str = Form(""),
    spice_tolerance: str = Form(""),
    current_bedtime: str = Form(...),
    wake_time_weekday: str = Form(...),
    wake_time_weekend: str = Form(...),
    caffeine_latest_time: str = Form(...),
    naps: str = Form(...),
    nap_time: str = Form(""),
    nap_duration_minutes: str = Form(""),
    screen_last_hour: str = Form(...),
    sleep_problems: list[str] = Form(default_factory=list),
    use_llm: int = Form(0),
):
    from .models import (
        CookingAccess,
        DietaryPreference,
        HealthCondition,
        SleepPlanRequest,
        SleepProblem,
        SpiceTolerance,
        YesNo,
    )

    cuisines = [c.strip() for c in preferred_cuisines.split(",") if c.strip()]
    allergy_list = [a.strip() for a in allergies.replace("/", ",").split(",") if a.strip()]

    conds: list[HealthCondition] = []
    for c in health_conditions:
        try:
            conds.append(HealthCondition(c))
        except Exception:
            continue

    problems = []
    for p in sleep_problems:
        try:
            problems.append(SleepProblem(p))
        except Exception:
            continue

    dt = DeficitType(deficit_type) if deficit_type.strip() else None
    dv = float(deficit_value) if str(deficit_value).strip() else None

    sleep_req = SleepPlanRequest(
        age_years=age_years,
        current_bedtime=current_bedtime,
        wake_time_weekday=wake_time_weekday,
        wake_time_weekend=wake_time_weekend,
        caffeine_latest_time=caffeine_latest_time,
        naps=YesNo(naps),
        nap_time=nap_time.strip() or None,
        nap_duration_minutes=int(nap_duration_minutes) if str(nap_duration_minutes).strip() else None,
        screen_last_hour=YesNo(screen_last_hour),
        sleep_problems=problems,
    )

    workout_req, meal_req, sleep_req, deficit_defaulted = build_requests_from_daily_form(
        age_years=age_years,
        weight_value=weight_value,
        weight_unit=WeightUnit(weight_unit),
        gender=Gender(gender),
        workouts_per_week=workouts_per_week,
        deficit_type=dt,
        deficit_value=dv,
        preferred_cuisines=cuisines or ["South Indian"],
        health_conditions=conds,
        dietary_preference=DietaryPreference(dietary_preference) if dietary_preference.strip() else None,
        allergies_intolerances=allergy_list,
        cooking_access=CookingAccess(cooking_access) if cooking_access.strip() else None,
        spice_tolerance=SpiceTolerance(spice_tolerance) if spice_tolerance.strip() else None,
        sleep_req=sleep_req,
    )

    result = generate_daily_plan(
        workout_req=workout_req,
        meal_req=meal_req,
        sleep_req=sleep_req,
        workouts_per_week_input=workouts_per_week,
        deficit_defaulted=deficit_defaulted,
    )

    coach_text = None
    if bool(use_llm):
        try:
            coach_text = polish_daily_plan_text(result)
        except Exception:
            coach_text = None

    plan_id = daily_plan_store.put({"result": result, "coach_text": coach_text})
    return templates.TemplateResponse(
        "daily_plan.html",
        {"request": request, "result": result, "coach_text": coach_text, "use_llm": bool(use_llm), "plan_id": plan_id},
    )


@app.get("/daily/pdf/{plan_id}")
def daily_pdf(plan_id: str):
    payload = daily_plan_store.get(plan_id)
    if not payload:
        return Response("Plan not found (expired). Re-generate and try again.", status_code=404)

    pdf = render_daily_planner_pdf(payload["result"])
    headers = {"Content-Disposition": f'attachment; filename="daily_planner_{plan_id}.pdf"'}
    return Response(content=pdf, media_type="application/pdf", headers=headers)


@app.post("/daily/whatsapp/send", response_class=HTMLResponse)
def daily_send_whatsapp(
    request: Request,
    plan_id: str = Form(...),
    to_phone: str = Form(...),
):
    payload = daily_plan_store.get(plan_id)
    status: dict = {"ok": False, "message": "Unknown error."}
    if not payload:
        return Response("Plan not found (expired). Re-generate and try again.", status_code=404)

    try:
        pdf = render_daily_planner_pdf(payload["result"])
        media_id = meta_upload_pdf(pdf, filename="daily_planner.pdf")
        send_resp = meta_send_document(to_phone=to_phone, media_id=media_id, filename="daily_planner.pdf")
        status = {"ok": True, "message": "Sent! Check WhatsApp on the recipient phone.", "provider_response": send_resp}
    except WhatsAppError as e:
        status = {"ok": False, "message": str(e)}
    except Exception as e:
        status = {"ok": False, "message": f"Send failed: {e}"}

    # Re-render the same daily plan page with status.
    return templates.TemplateResponse(
        "daily_plan.html",
        {
            "request": request,
            "result": payload["result"],
            "coach_text": payload.get("coach_text"),
            "use_llm": bool(payload.get("coach_text")),
            "plan_id": plan_id,
            "send_status": status,
        },
    )


@app.post("/daily/twilio/send", response_class=HTMLResponse)
def daily_send_twilio(
    request: Request,
    plan_id: str = Form(...),
    to_phone: str = Form(...),
):
    payload = daily_plan_store.get(plan_id)
    if not payload:
        return Response("Plan not found (expired). Re-generate and try again.", status_code=404)

    base = os.getenv("PUBLIC_BASE_URL", "").strip().rstrip("/")
    status: dict[str, object]
    try:
        if not base:
            raise TwilioWhatsAppError(
                "Missing PUBLIC_BASE_URL. Twilio must fetch the PDF from a public HTTPS URL (use ngrok and set PUBLIC_BASE_URL to the ngrok https URL)."
            )

        media_url = f"{base}/daily/pdf/{plan_id}"
        resp = send_whatsapp_document_via_twilio(to_phone=to_phone, media_url=media_url)
        status = {"ok": True, "message": "Sent via Twilio! Check WhatsApp on the recipient phone.", "provider_response": resp}
    except TwilioWhatsAppError as e:
        status = {"ok": False, "message": str(e)}
    except Exception as e:
        status = {"ok": False, "message": f"Send failed: {e}"}

    return templates.TemplateResponse(
        "daily_plan.html",
        {
            "request": request,
            "result": payload["result"],
            "coach_text": payload.get("coach_text"),
            "use_llm": bool(payload.get("coach_text")),
            "plan_id": plan_id,
            "send_status": status,
        },
    )


@app.post("/api/daily/plan", response_class=JSONResponse)
def api_daily_plan(
    age_years: int = Form(...),
    weight_value: float = Form(...),
    weight_unit: str = Form(...),
    gender: str = Form(...),
    workouts_per_week: int = Form(...),
    deficit_type: str = Form(""),
    deficit_value: str = Form(""),
    preferred_cuisines: str = Form(...),
    health_conditions: list[str] = Form(default_factory=list),
    dietary_preference: str = Form(""),
    allergies: str = Form(""),
    cooking_access: str = Form(""),
    spice_tolerance: str = Form(""),
    current_bedtime: str = Form(...),
    wake_time_weekday: str = Form(...),
    wake_time_weekend: str = Form(...),
    caffeine_latest_time: str = Form(...),
    naps: str = Form(...),
    nap_time: str = Form(""),
    nap_duration_minutes: str = Form(""),
    screen_last_hour: str = Form(...),
    sleep_problems: list[str] = Form(default_factory=list),
):
    from .models import (
        CookingAccess,
        DietaryPreference,
        HealthCondition,
        SleepPlanRequest,
        SleepProblem,
        SpiceTolerance,
        YesNo,
    )

    cuisines = [c.strip() for c in preferred_cuisines.split(",") if c.strip()]
    allergy_list = [a.strip() for a in allergies.replace("/", ",").split(",") if a.strip()]

    conds: list[HealthCondition] = []
    for c in health_conditions:
        try:
            conds.append(HealthCondition(c))
        except Exception:
            continue

    problems = []
    for p in sleep_problems:
        try:
            problems.append(SleepProblem(p))
        except Exception:
            continue

    dt = DeficitType(deficit_type) if deficit_type.strip() else None
    dv = float(deficit_value) if str(deficit_value).strip() else None

    sleep_req = SleepPlanRequest(
        age_years=age_years,
        current_bedtime=current_bedtime,
        wake_time_weekday=wake_time_weekday,
        wake_time_weekend=wake_time_weekend,
        caffeine_latest_time=caffeine_latest_time,
        naps=YesNo(naps),
        nap_time=nap_time.strip() or None,
        nap_duration_minutes=int(nap_duration_minutes) if str(nap_duration_minutes).strip() else None,
        screen_last_hour=YesNo(screen_last_hour),
        sleep_problems=problems,
    )

    workout_req, meal_req, sleep_req, deficit_defaulted = build_requests_from_daily_form(
        age_years=age_years,
        weight_value=weight_value,
        weight_unit=WeightUnit(weight_unit),
        gender=Gender(gender),
        workouts_per_week=workouts_per_week,
        deficit_type=dt,
        deficit_value=dv,
        preferred_cuisines=cuisines or ["South Indian"],
        health_conditions=conds,
        dietary_preference=DietaryPreference(dietary_preference) if dietary_preference.strip() else None,
        allergies_intolerances=allergy_list,
        cooking_access=CookingAccess(cooking_access) if cooking_access.strip() else None,
        spice_tolerance=SpiceTolerance(spice_tolerance) if spice_tolerance.strip() else None,
        sleep_req=sleep_req,
    )

    return generate_daily_plan(
        workout_req=workout_req,
        meal_req=meal_req,
        sleep_req=sleep_req,
        workouts_per_week_input=workouts_per_week,
        deficit_defaulted=deficit_defaulted,
    )

@app.get("/workout", response_class=HTMLResponse)
def workout(request: Request):
    return templates.TemplateResponse(
        "index.html",
        {
            "request": request,
            "defaults": {
                "age_years": 30,
                "weight_value": 180,
                "weight_unit": "lb",
                "gender": "prefer_not_to_say",
                "deficit_type": "kcal_per_day",
                "deficit_value": 300,
                "workouts_per_week": 3,
            },
            "enums": {
                "weight_units": [u.value for u in WeightUnit],
                "genders": [g.value for g in Gender],
                "deficit_types": [d.value for d in DeficitType],
            },
        },
    )


@app.get("/meal", response_class=HTMLResponse)
def meal(request: Request):
    return templates.TemplateResponse(
        "meal.html",
        {
            "request": request,
            "conditions": [
                "Obesity",
                "Diabetes (Type 1)",
                "Diabetes (Type 2)",
                "Prediabetes",
                "Hypertension",
                "Cardiovascular conditions",
                "COPD",
                "High cholesterol",
                "Thyroid issues",
                "Menopause",
                "Mental health considerations (stress, anxiety, depression)",
                "None / Prefer not to say",
            ],
            "dietary_preferences": ["veg", "vegan", "eggitarian", "non-veg"],
            "cooking_access_options": ["home kitchen", "eating out often"],
            "spice_tolerance_options": ["mild", "medium", "spicy"],
        },
    )


@app.get("/sleep", response_class=HTMLResponse)
def sleep(request: Request):
    return templates.TemplateResponse(
        "sleep.html",
        {
            "request": request,
            "problems": [
                "trouble falling asleep",
                "waking at night",
                "early waking",
                "snoring",
                "daytime sleepiness",
                "anxiety/stress at night",
            ],
        },
    )


@app.post("/sleep/plan", response_class=HTMLResponse)
def sleep_plan(
    request: Request,
    age_years: str = Form(""),
    shift_work: str = Form("no"),
    current_bedtime: str = Form(...),
    wake_time_weekday: str = Form(...),
    wake_time_weekend: str = Form(""),
    sleep_duration_estimate_hours: str = Form(""),
    work_school_start_time: str = Form(""),
    commute_minutes: str = Form(""),
    caffeine_type: str = Form(""),
    caffeine_latest_time: str = Form(""),
    naps: str = Form("no"),
    nap_time: str = Form(""),
    nap_duration_minutes: str = Form(""),
    screen_last_hour: str = Form("yes"),
    sleep_problems: list[str] = Form(default_factory=list),
    use_llm: int = Form(0),
):
    from .models import ShiftWork, SleepPlanRequest, SleepProblem, YesNo

    problems = []
    for p in sleep_problems:
        try:
            problems.append(SleepProblem(p))
        except Exception:
            continue

    req = SleepPlanRequest(
        age_years=int(age_years) if str(age_years).strip() else None,
        current_bedtime=current_bedtime,
        wake_time_weekday=wake_time_weekday,
        wake_time_weekend=wake_time_weekend.strip() or None,
        sleep_duration_estimate_hours=float(sleep_duration_estimate_hours) if str(sleep_duration_estimate_hours).strip() else None,
        work_school_start_time=work_school_start_time.strip() or None,
        commute_minutes=int(commute_minutes) if str(commute_minutes).strip() else None,
        shift_work=ShiftWork(shift_work),
        caffeine_type=caffeine_type.strip() or None,
        caffeine_latest_time=caffeine_latest_time.strip() or None,
        naps=YesNo(naps),
        nap_time=nap_time.strip() or None,
        nap_duration_minutes=int(nap_duration_minutes) if str(nap_duration_minutes).strip() else None,
        screen_last_hour=YesNo(screen_last_hour),
        sleep_problems=problems,
    )

    result = generate_sleep_plan(req)
    coach_text = None
    if bool(use_llm):
        try:
            coach_text = polish_sleep_plan_text(result)
        except Exception:
            coach_text = None

    return templates.TemplateResponse("sleep_plan.html", {"request": request, "result": result, "coach_text": coach_text, "use_llm": bool(use_llm)})


@app.post("/api/sleep/plan", response_class=JSONResponse)
def api_sleep_plan(
    current_bedtime: str = Form(...),
    wake_time_weekday: str = Form(...),
    wake_time_weekend: str = Form(""),
    age_years: str = Form(""),
    work_school_start_time: str = Form(""),
    commute_minutes: str = Form(""),
    shift_work: str = Form("no"),
    caffeine_type: str = Form(""),
    caffeine_latest_time: str = Form(""),
    naps: str = Form("no"),
    nap_time: str = Form(""),
    nap_duration_minutes: str = Form(""),
    screen_last_hour: str = Form("yes"),
    sleep_problems: list[str] = Form(default_factory=list),
):
    from .models import ShiftWork, SleepPlanRequest, SleepProblem, YesNo

    problems = []
    for p in sleep_problems:
        try:
            problems.append(SleepProblem(p))
        except Exception:
            continue

    req = SleepPlanRequest(
        age_years=int(age_years) if str(age_years).strip() else None,
        current_bedtime=current_bedtime,
        wake_time_weekday=wake_time_weekday,
        wake_time_weekend=wake_time_weekend.strip() or None,
        work_school_start_time=work_school_start_time.strip() or None,
        commute_minutes=int(commute_minutes) if str(commute_minutes).strip() else None,
        shift_work=ShiftWork(shift_work),
        caffeine_type=caffeine_type.strip() or None,
        caffeine_latest_time=caffeine_latest_time.strip() or None,
        naps=YesNo(naps),
        nap_time=nap_time.strip() or None,
        nap_duration_minutes=int(nap_duration_minutes) if str(nap_duration_minutes).strip() else None,
        screen_last_hour=YesNo(screen_last_hour),
        sleep_problems=problems,
    )

    return generate_sleep_plan(req)

@app.post("/meal/plan", response_class=HTMLResponse)
def meal_plan(
    request: Request,
    preferred_cuisines: str = Form(...),
    health_conditions: list[str] = Form(default_factory=list),
    dietary_preference: str = Form(""),
    allergies: str = Form(""),
    cooking_access: str = Form(""),
    spice_tolerance: str = Form(""),
    use_llm: int = Form(0),
):
    cuisines = [c.strip() for c in preferred_cuisines.split(",") if c.strip()]
    allergy_list = [a.strip() for a in allergies.replace("/", ",").split(",") if a.strip()]

    conds: list[HealthCondition] = []
    for c in health_conditions:
        try:
            conds.append(HealthCondition(c))
        except Exception:
            continue

    req = MealPlanRequest(
        preferred_cuisines=cuisines or ["South Indian"],
        health_conditions=conds,
        dietary_preference=DietaryPreference(dietary_preference) if dietary_preference.strip() else None,
        allergies_intolerances=allergy_list,
        cooking_access=CookingAccess(cooking_access) if cooking_access.strip() else None,
        spice_tolerance=SpiceTolerance(spice_tolerance) if spice_tolerance.strip() else None,
    )

    result = generate_meal_plan(req)
    coach_text = None
    if bool(use_llm):
        try:
            coach_text = polish_meal_plan_text(result)
        except Exception:
            coach_text = None

    return templates.TemplateResponse("meal_plan.html", {"request": request, "result": result, "coach_text": coach_text, "use_llm": bool(use_llm)})


@app.post("/api/meal/plan", response_class=JSONResponse)
def api_meal_plan(
    preferred_cuisines: str = Form(...),
    health_conditions: list[str] = Form(default_factory=list),
    dietary_preference: str = Form(""),
    allergies: str = Form(""),
    cooking_access: str = Form(""),
    spice_tolerance: str = Form(""),
):
    cuisines = [c.strip() for c in preferred_cuisines.split(",") if c.strip()]
    allergy_list = [a.strip() for a in allergies.replace("/", ",").split(",") if a.strip()]

    conds: list[HealthCondition] = []
    for c in health_conditions:
        try:
            conds.append(HealthCondition(c))
        except Exception:
            continue

    req = MealPlanRequest(
        preferred_cuisines=cuisines or ["South Indian"],
        health_conditions=conds,
        dietary_preference=DietaryPreference(dietary_preference) if dietary_preference.strip() else None,
        allergies_intolerances=allergy_list,
        cooking_access=CookingAccess(cooking_access) if cooking_access.strip() else None,
        spice_tolerance=SpiceTolerance(spice_tolerance) if spice_tolerance.strip() else None,
    )
    return generate_meal_plan(req)


@app.post("/api/plan", response_class=JSONResponse)
def api_plan(
    age_years: int = Form(...),
    weight_value: float = Form(...),
    weight_unit: str = Form(...),
    gender: str = Form(...),
    deficit_type: str = Form(...),
    deficit_value: float = Form(...),
    workouts_per_week: int = Form(...),
):
    req = PlanRequest(
        age_years=age_years,
        weight_value=weight_value,
        weight_unit=WeightUnit(weight_unit),
        gender=Gender(gender),
        deficit_type=DeficitType(deficit_type),
        deficit_value=deficit_value,
        workouts_per_week=workouts_per_week,
    )
    return generate_plan(req)


@app.post("/plan", response_class=HTMLResponse)
def plan_html(
    request: Request,
    age_years: int = Form(...),
    weight_value: float = Form(...),
    weight_unit: str = Form(...),
    gender: str = Form(...),
    deficit_type: str = Form(...),
    deficit_value: float = Form(...),
    workouts_per_week: int = Form(...),
    use_llm: int = Form(0),
):
    req = PlanRequest(
        age_years=age_years,
        weight_value=weight_value,
        weight_unit=WeightUnit(weight_unit),
        gender=Gender(gender),
        deficit_type=DeficitType(deficit_type),
        deficit_value=deficit_value,
        workouts_per_week=workouts_per_week,
    )
    result = generate_plan(req)
    coach_text = None
    if bool(use_llm):
        try:
            coach_text = polish_plan_text(result)
        except Exception:
            coach_text = None
    return templates.TemplateResponse("plan.html", {"request": request, "result": result, "coach_text": coach_text, "use_llm": bool(use_llm)})

