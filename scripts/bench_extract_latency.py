#!/usr/bin/env python3
"""Measure end-to-end /api/v1/notes extraction latency against the serving stack (E12-S4, NFR2).

Submits 30 illustrative English, Nigerian Pidgin, and mixed trader notes (after 3 warm-up
calls) to the running Go API -> internal ML /extract -> PostgreSQL pipeline on the seeded
demo shop, discards each temporary draft afterward so the demo shop stays clean, and writes
summary + per-request metrics to reports/tests/extraction_latency.{json,csv}.
"""

from __future__ import annotations

import csv
import json
import os
import platform
import statistics
import sys
import time
import urllib.error
import urllib.request
from datetime import UTC, datetime
from pathlib import Path

API_URL = os.environ.get("API_URL", "http://localhost:8080").rstrip("/")
DEMO_EMAIL = os.environ.get("DEMO_EMAIL", "demo@mamangozi.test")
DEMO_PASSWORD = os.environ.get("DEMO_PASSWORD", "DemoPassword123!")
NFR2_TARGET_MS = 2000.0

SAMPLE_NOTES: list[tuple[str, str, str]] = [
    # (language, note_type, text) — synthetic illustrative notes (zero PII)
    ("english", "sale", "sold 3 packs peak milk 3000 each"),
    ("english", "sale", "sold 2 cartons indomie noodles 9200"),
    ("english", "sale", "sold 5 bottles vegetable oil 3200 each"),
    ("english", "sale", "customer bought 4 bags rice 9500"),
    ("english", "sale", "sold 6 sachets milo and 2 packs sugar"),
    ("english", "purchase", "bought 2 cartons peak milk 30000 each"),
    ("english", "purchase", "restocked 3 crates malt 13920 each"),
    ("english", "purchase", "received 1 carton gino tomato 4800"),
    ("english", "expense", "paid 5000 for generator petrol"),
    ("english", "expense", "spent 2500 on transport to market"),
    ("pidgin", "sale", "I don sell 4 pack peak milk 3,000 each"),
    ("pidgin", "sale", "person buy 3 carton indomie 9.2k"),
    ("pidgin", "sale", "we sell 6 can malta guinness 700 each"),
    ("pidgin", "sale", "customer carry 2 bottle kings oil 3200"),
    ("pidgin", "sale", "I don sell 5 sachet gino tomato 150 each"),
    ("pidgin", "purchase", "I don buy 4 carton peak milk 30k each"),
    ("pidgin", "purchase", "supplier bring 2 crate coke 7200"),
    ("pidgin", "purchase", "I carry 3 pack sugar from market 3500"),
    ("pidgin", "expense", "I pay 4000 for NEPA light"),
    ("pidgin", "expense", "I give dispatch rider 1500"),
    ("mixed", "sale", "I don sell 2 pack Peak milk 3000 and 4 sachet Gino"),
    ("mixed", "sale", "sold 3 cans Malta Guinness abeg 2100 total"),
    ("mixed", "sale", "customer don buy 1 carton Indomie 9,200"),
    ("mixed", "sale", "sold 4 packs sugar and 2 tins peak milk 5k"),
    ("mixed", "sale", "I don sell 2 bags Mama Gold rice 19000"),
    ("mixed", "purchase", "bought 2 cartons Milo refill 22k from supplier"),
    ("mixed", "purchase", "we don restock 3 cartons Indomie 27600"),
    ("mixed", "purchase", "collected 2 crates Coca-Cola 14400 cash"),
    ("mixed", "expense", "paid 3500 fuel for shop gen today"),
    ("mixed", "expense", "spent 1200 for nylon bags and market levy"),
]


def http_json(
    method: str,
    path: str,
    payload: dict | None = None,
    token: str | None = None,
) -> tuple[int, dict | None, float]:
    url = f"{API_URL}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    headers = {"Accept": "application/json"}
    if data is not None:
        headers["Content-Type"] = "application/json"
    if token:
        headers["Authorization"] = f"Bearer {token}"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    t0 = time.perf_counter()
    try:
        with urllib.request.urlopen(req, timeout=15) as resp:
            raw = resp.read().decode("utf-8")
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            body = json.loads(raw) if raw.strip() else None
            return resp.status, body, elapsed_ms
    except urllib.error.HTTPError as exc:
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        raw = exc.read().decode("utf-8", errors="replace")
        try:
            body = json.loads(raw) if raw.strip() else None
        except json.JSONDecodeError:
            body = {"raw": raw}
        return exc.code, body, elapsed_ms


