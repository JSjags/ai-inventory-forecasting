---
name: implement-feature
description: >-
  Implements one story from a docs/tasks epic end to end (code, tests, docs, checklist). Use
  when asked to build, continue or finish an epic story such as E08-S3. Don't use for adding a
  single API endpoint (use add-endpoint), schema-only changes (use add-migration), or ML
  training and experiments (use train-model or run-evaluation).
---

# Implement a feature (one epic story)

1. **Pick the story.** Open `docs/tasks/README.md`, then the epic file you were given. Take the first story with unchecked boxes whose dependencies (see "Depends on") are done. State the story ID (for example `E08-S3`) to the user.
2. **Read the specs for that area only**: `docs/ARCHITECTURE.md` (relevant section), `docs/DATA_MODEL.md`, `docs/api/*.yaml`, and `docs/RESTOCK_LOGIC.md` or `docs/ML_PLAN.md` if the story touches them. Check `docs/OPEN_QUESTIONS.md` for an unresolved question that affects the story; if one blocks you, record it, pick another story, and tell the user.
3. **Plan.** Write a short plan in the conversation: files to create or change, tests to add (name them with FR/NFR/TC IDs), contract and doc changes. Do not start if the plan needs a change to the fixed stack (rule `fixed-stack`).
4. **Tests first** for logic with rules (parsing, rounding, stock, auth). Make the test fail for the right reason.
5. **Implement** in the owning directory only (`services/api`, `services/ml`, `apps/web`, `db`). Follow the matching coding rule. Keep handlers thin; business rules in domain packages.
6. **If an endpoint or schema changed**, run the `add-endpoint` or `add-migration` skill steps for the contract and docs part.
7. **Run `make check`.** Fix everything. Do not weaken or delete tests to get green.
8. **Update docs** per rule `docs-update`, and tick the story's checkboxes in the epic file.
9. **Commit** with `E08-S3: short imperative summary`. Report: what changed, tests added, docs updated, anything blocked or assumed.

Stop and ask Jesse if: a thesis value must change; an assumed value (`contracts/assumptions.yaml`) seems wrong; or the story needs a human step (supervisor approval, annotators, traders).
