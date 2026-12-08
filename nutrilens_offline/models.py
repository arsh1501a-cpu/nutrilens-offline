"""Typed domain models for NutriLens Offline."""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any


@dataclass(frozen=True)
class UncertaintyInterval:
    """Numeric range expressing low, primary midpoint, and high estimates."""

    low: float
    mid: float
    high: float
    unit: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize uncertainty band to JSON-friendly dictionary."""
        return {
            "low": round(self.low, 2),
            "mid": round(self.mid, 2),
            "high": round(self.high, 2),
            "unit": self.unit,
        }


@dataclass(frozen=True)
class NutrientProfile:
    """Macro and micronutrient values standardized per 100g edible portion."""

    calories_kcal: float
    protein_g: float
    carbs_g: float
    fiber_g: float
    sugars_g: float
    fat_g: float
    saturated_fat_g: float
    sodium_mg: float
    potassium_mg: float
    calcium_mg: float
    iron_mg: float
    vitamin_c_mg: float
    vitamin_d_mcg: float

    def scaled(self, grams: float) -> NutrientProfile:
        """Scale per-100g composition to a specified gram weight."""
        factor = max(0.0, grams) / 100.0
        return NutrientProfile(
            calories_kcal=self.calories_kcal * factor,
            protein_g=self.protein_g * factor,
            carbs_g=self.carbs_g * factor,
            fiber_g=self.fiber_g * factor,
            sugars_g=self.sugars_g * factor,
            fat_g=self.fat_g * factor,
            saturated_fat_g=self.saturated_fat_g * factor,
            sodium_mg=self.sodium_mg * factor,
            potassium_mg=self.potassium_mg * factor,
            calcium_mg=self.calcium_mg * factor,
            iron_mg=self.iron_mg * factor,
            vitamin_c_mg=self.vitamin_c_mg * factor,
            vitamin_d_mcg=self.vitamin_d_mcg * factor,
        )

    def to_dict(self) -> dict[str, float]:
        """Serialize profile rounded to 2 decimal places."""
        return {k: round(float(v), 2) for k, v in asdict(self).items()}


@dataclass(frozen=True)
class FoodItem:
    """Embedded USDA or IFCT food composition entry."""

    id: int
    name: str
    source: str
    category: str
    serving_g: float
    nutrients_per_100g: NutrientProfile
    aliases: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """Serialize food item and its per-100g nutrients."""
        return {
            "id": self.id,
            "name": self.name,
            "source": self.source,
            "category": self.category,
            "serving_g": round(self.serving_g, 1),
            "nutrients_per_100g": self.nutrients_per_100g.to_dict(),
            "aliases": list(self.aliases),
        }


@dataclass(frozen=True)
class FoodMatch:
    """Fuzzy food database search match."""

    item: FoodItem
    score: float
    matched_via: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize search match with score and match mechanism."""
        return {
            "item": self.item.to_dict(),
            "score": round(self.score, 3),
            "matched_via": self.matched_via,
        }


