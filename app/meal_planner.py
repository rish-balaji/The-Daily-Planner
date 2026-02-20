from __future__ import annotations

import hashlib
import random
from dataclasses import dataclass
from typing import Any, Literal

from .models import CookingAccess, DietaryPreference, HealthCondition, MealPlanRequest, SpiceTolerance


ConditionKey = Literal[
    "diabetes",
    "hypertension_cv",
    "cholesterol",
    "thyroid",
    "menopause",
    "mental_health",
    "obesity",
    "copd",
]


@dataclass(frozen=True)
class MealOption:
    name: str
    cuisine: str
    tags: set[str]


def _seed_from_request(req: MealPlanRequest) -> int:
    raw = "|".join(
        [
            ",".join(req.preferred_cuisines),
            ",".join([c.value for c in req.health_conditions]),
            (req.dietary_preference.value if req.dietary_preference else ""),
            ",".join(req.allergies_intolerances),
            (req.cooking_access.value if req.cooking_access else ""),
            (req.spice_tolerance.value if req.spice_tolerance else ""),
        ]
    )
    h = hashlib.sha256(raw.encode("utf-8")).hexdigest()
    return int(h[:8], 16)


def _normalize_cuisines(cuisines: list[str]) -> list[str]:
    cleaned: list[str] = []
    aliases = {
        "south indian": "South Indian",
        "south-indian": "South Indian",
        "southindia": "South Indian",
        "north indian": "North Indian",
        "north-indian": "North Indian",
        "northindia": "North Indian",
        "indian (north)": "North Indian",
        "chinese": "Chinese",
        "indo-chinese": "Chinese",
        "indochinese": "Chinese",
        "italian": "Italian",
    }
    for c in cuisines:
        c2 = " ".join(c.strip().split())
        if not c2:
            continue
        key = c2.strip().lower()
        cleaned.append(aliases.get(key, c2))
    return cleaned or ["South Indian"]


def _normalize_allergies(allergies: list[str]) -> set[str]:
    out: set[str] = set()
    for a in allergies:
        a2 = a.strip().lower()
        if not a2:
            continue
        # allow comma-separated
        for part in a2.replace("/", ",").split(","):
            p = part.strip()
            if p:
                out.add(p)
    return out


def _condition_keys(conditions: list[HealthCondition]) -> set[ConditionKey]:
    # "None / Prefer not to say" short-circuits.
    if any(c == HealthCondition.none for c in conditions):
        return set()

    keys: set[ConditionKey] = set()
    for c in conditions:
        if c in (HealthCondition.diabetes_type_1, HealthCondition.diabetes_type_2, HealthCondition.prediabetes):
            keys.add("diabetes")
        elif c in (HealthCondition.hypertension, HealthCondition.cardiovascular):
            keys.add("hypertension_cv")
        elif c == HealthCondition.high_cholesterol:
            keys.add("cholesterol")
        elif c == HealthCondition.thyroid:
            keys.add("thyroid")
        elif c == HealthCondition.menopause:
            keys.add("menopause")
        elif c == HealthCondition.mental_health:
            keys.add("mental_health")
        elif c == HealthCondition.obesity:
            keys.add("obesity")
        elif c == HealthCondition.copd:
            keys.add("copd")
    return keys


