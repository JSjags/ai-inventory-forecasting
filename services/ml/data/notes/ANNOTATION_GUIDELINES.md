# Multilingual Retail Note Annotation Guidelines (BIO Scheme)

**Project:** AI-Powered Multilingual Inventory Forecasting and Restock Recommendation System for Small Retail Businesses  
**Institution:** Miva Open University — BSc Computer Science (Final Year Project)  
**Researcher:** Jesse Abuaja  
**References:** Thesis Section 3.5.5, Table 3.10, Section 3.9; `docs/MULTILINGUAL.md` §3; `contracts/assumptions.yaml` (A1–A3)  
**Version:** `v1.0`

---

## 1. Purpose and Language Scope

These guidelines define how annotators label short retail transaction notes (sales, purchases, and expenses) for token-level Named Entity Recognition (NER) using **BIO tagging** in Label Studio.

### In-Scope Languages ONLY
- **English (`en`)** — e.g., *"Sold 3 cartons of Indomie at 15k"*
- **Nigerian Pidgin / Naija (`pcm`)** — e.g., *"I don sell 4 pack Peak milk, 2,500 each"*
- **Mixed English + Nigerian Pidgin (`mixed`)** — e.g., English product names and units inside Pidgin sentence structure

### Explicitly Out of Scope
- Do **not** include or annotate notes in Yoruba, Hausa, Igbo, or other languages (thesis Section 1.5, future work).
- Voice transcripts and WhatsApp/messaging exports are out of scope.
- The transaction **note type** (`sale`, `purchase`, `expense`) is chosen by the trader in the web app UI and is **NOT** tagged in BIO.

---

## 2. Privacy and Anonymisation Gate (Pre-Annotation Check)

Before any collected note enters Label Studio (thesis Section 3.9, `docs/SECURITY.md` S8):
- Remove all **customer names**, **supplier personal names**, **phone numbers**, **bank account details**, and **exact shop street addresses**.
- If an annotator spots any identifying personal detail in a note during labelling, **flag it immediately** for removal before continuing.

---

## 3. BIO Tagging Scheme & Entity Definitions (Thesis Table 3.10)

Every whitespace/punctuation token receives exactly one BIO tag:
- **`B-<ENTITY>`** — First token of an entity span
- **`I-<ENTITY>`** — Subsequent token(s) inside the same entity span (never starts a span)
- **`O`** — Outside any entity

There are **five (5) entity types** (`11` BIO tags total: `O` plus `B-`/`I-` for each entity):

| Entity | Meaning | Examples | Notes |
|---|---|---|---|
| **`ITEM`** | Product name, including brand, variant, and embedded pack weight/size | `Peak milk`, `Peak milk 400g`, `Indomie Super Pack`, `Golden Penny garri`, `Power Oil 5L` | Keep brand, flavour, and intrinsic size/weight inside `ITEM`. |
| **`QTY`** | Number of units bought, sold, or counted | `4`, `3`, `1.5`, `two`, `half`, `dozen` (when numeric count without another qty) | Includes digits, decimals, fractions, and English/Pidgin number words (`two`, `half`, `three`). |
| **`UNIT`** | Pack size or unit of measure | `pack`, `carton`, `bag`, `crate`, `sachet`, `tin`, `bottle`, `roll`, `keg`, `kg` | Plural and informal spellings (`packs`, `paks`, `karton`, `cartons`) still tag as `UNIT`. |
| **`PRICE`** | Price of **one single unit** | `2,500`, `₦1,200`, `N800`, `500 naira`, `2.5k` (in `"2.5k each"`) | Must clearly refer to per-unit price (e.g., followed by `"each"` / `"per carton"` / `"for one"`). |
| **`AMOUNT`** | **Total** money paid or received for the line or transaction | `10k`, `₦10,000`, `N15,000`, `25000 naira`, `two thousand five hundred` | Use when the figure represents the total paid/collected rather than a per-unit price. |

---

## 4. Hard Cases & Disambiguation Rules

Apply these tie-breaking rules consistently across every note:

1. **Currency Symbols and `"naira"` Stay INSIDE `PRICE` or `AMOUNT`**
   - Include `₦`, `N`, `NGN`, and trailing `"naira"` inside the `PRICE` or `AMOUNT` span.
   - Example: `₦10,000` → `B-AMOUNT`; `N` `2,500` → `B-PRICE I-PRICE`; `500` `naira` → `B-AMOUNT I-AMOUNT`; `15k` → `B-AMOUNT`.
