# DATA_MODEL

Source: thesis Section 3.4.8, Table 3.7, Figure 3.5. Production migrations live in [`db/migrations/00001_initial_schema.sql`](../db/migrations/00001_initial_schema.sql) (matching reference DDL [`schema/schema.draft.sql`](schema/schema.draft.sql) with zero unapproved Table 3.7 changes). **Validated:** applied and rolled back cleanly on PostgreSQL 17 via `make db-reset`, `make db-migrate`, and the Go `testcontainers-go` Up → Down → Up test (`TestO1_MigrationsUpDownUp`). Uses only features available since PostgreSQL 12, so it runs on both `postgres:17` and Neon.

Items tagged **[DERIVED]** are not in Table 3.7 but are needed by another part of Chapter 3. Each is listed in [OPEN_QUESTIONS.md](OPEN_QUESTIONS.md) section B for Jesse to confirm.

## 1. ERD

```mermaid
erDiagram
    users ||--|| shops : owns
    users ||--o{ refresh_tokens : has
    shops ||--o{ products : has
    shops ||--o{ notes : has
    shops ||--o{ transactions : has
    notes ||--o{ transactions : produces
    products ||--o{ transactions : "sold or bought in"
    products ||--o{ stock_adjustments : "corrected by"
    products ||--o{ forecasts : has
    products ||--o{ restock_recommendations : has

    users {
        bigint user_id PK
        text name
        text phone
        text email
        text password_hash
        text preferred_language
        timestamptz created_at
    }
    shops {
        bigint shop_id PK
        bigint user_id FK
        text name
        text location
        int restock_interval_days
        numeric service_level
        text timezone
    }
    products {
        bigint product_id PK
        bigint shop_id FK
        text name
        text_array aliases
        text unit
        text purchase_unit
        jsonb unit_conversions
        numeric cost_price
        numeric selling_price
        numeric opening_stock
        numeric stock_on_hand
        int lead_time_days
        numeric expected_weekly_sales
    }
    notes {
        bigint note_id PK
        bigint shop_id FK
        text raw_text
        text note_type
        text extractor
        jsonb extracted_json
        text status
        text client_ref
    }
    transactions {
        bigint transaction_id PK
        bigint shop_id FK
        bigint product_id FK
        bigint note_id FK
        text type
        numeric quantity
        text unit
        numeric quantity_base
        numeric unit_price
        numeric amount
        date transaction_date
    }
    stock_adjustments {
        bigint adjustment_id PK
        bigint product_id FK
        numeric previous_quantity
        numeric counted_quantity
    }
    forecasts {
        bigint forecast_id PK
        bigint product_id FK
        text model_name
        text model_version
        date made_on
        date target_date
        numeric predicted_units
    }
    restock_recommendations {
        bigint recommendation_id PK
        bigint product_id FK
        numeric lead_time_demand
        numeric safety_stock
        numeric reorder_point
        numeric stock_position
        numeric order_quantity
        int purchase_units
        numeric estimated_cost
        text status
        boolean limited_history
        date ordered_on
        date received_on
    }
    refresh_tokens {
        uuid token_id PK
        bigint user_id FK
        bytea token_hash
        timestamptz expires_at
        timestamptz revoked_at
    }
    login_attempts {
        bigint attempt_id PK
        text identifier
        boolean succeeded
        timestamptz attempted_at
    }
```

`login_attempts` has no foreign key on purpose: failed attempts for unknown identifiers must be counted too, so the response does not reveal whether an account exists.

## 2. Table-by-table notes

