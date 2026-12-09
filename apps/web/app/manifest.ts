import type { MetadataRoute } from "next";

// Web app manifest (Next.js built-in). E11 replaces the placeholder icon with 192/512 px PNGs,
// which Chrome needs for installability, and runs a Lighthouse PWA audit.
export default function manifest(): MetadataRoute.Manifest {
  return {
    name: "Stock Advisor",
    short_name: "Stock",
    description: "Record sales in English or Pidgin and get restock advice.",
    start_url: "/",
    display: "standalone",
    background_color: "#ffffff",
    theme_color: "#0b6e4f",
    icons: [{ src: "/icon.svg", sizes: "any", type: "image/svg+xml" }],
  };
}
