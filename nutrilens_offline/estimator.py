"""Macro & micronutrient estimation engine with explicit uncertainty intervals."""

from __future__ import annotations

from pathlib import Path

from nutrilens_offline import DISCLAIMER_TEXT
from nutrilens_offline.food_db import FoodDatabase
from nutrilens_offline.image_preprocess import analyze_meal_image
from nutrilens_offline.models import (
    FoodItem,
    MealEstimate,
    MealPhotoAnalysis,
    UncertaintyInterval,
)

_CATEGORY_FALLBACKS: dict[str, str] = {
    "salad_bowl": "Mediterranean Chickpea Salad",
    "curry_rice": "Dal Tadka & Steamed Rice",
    "grain_protein_bowl": "Salmon Quinoa Bowl",
    "flatbread_plate": "Masala Dosa",
    "breakfast_oat_fruit": "Oatmeal with Mixed Berries",
}


def _make_interval(mid: float, spread: float, unit: str) -> UncertaintyInterval:
    low = max(0.0, round(mid * (1.0 - spread), 2))
    high = max(low, round(mid * (1.0 + spread), 2))
    return UncertaintyInterval(low=low, mid=round(mid, 2), high=high, unit=unit)


def estimate_meal(
    db: FoodDatabase,
    *,
    image_source: Path | bytes | None = None,
    dish_hint: str | None = None,
    plate_diameter_cm: float = 26.0,
    scale_factor: float = 1.0,
    meal_type: str = "lunch",
) -> MealEstimate:
    """Combine food composition lookup with photo coverage/plate calibration."""
    db.ensure_seeded()
    clamped_plate = max(12.0, min(45.0, float(plate_diameter_cm)))
    clamped_scale = max(0.25, min(4.0, float(scale_factor)))
    plate_area_factor = max(0.45, min(1.9, (clamped_plate / 26.0) ** 1.45))

    photo_analysis: MealPhotoAnalysis | None = None
    warnings: list[str] = []
    if image_source is not None:
        photo_analysis = analyze_meal_image(image_source)
        warnings.extend(photo_analysis.warnings)

    matched_item: FoodItem | None = None
    match_score = 0.0

    hint = (dish_hint or "").strip()
    if hint:
        matches = db.search_foods(hint, limit=3, min_score=0.35)
        if matches:
            matched_item = matches[0].item
            match_score = matches[0].score
        else:
            warnings.append(
                f"No strong USDA/IFCT match found for {hint!r}; falling back to visual profile."
            )

    if matched_item is None and photo_analysis is not None:
        fallback_name = _CATEGORY_FALLBACKS.get(
            photo_analysis.inferred_category, "Salmon Quinoa Bowl"
        )
        matched_item = db.get_food_by_name(fallback_name)
        match_score = 0.58

    if matched_item is None:
        all_items = db.list_foods(limit=1)
        if not all_items:
            raise RuntimeError("Food composition database is empty")
        matched_item = all_items[0]
        match_score = 0.40

    if photo_analysis is not None:
        base_g = 0.55 * matched_item.serving_g + 0.45 * photo_analysis.suggested_grams.mid
        spread = 0.16 if hint and match_score >= 0.72 else 0.24
    else:
        base_g = matched_item.serving_g
        spread = 0.14 if hint and match_score >= 0.8 else 0.22

    mid_grams = round(base_g * plate_area_factor * clamped_scale, 1)
    portion_band = UncertaintyInterval(
        low=round(mid_grams * (1.0 - spread), 1),
        mid=mid_grams,
        high=round(mid_grams * (1.0 + spread), 1),
        unit="g",
    )

    scaled = matched_item.nutrients_per_100g.scaled(mid_grams)
    nutrients = {
        "calories": _make_interval(scaled.calories_kcal, spread, "kcal"),
        "protein": _make_interval(scaled.protein_g, spread, "g"),
        "carbs": _make_interval(scaled.carbs_g, spread, "g"),
        "fiber": _make_interval(scaled.fiber_g, spread, "g"),
        "sugars": _make_interval(scaled.sugars_g, spread, "g"),
        "fat": _make_interval(scaled.fat_g, spread, "g"),
        "saturated_fat": _make_interval(scaled.saturated_fat_g, spread, "g"),
        "sodium": _make_interval(scaled.sodium_mg, spread, "mg"),
        "potassium": _make_interval(scaled.potassium_mg, spread, "mg"),
        "calcium": _make_interval(scaled.calcium_mg, spread, "mg"),
        "iron": _make_interval(scaled.iron_mg, spread, "mg"),
        "vitamin_c": _make_interval(scaled.vitamin_c_mg, spread, "mg"),
    }

    if match_score >= 0.82 and hint:
        confidence_label = "Moderate-High"
    elif match_score >= 0.55:
        confidence_label = "Moderate"
    else:
        confidence_label = "Low-Heuristic"

    if meal_type.lower() not in {"breakfast", "lunch", "dinner", "snack"}:
        warnings.append(f"Unrecognized meal_type {meal_type!r}; recorded under generic estimate.")

    return MealEstimate(
        matched_food=matched_item,
        match_score=match_score,
        photo_analysis=photo_analysis,
        scale_factor=clamped_scale,
        plate_diameter_cm=clamped_plate,
        portion_grams=portion_band,
        nutrients=nutrients,
        confidence_label=confidence_label,
        warnings=warnings,
        disclaimer=DISCLAIMER_TEXT,
    )
