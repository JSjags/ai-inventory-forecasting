# E13 · Usability study (SUS)

- **Track:** Data/people
- **Target:** Sprints 3-4 (28 Dec - 10 Jan)
- **Traces to:** O5, NFR1, TC14, thesis 3.7.4, 3.9
- **Depends on:** E12; ethics approval from E06

**Goal.** Five to ten traders complete four tasks and the SUS questionnaire; results are analysed.

> If recruiting slips, ask the supervisor early whether sessions may finish after 11 Jan (OPEN_QUESTIONS D4).

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E13-S1 Preparation

*As the researcher, I am ready before the first participant.*

- [ ] Supervisor approval on file (E06); consent form and information sheet printed; participant codes assigned
- [x] Task script: add a product, record a sale written in own words in English or Pidgin, record a purchase, find what the app recommends restocking; timing sheet
- [x] Ten-item SUS questionnaire (1-5) printed; demo environment checked with `make smoke`

## E13-S2 Sessions

*As the researcher, I run short, consistent sessions.*

- [ ] Short demonstration, then four tasks on a phone; completion and time recorded per task; comments noted
- [ ] Consent recorded before any data; participants may withdraw at any time
- [ ] Fixes during this week are for problems found in the sessions only (no new features)

## E13-S3 Analysis

*As the researcher, I report SUS honestly.*

- [x] `pipelines/usability/sus.py` implements Eq 3.10; mean, standard deviation, 95% CI using t; task completion and time table
- [x] Objective 5 met if mean at least 68; report the CI because n is small (Nielsen 2000 argument in the thesis)
- [x] Data held under participant codes only; retention rules from thesis 3.9 followed

## Docs to update when this epic changes anything

- docs/TESTING_AND_EVALUATION.md
- docs/THESIS_MAPPING.md