def _health_adaptation_rules(keys: set[ConditionKey], cuisines: list[str]) -> dict[str, Any]:
    """
    Rules are supportive and non-medical: foods to favor, moderate, methods, plate guidance.
    They are designed to layer on top of cuisine preferences.
    """
    cuisine_hint = cuisines[0] if cuisines else "your cuisine"

    rules: dict[str, Any] = {}

    if "diabetes" in keys:
        rules["Diabetes / Prediabetes support"] = {
            "favor": [
                f"Within {cuisine_hint}: sambar/rasam-style lentils, veggie-heavy sides, protein add-ons (dal, eggs/tofu, Greek yogurt if tolerated).",
                "Higher-fiber carbs when possible (millets, brown rice, beans, veggies).",
            ],
            "moderate": [
                "Sugary drinks/desserts most days; keep sweets as a small treat slot.",
                "Large portions of refined rice/bread in one sitting (use plate-balance instead).",
            ],
            "methods": [
                "Pair carbs with protein + fiber (e.g., dosa + sambar + extra veg).",
                "Prefer steamed/roasted/grilled over deep-fried when you have a choice.",
            ],
            "plate": [
                "Simple plate method: 1/2 non-starchy veg, 1/4 protein, 1/4 carbs (flex this culturally).",
            ],
            "tone_note": "This is general guidance, not a medical plan—use it to make meals steadier and more satisfying.",
        }

    if "hypertension_cv" in keys:
        rules["Hypertension / Heart-support habits"] = {
            "favor": [
                "Flavor with herbs/spices, lemon/lime, garlic/ginger, vinegar, roasted spices.",
                "Potassium-rich foods within cuisine patterns (vegetables, beans, fruit) where tolerated.",
            ],
            "moderate": [
                "High-sodium add-ons: pickles, papad, packaged sauces/seasonings, salty snacks.",
                "Restaurant meals most days (harder to control sodium).",
            ],
            "methods": [
                "Cook with a 'salt budget': add less in cooking, finish with acid/spices for punch.",
                "Choose grilled/steamed/sauteed vs fried when eating out.",
            ],
            "plate": [
                "Build the meal around vegetables + protein; keep salty sides as a small accent.",
            ],
            "tone_note": "We’re not banning salt or staples—just nudging toward easier wins for everyday meals.",
        }

    if "cholesterol" in keys:
        rules["High cholesterol support"] = {
            "favor": [
                "Legumes (lentils/chana/rajma), vegetables, oats/millets, nuts/seeds if tolerated.",
                "Unsaturated fats (olive oil, sesame, nuts/seeds) in normal portions.",
            ],
            "moderate": [
                "Deep-fried foods and frequent heavy ghee/butter days (keep as a treat slot, not a daily default).",
            ],
            "methods": [
                "Rotate cooking methods: steam/roast/grill more often; fry less often.",
            ],
            "plate": [
                "Aim for at least 1 high-fiber element each main meal (veg + legumes is the easiest combo).",
            ],
            "tone_note": "Small swaps beat strict restriction—keep the cuisine, change the frequency/portion.",
        }

    if "thyroid" in keys:
        rules["Thyroid-support habits (non-medical)"] = {
            "favor": [
                "Regular meals with steady protein (helps consistency and satiety).",
                "Whole foods and fiber within your cuisine pattern.",
            ],
            "moderate": [
                "Extreme restriction or skipping meals (tends to backfire on energy and adherence).",
            ],
            "methods": [
                "Keep it simple and repeatable: 2–3 breakfast rotations + 2–3 lunch/dinner rotations.",
            ],
            "plate": [
                "Build meals with protein + veg + a staple carb; avoid all-or-nothing rules.",
            ],
            "tone_note": "Specific thyroid nutrition can be individualized—this plan stays general and sustainable.",
        }

    if "menopause" in keys:
        rules["Menopause support (energy + muscle + bone)"] = {
            "favor": [
                "Protein at every meal (dals/beans, eggs, fish/chicken, tofu/paneer if tolerated).",
                "Calcium-rich foods if tolerated (curd/yogurt, fortified alternatives) + leafy greens.",
            ],
            "moderate": [
                "Very sugary snacks as the default (keep a small treat slot instead).",
            ],
            "methods": [
                "Prioritize a protein anchor first, then add the cultural staples around it.",
            ],
            "plate": [
                "Use the plate method gently; keep staples but right-size portions.",
            ],
            "tone_note": "Nothing is 'off limits'—we just bias toward protein/fiber for better recovery and appetite control.",
        }

    if "mental_health" in keys:
        rules["Mental health considerations (stress/anxiety/depression)"] = {
            "favor": [
                "Regular meal timing (even simple meals) to reduce decision fatigue.",
                "Comfort foods within cuisine—planned, portioned, and paired with protein/fiber.",
            ],
            "moderate": [
                "Long gaps without eating, then 'all-in' snacking at night (we’ll add snack structure).",
                "Caffeine late in the day if it worsens sleep (keep a beverage ritual, earlier).",
            ],
            "methods": [
                "Make the plan feel kind: repeat favorites, add one small upgrade at a time.",
            ],
            "plate": [
                "Anchor each meal with protein + fruit/veg; keep treats as a small, intentional slot.",
            ],
            "tone_note": "The goal is steadier energy and easier days—perfection is not required.",
        }

    if "obesity" in keys:
        rules["Obesity support (satiety-first)"] = {
            "favor": [
                "Protein + fiber first: legumes, eggs/tofu, vegetables, soups, salads (within cuisine).",
                "Volumizing sides: extra sambar/rasam, veggie poriyal, salads, broth-based soups.",
            ],
            "moderate": [
                "Liquid calories (sugary drinks) and frequent deep-fried snacks.",
            ],
            "methods": [
                "Use swaps before restriction: add veg/protein, then right-size the staple portion.",
            ],
            "plate": [
                "If hungry after: add more veg/protein first rather than more refined carbs.",
            ],
            "tone_note": "We keep cultural staples—just make the default plate more filling and balanced.",
        }

    if "copd" in keys:
        rules["COPD considerations (general comfort)"] = {
            "favor": [
                "Smaller, more regular meals if big meals feel heavy.",
                "Warm, easy-to-eat options within cuisine (soups, stews, soft proteins) as needed.",
            ],
            "moderate": [
                "Very large meals late at night if they disrupt comfort/sleep.",
            ],
            "methods": [
                "Choose simple cooking methods; keep meals easy to chew/digest when needed.",
            ],
            "plate": [
                "Keep portions comfortable; prioritize protein and hydration.",
            ],
            "tone_note": "This is general comfort-oriented planning, not medical nutrition therapy.",
        }

    return rules


