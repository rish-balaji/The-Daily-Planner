from __future__ import annotations

import io
from typing import Any

from reportlab.lib import colors
from reportlab.lib.pagesizes import letter
from reportlab.lib.styles import getSampleStyleSheet
from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle


def _p(text: str, style) -> Paragraph:
    # Basic escaping: ReportLab Paragraph supports a tiny HTML subset; keep it simple.
    safe = (
        text.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
        .replace("\n", "<br/>")
    )
    return Paragraph(safe, style)


def render_daily_planner_pdf(result: dict[str, Any]) -> bytes:
    """
    Generates a readable PDF summary of the Daily Planner.
    Intentionally not pixel-perfect to the HTML UI; prioritizes robustness.
    """
    buf = io.BytesIO()
    doc = SimpleDocTemplate(buf, pagesize=letter, title="Daily Planner")
    styles = getSampleStyleSheet()
    story = []

    story.append(_p("<b>The Daily Planner</b>", styles["Title"]))
    story.append(_p("Workout + meals + sleep (coordinated weekly dashboard).", styles["BodyText"]))
    story.append(Spacer(1, 12))

    inputs = result.get("inputs_used") or {}
    orch = inputs.get("orchestrator") or {}
    meals = inputs.get("meals") or {}
    sleep = inputs.get("sleep") or {}

    story.append(_p("<b>Quick confirmation</b>", styles["Heading2"]))
    quick_rows = [
        ["Workouts/week (input → used)", f"{orch.get('workouts_per_week_input')} → {orch.get('workouts_per_week_used')}"],
        ["Deficit defaulted?", "yes" if orch.get("deficit_defaulted") else "no"],
        ["Meal cuisines", ", ".join(meals.get("preferred_cuisines_ranked") or [])],
        ["Weekday wake", sleep.get("wake_time_weekday") or "—"],
        ["Weekend wake", sleep.get("wake_time_weekend") or "—"],
        ["Current bedtime", sleep.get("current_bedtime") or "—"],
    ]
    t = Table(quick_rows, colWidths=[220, 320])
    t.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, 0), colors.whitesmoke),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTNAME", (0, 0), (-1, -1), "Helvetica"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(t)
    story.append(Spacer(1, 12))

    warnings = result.get("warnings") or []
    if warnings:
        story.append(_p("<b>Coach notes</b>", styles["Heading2"]))
        for w in warnings[:10]:
            story.append(_p(f"• {w}", styles["BodyText"]))
        story.append(Spacer(1, 12))

    coord = result.get("coordinator_notes") or []
    if coord:
        story.append(_p("<b>Coordinator notes (conflict resolution)</b>", styles["Heading2"]))
        for n in coord:
            story.append(_p(f"• {n}", styles["BodyText"]))
        story.append(Spacer(1, 12))

    dash = result.get("weekly_dashboard") or {}
    story.append(_p("<b>Weekly dashboard</b>", styles["Heading2"]))
    sleep_dash = (dash.get("sleep") or {})
    workout_dash = (dash.get("workout") or {})
    deficit = (workout_dash.get("deficit") or {})
    split = (workout_dash.get("split") or {})

    dash_rows = [
        ["Sleep (weekday)", f"wake {((sleep_dash.get('weekday') or {}).get('wake_time') or '—')} / bed {((sleep_dash.get('weekday') or {}).get('bedtime') or '—')}"],
        ["Sleep (weekend)", f"wake {((sleep_dash.get('weekend') or {}).get('wake_time') or '—')} / bed {((sleep_dash.get('weekend') or {}).get('bedtime') or '—')}"],
        ["Workout split", split.get("name") or "—"],
        ["Deficit class", deficit.get("class") or "—"],
        ["Deficit (est)", f"{deficit.get('kcal_per_day') or '—'} kcal/day (~{deficit.get('kcal_per_week') or '—'} /week)"],
    ]
    t2 = Table(dash_rows, colWidths=[140, 400])
    t2.setStyle(
        TableStyle(
            [
                ("GRID", (0, 0), (-1, -1), 0.25, colors.grey),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("LEFTPADDING", (0, 0), (-1, -1), 6),
                ("RIGHTPADDING", (0, 0), (-1, -1), 6),
            ]
        )
    )
    story.append(t2)
    story.append(Spacer(1, 10))

    cuisine_rot = ((dash.get("meals") or {}).get("cuisine_rotation") or [])
    if cuisine_rot:
        story.append(_p("<b>Meal cuisine rotation</b>", styles["Heading3"]))
        for d in cuisine_rot:
            story.append(_p(f"• {d.get('day')}: {d.get('cuisine_focus')}", styles["BodyText"]))
        story.append(Spacer(1, 12))

    story.append(_p("<b>Daily templates (summary)</b>", styles["Heading2"]))
    daily = result.get("daily_templates") or []
    for d in daily:
        day = d.get("day")
        sleep_s = d.get("sleep") or {}
        workout = d.get("workout") or {}
        meals_s = d.get("meals") or {}

        story.append(_p(f"<b>{day}</b>", styles["Heading3"]))
        story.append(_p(f"Sleep: wake {sleep_s.get('wake_time')} · bed {sleep_s.get('bedtime_target')}", styles["BodyText"]))
        story.append(_p(f"Workout: {workout.get('title')}", styles["BodyText"]))
        story.append(_p(f"Meals cuisine: {meals_s.get('cuisine_focus')}", styles["BodyText"]))

        # Include first-choice suggestions (keeps PDF compact)
        b = (meals_s.get("breakfast") or [])
        l = (meals_s.get("lunch") or [])
        di = (meals_s.get("dinner") or [])
        sn = (meals_s.get("snacks") or [])
        dr = (meals_s.get("drinks") or [])
        story.append(_p(f"Breakfast: {(b[0] if b else '—')}", styles["BodyText"]))
        story.append(_p(f"Lunch: {(l[0] if l else '—')}", styles["BodyText"]))
        story.append(_p(f"Dinner: {(di[0] if di else '—')}", styles["BodyText"]))
        story.append(_p(f"Snack: {(sn[0] if sn else '—')} · Drink: {(dr[0] if dr else '—')}", styles["BodyText"]))

        habits = d.get("micro_habits") or []
        if habits:
            story.append(_p("Micro-habits:", styles["BodyText"]))
            for h in habits:
                story.append(_p(f"• {h}", styles["BodyText"]))

        story.append(Spacer(1, 10))

    doc.build(story)
    return buf.getvalue()

