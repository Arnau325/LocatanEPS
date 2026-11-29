import { defineConfig } from '@playwright/test';

const baseURL = process.env.PLAYWRIGHT_BASE_URL ?? 'http://localhost:3000';
const apiHealthURL = process.env.PLAYWRIGHT_API_HEALTH_URL ?? 'http://127.0.0.1:8000/api/v1/health';

export default defineConfig({
  testDir: 'tests',
  testMatch: '**/*.spec.ts',
  workers: 1,
  use: {
    baseURL,
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
      args: ['--enable-webgl', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
    },
  },
  webServer: [
    {
      gracefulShutdown: { signal: 'SIGTERM', timeout: 6000 },
      command: 'make -C .. api',
      url: apiHealthURL,
      reuseExistingServer: !process.env.CI,
      env: { DATA_MODE: 'fixture', CORS_ALLOWED_ORIGINS: baseURL },
    },
    {
      gracefulShutdown: { signal: 'SIGTERM', timeout: 6000 },
      command: 'make -C .. frontend',
      url: baseURL,
      reuseExistingServer: !process.env.CI,
      env: { NEXT_PUBLIC_API_URL: 'http://localhost:8000/api/v1', NEXT_PUBLIC_USE_MOCKS: 'true' },
      timeout: 60000,
    },
  ],
});
