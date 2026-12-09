# RESTOCK_LOGIC

Source: thesis 2.2.1, 2.2.7 (Equations 2.2, 2.3, 2.7-2.10), 3.6.3, 3.7.3 (Equations 3.3, 3.8, 3.9). The Go package `services/api/internal/restock` implements this; the Python simulator in `services/ml/pipelines/simulation` re-implements it for evaluation. **Both must pass the same golden vectors** in [`contracts/restock_golden_cases.json`](../contracts/restock_golden_cases.json). If the two ever disagree, this file wins and both are fixed.

## 1. Abbreviations and symbols

| Symbol | Meaning | Unit | Where it comes from |
|---|---|---|---|
| **ROP** | Reorder Point: when stock position falls to this level or below, order | base units | `ROP = DL + SS` |
| **DL** | Lead-time Demand: expected sales while waiting for the supplier | base units | sum of the next **L** daily forecasts (Eq 2.7) |
| **SS** | Safety Stock: extra cushion for forecasts being wrong | base units | `z × σe × √L` (Eq 2.8) |
| **L** | Lead time: days between ordering and delivery | days | `products.lead_time_days`, or learned (section 4) |
| **R** | Days until the trader's next planned restock | days | `shops.restock_interval_days` (7 = weekly trip) |
| **z** | Safety factor from the service level. 95% gives 1.65 | none | lookup in `contracts/restock_golden_cases.json` |
| **σe** (sigma_e) | Standard deviation of the model's one-day-ahead forecast errors over the last 28 days | units/day | computed from stored `forecasts` and actual sales |
| **I** | Stock position = stock on hand + stock already ordered but not received | base units | `products.stock_on_hand` + sum of `ordered` recommendations |
| **Q** | Recommended order quantity | base units, then purchase units | order-up-to rule (Eq 2.10) |
| **ŷ(t+i)** | Forecast for the i-th day after today | units | ML service or Go seasonal naive |
| **Base unit** | Smallest unit sold (pack) | | `products.unit` |
| **Purchase unit** | Unit orders are rounded up to (carton) | | `products.purchase_unit` + `unit_conversions` |
| **Service level** | Chance of not running out before new stock arrives | % | `shops.service_level`, default 95% |
| **Fill rate** | Share of demand met from stock | % | Eq 3.8 |
| **Stockout rate** | Share of item-days with unmet demand | % | Eq 3.9 |
| **MAE / RMSE** | Mean absolute error / root mean squared error of forecasts | units/day | Eq 2.4, 2.5 |
| **S7(t)** | Units sold in the last 7 days to day t | units | naive rule (Eq 3.3) |

## 2. The calculation (six steps, thesis 3.6.3)

Runs every night and after every confirmed sale.

1. **Read** stock on hand, on-order quantity, L, R, service level.
2. **DL** = ŷ(t+1) + … + ŷ(t+L).
3. **SS** = z × σe × √L. Until 28 days of forecast errors exist, σe is replaced by the standard deviation of daily sales over the latest 28 days.
4. **ROP** = DL + SS.
5. **I** = stock on hand + stock on order.
6. If **I ≤ ROP**: **Q** = [ŷ(t+1) + … + ŷ(t+L+R)] + z × σe × √(L+R) − I. Round **up** to whole purchase units, multiply by cost price for the estimated cost, save a `pending` recommendation. If I > ROP, no order.

### Rounding rules (taken from the worked example, easy to get wrong)

| Quantity | Rule | Example |
|---|---|---|
| SS used in ROP | round **up** to whole base units | 4.67 becomes 5 |
| Buffer inside Q: z × σe × √(L+R) | **not** rounded | 9.9 stays 9.9 |
| Q | round **up** to whole purchase units after dividing by units per purchase unit | 43.9 ÷ 12 = 3.66 becomes 4 cartons (48 packs) |
| Cost | purchase units × cost per purchase unit | 4 × ₦30,000 |

## 3. Worked example: Peak milk (thesis 3.6.3, figures labelled illustrative there)

Inputs: L = 2, R = 7, z = 1.65, σe = 2 packs, 12 packs per carton at ₦30,000 per carton, stock on hand 10, none on order. Forecasts for the next nine days: 5, 4, 4, 5, 6, 7, 5, 4, 4.

