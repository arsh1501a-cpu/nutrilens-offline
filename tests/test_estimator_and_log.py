"""TDD tests for meal estimation uncertainty intervals, SQLite meal log, and safe exports."""

from __future__ import annotations

import csv
import io
import json
from pathlib import Path

from nutrilens_offline.estimator import estimate_meal
from nutrilens_offline.food_db import FoodDatabase
from nutrilens_offline.meal_log import MealLogger, escape_csv_cell
from tests.test_image_preprocess import _make_meal_png_bytes


def test_estimate_meal_produces_ordered_uncertainty_intervals(tmp_path: Path) -> None:
    db_path = tmp_path / "nutrilens.db"
    with FoodDatabase(db_path) as db:
        db.ensure_seeded()
        est = estimate_meal(
            db,
            image_source=_make_meal_png_bytes(green_plate=True),
            dish_hint="salmon quinoa bowl",
            plate_diameter_cm=28.0,
            scale_factor=1.1,
            meal_type="lunch",
        )
        assert "salmon" in est.matched_food.name.lower()
        assert est.portion_grams.low < est.portion_grams.mid < est.portion_grams.high
        kcal = est.nutrients["calories"]
        assert kcal.low < kcal.mid < kcal.high
        assert est.nutrients["protein"].mid > 0
        assert "can make mistakes" in est.disclaimer.lower()


def test_meal_logger_crud_daily_summary_and_csv_formula_protection(tmp_path: Path) -> None:
    db_path = tmp_path / "nutrilens.db"
    assert escape_csv_cell("=CMD|' /C calc'!A0") == "'=CMD|' /C calc'!A0"
    assert escape_csv_cell("  +SUM(A1:A2)") == "'  +SUM(A1:A2)"
    assert escape_csv_cell("Normal Oats") == "Normal Oats"

    with FoodDatabase(db_path) as db:
        db.ensure_seeded()
        logger = MealLogger(db)
        entry_id = logger.log_meal(
            logged_date="2026-12-08",
            meal_type="breakfast",
            food_name="=HYPERLINK(\"http://evil\",\"Oats\")",
            source="USDA",
            grams=200.0,
            calories_mid=310.0,
            calories_low=265.0,
            calories_high=360.0,
            protein_g=11.0,
            carbs_g=54.0,
            fiber_g=8.0,
            fat_g=6.0,
            sodium_mg=10.0,
            potassium_mg=280.0,
            calcium_mg=40.0,
            iron_mg=3.0,
            vitamin_c_mg=0.0,
            notes="+100% pure",
        )
        assert entry_id > 0

        summary = logger.daily_summary("2026-12-08")
        assert summary.meal_count == 1
        assert summary.calories.mid == 310.0
        assert summary.calories.low == 265.0
        assert summary.calories.high == 360.0

        csv_text = logger.export_csv("2026-12-08")
        rows = list(csv.DictReader(io.StringIO(csv_text)))
        assert len(rows) == 1
        assert rows[0]["food_name"].startswith("'=")
        assert rows[0]["notes"].startswith("'+")

        json_payload = json.loads(logger.export_json("2026-12-08"))
        assert json_payload["date"] == "2026-12-08"
        assert json_payload["meal_count"] == 1
        assert "disclaimer" in json_payload

        assert logger.delete_meal(entry_id) is True
        assert logger.daily_summary("2026-12-08").meal_count == 0
