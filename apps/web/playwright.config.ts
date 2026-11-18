import { defineConfig } from '@playwright/test'

// End-to-end test of the main flow (brief §16: вход → промяна → изчисляване →
// сравнение → споделяне) against a running site, API and at least one worker.
// See README "Тест на целия поток". Nothing here starts servers: the flow needs
// real SUMO runs, so it tests whatever stack is already up.
export default defineConfig({
  testDir: './e2e',
  timeout: 5 * 60_000, // three real SUMO runs on one worker
  expect: { timeout: 15_000 },
  retries: 0,
  workers: 1,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'e2e-report' }]],
  use: {
    baseURL: process.env.MOVA_E2E_URL ?? 'http://localhost:5173',
    // The installed Edge or Chrome, so no browser download is needed.
    channel: process.env.MOVA_E2E_BROWSER ?? 'msedge',
    viewport: { width: 1600, height: 1000 },
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
    launchOptions: { args: ['--use-angle=d3d11', '--enable-unsafe-swiftshader'] }, // WebGL for the map
  },
  outputDir: 'e2e-results',
})