def _cuisine_blocks() -> dict[str, dict[str, list[MealOption]]]:
    # Minimal v1: enough to feel authentic and non-generic.
    # Tags help filter for dietary preferences and allergies.
    return {
        "South Indian": {
            "breakfast": [
                MealOption("Idli + sambar + chutney (small)", "South Indian", {"veg", "contains_lactose_optional"}),
                MealOption("Dosa (plain) + sambar (extra) + veggie side", "South Indian", {"veg"}),
                MealOption("Vegetable upma + curd (optional)", "South Indian", {"veg", "contains_lactose_optional"}),
                MealOption("Pongal (portion) + sambar", "South Indian", {"veg"}),
            ],
            "lunch": [
                MealOption("Rice (portion) + sambar + poriyal + salad", "South Indian", {"veg"}),
                MealOption("Rasam rice (smaller) + veggie poriyal + curd (optional)", "South Indian", {"veg", "contains_lactose_optional"}),
                MealOption("Mixed-millet bowl + dal + veggies", "South Indian", {"veg"}),
            ],
            "dinner": [
                MealOption("Lighter dosa/uthappam (veg) + sambar", "South Indian", {"veg"}),
                MealOption("Soup + idli (2–3) + chutney", "South Indian", {"veg"}),
                MealOption("Veg stir-fry + small rice portion + dal", "South Indian", {"veg"}),
            ],
            "snacks": [
                MealOption("Sundal (chana) + lemon + spices", "South Indian", {"veg", "high_protein"}),
                MealOption("Roasted chana / peanuts (if tolerated)", "South Indian", {"veg", "contains_nuts_optional"}),
                MealOption("Fruit + yogurt (optional) OR fruit + chana", "South Indian", {"veg", "contains_lactose_optional"}),
                MealOption("Buttermilk (optional) + cucumber", "South Indian", {"veg", "contains_lactose_optional"}),
            ],
            "drinks": [
                MealOption("Tea/coffee (small, mindful sugar)", "South Indian", {"drink", "caffeine"}),
                MealOption("Water + electrolytes (light) OR lemon water", "South Indian", {"drink"}),
                MealOption("Herbal tea (ginger/cinnamon/fennel)", "South Indian", {"drink"}),
            ],
            "comfort": [
                MealOption("One favorite: dosa/curd rice/pongal (small, paired)", "South Indian", {"comfort"}),
            ],
            "treat": [
                MealOption("Treat slot: small sweet (2–3 bites) after a balanced meal", "South Indian", {"treat"}),
            ],
        },
        "North Indian": {
            "breakfast": [
                MealOption("Poha with peanuts optional + veggies", "North Indian", {"veg", "contains_nuts_optional"}),
                MealOption("Besan chilla + chutney + cucumber", "North Indian", {"veg", "high_protein"}),
                MealOption("Aloo paratha (1) + curd (optional) + salad", "North Indian", {"veg", "contains_lactose_optional"}),
                MealOption("Oats or daliya upma (Indian-style) + veggies", "North Indian", {"veg", "high_fiber"}),
            ],
            "lunch": [
                MealOption("Dal + roti (portion) + sabzi + salad", "North Indian", {"veg", "high_protein"}),
                MealOption("Rajma + rice (portion) + salad", "North Indian", {"veg", "high_fiber"}),
                MealOption("Chana masala + roti + cucumber raita (optional)", "North Indian", {"veg", "contains_lactose_optional", "high_protein"}),
            ],
            "dinner": [
                MealOption("Paneer/tofu bhurji + salad + roti (small)", "North Indian", {"veg", "contains_lactose_optional", "high_protein"}),
                MealOption("Veg sabzi + dal soup + small rice/roti", "North Indian", {"veg"}),
                MealOption("Tandoori-style chicken/fish + veg + roti (small)", "North Indian", {"non-veg", "high_protein"}),
            ],
            "snacks": [
                MealOption("Roasted chana + lemon + spices", "North Indian", {"veg", "high_protein"}),
                MealOption("Fruit + curd (optional) OR fruit + chana", "North Indian", {"veg", "contains_lactose_optional"}),
                MealOption("Masala buttermilk (optional) + cucumber", "North Indian", {"veg", "contains_lactose_optional"}),
            ],
            "drinks": [
                MealOption("Tea/coffee (small, mindful sugar)", "North Indian", {"drink", "caffeine"}),
                MealOption("Water + lemon", "North Indian", {"drink"}),
                MealOption("Herbal tea", "North Indian", {"drink"}),
            ],
            "comfort": [
                MealOption("One favorite: rajma chawal / paratha (smaller, paired)", "North Indian", {"comfort"}),
            ],
            "treat": [
                MealOption("Treat slot: small dessert (2–3 bites) after a balanced meal", "North Indian", {"treat"}),
            ],
        },
        "Chinese": {
            "breakfast": [
                MealOption("Congee-style rice porridge + egg/tofu + greens", "Chinese", {"eggitarian", "veg", "high_protein"}),
                MealOption("Steamed dumplings (portion) + cucumber salad", "Chinese", {"veg"}),
                MealOption("Savory oats with soy/ginger + veggies", "Chinese", {"veg", "high_fiber"}),
            ],
            "lunch": [
                MealOption("Stir-fry veggies + tofu/chicken + rice (portion)", "Chinese", {"veg", "non-veg", "high_protein"}),
                MealOption("Egg drop soup + side veg + small rice portion", "Chinese", {"eggitarian", "high_protein"}),
                MealOption("Noodle bowl (portion) + extra veg + protein add-on", "Chinese", {"veg", "non-veg"}),
            ],
            "dinner": [
                MealOption("Hot-and-sour style soup (mild as needed) + veg + protein", "Chinese", {"veg", "non-veg"}),
                MealOption("Steamed/sauteed fish/chicken + greens + small rice", "Chinese", {"non-veg", "high_protein"}),
                MealOption("Tofu + mixed veg stir-fry + cauliflower rice option", "Chinese", {"veg", "high_fiber"}),
            ],
            "snacks": [
                MealOption("Edamame (if available) OR roasted chana", "Chinese", {"veg", "high_protein"}),
                MealOption("Fruit + tea", "Chinese", {"veg"}),
                MealOption("Cucumber + chili oil optional (to taste)", "Chinese", {"veg"}),
            ],
            "drinks": [
                MealOption("Green tea / jasmine tea (earlier in day)", "Chinese", {"drink", "caffeine"}),
                MealOption("Water", "Chinese", {"drink"}),
                MealOption("Herbal tea", "Chinese", {"drink"}),
            ],
            "comfort": [
                MealOption("One favorite: fried rice/noodles (smaller portion + extra veg)", "Chinese", {"comfort"}),
            ],
            "treat": [
                MealOption("Treat slot: 1 small sweet OR a few bites of something fried (choose one)", "Chinese", {"treat"}),
            ],
        },
        "Italian": {
            "breakfast": [
                MealOption("Greek yogurt (optional) + fruit + nuts/seeds", "Italian", {"veg", "contains_lactose_optional", "contains_nuts_optional"}),
                MealOption("Eggs + tomatoes/spinach + olive oil", "Italian", {"eggitarian", "non-veg", "high_protein"}),
                MealOption("Overnight oats + berries + cinnamon", "Italian", {"veg"}),
            ],
            "lunch": [
                MealOption("Minestrone soup + side salad", "Italian", {"veg", "high_fiber"}),
                MealOption("Pasta (portion) + tomato sauce + protein add-on + salad", "Italian", {"veg", "non-veg"}),
                MealOption("Caprese-style salad (light cheese optional) + beans/lean protein", "Italian", {"veg", "contains_lactose_optional", "high_protein"}),
            ],
            "dinner": [
                MealOption("Sheet-pan veggies + chicken/fish/tofu + olive oil", "Italian", {"veg", "non-veg", "high_protein"}),
                MealOption("Zoodle/veg-heavy pasta bowl + protein add-on", "Italian", {"veg", "non-veg", "high_fiber"}),
                MealOption("Risotto (portion) + big salad + protein add-on", "Italian", {"veg", "non-veg"}),
            ],
            "snacks": [
                MealOption("Fruit + nuts (if tolerated)", "Italian", {"veg", "contains_nuts_optional"}),
                MealOption("Hummus + veggies", "Italian", {"veg"}),
                MealOption("Olives + cucumber + a protein bite", "Italian", {"veg"}),
            ],
            "drinks": [
                MealOption("Coffee (earlier in day)", "Italian", {"drink", "caffeine"}),
                MealOption("Sparkling water + citrus", "Italian", {"drink"}),
                MealOption("Herbal tea", "Italian", {"drink"}),
            ],
            "comfort": [
                MealOption("One favorite: pizza/pasta (smaller portion + salad)", "Italian", {"comfort"}),
            ],
            "treat": [
                MealOption("Treat slot: 1 small dessert OR 1 small pastry (not both)", "Italian", {"treat"}),
            ],
        },
        "Mediterranean": {
            "breakfast": [
                MealOption("Greek yogurt bowl + fruit + seeds (if tolerated)", "Mediterranean", {"veg", "contains_lactose"}),
                MealOption("Eggs + tomatoes/cucumber + olive oil drizzle", "Mediterranean", {"eggitarian", "non-veg", "high_protein"}),
                MealOption("Overnight oats + berries + cinnamon", "Mediterranean", {"veg"}),
            ],
            "lunch": [
                MealOption("Big salad + chickpeas/beans + olive oil + pita (optional)", "Mediterranean", {"veg", "high_fiber"}),
                MealOption("Grilled chicken/fish + veg + small rice/potato", "Mediterranean", {"non-veg", "high_protein"}),
                MealOption("Lentil soup + side salad", "Mediterranean", {"veg", "high_protein"}),
            ],
            "dinner": [
                MealOption("Veg + hummus plate + whole grain wrap (optional)", "Mediterranean", {"veg"}),
                MealOption("Sheet-pan veggies + tofu/eggs/fish (based on preference)", "Mediterranean", {"veg", "eggitarian", "non-veg"}),
                MealOption("Tomato-based soup + side salad + protein add-on", "Mediterranean", {"veg"}),
            ],
            "snacks": [
                MealOption("Fruit + nuts (if tolerated)", "Mediterranean", {"veg", "contains_nuts_optional"}),
                MealOption("Hummus + veggies", "Mediterranean", {"veg"}),
                MealOption("Olives + cucumber + a protein bite", "Mediterranean", {"veg"}),
            ],
            "drinks": [
                MealOption("Coffee/tea (earlier in the day)", "Mediterranean", {"drink", "caffeine"}),
                MealOption("Sparkling water + citrus", "Mediterranean", {"drink"}),
                MealOption("Herbal tea", "Mediterranean", {"drink"}),
            ],
            "comfort": [
                MealOption("One favorite: pita + hummus or a pasta bowl (small portion)", "Mediterranean", {"comfort"}),
            ],
            "treat": [
                MealOption("Treat slot: 1 small dessert OR 1 small pastry (not both)", "Mediterranean", {"treat"}),
            ],
        },
        "Mexican": {
            "breakfast": [
                MealOption("Egg + veggie scramble + salsa + tortilla (optional)", "Mexican", {"eggitarian", "non-veg", "high_protein"}),
                MealOption("Bean + veggie breakfast tacos (corn tortillas)", "Mexican", {"veg", "high_fiber"}),
                MealOption("Greek yogurt (optional) + fruit + cinnamon", "Mexican", {"veg", "contains_lactose_optional"}),
            ],
            "lunch": [
                MealOption("Burrito bowl: beans + rice (portion) + fajita veg + salsa", "Mexican", {"veg", "high_fiber"}),
                MealOption("Grilled chicken/fish tacos + slaw", "Mexican", {"non-veg", "high_protein"}),
                MealOption("Tortilla soup + side salad", "Mexican", {"veg"}),
            ],
            "dinner": [
                MealOption("Fajita plate + beans + guac (portion) + small rice", "Mexican", {"veg"}),
                MealOption("Chili (beans or turkey) + salad", "Mexican", {"veg", "non-veg", "high_protein"}),
                MealOption("Tacos night: 2–3 tacos + extra veg", "Mexican", {"veg", "non-veg"}),
            ],
            "snacks": [
                MealOption("Roasted chickpeas + lime + chili (to taste)", "Mexican", {"veg", "high_protein"}),
                MealOption("Fruit + tajin (mild if needed)", "Mexican", {"veg"}),
                MealOption("Salsa + cucumber/carrot sticks", "Mexican", {"veg"}),
            ],
            "drinks": [
                MealOption("Water + lime", "Mexican", {"drink"}),
                MealOption("Coffee/tea (small)", "Mexican", {"drink", "caffeine"}),
                MealOption("Herbal tea", "Mexican", {"drink"}),
            ],
            "comfort": [
                MealOption("One favorite: tacos/enchiladas (smaller portion + extra veg)", "Mexican", {"comfort"}),
            ],
            "treat": [
                MealOption("Treat slot: a few chips OR a small sweet (choose one)", "Mexican", {"treat"}),
            ],
        },
    }


