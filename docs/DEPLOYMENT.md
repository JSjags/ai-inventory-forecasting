# DEPLOYMENT

Source: thesis 3.4.4 (hardware), 3.8 (tools; "Vercel, Render and Neon (free plans)"; "the final choice of host will be confirmed when the system is deployed"), 3.2.4 (fallback: "If hosting is not ready, the system will be demonstrated from Docker Compose on a laptop"), NFR6 (no licence cost).

Free-tier facts below were checked on **9 December 2026** from the providers' own pages (links at the end). They change; re-check on the day you deploy (OPEN_QUESTIONS C3).

## 1. Three ways to run it

| Tier | What | Cost | When to use |
|---|---|---|---|
| **0. Docker Compose on a laptop** | `make up` runs web, api, ml, db on one machine | free | development, demos, defence, and the **guaranteed fallback** for trader sessions (optionally exposed through a free tunnel so phones can reach it over HTTPS) |
| **1. Thesis hosting** | PWA on Vercel, Go API on Render (free web service), PostgreSQL on Neon (free) | free | the PWA, API and database parts |
| **2. ML service host** | needs more than 512 MB RAM | free options are limited | see section 3 |

## 2. Free-tier facts that shape the design

| Provider | Fact (checked 9 Dec 2026) | Consequence |
|---|---|---|
| Render | Free web services have 512 MB RAM, spin down after 15 minutes without inbound traffic and take about a minute to wake; they use a shared 750 free instance-hours per month; filesystem is ephemeral. Private services, background workers and cron jobs have no free plan. Render's own docs say not to use free instances for production. | the Go API works on free Render if you accept a ~1 minute cold start (warm it before a session); the ML service cannot be a *private* service on a free plan; the in-process nightly scheduler will not fire while the service sleeps, so call `POST /internal/jobs/nightly` from an external scheduler (ADR-012) |
| Render Postgres | free database expires 30 days after creation, 1 GB | **use Neon instead** for the project database |
| Neon | Free plan: 1 GB storage per project, 100 CU-hours compute per project per month, compute scales to zero after 5 minutes idle (cannot be disabled on Free) and wakes in a few hundred ms | fine for the prototype; the first query after idle is slower; keep the pool tolerant of a cold connection (retry once) |
| Hugging Face Spaces | Docker Spaces on CPU Basic (2 vCPU, 16 GB) now require a paid plan to create | **not a free option** for the ML service |
| Oracle Cloud Always Free | Ampere A1 allowance for Always Free tenancies is 2 OCPU and 12 GB RAM in total in 2026 (it was 4 OCPU / 24 GB earlier, and Oracle reduced it). Sign-up needs identity checks; A1 capacity can be unavailable in a region. | a single A1 VM could host the whole Compose stack for free, **if** Jesse can get one; worth trying early, not worth depending on |
| Vercel | Hobby plan hosts the Next.js PWA | static/edge hosting for the web app. Check the Hobby terms about non-commercial use; this is a university project. |

**Memory budget reasoning (estimate, verify when the model is trained):** XLM-R-base has roughly 278 million parameters, so the weights alone are about 1.1 GB in fp32 before PyTorch overhead. That is why the ML service does not fit in 512 MB. Options that can shrink it (only if needed, and they must be re-scored on the test notes): convert to ONNX and int8-quantise; or serve in half precision. Neither changes the thesis method; record any such change in DECISIONS.md.

## 3. Recommended plan for the ML service

1. **Confirmed default for the usability sessions (thesis fallback, tier 0 — verified 29 Dec 2026):** run the Compose stack on Jesse's laptop (`make up`) and expose port `3000` over HTTPS via `make tunnel` (`ssh -4 -o ServerAliveInterval=15 -R 80:localhost:3000 nokey@localhost.run`, which prints an instant HTTPS URL and scannable mobile QR code; `cloudflared tunnel --url http://localhost:3000` is also installed as an alternative). Because `apps/web/next.config.ts` proxies `/api/v1/*` and `/healthz` to `http://api:8080` (`NEXT_PUBLIC_API_BASE_URL=""`), participants' phones reach both the PWA and Go API on one HTTPS origin — `SameSite=Lax; Secure` refresh cookies and Service Worker registration work natively, and the `ml` container stays completely off the public internet on the internal Compose `backend` network (thesis §3.4.5, `TC13`).
2. **If a free VM is obtained (Oracle A1 or similar):** run the full Compose stack there with Caddy for automatic HTTPS, firewall everything except 80/443, keep `ml` on the internal network.
3. **If the ML service must be on a public free web host:** it is then reachable from the internet, which conflicts with 3.4.5. The thesis control TC13 still holds because the service rejects requests without the shared key; document this deviation and keep the key long and random. Memory limits still apply.

Whichever is chosen, record it in `docs/DECISIONS.md` (ADR-016 addendum) and in Chapter 4.

## 4. Environment variables

