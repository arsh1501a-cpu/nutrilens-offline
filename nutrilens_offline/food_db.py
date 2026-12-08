"""Embedded SQLite USDA/IFCT food composition database with fuzzy lookup."""

from __future__ import annotations

import os
import re
import sqlite3
from difflib import SequenceMatcher
from pathlib import Path

from nutrilens_offline.models import FoodItem, FoodMatch, NutrientProfile
from nutrilens_offline.seed_data import SEED_FOODS

_TOKEN_RE = re.compile(r"[a-z0-9]+")


def get_default_db_path() -> Path:
    """Return writable SQLite DB path under NUTRILENS_DB_PATH or user home directory."""
    env_override = os.environ.get("NUTRILENS_DB_PATH", "").strip()
    if env_override:
        return Path(env_override).expanduser().resolve()
    return (Path.home() / ".nutrilens_offline" / "nutrilens.db").resolve()


def _normalize_text(text: str) -> str:
    return " ".join(_TOKEN_RE.findall(text.lower()))


class FoodDatabase:
    """Thread-safe local SQLite storage for USDA/IFCT foods and daily meal logs."""

    def __init__(self, db_path: Path | None = None) -> None:
        self.db_path = (db_path or get_default_db_path()).resolve()
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self._conn = sqlite3.connect(str(self.db_path), timeout=15.0)
        self._conn.row_factory = sqlite3.Row
        self._conn.execute("PRAGMA foreign_keys = ON;")
        self._init_schema()

    def __enter__(self) -> FoodDatabase:
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        self.close()

    def close(self) -> None:
        """Close the SQLite connection cleanly."""
        self._conn.close()

    @property
    def connection(self) -> sqlite3.Connection:
        """Expose active SQLite connection for meal logger operations."""
        return self._conn

    def _init_schema(self) -> None:
        self._conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS food_items (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                name TEXT NOT NULL UNIQUE,
                norm_name TEXT NOT NULL,
                source TEXT NOT NULL,
                category TEXT NOT NULL,
                serving_g REAL NOT NULL,
                calories_kcal REAL NOT NULL,
                protein_g REAL NOT NULL,
                carbs_g REAL NOT NULL,
                fiber_g REAL NOT NULL,
                sugars_g REAL NOT NULL,
                fat_g REAL NOT NULL,
                saturated_fat_g REAL NOT NULL,
                sodium_mg REAL NOT NULL,
                potassium_mg REAL NOT NULL,
                calcium_mg REAL NOT NULL,
                iron_mg REAL NOT NULL,
                vitamin_c_mg REAL NOT NULL,
                vitamin_d_mcg REAL NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_food_items_norm_name
                ON food_items(norm_name);
            CREATE INDEX IF NOT EXISTS idx_food_items_source
                ON food_items(source);

            CREATE TABLE IF NOT EXISTS food_aliases (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                food_id INTEGER NOT NULL REFERENCES food_items(id) ON DELETE CASCADE,
                alias TEXT NOT NULL,
                norm_alias TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_food_aliases_norm
                ON food_aliases(norm_alias);

            CREATE TABLE IF NOT EXISTS meal_logs (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                logged_date TEXT NOT NULL,
                meal_type TEXT NOT NULL,
                food_name TEXT NOT NULL,
                source TEXT NOT NULL,
                grams REAL NOT NULL,
                calories_mid REAL NOT NULL,
                calories_low REAL NOT NULL,
                calories_high REAL NOT NULL,
                protein_g REAL NOT NULL,
                carbs_g REAL NOT NULL,
                fiber_g REAL NOT NULL,
                fat_g REAL NOT NULL,
                sodium_mg REAL NOT NULL,
                potassium_mg REAL NOT NULL,
                calcium_mg REAL NOT NULL,
                iron_mg REAL NOT NULL,
                vitamin_c_mg REAL NOT NULL,
                notes TEXT NOT NULL DEFAULT '',
                created_utc TEXT NOT NULL
            );

            CREATE INDEX IF NOT EXISTS idx_meal_logs_date
                ON meal_logs(logged_date);
            """
        )
        self._conn.commit()

    def count_foods(self) -> int:
        """Return number of food entries stored in SQLite."""
        row = self._conn.execute("SELECT COUNT(*) AS cnt FROM food_items").fetchone()
        return int(row["cnt"]) if row else 0

    def ensure_seeded(self) -> int:
        """Seed embedded USDA and IFCT food composition rows idempotently."""
        with self._conn:
            for row in SEED_FOODS:
                norm_name = _normalize_text(row.name)
                cur = self._conn.execute(
                    """
                    INSERT OR IGNORE INTO food_items (
                        name, norm_name, source, category, serving_g,
                        calories_kcal, protein_g, carbs_g, fiber_g, sugars_g,
                        fat_g, saturated_fat_g, sodium_mg, potassium_mg,
                        calcium_mg, iron_mg, vitamin_c_mg, vitamin_d_mcg
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                    """,
                    (
                        row.name,
                        norm_name,
                        row.source,
                        row.category,
                        row.serving_g,
                        row.calories_kcal,
                        row.protein_g,
                        row.carbs_g,
                        row.fiber_g,
                        row.sugars_g,
                        row.fat_g,
                        row.saturated_fat_g,
                        row.sodium_mg,
                        row.potassium_mg,
                        row.calcium_mg,
                        row.iron_mg,
                        row.vitamin_c_mg,
                        row.vitamin_d_mcg,
                    ),
                )
                if cur.lastrowid and cur.rowcount > 0:
                    food_id = int(cur.lastrowid)
                    for alias in row.aliases:
                        self._conn.execute(
                            "INSERT INTO food_aliases (food_id, alias, norm_alias) "
                            "VALUES (?, ?, ?)",
                            (food_id, alias, _normalize_text(alias)),
                        )
        return self.count_foods()

    def _row_to_item(self, row: sqlite3.Row, aliases: tuple[str, ...]) -> FoodItem:
        return FoodItem(
            id=int(row["id"]),
            name=str(row["name"]),
            source=str(row["source"]),
            category=str(row["category"]),
            serving_g=float(row["serving_g"]),
            nutrients_per_100g=NutrientProfile(
                calories_kcal=float(row["calories_kcal"]),
                protein_g=float(row["protein_g"]),
                carbs_g=float(row["carbs_g"]),
                fiber_g=float(row["fiber_g"]),
                sugars_g=float(row["sugars_g"]),
                fat_g=float(row["fat_g"]),
                saturated_fat_g=float(row["saturated_fat_g"]),
                sodium_mg=float(row["sodium_mg"]),
                potassium_mg=float(row["potassium_mg"]),
                calcium_mg=float(row["calcium_mg"]),
                iron_mg=float(row["iron_mg"]),
                vitamin_c_mg=float(row["vitamin_c_mg"]),
                vitamin_d_mcg=float(row["vitamin_d_mcg"]),
            ),
            aliases=aliases,
        )

    def _load_aliases_map(self, food_ids: list[int]) -> dict[int, tuple[str, ...]]:
        if not food_ids:
            return {}
        wanted = set(food_ids)
        rows = self._conn.execute("SELECT food_id, alias FROM food_aliases").fetchall()
        grouped: dict[int, list[str]] = {}
        for r in rows:
            fid = int(r["food_id"])
            if fid in wanted:
                grouped.setdefault(fid, []).append(str(r["alias"]))
        return {fid: tuple(vals) for fid, vals in grouped.items()}

    def list_foods(self, *, source: str | None = None, limit: int = 100) -> list[FoodItem]:
        """List stored food items with bounded SQLite LIMIT."""
        safe_limit = max(1, min(int(limit), 250))
        if source and source.upper() in {"USDA", "IFCT"}:
            rows = self._conn.execute(
                "SELECT * FROM food_items WHERE source = ? ORDER BY name ASC LIMIT ?",
                (source.upper(), safe_limit),
            ).fetchall()
        else:
            rows = self._conn.execute(
                "SELECT * FROM food_items ORDER BY name ASC LIMIT ?",
                (safe_limit,),
            ).fetchall()
        aliases_map = self._load_aliases_map([int(r["id"]) for r in rows])
        return [self._row_to_item(r, aliases_map.get(int(r["id"]), ())) for r in rows]

    def get_food_by_name(self, name: str) -> FoodItem | None:
        """Retrieve a food entry by exact case-insensitive name or alias."""
        norm = _normalize_text(name)
        if not norm:
            return None
        row = self._conn.execute(
            "SELECT * FROM food_items WHERE norm_name = ? LIMIT 1", (norm,)
        ).fetchone()
        if row is None:
            alias_row = self._conn.execute(
                """
                SELECT f.* FROM food_items f
                JOIN food_aliases a ON a.food_id = f.id
                WHERE a.norm_alias = ? LIMIT 1
                """,
                (norm,),
            ).fetchone()
            row = alias_row
        if row is None:
            return None
        fid = int(row["id"])
        aliases_map = self._load_aliases_map([fid])
        return self._row_to_item(row, aliases_map.get(fid, ()))

    def search_foods(
        self,
        query: str,
        *,
        source: str | None = None,
        category: str | None = None,
        limit: int = 15,
        min_score: float = 0.42,
    ) -> list[FoodMatch]:
        """Search foods using indexed normalization, token overlap, and fuzzy matching."""
        norm_q = _normalize_text(query)
        if not norm_q:
            return []
        q_tokens = set(norm_q.split())
        safe_limit = max(1, min(int(limit), 50))

        src_val = source.upper() if source and source.upper() in {"USDA", "IFCT"} else None
        cat_val = category.strip() if category and category.strip() else None
        rows = self._conn.execute(
            """
            SELECT * FROM food_items
            WHERE (? IS NULL OR source = ?)
              AND (? IS NULL OR category = ?)
            LIMIT 250
            """,
            (src_val, src_val, cat_val, cat_val),
        ).fetchall()
        aliases_map = self._load_aliases_map([int(r["id"]) for r in rows])

        scored: list[FoodMatch] = []
        for row in rows:
            fid = int(row["id"])
            aliases = aliases_map.get(fid, ())
            candidates = [(str(row["norm_name"]), "name"), *((*_norm_pair(a),) for a in aliases)]
            best_score = 0.0
            best_via = "name"
            for cand_norm, via in candidates:
                score = _score_match(norm_q, q_tokens, cand_norm)
                if score > best_score:
                    best_score = score
                    best_via = via
            if best_score >= min_score:
                scored.append(
                    FoodMatch(
                        item=self._row_to_item(row, aliases),
                        score=best_score,
                        matched_via=best_via,
                    )
                )

        scored.sort(key=lambda m: (-m.score, m.item.name))
        return scored[:safe_limit]


def _norm_pair(alias: str) -> tuple[str, str]:
    return (_normalize_text(alias), "alias")


def _score_match(norm_q: str, q_tokens: set[str], cand_norm: str) -> float:
    if not cand_norm:
        return 0.0
    if norm_q == cand_norm:
        return 1.0
    if norm_q in cand_norm:
        coverage = len(norm_q) / max(len(cand_norm), 1)
        return min(0.96, 0.78 + 0.18 * coverage)

    cand_tokens = set(cand_norm.split())
    overlap = len(q_tokens & cand_tokens) / max(len(q_tokens), 1)
    seq_ratio = SequenceMatcher(None, norm_q, cand_norm).ratio()

    token_fuzzy = 0.0
    if q_tokens and cand_tokens:
        best_per_q = [
            max(SequenceMatcher(None, qt, ct).ratio() for ct in cand_tokens) for qt in q_tokens
        ]
        token_fuzzy = sum(best_per_q) / len(best_per_q)

    return max(seq_ratio, 0.45 * overlap + 0.55 * token_fuzzy)
