import type { Metadata } from "next";
import { SettingsPanel } from "@/components/SettingsPanel";

export const metadata: Metadata = {
  title: "Settings",
};

export default function SettingsPage() {
  return (
    <div className="page-stack">
      <div className="page-header">
        <div>
          <h1>Settings</h1>
          <p className="page-subtitle">
            Display theme, offline cache controls, and shop restock preferences.
          </p>
        </div>
      </div>

      <SettingsPanel />
    </div>
  );
}
