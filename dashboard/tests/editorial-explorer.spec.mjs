import { test, expect } from '@playwright/test';

const ROUTES = ['/', '/mapa/', '/entidades/', '/directorio/', '/datos/'];
const NAV_LABELS = ['Resumen', 'Mapa', 'Entidades', 'Directorio', 'Datos'];
const EXPECTED_DEPARTMENTS = [
  'Beni',
  'Chuquisaca',
  'Cochabamba',
  'La Paz',
  'Oruro',
  'Pando',
  'Potosí',
  'Santa Cruz',
  'Tarija',
];

const ALLOWED_ORIGIN_RE = /^(?:http:\/\/(?:127\.0\.0\.1|localhost):\d+(?:\/|$)|data:|blob:)/i;
const SINGLE_WORD_RE = /^[A-Za-zÁÉÍÓÚÜÑáéíóúüñ]+$/;

const FORBIDDEN_PATTERNS = [
  { name: 'ODKN', re: /\bODKN\b/i },
  { name: 'OKF', re: /\bOKF\b/i },
  { name: 'ODCS', re: /\bODCS\b/i },
  { name: 'Plane 0', re: /\bPlane\s*0\b/i },
  { name: 'Drift', re: /\bDrift\b/i },
  { name: 'XKOS', re: /\bXKOS\b/i },
  { name: 'Crosswalk', re: /\bCrosswalk\b/i },
  { name: 'DuckDB', re: /\bDuckDB\b/i },
  { name: 'SQL', re: /\bSQL\b/i },
  { name: 'Tier', re: /\bTier\b/i },
  { name: 'st/v1', re: /st\/v1/i },
  { name: 'ine-dpa', re: /ine-dpa/i },
  { name: '1:0', re: /(?<![0-9])1:0(?![0-9])/ },
  { name: 'SHA-256', re: /SHA-?256/i },
  { name: 'RFC-4180', re: /RFC-?4180/i },
  { name: 'cuarentena', re: /\bcuarentena\b/i },
  { name: 'datapackage', re: /\bdatapackage\b/i },
  { name: 'llms.txt', re: /llms\.txt/i },
  { name: 'Frictionless', re: /\bFrictionless\b/i },
  { name: 'ISO dept code', re: /\bBO-[BCHLNOPST]\b/ },
  { name: 'snake_case', re: /\b[a-z][a-z0-9]*_[a-z0-9_]+\b/ },
];

function normalizeBasePath(raw) {
  const trimmed = String(raw ?? '/').trim();
  if (!trimmed || trimmed === '/') return '/';
  const cleaned = trimmed.replace(/^\/+|\/+$/g, '');
  return cleaned ? `/${cleaned}/` : '/';
}

const ACTIVE_BASE_PATH = normalizeBasePath(process.env.BASE_PATH || '/');

function routeUrl(route) {
  const clean = String(route || '').replace(/^\/+/, '');
  return `${ACTIVE_BASE_PATH}${clean}`;
}

function attachRuntimeMonitors(page) {
  const consoleErrors = [];
  const pageErrors = [];
  const failedLocalResponses = [];
  const externalRequests = [];

  page.on('console', (msg) => {
    if (msg.type() === 'error') {
      consoleErrors.push(msg.text());
    }
  });
  page.on('pageerror', (err) => {
    pageErrors.push(String(err));
  });
  page.on('request', (req) => {
    const url = req.url();
    if (!ALLOWED_ORIGIN_RE.test(url)) {
      externalRequests.push(url);
    }
  });
  page.on('response', (res) => {
    const url = res.url();
    if (ALLOWED_ORIGIN_RE.test(url) && res.status() >= 400) {
      failedLocalResponses.push(`${res.status()} ${url}`);
    }
  });

  return {
    assertClean(contextLabel = '') {
      expect(consoleErrors, `console.error on ${contextLabel}`).toEqual([]);
      expect(pageErrors, `pageerror on ${contextLabel}`).toEqual([]);
      expect(failedLocalResponses, `HTTP >=400 on ${contextLabel}`).toEqual([]);
      expect(externalRequests, `external requests on ${contextLabel}`).toEqual([]);
    },
  };
}

async function waitForRouteReady(page, route) {
  await page.waitForLoadState('load');
  await page.evaluate(() => document.fonts.ready);
  await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);

  if (route === '/') {
    await page.waitForFunction(
      () =>
        document.querySelectorAll('svg path[data-depto]').length === 9 &&
        document.querySelectorAll('.ojs-chart svg').length >= 3,
    );
  } else if (route === '/mapa/') {
    await page.waitForFunction(() => {
      const stage = document.getElementById('mapa-stage');
      const canvas = document.getElementById('mapa-canvas');
      if (!stage || !canvas) return false;
      const rect = canvas.getBoundingClientRect();
      return rect.width > 100 && rect.height > 100 && Number(stage.dataset.visibleCount) > 0;
    });
  } else if (route === '/entidades/') {
    await page.waitForFunction(
      () =>
        document.querySelectorAll('.ojs-chart svg').length >= 1 &&
        document.querySelectorAll('#ent-table tbody tr').length >= 1,
    );
  } else if (route === '/directorio/') {
    await page.waitForFunction(() => document.querySelectorAll('#dir-table tbody tr').length >= 1);
  } else if (route === '/datos/') {
    await page.waitForFunction(
      () =>
        document.querySelectorAll('[role="tab"]').length === 3 &&
        document.querySelectorAll('#datos-tabpanel thead th').length >= 3 &&
        document.querySelectorAll('#datos-tabpanel tbody tr').length >= 1,
    );
  }

  await page.evaluate(
    () => new Promise((resolve) => requestAnimationFrame(() => requestAnimationFrame(resolve))),
  );
}

function scanForbidden(text) {
  const hits = [];
  for (const { name, re } of FORBIDDEN_PATTERNS) {
    const m = text.match(re);
    if (m) {
      const idx = m.index ?? 0;
      const snippet = text.slice(Math.max(0, idx - 25), Math.min(text.length, idx + 40)).replace(/\s+/g, ' ');
      hits.push(`${name}: "${m[0]}" in "...${snippet}..."`);
    }
  }
  return hits;
}

async function getVisibleSingleWordViolations(page) {
  return page.evaluate((reSource) => {
    const re = new RegExp(reSource);
    const els = document.querySelectorAll('nav a, h1, h2, h3, [role="tab"]');
    const bad = [];
    for (const el of els) {
      const style = window.getComputedStyle(el);
      const rect = el.getBoundingClientRect();
      if (style.display === 'none' || style.visibility === 'hidden' || rect.width === 0 || rect.height === 0) {
        continue;
      }
      const text = (el.textContent || '').trim();
      if (!re.test(text)) {
        bad.push(`${el.tagName.toLowerCase()}: "${text}"`);
      }
    }
    return bad;
  }, SINGLE_WORD_RE.source);
}

async function clickDepartmentPath(page, deptoName) {
  const coords = await page.evaluate((name) => {
    const pathEl = document.querySelector(`svg path[data-depto="${name}"]`);
    if (!(pathEl instanceof SVGGeometryElement)) return null;
    const svg = pathEl.ownerSVGElement;
    if (!svg) return null;
    const bbox = pathEl.getBBox();
    const ctm = pathEl.getScreenCTM();
    if (!ctm) return null;
    const pt = svg.createSVGPoint();

    // Sample grid inside bbox to find a guaranteed interior point
    const steps = 11;
    for (let gy = 1; gy < steps; gy += 1) {
      for (let gx = 1; gx < steps; gx += 1) {
        pt.x = bbox.x + (bbox.width * gx) / steps;
        pt.y = bbox.y + (bbox.height * gy) / steps;
        if (pathEl.isPointInFill(pt)) {
          const screenPt = pt.matrixTransform(ctm);
          return { x: screenPt.x, y: screenPt.y };
        }
      }
    }
    const rect = pathEl.getBoundingClientRect();
    return { x: rect.left + rect.width / 2, y: rect.top + rect.height / 2 };
  }, deptoName);

  expect(coords, `Interior point found for ${deptoName}`).not.toBeNull();
  await page.mouse.click(coords.x, coords.y);
}

