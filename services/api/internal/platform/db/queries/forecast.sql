-- Forecast, nightly scheduler, and dashboard queries (epic E09, FR7, TR4, TR7, TR9, TR12, SECURITY.md S5).

-- name: ListAllShopsForScheduler :many
SELECT shop_id, timezone, restock_interval_days, service_level
FROM shops
ORDER BY shop_id ASC;

-- name: UpsertForecast :exec
INSERT INTO forecasts (
    product_id,
    model_name,
    model_version,
    made_on,
    target_date,
    predicted_units
)
VALUES (
    $1, $2, $3, $4, $5, $6
)
ON CONFLICT (product_id, model_name, made_on, target_date)
DO UPDATE SET
    model_version   = EXCLUDED.model_version,
    predicted_units = EXCLUDED.predicted_units;

-- name: ListLatestForecastsForShop :many
WITH latest_made AS (
    SELECT f.product_id, MAX(f.made_on) AS max_made_on
    FROM forecasts f
    JOIN products p ON p.product_id = f.product_id
    WHERE p.shop_id = $1
      AND p.archived_at IS NULL
    GROUP BY f.product_id
)
SELECT f.product_id, f.model_name, f.made_on, f.target_date, f.predicted_units
FROM forecasts f
JOIN latest_made lm ON lm.product_id = f.product_id AND lm.max_made_on = f.made_on
WHERE f.target_date > $2
ORDER BY f.product_id ASC, f.target_date ASC;

-- name: ListLastSaleDatesForShop :many
SELECT
    t.product_id,
    MAX(t.transaction_date)::date AS last_sale_date,
    COUNT(*)::bigint AS sale_count
FROM transactions t
WHERE t.shop_id = $1
  AND t.type = 'sale'
  AND t.product_id IS NOT NULL
GROUP BY t.product_id;
