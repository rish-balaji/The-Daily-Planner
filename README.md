# Workout Planner Agent (Beginner-Safe)

Local web app that generates a beginner-focused workout plan using only:
- age
- weight (lb/kg)
- gender
- calorie deficit target (kcal/week, kcal/day, or loss-rate)
- workouts per week (1–7)

It applies explicit “reasonableness” caps (session time, weekly volume, cardio limits), recovery rules, a fun-finisher rotation, and a 4-week progression scheme.

## Run locally

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env   # then edit .env if desired
uvicorn app.main:app --reload
```

Then open `http://127.0.0.1:8000`.

## Notes
- The app works **without** any API keys (rule-based plan only).
- If you later add an LLM key, the app can optionally “polish” the plan language, but the underlying guardrails remain rule-based.