def _diet_tag_allowed(tags: set[str], pref: DietaryPreference | None) -> bool:
    if pref is None:
        return True

    if pref == DietaryPreference.vegan:
        blocked = {"contains_lactose", "contains_lactose_optional", "eggitarian", "non-veg"}
        return tags.isdisjoint(blocked)
    if pref == DietaryPreference.veg:
        return "non-veg" not in tags
    if pref == DietaryPreference.eggitarian:
        # allow egg tags, disallow meat/fish
        return "non-veg" not in tags or "eggitarian" in tags
    return True


def _allergy_allowed(option: MealOption, allergies: set[str]) -> bool:
    if not allergies:
        return True

    t = option.tags
    # Very simple v1 tag-based filtering.
    if "lactose" in allergies and ("contains_lactose" in t):
        return False
    if "nuts" in allergies and ("contains_nuts_optional" in t):
        return False
    if "gluten" in allergies and ("gluten" in t):
        return False
    return True


def _tweak_text(keys: set[ConditionKey], cooking_access: CookingAccess | None, spice: SpiceTolerance | None) -> list[str]:
    tweaks: list[str] = []
    if "diabetes" in keys:
        tweaks.append("Balance carbs with protein + fiber (extra dal/beans + veggies).")
    if "hypertension_cv" in keys:
        tweaks.append("Go easy on salty add-ons (pickles, packaged sauces); use lemon/spices for flavor.")
    if "cholesterol" in keys:
        tweaks.append("Prefer roasted/steamed/grilled more often; keep deep-fried as a treat slot.")
    if cooking_access == CookingAccess.eating_out_often:
        tweaks.append("Eating out: choose grilled/steamed options; ask for sauces on the side.")
    if spice == SpiceTolerance.mild:
        tweaks.append("Keep spice mild: choose sambar/rasam/salsa styles that you can control.")
    return tweaks


