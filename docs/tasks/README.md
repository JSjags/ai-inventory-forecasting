# Task backlog

One file per epic. Agents pick up epics in the order below, respecting **Depends on**. Tick boxes as stories complete. Dates are the targets from [ROADMAP.md](../ROADMAP.md).

| Order | Epic | Track | Target | Traces to | Depends on |
|---|---|---|---|---|---|
| E00 | [Repository, infrastructure and CI](E00-repo-infra.md) | Platform | Sprint 0 (9-13 Dec) | NFR8, O1 | none |
| E01 | [Database schema and migrations](E01-database.md) | Platform | Sprint 0 (9-13 Dec) | O1, NFR4, TR1, TR2 | E00 |
| E02 | [Authentication and shop settings](E02-auth-shop.md) | Platform | Sprints 0-1 (to 20 Dec) | FR1, NFR4, TR3, TR5 | E00, E01 |
| E03 | [Products and stock ledger](E03-products-stock.md) | Platform | Sprint 1 (14-20 Dec) | FR2, FR6, TR1, TR11 | E01, E02 |
| E04 | [Favorita data preparation and baseline](E04-favorita-baseline.md) | ML | Sprint 0 (9-13 Dec) | O2, FR7, TR10 | E00 (ml skeleton only) |
| E05 | [Prophet and LightGBM](E05-forecast-models.md) | ML | Sprints 1-3 (14 Dec - 3 Jan) | O2, FR7 | E04 |
| E06 | [Notes dataset and annotation](E06-notes-dataset.md) | Data/people | Sprints 0-2 (9-27 Dec) | O3, FR3, thesis 3.5.5, 3.9 | E00 (ml skeleton) |
| E07 | [Extraction models and /extract](E07-extraction-models.md) | ML | Sprints 2-3 (21 Dec - 3 Jan) | O3, FR4, NFR2, NFR5 | E06 (frozen splits; can start on pilot data) |
| E08 | [Notes API and confirmation](E08-notes-api.md) | Platform | Sprints 1-2 (14-27 Dec) | FR3, FR4, FR5, FR6, TR2, TR4, TR11 | E02, E03 (mock ML first; real after E07) |
| E09 | [Forecast service and nightly scheduler](E09-forecast-service-scheduler.md) | Platform + ML | Sprints 2-3 (21 Dec - 3 Jan) | FR7, TR4, TR7, TR9, TR12 | E03; E05 for the real model (seasonal naive works without it) |
| E10 | [Restock module and simulation](E10-restock.md) | Platform + ML | Sprints 2-4 (21 Dec - 10 Jan) | FR8, FR10, O4, TR8, TR11, TR12 | E03, E09 (naive forecast is enough to start); E05 selection for the simulation |
| E11 | [PWA: offline-first UI](E11-pwa.md) | Platform | Sprints 1-3 (14 Dec - 3 Jan) | FR1-FR10 (UI), NFR1, NFR3, NFR7 | E02 (auth), E03, E08 (against mock first) |
| E12 | [Integration, functional testing and deployment](E12-integration-deploy.md) | Platform | Sprint 3 (28 Dec - 3 Jan) | O1, NFR2, NFR6, NFR8, all TCs | E02-E11 |
| E13 | [Usability study (SUS)](E13-usability-study.md) | Data/people | Sprints 3-4 (28 Dec - 10 Jan) | O5, NFR1, TC14, thesis 3.7.4, 3.9 | E12; ethics approval from E06 |
| E14 | [Thesis artefacts and write-up](E14-thesis-artefacts.md) | Thesis | Sprint 4 onward (4 Jan - Mar) | Chapter 4, Chapter 5, thesis 3.7.5 | E05, E07, E10, E12, E13 |
| E15 | [Stretch (off by default)](E15-stretch.md) | Platform | After 11 Jan, only if all MVP and Chapter 4 items are done | thesis 1.5 (optional RAG), Jesse's interest in real-time | E10, E11, E12 |

## Parallel lanes (never two agents in the same directory)

| Lane | Directory owner | Epics in order |
|---|---|---|
| Platform | `services/api`, `db` | E00, E01, E02, E03, E08, E09 (Go parts), E10 (Go parts), E12 |
| Web | `apps/web` | E11 (after E02 contracts exist, works against mocks) |
| ML | `services/ml` | E04, E05, E07, E09 (Python parts), E10 (simulation) |
| Data/people | `services/ml/data/notes`, `docs/ethics` | E06, E13 (humans lead, agents draft) |
| Thesis | `docs`, `reports` | E14 |

## Story IDs and commits

Commit message format: `E08-S3: span conversion for 2.5k and half` (see AGENTS.md). One story, one commit where practical.
