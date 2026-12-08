"""CPU-only bounded image preprocessing, meal pigment heuristics, and label binarization."""

from __future__ import annotations

import io
import warnings
from pathlib import Path
from typing import Final

from PIL import Image, ImageOps

from nutrilens_offline.models import MealPhotoAnalysis, PigmentCluster, UncertaintyInterval

MAX_IMAGE_BYTES: Final[int] = 8 * 1024 * 1024
MAX_IMAGE_PIXELS: Final[int] = 16_000_000
MEAL_MAX_DIM: Final[int] = 640
LABEL_MAX_DIM: Final[int] = 1400
ALLOWED_FORMATS: Final[frozenset[str]] = frozenset({"PNG", "JPEG", "WEBP", "BMP"})


class ImageValidationError(ValueError):
    """Raised when an image exceeds size/pixel limits or is corrupt/unsupported."""


def _read_image_bytes(source: Path | bytes) -> bytes:
    if isinstance(source, (bytes, bytearray)):
        raw = bytes(source)
    elif isinstance(source, Path):
        if not source.is_file():
            raise ImageValidationError(f"Image file not found: {source}")
        size = source.stat().st_size
        if size > MAX_IMAGE_BYTES:
            raise ImageValidationError(
                f"Image exceeds maximum byte limit ({size} > {MAX_IMAGE_BYTES} bytes)"
            )
        raw = source.read_bytes()
    else:
        raise ImageValidationError("Image source must be a Path or bytes")

    if not raw:
        raise ImageValidationError("Image payload is empty")
    if len(raw) > MAX_IMAGE_BYTES:
        raise ImageValidationError(
            f"Image exceeds maximum byte limit ({len(raw)} > {MAX_IMAGE_BYTES} bytes)"
        )
    return raw


def load_safe_image(
    source: Path | bytes,
    *,
    max_dim: int = MEAL_MAX_DIM,
    mode: str = "RGB",
) -> Image.Image:
    """Safely decode, verify, bound-check, and downscale an image within CPU/RAM limits."""
    raw = _read_image_bytes(source)
    prev_max_pixels = Image.MAX_IMAGE_PIXELS
    Image.MAX_IMAGE_PIXELS = MAX_IMAGE_PIXELS
    try:
        try:
            with warnings.catch_warnings():
                warnings.simplefilter("error", Image.DecompressionBombWarning)
                with Image.open(io.BytesIO(raw)) as probe:
                    fmt = (probe.format or "").upper()
                    if fmt not in ALLOWED_FORMATS:
                        raise ImageValidationError(
                            f"Unsupported image format {fmt!r}; allowed: {sorted(ALLOWED_FORMATS)}"
                        )
                    w, h = probe.size
                    if w <= 0 or h <= 0 or (w * h) > MAX_IMAGE_PIXELS:
                        raise ImageValidationError(
                            f"Image dimensions {w}x{h} exceed pixel limit {MAX_IMAGE_PIXELS}"
                        )
                    probe.verify()
        except ImageValidationError:
            raise
        except Exception as exc:
            raise ImageValidationError(f"Invalid or corrupt image payload: {exc}") from exc

        img: Image.Image = Image.open(io.BytesIO(raw))
        try:
            transposed = ImageOps.exif_transpose(img)
            if transposed is not img:
                img.close()
                img = transposed
            if max(img.size) > max_dim:
                img.thumbnail((max_dim, max_dim), Image.Resampling.LANCZOS)
            if img.mode != mode:
                converted = img.convert(mode)
                img.close()
                img = converted
            return img
        except Exception:
            img.close()
            raise
    finally:
        Image.MAX_IMAGE_PIXELS = prev_max_pixels


def _classify_pixel_pigment(r: int, g: int, b: int) -> str | None:
    max_c = max(r, g, b)
    min_c = min(r, g, b)
    sat = (max_c - min_c) / max(max_c, 1)

    # Neutral bright plate/table background is excluded when very bright & low saturation.
    if max_c >= 244 and sat < 0.06:
        return None
    if max_c <= 42 and sat < 0.15:
        return "Roasted Protein"

    if g > r + 14 and g > b + 14 and sat >= 0.18:
        return "Chlorophyll Green"
    if r >= 150 and g < 115 and b < 95 and sat >= 0.30:
        return "Crimson Spiced"
    if r >= 155 and g >= 95 and b < 115 and sat >= 0.24:
        return "Carotenoid Orange"
    if r >= 205 and g >= 195 and b >= 165 and sat < 0.22:
        return "Pale Dairy / Rice"
    if 120 <= r <= 235 and 95 <= g <= 215 and 60 <= b <= 185 and sat >= 0.12:
        return "Toasted Grain"
    return "Roasted Protein" if max_c < 145 else "Pale Dairy / Rice"