2. **Per-Unit Markers (`"each"`, `"per"`, `"@"`, `"at"`, `"for"`, `"na"`) Are `O`**
   - Never include `"each"`, `"per"`, `"@"`, `"at"`, `"for"`, `"for one"`, `"per pack"`, or Pidgin copulas (`"na"`, `"be"`) inside `PRICE` or `AMOUNT`.
   - Example: `2,500/B-PRICE each/O` — NOT `2,500 each` as `PRICE`.
   - Example: `@/O 1,500/B-PRICE per/O pack/B-UNIT` (or when `"per pack"` specifies unit without an earlier unit, tag `pack` as `B-UNIT` and `per` as `O`).
3. **Number Words and Fractions Are `QTY`**
   - Words expressing quantity — `"one"`, `"two"`, `"three"`, `"four"`, `"five"`, `"half"`, `"quarter"` — are tagged `B-QTY` (and `I-QTY` for multi-word quantities like `"two and half"` → `two/B-QTY and/I-QTY half/I-QTY`).
   - Written-out monetary amounts (e.g., `"two thousand five hundred"` in `"paid two thousand five hundred for Milo"`) are `AMOUNT` (or `PRICE` if per-unit): `two/B-AMOUNT thousand/I-AMOUNT five/I-AMOUNT hundred/I-AMOUNT`.
4. **Size / Weight Part of a Product Name Stays Inside `ITEM`**
   - When a size or weight identifies the SKU itself rather than the transaction packaging unit, keep it inside `ITEM`.
   - Example: `"Sold 2 tins of Peak milk 400g at 1,800 each"` → `2/B-QTY`, `tins/B-UNIT`, `Peak/B-ITEM milk/I-ITEM 400g/I-ITEM`, `1,800/B-PRICE`, `each/O`.
   - Example: `"Bought 3 kegs Power Oil 5L for 36k"` → `3/B-QTY`, `kegs/B-UNIT`, `Power/B-ITEM Oil/I-ITEM 5L/I-ITEM`, `36k/B-AMOUNT`.
5. **`PRICE` vs `AMOUNT` Distinction**
   - Tag as **`PRICE`** when the note explicitly indicates a unit rate (`"each"`, `"per carton"`, `"for one"`, `"@ 1,200"`, `"one na 500"`).
   - Tag as **`AMOUNT`** when the figure is the total paid/collected (`"for 15k"`, `"total ₦12,000"`, `"all na 10k"`, `"I pay 25,000"`).
   - If a single unit is sold/bought (`QTY = 1`) and no per-unit cue (`"each"`/`"per"`) is present, e.g., `"Sold 1 bag rice 45k"`, tag `45k` as **`AMOUNT`** (total transaction amount).
   - If both unit price and total amount appear in the same note, tag both with their respective labels:
     - `"Sold 4 packs Gala at 1,200 each total 4,800"` → `1,200/B-PRICE`, `4,800/B-AMOUNT`.
6. **Multi-Item Notes**
   - Tag every item's entities independently in sequence; do not merge two different products into a single `ITEM` span.
   - Conjunctions (`"and"`, `"plus"`, `"with"`, `"&"`, `","`) between items are `O`.
7. **Expenses Without Inventory Quantities**
   - For shop expenses (e.g., `"Paid 5k for fuel"`, `"I spend ₦2,500 for shop transport"`), tag the expense subject (`fuel`, `shop transport`, `NEPA light`, `gen fuel`) as `ITEM` and the money spent as `AMOUNT`.
8. **Nigerian Pidgin Spelling Variants and Typos**
   - Nigerian Pidgin has no single rigid orthography (`don`/`dun`, `dey`, `abeg`, `karton`/`carton`, `paks`/`packs`, `indomi`/`indomie`, `garri`/`gari`, `suger`/`sugar`).
   - **Never edit or correct the raw note text** during annotation. Annotate the tokens exactly as written; downstream post-processing handles spelling and number normalisation.

---

## 5. Worked Examples (English, Nigerian Pidgin, Mixed)

### Example 1 — Nigerian Pidgin (Thesis Table 3.10 Reference Example)
> Text: `I don sell 4 pack Peak milk, 2,500 each`
>
> `I/O don/O sell/O 4/B-QTY pack/B-UNIT Peak/B-ITEM milk/I-ITEM ,/O 2,500/B-PRICE each/O`

