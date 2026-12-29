"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { BrandLockup } from "./BrandMark";
import { NetworkStatusBadge } from "./NetworkStatusBadge";
import { ThemeToggle } from "./ThemeToggle";

interface AuthLayoutShellProps {
  mode: "login" | "register";
  children: ReactNode;
}

export function AuthLayoutShell({ mode, children }: AuthLayoutShellProps) {
  return (
    <div className="auth-split-shell">
      {/* Left Editorial Showcase Panel (Desktop) */}
      <aside className="auth-showcase" aria-label="SabiStock overview">
        <div className="auth-showcase-top">
          <Link href="/" className="brand-link" aria-label="SabiStock Home">
            <BrandLockup showTagline size={42} inverted />
          </Link>
          <span className="badge badge--compact badge--accent">
            OFFLINE PWA
          </span>
        </div>

        <div className="auth-showcase-mid">
          <p className="font-mono auth-showcase-eyebrow">
            {mode === "login"
              ? "WELCOME BACK TO YOUR LEDGER"
              : "SET UP YOUR DIGITAL SHOP LEDGER"}
          </p>
          <h2 className="auth-showcase-headline">
            WRITE HOW YOU SELL. KNOW WHAT TO{" "}
            <span className="auth-showcase-highlight">RESTOCK.</span>
          </h2>
          <p className="auth-showcase-desc">
            Type sales, purchases, and expenses in plain English or Nigerian
            Pidgin. Confirm in one tap and get daily carton restock advice in
            Naira.
          </p>

          <div className="auth-demo-card" aria-hidden="true">
            <div className="auth-demo-row">
              <span className="font-mono auth-demo-k">NOTE</span>
              <span className="auth-demo-v">
                &ldquo;I don sell 4 pack Peak milk, 2,500 each&rdquo;
              </span>
            </div>
            <div className="auth-demo-row">
              <span className="font-mono auth-demo-k">STOCK</span>
              <span className="font-mono auth-demo-v">
                Peak milk → 10 pack (ROP 14)
              </span>
            </div>
            <div className="auth-demo-row auth-demo-row--accent">
              <span className="font-mono auth-demo-k">ADVICE</span>
              <span className="font-mono auth-demo-v">
                Buy 4 cartons · Est. ₦120,000
              </span>
            </div>
          </div>
        </div>

        <div className="auth-showcase-footer">
          <span className="badge badge--compact badge--info">EN + PIDGIN</span>
          <span className="badge badge--compact badge--success">
            PRIVATE NLP
          </span>
          <span className="badge badge--compact badge--accent">
            NAIRA LEDGER
          </span>
        </div>
      </aside>

      {/* Right Solo Form Column */}
      <div className="auth-form-pane">
        <header className="auth-pane-topbar">
          <Link href="/" className="btn btn--secondary btn--compact">
            ← Back to Home
          </Link>
          <div className="topbar-actions">
            <NetworkStatusBadge />
            <ThemeToggle />
          </div>
        </header>

        <div className="auth-mobile-brand">
          <Link href="/" className="brand-link" aria-label="SabiStock Home">
            <BrandLockup showTagline size={38} />
          </Link>
        </div>

        <main className="auth-pane-main">{children}</main>
      </div>
    </div>
  );
}
