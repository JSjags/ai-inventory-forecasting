"use client";

import Link from "next/link";
import { BrandLockup } from "./BrandMark";
import { NetworkStatusBadge } from "./NetworkStatusBadge";
import { ThemeToggle } from "./ThemeToggle";

const CAPABILITIES = [
  {
    num: "01",
    tag: "EN + PIDGIN",
    accent: "cobalt",
    title: "Write notes how you talk",
    body: 'Type "I don sell 4 pack Peak milk, 2,500 each" or "buy 2 carton indomie 24k". SabiStock extracts every field into a draft you confirm in one tap.',
  },
  {
    num: "02",
    tag: "UNIT MATH",
    accent: "yellow",
    title: "Cartons in, packs out",
    body: "Buy from wholesalers in cartons or crates and sell in packs, bottles, or sachets. Conversions and Naira margins stay exact to the kobo.",
  },
  {
    num: "03",
    tag: "ROP = DL + SS",
    accent: "mint",
    title: "Know when & how much to buy",
    body: "Daily demand forecasts and safety stock calculate your reorder point, whole cartons to order, and estimated Naira spend before shelves run dry.",
  },
  {
    num: "04",
    tag: "OFFLINE PWA",
    accent: "orange",
    title: "Built for patchy network",
    body: "Keep recording sales when mobile data drops. Notes queue safely on your phone in IndexedDB and sync in exact order once signal returns.",
  },
] as const;

const STEPS = [
  {
    step: "01",
    title: "Type a quick note",
    detail: "Choose Sale, Purchase, or Expense and type naturally in English or Nigerian Pidgin.",
  },
  {
    step: "02",
    title: "Confirm your draft",
    detail: "Check product, quantity, unit, and Naira total. Stock never changes until you tap Confirm.",
  },
  {
    step: "03",
    title: "Restock with confidence",
    detail: "Open Restock List to see exact cartons to buy, estimated Naira cost, and track deliveries.",
  },
] as const;

