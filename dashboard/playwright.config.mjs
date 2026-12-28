import fs from 'node:fs';
import { defineConfig, chromium } from '@playwright/test';

function normalizeBasePath(raw) {
  const trimmed = String(raw ?? '/').trim();
  if (!trimmed || trimmed === '/') return '/';
  const cleaned = trimmed.replace(/^\/+|\/+$/g, '');
  return cleaned ? `/${cleaned}/` : '/';
}

const FALLBACK_CHROMIUM_PATHS = [
  '/opt/ms-playwright/chromium-1255/chrome-linux64/chrome',
  '/opt/ms-playwright/chromium_headless_shell-1255/chrome-headless-shell-linux64/chrome-headless-shell',
  '/usr/bin/google-chrome-stable',
  '/usr/bin/chromium',
  '/usr/bin/chromium-browser',
];

function resolveChromiumExecutable() {
  const fromEnv = process.env.PLAYWRIGHT_CHROMIUM_EXECUTABLE_PATH;
  if (fromEnv && fs.existsSync(fromEnv)) return fromEnv;

  try {
    const nativePath = chromium.executablePath();
    if (nativePath && fs.existsSync(nativePath)) return undefined;
  } catch {
    // Fall through to pre-installed fallback paths
  }

  for (const candidate of FALLBACK_CHROMIUM_PATHS) {
    if (fs.existsSync(candidate)) return candidate;
  }
  return undefined;
}

const basePath = normalizeBasePath(process.env.BASE_PATH || '/');
const port = Number(process.env.PLAYWRIGHT_PORT || 4329);
const origin = `http://127.0.0.1:${port}`;
const baseURL = `${origin}${basePath}`;
const skipBuild = process.env.PLAYWRIGHT_SKIP_BUILD === '1';
const executablePath = resolveChromiumExecutable();

export default defineConfig({
  testDir: './tests',
  testMatch: /.*\.spec\.mjs/,
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 35_000,
  expect: {
    timeout: 12_000,
  },
  reporter: [['list']],
  use: {
    baseURL,
    locale: 'es-BO',
    viewport: { width: 1440, height: 900 },
    launchOptions: executablePath ? { executablePath } : {},
  },
  webServer: {
    command: skipBuild
      ? `BASE_PATH=${basePath} npx astro preview --host 127.0.0.1 --port ${port}`
      : `BASE_PATH=${basePath} npm run build && BASE_PATH=${basePath} npx astro preview --host 127.0.0.1 --port ${port}`,
    url: baseURL,
    reuseExistingServer: false,
    timeout: 120_000,
  },
});
