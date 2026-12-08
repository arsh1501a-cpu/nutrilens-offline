"""Dual offline Nutrition Facts OCR (built-in Pillow bitmask OCR + optional Tesseract)."""

from __future__ import annotations

import functools
import re
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Final

from PIL import Image, ImageDraw, ImageFont

from nutrilens_offline import DISCLAIMER_TEXT
from nutrilens_offline.image_preprocess import preprocess_label_image
from nutrilens_offline.models import LabelScanResult

_GLYPH_W: Final[int] = 14
_GLYPH_H: Final[int] = 20
_ALPHABET: Final[str] = (
    "0123456789ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz.%:/()-"
)

_OCR_DIGIT_FIX: Final[dict[str, str]] = {
    "O": "0",
    "o": "0",
    "D": "0",
    "Q": "0",
    "I": "1",
    "l": "1",
    "|": "1",
    "Z": "2",
    "S": "5",
    "s": "5",
    "B": "8",
}


@dataclass(frozen=True)
class _GlyphTemplate:
    char: str
    bits: int
    dilated_bits: int
    aspect: float
    ink_count: int
    is_tall: bool
    has_descender: bool


def _pack_bitmap(img_l: Image.Image) -> tuple[int, int]:
    """Pack a _GLYPH_W x _GLYPH_H grayscale image (ink<128) into a Python bitmask."""
    raw = img_l.tobytes()
    bits = 0
    cnt = 0
    for idx, val in enumerate(raw):
        if val < 128:
            bits |= 1 << idx
            cnt += 1
    return bits, cnt


def _dilate_bits(bits: int) -> int:
    """1-pixel cross dilation on _GLYPH_W x _GLYPH_H bitmask for fast shift tolerance."""
    out = bits
    row_mask = (1 << _GLYPH_W) - 1
    for y in range(_GLYPH_H):
        shift = y * _GLYPH_W
        row = (bits >> shift) & row_mask
        horiz = ((row << 1) | (row >> 1)) & row_mask
        out |= horiz << shift
    out |= bits << _GLYPH_W
    out |= bits >> _GLYPH_W
    full_mask = (1 << (_GLYPH_W * _GLYPH_H)) - 1
    return out & full_mask


def _normalize_glyph_crop(crop_l: Image.Image) -> tuple[int, int, float]:
    """Fit ink bounding box into fixed _GLYPH_W x _GLYPH_H canvas preserving aspect."""
    w, h = crop_l.size
    aspect = w / max(h, 1)
    scale = min((_GLYPH_W - 2) / max(w, 1), (_GLYPH_H - 2) / max(h, 1))
    nw = max(1, min(_GLYPH_W, round(w * scale)))
    nh = max(1, min(_GLYPH_H, round(h * scale)))
    resized = crop_l.resize((nw, nh), Image.Resampling.BILINEAR)
    canvas = Image.new("L", (_GLYPH_W, _GLYPH_H), 255)
    ox = (_GLYPH_W - nw) // 2
    oy = (_GLYPH_H - nh) // 2
    canvas.paste(resized, (ox, oy))
    bits, cnt = _pack_bitmap(canvas)
    resized.close()
    canvas.close()
    return bits, cnt, aspect


