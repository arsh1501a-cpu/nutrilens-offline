"""TDD tests for embedded USDA/IFCT SQLite food composition database."""

from __future__ import annotations

from pathlib import Path

from nutrilens_offline.food_db import FoodDatabase


def test_food_db_seeds_usda_and_ifct_entries(tmp_path: Path) -> None:
    db_path = tmp_path / "nutrilens.db"
    with FoodDatabase(db_path) as db:
        db.ensure_seeded()
        total = db.count_foods()
        assert total >= 75
        usda_items = db.list_foods(source="USDA", limit=100)
        ifct_items = db.list_foods(source="IFCT", limit=100)
        assert len(usda_items) >= 25
        assert len(ifct_items) >= 20


def test_food_db_seed_is_idempotent(tmp_path: Path) -> None:
    db_path = tmp_path / "nutrilens.db"
    with FoodDatabase(db_path) as db:
        first = db.ensure_seeded()
        second = db.ensure_seeded()
        assert first >= 75
        assert second == first


def test_food_db_fuzzy_lookup_handles_typos_and_aliases(tmp_path: Path) -> None:
    db_path = tmp_path / "nutrilens.db"
    with FoodDatabase(db_path) as db:
        db.ensure_seeded()
        matches = db.search_foods("dal tadka")
        assert matches
        assert "dal" in matches[0].item.name.lower()

        fuzzy = db.search_foods("salmn qinoa")
        assert fuzzy
        assert any("salmon" in m.item.name.lower() for m in fuzzy)

        alias_match = db.search_foods("chapati")
        assert alias_match
        assert alias_match[0].score >= 0.7


def test_food_db_empty_or_unknown_query_boundaries(tmp_path: Path) -> None:
    db_path = tmp_path / "nutrilens.db"
    with FoodDatabase(db_path) as db:
        db.ensure_seeded()
        assert db.search_foods("   ") == []
        assert db.search_foods("zzzzqqqqnonexistent999") == []
        limited = db.search_foods("a", limit=3)
        assert len(limited) <= 3
