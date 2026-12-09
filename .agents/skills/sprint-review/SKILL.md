---
name: sprint-review
description: >-
  Closes a sprint with a short review note (what was implemented, tested and shown, what
  slipped, decisions made) as the thesis requires. Use at the end of each sprint week. Don't
  use to start a sprint (use sprint-kickoff).
---

# Sprint review (thesis 3.2.2: a short review at the end of each sprint)

1. List stories ticked in `docs/tasks/E*.md` since the last review (use `git log --since` and the checklists). Cross-check that each ticked box has a test or evidence.
2. Run `make check`; record pass or fail and any flaky tests.
3. Run the milestone demo commands from the kickoff note and record results.
4. Write `docs/sprints/YYYY-MM-DD-review.md` with sections Implemented, Tested, Shown (what was demonstrated), Slipped (and why, and where it moves), Decisions (link ADRs), New open questions, Next sprint risks. Keep it under one page; Chapter 4 will reuse it.
5. Move unfinished stories forward in the plan rather than extending the sprint (thesis 3.2.2: anything not finished goes back to the backlog).
6. Update `docs/ROADMAP.md` only if a gate fallback was triggered; say so explicitly.