_PIGMENT_HEX: Final[dict[str, str]] = {
    "Chlorophyll Green": "#2A6B46",
    "Carotenoid Orange": "#D97706",
    "Crimson Spiced": "#B94A2C",
    "Toasted Grain": "#B58D54",
    "Pale Dairy / Rice": "#D7D2C3",
    "Roasted Protein": "#5E4335",
}


def analyze_meal_image(source: Path | bytes) -> MealPhotoAnalysis:
    """Estimate plate food coverage, visual pigment clusters, and rough portion mass."""
    img = load_safe_image(source, max_dim=MEAL_MAX_DIM, mode="RGB")
    try:
        # Downsample analysis copy to <=160px on long edge so pixel clustering runs in <15 ms.
        work = img.copy()
        work.thumbnail((160, 160), Image.Resampling.BILINEAR)
        w, h = work.size
        pixels = work.tobytes()
        work.close()

        cx, cy = w / 2.0, h / 2.0
        max_r = min(w, h) * 0.44
        max_r_sq = max_r * max_r

        counts: dict[str, int] = {}
        food_pixels = 0
        plate_pixels = 0

        for y in range(h):
            dy = y - cy
            dy_sq = dy * dy
            row_off = y * w * 3
            for x in range(w):
                dx = x - cx
                if (dx * dx + dy_sq) > max_r_sq:
                    continue
                plate_pixels += 1
                idx = row_off + x * 3
                r, g, b = pixels[idx], pixels[idx + 1], pixels[idx + 2]
                pigment = _classify_pixel_pigment(r, g, b)
                if pigment is not None:
                    food_pixels += 1
                    counts[pigment] = counts.get(pigment, 0) + 1

        coverage = food_pixels / max(plate_pixels, 1)
        clusters = [
            PigmentCluster(
                name=name,
                ratio=cnt / max(food_pixels, 1),
                hex_color=_PIGMENT_HEX.get(name, "#767C78"),
            )
            for name, cnt in sorted(counts.items(), key=lambda kv: (-kv[1], kv[0]))
            if cnt / max(food_pixels, 1) >= 0.04
        ]

        green_r = counts.get("Chlorophyll Green", 0) / max(food_pixels, 1)
        crimson_r = counts.get("Crimson Spiced", 0) / max(food_pixels, 1)
        grain_r = (
            counts.get("Toasted Grain", 0) + counts.get("Pale Dairy / Rice", 0)
        ) / max(food_pixels, 1)

        if green_r >= 0.28 and grain_r < 0.35:
            inferred_cat = "salad_bowl"
            density_class = "light-leafy"
            base_mid = 290.0
        elif crimson_r >= 0.25:
            inferred_cat = "curry_rice"
            density_class = "dense-sauce-grain"
            base_mid = 360.0
        elif green_r >= 0.14 and grain_r >= 0.20:
            inferred_cat = "grain_protein_bowl"
            density_class = "balanced-bowl"
            base_mid = 390.0
        elif grain_r >= 0.55:
            inferred_cat = "flatbread_plate"
            density_class = "grain-dense"
            base_mid = 260.0
        else:
            inferred_cat = "grain_protein_bowl"
            density_class = "mixed-plate"
            base_mid = 340.0

        # Scale baseline grams smoothly by visual plate coverage centered around 0.55.
        coverage_scale = max(0.45, min(1.45, 0.55 + coverage * 0.85))
        mid_g = round(base_mid * coverage_scale, 1)
        low_g = round(mid_g * 0.82, 1)
        high_g = round(mid_g * 1.22, 1)

        warnings: list[str] = []
        if coverage < 0.15:
            warnings.append(
                "Low detected plate coverage; ensure dish is centered or enter a dish hint."
            )
        if not clusters:
            warnings.append("Uniform low-contrast lighting reduced visual pigment confidence.")

        return MealPhotoAnalysis(
            width=img.width,
            height=img.height,
            coverage_ratio=coverage,
            density_class=density_class,
            pigment_clusters=clusters[:5],
            inferred_category=inferred_cat,
            suggested_grams=UncertaintyInterval(low=low_g, mid=mid_g, high=high_g, unit="g"),
            warnings=warnings,
        )
    finally:
        img.close()


