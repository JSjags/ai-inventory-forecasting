import { defineConfig } from '@playwright/test';

const chromeExecutable =
  process.env.PLAYWRIGHT_CHROME_PATH ||
  '/Applications/Google Chrome.app/Contents/MacOS/Google Chrome';

export default defineConfig({
  testDir: './e2e',
  timeout: 45_000,
  expect: {
    timeout: 10_000,
  },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: {
    baseURL: process.env.E2E_WEB_URL || 'http://localhost:3000',
    viewport: { width: 390, height: 844 }, // Mobile-first viewport (NFR7)
    actionTimeout: 10_000,
    navigationTimeout: 15_000,
    launchOptions: {
      executablePath: process.env.CI ? undefined : chromeExecutable,
    },
  },
});
