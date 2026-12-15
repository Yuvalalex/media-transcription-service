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
    for path in ("/", "/health", "/static/main.js", "/api/v1/config"):
        headers = client.get(path).headers
        assert headers["x-content-type-options"] == "nosniff", path
        assert headers["referrer-policy"] == "no-referrer", path


def test_static_assets_are_served(client: TestClient) -> None:
    styles = client.get("/static/styles.css")

    for module in STATIC.glob("*.js"):
        script = client.get(f"/static/{module.name}")
        assert script.status_code == 200, module.name
        assert "javascript" in script.headers["content-type"], module.name
    assert styles.status_code == 200
    assert "text/css" in styles.headers["content-type"]


def test_index_loads_only_same_origin_assets_with_no_inline_code(client: TestClient) -> None:
    html = client.get("/").text

    assert '<script type="module" src="/static/main.js">' in html
    assert 'href="/static/styles.css"' in html
    assert not re.search(r"<script(?![^>]*\bsrc=)", html)
    assert " style=" not in html
    assert " onclick=" not in html


def test_ui_script_never_writes_html_from_data() -> None:
    for module in STATIC.glob("*.js"):
        script = module.read_text()
        for sink in ("innerHTML", "outerHTML", "insertAdjacentHTML", "document.write", "eval("):
            assert sink not in script, (module.name, sink)
