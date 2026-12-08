"""Localhost-only HTTP server and REST API for NutriLens Offline UI."""

from __future__ import annotations

import base64
import binascii
import http.server
import importlib.resources
import json
import socketserver
import urllib.parse
from pathlib import Path
from typing import Any, Final

from nutrilens_offline import DISCLAIMER_TEXT, __version__
from nutrilens_offline.estimator import estimate_meal
from nutrilens_offline.food_db import FoodDatabase, get_default_db_path
from nutrilens_offline.image_preprocess import ImageValidationError
from nutrilens_offline.label_ocr import scan_nutrition_label
from nutrilens_offline.meal_log import MealLogger

MAX_BODY_BYTES: Final[int] = 8 * 1024 * 1024
_ALLOWED_UI_FILES: Final[dict[str, str]] = {
    "index.html": "text/html; charset=utf-8",
    "styles.css": "text/css; charset=utf-8",
    "app.js": "application/javascript; charset=utf-8",
    "logic.js": "application/javascript; charset=utf-8",
}
_CSP_HEADER: Final[str] = (
    "default-src 'self'; img-src 'self' data: blob:; "
    "style-src 'self' 'unsafe-inline'; script-src 'self'"
)


def _decode_b64_image(raw_b64: str) -> bytes:
    cleaned = raw_b64.strip()
    if cleaned.startswith("data:") and "," in cleaned:
        cleaned = cleaned.split(",", 1)[1]
    if len(cleaned) > MAX_BODY_BYTES * 2:
        raise ImageValidationError("Encoded image exceeds upload size limit")
    try:
        decoded = base64.b64decode(cleaned, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ImageValidationError(f"Invalid base64 image payload: {exc}") from exc
    if len(decoded) > MAX_BODY_BYTES:
        raise ImageValidationError("Decoded image exceeds 8 MB limit")
    return decoded


def _read_ui_asset(name: str) -> bytes:
    if name not in _ALLOWED_UI_FILES:
        raise FileNotFoundError(name)
    resource = importlib.resources.files("nutrilens_offline.ui").joinpath(name)
    return resource.read_bytes()


class _ThreadedHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[http.server.BaseHTTPRequestHandler],
        db_path: Path,
    ) -> None:
        self.db_path = db_path
        super().__init__(server_address, handler_cls)


