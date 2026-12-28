-- Stock ledger queries (epic E03-S2 & E03-S3, FR6, TR1, TR11, SECURITY.md S5).
-- Every query filters by shop_id from the authenticated JWT.

-- name: LockProductsDetailedForUpdate :many
-- Locks product rows in ascending product_id order inside WithTx to prevent deadlocks (DATA_MODEL invariant 3).
SELECT
    product_id, name, unit, unit_conversions, stock_on_hand, cost_price, selling_price
FROM products
WHERE shop_id = $1
  AND product_id = ANY(sqlc.arg(product_ids)::bigint[])
  AND archived_at IS NULL
ORDER BY product_id ASC
FOR UPDATE;

-- name: InsertTransaction :one
INSERT INTO transactions (
    shop_id,
    product_id,
    note_id,
    type,
    quantity,
    unit,
    quantity_base,
    unit_price,
    amount,
    transaction_date
)
VALUES (
    $1, $2, $3, $4, $5, $6, $7, $8, $9, $10
)
RETURNING
    transaction_id, shop_id, product_id, note_id, type, quantity, unit,
    quantity_base, unit_price, amount, transaction_date, created_at;

-- name: UpdateProductStockOnHand :one
UPDATE products
SET stock_on_hand = $3
WHERE shop_id = $1
  AND product_id = $2
  AND archived_at IS NULL
RETURNING
    product_id, shop_id, name, aliases, unit, purchase_unit, unit_conversions,
    cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days,
    expected_weekly_sales, created_at, archived_at;

-- name: InsertStockAdjustment :one
INSERT INTO stock_adjustments (
    shop_id,
    product_id,
    previous_quantity,
    counted_quantity,
    reason
)
VALUES (
    $1, $2, $3, $4, $5
)
RETURNING
    adjustment_id, shop_id, product_id, previous_quantity, counted_quantity, reason, created_at;

-- name: ListTransactionsForShop :many
SELECT
    transaction_id, shop_id, product_id, note_id, type, quantity, unit,
    quantity_base, unit_price, amount, transaction_date, created_at
FROM transactions
WHERE shop_id = sqlc.arg(shop_id)
  AND (sqlc.narg(before_date)::date IS NULL OR transaction_date < sqlc.narg(before_date)::date)
ORDER BY transaction_date DESC, transaction_id DESC
LIMIT sqlc.arg(page_limit);
