# PRD: Product requirements

Product: AI-Powered Multilingual Inventory Forecasting and Restock Recommendation System for Small Retail Businesses.
Owner: Jesse Abuaja (Miva Open University, supervisor Dr. Atanda Oladayo Gbenga).
Source: thesis Sections 1.2-1.5, 3.3, 3.4.2 (Table 3.4), 3.4.3 (Table 3.5), 3.7 (Table 3.13). Requirement IDs FR1-FR10 and NFR1-NFR8 are the thesis's own and are traced to test cases TC1-TC14 in Chapter Four.

## 1. Problem and users

Many small Nigerian retailers restock from memory. One in four informal business owners keep no records and 38% of those who do keep them only in their heads (Moniepoint, 2025, as cited in thesis 1.2). Existing apps record what already happened, use English forms, and do not forecast or advise on quantities.

**Primary user:** a provision-shop trader on a low-cost Android phone, unreliable data, writes sales as short notes in English, Nigerian Pidgin, or a mix. **Secondary actors:** the scheduler (nightly run); the external LLM (experiment only). **Researcher user:** Jesse, who needs reproducible experiment outputs for Chapter Four.

## 2. Aim and objectives (thesis 1.3)

**Aim:** design, implement and evaluate an AI-powered multilingual inventory forecasting and restock recommendation system that lets small retailers record transactions in English or Nigerian Pidgin and receive demand forecasts and restock recommendations.

| # | Objective | Success criterion (Table 3.13) |
|---|---|---|
| O1 | Design the architecture (Next.js PWA, Go API, PostgreSQL, FastAPI ML) and document it with component and data-flow diagrams | Implemented system matches the design; all core functional requirements pass |
| O2 | Develop and compare seasonal naive, Prophet and LightGBM on Favorita (MAE, RMSE) | Chosen model beats seasonal naive on both MAE and RMSE |
| O3 | Build a labelled English/Pidgin notes set, fine-tune AfroXLMR for item/quantity/amount extraction, compare with a prompted LLM (entity-level P/R/F1, cost, response time) | Both scored on the same test notes; trade-offs reported |
| O4 | Build the restock module (SS, ROP, order quantity) and evaluate in simulation against a naive rule (stockout rate, fill rate) | Higher fill rate and lower stockout rate than the naive rule |
| O5 | Implement the complete system; functional testing and SUS usability test with small group of traders | Mean SUS at least 68 |

## 3. Scope

**In scope (MVP, thesis 3.2.4):** note entry with confirmation step and manual entry fallback; product and stock records; daily forecasts; restock list; dashboard. **Next:** AfroXLMR vs LLM comparison (answers a research question). **Dropped first if time runs short, in this order:** extra simulation scenarios; the censored-demand sensitivity run; visual polish.

**Out of scope (thesis 1.5, 1.6):** voice input; WhatsApp or Telegram; Yoruba, Hausa and Igbo (future work); mT5; real deployment to traders (controlled evaluation only); the RAG question-and-answer feature unless core is complete, and it is never evaluated.

## 4. Functional requirements (thesis Table 3.4)

| ID | Requirement | Objective | Epic | Tests |
|---|---|---|---|---|
| FR1 | Register and log in with phone number or email and a password | O5 (O1) | E02 | TC11, TC12 |
| FR2 | Add and edit products: name, unit, cost price, selling price, opening stock, supplier lead time | O5 (O1) | E03 | unit + e2e |
| FR3 | Accept a free-text sale, purchase or expense note in English or Nigerian Pidgin | O3 | E08 | TC1, TC5 |
| FR4 | Extract item, quantity, unit, unit price, total amount; match item to a product | O3 | E07, E08 | TC1, TC3, TC4 |
| FR5 | Show extracted fields for the trader to confirm or correct before saving | O3, O5 | E08, E11 | TC1, TC2 |
| FR6 | Update stock levels automatically after each confirmed sale or purchase | O4, O5 | E03, E08 | TC2, TC7 |
| FR7 | Produce daily demand forecasts per product | O2 | E04, E05, E09 | TC10 |
| FR8 | Calculate safety stock, reorder point, recommended order quantity; flag products to restock with estimated cost | O4 | E10 | restock unit test (worked example) |
| FR9 | Dashboard: stock levels, recent transactions, forecasts, restock recommendations | O5 | E11 | e2e |
| FR10 | Mark a recommendation as ordered; record delivery on arrival | O4 | E10, E11 | unit + e2e |

Mapping of FR to objective is derived (the thesis traces FRs to test cases, and objectives to measures in Table 3.13).

## 5. Non-functional requirements (thesis Table 3.5)

