"""TDD tests for CPU image bounds, decompression safety, and meal color heuristics."""

from __future__ import annotations

import io
from pathlib import Path

import pytest
from PIL import Image, ImageDraw

from nutrilens_offline.image_preprocess import (
    LABEL_MAX_DIM,
    MEAL_MAX_DIM,
    ImageValidationError,
    analyze_meal_image,
    load_safe_image,
    preprocess_label_image,
)


def _make_meal_png_bytes(*, green_plate: bool = True) -> bytes:
    img = Image.new("RGB", (800, 600), (242, 240, 234))
    draw = ImageDraw.Draw(img)
    # Plate circle in center
    draw.ellipse((160, 70, 640, 530), fill=(250, 249, 245), outline=(210, 210, 205), width=4)
    if green_plate:
        draw.ellipse((210, 120, 420, 340), fill=(52, 138, 72))  # chlorophyll greens
        draw.ellipse((390, 180, 560, 360), fill=(214, 146, 74))  # golden/salmon
        draw.ellipse((260, 320, 480, 470), fill=(235, 224, 198))  # pale grain/quinoa
    else:
        draw.ellipse((220, 140, 570, 460), fill=(196, 84, 34))  # spiced crimson curry
        draw.ellipse((240, 320, 440, 460), fill=(244, 241, 232))  # white rice
    buf = io.BytesIO()
    img.save(buf, format="PNG")
    return buf.getvalue()


def test_load_safe_image_caps_dimensions_and_rejects_corrupt() -> None:
    raw = _make_meal_png_bytes()
    img = load_safe_image(raw, max_dim=MEAL_MAX_DIM, mode="RGB")
    try:
        assert max(img.size) <= MEAL_MAX_DIM
        assert img.mode == "RGB"
    finally:
        img.close()

    with pytest.raises(ImageValidationError):
        load_safe_image(b"not-a-valid-image", max_dim=MEAL_MAX_DIM, mode="RGB")


def test_load_safe_image_rejects_oversized_payload_or_pixels() -> None:
    with pytest.raises(ImageValidationError):
        load_safe_image(b"\x89PNG" + b"0" * (9 * 1024 * 1024), max_dim=MEAL_MAX_DIM, mode="RGB")

    # 5000 x 4000 = 20,000,000 pixels > 16,000,000 pixel guard
    big_img = Image.new("L", (5000, 4000), 255)
    buf = io.BytesIO()
    big_img.save(buf, format="PNG")
    big_img.close()
    with pytest.raises(ImageValidationError):
        load_safe_image(buf.getvalue(), max_dim=LABEL_MAX_DIM, mode="L")


def test_analyze_meal_image_extracts_pigments_and_portion_bounds(tmp_path: Path) -> None:
    meal_path = tmp_path / "salad_bowl.png"
    meal_path.write_bytes(_make_meal_png_bytes(green_plate=True))
    analysis = analyze_meal_image(meal_path)

    assert analysis.width <= MEAL_MAX_DIM
    assert analysis.height <= MEAL_MAX_DIM
    assert 0.1 <= analysis.coverage_ratio <= 1.0
    low_g = analysis.suggested_grams.low
    mid_g = analysis.suggested_grams.mid
    high_g = analysis.suggested_grams.high
    assert low_g < mid_g < high_g
    pigment_names = {c.name for c in analysis.pigment_clusters}
    assert "Chlorophyll Green" in pigment_names


def test_preprocess_label_image_keeps_high_res_and_segments_rows() -> None:
    img = Image.new("RGB", (900, 1100), (255, 255, 255))
    draw = ImageDraw.Draw(img)
    draw.rectangle((40, 80, 860, 96), fill=(0, 0, 0))  # thick divider rule
    draw.rectangle((60, 140, 420, 175), fill=(15, 15, 15))
    draw.rectangle((60, 220, 500, 255), fill=(20, 20, 20))
    buf = io.BytesIO()
    img.save(buf, format="PNG")

    binary, rows, notes = preprocess_label_image(buf.getvalue())
    try:
        assert binary.mode == "L"
        assert max(binary.size) <= LABEL_MAX_DIM
        assert len(rows) >= 2
        assert notes
    finally:
        binary.close()
