# ARCHITECTURE

Source of truth: thesis Chapter 3, Sections 3.4.5 (architecture), 3.4.7 (activity and sequence), 3.4.9 (data flow), 3.4.10 (API) and 3.4.11 (authentication and failures). Where this file adds detail the thesis does not give, the line is tagged **[design]** and the choice is recorded in [DECISIONS.md](DECISIONS.md).

## 1. Architecture in one paragraph

A four-layer client-server system. The **Next.js PWA** (presentation) talks only to the **Go API** (application, Chi router). The Go API is the only component that writes to **PostgreSQL** (data) and the only caller of the **FastAPI ML service** (machine learning), which is not reachable from the internet and stores nothing. The restock formulas live in Go next to the stock data; forecasting and extraction models live in Python where the libraries are. If the ML service is down, notes can still be entered manually and the Go API computes a seasonal naive forecast itself.

## 2. System context (C4 level 1)

```mermaid
flowchart LR
    trader(["Trader<br/>(small shop owner, low-cost Android phone)"])
    supervisor(["Dr. Atanda Oladayo Gbenga<br/>(supervisor, sees demo and results)"])
    sys["AI Inventory Forecasting System<br/>PWA + APIs + database"]
    llm["External LLM (Gemini free tier)<br/>EXPERIMENT ONLY, never in the deployed system"]
    gpu["Free GPU notebooks<br/>(Colab / Kaggle)<br/>fine-tune AfroXLMR offline"]
    kaggle["Kaggle<br/>Favorita dataset"]
    trader -->|"notes, products, confirmations"| sys
    sys -->|"draft entries, dashboard, restock advice"| trader
    supervisor -.->|"reviews"| sys
    sys -.->|"extraction comparison runs (synthetic or consented notes only)"| llm
    gpu -.->|"trained model files"| sys
    kaggle -.->|"benchmark data (not used at runtime)"| sys
```

## 3. Containers (C4 level 2)

```mermaid
flowchart TB
    subgraph phone["Trader's phone or desktop browser"]
        pwa["Next.js PWA<br/>screens: note entry, confirm, products, dashboard<br/>service worker (app shell cache)<br/>IndexedDB outbox (queued notes)"]
    end
    subgraph host["Project server / Docker Compose network"]
        api["Go API (Chi)<br/>auth, products, stock ledger, notes,<br/>restock calculations, nightly scheduler,<br/>seasonal-naive fallback"]
        ml["FastAPI ML service (internal only)<br/>POST /extract, POST /forecast, GET /health<br/>loads AfroXLMR + forecast models at start"]
        db[("PostgreSQL<br/>users, shops, products, notes,<br/>transactions, forecasts, recommendations")]
        models[/"models/ (versioned)<br/>manifest.json per release"/]
    end
    pwa -->|"HTTPS, JSON, /api/v1, JWT"| api
    api -->|"SQL, one DB transaction per confirmed entry"| db
    api -->|"HTTP + X-Internal-Key<br/>5 s extract, 2 min forecast batch, 1 retry"| ml
    ml -.->|"reads at start-up"| models
```

| Container | Responsibility | Must NOT |
|---|---|---|
| `apps/web` Next.js PWA | UI, offline outbox, app-shell cache, token handling | talk to the ML service; compute restock numbers |
| `services/api` Go + Chi | the only writer to the DB; every rule that changes data; restock formulas; scheduler | import Python code; call the external LLM |
| `services/ml` FastAPI | extraction, forecasting, model loading and versioning | store data; be exposed publicly without the internal key |
| PostgreSQL | single source of truth; constraints as second line of defence | |

## 4. Component view of the Go API **[design]**

```mermaid
flowchart LR
    subgraph api["services/api"]
        http["internal/httpx<br/>router, middleware, error JSON"]
        auth["internal/auth<br/>register, login, JWT, refresh, lockout"]
        prod["internal/products"]
        notes["internal/notes<br/>submit, parse spans, fuzzy match, confirm"]
        stock["internal/stock<br/>ledger, adjustments, unit conversion"]
        restock["internal/restock<br/>DL, SS, ROP, Q, lead-time learning"]
        fc["internal/forecast<br/>series query, sigma_e, naive fallback"]
        sched["internal/scheduler<br/>nightly job"]
        dash["internal/dashboard"]
        mlc["internal/platform/mlclient<br/>timeouts, retry, internal key"]
        pg["internal/platform/db<br/>pgx pool, tx helper"]
    end
    http --> auth & prod & notes & stock & dash
    notes --> mlc
    notes --> stock
    stock --> restock
    sched --> fc --> mlc
    fc --> restock
    auth & prod & notes & stock & restock & fc & dash --> pg
```