| ID | Quality | Requirement | Verification | Epic |
|---|---|---|---|---|
| NFR1 | Usability | Record a note in a few steps without training; mean SUS at least 68 | SUS sessions (TC14) | E11, E13 |
| NFR2 | Performance | Extraction of one note returns in under 2 s on the project server | latency benchmark (median and p95) on the host actually used | E07, E12 |
| NFR3 | Offline use | PWA opens and accepts notes offline, queues them, sends on reconnect | TC8, Playwright offline test | E11 |
| NFR4 | Security | Salted password hashes; HTTPS; each trader sees only own shop's data | TC11, TC12, tenancy tests | E02, E12 |
| NFR5 | Privacy | Traders' real notes are never sent to an external LLM in the deployed prototype | config test: LLM client disabled in deploy; no outbound LLM calls | E07, E12 |
| NFR6 | Cost | Free and open-source tools and free hosting; no licence costs | DEPLOYMENT.md cost table | E12 |
| NFR7 | Compatibility | Works on low-cost Android with current Chrome and on desktop browsers | manual device check + Lighthouse PWA audit | E11, E12 |
| NFR8 | Maintainability | Services separated, APIs documented so a model can be retrained or replaced | OpenAPI contract tests on both sides | E00, E12 |

## 6. Derived technical requirements (stated in Chapter 3 text but not numbered)

| ID | Requirement | Thesis ref |
|---|---|---|
| TR1 | Stock on hand never negative; a sale larger than stock returns 422 and offers a purchase or adjustment | 3.6.3, TC7 |
| TR2 | Idempotent note submission via `client_ref` | 3.4.11, TC6 |
| TR3 | Standard error JSON `{"error":{"code","message","details"}}` with codes 400/401/403/404/409/422/503/500 | 3.4.11 |
| TR4 | 5 s `/extract` and 2 min `/forecast` timeouts, one retry; manual-form and seasonal-naive fallbacks | 3.4.11, TC9, TC10 |
| TR5 | bcrypt cost 12; JWT 15 min; refresh 30 days in HTTP-only cookie; 5 failures in 15 min block for 15 min | 3.4.11 (assumed values A4-A7) |
| TR6 | ML service rejects requests without the shared internal key | 3.4.11, TC13 |
| TR7 | Cold-start rules by amount of sales history | 3.6.1 |
| TR8 | Lead-time learning: after 3 actual lead times, use max(entered, mean of last 3) rounded up | 3.6.3 |
| TR9 | Model release folders with a manifest; health check reports versions; previous version kept for rollback | 3.6.1 |
| TR10 | Every experiment run writes a JSON record (settings, date ranges, seed, scores, git commit); all Chapter 4 numbers reproducible from saved CSV outputs and repo scripts | 3.6.1, 3.7.5 |
| TR11 | Unit conversion to base unit before updating stock; order quantity rounded up to purchase unit | 3.6.3 |
| TR12 | Restock runs nightly and after every confirmed sale | 3.6.3 |

## 7. User stories (headline; detail in `docs/tasks/`)

- As a trader, I type "I don sell 4 pack Peak milk, 2,500 each", see Peak Milk / 4 / pack / ₦2,500 / ₦10,000, confirm, and my stock drops by 4.
- As a trader with no signal, I keep typing notes and they sync later without duplicates.
- As a trader, I open the dashboard in the morning and see "Buy 4 cartons of Peak milk (about ₦120,000)".
- As the researcher, I run one command and get the MAE/RMSE table, extraction F1 table, simulation table and the JSON run record that produced them.

## 8. Success metrics

| Metric | Target | Where measured |
|---|---|---|
| MAE and RMSE vs seasonal naive | both lower (Wilcoxon p below 0.05 on per-item MAE) | ML_PLAN.md section 6 |
| Cohen's kappa (20% double-labelled) | above 0.80 | ML_PLAN.md section 4 |
| Fill rate, stockout rate vs naive reorder rule | higher fill, lower stockout | RESTOCK_LOGIC.md section 6 |
| Functional test pass rate | all of Table 3.11 TC1-TC13 pass | TESTING_AND_EVALUATION.md |
| Mean SUS (5-10 traders) | at least 68, with 95% CI reported | TESTING_AND_EVALUATION.md |

## 9. Constraints and assumptions

Single developer (Jesse) with Antigravity agents. Free tools only. GPU only via free Colab/Kaggle. Fixed stack (never changed): Next.js PWA, Go with Chi, FastAPI, PostgreSQL. Assumed values awaiting confirmation are in `contracts/assumptions.yaml` and OPEN_QUESTIONS section A.
