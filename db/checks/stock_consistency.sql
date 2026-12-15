-- Stock-consistency invariant check (thesis 3.4.8, docs/DATA_MODEL.md invariant 2, TR1).
-- Must return ZERO rows on a healthy database:
--   stock_on_hand = opening_stock + SUM(purchase.quantity_base)
--                   - SUM(sale.quantity_base) + SUM(counted_quantity - previous_quantity)

WITH tx_totals AS (
    SELECT
        product_id,
        COALESCE(SUM(CASE WHEN type = 'purchase' THEN quantity_base ELSE 0 END), 0) AS purchases,
        COALESCE(SUM(CASE WHEN type = 'sale'     THEN quantity_base ELSE 0 END), 0) AS sales
    FROM transactions
    WHERE product_id IS NOT NULL
    GROUP BY product_id
),
adj_totals AS (
    SELECT
        product_id,
        COALESCE(SUM(counted_quantity - previous_quantity), 0) AS adjustments
    FROM stock_adjustments
    GROUP BY product_id
)
SELECT
    p.product_id,
    p.shop_id,
    p.name,
    p.stock_on_hand AS recorded_stock,
    (p.opening_stock
        + COALESCE(t.purchases, 0)
        - COALESCE(t.sales, 0)
        + COALESCE(a.adjustments, 0)) AS expected_stock,
    p.stock_on_hand - (p.opening_stock
        + COALESCE(t.purchases, 0)
        - COALESCE(t.sales, 0)
        + COALESCE(a.adjustments, 0)) AS drift
FROM products p
LEFT JOIN tx_totals t ON t.product_id = p.product_id
LEFT JOIN adj_totals a ON a.product_id = p.product_id
WHERE p.stock_on_hand <> (
    p.opening_stock
    + COALESCE(t.purchases, 0)
    - COALESCE(t.sales, 0)
    + COALESCE(a.adjustments, 0)
)
ORDER BY p.product_id;