## 5. Data flow: recording a note (thesis Figures 3.3 and 3.4)

```mermaid
sequenceDiagram
    autonumber
    actor T as Trader
    participant W as PWA
    participant A as Go API
    participant M as ML service
    participant D as PostgreSQL
    T->>W: choose Sale, type "I don sell 4 pack Peak milk, 2,500 each"
    W->>A: POST /api/v1/notes {client_ref, note_type, text} + JWT
    A->>D: INSERT note (status pending) ON CONFLICT (shop_id, client_ref) return original
    A->>M: POST /extract {text} + X-Internal-Key (5 s limit, 1 retry)
    alt extraction ok
        M-->>A: spans QTY 4, UNIT pack, ITEM Peak milk, PRICE 2,500
        A->>A: spans to numbers ("2.5k" to 2500), fuzzy match item, convert units
        A->>D: UPDATE note (status drafted, extracted_json)
        A-->>W: 200 draft entries (nothing saved yet)
        T->>W: confirm or correct fields
        W->>A: POST /api/v1/notes/{id}/confirm {entries}
        A->>D: BEGIN, lock product rows, INSERT transactions, UPDATE stock_on_hand, mark note confirmed, COMMIT
        A->>A: compare stock position with stored reorder point, recommend now if at or below
        A-->>W: new stock + any new recommendation
    else ML down after retry
        A-->>W: 503 (note stays pending)
        W->>T: open manual entry form with the note text
    end
```

## 6. Data flow: nightly forecast and restock (thesis 3.4.7, 3.4.9 processes 5.0 and 6.0)

```mermaid
sequenceDiagram
    autonumber
    participant S as Scheduler (Go)
    participant D as PostgreSQL
    participant M as ML service
    participant R as restock package (Go)
    S->>D: per shop: SUM(confirmed sales) per product per day, zero-filled, base unit
    S->>M: POST /forecast {horizon = max(L+R), series[]} (2 min limit, 1 retry)
    alt forecast ok
        M-->>S: values per product + method + model_version
        S->>D: INSERT forecasts (model_name, model_version, made_on, target_date)
    else ML failed or timed out
        S->>S: seasonal naive computed in Go, failure logged, previous forecasts kept
    end
    S->>D: sigma_e = stddev(actual - forecast_1_day_ahead) over last 28 days
    S->>R: calculate(DL, SS, ROP, I, Q) per product
    R->>D: upsert pending recommendation (or none if I above ROP)
    Note over D: dashboard reads the updated restock list next morning
```

## 7. Restock decision flow (thesis 3.6.3, six steps)

```mermaid
flowchart TD
    start(["Run: nightly OR after each confirmed sale"]) --> gate{"product has enough data?"}
    gate -->|"no figure and no sales"| nomsg["No recommendation.<br/>Dashboard: more sales needed"]
    gate -->|"yes"| s1["Step 1: read stock on hand, on-order, L, R, service level"]
    s1 --> s2["Step 2: DL = sum of daily forecasts over L days"]
    s2 --> s3["Step 3: SS = z x sigma_e x sqrt(L)<br/>(28-day sigma of sales until 28 days of errors exist)"]
    s3 --> s4["Step 4: ROP = DL + SS"]
    s4 --> s5["Step 5: I = stock on hand + stock on order"]
    s5 --> s6{"I <= ROP ?"}
    s6 -->|"no"| none["No order needed"]
    s6 -->|"yes"| q["Q = forecasts over L+R + z x sigma_e x sqrt(L+R) - I"]
    q --> small{"forecast over L+R below one purchase unit?"}
    small -->|"yes"| none
    small -->|"no"| round["Round UP to whole purchase units,<br/>cost = units x cost price"]
    round --> save["Save pending recommendation"]
```

## 8. Offline sync **[design]** (thesis 3.4.5, NFR3, TC6, TC8)

The thesis requires: the app opens offline (service worker), notes typed offline are stored in the browser, queued, and sent when the connection returns, exactly once and in order. Extraction needs the server, so an offline note is **queued as raw text**; the draft appears for confirmation after sync.