See `.env.example`. Hosted values:

| Variable | Where | Value |
|---|---|---|
| `DATABASE_URL` | api | Neon connection string (`sslmode=require`) |
| `JWT_SECRET`, `INTERNAL_API_KEY` | api (+ key in ml) | random secrets from the host's secret store |
| `ML_BASE_URL` | api | `http://ml:8000` (Compose) or the ML host URL |
| `ALLOWED_ORIGINS` | api | the PWA origin(s) |
| `NEXT_PUBLIC_API_BASE_URL` | web | public API URL |
| `APP_ENV` | all | `production` in hosted mode (disables the LLM client) |
| `SCHEDULER_ENABLED` | api | `true` on an always-on host; `false` on a sleeping host, with an external cron calling `/internal/jobs/nightly` |

## 5. Nightly job on a sleeping host

GitHub Actions scheduled workflow (`.github/workflows/nightly.yml`, to be added in E12): a `schedule` trigger runs `curl -fsS -X POST -H "X-Internal-Key: $KEY" $API/internal/jobs/nightly`. The request wakes the service (about a minute on Render free), so use `--max-time 180` and one retry. Check GitHub's current free-minute allowance for private repositories before relying on it. The job is idempotent per product and day, so a repeated call is harmless.

## 6. Cost table (NFR6)

| Item | Cost | Note |
|---|---|---|
| Source hosting and CI | free tier | GitHub |
| Kaggle data, Colab/Kaggle GPU | free | quotas apply |
| Gemini API | free tier | experiment only; paid-tier **prices are used only to compute Equation 3.7**, not paid |
| Vercel Hobby, Render free, Neon free | free | limits above |
| Domain | optional, not required | use host subdomains |
| Possible out-of-pocket (not software licences) | small | data and transport for trader sessions; a thank-you for the second annotator (OPEN_QUESTIONS D3) |

## 7. Container build and release

- `services/api/Dockerfile`: multi-stage, static Go binary, distroless runtime. `services/ml/Dockerfile`: `python:3.12-slim`, installs the `serve` dependencies only; models are mounted or fetched (`make fetch-models`), never baked into git. `apps/web/Dockerfile`: Next.js standalone output.
- Same Compose file for development, tests and the deployed prototype (thesis 3.8). Images are **untested on this scaffold machine** (no Docker was available); the first agent task in E00 is to run `make up` and fix whatever breaks.
- Rollback: models keep the previous version folder (TR9); the API image tag is pinned by git SHA.

## 8. Pre-session checklist

Confirm HTTPS URL installs on a real Android phone in Chrome; warm the API and DB; seed the demo shop (`make seed-demo`); run `make smoke` (health, login, one note, dashboard); print SUS sheets; have the laptop fallback running.

### 8.1 Verified real-device & NFR2 record (31 Dec 2026)

- **Real low-cost Android device (NFR7, E11-S5, E12-S4):** Verified on **Xiaomi Redmi Note 12** in **Google Chrome** over live HTTPS (`make tunnel`). The SabiStock PWA installed cleanly to the Home Screen and ran end-to-end across Overview, Products, Notes, and Restock (live phone testing also surfaced and resolved a mobile scroll-into-view UX gap when opening queued drafts via `Open above`, fixed in `93dc127`).
- **Throttled mobile Lighthouse (`reports/lighthouse/mobile_audit.json`):** Performance `88`, Accessibility `100`, Best Practices `96`, SEO `100`, TBT `20 ms`, CLS `0`.
- **Extraction latency on serving machine (NFR2, `scripts/bench_extract_latency.py` → `reports/tests/extraction_latency.{json,csv}`):** Across 30 illustrative English, Nigerian Pidgin, and mixed notes (after 3 warm-up calls) through `POST /api/v1/notes` → internal FastAPI `/extract` → PostgreSQL in `ML_MODE=mock` on the Apple Silicon serving machine: `min 1.26 ms`, `mean 1.54 ms`, `p50 1.53 ms`, `p95 1.90 ms`, `p99 2.16 ms`, `max 2.26 ms` (well below the `< 2000 ms` NFR2 threshold). Re-run `python3 scripts/bench_extract_latency.py` after `E07` releases trained AfroXLMR weights with `ML_MODE=model`.

## Sources checked 9 Dec 2026

- Render free instances: https://render.com/docs/free ; spin-down FAQ: https://render.com/articles/do-render-apps-sleep-or-have-cold-starts
- Neon free plan limits: https://neon.com/faqs/free-plan-limits-and-quotas ; plans: https://neon.com/docs/introduction/plans
- Hugging Face Spaces hardware and plans: https://huggingface.co/docs/hub/spaces-overview
- Oracle Always Free resources: https://docs.oracle.com/en-us/iaas/Content/FreeTier/freetier_topic-Always_Free_Resources.htm
- Next.js PWA guide (Serwist for offline): https://nextjs.org/docs/app/guides/progressive-web-apps
