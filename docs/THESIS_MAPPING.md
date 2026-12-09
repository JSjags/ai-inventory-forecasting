# THESIS_MAPPING

Links every build artefact to the thesis so Chapter Four (implementation and results) and Chapter Five can be written from the repo. Chapter Four's section headings are **not** given in the document (3.10 says only that it "will present the implementation and the results of these evaluations"); the outline below is a proposal for Jesse to adapt to Miva's template.

## 1. Proposed Chapter Four outline

| Section | Content | Artefacts |
|---|---|---|
| 4.1 Introduction | what was built, in which order, what changed from the plan | ROADMAP.md, sprint review notes `docs/sprints/` |
| 4.2 Implementation | | |
| 4.2.1 Environment and set-up | tools, versions, Compose, repo layout | README.md, `infra/`, `Makefile`, lockfiles |
| 4.2.2 Database | schema as built | `db/migrations`, DATA_MODEL.md, ERD |
| 4.2.3 Go API | endpoints, auth, errors, ledger | `services/api`, `docs/api/openapi.api.yaml`, Table 3.8 as built |
| 4.2.4 ML service | `/extract`, `/forecast`, `/health`, model loading and versions | `services/ml/app`, `openapi.ml.yaml`, model manifests |
| 4.2.5 PWA | screens, offline queue, install | `apps/web`, screenshots |
| 4.2.6 Restock module | six steps in code, worked example as unit test | `services/api/internal/restock`, RESTOCK_LOGIC.md |
| 4.3 Data | Favorita subset, notes dataset, agreement | ML_PLAN.md, `reports/annotation/agreement.json`, dataset statistics |
| 4.4 Forecasting results (O2) | Table of MAE/RMSE, by horizon and family, Wilcoxon | `reports/forecast/*`, figures |
| 4.5 Extraction results (O3) | P/R/F1 tables, cost, latency, error examples | `reports/extraction/*` |
| 4.6 Restock simulation results (O4) | fill rate, stockout rate, stock held, scenarios | `reports/simulation/*` |
| 4.7 Functional testing (O1) | Table 3.11 completed | `reports/tests/functional_results.csv` |
| 4.8 Usability (O5) | SUS scores, CI, task completion and time | `reports/usability/participants.csv` |
| 4.9 Discussion | against baselines, trade-offs, threats to validity | all of the above + OPEN_QUESTIONS resolutions |
| 4.10 Summary | | |

Chapter Five (proposed): conclusions per objective, contributions, limitations (Favorita to Nigeria transfer; censored demand; small and partly synthetic notes set; controlled evaluation only), recommendations and future work (Yoruba/Hausa/Igbo, voice, WhatsApp/Telegram, retraining on shop data, probabilistic forecasts).

## 2. Thesis section to repo artefact