// ============================================================================
// TIER 1 — Availability, Offline Purity, Self-Hosted Fonts & Design Tokens
// ============================================================================
test.describe('Tier 1 — Availability, Offline Purity, Fonts & Tokens', () => {
  test('all 5 routes return HTTP 200 with 0 console/page/network/external errors', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    for (const route of ROUTES) {
      const response = await page.goto(routeUrl(route));
      expect(response?.status(), `HTTP status for ${route}`).toBe(200);
      await waitForRouteReady(page, route);
    }
    monitors.assertClean('all 5 routes');
  });

  test('self-hosted @fontsource fonts load and computed editorial design tokens match spec', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');

    const fontStatus = await page.evaluate(async () => {
      await document.fonts.ready;
      const loaded = [...document.fonts]
        .filter((f) => f.status === 'loaded')
        .map((f) => f.family.replace(/^['"]|['"]$/g, ''));
      return [...new Set(loaded)];
    });
    expect(fontStatus).toEqual(expect.arrayContaining(['Source Serif 4', 'Inter']));

    const tokens = await page.evaluate(() => {
      const bodyStyle = getComputedStyle(document.body);
      const headerStyle = getComputedStyle(document.querySelector('header.site-header'));
      const cards = [...document.querySelectorAll('.card')];
      const brand = document.querySelector('a.site-brand');
      const brandImg = brand?.querySelector('img');
      const nav = document.querySelector('nav[aria-label="Principal"]');
      const navLinks = nav ? [...nav.querySelectorAll('a')].map((a) => a.textContent.trim()) : [];
      const divider = nav?.querySelector('.nav-divider');
      return {
        bodyBg: bodyStyle.backgroundColor,
        tabular: bodyStyle.fontVariantNumeric,
        headerPos: headerStyle.position,
        cardShadows: cards.map((c) => getComputedStyle(c).boxShadow),
        cardRadii: cards.map((c) => getComputedStyle(c).borderRadius),
        brandText: brand?.textContent.trim(),
        brandInsideNav: Boolean(nav && brand && nav.contains(brand)),
        logoLoaded: Boolean(brandImg && brandImg.complete && brandImg.naturalWidth > 0),
        navLinks,
        hasDivider: Boolean(divider),
      };
    });

    expect(tokens.bodyBg).toBe('rgb(250, 250, 248)');
    expect(tokens.tabular).toContain('tabular-nums');
    expect(['sticky', 'fixed']).toContain(tokens.headerPos);
    expect(tokens.cardShadows.every((s) => s === 'none')).toBe(true);
    expect(tokens.cardRadii.every((r) => r === '4px')).toBe(true);
    expect(tokens.brandText).toBe('ASFI Digital');
    expect(tokens.brandInsideNav).toBe(false);
    expect(tokens.logoLoaded).toBe(true);
    expect(tokens.navLinks).toEqual(NAV_LABELS);
    expect(tokens.hasDivider).toBe(true);

    // Check active aria-current="page" on all 5 routes
    for (let i = 0; i < ROUTES.length; i += 1) {
      await page.goto(routeUrl(ROUTES[i]));
      await waitForRouteReady(page, ROUTES[i]);
      const currentLabels = await page.evaluate(() =>
        [...document.querySelectorAll('nav a[aria-current="page"]')].map((a) => a.textContent.trim()),
      );
      expect(currentLabels).toEqual([NAV_LABELS[i]]);
    }

    monitors.assertClean('Tier 1 tokens');
  });

  test('offline Bolivia 9-department choropleth renders with accented names and keyboard attributes', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');

    const depts = await page.evaluate(() =>
      [...document.querySelectorAll('svg path[data-depto]')].map((el) => {
        const rect = el.getBoundingClientRect();
        return {
          depto: el.getAttribute('data-depto'),
          role: el.getAttribute('role'),
          tabindex: el.getAttribute('tabindex'),
          ariaLabel: el.getAttribute('aria-label'),
          width: rect.width,
          height: rect.height,
        };
      }),
    );

    expect(depts.length).toBe(9);
    expect(depts.map((d) => d.depto).sort((a, b) => a.localeCompare(b, 'es'))).toEqual(
      EXPECTED_DEPARTMENTS,
    );
    for (const d of depts) {
      expect(d.role).toBe('button');
      expect(d.tabindex).toBe('0');
      expect(d.ariaLabel).toContain(d.depto);
      expect(d.width).toBeGreaterThan(5);
      expect(d.height).toBeGreaterThan(5);
    }

    monitors.assertClean('Tier 1 choropleth');
  });
});

// ============================================================================
// TIER 2 — Strict Copy Guardrails, Zero Jargon, Overflow & Accessibility
// ============================================================================
test.describe('Tier 2 — Guardrails, Zero Jargon, Responsive Overflow & Accessibility', () => {
  test('every visible nav a, h1, h2, h3, and [role="tab"] is strictly 1 Spanish word & 0 forbidden jargon', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    for (const route of ROUTES) {
      await page.goto(routeUrl(route));
      await waitForRouteReady(page, route);

      const singleWordViolations = await getVisibleSingleWordViolations(page);
      expect(singleWordViolations, `1-word violations on ${route}`).toEqual([]);

      const bodyText = await page.evaluate(() => document.body.innerText);
      expect(scanForbidden(bodyText), `forbidden jargon on ${route}`).toEqual([]);
    }

    // Also open Search <dialog> and verify h2#search-dialog-title is 1 word & 0 jargon
    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');
    await page.click('[data-search-open]');
    await expect(page.locator('#editorial-search-dialog')).toBeVisible();
    expect(await getVisibleSingleWordViolations(page)).toEqual([]);
    const dialogText = await page.locator('#editorial-search-dialog').innerText();
    expect(scanForbidden(dialogText)).toEqual([]);
    await page.keyboard.press('Escape');

    // Also inspect all 3 /datos/ tabs (Puntos, Entidades, Tipos)
    await page.goto(routeUrl('/datos/'));
    await waitForRouteReady(page, '/datos/');
    for (const tabId of ['#tab-puntos', '#tab-entidades', '#tab-tipos']) {
      await page.click(tabId);
      await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);
      expect(await getVisibleSingleWordViolations(page)).toEqual([]);
      const tabText = await page.evaluate(() => document.body.innerText);
      expect(scanForbidden(tabText), `forbidden jargon on /datos/ ${tabId}`).toEqual([]);
    }

    monitors.assertClean('Tier 2 guardrails');
  });

  test('0 horizontal overflow on desktop (1440x900) and mobile (390x844) across all 5 routes', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    for (const vp of [
      { width: 1440, height: 900, name: 'desktop' },
      { width: 390, height: 844, name: 'mobile' },
    ]) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      for (const route of ROUTES) {
        await page.goto(routeUrl(route));
        await waitForRouteReady(page, route);
        const dims = await page.evaluate(() => ({
          scrollWidth: document.documentElement.scrollWidth,
          clientWidth: document.documentElement.clientWidth,
        }));
        expect(
          dims.scrollWidth,
          `horizontal overflow on ${route} (${vp.name})`,
        ).toBeLessThanOrEqual(dims.clientWidth);

        if (vp.name === 'mobile' && (route === '/mapa/' || route === '/directorio/')) {
          const expectedCheckboxId = route === '/mapa/' ? 'mapa-activos' : 'dir-activos';
          const mobileControls = await page.evaluate(() =>
            [...document.querySelectorAll('main input, main select')]
              .filter((el) => {
                const rect = el.getBoundingClientRect();
                return rect.width > 0 && rect.height > 0;
              })
              .map((el) => ({
                tag: el.tagName,
                id: el.id || el.name || '',
                fontSize: parseFloat(getComputedStyle(el).fontSize),
              })),
          );
          expect(
            mobileControls.some((item) => item.id === expectedCheckboxId),
            `expected #${expectedCheckboxId} in mobile controls on ${route}`,
          ).toBe(true);
          expect(
            mobileControls.filter((item) => item.fontSize < 15.5),
            `mobile controls < 15.5px on ${route}`,
          ).toEqual([]);
        }
      }
    }

    monitors.assertClean('Tier 2 overflow');
  });

  test('Modern Web Guidance accessibility contracts hold across routes', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    // Skip link & dialog contracts on /
    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');
    const homeA11y = await page.evaluate(() => {
      const skip = document.querySelector('a[href="#contenido"]');
      const h1 = document.getElementById('contenido');
      const dialog = document.getElementById('editorial-search-dialog');
      return {
        hasSkip: Boolean(skip),
        h1Tag: h1?.tagName,
        h1TabIndex: h1?.getAttribute('tabindex'),
        closedby: dialog?.getAttribute('closedby'),
      };
    });
    expect(homeA11y).toEqual({
      hasSkip: true,
      h1Tag: 'H1',
      h1TabIndex: '-1',
      closedby: 'any',
    });

    // Open modal dialog and verify overscroll-behavior: contain
    await page.click('[data-search-open]');
    const dialogOverscroll = await page.evaluate(
      () => getComputedStyle(document.getElementById('editorial-search-dialog')).overscrollBehavior,
    );
    expect(dialogOverscroll).toBe('contain');
    await page.keyboard.press('Escape');

    // <search> landmarks & sortable table contracts on /entidades/, /directorio/, /datos/
    for (const route of ['/entidades/', '/directorio/', '/datos/']) {
      await page.goto(routeUrl(route));
      await waitForRouteReady(page, route);
      const a11y = await page.evaluate(() => {
        const hasSearch = Boolean(document.querySelector('search'));
        const ariaSortNone = document.querySelectorAll('th[aria-sort="none"]').length;
        const activeSorts = document.querySelectorAll('th[aria-sort]').length;
        const sortBtns = [...document.querySelectorAll('thead th button')];
        const allBtnsHaveCommand = sortBtns.every(
          (b) => b.getAttribute('command') === '--sort' && Boolean(b.getAttribute('commandfor')),
        );
        const scrollRegions = [...document.querySelectorAll('.table-scroll')];
        const allScrollRegionsAccessible =
          scrollRegions.length > 0 &&
          scrollRegions.every(
            (r) => r.getAttribute('tabindex') === '0' && r.getAttribute('role') === 'region',
          );
        const plainHeaders = [...document.querySelectorAll('thead th')]
          .filter((th) => !th.querySelector('button'))
          .map((th) => th.textContent.trim());
        return {
          hasSearch,
          ariaSortNone,
          activeSorts,
          allBtnsHaveCommand,
          allScrollRegionsAccessible,
          plainHeaders,
        };
      });
      expect(a11y.hasSearch, `<search> on ${route}`).toBe(true);
      expect(a11y.ariaSortNone, `zero aria-sort="none" on ${route}`).toBe(0);
      expect(a11y.activeSorts, `<=1 active aria-sort on ${route}`).toBeLessThanOrEqual(1);
      expect(a11y.allBtnsHaveCommand, `command="--sort" on ${route}`).toBe(true);
      expect(a11y.allScrollRegionsAccessible, `table-scroll region on ${route}`).toBe(true);
      if (route === '/entidades/') {
        expect(a11y.plainHeaders).toContain('Directorio');
      }
      if (route === '/directorio/') {
        expect(a11y.plainHeaders).toEqual(expect.arrayContaining(['Horario', 'Mapa']));
      }
    }

    monitors.assertClean('Tier 2 a11y');
  });
});

