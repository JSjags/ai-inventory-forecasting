---
name: resolve-open-question
description: >-
  Applies Jesse's answer to an item in docs/OPEN_QUESTIONS.md across config, contracts, code
  and docs, or records a newly discovered question. Use when the user answers or raises a
  question about assumed values, thesis gaps, hosting or scope. Don't use to invent answers or
  to change the fixed stack.
---

# Resolve or record an open question

**Recording a new question.** Add a row to the right section of `docs/OPEN_QUESTIONS.md` (A assumed value, B gap or inconsistency, C environment, D process, E scope) with: finding, thesis section, the **default the repo uses meanwhile**, what it blocks, empty Decision. Never answer it yourself.

**Applying an answer (only when Jesse has given it).**
1. Mark the row decided with the answer and date.
2. If it is an assumed value (section A): edit `contracts/assumptions.yaml` (`status: confirmed`, add `confirmed_on`; change `value` only if Jesse changed it), then the env default in `.env.example` and the config default in code. Search the repo for the old value (`rg`) so nothing is hard-coded.
3. If it changes a derived addition (section B): update the OpenAPI YAML, `docs/DATA_MODEL.md` and `docs/schema/schema.draft.sql` or migrations, and the epic checklists.
4. If it changes a thesis value or example, say that the **thesis text must be updated by Jesse** (Table 3.1/3.2, 3.7, 3.8, etc.) and list the exact sections.
5. If it is a hosting or scope decision, add an ADR to `docs/DECISIONS.md`.
6. Run `make check` and report the files changed.
