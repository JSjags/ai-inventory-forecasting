-- Restock recommendation queries (epic E10-S2, FR8, FR10, TR8, TR12, SECURITY.md S5).
-- Every query scopes by shop_id (directly or via JOIN products ON p.shop_id = $1).

-- name: GetRecommendationForShop :one
SELECT
    r.recommendation_id, r.product_id, r.lead_time_demand, r.safety_stock,
    r.reorder_point, r.stock_position, r.order_quantity, r.purchase_units,
    r.estimated_cost, r.status, r.limited_history, r.trigger, r.created_at,
    r.ordered_on, r.received_on, r.actual_lead_days,
    p.name AS product_name, p.unit AS base_unit, p.purchase_unit
FROM restock_recommendations r
JOIN products p ON p.product_id = r.product_id
WHERE p.shop_id = $1
  AND r.recommendation_id = $2;

-- name: ListOpenRecommendationsForShop :many
SELECT
    r.recommendation_id, r.product_id, r.lead_time_demand, r.safety_stock,
    r.reorder_point, r.stock_position, r.order_quantity, r.purchase_units,
    r.estimated_cost, r.status, r.limited_history, r.trigger, r.created_at,
    r.ordered_on, r.received_on, r.actual_lead_days,
    p.name AS product_name, p.unit AS base_unit, p.purchase_unit
FROM restock_recommendations r
JOIN products p ON p.product_id = r.product_id
WHERE p.shop_id = $1
  AND p.archived_at IS NULL
  AND r.status IN ('pending', 'ordered')
ORDER BY r.created_at DESC, r.recommendation_id DESC;

-- name: GetOnOrderQuantityForProduct :one
SELECT COALESCE(SUM(r.order_quantity), 0)::numeric(12,3) AS on_order
FROM restock_recommendations r
JOIN products p ON p.product_id = r.product_id
WHERE p.shop_id = $1
  AND r.product_id = $2
  AND r.status = 'ordered';

-- name: ListRecentActualLeadDaysForProduct :many
SELECT r.actual_lead_days
FROM restock_recommendations r
JOIN products p ON p.product_id = r.product_id
WHERE p.shop_id = $1
  AND r.product_id = $2
  AND r.actual_lead_days IS NOT NULL
  AND r.actual_lead_days > 0
ORDER BY r.received_on DESC, r.recommendation_id DESC
LIMIT 10;

-- name: UpsertPendingRecommendation :one
INSERT INTO restock_recommendations (
    product_id,
    lead_time_demand,
    safety_stock,
    reorder_point,
    stock_position,
    order_quantity,
    purchase_units,
    estimated_cost,
    status,
    limited_history,
    trigger
)
VALUES (
    $1, $2, $3, $4, $5, $6, $7, $8, 'pending', $9, $10
)
ON CONFLICT (product_id) WHERE status = 'pending'
DO UPDATE SET
    lead_time_demand = EXCLUDED.lead_time_demand,
    safety_stock     = EXCLUDED.safety_stock,
    reorder_point    = EXCLUDED.reorder_point,
    stock_position   = EXCLUDED.stock_position,
    order_quantity   = EXCLUDED.order_quantity,
    purchase_units   = EXCLUDED.purchase_units,
    estimated_cost   = EXCLUDED.estimated_cost,
    limited_history  = EXCLUDED.limited_history,
    trigger          = EXCLUDED.trigger,
    created_at       = now()
RETURNING
    recommendation_id, product_id, lead_time_demand, safety_stock, reorder_point,
    stock_position, order_quantity, purchase_units, estimated_cost, status,
    limited_history, trigger, created_at, ordered_on, received_on, actual_lead_days;

-- name: UpdateRecommendationStatusForShop :one
UPDATE restock_recommendations r
SET status      = sqlc.arg(status),
    ordered_on  = COALESCE(sqlc.narg(ordered_on), r.ordered_on),
    received_on = COALESCE(sqlc.narg(received_on), r.received_on)
FROM products p
WHERE r.product_id = p.product_id
  AND p.shop_id = sqlc.arg(shop_id)
  AND r.recommendation_id = sqlc.arg(recommendation_id)
RETURNING
    r.recommendation_id, r.product_id, r.lead_time_demand, r.safety_stock,
    r.reorder_point, r.stock_position, r.order_quantity, r.purchase_units,
    r.estimated_cost, r.status, r.limited_history, r.trigger, r.created_at,
    r.ordered_on, r.received_on, r.actual_lead_days,
    p.name AS product_name, p.unit AS base_unit, p.purchase_unit;

-- name: ListLatestForecastsForProduct :many
SELECT f.target_date, f.predicted_units, f.model_name
FROM forecasts f
JOIN products p ON p.product_id = f.product_id
WHERE p.shop_id = $1
  AND f.product_id = $2
  AND f.made_on = (
      SELECT MAX(f2.made_on) FROM forecasts f2 WHERE f2.product_id = $2
  )
  AND f.target_date > $3
ORDER BY f.target_date ASC;

-- name: ListDailySalesForProduct :many
SELECT
    t.transaction_date,
    SUM(t.quantity_base)::numeric(12,3) AS total_units
FROM transactions t
WHERE t.shop_id = $1
  AND t.product_id = $2
  AND t.type = 'sale'
GROUP BY t.transaction_date
ORDER BY t.transaction_date ASC;

-- name: ListOneDayAheadForecastErrorsForProduct :many
-- Computes actual - predicted for one-day-ahead forecasts (target_date = made_on + 1) over recent days.
WITH daily_sales AS (
    SELECT transaction_date, SUM(quantity_base) AS actual_units
    FROM transactions
    WHERE shop_id = $1
      AND product_id = $2
      AND type = 'sale'
    GROUP BY transaction_date
)
SELECT
    f.target_date,
    (COALESCE(ds.actual_units, 0) - f.predicted_units)::double precision AS error_units
FROM forecasts f
JOIN products p ON p.product_id = f.product_id
LEFT JOIN daily_sales ds ON ds.transaction_date = f.target_date
WHERE p.shop_id = $1
  AND f.product_id = $2
  AND f.target_date = f.made_on + 1
  AND f.target_date <= $3
ORDER BY f.target_date DESC
LIMIT 28;