// ============================================================================
// TIER 3 — Per-Page Interactive Functionality
// ============================================================================
test.describe('Tier 3 — Interactive Features', () => {
  test('Resumen choropleth click navigates to /mapa/?depto=Potosí with 602 points', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');

    await Promise.all([
      page.waitForURL(/\/mapa\/\?depto=Potos/),
      clickDepartmentPath(page, 'Potosí'),
    ]);
    await waitForRouteReady(page, '/mapa/');

    expect(await page.locator('#mapa-depto').inputValue()).toBe('Potosí');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('602');
    monitors.assertClean('Tier 3 choropleth navigation');
  });

  test('Mapa filters, zoom controls, comma-decimal Haversine top-5 & invalid coord guard', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/mapa/'));
    await waitForRouteReady(page, '/mapa/');

    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('11807');

    // Zoom controls
    await page.click('[data-map-action="zoom-in"]');
    const kAfterZoomIn = Number(await page.locator('#mapa-stage').getAttribute('data-zoom-k'));
    expect(kAfterZoomIn).toBeGreaterThan(1);

    await page.click('[data-map-action="reset"]');
    const kAfterReset = Number(await page.locator('#mapa-stage').getAttribute('data-zoom-k'));
    expect(kAfterReset).toBe(1);

    // Filter Departamento = La Paz + Grupo = Cajero Automático
    await page.selectOption('#mapa-depto', 'La Paz');
    await page.selectOption('#mapa-grupo', 'Cajero Automático');
    const atmCount = Number(await page.locator('#mapa-stage').getAttribute('data-visible-count'));
    expect(atmCount).toBe(1112);

    // Clear filters for full Haversine baseline check at Plaza Murillo, La Paz (Spanish comma decimal)
    await page.click('#mapa-clear');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('11807');

    await page.fill('#geo-lat', '-16,4957');
    await page.fill('#geo-lon', '-68,1336');
    await page.click('#geo-submit-btn');

    const nearestItems = page.locator('#nearest-list .nearest-item');
    await expect(nearestItems).toHaveCount(5);
    expect(await nearestItems.first().getAttribute('data-paf')).toBe('1518');
    expect(Number(await nearestItems.first().getAttribute('data-distance-m'))).toBeLessThan(100);
    expect(await page.locator('#mapa-stage').getAttribute('data-selected-paf')).toBe('1518');

    // Verify Detalle card has zero <h3> and zero forbidden jargon
    expect(await getVisibleSingleWordViolations(page)).toEqual([]);
    const detailText = await page.locator('#mapa-detail').innerText();
    expect(detailText).toContain('La Paz');
    expect(scanForbidden(detailText)).toEqual([]);

    // Invalid coordinate validation
    await page.fill('#geo-lat', '95');
    await page.fill('#geo-lon', 'abc');
    await page.click('#geo-submit-btn');
    await expect(page.locator('#geo-status')).toContainText('válidos');

    monitors.assertClean('Tier 3 mapa interactive');
  });

  test('Mapa antipodal Haversine coordinates never produce NaN or promote furthest PAF', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/mapa/'));
    await waitForRouteReady(page, '/mapa/');

    await page.selectOption('#mapa-depto', 'Beni');
    await page.selectOption('#mapa-grupo', 'Sucursal');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('13');

    // Exact antipode of PAF 337 (-14.83442, -64.90317)
    await page.fill('#geo-lat', '14.83442');
    await page.fill('#geo-lon', '115.09683');
    await page.click('#geo-submit-btn');

    const nearestItems = page.locator('#nearest-list .nearest-item');
    await expect(nearestItems).toHaveCount(5);

    const items = await nearestItems.evaluateAll((els) =>
      els.map((el) => ({
        paf: el.getAttribute('data-paf'),
        distRaw: el.getAttribute('data-distance-m'),
        text: el.textContent || '',
      })),
    );

    const distNumbers = items.map((item) => Number(item.distRaw));
    for (let i = 0; i < items.length; i += 1) {
      expect(items[i].distRaw, `data-distance-m must not be NaN for item ${i}`).not.toContain('NaN');
      expect(items[i].text, `item text must not contain NaN for item ${i}`).not.toContain('NaN');
      expect(items[i].text, `item text must display finite km for item ${i}`).toContain('km');
      expect(Number.isFinite(distNumbers[i]) && distNumbers[i] > 0).toBe(true);
      if (i > 0) {
        expect(distNumbers[i]).toBeGreaterThanOrEqual(distNumbers[i - 1]);
      }
    }

    // PAF 337 is the furthest of the 13 Beni Sucursales and must NOT be #1 or in the top 5
    const topPafs = items.map((item) => item.paf);
    expect(topPafs[0]).not.toBe('337');
    expect(topPafs).not.toContain('337');

    const detailText = await page.locator('#mapa-detail').innerText();
    expect(detailText).not.toContain('NaN');
    expect(detailText).toContain('km');

    monitors.assertClean('Tier 3 mapa antipodal Haversine');
  });

  test('Mapa geolocation never fires on load and gracefully handles error codes 1 and 2', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    for (const errorCode of [1, 2]) {
      await page.addInitScript((code) => {
        window.__geoCalls = 0;
        Object.defineProperty(navigator, 'geolocation', {
          configurable: true,
          value: {
            getCurrentPosition(_ok, errCb) {
              window.__geoCalls += 1;
              if (typeof errCb === 'function') {
                errCb({ code, message: 'Mock error' });
              }
            },
          },
        });
      }, errorCode);

      await page.goto(routeUrl('/mapa/'));
      await waitForRouteReady(page, '/mapa/');

      // Must NEVER call geolocation automatically on page load
      expect(await page.evaluate(() => window.__geoCalls)).toBe(0);

      await page.click('#geo-locate-btn');
      expect(await page.evaluate(() => window.__geoCalls)).toBe(1);

      const statusText = await page.locator('#geo-status').innerText();
      if (errorCode === 1) {
        expect(statusText).toContain('Permiso de ubicación denegado');
      } else {
        expect(statusText).toContain('No se pudo determinar su ubicación actual');
      }

      const activeId = await page.evaluate(() => document.activeElement?.id);
      expect(activeId).toBe('geo-lat');
    }

    monitors.assertClean('Tier 3 geolocation fallback');
  });

  test('Entidades filter, sortable header aria-sort contract, detail panel & deep-link to Directorio', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/entidades/'));
    await waitForRouteReady(page, '/entidades/');

    await page.selectOption('#ent-tipo', 'Bancos Múltiples');
    await expect(page.locator('#ent-table tbody tr')).toHaveCount(12);

    // Click sortable "Entidad" header twice to toggle ascending <-> descending
    const entidadBtn = page.locator('#ent-table thead th button', { hasText: 'Entidad' });
    await entidadBtn.click();
    const firstAsc = await page.locator('#ent-table tbody tr').first().locator('td').first().innerText();
    expect(await page.locator('#ent-table thead th[aria-sort="ascending"]').count()).toBe(1);
    expect(await page.locator('#ent-table thead th[aria-sort="none"]').count()).toBe(0);

    await entidadBtn.click();
    const firstDesc = await page.locator('#ent-table tbody tr').first().locator('td').first().innerText();
    expect(await page.locator('#ent-table thead th[aria-sort="descending"]').count()).toBe(1);
    expect(firstDesc).not.toBe(firstAsc);

    // Click first row to populate Detalle panel and assert 0 single-word heading violations
    await page.locator('#ent-table tbody tr').first().click();
    await expect(page.locator('#ent-detail .detail-title')).toBeVisible();
    expect(await getVisibleSingleWordViolations(page)).toEqual([]);

    // Deep-link to /directorio/?entidad=...
    await Promise.all([
      page.waitForURL(/\/directorio\/\?entidad=/),
      page.locator('#ent-table tbody tr').first().locator('a', { hasText: 'Ver →' }).click(),
    ]);
    await waitForRouteReady(page, '/directorio/');
    expect(await page.locator('#dir-entidad').inputValue()).not.toBe('');

    monitors.assertClean('Tier 3 entidades');
  });

  test('Directorio pagination, search, sort, Mapa deep-link & non-mappable PAF clean label', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/directorio/'));
    await waitForRouteReady(page, '/directorio/');

    // Default 50 rows on page 1
    await expect(page.locator('#dir-table tbody tr')).toHaveCount(50);
    const page1First = await page.locator('#dir-table tbody tr').first().innerText();

    // Go to page 2
    await page.locator('#dir-table button', { hasText: 'Siguiente' }).click();
    await expect(page.locator('#dir-table .table-pagination')).toContainText('Página 2');
    const page2First = await page.locator('#dir-table tbody tr').first().innerText();
    expect(page2First).not.toBe(page1First);

    // Check non-mappable PAF (17885) renders "Sin mapa" cleanly without "cuarentena"
    await page.fill('#dir-texto', '17885');
    await page.waitForFunction(() => document.querySelectorAll('#dir-table tbody tr').length === 1);
    const nonMapText = await page.locator('#dir-table tbody tr').first().innerText();
    expect(nonMapText).toContain('Sin mapa');
    expect(scanForbidden(nonMapText)).toEqual([]);

    // Search "Banco Unión" + Departamento = Chuquisaca, sort, and follow "Ubicar →"
    await page.click('#dir-clear');
    await page.selectOption('#dir-depto', 'Chuquisaca');
    await page.fill('#dir-texto', 'Banco Unión');
    await page.waitForFunction(() => {
      const rows = document.querySelectorAll('#dir-table tbody tr');
      return rows.length > 0 && rows[0].textContent.includes('Banco Unión');
    });

    await page.locator('#dir-table thead th button', { hasText: 'Dirección' }).click();
    expect(await page.locator('#dir-table thead th[aria-sort="ascending"]').count()).toBe(1);

    await page.fill('#dir-texto', 'zzzz_no_hay_resultados_999');
    await expect(page.locator('#dir-table tbody tr')).toHaveCount(1);
    await expect(page.locator('#dir-table tbody tr').first()).toContainText(
      'Sin resultados para los filtros seleccionados.',
    );

    await page.fill('#dir-texto', 'Banco Unión');
    await page.waitForFunction(() => {
      const rows = document.querySelectorAll('#dir-table tbody tr');
      return rows.length > 0 && rows[0].textContent.includes('Banco Unión');
    });

    await Promise.all([
      page.waitForURL(/\/mapa\/\?paf=/),
      page.locator('#dir-table tbody a', { hasText: 'Ubicar →' }).first().click(),
    ]);
    await waitForRouteReady(page, '/mapa/');
    expect(await page.locator('#mapa-stage').getAttribute('data-selected-paf')).not.toBe('');

    monitors.assertClean('Tier 3 directorio');
  });

  test('Directorio deep-link ?entidad=7&paf=498 auto-jumps to page 2 with highlighted row visible', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(`${routeUrl('/directorio/')}?entidad=7&paf=498`);
    await waitForRouteReady(page, '/directorio/');

    expect(await page.locator('#dir-entidad').inputValue()).toBe('7');
    await expect(page.locator('#dir-table .table-pagination')).toContainText('Página 2');

    const highlighted = page.locator('#dir-table tbody tr.is-highlighted');
    await expect(highlighted).toHaveCount(1);
    await expect(highlighted.first()).toBeVisible();

    // Manual pagination navigation must still work cleanly
    await page.locator('#dir-table button', { hasText: 'Anterior' }).click();
    await expect(page.locator('#dir-table .table-pagination')).toContainText('Página 1');
    await expect(page.locator('#dir-table tbody tr.is-highlighted')).toHaveCount(0);

    await page.locator('#dir-table button', { hasText: 'Siguiente' }).click();
    await expect(page.locator('#dir-table .table-pagination')).toContainText('Página 2');
    await expect(page.locator('#dir-table tbody tr.is-highlighted')).toHaveCount(1);

    // Subsequent manual filter change clears initial deep-link highlight and resets cleanly to page 1
    await page.selectOption('#dir-depto', 'Santa Cruz');
    await expect(page.locator('#dir-table .table-pagination')).toContainText('Página 1');
    await expect(page.locator('#dir-table tbody tr.is-highlighted')).toHaveCount(0);

    monitors.assertClean('Tier 3 directorio deep-link pagination');
  });

  test('Global offline search <dialog> supports Ctrl+K, filtering, IME-safe Enter, and Escape', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');

    await page.keyboard.press('Control+k');
    const dialog = page.locator('#editorial-search-dialog');
    await expect(dialog).toBeVisible();

    // Empty-query Enter keeps dialog open without navigating; ArrowDown selects first default suggestion
    const urlBeforeEmptyEnter = page.url();
    await page.fill('#editorial-search-input', '');
    await expect(page.locator('#editorial-search-results .search-result-link[aria-selected="true"]')).toHaveCount(0);
    await page.keyboard.press('Enter');
    await expect(dialog).toBeVisible();
    expect(page.url()).toBe(urlBeforeEmptyEnter);

    await page.keyboard.press('ArrowDown');
    await expect(page.locator('#editorial-search-results .search-result-link').first()).toHaveAttribute(
      'aria-selected',
      'true',
    );
    await expect(page.locator('#editorial-search-results .search-result-link').first()).toHaveClass(/is-active/);

    // Clearing a query resets active selection; ArrowUp wraps cleanly to the last default suggestion
    await page.fill('#editorial-search-input', 'La Paz');
    await page.fill('#editorial-search-input', '');
    await expect(page.locator('#editorial-search-results .search-result-link[aria-selected="true"]')).toHaveCount(0);
    await page.keyboard.press('ArrowUp');
    await expect(page.locator('#editorial-search-results .search-result-link').last()).toHaveAttribute(
      'aria-selected',
      'true',
    );

    // Impossible query renders 0 links and Spanish empty-state copy
    await page.fill('#editorial-search-input', 'zzzzz_inexistente_99999');
    await expect(page.locator('#editorial-search-results a[href]')).toHaveCount(0);
    await expect(page.locator('#editorial-search-results')).toContainText('Sin resultados');
    await expect(page.locator('#editorial-search-status')).toContainText('0 resultados');

    await page.fill('#editorial-search-input', 'Potosí');
    await expect(page.locator('#editorial-search-results .search-result-link').first()).toContainText('Potosí');

    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();

    // Reopen via Buscar button, test IME-composing Enter guard (must NOT navigate), then real Enter
    await page.click('[data-search-open]');
    await expect(dialog).toBeVisible();
    await page.fill('#editorial-search-input', 'Banco Solidario');
    await expect(page.locator('#editorial-search-results .search-result-link').first()).toContainText(
      'Banco Solidario',
    );

    const urlBeforeIme = page.url();
    await page.evaluate(() => {
      const input = document.getElementById('editorial-search-input');
      input.dispatchEvent(
        new KeyboardEvent('keydown', { key: 'Enter', isComposing: true, bubbles: true, cancelable: true }),
      );
    });
    expect(page.url()).toBe(urlBeforeIme);
    await expect(dialog).toBeVisible();

    await Promise.all([
      page.waitForURL(/\/entidades\/\?entidad=/),
      page.keyboard.press('Enter'),
    ]);
    await waitForRouteReady(page, '/entidades/');

    monitors.assertClean('Tier 3 search dialog');
  });

  test('Datos tab switching (click + ArrowRight), filter/sort & all 7 local downloads HTTP 200', async ({ page, request }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/datos/'));
    await waitForRouteReady(page, '/datos/');

    // Keyboard ArrowRight from Puntos -> Entidades -> Tipos
    await page.locator('#tab-puntos').focus();
    await page.keyboard.press('ArrowRight');
    await expect(page.locator('#tab-entidades')).toHaveAttribute('aria-selected', 'true');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);

    // Filter & sort on Entidades tab
    await page.fill('#datos-filter-input', 'Banco Unión');
    await page.waitForFunction(() => {
      const rows = document.querySelectorAll('#datos-tabpanel tbody tr');
      return rows.length >= 1 && rows[0].textContent.includes('Banco Unión');
    });
    await page.click('#datos-clear');
    await page.locator('#datos-tabpanel thead th button', { hasText: 'Entidad' }).click();
    expect(await page.locator('#datos-tabpanel thead th[aria-sort="ascending"]').count()).toBe(1);

    // Switch to Tipos tab via click
    await page.click('#tab-tipos');
    await expect(page.locator('#tab-tipos')).toHaveAttribute('aria-selected', 'true');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);
    await expect(page.locator('#datos-tabpanel tbody tr')).toHaveCount(31);

    // Verify all 7 local offline downloads return HTTP 200 with valid content
    const downloadLinks = await page.evaluate(() =>
      [...document.querySelectorAll('#datos-downloads-list a[download]')].map((a) => ({
        href: a.href,
        file: a.getAttribute('download'),
        format: a.dataset.downloadFormat,
      })),
    );
    expect(downloadLinks.length).toBe(7);

    for (const dl of downloadLinks) {
      const res = await request.get(dl.href);
      expect(res.status(), `HTTP 200 for ${dl.file}`).toBe(200);
      const body = await res.body();
      expect(body.byteLength, `non-empty ${dl.file}`).toBeGreaterThan(100);
      if (dl.format === 'GeoJSON') {
        const gj = JSON.parse(body.toString('utf8'));
        expect(gj.type).toBe('FeatureCollection');
        expect(gj.features.length).toBe(11807);
      }
    }

    monitors.assertClean('Tier 3 datos');
  });

  test('Datos preview search ranks primary and multi-token matches first across all tabs while preserving column sort', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/datos/'));
    await waitForRouteReady(page, '/datos/');

    await page.fill('#datos-filter-input', 'Potosí');
    await page.waitForFunction(() => {
      const status = document.getElementById('datos-status')?.textContent || '';
      return status.includes('684') && document.querySelectorAll('#datos-tabpanel tbody tr').length >= 10;
    });

    const accentedTop10 = await page.locator('#datos-tabpanel tbody tr').evaluateAll((trs) =>
      trs.slice(0, 10).map((tr) => ({
        dept: tr.querySelectorAll('td')[4]?.textContent?.trim() || '',
        text: tr.innerText.toLowerCase(),
      })),
    );
    expect(accentedTop10.length).toBe(10);
    for (const row of accentedTop10) {
      expect(row.dept).toBe('Potosí');
      expect(row.text).toContain('potosí');
    }

    // Accent-insensitive query retains full 684-row recall while still ranking Potosí department first
    await page.fill('#datos-filter-input', 'potosi');
    await page.waitForFunction(() => {
      const status = document.getElementById('datos-status')?.textContent || '';
      return status.includes('684');
    });
    const unaccentedFirstDept = await page
      .locator('#datos-tabpanel tbody tr')
      .first()
      .locator('td')
      .nth(4)
      .innerText();
    expect(unaccentedFirstDept.trim()).toBe('Potosí');

    // Multi-token query spanning department + entity ranks Potosí Banco Unión rows ahead of street-address matches
    await page.fill('#datos-filter-input', 'Potosí Banco Unión');
    await page.waitForFunction(() => {
      const status = document.getElementById('datos-status')?.textContent || '';
      return status.includes('73') && document.querySelectorAll('#datos-tabpanel tbody tr').length >= 10;
    });
    const multiTokenFirst = await page.locator('#datos-tabpanel tbody tr').first().evaluate((tr) => {
      const cells = tr.querySelectorAll('td');
      return {
        entidad: cells[0]?.textContent?.trim() || '',
        dept: cells[4]?.textContent?.trim() || '',
      };
    });
    expect(multiTokenFirst.dept).toBe('Potosí');
    expect(multiTokenFirst.entidad).toContain('Banco Unión');

    // Column sort button still overrides relevance sorting cleanly
    const entidadSortBtn = page.locator('#datos-tabpanel thead th button', { hasText: 'Entidad' });
    await entidadSortBtn.click();
    expect(await page.locator('#datos-tabpanel thead th[aria-sort="ascending"]').count()).toBe(1);

    // Entidades tab: exact sigla "ISA" ranks Sembrar Sartawi IFD #1 ahead of Banco BISA S.A.
    await page.click('#datos-clear');
    await page.click('#tab-entidades');
    await expect(page.locator('#tab-entidades')).toHaveAttribute('aria-selected', 'true');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);

    await page.fill('#datos-filter-input', 'ISA');
    await page.waitForFunction(() => {
      const status = document.getElementById('datos-status')?.textContent || '';
      return status.includes('Mostrando 8 de') && document.querySelectorAll('#datos-tabpanel tbody tr').length === 8;
    });
    const isaRows = await page.locator('#datos-tabpanel tbody tr').evaluateAll((trs) =>
      trs.map((tr) => {
        const cells = tr.querySelectorAll('td');
        return {
          entidad: cells[0]?.textContent?.trim() || '',
          sigla: cells[1]?.textContent?.trim() || '',
        };
      }),
    );
    expect(isaRows[0].entidad).toBe('Sembrar Sartawi IFD');
    expect(isaRows[0].sigla).toBe('ISA');
    expect(isaRows.slice(1).some((r) => r.entidad === 'Banco BISA S.A.')).toBe(true);

    // Clearing search on Entidades restores default descending Puntos sort
    await page.click('#datos-clear');
    await page.waitForFunction(() => {
      const status = document.getElementById('datos-status')?.textContent || '';
      return status.includes('Mostrando 344 de');
    });
    const restoredEntSort = page.locator('#datos-tabpanel thead th[aria-sort="descending"]');
    await expect(restoredEntSort).toHaveCount(1);
    await expect(restoredEntSort.first()).toContainText('Puntos');

    // Tipos tab: exact name search ranks "Punto de Atención Corresponsal Financiero" #1
    await page.click('#tab-tipos');
    await expect(page.locator('#tab-tipos')).toHaveAttribute('aria-selected', 'true');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);

    await page.fill('#datos-filter-input', 'Punto de Atención Corresponsal Financiero');
    await page.waitForFunction(() => {
      const status = document.getElementById('datos-status')?.textContent || '';
      return status.includes('Mostrando 2 de') && document.querySelectorAll('#datos-tabpanel tbody tr').length === 2;
    });
    const firstTipoNombre = await page
      .locator('#datos-tabpanel tbody tr')
      .first()
      .locator('td')
      .nth(1)
      .innerText();
    expect(firstTipoNombre.trim()).toBe('Punto de Atención Corresponsal Financiero');

    // Clearing search on Tipos restores default descending Puntos sort
    await page.click('#datos-clear');
    await page.waitForFunction(() => {
      const status = document.getElementById('datos-status')?.textContent || '';
      return status.includes('Mostrando 31 de');
    });
    const restoredTiposSort = page.locator('#datos-tabpanel thead th[aria-sort="descending"]');
    await expect(restoredTiposSort).toHaveCount(1);
    await expect(restoredTiposSort.first()).toContainText('Puntos');

    monitors.assertClean('Tier 3 datos search relevance');
  });

  test('Entidades zero-PAF detail card omits broken directory link while PAF-having entity retains it', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    // Zero-PAF entity (codEntidad=2896: FONDO DE GARANTÍA SPROD BANCO UNIÓN S.A., 0 puntos)
    await page.goto(`${routeUrl('/entidades/')}?entidad=2896`);
    await waitForRouteReady(page, '/entidades/');

    const detail = page.locator('#ent-detail');
    await expect(detail.locator('.detail-title')).toContainText('FONDO DE GARANTÍA SPROD BANCO UNIÓN S.A.');
    await expect(detail.locator('a[href*="directorio/?entidad="]')).toHaveCount(0);
    await expect(detail.locator('a[href*="mapa/?entidad="]')).toHaveCount(0);
    await expect(detail).toContainText('Sin puntos de atención registrados.');
    expect(await getVisibleSingleWordViolations(page)).toEqual([]);
    expect(scanForbidden(await detail.innerText())).toEqual([]);

    // PAF-having entity (codEntidad=16: Banco Unión S.A., 997 puntos) retains both links
    await page.goto(`${routeUrl('/entidades/')}?entidad=16`);
    await waitForRouteReady(page, '/entidades/');

    await expect(detail.locator('.detail-title')).toContainText('Banco Unión S.A.');
    await expect(detail.locator('a[href*="directorio/?entidad=16"]')).toHaveCount(1);
    await expect(detail.locator('a[href*="mapa/?entidad=16"]')).toHaveCount(1);

    monitors.assertClean('Tier 3 zero-PAF entity detail');
  });

  test('Directorio and Mapa handle unmatched ?entidad= cleanly and match sigla or whitespace-trimmed IDs', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    // Directorio unmatched entity -> 0 rows + clear notice; Limpiar restores full dataset
    await page.goto(`${routeUrl('/directorio/')}?entidad=999999`);
    await page.waitForLoadState('load');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);
    await expect(page.locator('#dir-status')).toContainText(
      'No se encontraron puntos para la entidad consultada.',
    );
    await expect(page.locator('#dir-table tbody tr')).toHaveCount(1);
    await expect(page.locator('#dir-table tbody tr').first()).toContainText(
      'Sin resultados para los filtros seleccionados.',
    );
    expect(scanForbidden(await page.evaluate(() => document.body.innerText))).toEqual([]);

    await page.click('#dir-clear');
    await expect(page.locator('#dir-status')).toContainText('11.814 de 11.814');
    await expect(page.locator('#dir-table tbody tr')).toHaveCount(50);

    // Mapa unmatched entity -> 0 visible points + clear notice; Limpiar restores full 11,807 points
    await page.goto(`${routeUrl('/mapa/')}?entidad=999999`);
    await page.waitForLoadState('load');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('0');
    await expect(page.locator('#mapa-status')).toContainText(
      'No se encontraron puntos para la entidad consultada.',
    );
    expect(scanForbidden(await page.evaluate(() => document.body.innerText))).toEqual([]);

    await page.click('#mapa-clear');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('11807');

    // Directorio sigla match (?entidad=BUN) and whitespace-trimmed ID (?entidad=%2016%20)
    await page.goto(`${routeUrl('/directorio/')}?entidad=BUN`);
    await waitForRouteReady(page, '/directorio/');
    expect(await page.locator('#dir-entidad').inputValue()).toBe('16');
    await expect(page.locator('#dir-status')).toContainText('997 de 11.814');

    await page.goto(`${routeUrl('/directorio/')}?entidad=%2016%20`);
    await waitForRouteReady(page, '/directorio/');
    expect(await page.locator('#dir-entidad').inputValue()).toBe('16');
    await expect(page.locator('#dir-status')).toContainText('997 de 11.814');

    // Mapa sigla match (?entidad=BUN) and whitespace-trimmed ID (?entidad=%2016%20)
    await page.goto(`${routeUrl('/mapa/')}?entidad=BUN`);
    await waitForRouteReady(page, '/mapa/');
    expect(await page.locator('#mapa-entidad').inputValue()).toBe('16');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('997');

    await page.goto(`${routeUrl('/mapa/')}?entidad=%2016%20`);
    await waitForRouteReady(page, '/mapa/');
    expect(await page.locator('#mapa-entidad').inputValue()).toBe('16');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('997');

    monitors.assertClean('Tier 3 entidad query matching');
  });

  test('Search dialog routes zero-PAF subtipo to /datos/?tabla=tipos and /datos/?tabla=Tipos works case-insensitively', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');

    await page.keyboard.press('Control+k');
    const dialog = page.locator('#editorial-search-dialog');
    await expect(dialog).toBeVisible();

    await page.fill('#editorial-search-input', 'Oficina Ferial Temporal');
    const subtipoLink = page
      .locator('#editorial-search-results .search-result-link', { hasText: 'Oficina Ferial Temporal' })
      .first();
    await expect(subtipoLink).toBeVisible();
    const href = await subtipoLink.getAttribute('href');
    expect(href).toMatch(/datos\/\?tabla=tipos$/);
    expect(href).not.toContain('directorio/?tipo=');

    await Promise.all([
      page.waitForURL(/\/datos\/\?tabla=tipos$/),
      subtipoLink.click(),
    ]);
    await waitForRouteReady(page, '/datos/');
    await expect(page.locator('#tab-tipos')).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#datos-tabpanel tbody tr')).toHaveCount(31);

    // Mixed-case ?tabla=Tipos activates the Tipos tab directly
    await page.goto(`${routeUrl('/datos/')}?tabla=Tipos`);
    await waitForRouteReady(page, '/datos/');
    await expect(page.locator('#tab-tipos')).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#datos-tabpanel tbody tr')).toHaveCount(31);

    monitors.assertClean('Tier 3 zero-PAF subtipo & case-insensitive tabla');
  });

  test('Datos rapid tab switching (Puntos -> Tipos) settles cleanly on Tipos without stale overwrite', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    // Delay directory.json so the initial Puntos fetch resolves after switching to Tipos
    await page.route('**/data/directory.json', async (route) => {
      await new Promise((resolve) => setTimeout(resolve, 250));
      await route.continue();
    });

    await page.goto(routeUrl('/datos/'));
    await page.waitForFunction(() => document.querySelectorAll('#datos-downloads-list a[download]').length === 7);

    // Immediately switch from Puntos -> Tipos while directory.json is still in flight
    await page.click('#tab-tipos');
    await expect(page.locator('#tab-tipos')).toHaveAttribute('aria-selected', 'true');
    await page.waitForFunction(
      () =>
        document.querySelectorAll('[aria-busy="true"]').length === 0 &&
        document.querySelectorAll('#datos-tabpanel tbody tr').length === 31,
    );

    // Wait past the delayed directory.json completion to ensure stale fetch does not overwrite Tipos
    await page.waitForTimeout(450);
    await expect(page.locator('#tab-tipos')).toHaveAttribute('aria-selected', 'true');
    await expect(page.locator('#datos-status')).toContainText('Mostrando 31 de 31 registros en Tipos');
    await expect(page.locator('#datos-tabpanel tbody tr')).toHaveCount(31);

    // Switching back to Puntos still loads cleanly
    await page.click('#tab-puntos');
    await expect(page.locator('#tab-puntos')).toHaveAttribute('aria-selected', 'true');
    await page.waitForFunction(
      () =>
        document.querySelectorAll('[aria-busy="true"]').length === 0 &&
        document.querySelectorAll('#datos-tabpanel tbody tr').length === 50,
    );

    await page.unroute('**/data/directory.json');
    monitors.assertClean('Tier 3 datos rapid tab switch');
  });

  test('Mapa and Directorio ignore whitespace-only ?paf=%20 without triggering error or highlight', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    await page.goto(`${routeUrl('/mapa/')}?paf=%20`);
    await waitForRouteReady(page, '/mapa/');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('11807');
    expect(await page.locator('#mapa-stage').getAttribute('data-selected-paf')).toBe('');
    await expect(page.locator('#mapa-detail')).toContainText(
      'Seleccione un punto en el mapa o en la lista de cercanos para ver su ficha completa.',
    );
    await expect(page.locator('#mapa-detail')).not.toContainText('ubicación verificada');

    await page.goto(`${routeUrl('/directorio/')}?paf=%20`);
    await waitForRouteReady(page, '/directorio/');
    await expect(page.locator('#dir-status')).toContainText('11.814 de 11.814');
    await expect(page.locator('#dir-table tbody tr.is-highlighted')).toHaveCount(0);

    monitors.assertClean('Tier 3 whitespace paf guard');
  });

  test('Global search preserves fetch-failure notice on transient error and recovers on reopen', async ({ page }) => {
    const pageErrors = [];
    const externalRequests = [];
    const failedLocalResponses = [];
    page.on('pageerror', (err) => pageErrors.push(String(err)));
    page.on('request', (req) => {
      if (!ALLOWED_ORIGIN_RE.test(req.url())) externalRequests.push(req.url());
    });
    page.on('response', (res) => {
      if (ALLOWED_ORIGIN_RE.test(res.url()) && res.status() >= 400) {
        failedLocalResponses.push(`${res.status()} ${res.url()}`);
      }
    });

    let searchAttempts = 0;
    await page.route('**/data/search-index.json', async (route) => {
      searchAttempts += 1;
      if (searchAttempts === 1) {
        await route.abort('failed');
        return;
      }
      await route.continue();
    });

    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');

    const dialog = page.locator('#editorial-search-dialog');
    await page.click('[data-search-open]');
    await expect(dialog).toBeVisible();
    await expect(page.locator('#editorial-search-status')).toHaveText(
      'No se pudo cargar el índice de búsqueda.',
    );
    await expect(page.locator('#editorial-search-results li')).toHaveCount(0);

    // Typing while unloaded must NOT clobber the error notice with "0 resultados"
    await page.fill('#editorial-search-input', 'La Paz');
    await expect(page.locator('#editorial-search-status')).toHaveText(
      'No se pudo cargar el índice de búsqueda.',
    );
    await expect(page.locator('#editorial-search-results li')).toHaveCount(0);

    // Clear input, close, and reopen -> retries cleanly and loads all 417 entries
    await page.fill('#editorial-search-input', '');
    await page.keyboard.press('Escape');
    await expect(dialog).toBeHidden();

    await page.click('[data-search-open]');
    await expect(dialog).toBeVisible();
    await expect(page.locator('#editorial-search-status')).toHaveText(
      '417 elementos disponibles sin conexión',
    );
    expect(searchAttempts).toBe(2);
    expect(await page.locator('#editorial-search-results .search-result-link').count()).toBeGreaterThan(0);

    await page.unroute('**/data/search-index.json');
    expect(pageErrors).toEqual([]);
    expect(externalRequests).toEqual([]);
    expect(failedLocalResponses).toEqual([]);
  });

  test('Mapa enforces selectedPoint in filteredPoints for contradictory ?entidad=&paf= params', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    // Contradictory unmatched entity + existing mappable PAF 1518
    await page.goto(`${routeUrl('/mapa/')}?entidad=999999&paf=1518`);
    await page.waitForLoadState('load');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('0');
    expect(await page.locator('#mapa-stage').getAttribute('data-selected-paf')).toBe('');
    expect(Number(await page.locator('#mapa-stage').getAttribute('data-zoom-k'))).toBe(1);
    await expect(page.locator('#mapa-status')).toContainText(
      'No se encontraron puntos para la entidad consultada.',
    );
    await expect(page.locator('#mapa-detail')).toContainText(
      'Este punto no coincide con los filtros seleccionados.',
    );
    await expect(page.locator('#mapa-detail')).not.toContainText('La Primera');
    expect(scanForbidden(await page.evaluate(() => document.body.innerText))).toEqual([]);

    // Contradictory valid entity 16 (Banco Unión) + PAF 1518 (entity 2636 La Primera)
    await page.goto(`${routeUrl('/mapa/')}?entidad=16&paf=1518`);
    await waitForRouteReady(page, '/mapa/');
    expect(await page.locator('#mapa-entidad').inputValue()).toBe('16');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('997');
    expect(await page.locator('#mapa-stage').getAttribute('data-selected-paf')).toBe('');
    await expect(page.locator('#mapa-detail')).toContainText(
      'Este punto no coincide con los filtros seleccionados.',
    );
    await expect(page.locator('#mapa-detail')).not.toContainText('La Primera');
    expect(scanForbidden(await page.evaluate(() => document.body.innerText))).toEqual([]);

    // Changing filter clears stale mismatch notice back to default prompt
    await page.selectOption('#mapa-entidad', '');
    await expect(page.locator('#mapa-detail')).toContainText(
      'Seleccione un punto en el mapa o en la lista de cercanos para ver su ficha completa.',
    );

    // Legitimate matching filter + PAF 11727 (Banco Unión) selects and zooms cleanly
    await page.goto(`${routeUrl('/mapa/')}?entidad=16&paf=11727`);
    await waitForRouteReady(page, '/mapa/');
    expect(await page.locator('#mapa-entidad').inputValue()).toBe('16');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('997');
    expect(await page.locator('#mapa-stage').getAttribute('data-selected-paf')).toBe('11727');
    expect(Number(await page.locator('#mapa-stage').getAttribute('data-zoom-k'))).toBe(14);
    await expect(page.locator('#mapa-detail')).toContainText('Banco Unión');

    monitors.assertClean('Tier 3 mapa paf filter invariant');
  });

  test('Mapa clears stale nearest state on invalid coords, supports Unicode minus/+ coords, and uses singular small-N copy', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/mapa/'));
    await waitForRouteReady(page, '/mapa/');

    // Unicode minus (U+2212) with comma decimals succeeds and selects PAF 1518
    await page.fill('#geo-lat', '−16,4957');
    await page.fill('#geo-lon', '−68,1336');
    await page.click('#geo-form button[type="submit"]');
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(5);
    expect(await page.locator('#nearest-list .nearest-item').first().getAttribute('data-paf')).toBe('1518');
    await expect(page.locator('#mapa-detail')).toContainText('Distancia');
    await expect(page.locator('#geo-status')).not.toHaveClass(/is-error/);

    // Explicit leading '+' coordinates succeed with 5 finite km results
    await page.fill('#geo-lat', '+14.83442');
    await page.fill('#geo-lon', '+115.09683');
    await page.click('#geo-form button[type="submit"]');
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(5);
    await expect(page.locator('#geo-status')).not.toHaveClass(/is-error/);
    await expect(page.locator('#nearest-list .nearest-item').first()).toContainText('km');

    // Invalid coordinates clear stale nearest list, detail distance, and userLocation
    await page.fill('#geo-lat', '95');
    await page.fill('#geo-lon', 'abc');
    await page.click('#geo-form button[type="submit"]');
    await expect(page.locator('#geo-status')).toHaveClass(/is-error/);
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(0);
    await expect(page.locator('#mapa-detail')).not.toContainText('Distancia');

    // Subsequent filter change must NOT resurrect stale nearest results
    await page.selectOption('#mapa-depto', 'Potosí');
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(0);
    await expect(page.locator('#geo-status')).not.toContainText('Coordenadas:');

    // 1-PAF entity (Aerocambio, codEntidad=2067) shows exact singular Spanish count
    await page.goto(`${routeUrl('/mapa/')}?entidad=2067`);
    await waitForRouteReady(page, '/mapa/');
    await page.fill('#geo-lat', '-16.4957');
    await page.fill('#geo-lon', '-68.1336');
    await page.click('#geo-form button[type="submit"]');
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(1);
    await expect(page.locator('#geo-status')).toContainText(
      '1 punto más cercano calculado entre 1 ubicación visible.',
    );
    await expect(page.locator('#geo-status')).not.toContainText('5 puntos');

    monitors.assertClean('Tier 3 mapa coord hardening');
  });

  test('Mapa responsive canvas ratio, direct canvas hit-testing, zoom/fit controls, secondary nearest, and geolocation', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    for (const vp of [
      { width: 320, height: 568, clickHit: true },
      { width: 667, height: 375, clickHit: true },
      { width: 1440, height: 900, clickHit: true },
    ]) {
      await page.setViewportSize({ width: vp.width, height: vp.height });
      await page.goto(`${routeUrl('/mapa/')}?entidad=2067`);
      await waitForRouteReady(page, '/mapa/');

      const metrics = await page.evaluate(() => {
        const canvas = document.getElementById('mapa-canvas');
        const rect = canvas.getBoundingClientRect();
        const dpr = Math.min(window.devicePixelRatio || 1, 2);
        return {
          cw: canvas.width / dpr,
          ch: canvas.height / dpr,
          rw: rect.width,
          rh: rect.height,
        };
      });
      expect(Math.abs(metrics.cw - Math.round(metrics.rw))).toBeLessThanOrEqual(1);
      expect(Math.abs(metrics.ch - Math.round(metrics.rh))).toBeLessThanOrEqual(1);

      if (vp.clickHit) {
        const canvasLoc = page.locator('#mapa-canvas');
        await canvasLoc.scrollIntoViewIfNeeded();
        await canvasLoc.click();
        await expect(page.locator('#mapa-stage')).toHaveAttribute('data-selected-paf', '11738');
        await expect(page.locator('#mapa-detail')).toContainText('Aerocambio');
      }
    }

    // Zoom-in -> Zoom-out -> Reset -> Fit + secondary nearest item selection
    await page.setViewportSize({ width: 1440, height: 900 });
    await page.goto(routeUrl('/mapa/'));
    await waitForRouteReady(page, '/mapa/');

    await page.click('[data-map-action="zoom-in"]');
    const kIn = Number(await page.locator('#mapa-stage').getAttribute('data-zoom-k'));
    expect(kIn).toBeGreaterThan(1);

    await page.click('[data-map-action="zoom-out"]');
    const kOut = Number(await page.locator('#mapa-stage').getAttribute('data-zoom-k'));
    expect(kOut).toBeLessThan(kIn);

    await page.selectOption('#mapa-depto', 'Tarija');
    await page.click('[data-map-action="reset"]');
    expect(Number(await page.locator('#mapa-stage').getAttribute('data-zoom-k'))).toBe(1);
    await page.click('[data-map-action="fit"]');
    expect(Number(await page.locator('#mapa-stage').getAttribute('data-zoom-k'))).toBeGreaterThan(1);

    // Secondary item in #nearest-list switches selection and moves .is-selected
    await page.selectOption('#mapa-depto', '');
    await page.locator('[data-city-preset][data-city="La Paz"]').click();
    const nearestItems = page.locator('#nearest-list .nearest-item');
    await expect(nearestItems).toHaveCount(5);
    const secondPaf = await nearestItems.nth(1).getAttribute('data-paf');
    await nearestItems.nth(1).click();
    await expect(page.locator('#mapa-stage')).toHaveAttribute('data-selected-paf', secondPaf);
    await expect(nearestItems.nth(1)).toHaveClass(/is-selected/);
    await expect(nearestItems.nth(0)).not.toHaveClass(/is-selected/);

    // Geolocation timeout error (code 3) -> clear Spanish notice + focus #geo-lat
    await page.evaluate(() => {
      Object.defineProperty(navigator, 'geolocation', {
        configurable: true,
        value: {
          getCurrentPosition: (_ok, err) => err({ code: 3, message: 'timeout' }),
        },
      });
    });
    await page.click('#geo-locate-btn');
    await expect(page.locator('#geo-status')).toContainText('Tiempo de espera agotado');
    expect(await page.evaluate(() => document.activeElement?.id)).toBe('geo-lat');

    // Geolocation success callback -> populates inputs, computes 5 nearest with PAF 1518 #1
    await page.evaluate(() => {
      Object.defineProperty(navigator, 'geolocation', {
        configurable: true,
        value: {
          getCurrentPosition: (ok) =>
            ok({ coords: { latitude: -16.4957, longitude: -68.1336 } }),
        },
      });
    });
    await page.click('#geo-locate-btn');
    await expect(page.locator('#geo-status')).toContainText('Mi ubicación:');
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(5);
    expect(await page.locator('#nearest-list .nearest-item').first().getAttribute('data-paf')).toBe('1518');
    expect(await page.locator('#geo-lat').inputValue()).toContain('-16');
    expect(await page.locator('#geo-lon').inputValue()).toContain('-68');

    monitors.assertClean('Tier 3 mapa canvas hit-test and geolocation');
  });

  test('Datos recovers cleanly from transient tab fetch failure without stuck aria-busy or stale rows', async ({ page }) => {
    const pageErrors = [];
    const externalRequests = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('request', (req) => {
      const url = req.url();
      if (!ALLOWED_ORIGIN_RE.test(url)) externalRequests.push(url);
    });

    let entAttempts = 0;
    await page.route('**/data/entities.json', async (route) => {
      entAttempts += 1;
      if (entAttempts === 1) {
        await route.abort('failed');
      } else {
        await route.continue();
      }
    });

    await page.goto(routeUrl('/datos/'));
    await waitForRouteReady(page, '/datos/');
    await expect(page.locator('#datos-tabpanel tbody tr')).toHaveCount(50);

    // First click on Entidades tab fails gracefully: 0 pageerror, no aria-busy, 0 stale rows
    await page.click('#tab-entidades');
    await expect(page.locator('#datos-status')).toContainText('No se pudo cargar');
    expect(await page.locator('#datos-tabpanel').getAttribute('aria-busy')).toBeNull();
    await expect(page.locator('#datos-tabpanel tbody tr')).toHaveCount(0);
    expect(pageErrors).toEqual([]);

    // Second click recovers cleanly with all 344 entity rows
    await page.click('#tab-entidades');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);
    await expect(page.locator('#datos-status')).toContainText('344');
    await expect(page.locator('#datos-tabpanel tbody tr')).toHaveCount(344);
    expect(entAttempts).toBe(2);

    await page.unroute('**/data/entities.json');
    expect(pageErrors).toEqual([]);
    expect(externalRequests).toEqual([]);
  });

  test('Mobile skip-link keeps h1 visible below wrapped sticky header at 390x844, 375x667, and 320x568', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);

    for (const vp of [
      { width: 390, height: 844 },
      { width: 375, height: 667 },
      { width: 320, height: 568 },
    ]) {
      await page.setViewportSize(vp);
      await page.goto(routeUrl('/'));
      await waitForRouteReady(page, '/');

      await page.evaluate(() => window.scrollTo(0, 600));
      const skipLink = page.locator('a[href="#contenido"]');
      await skipLink.focus();
      await skipLink.click();

      const rects = await page.evaluate(() => {
        const header = document.querySelector('header.site-header').getBoundingClientRect();
        const h1 = document.getElementById('contenido').getBoundingClientRect();
        return { headerBottom: header.bottom, h1Top: h1.top };
      });
      expect(
        rects.h1Top,
        `h1 top (${rects.h1Top}) must clear header bottom (${rects.headerBottom}) at ${vp.width}x${vp.height}`,
      ).toBeGreaterThanOrEqual(rects.headerBottom - 1);
    }

    monitors.assertClean('Tier 3 mobile skip-link');
  });

  test('Entidades syncs .is-highlighted and aria-pressed on click/keyboard selection and supports coverage filters', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(`${routeUrl('/entidades/')}?entidad=16`);
    await waitForRouteReady(page, '/entidades/');

    await expect(page.locator('#ent-table tbody tr.is-highlighted')).toHaveCount(1);
    await expect(page.locator('#ent-table tbody tr.is-highlighted')).toContainText('Banco Unión');
    await expect(page.locator('#ent-table tbody .table-row-btn[aria-pressed="true"]')).toHaveCount(1);
    await expect(page.locator('#ent-table tbody .table-row-btn[aria-pressed="true"]')).toContainText('Banco Unión');

    // Keyboard Enter on .table-row-btn for Banco Solidario updates detail, highlight, and aria-pressed
    const solidarioBtn = page.locator('#ent-table tbody .table-row-btn', { hasText: 'Banco Solidario' }).first();
    await solidarioBtn.focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#ent-detail .detail-title')).toContainText('Banco Solidario');
    await expect(page.locator('#ent-table tbody tr.is-highlighted')).toHaveCount(1);
    await expect(page.locator('#ent-table tbody tr.is-highlighted')).toContainText('Banco Solidario');
    await expect(page.locator('#ent-table tbody tr.is-highlighted')).not.toContainText('Banco Unión');
    await expect(solidarioBtn).toHaveAttribute('aria-pressed', 'true');
    await expect(page.locator('#ent-table tbody .table-row-btn[aria-pressed="true"]')).toHaveCount(1);

    // Mouse click on a non-button cell (onRowClick path) also syncs detail, highlight, and aria-pressed
    const bnbRow = page.locator('#ent-table tbody tr', { hasText: 'Banco Nacional de Bolivia' }).first();
    await bnbRow.locator('td').nth(1).click();
    await expect(page.locator('#ent-detail .detail-title')).toContainText('Banco Nacional de Bolivia');
    await expect(bnbRow).toHaveClass(/is-highlighted/);
    await expect(bnbRow.locator('.table-row-btn')).toHaveAttribute('aria-pressed', 'true');
    await expect(solidarioBtn).toHaveAttribute('aria-pressed', 'false');
    await expect(page.locator('#ent-table tbody .table-row-btn[aria-pressed="true"]')).toHaveCount(1);

    // Coverage filters: sin-puntos (62 rows + empty chart note) + keyboard selection of a zero-PAF entity
    await page.selectOption('#ent-cobertura', 'sin-puntos');
    await expect(page.locator('#ent-table tbody tr')).toHaveCount(62);
    await expect(page.locator('#ent-top-chart')).toContainText(
      'Sin entidades con puntos físicos para los filtros seleccionados.',
    );
    const firstZeroPafBtn = page.locator('#ent-table tbody .table-row-btn').first();
    const zeroPafName = (await firstZeroPafBtn.textContent()).trim();
    await firstZeroPafBtn.focus();
    await page.keyboard.press('Enter');
    await expect(page.locator('#ent-detail .detail-title')).toContainText(zeroPafName);
    await expect(page.locator('#ent-table tbody tr.is-highlighted')).toHaveCount(1);
    await expect(firstZeroPafBtn).toHaveAttribute('aria-pressed', 'true');

    await page.selectOption('#ent-cobertura', 'con-puntos');
    await expect(page.locator('#ent-table tbody tr')).toHaveCount(282);

    // Clear resets all filters, restores 344 rows, clears highlight/detail/URL search
    await page.click('#ent-clear');
    await expect(page.locator('#ent-table tbody tr')).toHaveCount(344);
    await expect(page.locator('#ent-table tbody tr.is-highlighted')).toHaveCount(0);
    await expect(page.locator('#ent-table tbody .table-row-btn[aria-pressed="true"]')).toHaveCount(0);
    await expect(page.locator('#ent-detail')).toContainText(
      'Haga clic en cualquier entidad del listado',
    );
    expect(await page.evaluate(() => window.location.search)).toBe('');

    monitors.assertClean('Tier 3 entidades row highlight and filters');
  });

  test('Mapa preset switch while filtered to 0 points updates userLocation and does not resurrect prior city', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/mapa/'));
    await waitForRouteReady(page, '/mapa/');

    // 1. Select La Paz preset -> PAF 1518
    await page.locator('[data-city-preset][data-city="La Paz"]').click();
    await expect(page.locator('#geo-status')).toContainText('La Paz:');
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(5);
    expect(await page.locator('#nearest-list .nearest-item').first().getAttribute('data-paf')).toBe('1518');

    // 2. Filter text to 0 visible points
    await page.fill('#mapa-texto', 'zzzz_no_such_point_999');
    await expect(page.locator('#mapa-stage')).toHaveAttribute('data-visible-count', '0');
    await expect(page.locator('#geo-status')).toContainText('No hay puntos visibles');

    // 3. Switch to Santa Cruz preset while 0 points are visible
    await page.locator('[data-city-preset][data-city="Santa Cruz"]').click();
    await expect(page.locator('#geo-status')).toContainText('No hay puntos visibles');
    expect(await page.locator('#geo-lat').inputValue()).toContain('-17');
    expect(await page.locator('#geo-lon').inputValue()).toContain('-63');

    // 4. Clear text filter -> must calculate Santa Cruz (PAF 15428), NOT resurrect La Paz
    await page.fill('#mapa-texto', '');
    await expect(page.locator('#mapa-stage')).toHaveAttribute('data-visible-count', '11807');
    await expect(page.locator('#geo-status')).toContainText('Santa Cruz:');
    await expect(page.locator('#geo-status')).not.toContainText('La Paz:');
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(5);
    expect(await page.locator('#nearest-list .nearest-item').first().getAttribute('data-paf')).toBe('15428');

    monitors.assertClean('Tier 3 mapa empty-filter preset state');
  });

  test('Resumen handles summary.json failure gracefully with Spanish fallback and zero stuck aria-busy', async ({ page }) => {
    const pageErrors = [];
    const externalRequests = [];
    page.on('pageerror', (err) => pageErrors.push(err.message));
    page.on('request', (req) => {
      const url = req.url();
      if (!ALLOWED_ORIGIN_RE.test(url)) externalRequests.push(url);
    });

    await page.route('**/data/summary.json', async (route) => {
      await route.abort('failed');
    });

    await page.goto(routeUrl('/'));
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0, {
      timeout: 15000,
    });

    for (const id of [
      '#overview-choropleth',
      '#overview-dept-bars',
      '#overview-group-bars',
      '#overview-top-entities',
    ]) {
      await expect(page.locator(id)).toContainText('No se pudo cargar');
    }

    const bodyText = await page.evaluate(() => document.body.innerText);
    expect(bodyText).not.toContain('RuntimeError');
    expect(bodyText).not.toContain('choroplethChart');
    expect(bodyText).not.toContain('deptBarsChart');
    expect(bodyText).toContain('No se pudo cargar');
    expect(scanForbidden(bodyText)).toEqual([]);
    expect(pageErrors).toEqual([]);
    expect(externalRequests).toEqual([]);

    await page.unroute('**/data/summary.json');
  });

  test('Global search / shortcut, editable target guard, backdrop light-dismiss, and close button', async ({ page }) => {
    const monitors = attachRuntimeMonitors(page);
    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');

    const dialog = page.locator('#editorial-search-dialog');

    // '/' opens search dialog when focus is not in an editable field
    await page.keyboard.press('/');
    await expect(dialog).toBeVisible();

    // Clicking outside the dialog box (backdrop) dismisses it
    await page.mouse.click(10, 10);
    await expect(dialog).toBeHidden();

    // Reopen via '/' and dismiss via [data-search-close]
    await page.keyboard.press('/');
    await expect(dialog).toBeVisible();
    await page.click('[data-search-close]');
    await expect(dialog).toBeHidden();

    // Typing '/' inside an editable input on /directorio/ must NOT open the modal
    await page.goto(routeUrl('/directorio/'));
    await waitForRouteReady(page, '/directorio/');
    await page.locator('#dir-texto').focus();
    await page.keyboard.type('/');
    await expect(dialog).toBeHidden();
    expect(await page.locator('#dir-texto').inputValue()).toBe('/');

    monitors.assertClean('Tier 3 global search shortcuts and dismiss');
  });
});

