# apps/web: Next.js offline-first PWA

Trader-facing app. Talks only to the Go API. Rules: `.agents/rules/coding-web.md`. Offline design: `docs/ARCHITECTURE.md` section 8. Epic: `docs/tasks/E11-pwa.md`.

```
app/            App Router (layout, page, manifest.ts)
src/lib/api/    generated OpenAPI types (npm run gen:api)
tests/          Vitest        e2e/    Playwright (mobile viewport, offline emulation)
public/         static assets (icon.svg placeholder; 192/512 px PNGs come in E11)
```

```bash
npm install        # or: make web-install
npm run dev        # http://localhost:3000
npm run typecheck && npm run lint && npm test
```

Planned libraries (declared in package.json, wired in E11): Serwist (service worker; `@serwist/turbopack` for Next.js 16's default Turbopack, verify the exact setup against the current docs), `idb` (IndexedDB outbox), TanStack Query, zod. The service worker is **not** registered yet.
