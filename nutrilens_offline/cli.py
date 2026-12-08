"""Ergonomic offline CLI for NutriLens Offline."""

from __future__ import annotations

import argparse
import json
import sys
import webbrowser
from collections.abc import Sequence
from pathlib import Path

from nutrilens_offline import DISCLAIMER_TEXT, __version__
from nutrilens_offline.estimator import estimate_meal
from nutrilens_offline.food_db import FoodDatabase, get_default_db_path
from nutrilens_offline.image_preprocess import ImageValidationError
from nutrilens_offline.label_ocr import scan_nutrition_label
from nutrilens_offline.meal_log import MealLogger
from nutrilens_offline.server import create_server


def build_parser() -> argparse.ArgumentParser:
    """Construct top-level CLI parser for NutriLens Offline."""
    parser = argparse.ArgumentParser(
        prog="nutrilens",
        description="Local CPU-only meal photo analyzer, nutrition-label OCR, and SQLite tracker.",
    )
    parser.add_argument("--version", action="version", version=f"nutrilens-offline {__version__}")
    parser.add_argument("--db", type=Path, default=None, help="Path to SQLite database file")
    parser.add_argument("--json", action="store_true", help="Output structured JSON")

    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="Initialize and seed embedded USDA/IFCT SQLite database")

    p_lookup = sub.add_parser("lookup", help="Fuzzy search embedded USDA/IFCT food database")
    p_lookup.add_argument("query", help="Dish or ingredient search query")
    p_lookup.add_argument("--source", choices=("USDA", "IFCT"), default=None)
    p_lookup.add_argument("--limit", type=int, default=8)

    p_meal = sub.add_parser("analyze-meal", help="Estimate meal macros from photo and/or hint")
    p_meal.add_argument("--image", type=Path, default=None, help="Path to meal photo")
    p_meal.add_argument("--hint", default=None, help="Optional dish name hint")
    p_meal.add_argument(
        "--plate-cm", type=float, default=26.0, help="Reference plate diameter (cm)"
    )
    p_meal.add_argument("--scale", type=float, default=1.0, help="Portion scale multiplier")
    p_meal.add_argument("--meal-type", default="lunch", help="breakfast|lunch|dinner|snack")
    p_meal.add_argument("--log", action="store_true", help="Save estimate to meal log")
    p_meal.add_argument("--date", default=None, help="Override log date YYYY-MM-DD")

    p_lbl = sub.add_parser("scan-label", help="Extract Nutrition Facts from image or text")
    p_lbl.add_argument("--image", type=Path, default=None, help="Path to Nutrition Facts image")
    p_lbl.add_argument("--text", default=None, help="Raw label text instead of image")
    p_lbl.add_argument(
        "--ocr-engine",
        choices=("auto", "builtin", "tesseract"),
        default="auto",
        help="Offline OCR engine selection",
    )
    p_lbl.add_argument("--log", action="store_true", help="Log one serving to meal diary")
    p_lbl.add_argument(
        "--food-name", default="Scanned Nutrition Label", help="Label name when logging"
    )
    p_lbl.add_argument("--date", default=None, help="Override log date YYYY-MM-DD")

    p_log = sub.add_parser("log", help="Log a food from USDA/IFCT database into SQLite diary")
    p_log.add_argument("--food", required=True, help="Food name or fuzzy query")
    p_log.add_argument("--grams", type=float, default=None, help="Serving weight in grams")
    p_log.add_argument("--meal-type", default="lunch")
    p_log.add_argument("--date", default=None, help="ISO date YYYY-MM-DD")
    p_log.add_argument("--notes", default="")

    p_sum = sub.add_parser("summary", help="Show daily nutrient totals with uncertainty range")
    p_sum.add_argument("--date", default=None, help="ISO date YYYY-MM-DD")

    p_exp = sub.add_parser("export", help="Export meal diary to CSV or JSON")
    p_exp.add_argument("--format", choices=("csv", "json"), default="csv")
    p_exp.add_argument("--date", default=None, help="Filter ISO date YYYY-MM-DD")
    p_exp.add_argument("--output", type=Path, default=None, help="Write export to file path")

    p_srv = sub.add_parser("serve", help="Start local 127.0.0.1 web workbench")
    p_srv.add_argument("--port", type=int, default=8765)
    p_srv.add_argument("--no-open", action="store_true", help="Do not launch browser tab")
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    """CLI entrypoint."""
    parser = build_parser()
    args = parser.parse_args(list(argv) if argv is not None else None)
    db_path = (args.db or get_default_db_path()).resolve()

    if args.command == "serve":
        server = create_server(host="127.0.0.1", port=args.port, db_path=db_path)
        actual_port = int(server.server_address[1])
        url = f"http://127.0.0.1:{actual_port}/"
        print(f"NutriLens Offline server listening on {url}")
        print(f"Note: {DISCLAIMER_TEXT}")
        if not args.no_open:
            webbrowser.open(url)
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            pass
        finally:
            server.shutdown()
            server.server_close()
        return 0

    try:
        with FoodDatabase(db_path) as db:
            count = db.ensure_seeded()
            logger = MealLogger(db)

            if args.command == "init-db":
                payload = {"status": "ok", "db_path": str(db.db_path), "foods_count": count}
                if args.json:
                    print(json.dumps(payload, indent=2))
                else:
                    print(f"Initialized {db.db_path} with {count} USDA/IFCT foods.")
                return 0

            if args.command == "lookup":
                matches = db.search_foods(args.query, source=args.source, limit=args.limit)
                if args.json:
                    print(json.dumps({"matches": [m.to_dict() for m in matches]}, indent=2))
                elif not matches:
                    print(f"No matches for {args.query!r}.")
                else:
                    for m in matches:
                        n = m.item.nutrients_per_100g
                        print(
                            f"[{m.item.source}] {m.item.name} (score={m.score:.2f}, "
                            f"serving={m.item.serving_g:.0f}g) -> "
                            f"{n.calories_kcal:.0f} kcal | P {n.protein_g:.1f}g | "
                            f"C {n.carbs_g:.1f}g | F {n.fat_g:.1f}g per 100g"
                        )
                return 0

            if args.command == "analyze-meal":
                if args.image is None and not args.hint:
                    print("Error: provide --image and/or --hint", file=sys.stderr)
                    return 2
                est = estimate_meal(
                    db,
                    image_source=args.image,
                    dish_hint=args.hint,
                    plate_diameter_cm=args.plate_cm,
                    scale_factor=args.scale,
                    meal_type=args.meal_type,
                )
                logged_id: int | None = None
                if args.log:
                    kcal = est.nutrients["calories"]
                    logged_id = logger.log_meal(
                        food_name=est.matched_food.name,
                        source=est.matched_food.source,
                        grams=est.portion_grams.mid,
                        calories_mid=kcal.mid,
                        calories_low=kcal.low,
                        calories_high=kcal.high,
                        protein_g=est.nutrients["protein"].mid,
                        carbs_g=est.nutrients["carbs"].mid,
                        fiber_g=est.nutrients["fiber"].mid,
                        fat_g=est.nutrients["fat"].mid,
                        sodium_mg=est.nutrients["sodium"].mid,
                        potassium_mg=est.nutrients["potassium"].mid,
                        calcium_mg=est.nutrients["calcium"].mid,
                        iron_mg=est.nutrients["iron"].mid,
                        vitamin_c_mg=est.nutrients["vitamin_c"].mid,
                        meal_type=args.meal_type,
                        logged_date=args.date,
                        notes=f"confidence={est.confidence_label}",
                    )
                if args.json:
                    out = est.to_dict()
                    out["logged_id"] = logged_id
                    print(json.dumps(out, indent=2))
                else:
                    kc = est.nutrients["calories"]
                    print(f"Matched: {est.matched_food.name} ({est.matched_food.source})")
                    print(
                        f"Portion: {est.portion_grams.low:.0f}–{est.portion_grams.high:.0f} g "
                        f"(mid {est.portion_grams.mid:.0f} g)"
                    )
                    print(f"Calories: {kc.low:.0f}–{kc.high:.0f} kcal (mid {kc.mid:.0f} kcal)")
                    print(
                        f"Macros (mid): P {est.nutrients['protein'].mid:.1f}g | "
                        f"C {est.nutrients['carbs'].mid:.1f}g | F {est.nutrients['fat'].mid:.1f}g"
                    )
                    print(f"Disclaimer: {est.disclaimer}")
                return 0

            if args.command == "scan-label":
                if args.image is None and not args.text:
                    print("Error: provide --image or --text", file=sys.stderr)
                    return 2
                scan = scan_nutrition_label(
                    image_source=args.image,
                    raw_text=args.text,
                    ocr_engine=args.ocr_engine,
                )
                logged_id = None
                if args.log:
                    cal = scan.calories_kcal or scan.atwater_expected_kcal or 0.0
                    logged_id = logger.log_meal(
                        food_name=args.food_name,
                        source=f"LABEL-{scan.ocr_engine.upper()}",
                        grams=100.0,
                        calories_mid=cal,
                        calories_low=round(cal * 0.92, 1),
                        calories_high=round(cal * 1.08, 1),
                        protein_g=scan.protein_g or 0.0,
                        carbs_g=scan.total_carbs_g or 0.0,
                        fiber_g=scan.dietary_fiber_g or 0.0,
                        fat_g=scan.total_fat_g or 0.0,
                        sodium_mg=scan.sodium_mg or 0.0,
                        potassium_mg=scan.potassium_mg or 0.0,
                        calcium_mg=scan.calcium_mg or 0.0,
                        iron_mg=scan.iron_mg or 0.0,
                        logged_date=args.date,
                        notes=f"ocr={scan.ocr_engine}, conf={scan.confidence:.2f}",
                    )
                if args.json:
                    out = scan.to_dict()
                    out["logged_id"] = logged_id
                    print(json.dumps(out, indent=2))
                else:
                    print(f"Engine: {scan.ocr_engine} (confidence={scan.confidence:.2f})")
                    print(f"Calories: {scan.calories_kcal} kcal | Protein: {scan.protein_g}g")
                    print(f"Carbs: {scan.total_carbs_g}g | Fat: {scan.total_fat_g}g")
                    for w in scan.warnings:
                        print(f"Warning: {w}")
                    print(f"Disclaimer: {scan.disclaimer}")
                return 0

            if args.command == "log":
                matches = db.search_foods(args.food, limit=1, min_score=0.35)
                if not matches:
                    print(f"No matching food for {args.food!r}", file=sys.stderr)
                    return 2
                item = matches[0].item
                grams = args.grams if args.grams is not None else item.serving_g
                scaled = item.nutrients_per_100g.scaled(grams)
                entry_id = logger.log_meal(
                    food_name=item.name,
                    source=item.source,
                    grams=grams,
                    calories_mid=scaled.calories_kcal,
                    protein_g=scaled.protein_g,
                    carbs_g=scaled.carbs_g,
                    fiber_g=scaled.fiber_g,
                    fat_g=scaled.fat_g,
                    sodium_mg=scaled.sodium_mg,
                    potassium_mg=scaled.potassium_mg,
                    calcium_mg=scaled.calcium_mg,
                    iron_mg=scaled.iron_mg,
                    vitamin_c_mg=scaled.vitamin_c_mg,
                    meal_type=args.meal_type,
                    logged_date=args.date,
                    notes=args.notes,
                )
                if args.json:
                    print(json.dumps({"id": entry_id, "food": item.name, "grams": grams}, indent=2))
                else:
                    print(
                        f"Logged #{entry_id}: {item.name} "
                        f"({grams:.0f}g, {scaled.calories_kcal:.0f} kcal)"
                    )
                return 0

            if args.command == "summary":
                summary = logger.daily_summary(args.date)
                if args.json:
                    print(json.dumps(summary.to_dict(), indent=2))
                else:
                    print(
                        f"Daily Summary ({summary.date}): {summary.meal_count} meal(s), "
                        f"{summary.calories.low:.0f}–{summary.calories.high:.0f} kcal "
                        f"(mid {summary.calories.mid:.0f} kcal)"
                    )
                    print(
                        f"Macros: P {summary.protein_g:.1f}g | C {summary.carbs_g:.1f}g | "
                        f"Fiber {summary.fiber_g:.1f}g | F {summary.fat_g:.1f}g"
                    )
                return 0

            if args.command == "export":
                content = (
                    logger.export_csv(args.date)
                    if args.format == "csv"
                    else logger.export_json(args.date)
                )
                if args.output:
                    args.output.write_text(content, encoding="utf-8")
                    print(f"Exported {args.format.upper()} to {args.output}")
                else:
                    print(content, end="")
                return 0

    except (ImageValidationError, ValueError, RuntimeError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