```mermaid
sequenceDiagram
    autonumber
    actor T as Trader
    participant UI as PWA UI
    participant Q as IndexedDB outbox
    participant SW as Service worker
    participant A as Go API
    T->>UI: type note while offline
    UI->>Q: put {client_ref (UUID), note_type, text, created_at, state queued}
    UI-->>T: "Waiting to sync" badge
    Note over SW,A: connection returns (online event, app focus, or Background Sync where supported)
    loop oldest first, one at a time
        Q->>A: POST /api/v1/notes (same client_ref)
        alt 200
            A-->>Q: draft entries
            Q->>UI: mark synced, add to "Needs confirmation" list
        else network error or 5xx
            Q->>Q: keep queued, back off, retry later (same client_ref makes retry safe)
        else 4xx
            Q->>UI: mark failed with message, trader edits or discards
        end
    end
    T->>UI: confirm draft (online)
    UI->>A: POST /api/v1/notes/{id}/confirm
```

```mermaid
stateDiagram-v2
    [*] --> queued: note saved on phone
    queued --> syncing: online and head of queue
    syncing --> synced: 200 draft returned
    syncing --> queued: network error or 5xx
    syncing --> failed: 4xx
    failed --> queued: trader edits and resubmits (new client_ref)
    failed --> [*]: trader discards
    synced --> confirmed: trader confirms
    synced --> [*]: trader discards
    confirmed --> [*]
```

Rules: the server dedupes on `UNIQUE(shop_id, client_ref)` and replays the original response; the client never deletes an outbox row until it has a 200; ordering is by `created_at` then `client_ref`; the dashboard is cached stale-while-revalidate for read-only offline use and labelled "last updated". Reads of products are cached so a trader can pick a product on the manual form offline; **confirming** a draft and **manual entries** also go through the outbox (`kind: manual_entry`, same idempotency key) **[design]**; see OPEN_QUESTIONS B9.

## 9. Cold-start forecast method per product (thesis 3.6.1)

```mermaid
stateDiagram-v2
    [*] --> NoData: product added
    NoData --> ExpectedWeekly: trader gave expected weekly sales
    NoData --> NoForecast: no figure given
    NoForecast --> AverageToDate: first sale recorded
    ExpectedWeekly --> AverageToDate: first sale recorded
    AverageToDate --> SeasonalNaive: one week of sales exists
    SeasonalNaive --> ChosenModel: eight weeks of sales exist
    ChosenModel --> ChosenModel: retrain weekly on the shop's own data
```

| Stage | Forecast | Safety stock |
|---|---|---|
| ExpectedWeekly | `expected_weekly_sales / 7` per day | sigma of daily sales unavailable, so at least one day's average sales, flagged "limited history" |
| NoForecast | none; dashboard says more sales are needed | none |
| AverageToDate | average daily sales so far | as above while under 14 days of sales |
| SeasonalNaive | same weekday last week (Eq 2.6, m = 7) | sigma of daily sales until 28 days of errors exist |
| ChosenModel | LightGBM or Prophet, whichever has the lowest test MAE and beat the baseline | z x sigma_e x sqrt(L) |

## 10. Security boundaries

| Boundary | Control | Spec |
|---|---|---|
| Browser to Go API | HTTPS only, JWT access token (15 min, A5), refresh token in HTTP-only cookie (30 days, A6), per-shop row filter on every query | SECURITY.md |
| Go API to ML service | private network or host-local; `X-Internal-Key` shared secret; reject without it (TC13) | SECURITY.md |
| ML service to external LLM | **disabled in deployment** (`LLM_COMPARISON_ENABLED=false`); experiments only, synthetic or consented notes only (NFR5, 3.9) | SECURITY.md |

## 11. Failure modes and degradation (thesis 3.4.11, 3.2.4)

| Failure | Behaviour | Test |
|---|---|---|
| `/extract` fails or exceeds 5 s | retry once, then 503, note stays `pending`, PWA opens manual form | TC9 |
| `/forecast` fails or exceeds 2 min | keep previous forecasts, seasonal naive computed in Go, log | TC10 |
| Duplicate submission | same `client_ref` returns the original result | TC6 |
| Sale larger than stock | 422, trader offered purchase or adjustment, stock never negative (DB CHECK as second guard) | TC7 |
| Phone offline | queue in IndexedDB, sync later, no duplicates | TC8 |
| Hosting not ready | demo from Docker Compose on a laptop | DEPLOYMENT.md |

## 12. Repo-to-architecture map

| Architecture element | Path |
|---|---|
| PWA | `apps/web` |
| Go API | `services/api` (`cmd/api`, `internal/*`) |
| ML service | `services/ml` (`app/` serving, `pipelines/` training and experiments) |
| Schema | `db/migrations` (draft DDL in `docs/schema/schema.draft.sql`) |
| Contracts | `docs/api/*.yaml`, `contracts/` |
| Compose and hosting | `infra/` |
