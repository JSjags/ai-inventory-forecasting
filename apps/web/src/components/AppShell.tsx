"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useState, type ReactNode } from "react";
import { useAuth } from "./AuthProvider";
import { BrandLockup } from "./BrandMark";
import { ConfirmModal } from "./ConfirmModal";
import { NetworkStatusBadge, useOnlineStatus } from "./NetworkStatusBadge";
import { ThemeToggle } from "./ThemeToggle";

interface NavItem {
  href: string;
  label: string;
  section: "workspace" | "system";
  isCta?: boolean;
  icon: ReactNode;
}

const NAV_ITEMS: NavItem[] = [
  {
    href: "/",
    label: "Overview",
    section: "workspace",
    icon: (
      <svg
        width="19"
        height="19"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M3 10.5 12 3l9 7.5" />
        <path d="M5 9.5V20a1 1 0 0 0 1 1h12a1 1 0 0 0 1-1V9.5" />
      </svg>
    ),
  },
  {
    href: "/notes",
    label: "+ Note",
    section: "workspace",
    isCta: true,
    icon: (
      <svg
        width="19"
        height="19"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.4"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M12 5v14" />
        <path d="M5 12h14" />
      </svg>
    ),
  },
  {
    href: "/products",
    label: "Products",
    section: "workspace",
    icon: (
      <svg
        width="19"
        height="19"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="m7.5 4.27 9 5.15" />
        <path d="M21 8a2 2 0 0 0-1-1.73l-7-4a2 2 0 0 0-2 0l-7 4A2 2 0 0 0 3 8v8a2 2 0 0 0 1 1.73l7 4a2 2 0 0 0 2 0l7-4A2 2 0 0 0 21 16Z" />
        <path d="m3.3 7 8.7 5 8.7-5" />
        <path d="M12 22V12" />
      </svg>
    ),
  },
  {
    href: "/restock",
    label: "Restock",
    section: "workspace",
    icon: (
      <svg
        width="19"
        height="19"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <path d="M3 3v18h18" />
        <path d="m19 9-5 5-4-4-3 3" />
      </svg>
    ),
  },
  {
    href: "/settings",
    label: "Settings",
    section: "system",
    icon: (
      <svg
        width="19"
        height="19"
        viewBox="0 0 24 24"
        fill="none"
        stroke="currentColor"
        strokeWidth="2.1"
        strokeLinecap="round"
        strokeLinejoin="round"
        aria-hidden="true"
      >
        <circle cx="12" cy="12" r="3" />
        <path d="M19.4 15a1.65 1.65 0 0 0 .33 1.82l.06.06a2 2 0 1 1-2.83 2.83l-.06-.06a1.65 1.65 0 0 0-1.82-.33 1.65 1.65 0 0 0-1 1.51V21a2 2 0 1 1-4 0v-.09A1.65 1.65 0 0 0 9 19.4a1.65 1.65 0 0 0-1.82.33l-.06.06a2 2 0 1 1-2.83-2.83l.06-.06a1.65 1.65 0 0 0 .33-1.82 1.65 1.65 0 0 0-1.51-1H3a2 2 0 1 1 0-4h.09A1.65 1.65 0 0 0 4.6 9a1.65 1.65 0 0 0-.33-1.82l-.06-.06a2 2 0 1 1 2.83-2.83l.06.06a1.65 1.65 0 0 0 1.82.33H9a1.65 1.65 0 0 0 1-1.51V3a2 2 0 1 1 4 0v.09a1.65 1.65 0 0 0 1 1.51 1.65 1.65 0 0 0 1.82-.33l.06-.06a2 2 0 1 1 2.83 2.83l-.06.06a1.65 1.65 0 0 0-.33 1.82V9a1.65 1.65 0 0 0 1.51 1H21a2 2 0 1 1 0 4h-.09a1.65 1.65 0 0 0-1.51 1Z" />
      </svg>
    ),
  },
];

function isRouteActive(pathname: string, href: string): boolean {
  if (href === "/") {
    return pathname === "/";
  }
  return pathname === href || pathname.startsWith(`${href}/`);
}

function getShopInitials(name?: string | null): string {
  if (!name || name.trim().length === 0) {
    return "SS";
  }
  const parts = name.trim().split(/\s+/).filter(Boolean);
  const first = parts[0] ?? "";
  const second = parts[1] ?? "";
  if (!second) {
    return (first.slice(0, 2) || "SS").toUpperCase();
  }
  return `${first.charAt(0)}${second.charAt(0)}`.toUpperCase();
}

