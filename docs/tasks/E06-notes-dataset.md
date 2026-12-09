# E06 · Notes dataset and annotation

- **Track:** Data/people
- **Target:** Sprints 0-2 (9-27 Dec)
- **Traces to:** O3, FR3, thesis 3.5.5, 3.9
- **Depends on:** E00 (ml skeleton)

**Goal.** About 500 labelled English, Pidgin and mixed notes, split by group, with measured annotator agreement.

> Longest-lead epic. Human steps cannot be done by agents; agents draft guidelines, generator and scripts.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E06-S1 Ethics and recruitment pack

*As the researcher, I must have supervisor approval before contacting any participant (thesis 3.9).*

- [ ] `data/notes/INFORMATION_SHEET.md` (plain English, with a Pidgin explanation script) and `CONSENT_FORM.md` drafted
- [ ] Study design and consent form sent to Dr. Atanda Oladayo Gbenga; approval recorded in `docs/ethics/APPROVAL.md` with the date (Jesse sends it himself)
- [ ] Anonymisation procedure written down: names, phone numbers, customer names, exact shop locations removed before storage

## E06-S2 Annotation guidelines

*As an annotator, I want written rules with examples, so that labels are consistent.*

- [ ] `data/notes/ANNOTATION_GUIDELINES.md` defines ITEM, QTY, UNIT, PRICE, AMOUNT with examples and the hard cases (currency sign or 'naira' inside PRICE/AMOUNT; number words are QTY; size in product name stays in ITEM; 'each'/'per' are O)
- [ ] Label Studio project config in `data/notes/label_studio_config.xml` (token-level labels)
- [ ] Pilot batch of 30 notes labelled by both annotators; disagreements discussed; guidelines updated

## E06-S3 Synthetic generator and collection form

*As the researcher, I want templates that vary language, number formats and units, so that the dataset is rich and the collected share can be reported.*

- [ ] `pipelines/notes/generate.py` templates vary language (English/Pidgin/mixed), field order, number formats (2500, 2,500, 2.5k, two thousand five hundred), units (carton, pack, bag, crate, sachet), spelling variants, Nigerian provision-shop products; seeded
- [ ] Collection form (a simple page or a Google Form, Jesse decides) asks each trader for about ten recent notes; no personal data fields
- [ ] Target and report the collected share: at least one third (about 170) collected; top up with synthetic to reach 200/200/100 (A1)

## E06-S4 Normalise, dedupe, group split

*As the researcher, I want no near-copies across splits, so that test scores are honest.*

- [ ] Normalisation (lowercase, strip punctuation and spaces, numbers to placeholder); exact duplicates removed; Jaccard >= 0.8 pairs (A2) merged into one group
- [ ] Groups = same template, same trader, near-duplicate pair; `StratifiedGroupKFold` produces 70/15/15 balanced by source and language (about 350/75/75)
- [ ] Assertion script: no normalised test note appears in train; test notes not opened during development

## E06-S5 Labelling and agreement

*As the researcher, I want measured agreement, so that the labels can be trusted.*

- [ ] All notes labelled by the researcher; second annotator (A3) labels a random 20% blind
- [ ] `pipelines/notes/agreement.py` computes token-level Cohen's kappa (Eq 3.1, target above 0.80) and entity-level F1 between annotators
- [ ] Researcher decides final labels on disagreement using the guidelines; gold set frozen as JSONL with SHA-256 in `data/notes/MANIFEST.json`

## Docs to update when this epic changes anything

- docs/MULTILINGUAL.md
- docs/ML_PLAN.md
- docs/OPEN_QUESTIONS.md (A1-A3 decisions)
