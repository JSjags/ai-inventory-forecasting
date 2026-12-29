"use client";

import { useMutation, useQueryClient } from "@tanstack/react-query";
import Link from "next/link";
import { useState, type FormEvent } from "react";
import { z } from "zod";
import { apiClient, type Shop, type ShopUpdate } from "@/lib/api/client";
import { formatApiError } from "@/lib/api/errors";
import { clearAppCaches } from "@/lib/pwa/cache";
import type { ThemePreference } from "@/lib/theme";
import { AlertBanner } from "./AlertBanner";
import { SHOP_QUERY_KEY, useAuth } from "./AuthProvider";
import { ConfirmModal } from "./ConfirmModal";
import { SettingsFormSkeleton } from "./Skeletons";
import { useTheme } from "./ThemeProvider";

const THEME_OPTIONS: { value: ThemePreference; label: string }[] = [
  { value: "system", label: "System" },
  { value: "light", label: "Light" },
  { value: "dark", label: "Dark" },
];

type AllowedServiceLevel = 0.9 | 0.95 | 0.975 | 0.99;

const SERVICE_LEVEL_OPTIONS: {
  value: AllowedServiceLevel;
  label: string;
  hint: string;
}[] = [
  { value: 0.9, label: "90%", hint: "Lower buffer stock" },
  { value: 0.95, label: "95% (Recommended)", hint: "Balanced stockout safety" },
  { value: 0.975, label: "97.5%", hint: "Higher buffer stock" },
  { value: 0.99, label: "99%", hint: "Maximum stockout protection" },
];

const shopSettingsSchema = z.object({
  restock_interval_days: z
    .number()
    .int("Enter a whole number of days.")
    .min(1, "Restock interval must be at least 1 day.")
    .max(60, "Restock interval cannot exceed 60 days."),
  service_level: z.union([
    z.literal(0.9),
    z.literal(0.95),
    z.literal(0.975),
    z.literal(0.99),
  ]),
});

function parseServiceLevel(value: string): AllowedServiceLevel {
  const num = Number(value);
  if (num === 0.9 || num === 0.95 || num === 0.975 || num === 0.99) {
    return num;
  }
  return 0.95;
}

function ShopRestockForm({ shop }: { shop: Shop }) {
  const queryClient = useQueryClient();

  const [intervalText, setIntervalText] = useState<string>(() =>
    String(shop.restock_interval_days ?? 7),
  );
  const [serviceLevel, setServiceLevel] = useState<AllowedServiceLevel>(
    () => shop.service_level ?? 0.95,
  );
  const [validationError, setValidationError] = useState<string | null>(null);
  const [savedMessage, setSavedMessage] = useState<string | null>(null);

  const mutation = useMutation({
    mutationFn: (payload: ShopUpdate) => apiClient.updateShop(payload),
    onSuccess: (updated) => {
      queryClient.setQueryData(SHOP_QUERY_KEY, updated);
      setSavedMessage("Restock settings saved.");
    },
  });

  function handleSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setValidationError(null);
    setSavedMessage(null);
    mutation.reset();

    const parsedInterval = Number(intervalText.trim());
    const parsed = shopSettingsSchema.safeParse({
      restock_interval_days: parsedInterval,
      service_level: serviceLevel,
    });

    if (!parsed.success) {
      setValidationError(
        parsed.error.issues[0]?.message ?? "Check your restock settings.",
      );
      return;
    }

    mutation.mutate({
      restock_interval_days: parsed.data.restock_interval_days,
      service_level: parsed.data.service_level,
    });
  }

  return (
    <form className="form-stack" onSubmit={handleSubmit} noValidate>
      {validationError ? (
        <AlertBanner variant="danger">{validationError}</AlertBanner>
      ) : null}
      {mutation.isError ? (
        <AlertBanner variant="danger">
          {formatApiError(mutation.error)}
        </AlertBanner>
      ) : null}
      {savedMessage ? (
        <AlertBanner variant="success">{savedMessage}</AlertBanner>
      ) : null}

      <div className="field-grid">
        <div className="field">
          <label htmlFor="shop-restock-interval" className="field-label">
            Restock interval (days)
          </label>
          <input
            id="shop-restock-interval"
            type="number"
            inputMode="numeric"
            min={1}
            max={60}
            step={1}
            className="input tabular-nums"
            value={intervalText}
            onChange={(e) => {
              setIntervalText(e.target.value);
              setSavedMessage(null);
            }}
            disabled={mutation.isPending}
            required
          />
          <p className="field-hint">
            How many days between supplier orders (1 to 60 days).
          </p>
        </div>

        <div className="field">
          <label htmlFor="shop-service-level" className="field-label">
            Service level (safety stock)
          </label>
          <select
            id="shop-service-level"
            className="select"
            value={String(serviceLevel)}
            onChange={(e) => {
              setServiceLevel(parseServiceLevel(e.target.value));
              setSavedMessage(null);
            }}
            disabled={mutation.isPending}
          >
            {SERVICE_LEVEL_OPTIONS.map((option) => (
              <option key={option.value} value={String(option.value)}>
                {option.label} — {option.hint}
              </option>
            ))}
          </select>
          <p className="field-hint">
            Higher service levels hold extra buffer stock to avoid running out.
          </p>
        </div>
      </div>

      <div className="btn-row">
        <button
          type="submit"
          className="btn btn--primary"
          disabled={mutation.isPending}
        >
          {mutation.isPending ? "Saving..." : "Save restock settings"}
        </button>
      </div>
    </form>
  );
}

