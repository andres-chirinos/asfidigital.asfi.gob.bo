import { defineConfig } from 'astro/config';

function normalizeBasePath(raw) {
  const trimmed = String(raw ?? '').trim();
  if (!trimmed) return '/asfidigital.asfi.gob.bo/';
  if (trimmed === '/') return '/';
  const cleaned = trimmed.replace(/^\/+|\/+$/g, '');
  return cleaned ? `/${cleaned}/` : '/';
}

const base = normalizeBasePath(process.env.BASE_PATH);

export default defineConfig({
  site: process.env.SITE_URL || 'https://www.andreschirinos.com',
  base,
  output: 'static',
  trailingSlash: 'always',
  server: {
    allowedHosts: ['.trycloudflare.com'],
  },
});
