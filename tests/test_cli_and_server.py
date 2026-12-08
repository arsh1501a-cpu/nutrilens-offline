"""TDD integration tests for CLI subcommands and live 127.0.0.1 HTTP server."""

from __future__ import annotations

import base64
import json
import threading
import urllib.error
import urllib.request
from pathlib import Path

from nutrilens_offline.cli import main as cli_main
from nutrilens_offline.server import create_server
from tests.test_image_preprocess import _make_meal_png_bytes
from tests.test_label_ocr import _render_synthetic_label_png


def test_cli_end_to_end_workflow(tmp_path: Path, capsys: object) -> None:
    db_path = tmp_path / "cli_test.db"
    meal_png = tmp_path / "meal.png"
    meal_png.write_bytes(_make_meal_png_bytes())
    label_png = tmp_path / "label.png"
    label_png.write_bytes(_render_synthetic_label_png())
    export_csv = tmp_path / "export.csv"

    assert cli_main(["--db", str(db_path), "init-db"]) == 0
    assert cli_main(["--db", str(db_path), "--json", "lookup", "dal tadka"]) == 0
    assert (
        cli_main(
            [
                "--db",
                str(db_path),
                "--json",
                "analyze-meal",
                "--image",
                str(meal_png),
                "--hint",
                "salmon quinoa bowl",
                "--log",
            ]
        )
        == 0
    )
    assert (
        cli_main(
            [
                "--db",
                str(db_path),
                "--json",
                "scan-label",
                "--image",
                str(label_png),
                "--ocr-engine",
                "builtin",
                "--log",
            ]
        )
        == 0
    )
    assert cli_main(["--db", str(db_path), "--json", "summary"]) == 0
    assert (
        cli_main(
            [
                "--db",
                str(db_path),
                "export",
                "--format",
                "csv",
                "--output",
                str(export_csv),
            ]
        )
        == 0
    )
    assert export_csv.is_file()
    assert len(export_csv.read_text(encoding="utf-8").splitlines()) >= 3


def test_http_server_live_api_and_security_headers(tmp_path: Path) -> None:
    db_path = tmp_path / "server.db"
    server = create_server(host="127.0.0.1", port=0, db_path=db_path)
    port = int(server.server_address[1])
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    base = f"http://127.0.0.1:{port}"
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
    try:
        with opener.open(f"{base}/") as resp:
            html = resp.read().decode("utf-8")
            assert '<meta name="nutrilens-live" content="1"' in html
            assert resp.headers.get("X-Content-Type-Options") == "nosniff"
            assert "Content-Security-Policy" in resp.headers

        with opener.open(f"{base}/favicon.ico") as fav:
            assert fav.status == 204

        with opener.open(f"{base}/api/foods?q=masala+dosa") as foods_resp:
            foods_data = json.loads(foods_resp.read().decode("utf-8"))
            assert foods_data["matches"]

        meal_b64 = base64.b64encode(_make_meal_png_bytes()).decode("ascii")
        req = urllib.request.Request(
            f"{base}/api/analyze-meal",
            data=json.dumps(
                {
                    "image_b64": meal_b64,
                    "dish_hint": "Salmon Quinoa Bowl",
                    "plate_diameter_cm": 26,
                    "scale_factor": 1.0,
                }
            ).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(req) as meal_resp:
            meal_data = json.loads(meal_resp.read().decode("utf-8"))
            assert meal_data["nutrients"]["calories"]["mid"] > 0

        label_b64 = base64.b64encode(_render_synthetic_label_png()).decode("ascii")
        lbl_req = urllib.request.Request(
            f"{base}/api/scan-label",
            data=json.dumps({"image_b64": label_b64, "ocr_engine": "builtin"}).encode("utf-8"),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        with opener.open(lbl_req) as lbl_resp:
            lbl_data = json.loads(lbl_resp.read().decode("utf-8"))
            assert lbl_data["calories_kcal"] == 250.0

        # Reject oversized Content-Length cleanly with HTTP 413
        oversized_req = urllib.request.Request(
            f"{base}/api/analyze-meal",
            data=b"{}",
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(10 * 1024 * 1024),
            },
            method="POST",
        )
        try:
            opener.open(oversized_req)
            raise AssertionError("Expected HTTP 413 for oversized Content-Length")
        except urllib.error.HTTPError as exc:
            assert exc.code == 413
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2.0)
