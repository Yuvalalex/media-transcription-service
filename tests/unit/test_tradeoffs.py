from scripts.tradeoffs import collect


def test_ui_trade_offs_are_listed_with_the_python_ones() -> None:
    files = {where.strip("`").split(":")[0] for where, _ in collect()}

    assert "app/static/app.js" in files
    assert "app/services/jobs.py" in files


def test_a_js_trade_off_keeps_its_continuation_lines() -> None:
    texts = [text for where, text in collect() if where.startswith("`app/static/app.js")]

    assert texts
    assert all("production would" in text for text in texts)
