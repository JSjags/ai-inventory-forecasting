-- +goose Up
-- Initial schema for AI Inventory Forecasting (PostgreSQL 17).
-- Derived directly from docs/schema/schema.draft.sql (thesis Table 3.7 + Sections 3.4.8, 3.4.11, 3.6.1, 3.6.3).

CREATE TABLE users (
    user_id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name               TEXT        NOT NULL,
    phone              TEXT,
    email              TEXT,
    password_hash      TEXT        NOT NULL,
    preferred_language TEXT        NOT NULL DEFAULT 'en'
                       CHECK (preferred_language IN ('en', 'pcm')),
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_contact_present CHECK (phone IS NOT NULL OR email IS NOT NULL)
);
CREATE UNIQUE INDEX users_phone_uq ON users (phone) WHERE phone IS NOT NULL;
CREATE UNIQUE INDEX users_email_uq ON users (lower(email)) WHERE email IS NOT NULL;

CREATE TABLE shops (
    shop_id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id               BIGINT  NOT NULL UNIQUE REFERENCES users (user_id) ON DELETE CASCADE,
    name                  TEXT    NOT NULL,
    location              TEXT,
    restock_interval_days INTEGER NOT NULL DEFAULT 7 CHECK (restock_interval_days BETWEEN 1 AND 60),
    service_level         NUMERIC(4,3) NOT NULL DEFAULT 0.950
                          CHECK (service_level IN (0.900, 0.950, 0.975, 0.990)),
    timezone              TEXT    NOT NULL DEFAULT 'Africa/Lagos'
);

CREATE TABLE products (
    product_id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shop_id               BIGINT  NOT NULL REFERENCES shops (shop_id) ON DELETE CASCADE,
    name                  TEXT    NOT NULL,
    aliases               TEXT[]  NOT NULL DEFAULT '{}',
    unit                  TEXT    NOT NULL,
    purchase_unit         TEXT,
    unit_conversions      JSONB   NOT NULL DEFAULT '{}'::jsonb,
    cost_price            NUMERIC(14,2) NOT NULL CHECK (cost_price >= 0),
    selling_price         NUMERIC(14,2) NOT NULL CHECK (selling_price >= 0),
    opening_stock         NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (opening_stock >= 0),
    stock_on_hand         NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (stock_on_hand >= 0),
    lead_time_days        INTEGER NOT NULL DEFAULT 2 CHECK (lead_time_days BETWEEN 1 AND 60),
    expected_weekly_sales NUMERIC(12,3) CHECK (expected_weekly_sales IS NULL OR expected_weekly_sales >= 0),
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    archived_at           TIMESTAMPTZ
);
CREATE UNIQUE INDEX products_shop_name_uq ON products (shop_id, lower(name)) WHERE archived_at IS NULL;
CREATE INDEX products_shop_idx ON products (shop_id);

CREATE TABLE notes (
    note_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shop_id        BIGINT NOT NULL REFERENCES shops (shop_id) ON DELETE CASCADE,
    raw_text       TEXT   NOT NULL CHECK (length(btrim(raw_text)) > 0),
    note_type      TEXT   NOT NULL CHECK (note_type IN ('sale', 'purchase', 'expense')),
    extractor      TEXT   CHECK (extractor IN ('afroxlmr', 'manual')),
    extracted_json JSONB,
    status         TEXT   NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'drafted', 'confirmed', 'discarded')),
    client_ref     TEXT   NOT NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    confirmed_at   TIMESTAMPTZ,
    CONSTRAINT notes_shop_client_ref_uq UNIQUE (shop_id, client_ref)
);
CREATE INDEX notes_shop_status_idx ON notes (shop_id, status, created_at DESC);

