# E00 · Repository, infrastructure and CI

- **Track:** Platform
- **Target:** Sprint 0 (9-13 Dec)
- **Traces to:** NFR8, O1
- **Depends on:** none

**Goal.** A fresh clone runs `make up` and all four containers are healthy. Quality gates exist from day one.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E00-S1 Compose boots the stack

*As the developer, I want one command to start db, api, ml and web, so that every agent works against the same environment.*

- [x] `make up` starts `db`, `api`, `ml`, `web`; `docker compose ps` shows all healthy (fix the untested Dockerfiles and compose file; this scaffold was built without Docker)
- [x] `GET http://localhost:8080/healthz` and internal `GET http://ml:8000/health` (inside Compose, per OPEN_QUESTIONS B16) return 200; web serves on :3000
- [x] `ml` is on an internal-only network; only `api` can reach it (verify with a curl from the host that must fail)
- [x] `.env.example` documents every variable; `make up` fails with a clear message if `.env` is missing

## E00-S2 Local quality gates

*As the developer, I want `make check` to run every linter and test, so that an agent can prove its work.*

- [x] `make check` runs go vet + test, ruff + mypy + pytest, tsc + eslint + vitest, `scripts/validate_specs.sh`
- [x] `make check` is green on a clean clone
- [x] pre-commit hook config runs gitleaks and formatters

## E00-S3 CI

*As the developer, I want CI to run the same checks on every push, so that main stays green.*

- [x] `.github/workflows/ci.yml` with path-filtered jobs api / ml / web / contracts
- [x] A deliberately failing test turns the matching job red (verified locally against `make check`; remote GitHub Actions red/green run awaits creating the GitHub remote, see OPEN_QUESTIONS E3)
- [x] Branch protection note added to README (needs a GitHub remote, see OPEN_QUESTIONS E3)

## E00-S4 Contract tooling

*As the developer, I want generated types and a spec diff, so that the web app, Go API and ML service cannot drift from `docs/api/*.yaml`.*

- [ ] `make gen-api-types` writes TypeScript types from `openapi.api.yaml` to `apps/web/src/lib/api/schema.d.ts`
- [ ] `make spec-diff` fails if FastAPI's `/openapi.json` differs from `openapi.ml.yaml` (ignore `info.version`)
- [ ] ADR-005 updated with the exact commands

## Docs to update when this epic changes anything

- README.md
- docs/DECISIONS.md (ADR-005)
- docs/TESTING_AND_EVALUATION.md section 5
