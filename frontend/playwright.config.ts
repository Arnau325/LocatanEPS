import { defineConfig } from '@playwright/test';

export default defineConfig({
  testDir: 'tests',
  testMatch: '**/*.spec.ts',
  workers: 1,
  use: {
    baseURL: 'http://localhost:3000',
    launchOptions: {
      executablePath: process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE,
      args: ['--enable-webgl', '--use-angle=swiftshader', '--enable-unsafe-swiftshader'],
    },
  },
  webServer: [
    {
      gracefulShutdown: { signal: 'SIGTERM', timeout: 6000 },
      command: 'make -C .. api',
      url: 'http://127.0.0.1:8000/api/v1/health',
      env: { DATA_MODE: 'fixture', CORS_ALLOWED_ORIGINS: 'http://localhost:3000' },
    },
    {
      gracefulShutdown: { signal: 'SIGTERM', timeout: 6000 },
      command: 'make -C .. frontend',
      url: 'http://localhost:3000',
      env: { NEXT_PUBLIC_API_URL: 'http://localhost:8000/api/v1', NEXT_PUBLIC_USE_MOCKS: 'true' },
      timeout: 60000,
    },
  ],
});
