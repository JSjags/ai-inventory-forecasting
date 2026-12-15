# Anonymisation and Data-Handling SOP

**Project:** AI-Powered Multilingual Inventory Forecasting and Restock Recommendation System for Small Retail Businesses  
**Researcher:** Jesse Abuaja (BSc Computer Science, Miva Open University)  
**Supervisor:** Dr. Atanda Oladayo Gbenga  
**Traces to:** Thesis Section 3.9, NFR5, `docs/SECURITY.md` §2, `docs/MULTILINGUAL.md` §6, `docs/tasks/E06-notes-dataset.md` (E06-S1), `docs/tasks/E13-usability-study.md`  
**Legal Framework:** Nigeria Data Protection Act (NDPA) 2023 (Federal Republic of Nigeria, 2023)

---

## 1. Purpose and Scope

This Standard Operating Procedure (SOP) defines the mandatory steps for anonymising, storing, auditing, sharing, and deleting all human-participant data collected for this project:

1. **Phase 1 (E06):** Everyday retail transaction notes (~10 notes per participating trader in English, Nigerian Pidgin, or mixed English/Pidgin).
2. **Phase 2 (E13):** Usability evaluation data (task completion, task timing, participant comments, and 10-item System Usability Scale [SUS] responses).

### Mandatory Gate Before Any Contact
> **No participant may be approached and no data may be collected until Dr. Atanda Oladayo Gbenga has reviewed and approved the study design, `INFORMATION_SHEET.md`, and `CONSENT_FORM.md`, and that approval is recorded with the date in `docs/ethics/APPROVAL.md`.**

---

## 2. NDPA 2023 Principles Applied

| NDPA 2023 Principle | Concrete Control in This Project |
|---|---|
| **Lawfulness & Transparency** | Written/oral informed consent recorded before collection; plain-English information sheet with Nigerian Pidgin oral explanation script; explicit disclosure of Gemini free-tier terms. |
| **Purpose Limitation** | Data used strictly for evaluating multilingual note extraction (O3) and prototype usability (O5) for this BSc project (plus post-assessment retention of anonymised notes **only** where separately consented). |
| **Data Minimisation** | Collection form has **no personal data fields**; only ~10 sample notes and coded usability metrics are collected; demo shop data is used during usability sessions. |
| **Integrity & Confidentiality** | Direct and indirect identifiers stripped **before** storage; participant code mapping stored separately in password-protected / locked storage; collected notes gitignored and never pushed to public repos. |
| **Storage Limitation** | Raw unscrubbed intake files deleted immediately after anonymisation; all study data permanently deleted after Miva assessment except anonymised notes with explicit retention consent. |

---

## 3. Storage Architecture and Separation of Keys

Identity records and research data **must never live in the same folder or repository**.

| Store | Contents | Location & Access | Git Status |
|---|---|---|---|
| **1. Identity & Consent Store** | Signed `CONSENT_FORM.md` copies (paper or scanned PDF) and the **Participant Code Key** (`participant_code_key` mapping `P01` ↔ name, contact info for withdrawal requests, and consent flags). | Encrypted / password-protected folder outside the Git repo (e.g., encrypted local volume / password-protected archive) and locked physical folder for paper forms. Accessible only to Jesse Abuaja (and Dr. Atanda Oladayo Gbenga if required for academic audit). | **NEVER in Git** |
| **2. Staging Quarantine (Temporary)** | Raw incoming notes exported from the collection form or transcribed from handwritten sheets **prior to scrubbing**. | Password-protected temporary local folder outside the Git repo. Deleted immediately after Step 6 below. | **NEVER in Git** |
| **3. Research Notes Dataset** | **Anonymised** collected notes (plus synthetic notes), keyed by participant code only (`P01`, `P02`, …) for `StratifiedGroupKFold` group splitting (`docs/MULTILINGUAL.md` §5), with boolean consent flags (`gemini_consent`, `retain_after_assessment`). | `services/ml/data/notes/` on password-protected researcher machine. | **Gitignored** (per `services/ml/data/README.md`; only guidelines/config/templates are committed) |
| **4. Usability Evaluation Data** | Coded task completion, timings, scrubbed comments, and SUS item scores. | `reports/usability/participants.csv` (participant codes only; zero PII). | Aggregate / coded research output |

---

## 4. Participant Coding Rules

1. Assign each participant a sequential, zero-padded, non-meaningful code: `P01`, `P02`, `P03`, …
2. **Never encode** initials, shop names, market/city names, phone digits, or birthdates into a participant code.
3. Record the code on the signed `CONSENT_FORM.md` and in the separate password-protected **Participant Code Key** along with the two optional consent flags (`gemini_consent`, `retain_after_assessment`).
4. Use only the participant code (`P01`, …) on note intake records (for trader-level group splitting in E06-S4), Label Studio metadata, and `reports/usability/participants.csv`.

---

## 5. Step-by-Step Anonymisation Procedure (Phase 1 Notes)

Every collected note **must** pass Steps 1–6 before entering `services/ml/data/notes/`.

