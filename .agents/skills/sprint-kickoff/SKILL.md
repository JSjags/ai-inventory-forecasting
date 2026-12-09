---
name: sprint-kickoff
description: >-
  Starts a one-week sprint from the roadmap: checks the previous milestone, selects epic
  stories, flags blockers and human steps, and writes the sprint plan. Use at the start of
  each sprint or when re-planning after a slip. Don't use for implementing stories (use
  implement-feature) or for closing a sprint (use sprint-review).
---

# Sprint kickoff

1. **Date and sprint**: read `docs/ROADMAP.md`; identify the sprint for today (Sprint 0 is 9-13 Dec 2026, then Mon to Sun weeks; Chapter 4 is due Mon 11 Jan 2027).
2. **Check the last milestone** (M1-M5) acceptance list. For each criterion say met, partly or not met, with evidence (command output, test name, file). If the previous gate failed, apply the fallback in ROADMAP section 4 and say what is dropped (order: extra simulation scenarios, sensitivity run, PWA polish).
3. **Select stories** for the sprint from `docs/tasks/README.md` by track, respecting dependencies and one agent per directory. Count roughly: platform, web, ML, data/people, thesis.
4. **Human steps first**: list items only Jesse can do this week (supervisor approval chase, second annotator, trader recruitment, Colab/Kaggle runs, session booking). Put them at the top.
5. **Open questions**: from `docs/OPEN_QUESTIONS.md`, list those that block this sprint's stories and when each is needed.
6. **Write** `docs/sprints/YYYY-MM-DD-kickoff.md` with: sprint goal, milestone acceptance criteria, selected stories (IDs), human steps, risks, fallbacks, and the commands to demonstrate each acceptance criterion.
7. Do not change scope or dates silently; if the plan changes, edit `docs/ROADMAP.md` and note it in the kickoff file.
