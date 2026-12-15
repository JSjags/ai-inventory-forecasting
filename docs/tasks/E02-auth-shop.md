# E02 · Authentication and shop settings

- **Track:** Platform
- **Target:** Sprints 0-1 (to 20 Dec)
- **Traces to:** FR1, NFR4, TR3, TR5
- **Depends on:** E00, E01

**Goal.** A trader can register, log in, stay logged in, log out, and can only ever touch their own shop.

> Test cases: TC11, TC12.

How to work an epic: read AGENTS.md, take the first unchecked story, finish all its checkboxes, run `make check`, update the docs listed at the bottom, tick the boxes in this file in the same commit.

## E02-S1 Register and login

*As a trader, I want to sign up with my phone or email and a password, so that my shop's data is mine.*

- [x] `POST /auth/register` creates user + shop in one DB transaction; bcrypt cost from `BCRYPT_COST` (A4); requires phone or email; 409 on duplicate
- [x] `POST /auth/login` returns a 15-minute JWT (A5) and sets the refresh cookie (HttpOnly, Secure, SameSite=Lax, path `/api/v1/auth`)
- [x] `POST /auth/refresh` rotates the refresh token (30 days, A6; stored hashed); reuse of a rotated token revokes the family
- [x] `POST /auth/logout` revokes the token and clears the cookie

## E02-S2 Lockout

*As the owner, I want repeated bad logins blocked, so that passwords can't be brute-forced.*

- [x] Five failed logins within 15 minutes block the identifier for 15 minutes (A7); sixth attempt returns 401 with the generic message (TC11)
- [x] Unknown identifiers are counted and answered identically (no account enumeration)
- [x] Successful login does not reset the window until it expires

## E02-S3 Middleware and tenancy

*As a trader, I want other shops' data to be invisible, so that my business is private.*

- [x] Auth middleware verifies signature and expiry with 30 s leeway; sets `shopID` in context
- [x] Every repository function requires `shopID`; a reflection test fails the build if any exported method lacks it
- [x] Cross-shop access returns 404; altered, expired, missing tokens return 401 (TC12)
- [x] Uniform error JSON `{error:{code,message,details}}` with the status codes in thesis 3.4.11 (`internal/httpx`)

## E02-S4 Shop settings

*As a trader, I want to change my service level and restock day, so that advice matches how I buy.*

- [x] `GET/PATCH /shop`; `service_level` restricted to 0.90/0.95/0.975/0.99; `restock_interval_days` 1-60; 422 otherwise

## Docs to update when this epic changes anything

- docs/api/openapi.api.yaml if the contract changed
- docs/SECURITY.md
- contracts/assumptions.yaml (flip A4-A7 to `confirmed` only if Jesse confirms)
