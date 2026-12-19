import { defineConfig } from '@playwright/test'

// Run after npm run build. The mock development worker must never serve this origin.
const baseURL = 'http://127.0.0.1:4175'
export default defineConfig({
  testDir: './pwa',
  outputDir: './test-results/pwa',
  use: { baseURL },
  webServer: {
    command: 'npm run preview -- --host 127.0.0.1 --port 4175 --strictPort',
    url: baseURL,
  },
})
