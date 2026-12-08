# NutriLens Offline


[![Cross-OS CI](https://github.com/arsh1501a-cpu/nutrilens-offline/actions/workflows/ci.yml/badge.svg)](https://github.com/arsh1501a-cpu/nutrilens-offline/actions/workflows/ci.yml) [![Open in GitHub Codespaces](https://github.com/codespaces/badge.svg)](https://codespaces.new/arsh1501a-cpu/nutrilens-offline)

**NutriLens Offline** is a 100% local, CPU-only photo meal analyzer, nutrition-label OCR extractor, and embedded USDA / IFCT SQLite food composition workbench. It runs completely offline with zero cloud uploads, zero GPU dependencies, and explicit calorie/macronutrient uncertainty ranges.

## Features

- **Meal Photo Heuristic Analyzer (CPU-Only):** Resizes and inspects meal photos locally using Pillow (`<= 640px` bounded buffer), extracts botanical/food pigment coverage clusters (chlorophyll greens, carotenoid orange, crimson spiced, toasted grains, pale dairy/rice, roasted proteins), and estimates portion mass and macro/micronutrients with explicit **Low / Mid / High** uncertainty bands.
- **Nutrition Label OCR Extractor:** Preprocesses Nutrition Facts images (adaptive Otsu binarization, horizontal divider stripping, connected-component line & glyph segmentation) with a built-in pure-Python + Pillow glyph OCR engine (`builtin`) plus optional `tesseract` CLI integration when available, and validates extracted macros with an advisory Atwater calorie sanity check.
- **Embedded USDA / IFCT SQLite Database:** Ships a curated local food composition database combining USDA SR Legacy and IFCT Indian & global staples with indexed alias lookup and fuzzy dish matching.
- **Offline Meal Log & Daily Export:** Persists daily meal logs in local SQLite (`~/.nutrilens_offline/nutrilens.db` or `--db`), aggregates daily totals with uncertainty bands, and exports safe CSV (formula-injection protected) and JSON summaries.
- **Botanical Editorial Web UI:** Local `127.0.0.1` responsive desktop and mobile workbench with 4 interactive tabs (`Photo Analyzer`, `Label OCR`, `Food Lookup`, `Meal Log & Export`) and zero external CDN requests.

## Quickstart

### Install

```bash
pip install -r requirements.txt
pip install -e .
```

### CLI Examples

```bash
# Initialize embedded USDA/IFCT SQLite database
nutrilens init-db

# Fuzzy lookup in the local food database
nutrilens lookup "dal tadka"

# Analyze a meal photo locally with plate-diameter calibration
nutrilens analyze-meal --image meal.jpg --hint "salmon quinoa bowl" --plate-cm 26 --scale 1.0

# Extract Nutrition Facts from a label image (or raw OCR text)
nutrilens scan-label --image label.png --ocr-engine auto

# Log a meal, view daily summary, and export CSV/JSON
nutrilens log --food "Masala Dosa" --grams 180 --meal-type breakfast
nutrilens summary --date 2026-12-08
nutrilens export --format csv --date 2026-12-08 --output daily.csv

# Launch the local web workbench on 127.0.0.1
nutrilens serve --port 8765
```

## Limitations & No-Warranty Disclaimer

`nutrilens-offline` is an AI-assisted offline estimation utility and **can make mistakes**.

- **Visual & Portion Uncertainty:** CPU color/coverage heuristics and plate-diameter scaling cannot directly detect hidden cooking oils, butter, sauces, added sugars, or exact ingredient density; always verify estimates against known serving weights.
- **OCR Limitations:** Built-in glyph OCR works best on crisp, straight, high-contrast Nutrition Facts images; blurry, curved, or low-light photos can produce misread digits—review extracted numbers carefully before logging.
- **Not Medical Advice:** Food composition values from embedded USDA/IFCT reference entries are general averages and are NOT a substitute for clinical dietetics, allergy verification, or medical advice. Always back up important records before relying on outputs.

THIS SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED. See [LICENSE](LICENSE) for full MIT terms.

---

## Try It Safely in 15 Seconds (Cloud Sandbox & Honest Feedback)

- **Free Browser Sandbox:** Click [**Open in GitHub Codespaces**](https://codespaces.new/arsh1501a-cpu/nutrilens-offline) to spin up a clean container with dependencies pre-installed (uses free monthly GitHub quota, zero local changes).
- **Read-Only / Isolated Local Check:**
```bash
git clone https://github.com/arsh1501a-cpu/nutrilens-offline.git && cd nutrilens-offline
pip install -r requirements.txt && pip install -e .
python -m pytest -q tests
nutrilens init-db && nutrilens lookup "dal tadka"
```
- **Leave Independent Feedback:** Submit a [**Tester Review**](https://github.com/arsh1501a-cpu/nutrilens-offline/issues/new?template=tester-review.yml) or join [**GitHub Discussions**](https://github.com/arsh1501a-cpu/nutrilens-offline/discussions).
