-- AI Inventory Forecasting: reference schema (DRAFT, PostgreSQL 17).
-- Source: thesis Table 3.7 + Sections 3.4.8, 3.4.11, 3.6.1, 3.6.3.
-- Items marked [DERIVED] are not in Table 3.7 but are required by another part of
-- Chapter 3; each is listed in docs/OPEN_QUESTIONS.md (section B).
-- Epic E01 turns this file into goose migrations under db/migrations/.

CREATE TABLE users (
    user_id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    name               TEXT        NOT NULL,
    phone              TEXT,
    email              TEXT,
    password_hash      TEXT        NOT NULL,                 -- bcrypt, cost from BCRYPT_COST (default 12)
    preferred_language TEXT        NOT NULL DEFAULT 'en'
                       CHECK (preferred_language IN ('en', 'pcm')),  -- 'pcm' = Nigerian Pidgin (ISO 639-3)
    created_at         TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT users_contact_present CHECK (phone IS NOT NULL OR email IS NOT NULL)   -- FR1
);
CREATE UNIQUE INDEX users_phone_uq ON users (phone) WHERE phone IS NOT NULL;
CREATE UNIQUE INDEX users_email_uq ON users (lower(email)) WHERE email IS NOT NULL;

CREATE TABLE shops (
    shop_id               BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    user_id               BIGINT  NOT NULL UNIQUE REFERENCES users (user_id) ON DELETE CASCADE,  -- one shop per user (3.4.8)
    name                  TEXT    NOT NULL,
    location              TEXT,
    restock_interval_days INTEGER NOT NULL DEFAULT 7 CHECK (restock_interval_days BETWEEN 1 AND 60),  -- R
    service_level         NUMERIC(4,3) NOT NULL DEFAULT 0.950
                          CHECK (service_level IN (0.900, 0.950, 0.975, 0.990)),  -- maps to z via contracts/restock_golden_cases.json [DERIVED: restricted set]
    timezone              TEXT    NOT NULL DEFAULT 'Africa/Lagos'                  -- [DERIVED] day boundaries for daily series
);

CREATE TABLE products (
    product_id            BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shop_id               BIGINT  NOT NULL REFERENCES shops (shop_id) ON DELETE CASCADE,
    name                  TEXT    NOT NULL,
    aliases               TEXT[]  NOT NULL DEFAULT '{}',              -- spellings/pidgin names for fuzzy match
    unit                  TEXT    NOT NULL,                           -- BASE unit: smallest unit sold (e.g. pack)
    purchase_unit         TEXT,                                       -- [DERIVED] unit orders are rounded up to (e.g. carton); NULL = base unit
    unit_conversions      JSONB   NOT NULL DEFAULT '{}'::jsonb,       -- {"carton": 12} = 1 carton = 12 base units
    cost_price            NUMERIC(14,2) NOT NULL CHECK (cost_price >= 0),     -- NGN per BASE unit [DERIVED decision, see OPEN_QUESTIONS B6]
    selling_price         NUMERIC(14,2) NOT NULL CHECK (selling_price >= 0),  -- NGN per BASE unit
    opening_stock         NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (opening_stock >= 0),  -- FR2 "opening stock" [DERIVED column]
    stock_on_hand         NUMERIC(12,3) NOT NULL DEFAULT 0 CHECK (stock_on_hand >= 0),  -- never negative (3.6.3); changed only by ledger events
    lead_time_days        INTEGER NOT NULL DEFAULT 2 CHECK (lead_time_days BETWEEN 1 AND 60),  -- L (entered value)
    expected_weekly_sales NUMERIC(12,3) CHECK (expected_weekly_sales IS NULL OR expected_weekly_sales >= 0),  -- cold start (3.6.1)
    created_at            TIMESTAMPTZ NOT NULL DEFAULT now(),
    archived_at           TIMESTAMPTZ
);
CREATE UNIQUE INDEX products_shop_name_uq ON products (shop_id, lower(name)) WHERE archived_at IS NULL;  -- 409 on duplicate name
CREATE INDEX products_shop_idx ON products (shop_id);

