import { defineConfig } from '@playwright/test'

const baseURL = 'http://127.0.0.1:5174'
export default defineConfig({
  testDir: './e2e',
  use: { baseURL, viewport: { width: 360, height: 800 } },
  webServer: {
    command: 'npm run dev:mock -- --host 127.0.0.1 --port 5174 --strictPort',
    url: baseURL,
  },
})