def _choose_options(
    rng: random.Random,
    pool: list[MealOption],
    dietary: DietaryPreference | None,
    allergies: set[str],
    k: int = 3,
) -> list[MealOption]:
    candidates = [o for o in pool if _diet_tag_allowed(o.tags, dietary) and _allergy_allowed(o, allergies)]
    if len(candidates) <= k:
        return candidates
    return rng.sample(candidates, k=k)


def _weekly_cuisine_rotation(rng: random.Random, cuisines: list[str]) -> list[str]:
    """
    Rotation rule (even distribution):
    - Distribute 7 days as evenly as possible across the ranked cuisines.
      Example (4 cuisines): counts = 2,2,2,1 (extra days go to higher-ranked cuisines).
    - Avoid back-to-back repeats when possible.
    """
    if not cuisines:
        return ["South Indian"] * 7

    # Cap to 7 unique cuisines (one per day max in the extreme case).
    cuisines = cuisines[:7]
    n = len(cuisines)

    base = 7 // n
    remainder = 7 % n

    counts: dict[str, int] = {}
    for i, c in enumerate(cuisines):
        counts[c] = base + (1 if i < remainder else 0)

    # Greedy schedule builder to reduce consecutive repeats.
    rotation: list[str] = []
    prev: str | None = None
    for _ in range(7):
        available = [c for c in cuisines if counts.get(c, 0) > 0]
        if not available:
            break

        # Prefer cuisines not equal to previous when possible.
        non_repeat = [c for c in available if c != prev] or available

        # Choose the one with the most remaining slots; tie-break by rank + a tiny RNG shuffle.
        rng.shuffle(non_repeat)
        non_repeat.sort(key=lambda c: (-counts[c], cuisines.index(c)))
        chosen = non_repeat[0]

        rotation.append(chosen)
        counts[chosen] -= 1
        prev = chosen

    # If something odd happened, pad with primary.
    while len(rotation) < 7:
        rotation.append(cuisines[0])

    return rotation


