import { defineConfig, devices } from '@playwright/test';

/**
 * One happy-path e2e. Assumes the API (:8000, seeded) and Vite dev server (:5173) are running.
 * Run: `make dev` + `make seed` in one shell, then `npm run e2e` in web/.
 * First time: `npx playwright install chromium`.
 */
export default defineConfig({
  testDir: './e2e',
  timeout: 30_000,
  use: {
    baseURL: 'http://localhost:5173',
    ...devices['Desktop Chrome'],
    viewport: { width: 1440, height: 900 },
  },
});
