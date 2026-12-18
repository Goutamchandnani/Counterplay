import { defineConfig, devices } from '@playwright/test'

const apiPort = process.env.COUNTERPLAY_E2E_API_PORT ?? '8000'
const webPort = process.env.COUNTERPLAY_E2E_WEB_PORT ?? '5173'
const apiUrl = `http://127.0.0.1:${apiPort}`
const webUrl = `http://127.0.0.1:${webPort}`

export default defineConfig({
  testDir: './e2e',
  fullyParallel: false,
  reporter: 'list',
  timeout: 60_000,
  expect: { timeout: 12_000 },
  use: {
    baseURL: webUrl,
    trace: 'retain-on-failure',
  },
  projects: [
    {
      name: 'chromium',
      use: { ...devices['Desktop Chrome'] },
    },
  ],
  webServer: [
    {
      command:
        `cd ../backend && uv run uvicorn counterplay.api.app:app --host 127.0.0.1 --port ${apiPort}`,
      url: `${apiUrl}/health`,
      reuseExistingServer: false,
      timeout: 180_000,
      env: { COUNTERPLAY_CORS_ORIGINS: webUrl },
    },
    {
      command: `npm run dev -- --host 127.0.0.1 --port ${webPort}`,
      url: webUrl,
      reuseExistingServer: false,
      timeout: 60_000,
      env: { VITE_API_BASE_URL: apiUrl },
    },
  ],
})