| Step | Working | Result |
|---|---|---|
| DL | 5 + 4 | **9** packs |
| SS | 1.65 × 2 × √2 = 4.667, rounded up | **5** packs |
| ROP | 9 + 5 | **14** packs |
| I | 10 + 0 | **10**, and 10 ≤ 14 so an order is needed |
| Forecast over L+R = 9 days | 5+4+4+5+6+7+5+4+4 | 44 packs |
| Buffer over 9 days | 1.65 × 2 × √9 | 9.9 packs |
| Q | 44 + 9.9 − 10 | **43.9** packs |
| Cartons | 43.9 ÷ 12 = 3.66, rounded up | **4 cartons** (48 packs) |
| Cost | 4 × ₦30,000 | **₦120,000** |

Message shown to the trader: "Buy 4 cartons of Peak milk (about ₦120,000)".

Second vector from thesis 2.2.7 (noodles, cartons are the base unit): L=2, R=7, z=1.65, σe=1, 2 cartons/day, stock 6 → DL 4, SS 2.33→3, ROP 7, Q = 18 + 4.95 − 6 = 16.95 → **17 cartons = ₦204,000**.

Both are in `contracts/restock_golden_cases.json` with two derived cases (stock above ROP; stock on order counts toward I). **Definition of done for E10:** Go and Python tests load that file and reproduce every `expected` field.

## 4. Situations the formulas do not cover (thesis 3.6.3)

| Situation | Rule |
|---|---|
| Insufficient stock on a sale | API returns 422; PWA asks whether a purchase was missed or stock is wrong; offers to record a purchase or a stock adjustment first. Stock never goes negative (DB CHECK as second guard). |
| Zero-sales days | Stored as 0 in the daily series (not missing), so they lower the forecast. If forecasts over L+R sum to less than one purchase unit, no order. |
| No sales for 28 days | Dashboard shows "slow-moving", no restock. |
| Mixed units | Convert note quantities to base unit before updating stock (2 cartons adds 24 packs). Unknown unit: confirmation screen asks the trader to define it. Q is computed in base units then rounded up to the purchase unit. |
| Lead time changes | When a recommendation is marked ordered, save the date; when the matching purchase is recorded, measure actual lead time. After 3 actual lead times, use max(entered L, mean of last 3) rounded up to whole days. |
| Limited history | Until σe can be estimated from 28 days of errors, use standard deviation of daily sales. With fewer than 14 days of sales, SS is at least one day's average sales and the recommendation is flagged `limited_history`. |
| No expected figure, no sales | No forecast, no recommendation; dashboard says more sales are needed. |

## 5. Naive reorder rule (the Objective 4 baseline, thesis Eq 3.3)

At end of day t, S7(t) = units sold over days t−6..t. If I(t) ≤ S7(t) order S7(t) units, otherwise 0. No forecast, no lead time, no safety stock.

## 6. Simulation protocol (thesis 3.7.3)

- 100 Favorita items, 61-day test period (16 Jun–15 Aug 2017), recorded sales = demand.
- Both policies get identical demand, starting stock (14 days of average validation sales), and lead times.
- Daily loop: arrivals first, then demand met from stock (unmet demand is **lost**, not backlogged), then the policy checks position and orders (arrives after L days).
- Base case L = 2, R = 7, z = 1.65, whole units (Favorita has no pack sizes). Repeat with L = 1 and L = 5. Extra scenario: actual lead time drawn from {1,2,3} with equal probability using a fixed seed while the module still plans with L = 2.
- Report: fill rate (Eq 3.8), stockout rate (Eq 3.9), average end-of-day stock, orders per item. Stock-over-time charts for 2-3 example items.
- Censored-demand sensitivity run (dropped first if time is short): a run of 2+ zero-sales open days for an item that sold on at least 95% of open days in training is a likely stockout; replace its demand by the mean of the same weekday over the previous 4 weeks (assumption A12). If policy ranking is unchanged, the conclusion is robust.
- Limitation to restate in Chapter 4: recorded sales understate true demand on stockout days; absolute fill rates are approximate, the comparison between policies stays fair.

## 7. Implementation notes for agents

- Use `shopspring/decimal` or integer kobo for money; use `float64` for quantities only inside the calculation, and round at the boundaries listed in section 2. Do not use `math.Round` where the thesis says "round up": use `math.Ceil` with a small epsilon guard (`ceil(x - 1e-9)`) so 12.000000001 does not become 13.
- `SS` for ROP uses `ceil`; `buffer(L+R)` is raw. This asymmetry is intentional and tested.
- The recommendation message is built server-side so every client shows the same wording.
