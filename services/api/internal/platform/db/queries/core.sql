-- Core tenant-scoped queries (E01-S3, SECURITY.md S5, DATA_MODEL.md invariants 3 & 5).
-- Every query on a tenant table requires shop_id from the authenticated JWT.

-- name: GetShopByID :one
SELECT shop_id, user_id, name, location, restock_interval_days, service_level, timezone
FROM shops
WHERE shop_id = $1;

-- name: ListProductsByShop :many
SELECT
    product_id, shop_id, name, aliases, unit, purchase_unit, unit_conversions,
    cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days,
    expected_weekly_sales, created_at, archived_at
FROM products
WHERE shop_id = $1
  AND archived_at IS NULL
ORDER BY product_id ASC;

-- name: GetProductByIDForShop :one
SELECT
    product_id, shop_id, name, aliases, unit, purchase_unit, unit_conversions,
    cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days,
    expected_weekly_sales, created_at, archived_at
FROM products
WHERE shop_id = $1
  AND product_id = $2
  AND archived_at IS NULL;

-- name: LockProductsForUpdate :many
-- Locks product rows in ascending product_id order inside WithTx to prevent deadlocks (DATA_MODEL invariant 3).
SELECT product_id, stock_on_hand
FROM products
WHERE shop_id = $1
  AND product_id = ANY(sqlc.arg(product_ids)::bigint[])
  AND archived_at IS NULL
ORDER BY product_id ASC
FOR UPDATE;
