# E15 · Stretch (off by default)

- **Track:** Platform
- **Target:** After 11 Jan, only if all MVP and Chapter 4 items are done
- **Traces to:** thesis 1.5 (optional RAG), Jesse's interest in real-time
- **Depends on:** E10, E11, E12

**Goal.** Optional extras. None is evaluated and none may change evaluated behaviour. Needs Jesse's explicit go-ahead per item (OPEN_QUESTIONS E2, B15).

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E15-S1 Question-and-answer ('Wetin I go buy this week?')

*As a trader, I ask what to buy and get an answer drawn from my forecasts and stock (thesis 1.5, RAG, Lewis et al. 2020).*

- [ ] Retrieval over the shop's own forecasts and recommendations only; no raw notes sent to any external LLM (NFR5)
- [ ] Clearly labelled as not evaluated; feature flag off by default

## E15-S2 Live dashboard updates

*As a trader, I see a new recommendation appear without refreshing.*

- [ ] Server-sent events endpoint `GET /api/v1/events` (per shop) emitting `recommendation.created` and `stock.changed`; PWA subscribes when online and falls back to polling
- [ ] Does not alter any calculation; documented as an addition to the thesis design (not in Chapter 3)

## E15-S3 Pidgin UI strings

*As a trader, I may prefer Pidgin labels.*

- [ ] i18n scaffold with `en` and `pcm`; only if reviewed by a Pidgin speaker; ties to `users.preferred_language`

## Docs to update when this epic changes anything

- docs/OPEN_QUESTIONS.md
- docs/DECISIONS.md (new ADR per accepted item)
