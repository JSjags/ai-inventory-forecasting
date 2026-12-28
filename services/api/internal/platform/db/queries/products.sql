-- Product CRUD queries (epic E03-S1, FR2, SECURITY.md S5).
-- Every query filters by shop_id from the authenticated JWT.

-- name: CreateProduct :one
INSERT INTO products (
    shop_id,
    name,
    aliases,
    unit,
    purchase_unit,
    unit_conversions,
    cost_price,
    selling_price,
    opening_stock,
    stock_on_hand,
    lead_time_days,
    expected_weekly_sales
)
VALUES (
    $1, $2, $3, $4, $5, $6, $7, $8, $9, $9, $10, $11
)
RETURNING
    product_id, shop_id, name, aliases, unit, purchase_unit, unit_conversions,
    cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days,
    expected_weekly_sales, created_at, archived_at;

-- name: UpdateProductForShop :one
UPDATE products
SET name = COALESCE(sqlc.narg(name), name),
    aliases = COALESCE(sqlc.narg(aliases), aliases),
    unit = COALESCE(sqlc.narg(unit), unit),
    purchase_unit = CASE WHEN sqlc.arg(set_purchase_unit)::boolean THEN sqlc.narg(purchase_unit) ELSE purchase_unit END,
    unit_conversions = COALESCE(sqlc.narg(unit_conversions), unit_conversions),
    cost_price = COALESCE(sqlc.narg(cost_price), cost_price),
    selling_price = COALESCE(sqlc.narg(selling_price), selling_price),
    lead_time_days = COALESCE(sqlc.narg(lead_time_days), lead_time_days),
    expected_weekly_sales = CASE WHEN sqlc.arg(set_expected_weekly_sales)::boolean THEN sqlc.narg(expected_weekly_sales) ELSE expected_weekly_sales END
WHERE shop_id = sqlc.arg(shop_id)
  AND product_id = sqlc.arg(product_id)
  AND archived_at IS NULL
RETURNING
    product_id, shop_id, name, aliases, unit, purchase_unit, unit_conversions,
    cost_price, selling_price, opening_stock, stock_on_hand, lead_time_days,
    expected_weekly_sales, created_at, archived_at;
