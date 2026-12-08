"""SQLite meal logger, daily summary aggregator, and safe CSV/JSON exporters."""

from __future__ import annotations

import csv
import io
import json
from datetime import UTC, datetime
from typing import Any

from nutrilens_offline import DISCLAIMER_TEXT
from nutrilens_offline.food_db import FoodDatabase
from nutrilens_offline.models import DailySummary, MealLogEntry, UncertaintyInterval

_FORMULA_PREFIXES = ("=", "+", "-", "@", "\t", "\r")


def escape_csv_cell(value: object) -> str:
    """Neutralize spreadsheet formula injection in exported CSV text cells."""
    text = "" if value is None else str(value)
    stripped = text.lstrip(" ")
    if text.startswith(_FORMULA_PREFIXES) or stripped.startswith(_FORMULA_PREFIXES):
        return "'" + text
    return text


def _today_iso() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%d")


def _utc_now_iso() -> str:
    return datetime.now(UTC).replace(microsecond=0).isoformat().replace("+00:00", "Z")


class MealLogger:
    """CRUD meal tracker and daily summary exporter backed by SQLite."""

    def __init__(self, db: FoodDatabase) -> None:
        self._db = db
        self._conn = db.connection

    def log_meal(
        self,
        *,
        food_name: str,
        source: str = "LOCAL",
        grams: float,
        calories_mid: float,
        calories_low: float | None = None,
        calories_high: float | None = None,
        protein_g: float = 0.0,
        carbs_g: float = 0.0,
        fiber_g: float = 0.0,
        fat_g: float = 0.0,
        sodium_mg: float = 0.0,
        potassium_mg: float = 0.0,
        calcium_mg: float = 0.0,
        iron_mg: float = 0.0,
        vitamin_c_mg: float = 0.0,
        meal_type: str = "lunch",
        logged_date: str | None = None,
        notes: str = "",
    ) -> int:
        """Persist a meal entry to SQLite and return the created row id."""
        clean_name = food_name.strip()
        if not clean_name:
            raise ValueError("food_name must not be empty")
        date_str = (logged_date or _today_iso()).strip()
        c_mid = max(0.0, float(calories_mid))
        c_low = max(
            0.0, float(calories_low) if calories_low is not None else round(c_mid * 0.84, 1)
        )
        c_high = max(
            c_mid, float(calories_high) if calories_high is not None else round(c_mid * 1.16, 1)
        )

        with self._conn:
            cur = self._conn.execute(
                """
                INSERT INTO meal_logs (
                    logged_date, meal_type, food_name, source, grams,
                    calories_mid, calories_low, calories_high,
                    protein_g, carbs_g, fiber_g, fat_g,
                    sodium_mg, potassium_mg, calcium_mg, iron_mg, vitamin_c_mg,
                    notes, created_utc
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    date_str,
                    meal_type.strip().lower() or "lunch",
                    clean_name,
                    source.strip() or "LOCAL",
                    max(0.0, float(grams)),
                    c_mid,
                    c_low,
                    c_high,
                    max(0.0, float(protein_g)),
                    max(0.0, float(carbs_g)),
                    max(0.0, float(fiber_g)),
                    max(0.0, float(fat_g)),
                    max(0.0, float(sodium_mg)),
                    max(0.0, float(potassium_mg)),
                    max(0.0, float(calcium_mg)),
                    max(0.0, float(iron_mg)),
                    max(0.0, float(vitamin_c_mg)),
                    notes.strip(),
                    _utc_now_iso(),
                ),
            )
            return int(cur.lastrowid or 0)

    def list_meals(
        self,
        *,
        logged_date: str | None = None,
        limit: int = 200,
    ) -> list[MealLogEntry]:
        """List logged meals optionally filtered by ISO date (YYYY-MM-DD)."""
        safe_limit = max(1, min(int(limit), 500))
        if logged_date and logged_date.strip():
            rows = self._conn.execute(
                """
                SELECT * FROM meal_logs
                WHERE logged_date = ?
                ORDER BY id DESC LIMIT ?
                """,
                (logged_date.strip(), safe_limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM meal_logs ORDER BY logged_date DESC, id DESC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        return [
            MealLogEntry(
                id=int(r["id"]),
                logged_date=str(r["logged_date"]),
                meal_type=str(r["meal_type"]),
                food_name=str(r["food_name"]),
                source=str(r["source"]),
                grams=float(r["grams"]),
                calories_mid=float(r["calories_mid"]),
                calories_low=float(r["calories_low"]),
                calories_high=float(r["calories_high"]),
                protein_g=float(r["protein_g"]),
                carbs_g=float(r["carbs_g"]),
                fiber_g=float(r["fiber_g"]),
                fat_g=float(r["fat_g"]),
                sodium_mg=float(r["sodium_mg"]),
                potassium_mg=float(r["potassium_mg"]),
                calcium_mg=float(r["calcium_mg"]),
                iron_mg=float(r["iron_mg"]),
                vitamin_c_mg=float(r["vitamin_c_mg"]),
                notes=str(r["notes"]),
                created_utc=str(r["created_utc"]),
            )
            for r in rows
        ]

    def delete_meal(self, entry_id: int) -> bool:
        """Delete a logged meal entry by id."""
        with self._conn:
            cur = self._conn.execute("DELETE FROM meal_logs WHERE id = ?", (int(entry_id),))
        return cur.rowcount > 0

    def daily_summary(self, logged_date: str | None = None) -> DailySummary:
        """Compute daily calorie uncertainty interval and macro/micro totals."""
        date_str = (logged_date or _today_iso()).strip()
        entries = self.list_meals(logged_date=date_str, limit=500)
        return DailySummary(
            date=date_str,
            meal_count=len(entries),
            total_grams=round(sum(e.grams for e in entries), 1),
            calories=UncertaintyInterval(
                low=round(sum(e.calories_low for e in entries), 1),
                mid=round(sum(e.calories_mid for e in entries), 1),
                high=round(sum(e.calories_high for e in entries), 1),
                unit="kcal",
            ),
            protein_g=round(sum(e.protein_g for e in entries), 2),
            carbs_g=round(sum(e.carbs_g for e in entries), 2),
            fiber_g=round(sum(e.fiber_g for e in entries), 2),
            fat_g=round(sum(e.fat_g for e in entries), 2),
            sodium_mg=round(sum(e.sodium_mg for e in entries), 2),
            potassium_mg=round(sum(e.potassium_mg for e in entries), 2),
            calcium_mg=round(sum(e.calcium_mg for e in entries), 2),
            iron_mg=round(sum(e.iron_mg for e in entries), 2),
            vitamin_c_mg=round(sum(e.vitamin_c_mg for e in entries), 2),
            entries=entries,
            disclaimer=DISCLAIMER_TEXT,
        )

    def export_csv(self, logged_date: str | None = None) -> str:
        """Export meal logs to formula-safe CSV string."""
        entries = self.list_meals(logged_date=logged_date, limit=500)
        buf = io.StringIO()
        writer = csv.writer(buf, lineterminator="\n")
        writer.writerow(
            [
                "id",
                "logged_date",
                "meal_type",
                "food_name",
                "source",
                "grams",
                "calories_low",
                "calories_mid",
                "calories_high",
                "protein_g",
                "carbs_g",
                "fiber_g",
                "fat_g",
                "sodium_mg",
                "potassium_mg",
                "calcium_mg",
                "iron_mg",
                "vitamin_c_mg",
                "notes",
                "created_utc",
            ]
        )
        for entry in entries:
            writer.writerow(
                [
                    entry.id,
                    escape_csv_cell(entry.logged_date),
                    escape_csv_cell(entry.meal_type),
                    escape_csv_cell(entry.food_name),
                    escape_csv_cell(entry.source),
                    round(entry.grams, 1),
                    round(entry.calories_low, 1),
                    round(entry.calories_mid, 1),
                    round(entry.calories_high, 1),
                    round(entry.protein_g, 2),
                    round(entry.carbs_g, 2),
                    round(entry.fiber_g, 2),
                    round(entry.fat_g, 2),
                    round(entry.sodium_mg, 2),
                    round(entry.potassium_mg, 2),
                    round(entry.calcium_mg, 2),
                    round(entry.iron_mg, 2),
                    round(entry.vitamin_c_mg, 2),
                    escape_csv_cell(entry.notes),
                    escape_csv_cell(entry.created_utc),
                ]
            )
        return buf.getvalue()

    def export_json(self, logged_date: str | None = None) -> str:
        """Export daily summary and entries as formatted JSON."""
        summary = self.daily_summary(logged_date)
        payload: dict[str, Any] = summary.to_dict()
        return json.dumps(payload, indent=2)
