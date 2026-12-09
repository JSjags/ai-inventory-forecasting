#!/usr/bin/env python3
"""Sanity-check contracts/: golden restock vectors recompute exactly, assumptions file is well-formed.

This is NOT the production restock code (that is epic E10). It is an independent re-derivation from the
thesis formulas so that a typo in the golden file is caught before two implementations are built against it.
"""
import json
import math
import pathlib
import sys

import yaml

root = pathlib.Path(__file__).resolve().parent.parent
golden = json.loads((root / "contracts" / "restock_golden_cases.json").read_text())
bad = 0
for case in golden["cases"]:
    i, e = case["input"], case["expected"]
    L, R, z, sigma = i["lead_time_days"], i["restock_interval_days"], i["z"], i["sigma_e"]
    f = i["daily_forecasts"]
    dl = sum(f[:L])
    ss = math.ceil(round(z * sigma * math.sqrt(L), 9))
    rop = dl + ss
    pos = i["stock_on_hand"] + i["on_order"]
    needed = pos <= rop
    q_raw = sum(f[: L + R]) + z * sigma * math.sqrt(L + R) - pos
    units = math.ceil(round(q_raw / i["units_per_purchase_unit"], 9)) if needed and q_raw > 0 else 0
    got = {
        "lead_time_demand": dl,
        "safety_stock": ss,
        "reorder_point": rop,
        "stock_position": pos,
        "order_needed": needed,
        "purchase_units": units,
        "order_quantity_base": units * i["units_per_purchase_unit"],
        "estimated_cost_ngn": units * i["cost_per_purchase_unit_ngn"],
    }
    for k, v in got.items():
        if e[k] != v:
            bad += 1
            print(f"FAIL {case['id']}: {k} expected {e[k]} recomputed {v}")
    if abs(e["order_up_to_raw"] - round(q_raw, 4)) > 1e-9:
        bad += 1
        print(f"FAIL {case['id']}: order_up_to_raw")
    print("ok  ", case["id"])

assert golden["z_by_service_level"]["0.950"] == 1.65, "95% service level must map to z = 1.65 (thesis 3.6.3)"

ass = yaml.safe_load((root / "contracts" / "assumptions.yaml").read_text())["assumptions"]
ids = [a["id"] for a in ass]
assert len(ids) == len(set(ids)), "duplicate assumption ids"
for a in ass:
    assert a["status"] in {"assumed", "confirmed"}, a["id"]
    assert {"id", "name", "thesis", "status"} <= a.keys(), a["id"]
print(f"ok   assumptions ({len(ass)})")
sys.exit(1 if bad else 0)
