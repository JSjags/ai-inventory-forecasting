# reports/

Committed outputs that Chapter Four is built from. Everything here is produced by scripts, never typed by hand.

- `runs/<run_id>.json`: one record per experiment run (settings, date ranges, seeds, scores, git commit, library versions, data hash).
- `forecast/`, `extraction/`, `simulation/`, `usability/`, `annotation/`, `tests/`: raw CSV/JSON outputs (thesis 3.7.5). Usability CSVs hold participant codes only.
- `out/`: tables and figures rebuilt by `make report` (gitignored).