@functools.lru_cache(maxsize=1)
def _build_templates() -> tuple[_GlyphTemplate, ...]:
    templates: list[_GlyphTemplate] = []
    for font_size in (18, 24, 34):
        font = ImageFont.load_default(size=font_size)
        # Measure reference capital height for tall vs short glyph tagging.
        h_box = font.getbbox("H")
        cap_h = max(1, int(h_box[3] - h_box[1]))
        h_bottom = int(h_box[3])
        for ch in _ALPHABET:
            canvas = Image.new("L", (font_size * 2, font_size * 2), 255)
            draw = ImageDraw.Draw(canvas)
            draw.text((4, 4), ch, fill=0, font=font)
            inv = canvas.point(lambda p: 255 - p)
            bbox = inv.getbbox()
            inv.close()
            if not bbox:
                canvas.close()
                continue
            crop = canvas.crop(bbox)
            canvas.close()
            bits, cnt, aspect = _normalize_glyph_crop(crop)
            ch_h = bbox[3] - bbox[1]
            has_desc = (bbox[3] > h_bottom + max(1, font_size // 12)) and ch in "gjpqy"
            crop.close()
            if cnt == 0:
                continue
            templates.append(
                _GlyphTemplate(
                    char=ch,
                    bits=bits,
                    dilated_bits=_dilate_bits(bits),
                    aspect=aspect,
                    ink_count=cnt,
                    is_tall=(ch_h >= 0.72 * cap_h),
                    has_descender=has_desc,
                )
            )
    return tuple(templates)


def _segment_row_glyphs(
    binary_buf: bytes,
    img_w: int,
    y0: int,
    y1: int,
    x0: int,
    x1: int,
) -> list[tuple[int, int, int, int]]:
    """Extract ordered glyph boxes inside a segmented row, splitting touching characters."""
    row_h = max(1, y1 - y0)
    col_counts: list[int] = []
    for x in range(x0, x1):
        cnt = 0
        for y in range(y0, y1):
            if binary_buf[y * img_w + x] == 0:
                cnt += 1
        col_counts.append(cnt)

    raw_spans: list[tuple[int, int]] = []
    i = 0
    span_len = len(col_counts)
    while i < span_len:
        if col_counts[i] == 0:
            i += 1
            continue
        start = i
        while i < span_len and col_counts[i] > 0:
            i += 1
        raw_spans.append((start, i))

    split_spans: list[tuple[int, int]] = []
    max_single_w = max(8, int(row_h * 1.15))
    valley_thresh = max(1, int(row_h * 0.22))

    queue = list(raw_spans)
    while queue:
        s0, s1 = queue.pop(0)
        sw = s1 - s0
        if sw > max_single_w and sw >= 10:
            margin = max(3, sw // 5)
            best_pos = -1
            best_val = row_h + 1
            for k in range(s0 + margin, s1 - margin):
                if col_counts[k] < best_val:
                    best_val = col_counts[k]
                    best_pos = k
            if best_pos > s0 and best_val <= valley_thresh:
                queue.insert(0, (best_pos + 1, s1))
                queue.insert(0, (s0, best_pos))
                continue
        split_spans.append((x0 + s0, x0 + s1))

    boxes: list[tuple[int, int, int, int]] = []
    for gx0, gx1 in split_spans:
        gy0, gy1 = y1, y0
        ink = 0
        for yy in range(y0, y1):
            off = yy * img_w
            for xx in range(gx0, gx1):
                if binary_buf[off + xx] == 0:
                    ink += 1
                    if yy < gy0:
                        gy0 = yy
                    if yy + 1 > gy1:
                        gy1 = yy + 1
        if ink >= 4 and gy1 > gy0 and gx1 > gx0:
            boxes.append((gx0, gy0, gx1, gy1))
    return boxes


def _match_glyph(
    binary_img: Image.Image,
    box: tuple[int, int, int, int],
    row_h: int,
    row_y0: int,
    row_y1: int,
) -> tuple[str, float]:
    gx0, gy0, gx1, gy1 = box
    gw = gx1 - gx0
    gh = gy1 - gy0
    if gh <= max(3, int(row_h * 0.24)) and gw <= max(4, int(row_h * 0.28)):
        return ".", 0.72

    crop = binary_img.crop((gx0, gy0, gx1, gy1))
    bits, cnt, aspect = _normalize_glyph_crop(crop)
    crop.close()
    if cnt == 0:
        return " ", 0.0

    dilated_g = _dilate_bits(bits)
    is_tall = gh >= 0.66 * max(row_h, 1)
    top_offset_ratio = (gy0 - row_y0) / max(row_h, 1)
    bot_offset_ratio = (row_y1 - gy1) / max(row_h, 1)
    looks_descender = top_offset_ratio >= 0.14 and bot_offset_ratio <= 0.12
    templates = _build_templates()

    best_char = "?"
    best_score = -1.0
    for tmpl in templates:
        if abs(aspect - tmpl.aspect) > 0.75:
            continue
        exact_inter = (bits & tmpl.bits).bit_count()
        exact_union = (bits | tmpl.bits).bit_count()
        iou = exact_inter / max(exact_union, 1)

        soft_hit = (
            (bits & tmpl.dilated_bits).bit_count() + (tmpl.bits & dilated_g).bit_count()
        ) / max(cnt + tmpl.ink_count, 1)

        score = 0.45 * iou + 0.55 * soft_hit
        score -= 0.14 * min(1.0, abs(aspect - tmpl.aspect))
        if tmpl.is_tall == is_tall:
            score += 0.04
        if tmpl.has_descender == looks_descender:
            score += 0.08
        if tmpl.char in ".-:" and is_tall:
            score -= 0.18
        if tmpl.char == "." and gy1 < row_y1 - 0.18 * row_h:
            score -= 0.05
        if score > best_score:
            best_score = score
            best_char = tmpl.char

    return best_char, max(0.0, min(1.0, best_score))


def _repair_ocr_line(line: str) -> str:
    """Apply Nutrition Facts domain lexical repair for common glyph confusions."""
    fixed = re.sub(r"\s+", " ", line).strip()
    if not fixed:
        return ""

    # Collapse narrow OCR spaces split inside multi-digit numbers (e.g., "1 2g" -> "12g").
    fixed = re.sub(r"(?<=\d)\s+(?=\d)", "", fixed)

    def _fix_num_token(match: re.Match[str]) -> str:
        prefix = match.group(1)
        num_raw = match.group(2)
        unit = match.group(3)
        repaired_num = "".join(_OCR_DIGIT_FIX.get(ch, ch) for ch in num_raw)
        repaired_unit = unit.lower().replace("9", "g").replace("q", "g")
        return f"{prefix}{repaired_num}{repaired_unit}"

    fixed = re.sub(
        r"(^|\s)([0-9OoDQIl|ZSsB.]{1,5})\s*(mg|mcg|kcal|g|q|%)(?=\s|$|\))",
        _fix_num_token,
        fixed,
    )

    keyword_fixes = (
        (r"(?i)\bn\s*utr[i1l]t[i1l][o0]n\b", "Nutrition"),
        (r"(?i)\bfa[cC]t[sS]\b", "Facts"),
        (r"(?i)\bcal[o0]r[i1l][ea]s\b", "Calories"),
        (r"(?i)\bt[o0]tal\s*fat\b", "Total Fat"),
        (r"(?i)\bsaturated\s*fat\b", "Saturated Fat"),
        (r"(?i)\btrans\s*fat\b", "Trans Fat"),
        (r"(?i)\bch[o0][l1]ester[o0][l1]\b", "Cholesterol"),
        (r"(?i)\bs[o0]d[i1l]um\b", "Sodium"),
        (r"(?i)\bt[o0]tal\s*carb[o0]hydrate\b", "Total Carbohydrate"),
        (r"(?i)\bd[i1l]etary\s*f[i1l]ber\b", "Dietary Fiber"),
        (r"(?i)\bt[o0]tal\s*sugars\b", "Total Sugars"),
        (r"(?i)\badded\s*sugars\b", "Added Sugars"),
        (r"(?i)\bpr[o0]te[i1l]n\b", "Protein"),
        (r"(?i)\bcalc[i1l]um\b", "Calcium"),
        (r"(?i)\bp[o0]tass[i1l]um\b", "Potassium"),
        (r"(?i)\b[i1l]r[o0]n\b", "Iron"),
        (r"(?i)\bserv[i1l]ng\s*s[i1l]ze\b", "Serving size"),
    )
    for pat, repl in keyword_fixes:
        fixed = re.sub(pat, repl, fixed)

    # Fix numeric-only value tokens at end of lines (never corrupt trailing 'g'/'mg'/'mcg').
    tokens = fixed.split(" ")
    if len(tokens) >= 2:
        last = tokens[-1]
        if any(ch.isdigit() for ch in last) and len(last) <= 6:
            if not re.search(r"[a-zA-Z%]+$", last):
                tokens[-1] = "".join(_OCR_DIGIT_FIX.get(ch, ch) for ch in last)
    fixed = " ".join(tokens)

    # Gram-unit lines whose 'g' was misread as '9'/'q' (e.g. "Total Fat 89" -> "Total Fat 8g").
    gram_nutrients = (
        "Total Fat",
        "Saturated Fat",
        "Trans Fat",
        "Total Carbohydrate",
        "Dietary Fiber",
        "Total Sugars",
        "Added Sugars",
        "Protein",
    )
    if any(fixed.startswith(name) for name in gram_nutrients):
        fixed = re.sub(r"\b(\d+(?:\.\d+)?)[9q]$", r"\1g", fixed)

    return fixed


def _run_builtin_ocr(source: Path | bytes) -> tuple[str, float, list[str]]:
    binary_img, row_boxes, notes = preprocess_label_image(source)
    try:
        img_w, _ = binary_img.size
        buf = binary_img.tobytes()
        lines: list[str] = []
        scores: list[float] = []
        for y0, y1, x0, x1 in row_boxes:
            row_h = max(1, y1 - y0)
            glyphs = _segment_row_glyphs(buf, img_w, y0, y1, x0, x1)
            if not glyphs:
                continue
            chars: list[str] = []
            prev_x1: int | None = None
            space_gap = max(3, int(row_h * 0.30))
            for box in glyphs:
                if prev_x1 is not None and (box[0] - prev_x1) >= space_gap:
                    chars.append(" ")
                ch, sc = _match_glyph(binary_img, box, row_h, y0, y1)
                chars.append(ch)
                scores.append(sc)
                prev_x1 = box[2]
            repaired = _repair_ocr_line("".join(chars))
            if repaired:
                lines.append(repaired)
        confidence = sum(scores) / len(scores) if scores else 0.0
        return "\n".join(lines), round(confidence, 3), notes
    finally:
        binary_img.close()


def _run_tesseract_ocr(source: Path | bytes) -> tuple[str, float, list[str]] | None:
    exe = shutil.which("tesseract")
    if not exe:
        return None
    binary_img, _, notes = preprocess_label_image(source)
    try:
        with tempfile.NamedTemporaryFile(suffix=".png", delete=False) as tmp:
            tmp_path = Path(tmp.name)
        try:
            binary_img.save(tmp_path, format="PNG")
            proc = subprocess.run(  # noqa: S603
                [exe, str(tmp_path), "stdout", "--psm", "6"],
                shell=False,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=10,
                check=False,
            )
            if proc.returncode != 0 or not proc.stdout.strip():
                return None
            repaired_lines = [
                _repair_ocr_line(ln) for ln in proc.stdout.splitlines() if ln.strip()
            ]
            return "\n".join(repaired_lines), 0.88, [*notes, "Extracted via system tesseract CLI."]
        finally:
            tmp_path.unlink(missing_ok=True)
    finally:
        binary_img.close()


def _extract_metric(text: str, patterns: tuple[str, ...]) -> float | None:
    for pat in patterns:
        match = re.search(pat, text, flags=re.IGNORECASE | re.MULTILINE)
        if match:
            try:
                return float(match.group(1))
            except ValueError:
                continue
    return None


def parse_nutrition_text(
    raw_text: str,
    *,
    ocr_engine: str = "text",
    confidence: float = 1.0,
    extra_warnings: list[str] | None = None,
) -> LabelScanResult:
    """Parse Nutrition Facts text and compute advisory Atwater calorie sanity check."""
    text = raw_text.strip()
    warnings: list[str] = list(extra_warnings or [])

    serving_match = re.search(
        r"serving\s*size\s*[:\-]?\s*([^\n\r]+)", text, flags=re.IGNORECASE
    )
    serving_size = serving_match.group(1).strip() if serving_match else None

    servings_per = _extract_metric(
        text, (r"servings?\s*per\s*container\s*[:\-]?\s*(?:about\s*)?([0-9]+(?:\.[0-9]+)?)",)
    )
    calories = _extract_metric(
        text, (r"(?:calories|energy)\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*(?:kcal)?",)
    )
    total_fat = _extract_metric(
        text, (r"total\s*fat\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",)
    )
    sat_fat = _extract_metric(
        text, (r"saturated\s*fat\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",)
    )
    trans_fat = _extract_metric(
        text, (r"trans\s*fat\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",)
    )
    cholesterol = _extract_metric(
        text, (r"cholesterol\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg",)
    )
    sodium = _extract_metric(
        text, (r"sodium\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg",)
    )
    total_carbs = _extract_metric(
        text,
        (
            r"total\s*carbohydrates?\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",
            r"\bcarbohydrates?\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",
        ),
    )
    fiber = _extract_metric(
        text, (r"(?:dietary\s*)?fiber\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",)
    )
    total_sugars = _extract_metric(
        text, (r"total\s*sugars\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",)
    )
    added_sugars = _extract_metric(
        text,
        (
            r"includes?\s*([0-9]+(?:\.[0-9]+)?)\s*g\s*added\s*sugars",
            r"added\s*sugars\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",
        ),
    )
    protein = _extract_metric(
        text, (r"protein\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*g",)
    )
    vit_d = _extract_metric(
        text, (r"vitamin\s*d\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mcg",)
    )
    calcium = _extract_metric(
        text, (r"calcium\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg",)
    )
    iron = _extract_metric(
        text, (r"iron\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg",)
    )
    potassium = _extract_metric(
        text, (r"potassium\s*[:\-]?\s*([0-9]+(?:\.[0-9]+)?)\s*mg",)
    )

    atwater_kcal: float | None = None
    if total_fat is not None or total_carbs is not None or protein is not None:
        fat_v = total_fat or 0.0
        carb_v = total_carbs or 0.0
        prot_v = protein or 0.0
        fiber_v = min(carb_v, fiber or 0.0)
        # Standard Atwater check accounting loosely for insoluble fiber & FDA rounding.
        atwater_kcal = round(4.0 * prot_v + 4.0 * max(0.0, carb_v - 0.5 * fiber_v) + 9.0 * fat_v, 1)
        if calories is not None:
            delta = abs(calories - atwater_kcal)
            tolerance = max(35.0, 0.22 * max(calories, atwater_kcal))
            if delta > tolerance:
                warnings.append(
                    f"Advisory Atwater calorie mismatch: label reports {calories:.0f} kcal vs "
                    f"macro estimate ~{atwater_kcal:.0f} kcal (verify OCR digits)."
                )

    if confidence < 0.6:
        warnings.append(
            "Low OCR glyph confidence; inspect extracted figures before logging."
        )
    if calories is None and protein is None and total_carbs is None and total_fat is None:
        warnings.append(
            "No core Nutrition Facts fields detected; try higher contrast or text input."
        )

    return LabelScanResult(
        ocr_engine=ocr_engine,
        raw_text=text,
        confidence=round(confidence, 3),
        serving_size=serving_size,
        servings_per_container=servings_per,
        calories_kcal=calories,
        total_fat_g=total_fat,
        saturated_fat_g=sat_fat,
        trans_fat_g=trans_fat,
        cholesterol_mg=cholesterol,
        sodium_mg=sodium,
        total_carbs_g=total_carbs,
        dietary_fiber_g=fiber,
        total_sugars_g=total_sugars,
        added_sugars_g=added_sugars,
        protein_g=protein,
        vitamin_d_mcg=vit_d,
        calcium_mg=calcium,
        iron_mg=iron,
        potassium_mg=potassium,
        atwater_expected_kcal=atwater_kcal,
        warnings=warnings,
        disclaimer=DISCLAIMER_TEXT,
    )


def scan_nutrition_label(
    *,
    image_source: Path | bytes | None = None,
    raw_text: str | None = None,
    ocr_engine: str = "auto",
) -> LabelScanResult:
    """Scan a Nutrition Facts image or parse raw OCR text into structured nutrients."""
    if raw_text is not None and raw_text.strip() and image_source is None:
        return parse_nutrition_text(raw_text, ocr_engine="text", confidence=1.0)
    if image_source is None:
        raise ValueError("Provide either image_source or non-empty raw_text")

    mode = ocr_engine.lower().strip()
    if mode not in {"auto", "builtin", "tesseract"}:
        raise ValueError(f"Unsupported ocr_engine: {ocr_engine!r}")

    if mode in {"auto", "tesseract"}:
        tess_res = _run_tesseract_ocr(image_source)
        if tess_res is not None:
            txt, conf, _notes = tess_res
            return parse_nutrition_text(txt, ocr_engine="tesseract", confidence=conf)
        if mode == "tesseract":
            raise RuntimeError("Requested tesseract OCR engine is not installed on PATH")

    txt, conf, _notes = _run_builtin_ocr(image_source)
    return parse_nutrition_text(txt, ocr_engine="builtin", confidence=conf)
