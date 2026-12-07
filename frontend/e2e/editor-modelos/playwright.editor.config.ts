import { defineConfig, devices } from '@playwright/test';

/**
 * E2E do editor desktop de Modelos de treino (#460). Mesmo export estatico da baseline
 * (`node e2e/build.mjs` -> `out/`), API 100% mockada, relogio congelado. Porta propria.
 *
 *   npx playwright test -c e2e/editor-modelos/playwright.editor.config.ts
 */
const PORT = Number(process.env.E2E_PORT ?? 4193);

export default defineConfig({
  testDir: '.',
  testMatch: /.*\.spec\.ts/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 60_000,
  reporter: [['list']],
  outputDir: '../../test-results/editor-modelos',
  use: {
    ...devices['Desktop Chrome'],
    viewport: { width: 1440, height: 900 },
    baseURL: `http://127.0.0.1:${PORT}`,
    locale: 'pt-BR',
    timezoneId: 'America/Sao_Paulo',
    colorScheme: 'dark',
    reducedMotion: 'reduce',
    serviceWorkers: 'block',
  },
  projects: [
    { name: 'chromium-1440', use: { viewport: { width: 1440, height: 900 } } },
    { name: 'chromium-1280', use: { viewport: { width: 1280, height: 800 } } },
  ],
  webServer: {
    command: `node scripts/serve-export.mjs --port ${PORT} --dir out`,
    cwd: '../..',
    url: `http://127.0.0.1:${PORT}/`,
    reuseExistingServer: false,
    timeout: 30_000,
  },
});
