import type { NextConfig } from "next";

// Scaffold config. Epic E11 wires the Serwist service worker (see docs/DECISIONS.md ADR-001)
// and security headers (docs/SECURITY.md S6, S14).
const nextConfig: NextConfig = {
  output: "standalone",
  reactStrictMode: true,
};

export default nextConfig;
