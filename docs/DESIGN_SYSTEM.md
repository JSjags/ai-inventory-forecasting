# SabiStock Design System

**Brand:** **SabiStock** (*Shop Ledger · AI Restock* — Nigerian Pidgin-inspired: "know your stock")  
**Emblem:** Precision Swiss Neo-Brutalist architectural `"S"` monogram built from two interlocking 45°-chamfered slabs (Electric Cobalt `#2553FF` + Signal Yellow `#FFD43B`) with a crisp white registration notch on deep ink `#0B0F19` (`apps/web/public/icon.svg`, `icon-192.png`, `icon-512.png`, and `BrandMark.tsx`).  
**Status:** Locked (v2.2 — SabiStock Monogram, Landing Page, Solo Split-Screen Auth, Command Rail, Confirm Modals & Structural Skeletons)  
**Theme:** Metro Cobalt Neo-Brutalist (Light & Dark)  
**Target:** Low-cost Android phones in Chrome (mobile-first, offline-first PWA) with full desktop support (NFR1, NFR7).

---

## 1. Design Principles

1. **Tactile Neo-Brutalist Clarity:** Crisp `2px–2.5px` solid ink borders, zero-blur hard offset shadows (`2px`/`4px`/`6px`), sharp `4px` corners, bold color-blocked highlights, and physical press-in button interactions.
2. **Market Daylight Legibility:** Warm archival paper canvas (`#F5F0E6`), pure white surfaces, true ink (`#0B0F19`), and signal yellow (`#FFD43B`) accents guarantee AAA contrast outdoors in bright sun or indoors under dim lighting.
3. **Low-Friction Mobile Ergonomics:** All interactive controls (buttons, tab bar links, form inputs, toggles) maintain a minimum `44px × 44px` touch target.
4. **Never Colour-Only:** Every status, warning, stock level, or connectivity state combines an icon, uppercase mono text stamp, and distinct border/stripe treatment.
5. **Plain English UI:** Short, direct trader wording. Money values always use Nigerian Naira formatting via `Intl.NumberFormat('en-NG', { style: 'currency', currency: 'NGN' })`. Restock advice text is rendered verbatim from the Go API — never computed in the browser.
6. **Offline-First & Lightweight:** Fonts are self-hosted at build time via `next/font/google`; icons are lightweight inline SVGs; CSS uses native custom properties and CSS dot-grid background with zero heavy runtime styling libraries.

---

## 2. Colour Palette — Metro Cobalt Neo-Brutalist

The application defaults to the user's operating system colour scheme (`prefers-color-scheme`) and provides a persistent manual **Light / Dark / System** toggle via `[data-theme="light"]` and `[data-theme="dark"]` on `<html>`.

| Token | CSS Variable | Light (Archival Neo-Brutalist) | Dark (Midnight Neo-Brutalist) | Usage |
|---|---|---|---|---|
| Canvas | `--bg-canvas` | `#F5F0E6` | `#0D1017` | Page background with subtle `22px` dot-grid |
| Surface | `--bg-surface` | `#FFFFFF` | `#151A25` | Cards, navigation bars, modals |
| Surface Alt | `--bg-surface-alt` | `#EFE8D9` | `#1F2636` | Secondary panels, ledger grids, modal footers |
| Border | `--border-default` | `#0B0F19` | `#E6E0D3` | `2px`–`2.5px` structural ink/chalk borders |
| Hard Shadow | `--ink-shadow` | `#0B0F19` | `#000000` | Zero-blur offset shadows (`2px`/`4px`/`6px`) |
| Ink | `--text-ink` | `#0B0F19` | `#F7F4EC` | Primary headings, labels, values |
| Muted | `--text-muted` | `#464C5A` | `#A9B3C7` | Supporting text, captions, timestamps |
| Primary | `--primary` | `#2553FF` | `#3360FF` | Primary CTAs, forecast bars, focus shadows (WCAG AA ≥ 4.9:1 with white ink) |
| Primary Hover | `--primary-hover` | `#173FD6` | `#2553FF` | Primary button hover/active state |
| Accent | `--accent` | `#FFD43B` | `#FFE066` | Active nav, modal header, price stamps, highlight KPI |
| Warning Stripe | `--warning-stripe` | `#FF6B2B` | `#FF8A3D` | Restock due accent stripes & check borders |
| Warning BG | `--warning-bg` | `#FFD59E` | `#5B270B` | Warning stamp/alert fill |
| Danger Stripe | `--danger-stripe` | `#EF4444` | `#FF5A5A` | Out of stock, API validation errors, destructive hover |
| Danger BG | `--danger-bg` | `#FFC2C2` | `#5C151F` | Error stamp/alert fill |
| Success Stripe | `--success-stripe` | `#10B981` | `#34D399` | Healthy stock, confirmed state |
| Success BG | `--success-bg` | `#99F6C8` | `#0D4234` | Online & in-stock stamp fill |

