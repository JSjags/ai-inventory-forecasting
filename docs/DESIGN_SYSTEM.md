# Stock Advisor Design System

**Status:** Locked  
**Theme:** Metro Cobalt (Light & Dark)  
**Target:** Low-cost Android phones in Chrome (mobile-first, offline-first PWA) with full desktop support (NFR1, NFR7).

---

## 1. Design Principles

1. **Market Daylight Legibility:** High-contrast surfaces (`AAA` text contrast in Light mode) and crisp `1.5px` borders so cards, prices, and restock warnings remain clear outdoors in bright sun or indoors under dim lighting.
2. **Low-Friction Mobile Ergonomics:** All interactive controls (buttons, tab bar links, form inputs, toggles) maintain a minimum `44px × 44px` touch target.
3. **Never Colour-Only:** Every status, warning, stock level, or connectivity state combines an icon, plain English text label, and distinct border/background treatment.
4. **Plain English UI:** Short, direct trader wording. Money values always use Nigerian Naira formatting via `Intl.NumberFormat('en-NG', { style: 'currency', currency: 'NGN' })`. Restock advice text is rendered verbatim from the Go API — never computed in the browser.
5. **Offline-First & Lightweight:** Fonts are self-hosted at build time via `next/font/google`; icons are lightweight inline SVGs; CSS uses native custom properties with zero heavy runtime styling libraries.

---

## 2. Colour Palette — Metro Cobalt

The application defaults to the user's operating system colour scheme (`prefers-color-scheme`) and provides a persistent manual **Light / Dark / System** toggle via `[data-theme="light"]` and `[data-theme="dark"]` on `<html>`.

| Token | CSS Variable | Light (Daylight AAA) | Dark (OLED High-Contrast) | Usage |
|---|---|---|---|---|
| Canvas | `--bg-canvas` | `#EEF2F6` | `#090E1A` | Page background |
| Surface | `--bg-surface` | `#FFFFFF` | `#111827` | Cards, navigation bars, modals |
| Surface Alt | `--bg-surface-alt` | `#F8FAFC` | `#1E293B` | Secondary panels, input fills, table headers |
| Border | `--border-default` | `#CBD5E1` | `#334155` | `1.5px` structural borders on cards & controls |
| Ink | `--text-ink` | `#0F172A` | `#F1F5F9` | Primary headings, labels, values |
| Muted | `--text-muted` | `#475569` | `#94A3B8` | Supporting text, captions, timestamps |
| Primary | `--primary` | `#1D4ED8` | `#3B82F6` | Primary CTAs, active nav, focus rings |
| Primary Hover | `--primary-hover` | `#1E40AF` | `#2563EB` | Primary button hover/active state |
| Primary Ink | `--primary-ink` | `#FFFFFF` | `#FFFFFF` | Text & icons on primary surfaces |
| Primary Soft | `--primary-soft` | `#DBEAFE` | `#172554` | Active nav pills, subtle highlights |
| Warning | `--warning` | `#C2410C` | `#FB923C` | Restock due, needs-check flags, offline queue |
| Warning BG | `--warning-bg` | `#FFEDD5` | `#331B0B` | Warning banner/badge background |
| Warning Border | `--warning-border` | `#FB923C` | `#EA580C` | Warning callout border |
| Danger | `--danger` | `#DC2626` | `#F87171` | Out of stock, API validation errors, destructive actions |
| Danger BG | `--danger-bg` | `#FEE2E2` | `#3B1219` | Error alert background |
| Success / Info | `--success` | `#0F766E` | `#2DD4BF` | Online badge, synced state, healthy stock |
| Success BG | `--success-bg` | `#CCFBF1` | `#0D2E2B` | Healthy/online badge background |

---

## 3. Typography

Fonts are loaded through `next/font/google` in `apps/web/app/layout.tsx` and self-hosted by Next.js at build time so they render identically offline.