@dataclass(frozen=True)
class PigmentCluster:
    """Detected visual food color/pigment cluster from CPU meal analysis."""

    name: str
    ratio: float
    hex_color: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize visual pigment cluster."""
        return {
            "name": self.name,
            "ratio": round(self.ratio, 3),
            "hex_color": self.hex_color,
        }


@dataclass
class MealPhotoAnalysis:
    """CPU-only image segmentation and heuristic portion estimate."""

    width: int
    height: int
    coverage_ratio: float
    density_class: str
    pigment_clusters: list[PigmentCluster]
    inferred_category: str
    suggested_grams: UncertaintyInterval
    warnings: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, Any]:
        """Serialize meal photo analysis."""
        return {
            "width": self.width,
            "height": self.height,
            "coverage_ratio": round(self.coverage_ratio, 3),
            "density_class": self.density_class,
            "pigment_clusters": [c.to_dict() for c in self.pigment_clusters],
            "inferred_category": self.inferred_category,
            "suggested_grams": self.suggested_grams.to_dict(),
            "warnings": list(self.warnings),
        }


@dataclass
class MealEstimate:
    """Full meal macro/micronutrient estimation with explicit uncertainty bands."""

    matched_food: FoodItem
    match_score: float
    photo_analysis: MealPhotoAnalysis | None
    scale_factor: float
    plate_diameter_cm: float
    portion_grams: UncertaintyInterval
    nutrients: dict[str, UncertaintyInterval]
    confidence_label: str
    warnings: list[str]
    disclaimer: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize meal estimate to JSON-friendly dictionary."""
        return {
            "matched_food": self.matched_food.to_dict(),
            "match_score": round(self.match_score, 3),
            "photo_analysis": self.photo_analysis.to_dict() if self.photo_analysis else None,
            "scale_factor": round(self.scale_factor, 2),
            "plate_diameter_cm": round(self.plate_diameter_cm, 1),
            "portion_grams": self.portion_grams.to_dict(),
            "nutrients": {k: v.to_dict() for k, v in self.nutrients.items()},
            "confidence_label": self.confidence_label,
            "warnings": list(self.warnings),
            "disclaimer": self.disclaimer,
        }


@dataclass
class LabelScanResult:
    """Structured Nutrition Facts extraction from label OCR or raw text."""

    ocr_engine: str
    raw_text: str
    confidence: float
    serving_size: str | None
    servings_per_container: float | None
    calories_kcal: float | None
    total_fat_g: float | None
    saturated_fat_g: float | None
    trans_fat_g: float | None
    cholesterol_mg: float | None
    sodium_mg: float | None
    total_carbs_g: float | None
    dietary_fiber_g: float | None
    total_sugars_g: float | None
    added_sugars_g: float | None
    protein_g: float | None
    vitamin_d_mcg: float | None
    calcium_mg: float | None
    iron_mg: float | None
    potassium_mg: float | None
    atwater_expected_kcal: float | None
    warnings: list[str]
    disclaimer: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize label scan output."""
        return asdict(self)


@dataclass(frozen=True)
class MealLogEntry:
    """Persisted offline meal entry in SQLite."""

    id: int
    logged_date: str
    meal_type: str
    food_name: str
    source: str
    grams: float
    calories_mid: float
    calories_low: float
    calories_high: float
    protein_g: float
    carbs_g: float
    fiber_g: float
    fat_g: float
    sodium_mg: float
    potassium_mg: float
    calcium_mg: float
    iron_mg: float
    vitamin_c_mg: float
    notes: str
    created_utc: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize meal log entry."""
        return asdict(self)


@dataclass
class DailySummary:
    """Daily aggregated nutrient totals with calorie uncertainty range."""

    date: str
    meal_count: int
    total_grams: float
    calories: UncertaintyInterval
    protein_g: float
    carbs_g: float
    fiber_g: float
    fat_g: float
    sodium_mg: float
    potassium_mg: float
    calcium_mg: float
    iron_mg: float
    vitamin_c_mg: float
    entries: list[MealLogEntry]
    disclaimer: str

    def to_dict(self) -> dict[str, Any]:
        """Serialize daily summary."""
        return {
            "date": self.date,
            "meal_count": self.meal_count,
            "total_grams": round(self.total_grams, 1),
            "calories": self.calories.to_dict(),
            "protein_g": round(self.protein_g, 2),
            "carbs_g": round(self.carbs_g, 2),
            "fiber_g": round(self.fiber_g, 2),
            "fat_g": round(self.fat_g, 2),
            "sodium_mg": round(self.sodium_mg, 2),
            "potassium_mg": round(self.potassium_mg, 2),
            "calcium_mg": round(self.calcium_mg, 2),
            "iron_mg": round(self.iron_mg, 2),
            "vitamin_c_mg": round(self.vitamin_c_mg, 2),
            "entries": [e.to_dict() for e in self.entries],
            "disclaimer": self.disclaimer,
        }
