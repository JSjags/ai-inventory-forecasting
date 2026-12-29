# Trader Note Collection Form (Zero-PII Template — E06-S3)

> **Ethics Gate (Thesis §3.9):** Do **not** share this form or collect any notes from traders until **Dr. Atanda Oladayo Gbenga** has approved the study design and consent form (`docs/ethics/APPROVAL.md`), and each participant has read the Information Sheet and signed `CONSENT_FORM.md`.

Use this template to create a 2-minute **Google Form** (turn **OFF** "Collect email addresses" and "Require sign-in" in Form Settings so zero personal data is captured).

---

## Form Title & Description

**Title:** Provision Shop Daily Notes (Anonymous Research Collection)  
**Description:**  
Thank you for taking part in this Miva Open University BSc Computer Science study. Please type **about 10 recent sales, purchases, or shop expense notes** the way you normally write them on paper or WhatsApp — in **English, Nigerian Pidgin, or a mix of both**.  
**Important:** Do **not** write your name, your shop's name, customer names, phone numbers, or your street address.

---

## Form Fields

| # | Field Label | Type | Required | Notes / Validation |
|---|---|---|---|---|
| 1 | **Participant Code** *(assigned by researcher, e.g. `T01`, `T02`)* | Short answer | Yes | Maps to `trader_id` for leak-free group splitting (`E06-S4`); never store the trader's real name here |
| 2 | **Consent Confirmed?** *"I have read or been read the Information Sheet, signed the Consent Form, and agree to share anonymised shop notes."* | Multiple choice (`Yes`) | Yes | Must be `Yes` before proceeding |
| 3 | **Note 1** *(e.g. "I don sell 4 pack Peak milk 2,500 each")* | Short answer | Yes | Free text |
| 4 | **Note 2** | Short answer | Yes | Free text |
| 5 | **Note 3** | Short answer | Yes | Free text |
| 6 | **Note 4** | Short answer | Yes | Free text |
| 7 | **Note 5** | Short answer | Yes | Free text |
| 8 | **Note 6** | Short answer | No | Encouraged |
| 9 | **Note 7** | Short answer | No | Encouraged |
| 10 | **Note 8** | Short answer | No | Encouraged |
| 11 | **Note 9** | Short answer | No | Encouraged |
| 12 | **Note 10** | Short answer | No | Encouraged |
| 13 | **Extra Notes (Optional)** *(one note per line)* | Paragraph | No | Free text |

---

## Post-Collection Anonymisation & Import Checklist

1. Export responses as CSV into a password-protected local folder (never commit to git).
2. Run the anonymisation pass per [ANONYMISATION.md](../../../../docs/ethics/ANONYMISATION.md) — strip any accidental customer name, phone number, or address.
3. Convert to JSONL (`{"note_id": "col_001", "text": "...", "language": "en|pcm|mixed", "source": "collected", "trader_id": "T01"}`) inside `services/ml/data/notes/collected.jsonl` (gitignored).
4. Merge with `synthetic_*.jsonl` and run:
   ```bash
   cd services/ml
   .venv/bin/python -m pipelines.notes.split_dataset \
     --inputs data/notes/collected.jsonl data/notes/synthetic_330.jsonl \
     --output-dir data/notes/splits --seed 42
   ```
5. Label in Label Studio using `services/ml/data/notes/label_studio_config.xml` and `ANNOTATION_GUIDELINES.md`, then score 20% blind agreement with `python -m pipelines.notes.kappa`.