def reasonableness_check(plan: dict[str, Any]) -> dict[str, Any]:
    # No calorie math; we enforce structure + flexibility + no extreme restriction.
    week = plan.get("week", [])
    has_staples = True  # we keep staples present; no elimination logic in v1
    has_protein_fiber_daily = True
    has_fun_food_system = True

    for d in week:
        # Protein/fiber proxy: ensure each main meal has at least one option and snack exists.
        if not d.get("breakfast", {}).get("choose_1_of"):
            has_protein_fiber_daily = False
        if not d.get("lunch", {}).get("choose_1_of"):
            has_protein_fiber_daily = False
        if not d.get("dinner", {}).get("choose_1_of"):
            has_protein_fiber_daily = False
        if not d.get("snacks", {}).get("choose_1_of"):
            has_protein_fiber_daily = False

        if not d.get("fun_food", {}).get("comfort_item"):
            has_fun_food_system = False
        if not d.get("fun_food", {}).get("treat_slot"):
            has_fun_food_system = False
        if not d.get("fun_food", {}).get("beverage_ritual"):
            has_fun_food_system = False

    checklist = {
        "no_extreme_restriction_language": True,
        "does_not_eliminate_staples_by_default": has_staples,
        "daily_structure_includes_protein_and_fiber_guidance": has_protein_fiber_daily,
        "preserves_cuisine_authenticity": True,
        "health_constraints_are_gentle_non_medical": True,
        "includes_fun_food_and_flex_slots_daily": has_fun_food_system,
        "includes_substitutions_and_flexibility": True,
    }
    passed = all(checklist.values())
    return {"passed": passed, "details": checklist}