| Role | Font Family | Weights | CSS Variable | Usage |
|---|---|---|---|---|
| Display | **Syne** | `600`, `700` | `--font-display` | Brand wordmark, page titles, section headers |
| Body & UI | **Work Sans** | `400`, `500`, `600`, `700` | `--font-sans` | Paragraphs, buttons, labels, navigation, error messages |
| Tabular Mono | **Fira Code** | `500`, `600` | `--font-mono` | Naira (`₦`) prices, stock quantities, reorder points (ROP), dates/counts |

### Type Scale

- **Page Title (`h1`):** `Syne`, `clamp(1.5rem, 3.5vw, 1.875rem)`, weight `700`, line-height `1.2`, letter-spacing `-0.02em`.
- **Section Heading (`h2`):** `Syne`, `1.125rem` (`18px`), weight `700`, line-height `1.3`.
- **Card Title (`h3`):** `Work Sans`, `1rem` (`16px`), weight `600`, line-height `1.35`.
- **Body:** `Work Sans`, `0.9375rem` (`15px`), weight `400`, line-height `1.5`.
- **Small / Caption:** `Work Sans`, `0.8125rem` (`13px`), weight `500`, line-height `1.4`.
- **Numeric KPI / Price:** `Fira Code`, `font-variant-numeric: tabular-nums`, weight `600`.

---

## 4. Shape, Borders & Spacing

- **Border Radius:**
  - `--radius-card: 10px` (cards, panels, callouts)
  - `--radius-control: 10px` (buttons, text inputs, selects)
  - `--radius-pill: 999px` (status badges only)
- **Borders:** `--border-width: 1.5px solid var(--border-default)` across cards, inputs, and secondary buttons to guarantee crisp visual separation without relying on soft drop shadows.
- **Touch Targets:** `--touch-target: 44px` minimum height and width for every clickable control, tab item, icon button, and form field.
- **Focus Indicator:** `2px solid var(--primary)` with `2px` offset on `:focus-visible`.

---

## 5. Responsive Layout & Navigation Shell

- **Mobile (`< 900px`):**
  - Compact sticky top bar with Stock Advisor wordmark, **Online / Offline status badge**, and **Theme toggle**.
  - Main content area with `16px` horizontal padding and bottom clearance for the tab bar (`env(safe-area-inset-bottom)` aware).
  - Fixed bottom navigation bar with 5 primary destinations:
    1. **Home** (`/`)
    2. **+ Note** (`/notes`) — visually emphasized primary action
    3. **Products** (`/products`)
    4. **Restock** (`/restock`)
    5. **Settings** (`/settings`)
- **Desktop (`>= 900px`):**
  - Persistent `248px` left sidebar with brand mark, primary navigation, connectivity status, and theme toggle.
  - Main content container capped at `1040px` max width for comfortable scanning.
- **Auth Routes (`/login`, `/register`):**
  - Clean distraction-free layout with top bar (brand + connectivity badge + theme toggle) and centered card (`max-width: 440px`).

---

## 6. Offline PWA & Security Rules (ADR-001, SECURITY.md S14)

- **Installability:** Web app manifest served via `apps/web/app/manifest.ts` (`display: "standalone"`, `start_url: "/"`, `theme_color: "#1D4ED8"`, `background_color: "#EEF2F6"`, `192px` & `512px` PNG icons plus SVG icon).
- **Service Worker:** Built with Serwist (`@serwist/turbopack`) and registered **only in production builds**.
  - Precaches the app shell and static assets so routes open offline.
  - Runtime caching (`StaleWhileRevalidate`) is strictly limited to `GET /api/v1/dashboard` and `GET /api/v1/products`.
  - Auth endpoints (`/api/v1/auth/*`), note submissions/confirmations, and all mutations are strictly `NetworkOnly`.
- **Token Hygiene:** Access tokens live **strictly in memory** (never in `localStorage`, `sessionStorage`, or IndexedDB). Refresh tokens live solely in the HTTP-only cookie scoped to `/api/v1/auth`.
- **Logout Cleanup:** Logging out revokes the session on the API, clears the in-memory access token, and runs `clearAppCaches()` to purge cached API responses and pages.