### Example 2 — English (Sale with `k` Shorthand Total Amount)
> Text: `Sold 3 cartons of Indomie at 15k`
>
> `Sold/O 3/B-QTY cartons/B-UNIT of/O Indomie/B-ITEM at/O 15k/B-AMOUNT`

### Example 3 — English (Embedded Product Size Inside `ITEM` + Currency Sign in `PRICE`)
> Text: `Bought 6 tins Peak milk 400g @ ₦1,800 each`
>
> `Bought/O 6/B-QTY tins/B-UNIT Peak/B-ITEM milk/I-ITEM 400g/I-ITEM @/O ₦1,800/B-PRICE each/O`

### Example 4 — Nigerian Pidgin (Number Word Quantity + `"naira"` Inside `AMOUNT`)
> Text: `Customer carry half carton Milo for 12,500 naira`
>
> `Customer/O carry/O half/B-QTY carton/B-UNIT Milo/B-ITEM for/O 12,500/B-AMOUNT naira/I-AMOUNT`

### Example 5 — Mixed English & Pidgin (Multi-Item Sale)
> Text: `I sell two crates Malta Guinness 14k plus 5 sachets Omo detergent 500 each`
>
> `I/O sell/O two/B-QTY crates/B-UNIT Malta/B-ITEM Guinness/I-ITEM 14k/B-AMOUNT plus/O 5/B-QTY sachets/B-UNIT Omo/B-ITEM detergent/I-ITEM 500/B-PRICE each/O`

### Example 6 — Nigerian Pidgin (Purchase with Written-Out Amount)
> Text: `I buy 1 bag Golden Penny garri for two thousand five hundred`
>
> `I/O buy/O 1/B-QTY bag/B-UNIT Golden/B-ITEM Penny/I-ITEM garri/I-ITEM for/O two/B-AMOUNT thousand/I-AMOUNT five/I-AMOUNT hundred/I-AMOUNT`

### Example 7 — Expense Note (English / Pidgin)
> Text: `Spent ₦4,500 on gen fuel today`
>
> `Spent/O ₦4,500/B-AMOUNT on/O gen/B-ITEM fuel/I-ITEM today/O`

---

## 6. Pilot Protocol, Double-Annotation & Adjudication (E06-S2, E06-S5)

1. **Label Studio Setup**
   - Import `services/ml/data/notes/label_studio_config.xml` into a Label Studio project configured for word-level span selection (`ITEM`, `QTY`, `UNIT`, `PRICE`, `AMOUNT`).
2. **30-Note Pilot Batch (Before Main Labelling)**
   - Select a stratified pilot batch of **30 notes** covering English, Nigerian Pidgin, and Mixed notes (including multi-item notes, shorthand numbers, and expenses).
   - Both the **researcher** and the **second annotator** (Assumption `A3`) independently label all 30 pilot notes **blind** (without seeing each other's labels).
   - Run `python -m pipelines.notes.kappa` on the pilot exports to compute token-level Cohen's kappa (Equation 3.1) and entity-level F1, and generate the disagreement report.
   - Review every disagreement together, clarify any ambiguous boundary rule, and update this guidelines document (bumping the version) **before** starting main labelling.
3. **Main Labelling & 20% Blind Agreement Check**
   - The researcher labels 100% of the notes dataset (~500 notes; target A1: 200 English / 200 Pidgin / 100 Mixed).
   - The second annotator labels a **random 20% subset (~100 notes) blind**.
   - Measure inter-annotator agreement using `python -m pipelines.notes.kappa`:
     - **Target threshold:** token-level **Cohen's kappa ≥ 0.80** (thesis Section 3.5.5, Eq 3.1; Assumption A3).
     - Also record **entity-level micro-F1** (exact span and type match) between annotators.
     - If Cohen's kappa falls **below 0.80**, pause, inspect the disagreement report, refine the guidelines, and re-annotate ambiguous spans until agreement ≥ 0.80 (or document the exact score transparently in Chapter 4).
4. **Adjudication & Freezing the Gold Dataset**
   - Where annotators disagree, the researcher adjudicates the final gold label strictly following these guidelines.
   - Export the frozen gold splits (`train.jsonl`, `val.jsonl`, `test.jsonl`) via `python -m pipelines.notes.split_dataset` and record SHA-256 hashes in `services/ml/data/notes/MANIFEST.json`.
   - **Never inspect `test.jsonl` during model development or prompt engineering** (thesis Section 3.5.5, `ml-reproducibility.md`).