export function LandingPage() {
  return (
    <div className="landing-shell">
      <header className="landing-nav">
        <div className="landing-container landing-nav-inner">
          <Link href="/" className="brand-link" aria-label="SabiStock Home">
            <BrandLockup size={38} />
          </Link>

          <div className="landing-nav-actions">
            <NetworkStatusBadge />
            <ThemeToggle />
            <Link href="/login" className="btn btn--secondary btn--compact">
              Sign in
            </Link>
            <Link href="/register" className="btn btn--primary btn--compact">
              Create shop
            </Link>
          </div>
        </div>
      </header>

      <main className="landing-main">
        {/* Hero */}
        <section className="landing-hero">
          <div className="landing-container landing-hero-grid">
            <div className="landing-hero-copy">
              <div className="landing-eyebrow">
                <span className="badge badge--accent">
                  ENGLISH · NIGERIAN PIDGIN · OFFLINE PWA
                </span>
              </div>

              <h1 className="landing-h1">
                STOP GUESSING WHAT TO{" "}
                <span className="landing-highlight">RESTOCK.</span>
              </h1>

              <p className="landing-lead">
                SabiStock turns everyday shop notes in English or Nigerian
                Pidgin into an exact Naira stock ledger, 7-day demand forecasts,
                and plain-English carton restock advice — even when network
                drops.
              </p>

              <div className="btn-row">
                <Link href="/register" className="btn btn--primary btn--lg">
                  Create your free shop →
                </Link>
                <Link href="/login" className="btn btn--secondary btn--lg">
                  Sign in to shop
                </Link>
              </div>

              <div className="landing-proof-strip" aria-label="Key guarantees">
                <div className="landing-proof-item">
                  <span className="font-mono landing-proof-val">ROP = DL + SS</span>
                  <span className="landing-proof-lbl">Server-verified formulas</span>
                </div>
                <div className="landing-proof-item">
                  <span className="font-mono landing-proof-val">₦ Naira Ledger</span>
                  <span className="landing-proof-lbl">Append-only stock audit</span>
                </div>
                <div className="landing-proof-item">
                  <span className="font-mono landing-proof-val">Zero Cloud Leak</span>
                  <span className="landing-proof-lbl">Private self-hosted NLP</span>
                </div>
              </div>
            </div>

            {/* Interactive-style Neo-Brutalist App Showcase Board */}
            <div className="landing-showcase" aria-label="SabiStock product preview">
              <div className="showcase-window">
                <div className="showcase-window-bar">
                  <div className="showcase-dots" aria-hidden="true">
                    <span />
                    <span />
                    <span />
                  </div>
                  <span className="font-mono showcase-bar-title">
                    MAMA NGOZI PROVISIONS · LIVE PREVIEW
                  </span>
                  <span className="badge badge--compact badge--success">
                    ONLINE
                  </span>
                </div>

                <div className="showcase-window-body">
                  {/* Step 1: Pidgin Note Input */}
                  <div className="showcase-block">
                    <div className="showcase-block-head">
                      <span className="font-mono showcase-step-tag">
                        01 · TRADER NOTE (PIDGIN)
                      </span>
                      <span className="badge badge--compact badge--info">
                        SALE
                      </span>
                    </div>
                    <p className="showcase-quote">
                      &ldquo;I don sell 4 pack Peak milk, 2,500 each&rdquo;
                    </p>
                  </div>

                  {/* Step 2: Extracted Fields */}
                  <div className="showcase-extract-row">
                    <div className="showcase-mini-cell">
                      <span className="product-metric-label">ITEM</span>
                      <strong>Peak milk</strong>
                    </div>
                    <div className="showcase-mini-cell">
                      <span className="product-metric-label">QTY</span>
                      <strong className="font-mono">4 pack</strong>
                    </div>
                    <div className="showcase-mini-cell">
                      <span className="product-metric-label">TOTAL</span>
                      <strong className="font-mono">₦10,000</strong>
                    </div>
                  </div>

                  {/* Step 3: Urgent Restock Recommendation */}
                  <div className="showcase-restock-alert">
                    <div className="showcase-restock-top">
                      <span className="badge badge--compact badge--warning">
                        ! NEEDS ORDER
                      </span>
                      <span className="font-mono showcase-price-stamp">
                        ₦120,000
                      </span>
                    </div>
                    <p className="showcase-restock-msg">
                      Buy 4 cartons of Peak milk (about ₦120,000)
                    </p>
                    <div className="showcase-restock-meta font-mono">
                      <span>Stock: 10 pack</span>
                      <span>ROP: 14 pack</span>
                      <span>Lead time: 2d</span>
                    </div>
                  </div>

                  {/* Mini 7-day forecast preview */}
                  <div className="showcase-forecast-strip">
                    <div className="showcase-block-head">
                      <span className="font-mono showcase-step-tag">
                        7-DAY DEMAND FORECAST
                      </span>
                      <span className="font-mono showcase-step-tag">
                        36 PACKS
                      </span>
                    </div>
                    <div className="showcase-bars" aria-hidden="true">
                      {[
                        { d: "MON", h: 55 },
                        { d: "TUE", h: 48 },
                        { d: "WED", h: 62 },
                        { d: "THU", h: 70 },
                        { d: "FRI", h: 88 },
                        { d: "SAT", h: 100 },
                        { d: "SUN", h: 64 },
                      ].map((bar) => (
                        <div key={bar.d} className="showcase-bar-col">
                          <div className="showcase-bar-track">
                            <span
                              className="showcase-bar-fill"
                              style={{ height: `${String(bar.h)}%` }}
                            />
                          </div>
                          <span className="font-mono showcase-bar-lbl">
                            {bar.d}
                          </span>
                        </div>
                      ))}
                    </div>
                  </div>
                </div>
              </div>
            </div>
          </div>
        </section>

        {/* How It Works */}
        <section className="landing-section landing-section--alt">
          <div className="landing-container">
            <div className="landing-section-head">
              <span className="badge badge--info">HOW IT WORKS</span>
              <h2>From market note to carton order in three steps.</h2>
            </div>

            <div className="landing-steps-grid">
              {STEPS.map((item) => (
                <article key={item.step} className="card landing-step-card">
                  <span className="font-mono landing-step-num">{item.step}</span>
                  <h3>{item.title}</h3>
                  <p className="text-muted">{item.detail}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* Capabilities Bento */}
        <section className="landing-section">
          <div className="landing-container">
            <div className="landing-section-head">
              <span className="badge badge--accent">BUILT FOR REAL SHOPS</span>
              <h2>Everything a small retailer needs — nothing bloated.</h2>
            </div>

            <div className="landing-bento-grid">
              {CAPABILITIES.map((cap) => (
                <article
                  key={cap.num}
                  className={`card landing-bento-card landing-bento-card--${cap.accent}`}
                >
                  <div className="landing-bento-top">
                    <span className="font-mono landing-bento-num">{cap.num}</span>
                    <span className="badge badge--compact badge--info">
                      {cap.tag}
                    </span>
                  </div>
                  <h3>{cap.title}</h3>
                  <p className="text-muted">{cap.body}</p>
                </article>
              ))}
            </div>
          </div>
        </section>

        {/* Bottom CTA Band */}
        <section className="landing-cta-section">
          <div className="landing-container">
            <div className="landing-cta-band">
              <div className="landing-cta-copy">
                <span className="badge badge--compact badge--info">
                  READY IN 60 SECONDS
                </span>
                <h2>Run your shop by numbers, not guesswork.</h2>
                <p>
                  Create your shop, add your top products, and type your first
                  English or Pidgin sale note today.
                </p>
              </div>
              <div className="btn-row">
                <Link href="/register" className="btn btn--primary btn--lg">
                  Create your shop →
                </Link>
                <Link href="/login" className="btn btn--secondary btn--lg">
                  Sign in
                </Link>
              </div>
            </div>
          </div>
        </section>
      </main>

      <footer className="landing-footer">
        <div className="landing-container landing-footer-inner">
          <BrandLockup size={32} />
          <p className="font-mono landing-footer-meta">
            SABISTOCK · AI INVENTORY FORECASTING &amp; RESTOCK SYSTEM · MIVA OPEN
            UNIVERSITY
          </p>
        </div>
      </footer>
    </div>
  );
}
