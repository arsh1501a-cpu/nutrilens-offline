"""TDD tests for dual offline Nutrition Label OCR and structured parser."""

from __future__ import annotations

import io
from unittest import mock

from PIL import Image, ImageDraw, ImageFont

from nutrilens_offline.label_ocr import parse_nutrition_text, scan_nutrition_label


def _render_synthetic_label_png() -> bytes:
    img = Image.new("RGB", (760, 980), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    font_lg = ImageFont.load_default(size=34)
    font_md = ImageFont.load_default(size=24)

    draw.rectangle((20, 20, 740, 960), outline=(0, 0, 0), width=4)
    lines = [
        ("Nutrition Facts", 48, 42, font_lg),
        ("Serving size 1 cup (228g)", 48, 106, font_md),
        ("Calories 250", 48, 168, font_lg),
        ("Total Fat 8g", 48, 244, font_md),
        ("Saturated Fat 3g", 48, 294, font_md),
        ("Cholesterol 30mg", 48, 344, font_md),
        ("Sodium 470mg", 48, 394, font_md),
        ("Total Carbohydrate 31g", 48, 444, font_md),
        ("Dietary Fiber 5g", 48, 494, font_md),
        ("Total Sugars 6g", 48, 544, font_md),
        ("Protein 12g", 48, 594, font_md),
        ("Calcium 260mg", 48, 668, font_md),
        ("Iron 4mg", 48, 718, font_md),
        ("Potassium 420mg", 48, 768, font_md),
    ]
    draw.line((36, 150, 724, 150), fill=(0, 0, 0), width=10)
    draw.line((36, 224, 724, 224), fill=(0, 0, 0), width=6)
    draw.line((36, 646, 724, 646), fill=(0, 0, 0), width=8)
    for text, x, y, fnt in lines:
        draw.text((x, y), text, fill=(0, 0, 0), font=fnt)

    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_parse_nutrition_text_extracts_fields_and_atwater_advisory() -> None:
    sample = """
    Nutrition Facts
    Servings Per Container 4
    Serving size 2/3 cup (55g)
    Calories 230
    Total Fat 8g
    Saturated Fat 1g
    Trans Fat 0g
    Cholesterol 0mg
    Sodium 160mg
    Total Carbohydrate 37g
    Dietary Fiber 4g
    Total Sugars 12g
    Includes 10g Added Sugars
    Protein 3g
    Vitamin D 2mcg
    Calcium 260mg
    Iron 8mg
    Potassium 240mg
    """
    parsed = parse_nutrition_text(sample, ocr_engine="text", confidence=1.0)
    assert parsed.calories_kcal == 230.0
    assert parsed.total_fat_g == 8.0
    assert parsed.saturated_fat_g == 1.0
    assert parsed.sodium_mg == 160.0
    assert parsed.total_carbs_g == 37.0
    assert parsed.dietary_fiber_g == 4.0
    assert parsed.total_sugars_g == 12.0
    assert parsed.added_sugars_g == 10.0
    assert parsed.protein_g == 3.0
    assert parsed.calcium_mg == 260.0
    assert parsed.potassium_mg == 240.0
    assert parsed.atwater_expected_kcal is not None
    assert "can make mistakes" in parsed.disclaimer.lower()


def test_parse_nutrition_text_flags_large_atwater_mismatch_without_overwriting() -> None:
    sample = """
    Calories 50
    Total Fat 20g
    Total Carbohydrate 30g
    Protein 15g
    """
    parsed = parse_nutrition_text(sample, ocr_engine="text", confidence=0.9)
    assert parsed.calories_kcal == 50.0  # never overwrite label value
    assert any("atwater" in w.lower() for w in parsed.warnings)


def test_builtin_ocr_reads_rendered_label_png_offline() -> None:
    png_bytes = _render_synthetic_label_png()
    res = scan_nutrition_label(image_source=png_bytes, ocr_engine="builtin")
    assert res.ocr_engine == "builtin"
    assert res.confidence > 0.35
    assert res.calories_kcal == 250.0
    assert res.protein_g == 12.0
    assert res.sodium_mg == 470.0
    assert res.total_fat_g == 8.0
    assert res.total_carbs_g == 31.0


def test_optional_tesseract_adapter_uses_safe_subprocess_and_falls_back() -> None:
    png_bytes = _render_synthetic_label_png()
    fake_proc = mock.Mock(
        returncode=0,
        stdout="Calories 250\nProtein 12g\nSodium 470mg\n",
        stderr="",
    )
    with (
        mock.patch("nutrilens_offline.label_ocr.shutil.which", return_value="/usr/bin/tesseract"),
        mock.patch(
            "nutrilens_offline.label_ocr.subprocess.run", return_value=fake_proc
        ) as run_mock,
    ):
        res = scan_nutrition_label(image_source=png_bytes, ocr_engine="tesseract")
        assert res.ocr_engine == "tesseract"
        assert res.calories_kcal == 250.0
        assert res.protein_g == 12.0
        assert run_mock.call_args.kwargs.get("shell") is False

    # Missing tesseract cleanly falls back to builtin in auto mode
    with mock.patch("nutrilens_offline.label_ocr.shutil.which", return_value=None):
        fallback = scan_nutrition_label(image_source=png_bytes, ocr_engine="auto")
        assert fallback.ocr_engine == "builtin"
        assert fallback.calories_kcal == 250.0
