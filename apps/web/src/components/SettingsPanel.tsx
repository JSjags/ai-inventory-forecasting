"use client";

import { useState } from "react";
import { clearAppCaches } from "@/lib/pwa/cache";
import type { ThemePreference } from "@/lib/theme";
import { useTheme } from "./ThemeProvider";

const THEME_OPTIONS: { value: ThemePreference; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

export function SettingsPanel() {
  const { preference, resolvedTheme, setPreference } = useTheme();
  const [cacheMessage, setCacheMessage] = useState<string | null>(null);
  const [clearing, setClearing] = useState(false);

  async function handleClearCaches() {
    setClearing(true);
    setCacheMessage(null);
    try {
      const removed = await clearAppCaches();
      setCacheMessage(
        removed.length > 0
          ? `Cleared ${String(removed.length)} local cache bucket(s).`
          : "No local caches were stored.",
      );
    } catch {
      setCacheMessage("Could not clear local caches in this browser.");
    } finally {
      setClearing(false);
    }
  }

  return (
    <div className="page-stack">
      <section className="card form-stack" aria-labelledby="appearance-heading">
        <div className="card-header" style={{ marginBottom: 0 }}>
          <h2 id="appearance-heading">Appearance</h2>
          <span className="badge badge--info">
            <span aria-hidden="true">●</span>
            <span>Active: {resolvedTheme === "dark" ? "Dark" : "Light"}</span>
          </span>
        </div>
        <p className="text-muted">
          Choose Daylight Light mode for bright market sun, OLED Dark mode for
          low light, or follow your phone&apos;s setting.
        </p>
        <div
          className="segment-group"
          role="group"
          aria-label="Theme preference"
        >
          {THEME_OPTIONS.map((option) => (
            <button
              key={option.value}
              type="button"
              className="segment-btn"
              aria-pressed={preference === option.value}
              onClick={() => setPreference(option.value)}
            >
              {option.label}
            </button>
          ))}
        </div>
      </section>

      <section className="card form-stack" aria-labelledby="offline-storage-heading">
        <h2 id="offline-storage-heading">Offline Storage &amp; Privacy</h2>
        <p className="text-muted">
          Only the app shell, dashboard, and product list are cached for offline
          use. Sign-in tokens are never saved in browser storage, and all caches
          are cleared automatically on logout.
        </p>
        <div className="btn-row">
          <button
            type="button"
            className="btn btn--secondary"
            onClick={handleClearCaches}
            disabled={clearing}
          >
            {clearing ? "Clearing caches..." : "Clear local caches"}
          </button>
        </div>
        {cacheMessage ? (
          <p role="status" className="field-hint">
            {cacheMessage}
          </p>
        ) : null}
      </section>

      <section className="card form-stack" aria-labelledby="shop-restock-heading">
        <div className="card-header" style={{ marginBottom: 0 }}>
          <h2 id="shop-restock-heading">Restock Rules</h2>
          <span className="badge badge--info">
            <span aria-hidden="true">i</span>
            <span>E11-S2 / S5</span>
          </span>
        </div>
        <p className="text-muted">
          Service level (90%–99%) and restock interval settings will sync with
          `PATCH /api/v1/shop` once sign-in is wired.
        </p>
      </section>
    </div>
  );
}