def _otsu_threshold(hist: list[int]) -> int:
    total = sum(hist[:256])
    if total <= 0:
        return 128
    sum_total = sum(i * hist[i] for i in range(256))
    sum_bg = 0.0
    weight_bg = 0
    best_var = -1.0
    best_thresh = 128
    for t in range(256):
        weight_bg += hist[t]
        if weight_bg == 0:
            continue
        weight_fg = total - weight_bg
        if weight_fg == 0:
            break
        sum_bg += t * hist[t]
        mean_bg = sum_bg / weight_bg
        mean_fg = (sum_total - sum_bg) / weight_fg
        between = weight_bg * weight_fg * (mean_bg - mean_fg) ** 2
        if between > best_var:
            best_var = between
            best_thresh = t
    return best_thresh


def preprocess_label_image(
    source: Path | bytes,
) -> tuple[Image.Image, list[tuple[int, int, int, int]], list[str]]:
    """Preprocess Nutrition Facts image into clean binary buffer and text row bounds."""
    gray = load_safe_image(source, max_dim=LABEL_MAX_DIM, mode="L")
    notes: list[str] = []
    try:
        stretched = ImageOps.autocontrast(gray, cutoff=1)
        w, h = stretched.size
        hist = stretched.histogram()
        thresh = _otsu_threshold(hist)
        buf = bytearray(stretched.tobytes())
        stretched.close()

        # Check perimeter pixels to detect inverted light-on-dark labels.
        border_vals = [buf[x] for x in range(w)] + [buf[(h - 1) * w + x] for x in range(w)]
        avg_border = sum(border_vals) / max(len(border_vals), 1)
        inverted = avg_border < thresh
        if inverted:
            notes.append("Detected light-on-dark label; inverted polarity for OCR.")

        for i, val in enumerate(buf):
            is_ink = val > thresh if inverted else val <= thresh
            buf[i] = 0 if is_ink else 255

        # Strip thin horizontal divider rules (<=18px thick) and vertical outer box frames.
        min_h_rule = max(24, int(w * 0.58))
        min_v_rule = max(24, int(h * 0.50))

        col_counts = [0] * w
        rule_rows: list[int] = []
        for y in range(h):
            off = y * w
            row_ink = 0
            for x in range(w):
                if buf[off + x] == 0:
                    row_ink += 1
                    col_counts[x] += 1
            if row_ink >= min_h_rule:
                rule_rows.append(y)

        # Group contiguous rule-candidate rows; clear only thin divider runs (<=18px tall).
        idx_r = 0
        while idx_r < len(rule_rows):
            start_r = rule_rows[idx_r]
            end_r = start_r
            while idx_r + 1 < len(rule_rows) and rule_rows[idx_r + 1] == end_r + 1:
                idx_r += 1
                end_r = rule_rows[idx_r]
            if (end_r - start_r + 1) <= 18:
                for ry in range(start_r, end_r + 1):
                    off = ry * w
                    for x in range(w):
                        buf[off + x] = 255
            idx_r += 1

        for x in range(w):
            if col_counts[x] >= min_v_rule:
                for y in range(h):
                    buf[y * w + x] = 255

        # Segment horizontal text line bands.
        row_has_ink: list[bool] = []
        min_row_ink = max(2, int(w * 0.003))
        for y in range(h):
            off = y * w
            cnt = 0
            for x in range(w):
                if buf[off + x] == 0:
                    cnt += 1
            row_has_ink.append(cnt >= min_row_ink)

        raw_bands: list[tuple[int, int]] = []
        y = 0
        while y < h:
            if not row_has_ink[y]:
                y += 1
                continue
            y0 = y
            gap = 0
            while y < h:
                if row_has_ink[y]:
                    gap = 0
                else:
                    gap += 1
                    if gap > 2:
                        break
                y += 1
            y1 = max(y0 + 1, y - gap)
            if (y1 - y0) >= 6:
                raw_bands.append((y0, y1))

        row_boxes: list[tuple[int, int, int, int]] = []
        for y0, y1 in raw_bands:
            x0, x1 = w, 0
            for yy in range(y0, y1):
                off = yy * w
                for xx in range(w):
                    if buf[off + xx] == 0:
                        if xx < x0:
                            x0 = xx
                        if xx + 1 > x1:
                            x1 = xx + 1
            if x1 > x0:
                row_boxes.append((y0, y1, x0, x1))

        binary_img = Image.frombytes("L", (w, h), bytes(buf))
        notes.append(
            f"Otsu threshold={thresh}; segmented {len(row_boxes)} text row(s) at {w}x{h}."
        )
        return binary_img, row_boxes, notes
    finally:
        gray.close()