---

## 3. Typography

Fonts are loaded through `next/font/google` in `apps/web/app/layout.tsx` and self-hosted by Next.js at build time so they render identically offline.

| Role | Font Family | Weights | CSS Variable | Usage |
|---|---|---|---|---|
| Display | **Syne** | `700`, `800` | `--font-display` | Brand wordmark, page titles, section headers, product & advice titles |
| Body & UI | **Work Sans** | `400`, `500`, `600`, `700` | `--font-sans` | Paragraphs, buttons, labels, navigation, error messages |
| Tabular Mono | **Fira Code** | `500`, `600`, `700` | `--font-mono` | KPI numbers, Naira (`₦`) prices, badges/stamps, ROPs, chart labels |

---

## 4. Shape, Borders, Shadows & Motion

- **Corners:** `--radius-card: 4px`, `--radius-control: 4px`, `--radius-pill: 3px`.
- **Borders:** `--border-width: 2px` across cards, controls, inputs, and badges; `--border-heavy: 2.5px` on modals, headers, and sidebar dividers.
- **Hard Shadows (zero blur):** `--shadow-sm: 2px 2px 0`, `--shadow-md: 4px 4px 0`, `--shadow-lg: 6px 6px 0`.
- **Tactile Press:** Buttons lift `(-1px, -1px)` on hover and press `(+2px, +2px)` into zero shadow on `:active`.
- **Touch Targets:** `--touch-target: 44px` minimum height and width for every clickable control, tab item, icon button, and form field.
- **Focus Indicator:** `3px solid var(--primary)` with `2px` offset on `:focus-visible`; inputs gain `3px 3px 0 var(--primary)` hard shadow on `:focus`.

---

## 5. Responsive Layout & Navigation Shell

- **Mobile (`< 900px`):** Sticky top bar + `16px` padded content + fixed 5-tab bottom navigation bar (`Home`, `+ Note`, `Products`, `Restock`, `Settings`).
- **Desktop (`>= 900px`):** Persistent `256px` left sidebar with `2.5px` ink divider and `1080px` max-width main content area.
- **Auth Routes (`/login`, `/register`):** Distraction-free centered card (`max-width: 450px`) with `--shadow-lg`.

---

## 6. Offline PWA & Security Rules (ADR-001, SECURITY.md S14)

- **Installability:** Web app manifest served via `apps/web/app/manifest.ts` (`display: "standalone"`, `start_url: "/"`, `theme_color: "#2553FF"`, `background_color: "#F5F0E6"`).
- **Service Worker:** Built with Serwist (`@serwist/turbopack`), registered only in production builds, with unique per-build precache revision and `Cache-Control: no-cache, no-store, must-revalidate` on `/serwist/:path*`. Read-only API snapshots (`/api/v1/dashboard`, `/api/v1/products`) use `NetworkFirst` so online reads are always fresh while offline reads fall back cleanly.
- **Universal Revalidation:** React Query runs with `staleTime: 0`, `refetchOnMount: "always"`, `refetchOnWindowFocus: true`, `refetchOnReconnect: true`, and a global `MutationCache` hook (`revalidateAllAppData`) that purges the read-only API Cache Storage and invalidates every cached query after any write.
- **Token Hygiene & Logout Cleanup:** Access tokens stay strictly in memory; refresh tokens live solely in HTTP-only cookies scoped to `/api/v1/auth`; login, registration, unauthorized expiry, and logout purge cached API responses so accounts never see stale snapshots.
