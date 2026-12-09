import type { Metadata, Viewport } from "next";
import type { ReactNode } from "react";

export const metadata: Metadata = {
  title: "Stock Advisor",
  description: "Record sales in English or Pidgin and get restock advice.",
};

export const viewport: Viewport = { themeColor: "#0b6e4f", width: "device-width", initialScale: 1 };

export default function RootLayout({ children }: { children: ReactNode }) {
  return (
    <html lang="en">
      <body>{children}</body>
    </html>
  );
}
