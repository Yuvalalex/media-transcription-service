"""Time one file through a running server, the way a user meets it: upload, first words, done.

uv run python -m scripts.measure_job FILE --url http://localhost:8000 --out run.json

Reports time to first segment (TTFT, from the end of the upload), total wall time, the
server's processing_sec and RTF, and how many segments each model produced.
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from collections import Counter
from pathlib import Path

import httpx

POLL_SEC = 0.2


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("file", type=Path)
    parser.add_argument("--url", default="http://localhost:8000")
    parser.add_argument("--language", default=None)
    parser.add_argument("--out", type=Path, default=None, help="write the full result as JSON")
    args = parser.parse_args()

    api = f"{args.url.rstrip('/')}/api/v1/transcriptions"
    with httpx.Client(timeout=120) as client:
        data = {"language": args.language} if args.language else {}
        with args.file.open("rb") as handle:
            response = client.post(api, files={"file": (args.file.name, handle)}, data=data)
        response.raise_for_status()
        uploaded = time.perf_counter()
        job = response.json()
        first_segment: float | None = None
        seen = 0
        while job["status"] in ("queued", "processing"):
            time.sleep(POLL_SEC)
            job = client.get(f"{api}/{job['id']}", params={"segments_from": seen}).json()
            new = job.get("partial_segments") or []
            if new and first_segment is None:
                first_segment = time.perf_counter() - uploaded
            seen += len(new)
        wall = time.perf_counter() - uploaded

    transcript = job.get("transcript") or {}
    segments = transcript.get("segments", [])
    if first_segment is None and segments:
        first_segment = wall  # finished between two polls
    models = Counter(s.get("model") or transcript.get("model") for s in segments)
    summary = {
        "file": args.file.name,
        "status": job["status"],
        "duration_sec": job["duration_sec"],
        "ttft_sec": round(first_segment, 2) if first_segment is not None else None,
        "wall_sec": round(wall, 2),
        "processing_sec": job.get("processing_sec"),
        "rtf": job.get("rtf"),
        "speed_x": round(1 / job["rtf"], 1) if job.get("rtf") else None,
        "language": transcript.get("language"),
        "models": dict(models),
        "segments": len(segments),
        "metrics": transcript.get("metrics"),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    if args.out:
        args.out.write_text(json.dumps({"summary": summary, "job": job}, ensure_ascii=False))
    return 0 if job["status"] == "completed" else 1


if __name__ == "__main__":
    sys.exit(main())