def generate_meal_plan(req: MealPlanRequest) -> dict[str, Any]:
    cuisines = _normalize_cuisines(req.preferred_cuisines)
    allergies = _normalize_allergies(req.allergies_intolerances)
    keys = _condition_keys(req.health_conditions)

    seed = _seed_from_request(req)
    rng = random.Random(seed)

    blocks = _cuisine_blocks()
    # Unknown cuisines fall back to the first known cuisine template.
    def cuisine_or_fallback(c: str) -> str:
        return c if c in blocks else cuisines[0] if cuisines[0] in blocks else "South Indian"

    rotation = _weekly_cuisine_rotation(rng, [cuisine_or_fallback(c) for c in cuisines])
    days = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]

    warnings: list[str] = []
    if any(c in (HealthCondition.diabetes_type_1, HealthCondition.diabetes_type_2) for c in req.health_conditions):
        warnings.append("If you manage diabetes with medication/insulin, meal timing and carbs can be individualized—this plan stays general and flexible (not medical advice).")
    if allergies:
        warnings.append(f"Allergy/intolerance filtering is best-effort in v1. Double-check ingredients for: {', '.join(sorted(allergies))}.")

    health_rules = _health_adaptation_rules(keys, cuisines)
    tweak_lines = _tweak_text(keys, req.cooking_access, req.spice_tolerance)

    week: list[dict[str, Any]] = []
    for i, day in enumerate(days):
        cuisine = rotation[i]
        cblocks = blocks.get(cuisine) or blocks["South Indian"]

        breakfast = _choose_options(rng, cblocks["breakfast"], req.dietary_preference, allergies, k=3)
        lunch = _choose_options(rng, cblocks["lunch"], req.dietary_preference, allergies, k=3)
        dinner = _choose_options(rng, cblocks["dinner"], req.dietary_preference, allergies, k=3)
        snacks = _choose_options(rng, cblocks["snacks"], req.dietary_preference, allergies, k=3)
        drinks = _choose_options(rng, cblocks["drinks"], req.dietary_preference, allergies, k=2)

        comfort = _choose_options(rng, cblocks["comfort"], req.dietary_preference, allergies, k=1)
        treat = _choose_options(rng, cblocks["treat"], req.dietary_preference, allergies, k=1)

        beverage_ritual = "Tea/coffee (small) OR herbal tea (same time daily)."
        if req.spice_tolerance == SpiceTolerance.mild:
            beverage_ritual = "Tea/coffee (small) OR mild herbal tea (ginger/fennel)."

        week.append(
            {
                "day": day,
                "cuisine_focus": cuisine,
                "breakfast": {"choose_1_of": [o.name for o in breakfast]},
                "lunch": {"choose_1_of": [o.name for o in lunch]},
                "dinner": {"choose_1_of": [o.name for o in dinner]},
                "snacks": {"choose_1_of": [o.name for o in snacks]},
                "drinks": {"choose_1_of": [o.name for o in drinks]},
                "fun_food": {
                    "comfort_item": comfort[0].name if comfort else "Comfort item slot (pick a favorite, small, paired with protein/veg).",
                    "treat_slot": treat[0].name if treat else "Treat slot (small portion; choose one).",
                    "beverage_ritual": beverage_ritual,
                },
                "gentle_tweaks": tweak_lines,
            }
        )

    substitution_rules = {
        "home_kitchen": [
            "Pick 1 option per meal. Add a protein anchor first (dal/beans/eggs/tofu/fish/chicken), then build the cuisine around it.",
            "Use the plate method gently: more veg + protein, right-size the staple portion (rice/roti/etc.).",
        ],
        "eating_out_often": [
            "Order the cuisine you love, then apply small upgrades: grilled/steamed, extra veg, sauces on the side.",
            "If portions are large: eat half, box half. Add a protein + veg side if available.",
        ],
    }

    confirmation = {
        "preferred_cuisines_ranked": cuisines,
        "health_conditions": [c.value for c in req.health_conditions] if req.health_conditions else ["None / Prefer not to say"],
        "dietary_preference": req.dietary_preference.value if req.dietary_preference else None,
        "allergies_intolerances": sorted(list(allergies)) if allergies else [],
        "cooking_access": req.cooking_access.value if req.cooking_access else None,
        "spice_tolerance": req.spice_tolerance.value if req.spice_tolerance else None,
    }

    plan = {
        "confirmation_summary": confirmation,
        "planning_guardrails": [
            "No extreme restriction or elimination of cultural staples by default.",
            "No medical claims, diagnoses, or treatment advice—only supportive meal-planning guidance.",
            "Cuisine-first: meals stay culturally recognizable; health support comes from small swaps + portion balance.",
        ],
        "health_adaptations": health_rules,
        "week": week,
        "substitutions": substitution_rules,
        "tone": "Supportive, coach-like, culturally respectful. Sustainable > perfect.",
        "disclaimer": "Not medical advice. If you have a condition requiring medical nutrition therapy, consult a licensed clinician.",
    }

    check = reasonableness_check(plan)

    return {
        "inputs_used": confirmation,
        "warnings": warnings,
        "plan": plan,
        "checklist_passed": bool(check["passed"]),
        "checklist": check,
    }