### Step 1: Collect with Minimal Data
- Use a collection form (or paper sheet) with **no personal data fields** (no name, phone number, email, or shop address field), carrying only the assigned **Participant Code**.
- Remind each participant verbally not to include customer names, phone numbers, or shop addresses in their notes.

### Step 2: Quarantine Raw Intake
- Save incoming responses into the password-protected **Staging Quarantine** folder outside the repository.
- Never point any ML script, Label Studio project, or API client at the quarantine folder.

### Step 3: Manual Line-by-Line PII Scrubbing
Inspect every note word-by-word and apply the following rules **before storage**:

| Category | Examples to Detect | Required Action |
|---|---|---|
| **Personal / Trader Names** | "Alhaji Musa", "Mama Ngozi", "Chinedu", "Iya Bola", "Bro Emeka" | Remove the name completely. |
| **Customer & Supplier Names** | "sold to Emeka", "credit for Mrs Ade", "bought from Baba Tunde" | Strip the person reference while keeping the transaction structure (e.g., *"Sold 2 bags of rice to Emeka at 75k"* → *"Sold 2 bags of rice at 75k"*). |
| **Phone Numbers & Digital Handles** | `080...`, `081...`, `070...`, `090...`, `091...`, `+234...` (with or without spaces/hyphens), email addresses, WhatsApp/social handles | Delete completely. |
| **Exact Shop Names & Locations** | Shop names ("Grace Provision Store"), street addresses, stall/shop numbers, specific plazas, or identifying neighbourhood/market names | Delete completely. |
| **Financial / Payment Identifiers** | 10-digit NUBAN bank account numbers, transfer reference codes, POS terminal IDs, bank/fintech account holder names (e.g., OPay/Palmpay/Moniepoint sender names) | Delete completely. |
| **Indirect Identifiers** | Unusual details or local landmarks that could single out a specific shop or person | Remove or generalise. If removing the identifier makes the note unusable or meaningless, **discard the entire note**. |

**Preservation Rule:** Keep the transaction entities needed for research (`ITEM`, `QTY`, `UNIT`, `PRICE`, `AMOUNT`) and the trader's natural English, Nigerian Pidgin, or mixed phrasing intact. Do not "correct" natural Pidgin grammar or spelling.

### Step 4: Automated Secondary Scan
Run a secondary pattern scan over the scrubbed staging file before moving it into `services/ml/data/notes/` to catch anything missed by eye:
- **Phone numbers:** `(?:\+?234|0)[\s\-]?[789][01]\d[\s\-]?\d{3,4}[\s\-]?\d{3,4}`
- **10-digit numbers (potential NUBAN account numbers):** `\b\d{10}\b`
- **Emails / handles:** `@\S+`
- **Keyword review list (case-insensitive):** `alhaji`, `alhaja`, `mama`, `baba`, `iya`, `chief`, `mr`, `mrs`, `miss`, `bro`, `sis`, `street`, `road`, `rd`, `avenue`, `close`, `plaza`, `stall`, `shop`, `junction`, `market`, `transfer from`, `sent by`, `paid by`, `acct`, `account`, `opay`, `palmpay`, `moniepoint`

Every match must be manually reviewed and resolved (either scrubbed or confirmed to be a generic product/unit word, e.g., a product brand name).

### Step 5: Attach Consent Flags and Move to `services/ml/data/notes/`
Store each verified anonymised note in JSONL format with explicit consent metadata derived from the participant's signed `CONSENT_FORM.md`:

```json
{
  "note_id": "col_0001",
  "participant_code": "P01",
  "source": "collected",
  "language": "pidgin",
  "text": "I don sell 4 pack Peak milk, 2,500 each",
  "gemini_consent": false,
  "retain_after_assessment": false
}
```

- **Fail-safe default:** Both `gemini_consent` and `retain_after_assessment` **default to `false`**. Set either field to `true` **only** when the corresponding **YES** box is clearly ticked on the participant's signed `CONSENT_FORM.md`.

### Step 6: Destroy Raw Staging Copy
Immediately and permanently delete the raw unscrubbed intake file from the Staging Quarantine folder (and empty trash / delete temporary form export copies) once the anonymised notes are verified and saved in `services/ml/data/notes/`.

### Step 7: Sharing with the Second Annotator (E06-S2 / E06-S5)
- The second annotator (for the 30-note pilot and random 20% blind agreement sample) receives **only** the scrubbed note text and `note_id` — never raw intake files, never the Participant Code Key, and never consent forms.
- Transfer the blind sample via a password-protected file or private Label Studio instance, and ask the second annotator to delete their local copy once agreement scoring (`pipelines/notes/agreement.py`) is complete.

---

## 6. Verification Checklists