| Thesis | Topic | Repo location |
|---|---|---|
| 1.3 | Aim and objectives O1-O5 | PRD.md section 2 |
| 1.5 | Scope, optional RAG Q&A | PRD.md section 3, `docs/tasks/E15-stretch.md` |
| 1.6 | Limitations | ML_PLAN.md, RESTOCK_LOGIC.md section 6 |
| 2.2.1, 2.2.7 | ROP, SS, order-up-to | RESTOCK_LOGIC.md |
| 2.2.6 | MAE, RMSE, seasonal naive | ML_PLAN.md sections 3, 6 |
| 3.2.2-3.2.4 | Agile model, plan, scope control | ROADMAP.md |
| 3.3.4 | Existing vs proposed system | PRD.md section 1 |
| 3.4.2, 3.4.3 | FR1-FR10, NFR1-NFR8 | PRD.md sections 4-5 |
| 3.4.4 | Hardware | DEPLOYMENT.md, ML_PLAN.md section 7 |
| 3.4.5 | Architecture, Figure 3.1 | ARCHITECTURE.md sections 1-4 |
| 3.4.6, 3.4.7 | Use cases, activity, sequence (Figures 3.2-3.4) | ARCHITECTURE.md sections 5, 6 |
| 3.4.8 | Database, ERD, Table 3.7 | DATA_MODEL.md, `docs/schema/schema.draft.sql` |
| 3.4.9 | DFD levels 0 and 1 (Figures 3.6, 3.7) | ARCHITECTURE.md sections 2, 6 |
| 3.4.10 | API, Table 3.8 | `docs/api/*.yaml` |
| 3.4.11 | Auth, errors, failures | SECURITY.md, ARCHITECTURE.md section 11 |
| 3.5.1-3.5.4 | Favorita subset, cleaning, split, features | ML_PLAN.md sections 2-3 |
| 3.5.5 | Notes dataset, BIO, kappa | MULTILINGUAL.md, ML_PLAN.md section 4 |
| 3.6.1 | Forecasting models, cold start, model saving | ML_PLAN.md sections 3, 5; ARCHITECTURE.md section 9 |
| 3.6.2 | AfroXLMR, Gemini, post-processing | MULTILINGUAL.md section 4 |
| 3.6.3 | Restock logic, worked example, edge cases | RESTOCK_LOGIC.md |
| 3.7.1-3.7.3 | Evaluation of forecasting, extraction, simulation | TESTING_AND_EVALUATION.md section 3 |
| 3.7.4 | Functional tests, SUS | TESTING_AND_EVALUATION.md sections 1-2 |
| 3.7.5 | Metric tables and CSV outputs (Table 3.12) | ML_PLAN.md section 6; `reports/` |
| 3.8 | Tools, Table 3.14 | DECISIONS.md, README.md |
| 3.9 | Ethics | SECURITY.md section 2, `docs/tasks/E06`, `E13` |

## 3. Equation to code

| Eq | Meaning | Code home |
|---|---|---|
| 2.4, 2.5 | MAE, RMSE | `services/ml/pipelines/metrics.py` |
| 2.6 | seasonal naive | `services/ml/app/forecast/seasonal_naive.py` and `services/api/internal/forecast/naive.go` (must agree) |
| 2.7-2.10 | DL, SS, ROP, Q | `services/api/internal/restock` and `services/ml/pipelines/simulation/policy.py` |
| 3.1 | Cohen's kappa | `services/ml/pipelines/notes/agreement.py` |
| 3.2 | Prophet decomposition | Prophet library, settings in `pipelines/forecasting/prophet_run.py` |
| 3.3 | naive reorder rule | `services/ml/pipelines/simulation/naive_policy.py` |
| 3.4-3.6 | precision, recall, F1 | seqeval in `pipelines/extraction/score.py` |
| 3.7 | cost per 1,000 notes | `pipelines/extraction/cost.py` |
| 3.8, 3.9 | fill rate, stockout rate | `pipelines/simulation/metrics.py` |
| 3.10 | SUS score, CI | `pipelines/usability/sus.py` |

(Those code paths are the planned homes; the files do not exist yet.)

## 4. Figures and tables Chapter Four will need

1. Architecture as built (re-draw from ARCHITECTURE.md section 3).
2. Sequence diagram for recording a note (section 5).
3. ERD as built (DATA_MODEL.md).
4. Table 3.8 as built (generate from `openapi.api.yaml`).
5. Screenshots: note entry, confirmation, dashboard with restock list, offline "waiting to sync".
6. Tables: forecasting MAE/RMSE; extraction P/R/F1 by entity, language, source; cost and latency; simulation fill/stockout/stock/orders by scenario; Table 3.11 completed; SUS per participant with mean and 95% CI.
7. Charts: MAE by horizon day; stock-over-time for 2-3 items under both policies.

## 5. Facts that must stay consistent across thesis, deck, Q&A guide and repo

Stack: Next.js PWA, Go (Chi), FastAPI, PostgreSQL. Restock example: Peak milk, L=2, R=7, z=1.65, σe=2, 12 packs per carton, ROP 14, order 43.9 packs → 4 cartons = ₦120,000. SUS target 68. Split dates in ML_PLAN.md section 2.2. Languages: English, Nigerian Pidgin, mixed only.
