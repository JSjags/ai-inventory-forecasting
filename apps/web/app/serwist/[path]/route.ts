import { randomUUID } from "node:crypto";
import { createSerwistRoute } from "@serwist/turbopack";

// Generate a unique revision per production build so Serwist precaching
// invalidates cached app-shell HTML whenever CSS/JS chunks change.
const revision =
  process.env.NEXT_BUILD_ID ??
  process.env.VERCEL_GIT_COMMIT_SHA ??
  randomUUID();

export const { dynamic, dynamicParams, revalidate, generateStaticParams, GET } =
  createSerwistRoute({
    additionalPrecacheEntries: [
      { url: "/", revision },
      { url: "/notes", revision },
      { url: "/products", revision },
      { url: "/restock", revision },
      { url: "/settings", revision },
      { url: "/login", revision },
      { url: "/register", revision },
      { url: "/manifest.webmanifest", revision },
    ],
    swSrc: "app/sw.ts",
    useNativeEsbuild: true,
  });
