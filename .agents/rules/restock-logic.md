---
trigger: glob
globs: "services/api/internal/restock/**, services/ml/pipelines/simulation/**"
description: "Restock calculation rules: exact formulas, rounding and golden test vectors."
---

# Restock logic rules

Read `docs/RESTOCK_LOGIC.md` first. The two implementations (Go in production, Python for the simulation) must give identical results on every case in `contracts/restock_golden_cases.json`.

- `DL` = sum of the next `L` daily forecasts. `SS = z × σe × √L`, **rounded up** to whole base units for the reorder point. `ROP = DL + SS`.
- `I` = stock on hand + stock on order (recommendations with status `ordered`). Order only when `I <= ROP`.
- `Q = Σ forecast(L+R) + z × σe × √(L+R) − I`. The buffer is **not** rounded; only the final `Q` is rounded **up** to whole purchase units. Cost = purchase units × cost per purchase unit.
- No order if `Q <= 0` or forecast over `L+R` is below one purchase unit. No recommendation without a forecast. Slow-moving after 28 days without sales.
- σe: std of 1-day-ahead errors over 28 days; until then std of 28-day sales; with fewer than 14 days of sales SS is at least one day's average sales and `limited_history = true`.
- z from the table in the golden file (95% = 1.65). Service levels outside the table are rejected.
- After 3 actual lead times, `L = ceil(max(entered, mean(last 3)))`.
- Do not "fix" the asymmetric rounding; it matches the thesis worked example (ROP 14, Q 43.9 packs, 4 cartons, ₦120,000).
- Any change to these rules is a thesis change: stop and add it to `docs/OPEN_QUESTIONS.md`.
