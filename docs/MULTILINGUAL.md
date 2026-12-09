# MULTILINGUAL

Source: thesis 1.2, 1.5, 2.1.3, 2.3.3-2.3.4, 3.4.1, 3.5.5, 3.6.2, 3.7.2, 3.9.

## 1. What "multilingual" means in this project

The title says multilingual; the **scope is English, Nigerian Pidgin (Naija) and notes that mix the two.** Yoruba, Hausa and Igbo input, voice input and messaging apps are **explicitly out of scope** (thesis 1.5, future work). Do not add them. The model, AfroXLMR-base, was pre-trained on 17 African languages including Nigerian Pidgin (Alabi et al., 2022, as cited in the thesis), which is why it can be extended later, but this project only trains and evaluates on English and Pidgin.

| Language group | Target notes (assumption A1) | Example |
|---|---|---|
| English | ~200 | "Sold 3 cartons of Indomie at 15k" |
| Nigerian Pidgin | ~200 | "I don sell 4 pack Peak milk, 2,500 each" |
| Mixed | ~100 | English product and units inside Pidgin syntax |

## 2. Where language matters in the system

| Stage | Language handling | Owner |
|---|---|---|
| Note entry (PWA) | trader chooses note type (sale, purchase, expense) and types free text in any of the three groups | `apps/web` |
| Extraction | token classification (BIO tags) with five entity types: ITEM, QTY, UNIT, PRICE, AMOUNT | `services/ml` |
| Post-processing | number words and shorthand to numbers ("2.5k" → 2,500; "half" → 0.5; "two thousand five hundred" → 2,500), unit mapping to a standard list, item text matched to the trader's products, missing totals or unit prices computed from other fields | Go API (production), Python (experiment scoring, **same rules**) |
| Matching | simple fuzzy text match against `products.name` and `products.aliases` | Go API |
| UI text | **English, plain wording** [design]. `users.preferred_language` (`en`/`pcm`) is stored for future use. A Pidgin UI is not in the thesis. | `apps/web` |
| Consent sheet | plain English, explained in Pidgin where needed (3.9): a research-process item, not an app feature | process |

The note *type* (sale, purchase, expense) is **not** tagged by the model; the trader picks it (3.5.5).

## 3. Annotation scheme (thesis 3.5.5, Table 3.10)

BIO tagging, first word B-, following words I-, other words O. Tool: Label Studio (free, open source).

| Entity | Meaning | Examples |
|---|---|---|
| ITEM | product name including brand | Peak milk, indomie, rice |
| QTY | number of units bought or sold | 4, two, half |
| UNIT | pack size or unit of measure | pack, carton, bag, crate |
| PRICE | price of one unit | 2,500 (in "2,500 each") |
| AMOUNT | total money paid or received | 10k, ₦10,000 |

Worked label: `I/O don/O sell/O 4/B-QTY pack/B-UNIT Peak/B-ITEM milk/I-ITEM ,/O 2,500/B-PRICE each/O`.

Guideline rules to write into `data/notes/ANNOTATION_GUIDELINES.md` (E06): currency sign or the word "naira" belongs to the PRICE or AMOUNT span; number words ("two") are QTY; a size that is part of a product name ("Peak milk 400g") stays inside ITEM; "each" and "per" are O. Pilot batch of 30 notes labelled by both annotators before the main labelling.

## 4. Models compared (Objective 3)

| Model | Role | Key settings |
|---|---|---|
| AfroXLMR-base + token-classification head | **deployed** extractor; runs on CPU in the ML service | AdamW, learning rate from {2e-5, 3e-5, 5e-5}, batch 16, up to 20 epochs, best validation F1, weight decay 0.01, linear schedule with 10% warm-up, max length 128 sub-word pieces, early stop after 3 epochs without improvement, 3 seeds (A8: 42, 43, 44), first-sub-word labelling |
| Prompted Gemini Flash (free tier) | **experiment only** comparison | temperature 0, structured JSON output, entity definitions + 5 worked training examples in the prompt, exact model version and test dates recorded; fallback is a small local model via Ollama, reported separately |

Both outputs are converted to BIO tags and scored in the same way (seqeval, entity-level P/R/F1, exact type and boundary match), overall (micro) and per entity type, per language group (English, Pidgin, mixed) and per source (synthetic, collected). Cost per 1,000 notes for the LLM uses Equation 3.7 at the provider's published paid-tier prices even if the run used the free tier; AfroXLMR cost is server time per 1,000 notes. Median and 95th percentile response time for both.

## 5. Data splitting rules specific to multilingual notes

70/15/15 into train/validation/test **by group**, balanced by source and language (StratifiedGroupKFold). A group is: all synthetic notes from one template, all collected notes from one trader, and each near-duplicate pair (Jaccard of word sets at least 0.8 after normalisation, A2). After splitting, assert no normalised test note appears in train. Test notes are not looked at during development.

## 6. Privacy rules for language data

Names, phone numbers, customer names and exact shop locations are removed before storage. Only synthetic notes and anonymised notes from consenting participants may be sent to Gemini (its free tier may use content to improve Google products, thesis 3.9). In the deployed prototype the LLM client is disabled, so traders' notes never leave the project server (NFR5).

## 7. Known limits to state in Chapter 4

Pidgin spelling is inconsistent because it has mostly been spoken; the notes set is small (about 500) and part synthetic, so it may not capture every way real traders write; results on Pidgin notes from the data set do not prove behaviour on all dialects.
