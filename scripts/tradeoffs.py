"""Print the `TRADE-OFF:` comments (`#` in Python and the Dockerfile, `//` in the UI) as a table.

uv run python -m scripts.tradeoffs               # print
uv run python -m scripts.tradeoffs --update README.md   # rewrite the marked block in place
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

ROOT = Path(__file__).parent.parent
BEGIN, END = "<!-- tradeoffs:begin -->", "<!-- tradeoffs:end -->"
MARK = re.compile(r"(?:#|//)\s*TRADE-OFF:\s*(.*)")
CONTINUATION = re.compile(r"\s*(?:#|//)\s?(.*)")


def collect() -> list[tuple[str, str]]:
    """(`path:line`, text) per marker; a marker continues over the comment lines right below."""
    app = ROOT / "app"
    files = [*sorted([*app.rglob("*.py"), *app.rglob("*.js")]), ROOT / "Dockerfile"]
    rows = []
    for path in files:
        lines = path.read_text().splitlines()
        for number, line in enumerate(lines):
            if not (found := MARK.search(line)):
                continue
            text = [found.group(1).strip()]
            for follow in lines[number + 1 :]:
                if not (more := CONTINUATION.fullmatch(follow)) or not more.group(1).strip():
                    break
                text.append(more.group(1).strip())
            where = f"`{path.relative_to(ROOT)}:{number + 1}`"
            rows.append((where, " ".join(text).replace("|", "\\|")))
    return rows


def table() -> str:
    lines = ["| File | Trade-off |", "|------|-----------|"]
    lines += [f"| {where} | {text} |" for where, text in collect()]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--update", type=Path, help="file whose marked block is replaced")
    args = parser.parse_args()
    if args.update is None:
        print(table())
        return 0
    content = args.update.read_text()
    head, _, rest = content.partition(BEGIN)
    _, _, tail = rest.partition(END)
    if not rest or not tail:
        raise SystemExit(f"{args.update} has no {BEGIN} ... {END} block")
    args.update.write_text(f"{head}{BEGIN}\n{table()}\n{END}{tail}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