export function AppShell({ children }: { children: ReactNode }) {
  const pathname = usePathname();
  const { status, isAuthenticated, shop, logout } = useAuth();
  const isOnline = useOnlineStatus();
  const [signingOut, setSigningOut] = useState(false);
  const [confirmSignOutOpen, setConfirmSignOutOpen] = useState(false);

  const isAuthPage = pathname === "/login" || pathname === "/register";
  const isPublicLanding =
    pathname === "/" && !isAuthenticated && status !== "loading";

  async function handleConfirmSignOut() {
    setSigningOut(true);
    try {
      await logout();
    } finally {
      setSigningOut(false);
      setConfirmSignOutOpen(false);
    }
  }

  // Solo Auth pages and Public Landing Page own the full viewport without the app sidebar.
  if (isAuthPage || isPublicLanding) {
    return <>{children}</>;
  }

  const noteItem = NAV_ITEMS.find((item) => item.isCta)!;
  const workspaceItems = NAV_ITEMS.filter(
    (item) => item.section === "workspace" && !item.isCta,
  );
  const systemItems = NAV_ITEMS.filter((item) => item.section === "system");

  return (
    <div className="app-shell">
      <aside className="desktop-sidebar" aria-label="Main navigation">
        {/* Brand Header Band */}
        <div className="sidebar-brand-band">
          <Link href="/" className="brand-link" aria-label="SabiStock Home">
            <BrandLockup showTagline size={40} />
          </Link>
        </div>

        {/* Active Shop Identity Card */}
        <div className="sidebar-shop-card">
          <div className="sidebar-shop-avatar" aria-hidden="true">
            {getShopInitials(shop?.name)}
          </div>
          <div className="sidebar-shop-info">
            <span
              className="sidebar-shop-name"
              title={shop?.name ?? "Shop Workspace"}
            >
              {isAuthenticated
                ? (shop?.name ?? "My Shop")
                : status === "loading"
                  ? "Checking session..."
                  : "Signed out"}
            </span>
            <span className="sidebar-shop-status font-mono">
              <span
                className={
                  isOnline
                    ? "sidebar-live-dot sidebar-live-dot--online"
                    : "sidebar-live-dot sidebar-live-dot--offline"
                }
                aria-hidden="true"
              />
              {isOnline ? "ONLINE · SYNCED" : "OFFLINE · QUEUED"}
            </span>
          </div>
        </div>

        {/* Primary Quick-Record CTA */}
        <nav className="sidebar-nav">
          <Link
            href={noteItem.href}
            aria-current={
              isRouteActive(pathname, noteItem.href) ? "page" : undefined
            }
            className="sidebar-link sidebar-link--cta"
          >
            <span className="sidebar-link-main">
              {noteItem.icon}
              <span>Record a Note</span>
            </span>
            <span className="font-mono sidebar-cta-arrow" aria-hidden="true">
              →
            </span>
          </Link>

          <div className="sidebar-group">
            <span className="font-mono sidebar-section-label">WORKSPACE</span>
            {workspaceItems.map((item) => {
              const active = isRouteActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className="sidebar-link"
                >
                  <span className="sidebar-link-main">
                    {item.icon}
                    <span>{item.label}</span>
                  </span>
                  {active ? (
                    <span className="sidebar-active-pip" aria-hidden="true" />
                  ) : null}
                </Link>
              );
            })}
          </div>

          <div className="sidebar-group">
            <span className="font-mono sidebar-section-label">SYSTEM</span>
            {systemItems.map((item) => {
              const active = isRouteActive(pathname, item.href);
              return (
                <Link
                  key={item.href}
                  href={item.href}
                  aria-current={active ? "page" : undefined}
                  className="sidebar-link"
                >
                  <span className="sidebar-link-main">
                    {item.icon}
                    <span>{item.label}</span>
                  </span>
                  {active ? (
                    <span className="sidebar-active-pip" aria-hidden="true" />
                  ) : null}
                </Link>
              );
            })}
          </div>
        </nav>

        {/* Compact Bottom Utility Dock */}
        <div className="sidebar-footer">
          <div className="sidebar-dock">
            <ThemeToggle showLabel />
            {isAuthenticated ? (
              <button
                type="button"
                className="btn btn--danger btn--compact"
                onClick={() => setConfirmSignOutOpen(true)}
                disabled={signingOut}
              >
                {signingOut ? "..." : "Sign out"}
              </button>
            ) : (
              <Link href="/login" className="btn btn--primary btn--compact">
                Sign in
              </Link>
            )}
          </div>
        </div>
      </aside>

      <header className="mobile-topbar">
        <Link href="/" className="brand-link" aria-label="SabiStock Home">
          <BrandLockup size={34} />
        </Link>
        <div className="topbar-actions">
          <NetworkStatusBadge />
          <ThemeToggle />
        </div>
      </header>

      <main className="app-main">{children}</main>

      <nav className="mobile-tabbar" aria-label="Primary tabs">
        {NAV_ITEMS.map((item) => {
          const active = isRouteActive(pathname, item.href);
          return (
            <Link
              key={item.href}
              href={item.href}
              aria-current={active ? "page" : undefined}
              className={
                item.isCta ? "tabbar-item tabbar-item--cta" : "tabbar-item"
              }
            >
              {item.icon}
              <span>{item.href === "/" ? "Home" : item.label}</span>
            </Link>
          );
        })}
      </nav>

      <ConfirmModal
        open={confirmSignOutOpen}
        title="Sign out of SabiStock?"
        description="Your active session on this device will be revoked and all locally cached shop data will be cleared."
        confirmLabel="Sign out"
        confirmPendingLabel="Signing out..."
        variant="danger"
        isPending={signingOut}
        onCancel={() => setConfirmSignOutOpen(false)}
        onConfirm={() => void handleConfirmSignOut()}
      />
    </div>
  );
}