### Checklist A — Before Any Note Enters `services/ml/data/notes/`
- [ ] Supervisor approval is documented with date in `docs/ethics/APPROVAL.md`.
- [ ] Signed `CONSENT_FORM.md` is filed in the separate Identity & Consent Store for this `participant_code`.
- [ ] Manual line-by-line review completed: zero personal/trader names, customer/supplier names, phone numbers, emails, payment/account details, or exact shop names/addresses remain.
- [ ] Automated regex + keyword scan run with zero unresolved hits.
- [ ] Record uses `participant_code` only (no real name in content or filename).
- [ ] `gemini_consent` and `retain_after_assessment` flags verified against the signed consent form (default `false`).
- [ ] Raw/unscrubbed staging file permanently deleted.

### Checklist B — Before Any Note Is Sent to the Offline Gemini (Free Tier) Comparison Experiment
- [ ] Experiment runs **strictly offline** (`APP_ENV=experiment`, `LLM_COMPARISON_ENABLED=true` locally — **never** enabled in deployed/production mode, per `docs/SECURITY.md` §2 and NFR5).
- [ ] Experiment loader programmatically enforces: `(source == "synthetic") OR (source == "collected" AND gemini_consent == true)`.
- [ ] Outgoing API payload sends **only the anonymised note text** (never `participant_code`, never metadata, never consent records).
- [ ] Pre-flight spot-check of the filtered dataset confirms zero non-consenting participant notes and zero PII.
- [ ] Run record logs exact Gemini model version, test date(s), and note counts (synthetic vs. consenting collected).

### Checklist C — Before Usability Session Data Enters `reports/usability/participants.csv`
- [ ] Signed `CONSENT_FORM.md` is on file in the separate Identity & Consent Store for the participant code.
- [ ] Session used the pre-loaded **demo shop** (no real shop financials or customer data entered).
- [ ] `participants.csv` records participant code, task completion, task times, and SUS scores only — zero personal names or contact details.
- [ ] Free-text participant comments have been reviewed and scrubbed of any names, shop names, or exact locations.

---

## 7. Handling Withdrawal Requests

If a participant contacts the researcher to withdraw at any point:
1. Locate their `participant_code` in the separate password-protected **Participant Code Key**.
2. Permanently delete all notes linked to that `participant_code` from `services/ml/data/notes/` (including any train/val/test splits and Label Studio exports) and/or delete their row from `reports/usability/participants.csv`.
3. If the dataset has not yet been frozen for final training/evaluation, regenerate splits (`E06-S4`) and `MANIFEST.json`.
4. Remove the participant's identity record from the Participant Code Key and destroy/delete their signed consent form.
5. Confirm deletion to the participant. *(If withdrawal occurs after final thesis submission, inform the participant transparently that already-submitted aggregate statistics cannot be altered, while confirming that all stored individual records linked to their code have been deleted.)*

---

## 8. Retention and Post-Assessment Deletion Schedule

Aligned with **thesis Section 3.9** and **NDPA 2023** storage-limitation requirements:

| Artefact | Storage Location | Retention Period | Action After Project Assessment (`[Insert Expected Assessment Completion Date]`) |
|---|---|---|---|
| **Raw / unscrubbed intake notes** | Temporary password-protected staging | Same day only | Deleted immediately after Step 6 anonymisation verification. |
| **Signed consent forms & Participant Code Key** | Separate locked / password-protected store (outside Git) | Until Miva Open University final assessment and grading completes (`[Insert Expected Assessment Completion Date]`, plus any required institutional audit window: `[Insert Window or "None"]`) | Permanently deleted (digital files securely erased; paper forms shredded). |
| **Collected anonymised notes (`retain_after_assessment == false`)** | `services/ml/data/notes/` (password-protected, gitignored) | Until project assessment completes | Permanently deleted from local storage, backups, and Label Studio. |
| **Collected anonymised notes (`retain_after_assessment == true`)** | `services/ml/data/notes/` (password-protected) | May be retained after assessment for future academic research/benchmarking | Strip or re-randomise `participant_code` after the Participant Code Key is destroyed so records are irreversibly anonymised with no link to any person. |
| **Synthetic notes** | `services/ml/data/notes/` | Ongoing (no human participant data) | May be retained. |
| **Usability session sheets, timing logs, & individual `participants.csv` rows** | Password-protected storage | Until project assessment completes | Permanently deleted after assessment completes; only aggregate statistics remain in the thesis. |

---

## 9. Post-Assessment Deletion Log *(Completed by Researcher After Assessment)*

| Date | Artefact Deleted | Consent Check / Scope | Deletion Method | Verified By |
|---|---|---|---|---|
| `[YYYY-MM-DD]` | Signed consent forms & Participant Code Key | All participants | Secure delete / paper shred | Jesse Abuaja |
| `[YYYY-MM-DD]` | Collected notes (`retain_after_assessment == false`) & Label Studio copies | Non-retained participants | Secure delete | Jesse Abuaja |
| `[YYYY-MM-DD]` | Re-keyed/stripped retained anonymised notes (`retain_after_assessment == true`) | Retained participants only | `participant_code` removed after key deletion | Jesse Abuaja |
| `[YYYY-MM-DD]` | Usability timing sheets & individual `participants.csv` | All usability participants | Secure delete | Jesse Abuaja |