| Table | Thesis | Notes for implementers |
|---|---|---|
| `users` | Table 3.7 | `phone` or `email` required (FR1). Passwords only as bcrypt (cost A4). `preferred_language` is `en` or `pcm` (Nigerian Pidgin, ISO 639-3). |
| `shops` | Table 3.7 | One shop per user in the prototype (UNIQUE `user_id`). `service_level` is restricted to 0.90, 0.95, 0.975, 0.99 so z is a table lookup that reproduces the thesis value 1.65 at 95% (`contracts/restock_golden_cases.json`). **[DERIVED]** `timezone` for day boundaries. |
| `products` | Table 3.7 | `unit` is the **base unit** (smallest unit sold). `unit_conversions` e.g. `{"carton": 12}`. `stock_on_hand` has `CHECK >= 0`. **[DERIVED]** `purchase_unit`, `opening_stock`. `cost_price` and `selling_price` are NGN **per base unit** (OPEN_QUESTIONS B6). |
| `notes` | Table 3.7 | `client_ref` unique per shop = idempotency key. `extractor` is `afroxlmr` or `manual`; the LLM never appears here (NFR5). Statuses: `pending`, `confirmed` (thesis) plus **[DERIVED]** `drafted`, `discarded`. |
| `transactions` | Table 3.7 | One note can create several rows. Expenses have no product. **[DERIVED]** `quantity_base` stores the base-unit quantity actually applied to stock (2 cartons becomes 24 packs). |
| `forecasts` | Table 3.7 | Stored with `made_on` and `target_date` so sigma_e can be computed later from stored forecasts and actual sales (3.4.8). **[DERIVED]** `model_version` (3.6.1 says each forecast records name and version). |
| `restock_recommendations` | Table 3.7 | At most one `pending` and one `ordered` row per product (partial unique indexes). The pending row is recomputed in place; an `ordered` row counts toward stock position until `received`. `actual_lead_days` is generated from `ordered_on` and `received_on`. |
| `stock_adjustments` | none | **[DERIVED]** backs `POST /stock-adjustments` (physical count correction). |
| `refresh_tokens`, `login_attempts` | text only (3.4.11) | **[DERIVED]** needed for logout and for the 5-failures-in-15-minutes block. |

## 3. Invariants (each needs a test)

1. `products.stock_on_hand >= 0` always; a violating write fails at the DB (TC7).
2. `stock_on_hand = opening_stock + Σ purchase.quantity_base − Σ sale.quantity_base + Σ (counted − previous)` for every product. A consistency query (`make db-check`) must return zero rows (3.4.8: stock can always be checked against history).
3. A confirmed note's transactions and the stock update are written in **one** DB transaction; product rows are locked `FOR UPDATE` in a stable id order to avoid deadlocks when a note touches several products.
4. `UNIQUE (shop_id, client_ref)`; a conflict returns the original result, never a second set of transactions (TC6).
5. Every query on tenant tables is filtered by the `shop_id` from the JWT. Cross-shop access returns 404, not 403 (TC12).
6. Daily series for forecasting: sales only, grouped by `transaction_date` in the shop timezone, in `quantity_base`, missing days filled with 0 (3.5.1).
7. At most one `pending` and one `ordered` recommendation per product.

## 4. Queries the code must provide (names are suggestions)

| Query | Used by | Sketch |
|---|---|---|
| `DailySalesSeries(shop, since)` | nightly job | `SUM(quantity_base) ... WHERE type='sale' GROUP BY product_id, transaction_date`, then zero-fill in Go |
| `ForecastErrors(product, 28 days)` | sigma_e | join `forecasts` (1-day-ahead: `target_date = made_on + 1`) to actual daily sales; stddev of `actual − predicted` |
| `StockOnOrder(product)` | stock position | `SUM(order_quantity)` of recommendations in status `ordered` |
| `LastActualLeadTimes(product, 3)` | lead-time learning | `actual_lead_days` of the 3 latest `received` rows |
| `SlowMoving(shop)` | dashboard | products with no sale for 28 days |

## 5. Migration conventions

- Tool: **goose** (SQL files). Files `db/migrations/00001_*.sql`, forward-only in practice, each with `-- +goose Up` and `-- +goose Down`.
- Typed Go data access: **sqlc** (`services/api/sqlc.yaml`, `make gen-sql`) generating `services/api/internal/platform/db/sqlc` over `pgx/v5`, with `db.NewPool` and `(*db.Store).WithTx(ctx, shopID, fn)` in `services/api/internal/platform/db/pool.go` enforcing positive `shopID` and transaction-local tenant context (`ADR-011`).
- One migration per logical change; never edit an applied migration.
- Seeds for demo and usability sessions live in `db/seeds/` (not migrations) and are created by epic E12.
- Money: `NUMERIC(14,2)` NGN. Quantities: `NUMERIC(12,3)` in base units (ADR-009).