CREATE TABLE notes (
    note_id        BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    shop_id        BIGINT NOT NULL REFERENCES shops (shop_id) ON DELETE CASCADE,
    raw_text       TEXT   NOT NULL CHECK (length(btrim(raw_text)) > 0),
    note_type      TEXT   NOT NULL CHECK (note_type IN ('sale', 'purchase', 'expense')),
    extractor      TEXT   CHECK (extractor IN ('afroxlmr', 'manual')),       -- the LLM never runs in the deployed system (NFR5)
    extracted_json JSONB,                                                    -- spans + converted draft entries
    status         TEXT   NOT NULL DEFAULT 'pending'
                   CHECK (status IN ('pending', 'drafted', 'confirmed', 'discarded')),  -- 'drafted'/'discarded' [DERIVED]
    client_ref     TEXT   NOT NULL,                                          -- created on the phone; idempotency key (3.4.11)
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
    quantity         NUMERIC(12,3) CHECK (quantity > 0),                     -- as written, in `unit`
    unit             TEXT,
    quantity_base    NUMERIC(12,3) CHECK (quantity_base > 0),                -- converted to base unit [DERIVED column]
    unit_price       NUMERIC(14,2) CHECK (unit_price >= 0),
    amount           NUMERIC(14,2) NOT NULL CHECK (amount >= 0),
    transaction_date DATE   NOT NULL,
    created_at       TIMESTAMPTZ NOT NULL DEFAULT now(),
    -- sales/purchases need a product and quantities; expenses need neither [DERIVED rule]
    CONSTRAINT transactions_shape CHECK (
        (type = 'expense'  AND product_id IS NULL)
     OR (type <> 'expense' AND product_id IS NOT NULL AND quantity IS NOT NULL
                           AND unit IS NOT NULL AND quantity_base IS NOT NULL)
    )
);
CREATE INDEX transactions_series_idx ON transactions (product_id, transaction_date) WHERE type = 'sale';
CREATE INDEX transactions_shop_date_idx ON transactions (shop_id, transaction_date DESC);

-- [DERIVED] POST /stock-adjustments has no entity in Table 3.7.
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
    model_name      TEXT   NOT NULL,       -- average_to_date | seasonal_naive | lightgbm | prophet | expected_weekly (cold start)
    model_version   TEXT   NOT NULL,       -- [DERIVED] 3.6.1: "each saved forecast records the model name and version"
    made_on         DATE   NOT NULL,
    target_date     DATE   NOT NULL,
    predicted_units NUMERIC(12,3) NOT NULL CHECK (predicted_units >= 0),
    CONSTRAINT forecasts_uq UNIQUE (product_id, model_name, made_on, target_date),
    CHECK (target_date > made_on)
);
CREATE INDEX forecasts_error_idx ON forecasts (product_id, target_date);  -- joins to actual sales to compute sigma_e

CREATE TABLE restock_recommendations (
    recommendation_id BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    product_id        BIGINT NOT NULL REFERENCES products (product_id) ON DELETE CASCADE,
    lead_time_demand  NUMERIC(12,3) NOT NULL,    -- DL (Eq 2.7)
    safety_stock      NUMERIC(12,3) NOT NULL,    -- SS (Eq 2.8), rounded up to whole base units
    reorder_point     NUMERIC(12,3) NOT NULL,    -- ROP (Eq 2.9)
    stock_position    NUMERIC(12,3) NOT NULL,    -- I = on hand + on order
    order_quantity    NUMERIC(12,3) NOT NULL CHECK (order_quantity > 0),  -- base units, multiple of the purchase unit
    purchase_units    INTEGER NOT NULL CHECK (purchase_units > 0),        -- e.g. 4 cartons [DERIVED]
    estimated_cost    NUMERIC(14,2) NOT NULL,
    status            TEXT NOT NULL DEFAULT 'pending'
                      CHECK (status IN ('pending', 'ordered', 'received', 'dismissed')),   -- PATCH /recommendations/{id}
    limited_history   BOOLEAN NOT NULL DEFAULT false,   -- [DERIVED] dashboard flag, 3.6.3
    trigger           TEXT NOT NULL DEFAULT 'nightly' CHECK (trigger IN ('nightly', 'sale')),  -- [DERIVED]
    created_at        TIMESTAMPTZ NOT NULL DEFAULT now(),
    ordered_on        DATE,
    received_on       DATE,                                -- [DERIVED] with ordered_on gives actual lead time
    actual_lead_days  INTEGER GENERATED ALWAYS AS (received_on - ordered_on) STORED
);
-- at most one open recommendation per product: the pending row is recomputed in place,
-- an 'ordered' row counts toward stock position until it is received [DERIVED rule]
CREATE UNIQUE INDEX restock_open_pending_uq  ON restock_recommendations (product_id) WHERE status = 'pending';
CREATE UNIQUE INDEX restock_open_ordered_uq  ON restock_recommendations (product_id) WHERE status = 'ordered';

-- [DERIVED] 3.4.11: refresh token (30 days) is kept in an HTTP-only cookie; logout must revoke it.
CREATE TABLE refresh_tokens (
    token_id    UUID PRIMARY KEY,
    user_id     BIGINT NOT NULL REFERENCES users (user_id) ON DELETE CASCADE,
    token_hash  BYTEA  NOT NULL UNIQUE,         -- SHA-256 of the opaque token; never store the token
    created_at  TIMESTAMPTZ NOT NULL DEFAULT now(),
    expires_at  TIMESTAMPTZ NOT NULL,
    revoked_at  TIMESTAMPTZ
);

-- [DERIVED] 3.4.11: five failed logins within 15 minutes block the account for 15 minutes.
CREATE TABLE login_attempts (
    attempt_id   BIGINT GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    identifier   TEXT        NOT NULL,           -- lower-cased phone or email as typed
    succeeded    BOOLEAN     NOT NULL,
    attempted_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX login_attempts_idx ON login_attempts (identifier, attempted_at DESC);
