import { createSerwistRoute } from "@serwist/turbopack";

const revision =
  process.env.NEXT_BUILD_ID ??
  process.env.VERCEL_GIT_COMMIT_SHA ??
  process.env.npm_package_version ??
  "1";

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
