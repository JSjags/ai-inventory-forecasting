# data/

Everything here except this file and `.gitkeep` is gitignored (Kaggle terms, size, privacy).

- `raw/`: Favorita CSVs from `make fetch-data` (needs a Kaggle token and accepted competition rules).
- `processed/`: `favorita_100.parquet`, split files, `MANIFEST.json` with hashes.
- `notes/`: synthetic and anonymised collected notes, annotation guidelines, Label Studio config, gold JSONL (the **guidelines and config are committed**; the notes themselves are not).