class NutriLensRequestHandler(http.server.BaseHTTPRequestHandler):
    """HTTP handler serving static UI via importlib.resources and local SQLite APIs."""

    server: _ThreadedHTTPServer  # type: ignore[assignment]

    def log_message(self, format: str, *args: object) -> None:  # noqa: A002
        return

    def _send_security_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Content-Security-Policy", _CSP_HEADER)
        self.send_header("Referrer-Policy", "no-referrer")

    def _send_json(self, status: int, payload: dict[str, Any]) -> None:
        body = json.dumps(payload).encode("utf-8")
        self.send_response(status)
        self._send_security_headers()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_bytes(self, status: int, content_type: str, body: bytes) -> None:
        self.send_response(status)
        self._send_security_headers()
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _read_json_body(self) -> dict[str, Any] | None:
        raw_len = self.headers.get("Content-Length", "0").strip()
        try:
            length = int(raw_len)
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length header"})
            return None
        if length < 0 or length > MAX_BODY_BYTES:
            self._send_json(413, {"error": "Request body exceeds 8 MB limit"})
            return None
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            parsed = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            self._send_json(400, {"error": f"Invalid JSON payload: {exc}"})
            return None
        if not isinstance(parsed, dict):
            self._send_json(400, {"error": "JSON body must be an object"})
            return None
        return parsed

    def do_GET(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        path = parsed.path
        qs = urllib.parse.parse_qs(parsed.query)

        if path == "/favicon.ico":
            self.send_response(204)
            self._send_security_headers()
            self.end_headers()
            return

        if path in {"/", "/index.html", "/styles.css", "/app.js", "/logic.js"}:
            asset_name = "index.html" if path == "/" else path.lstrip("/")
            raw = _read_ui_asset(asset_name)
            if asset_name == "index.html":
                html_text = raw.decode("utf-8")
                if 'name="nutrilens-live"' not in html_text:
                    html_text = html_text.replace(
                        "<head>",
                        '<head>\n  <meta name="nutrilens-live" content="1">',
                        1,
                    )
                raw = html_text.encode("utf-8")
            self._send_bytes(200, _ALLOWED_UI_FILES[asset_name], raw)
            return

        if path == "/api/health":
            with FoodDatabase(self.server.db_path) as db:
                count = db.ensure_seeded()
            self._send_json(
                200,
                {
                    "status": "ok",
                    "version": __version__,
                    "foods_count": count,
                    "disclaimer": DISCLAIMER_TEXT,
                },
            )
            return

        if path == "/api/foods":
            q = (qs.get("q") or [""])[0]
            source = (qs.get("source") or [""])[0] or None
            with FoodDatabase(self.server.db_path) as db:
                db.ensure_seeded()
                if q.strip():
                    matches = db.search_foods(q, source=source, limit=25)
                    self._send_json(
                        200,
                        {"matches": [m.to_dict() for m in matches], "total": len(matches)},
                    )
                else:
                    items = db.list_foods(source=source, limit=80)
                    self._send_json(
                        200,
                        {
                            "matches": [
                                {"item": item.to_dict(), "score": 1.0, "matched_via": "browse"}
                                for item in items
                            ],
                            "total": len(items),
                        },
                    )
            return

        if path == "/api/meals":
            date_filter = (qs.get("date") or [""])[0] or None
            with FoodDatabase(self.server.db_path) as db:
                db.ensure_seeded()
                entries = MealLogger(db).list_meals(logged_date=date_filter, limit=200)
            self._send_json(200, {"entries": [e.to_dict() for e in entries]})
            return

        if path == "/api/summary":
            date_val = (qs.get("date") or [""])[0] or None
            with FoodDatabase(self.server.db_path) as db:
                db.ensure_seeded()
                summary = MealLogger(db).daily_summary(date_val)
            self._send_json(200, summary.to_dict())
            return

        if path == "/api/export":
            fmt = ((qs.get("format") or ["json"])[0]).lower()
            date_val = (qs.get("date") or [""])[0] or None
            with FoodDatabase(self.server.db_path) as db:
                db.ensure_seeded()
                logger = MealLogger(db)
                if fmt == "csv":
                    csv_bytes = logger.export_csv(date_val).encode("utf-8")
                    self.send_response(200)
                    self._send_security_headers()
                    self.send_header("Content-Type", "text/csv; charset=utf-8")
                    self.send_header(
                        "Content-Disposition", 'attachment; filename="nutrilens_meals.csv"'
                    )
                    self.send_header("Content-Length", str(len(csv_bytes)))
                    self.end_headers()
                    self.wfile.write(csv_bytes)
                else:
                    json_bytes = logger.export_json(date_val).encode("utf-8")
                    self._send_bytes(200, "application/json; charset=utf-8", json_bytes)
            return

        self._send_json(404, {"error": f"Unknown route: {path}"})

    def do_POST(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        body = self._read_json_body()
        if body is None:
            return

        if parsed.path == "/api/analyze-meal":
            img_bytes: bytes | None = None
            raw_b64 = body.get("image_b64")
            if isinstance(raw_b64, str) and raw_b64.strip():
                try:
                    img_bytes = _decode_b64_image(raw_b64)
                except ImageValidationError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return

            dish_hint = str(body.get("dish_hint") or "").strip() or None
            if img_bytes is None and not dish_hint:
                self._send_json(400, {"error": "Provide image_b64 or dish_hint"})
                return

            try:
                plate_cm = float(body.get("plate_diameter_cm", 26.0))
                scale = float(body.get("scale_factor", 1.0))
            except (TypeError, ValueError):
                self._send_json(400, {"error": "Invalid numeric plate_diameter_cm or scale_factor"})
                return
            meal_type = str(body.get("meal_type") or "lunch")

            try:
                with FoodDatabase(self.server.db_path) as db:
                    estimate = estimate_meal(
                        db,
                        image_source=img_bytes,
                        dish_hint=dish_hint,
                        plate_diameter_cm=plate_cm,
                        scale_factor=scale,
                        meal_type=meal_type,
                    )
                self._send_json(200, estimate.to_dict())
            except (ImageValidationError, ValueError) as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if parsed.path == "/api/scan-label":
            raw_text = str(body.get("raw_text") or "")
            raw_b64 = body.get("image_b64")
            ocr_engine = str(body.get("ocr_engine") or "auto")
            img_bytes = None
            if isinstance(raw_b64, str) and raw_b64.strip():
                try:
                    img_bytes = _decode_b64_image(raw_b64)
                except ImageValidationError as exc:
                    self._send_json(400, {"error": str(exc)})
                    return
            try:
                res = scan_nutrition_label(
                    image_source=img_bytes,
                    raw_text=raw_text if not img_bytes else None,
                    ocr_engine=ocr_engine,
                )
                self._send_json(200, res.to_dict())
            except (ImageValidationError, ValueError, RuntimeError) as exc:
                self._send_json(400, {"error": str(exc)})
            return

        if parsed.path == "/api/meals":
            try:
                with FoodDatabase(self.server.db_path) as db:
                    db.ensure_seeded()
                    entry_id = MealLogger(db).log_meal(
                        food_name=str(body.get("food_name") or ""),
                        source=str(body.get("source") or "LOCAL"),
                        grams=float(body.get("grams", 100.0)),
                        calories_mid=float(body.get("calories_mid", 0.0)),
                        calories_low=(
                            float(body["calories_low"])
                            if body.get("calories_low") is not None
                            else None
                        ),
                        calories_high=(
                            float(body["calories_high"])
                            if body.get("calories_high") is not None
                            else None
                        ),
                        protein_g=float(body.get("protein_g", 0.0)),
                        carbs_g=float(body.get("carbs_g", 0.0)),
                        fiber_g=float(body.get("fiber_g", 0.0)),
                        fat_g=float(body.get("fat_g", 0.0)),
                        sodium_mg=float(body.get("sodium_mg", 0.0)),
                        potassium_mg=float(body.get("potassium_mg", 0.0)),
                        calcium_mg=float(body.get("calcium_mg", 0.0)),
                        iron_mg=float(body.get("iron_mg", 0.0)),
                        vitamin_c_mg=float(body.get("vitamin_c_mg", 0.0)),
                        meal_type=str(body.get("meal_type") or "lunch"),
                        logged_date=(
                            str(body["logged_date"]) if body.get("logged_date") else None
                        ),
                        notes=str(body.get("notes") or ""),
                    )
                self._send_json(201, {"id": entry_id, "status": "logged"})
            except (TypeError, ValueError) as exc:
                self._send_json(400, {"error": str(exc)})
            return

        self._send_json(404, {"error": f"Unknown endpoint: {parsed.path}"})

    def do_DELETE(self) -> None:  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path.startswith("/api/meals/"):
            raw_id = parsed.path.rsplit("/", 1)[-1]
            try:
                entry_id = int(raw_id)
            except ValueError:
                self._send_json(400, {"error": "Meal id must be an integer"})
                return
            with FoodDatabase(self.server.db_path) as db:
                deleted = MealLogger(db).delete_meal(entry_id)
            self._send_json(200 if deleted else 404, {"deleted": deleted, "id": entry_id})
            return
        self._send_json(404, {"error": f"Unknown endpoint: {parsed.path}"})


def create_server(
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    db_path: Path | None = None,
) -> _ThreadedHTTPServer:
    """Create a localhost-only HTTP server instance ready for serve_forever."""
    resolved_db = (db_path or get_default_db_path()).resolve()
    with FoodDatabase(resolved_db) as db:
        db.ensure_seeded()
    return _ThreadedHTTPServer((host, port), NutriLensRequestHandler, resolved_db)
