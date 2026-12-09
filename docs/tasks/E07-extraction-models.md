# E07 · Extraction models and /extract

- **Track:** ML
- **Target:** Sprints 2-3 (21 Dec - 3 Jan)
- **Traces to:** O3, FR4, NFR2, NFR5
- **Depends on:** E06 (frozen splits; can start on pilot data)

**Goal.** Fine-tuned AfroXLMR vs prompted Gemini scored on the same test notes, and AfroXLMR served by the ML service.

> If AfroXLMR is late: Go API and PWA continue against a mock `/extract`; the manual form is used in demos.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E07-S1 AfroXLMR fine-tuning

*As the researcher, I want the thesis training recipe, so that results are comparable and repeatable.*

- [ ] `pipelines/extraction/train.py` token classification on AfroXLMR-base, first-sub-word labelling, max length 128, AdamW, weight decay 0.01, linear schedule with 10% warm-up, batch 16, up to 20 epochs, early stop after 3 epochs without validation-F1 improvement
- [ ] Learning rate chosen from 2e-5, 3e-5, 5e-5 on validation F1; final setting trained with seeds 42, 43, 44 (A8); mean and spread of test F1 reported
- [ ] Colab/Kaggle notebook in `notebooks/` calls the script only; checkpoints resumable; saved with `save_pretrained` plus `labels.json` and `manifest.json` under `models/extract/v1/`

## E07-S2 LLM comparison

*As the researcher, I want the Gemini baseline run exactly as designed, so that the comparison answers the research question.*

- [ ] `pipelines/extraction/llm_gemini.py`: Gemini Flash free tier, entity definitions + 5 worked training examples in the prompt, structured JSON output, temperature 0; model version and dates logged
- [ ] Spans located in the original note and converted to BIO tags, scored identically (seqeval, exact type and boundary)
- [ ] Tokens in/out and latency per note logged; `cost.py` computes C1000 (Eq 3.7) at published paid-tier prices; Ollama fallback reported separately
- [ ] Runs only on synthetic and consented/anonymised notes; the client refuses to run unless `APP_ENV=experiment`

## E07-S3 Scoring

*As the researcher, I want every metric table from saved predictions, so that Chapter 4 is reproducible.*

- [ ] Predictions CSV per model; scores overall (micro), per entity type, per language, per source; error examples exported
- [ ] Median and p95 latency for both models on the same machine, hardware recorded

## E07-S4 Serve /extract

*As the Go API, I need a fast internal extraction endpoint, so that notes become drafts.*

- [ ] FastAPI `/extract` per `openapi.ml.yaml`; loads the model at start from the manifest; `/health` reports versions
- [ ] Requests without `X-Internal-Key` get 401 (TC13)
- [ ] NFR2 benchmark: single-note latency on the serving machine, median and p95, under 2 s target; record result honestly even if missed and note the mitigation (quantisation) in DECISIONS.md

## Docs to update when this epic changes anything

- docs/MULTILINGUAL.md
- docs/ML_PLAN.md
- docs/api/openapi.ml.yaml if the contract changed
