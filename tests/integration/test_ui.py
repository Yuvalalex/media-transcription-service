from __future__ import annotations

import re
from pathlib import Path

from fastapi.testclient import TestClient

STATIC = Path(__file__).parents[2] / "app" / "static"


def test_index_is_html_with_a_content_security_policy(client: TestClient) -> None:
    response = client.get("/")

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/html")
    csp = response.headers["content-security-policy"]
    assert "script-src 'self'" in csp
    assert "object-src 'none'" in csp
    assert "frame-ancestors 'none'" in csp
    assert "media-src 'self' blob:" in csp


def test_every_response_carries_nosniff_and_no_referrer(client: TestClient) -> None:
    for path in ("/", "/health", "/static/app.js", "/api/v1/config"):
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff", path
        assert headers["referrer-policy"] == "no-referrer", path


def test_static_assets_are_served(client: TestClient) -> None:
    script = client.get("/static/app.js")
    styles = client.get("/static/styles.css")

    assert script.status_code == 200
    assert "javascript" in script.headers["content-type"]
    assert styles.status_code == 200
    assert "text/css" in styles.headers["content-type"]


def test_index_loads_only_same_origin_assets_with_no_inline_code(client: TestClient) -> None:
    html = client.get("/").text

    assert 'src="/static/app.js"' in html
    assert 'href="/static/styles.css"' in html
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert " style=" not in html
    assert " onclick=" not in html


def test_ui_script_never_writes_html_from_data() -> None:
    script = (STATIC / "app.js").read_text()

    for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
        assert sink not in script, sink


def test_speed_line_has_a_slot_and_strings_in_both_languages() -> None:
    script = (STATIC / "app.js").read_text()
    html = (STATIC / "index.html").read_text()

    assert 'id="run-speed"' in html
    for key in ("speed.done", "speed.rtf", "speed.first", "speed.models", "seg.model"):
        assert script.count(f'"{key}":') == 2, key  # English and Hebrew