CREATE TABLE transactions (
    transaction_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shop_id          BIGINT NOT NULL REFERENCES shops (shop_id) ON DELETE CASCADE,
    product_id       BIGINT REFERENCES products (product_id),
    note_id          BIGINT REFERENCES notes (note_id),
    type             TEXT   NOT NULL CHECK (type IN ('sale', 'purchase', 'expense')),
    quantity         NUMERIC(12,3) CHECK (quantity > 0),
    unit             TEXT,
    quantity_base    NUMERIC(12,3) CHECK (quantity_base > 0),
    unit_price       NUMERIC(14,2) CHECK (unit_price >= 0),
    amount           NUMERIC(14,2) NOT NULL CHECK (amount >= 0),
    transaction_date DATE   NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT transactions_shape CHECK (
        (type = 'expense'  AND product_id IS NULL)
     OR (type <> 'expense' AND product_id IS NOT NULL AND quantity IS NOT NULL
                           AND unit IS NOT NULL AND quantity_base IS NOT NULL)
    )
);
CREATE INDEX transactions_series_idx ON transactions (product_id, transaction_date) WHERE type = 'sale';
CREATE INDEX transactions_shop_date_idx ON transactions (shop_id, transaction_date DESC);

CREATE TABLE stock_adjustments (
    adjustment_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shop_id           BIGINT NOT NULL REFERENCES shops (shop_id) ON DELETE CASCADE,
    product_id        BIGINT NOT NULL REFERENCES products (product_id),
    previous_quantity NUMERIC(12,3) NOT NULL,
    counted_quantity  NUMERIC(12,3) NOT NULL CHECK (counted_quantity >= 0),
    reason            TEXT,
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now()
);

CREATE TABLE forecasts (
    forecast_id     BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id      BIGINT NOT NULL REFERENCES products (product_id) ON DELETE CASCADE,
    model_name      TEXT   NOT NULL,
    model_version   TEXT   NOT NULL,
    made_on         DATE   NOT NULL,
    target_date     DATE   NOT NULL,
    predicted_units NUMERIC(12,3) NOT NULL CHECK (predicted_units >= 0),
    CONSTRAINT forecasts_uq UNIQUE (product_id, model_name, made_on, target_date),
    CHECK (target_date > made_on)
);
CREATE INDEX forecasts_error_idx ON forecasts (product_id, target_date);

CREATE TABLE restock_recommendations (
    recommendation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id        BIGINT NOT NULL REFERENCES products (product_id) ON DELETE CASCADE,
    lead_time_demand  NUMERIC(12,3) NOT NULL,
    safety_stock      NUMERIC(12,3) NOT NULL,
    reorder_point     NUMERIC(12,3) NOT NULL,
    stock_position    NUMERIC(12,3) NOT NULL,
    order_quantity    NUMERIC(12,3) NOT NULL CHECK (order_quantity > 0),
    purchase_units    INTEGER NOT NULL CHECK (purchase_units > 0),
    estimated_cost    NUMERIC(14,2) NOT NULL,
    status            TEXT NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending', 'ordered', 'received', 'dismissed')),
    limited_history   BOOLEAN NOT NULL DEFAULT false,
    trigger           TEXT NOT NULL DEFAULT 'nightly' CHECK (trigger IN ('nightly', 'sale')),
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    ordered_on        DATE,
    received_on       DATE,
    actual_lead_days  INTEGER GENERATED ALWAYS AS (received_on - ordered_on) STORED
);
CREATE UNIQUE INDEX restock_open_pending_uq ON restock_recommendations (product_id) WHERE status = 'pending';
CREATE UNIQUE INDEX restock_open_ordered_uq ON restock_recommendations (product_id) WHERE status = 'ordered';

CREATE TABLE refresh_tokens (
    token_id    UUID PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    token_hash  BYTEA  NOT NULL UNIQUE,
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL,
    revoked_at  TIMESTAMPTZ
);

CREATE TABLE login_attempts (
    attempt_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    identifier   TEXT        NOT NULL,
    succeeded    BOOLEAN     NOT NULL,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX login_attempts_idx ON login_attempts (identifier, attempted_at DESC);

-- +goose Down
DROP TABLE IF EXISTS login_attempts;
DROP TABLE IF EXISTS refresh_tokens;
DROP TABLE IF EXISTS restock_recommendations;
DROP TABLE IF EXISTS forecasts;
DROP TABLE IF EXISTS stock_adjustments;
DROP TABLE IF EXISTS transactions;
DROP TABLE IF EXISTS notes;
DROP TABLE IF EXISTS products;
DROP TABLE IF EXISTS shops;
DROP TABLE IF EXISTS users;