export function SettingsPanel() {
  const { preference, resolvedTheme, setPreference } = useTheme();
  const { status, isAuthenticated, shop, isShopLoading, logout } = useAuth();
  const [cacheMessage, setCacheMessage] = useState<string | null>(null);
  const [clearing, setClearing] = useState(false);
  const [signingOut, setSigningOut] = useState(false);
  const [confirmSignOutOpen, setConfirmSignOutOpen] = useState(false);
  const [confirmClearCachesOpen, setConfirmClearCachesOpen] = useState(false);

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

  async function handleSignOut() {
    setSigningOut(true);
    try {
      await logout();
    } finally {
      setSigningOut(false);
    }
  }

  return (
    <div className="page-stack">
      <section className="card form-stack" aria-labelledby="account-heading">
        <div className="card-header" style={{ marginBottom: 0 }}>
          <h2 id="account-heading">Shop Account</h2>
          {status === "authenticated" ? (
            <span className="badge badge--success">
              <span aria-hidden="true">✓</span>
              <span>Signed in</span>
            </span>
          ) : status === "loading" ? (
            <span className="badge badge--info">
              <span aria-hidden="true">…</span>
              <span>Checking session</span>
            </span>
          ) : (
            <span className="badge badge--warning">
              <span aria-hidden="true">!</span>
              <span>Signed out</span>
            </span>
          )}
        </div>

        {isAuthenticated ? (
          <>
            <ul className="info-list">
              <li className="info-row">
                <span className="text-muted">Shop name</span>
                <strong>
                  {isShopLoading ? "Loading..." : (shop?.name ?? "Your shop")}
                </strong>
              </li>
              {shop?.location ? (
                <li className="info-row">
                  <span className="text-muted">Location</span>
                  <span>{shop.location}</span>
                </li>
              ) : null}
            </ul>
            <p className="field-hint">
              Signing out revokes your session and clears all local caches on
              this device.
            </p>
            <div className="btn-row">
              <button
                type="button"
                className="btn btn--danger"
                onClick={() => setConfirmSignOutOpen(true)}
                disabled={signingOut}
              >
                {signingOut ? "Signing out..." : "Sign out"}
              </button>
            </div>
          </>
        ) : (
          <>
            <p className="text-muted">
              Sign in to manage your shop&apos;s products, record sales, and
              sync restock settings.
            </p>
            <div className="btn-row">
              <Link href="/login" className="btn btn--primary">
                Sign in
              </Link>
              <Link href="/register" className="btn btn--secondary">
                Create account
              </Link>
            </div>
          </>
        )}
      </section>

      <section
        className="card form-stack"
        aria-labelledby="shop-restock-heading"
      >
        <div className="card-header" style={{ marginBottom: 0 }}>
          <h2 id="shop-restock-heading">Restock Rules</h2>
          {isAuthenticated && shop ? (
            <span className="badge badge--info tabular-nums">
              <span aria-hidden="true">i</span>
              <span>
                Every {shop.restock_interval_days ?? 7}d ·{" "}
                {Math.round((shop.service_level ?? 0.95) * 1000) / 10}%
              </span>
            </span>
          ) : null}
        </div>

        {isAuthenticated ? (
          shop ? (
            <ShopRestockForm
              key={`${String(shop.shop_id ?? 0)}-${String(shop.restock_interval_days ?? 7)}-${String(shop.service_level ?? 0.95)}`}
              shop={shop}
            />
          ) : (
            <SettingsFormSkeleton />
          )
        ) : (
          <p className="text-muted">
            Sign in to view and update your shop&apos;s restock interval and
            service level.
          </p>
        )}
      </section>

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

      <section
        className="card form-stack"
        aria-labelledby="offline-storage-heading"
      >
        <h2 id="offline-storage-heading">Offline Storage &amp; Privacy</h2>
        <p className="text-muted">
          Only the app shell, dashboard, and product list are cached for offline
          use. Sign-in tokens are never saved in browser storage, and all caches
          are cleared automatically on logout.
        </p>
        <div className="btn-row">
          <button
            type="button"
            className="btn btn--danger"
            onClick={() => setConfirmClearCachesOpen(true)}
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
      <ConfirmModal
        open={confirmSignOutOpen}
        title="Sign out of SabiStock?"
        description="Your active session on this device will be revoked and all cached shop data will be cleared for privacy."
        confirmLabel="Sign out"
        confirmPendingLabel="Signing out..."
        variant="danger"
        isPending={signingOut}
        onCancel={() => setConfirmSignOutOpen(false)}
        onConfirm={() => {
          void handleSignOut().finally(() => setConfirmSignOutOpen(false));
        }}
      />

      <ConfirmModal
        open={confirmClearCachesOpen}
        title="Clear local offline caches?"
        description="Cached pages, dashboard snapshots, and product lists stored on this device will be deleted until your next online visit."
        confirmLabel="Clear caches"
        confirmPendingLabel="Clearing..."
        variant="warning"
        isPending={clearing}
        onCancel={() => setConfirmClearCachesOpen(false)}
        onConfirm={() => {
          void handleClearCaches().finally(() =>
            setConfirmClearCachesOpen(false),
          );
        }}
      />
    </div>
  );
}
