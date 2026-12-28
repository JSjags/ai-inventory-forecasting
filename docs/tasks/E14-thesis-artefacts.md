# E14 · Thesis artefacts and write-up

- **Track:** Thesis
- **Target:** Sprint 4 onward (4 Jan - Mar)
- **Traces to:** Chapter 4, Chapter 5, thesis 3.7.5
- **Depends on:** E05, E07, E10, E12, E13

**Goal.** Every number and figure in Chapter 4 comes from a script; the thesis stays consistent with what was built.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E14-S1 Report generation

*As the researcher, I rebuild every table and figure from saved CSVs.*

- [x] `make report` runs `python -m pipelines.report` and writes tables (Markdown/CSV/LaTeX-friendly) and figures to `reports/out/`
- [x] Includes MAE/RMSE tables, by horizon and family, Wilcoxon result, extraction tables, cost and latency, simulation tables and stock-over-time charts, Table 3.11 completed, SUS table with CI

## E14-S2 Thesis consistency pass

*As the researcher, I make the thesis match reality.*

- [ ] Update Table 3.1 and 3.2 (plan) if the schedule changed; update Table 3.7 and 3.8 with the DERIVED additions Jesse accepts (OPEN_QUESTIONS B3, B5, B7)
- [ ] Resolve every item in OPEN_QUESTIONS section A and flip `contracts/assumptions.yaml` statuses to `confirmed` with dates
- [ ] Re-check Chapter 4 numbers against `reports/runs/*.json`

## E14-S3 Chapter 4 draft, then Chapter 5

*As the researcher, I draft from the mapping.*

- [ ] Chapter 4 draft per THESIS_MAPPING.md outline by Sun 10 Jan; submit Mon 11 Jan
- [ ] Chapter 5 and final write-up by end of February (confirm the date with Miva)
- [ ] Update the defence deck and Q&A guide with real results before the defence

## Docs to update when this epic changes anything

- docs/THESIS_MAPPING.md
- README.md