// ============================================================================
// TIER 4 — End-to-End Multi-Route Civic Journey
// ============================================================================
test.describe('Tier 4 — Full Civic E2E Journey', () => {
  test('Resumen -> Santa Cruz choropleth -> Mapa preset -> Directorio -> Entidades -> Datos CSV download', async ({ page, request }) => {
    const monitors = attachRuntimeMonitors(page);

    // 1. Start at Resumen
    await page.goto(routeUrl('/'));
    await waitForRouteReady(page, '/');

    // 2. Click Santa Cruz on choropleth -> /mapa/?depto=Santa%20Cruz
    await Promise.all([
      page.waitForURL(/\/mapa\/\?depto=Santa/),
      clickDepartmentPath(page, 'Santa Cruz'),
    ]);
    await waitForRouteReady(page, '/mapa/');
    expect(await page.locator('#mapa-stage').getAttribute('data-visible-count')).toBe('4002');

    // 3. Click Santa Cruz city preset -> select #1 nearest -> navigate to /directorio/
    await page.locator('[data-city-preset][data-city="Santa Cruz"]').click();
    await expect(page.locator('#nearest-list .nearest-item')).toHaveCount(5);
    expect(await page.locator('#nearest-list .nearest-item').first().getAttribute('data-paf')).toBe('15428');

    await Promise.all([
      page.waitForURL(/\/directorio\/\?entidad=/),
      page.locator('#mapa-detail a', { hasText: 'Ver en directorio →' }).click(),
    ]);
    await waitForRouteReady(page, '/directorio/');

    // 4. Open offline search dialog via Ctrl+K and navigate to Entidades
    await page.keyboard.press('Control+k');
    await page.fill('#editorial-search-input', 'Entidades');
    await Promise.all([
      page.waitForURL(/\/entidades\//),
      page.locator('#editorial-search-results .search-result-link', { hasText: 'Entidades' }).first().click(),
    ]);
    await waitForRouteReady(page, '/entidades/');

    // 5. Navigate via navbar to Datos, switch to Tipos, verify CSV download HTTP 200
    await Promise.all([
      page.waitForURL(/\/datos\//),
      page.locator('nav a', { hasText: 'Datos' }).click(),
    ]);
    await waitForRouteReady(page, '/datos/');
    await page.click('#tab-tipos');
    await page.waitForFunction(() => document.querySelectorAll('[aria-busy="true"]').length === 0);

    const tiposCsvHref = await page
      .locator('#datos-downloads-list a[download="tipos_punto_atencion.csv"]')
      .evaluate((a) => a.href);
    const csvRes = await request.get(tiposCsvHref);
    expect(csvRes.status()).toBe(200);
    expect((await csvRes.text()).split('\n').length).toBeGreaterThanOrEqual(32);

    monitors.assertClean('Tier 4 civic E2E journey');
  });
});
