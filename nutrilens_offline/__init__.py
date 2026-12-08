"""NutriLens Offline — Local CPU-only meal photo, label OCR, and SQLite food tracker."""

from __future__ import annotations

__version__ = "0.1.0"

DISCLAIMER_TEXT = (
    "NutriLens Offline provides local CPU-only nutrition estimates and OCR extractions "
    "that can make mistakes. Visual heuristics cannot directly measure hidden oils, "
    "sauces, or dense ingredients, and reference values are general averages—not clinical "
    "or medical advice."
)

__all__ = ["DISCLAIMER_TEXT", "__version__"]