def percentile(values: list[float], pct: float) -> float:
    if not values:
        return 0.0
    ordered = sorted(values)
    idx = (len(ordered) - 1) * (pct / 100.0)
    lo = int(idx)
    hi = min(lo + 1, len(ordered) - 1)
    frac = idx - lo
    return ordered[lo] * (1.0 - frac) + ordered[hi] * frac


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    out_dir = repo_root / "reports" / "tests"
    out_dir.mkdir(parents=True, exist_ok=True)

    status, login_body, _ = http_json(
        "POST",
        "/api/v1/auth/login",
        {"identifier": DEMO_EMAIL, "password": DEMO_PASSWORD},
    )
    if status != 200 or not login_body or "access_token" not in login_body:
        print(f"ERROR: demo login failed (HTTP {status}): {login_body}", file=sys.stderr)
        return 1
    token = str(login_body["access_token"])

    run_tag = int(time.time())

    # 3 warm-up calls (not counted)
    for idx in range(3):
        _, note_type, text = SAMPLE_NOTES[idx]
        st, body, _ = http_json(
            "POST",
            "/api/v1/notes",
            {
                "client_ref": f"bench-warmup-{run_tag}-{idx}",
                "note_type": note_type,
                "text": text,
            },
            token=token,
        )
        if st == 200 and body and body.get("note_id"):
            http_json("DELETE", f"/api/v1/notes/{body['note_id']}", token=token)

    rows: list[dict[str, object]] = []
    latencies_ms: list[float] = []
    model_versions: set[str] = set()

    for idx, (lang, note_type, text) in enumerate(SAMPLE_NOTES, start=1):
        client_ref = f"bench-nfr2-{run_tag}-{idx}"
        st, body, elapsed_ms = http_json(
            "POST",
            "/api/v1/notes",
            {"client_ref": client_ref, "note_type": note_type, "text": text},
            token=token,
        )
        if st != 200 or not body:
            print(
                f"ERROR: note {idx} failed with HTTP {st}: {body}",
                file=sys.stderr,
            )
            return 1

        note_id = body.get("note_id")
        entries_count = len(body.get("entries") or [])
        if body.get("model_version"):
            model_versions.add(str(body["model_version"]))
        latencies_ms.append(elapsed_ms)
        rows.append(
            {
                "sample_id": idx,
                "language": lang,
                "note_type": note_type,
                "entries_extracted": entries_count,
                "http_status": st,
                "latency_ms": round(elapsed_ms, 2),
            }
        )
        if note_id:
            http_json("DELETE", f"/api/v1/notes/{note_id}", token=token)

    p50 = percentile(latencies_ms, 50)
    p95 = percentile(latencies_ms, 95)
    p99 = percentile(latencies_ms, 99)
    mean_ms = statistics.mean(latencies_ms)
    min_ms = min(latencies_ms)
    max_ms = max(latencies_ms)
    pass_nfr2 = p95 < NFR2_TARGET_MS and max_ms < NFR2_TARGET_MS

    ml_mode = os.environ.get("ML_MODE", "mock")
    summary = {
        "recorded_at_utc": datetime.now(UTC).isoformat(),
        "requirement": "NFR2",
        "target_ms": NFR2_TARGET_MS,
        "serving_machine": {
            "os": platform.system(),
            "release": platform.release(),
            "arch": platform.machine(),
            "api_url": API_URL,
            "ml_mode": ml_mode,
            "model_versions": sorted(model_versions),
        },
        "samples": len(latencies_ms),
        "warmup_calls": 3,
        "min_ms": round(min_ms, 2),
        "mean_ms": round(mean_ms, 2),
        "p50_ms": round(p50, 2),
        "p95_ms": round(p95, 2),
        "p99_ms": round(p99, 2),
        "max_ms": round(max_ms, 2),
        "pass_nfr2": pass_nfr2,
        "note": (
            "Measured end-to-end (Go API -> internal FastAPI /extract -> PostgreSQL draft) "
            "on the Docker Compose serving machine. Re-run after E07 AfroXLMR release with ML_MODE=model."
        ),
    }

    csv_path = out_dir / "extraction_latency.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
                "sample_id",
                "language",
                "note_type",
                "entries_extracted",
                "http_status",
                "latency_ms",
            ],
        )
        writer.writeheader()
        writer.writerows(rows)

    json_path = out_dir / "extraction_latency.json"
    json_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")

    print(
        f"NFR2 extraction latency ({len(latencies_ms)} notes, ML_MODE={ml_mode}): "
        f"min={min_ms:.2f}ms mean={mean_ms:.2f}ms p50={p50:.2f}ms "
        f"p95={p95:.2f}ms p99={p99:.2f}ms max={max_ms:.2f}ms "
        f"target<{NFR2_TARGET_MS:.0f}ms -> {'PASS' if pass_nfr2 else 'FAIL'}"
    )
    print(f"Wrote {csv_path} and {json_path}")
    return 0 if pass_nfr2 else 1


if __name__ == "__main__":
    raise SystemExit(main())
