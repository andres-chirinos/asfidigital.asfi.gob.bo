import { Runtime } from '@observablehq/runtime';
import { Inspector } from '@observablehq/inspector';
import { Library } from '@observablehq/stdlib';
import * as Plot from '@observablehq/plot';
import * as Inputs from '@observablehq/inputs';
import * as d3 from 'd3';
import '@observablehq/inputs/dist/index.css';
import { normalizeSpanish } from '../data/catalog.js';

export const PALETTE = {
  accent: '#1D4E6E',
  accentSoft: '#EBF2F6',
  danger: '#B84A39',
  dangerSoft: '#F9ECEA',
  warn: '#C27D2C',
  warnSoft: '#FBF4EA',
  ink: '#1B2024',
  inkMuted: '#5A626A',
  inkSubtle: '#848C94',
  border: '#E4E2DC',
  borderStrong: '#CBC8BF',
  bg: '#FAFAF8',
  surface: '#FFFFFF',
  green: '#3D6B5E',
  cyan: '#3A748A',
  purple: '#6B5478',
  umber: '#8C5A4B',
};

export const EDITORIAL_CATEGORICAL = [
  '#1D4E6E',
  '#B84A39',
  '#C27D2C',
  '#3D6B5E',
  '#5A626A',
  '#3A748A',
  '#8C5A4B',
  '#6B5478',
  '#848C94',
];

export const PLOT_STYLE = {
  background: 'transparent',
  color: '#1B2024',
  fontSize: '12px',
  fontFamily: "'Inter', system-ui, -apple-system, 'Segoe UI', sans-serif",
};

export const ES_COLLATOR = new Intl.Collator('es', {
  numeric: true,
  sensitivity: 'base',
});

export function getBaseUrl() {
  const raw = document.body?.dataset?.base || '/';
  return raw.endsWith('/') ? raw : `${raw}/`;
}

export function resolveDataUrl(relativePath) {
  const base = getBaseUrl();
  const clean = String(relativePath || '').replace(/^\/+/, '');
  return new URL(clean, new URL(base, window.location.origin)).toString();
}

export function resolveAppHref(relativePath) {
  const base = getBaseUrl();
  const clean = String(relativePath || '').replace(/^\/+/, '');
  return `${base}${clean}`;
}

export function resolveEl(target) {
  if (!target) return null;
  if (typeof target === 'string') return document.querySelector(target);
  return target;
}

export function createOjsModule() {
  const builtins = Object.assign(new Library(), {
    Plot: () => Plot,
    Inputs: () => Inputs,
    d3: () => d3,
  });
  const runtime = new Runtime(builtins);
  const main = runtime.module();
  main.define('baseUrl', () => getBaseUrl());
  return { runtime, main, Plot, Inputs, d3 };
}

export function defineView(main, name, target, fn, deps = []) {
  const el = resolveEl(target);
  if (!el) return null;
  el.innerHTML = '';
  main.variable(Inspector.into(el)()).define(`viewof ${name}`, deps, fn);
  return main.variable().define(name, ['Generators', `viewof ${name}`], (G, view) => G.input(view));
}

export function defineChart(main, name, target, fn, deps = []) {
  const el = resolveEl(target);
  if (!el) return null;
  el.innerHTML = '';
  return main.variable(Inspector.into(el)()).define(name, deps, fn);
}

export function defineResponsiveWidth(main, target, minWidth = 280, maxWidth = 1140) {
  const el = resolveEl(target);
  const clamp = (w) => Math.max(minWidth, Math.min(maxWidth, Math.floor(w || 540)));
  return main.define('width', ['Generators'], (Generators) =>
    Generators.observe((notify) => {
      let timer = null;
      const measure = () => {
        const w = el ? el.getBoundingClientRect().width : window.innerWidth - 48;
        notify(clamp(w));
      };
      measure();
      const ro =
        typeof ResizeObserver !== 'undefined' && el
          ? new ResizeObserver(() => {
              clearTimeout(timer);
              timer = setTimeout(measure, 90);
            })
          : null;
      if (ro && el) ro.observe(el);
      const onResize = () => {
        clearTimeout(timer);
        timer = setTimeout(measure, 90);
      };
      window.addEventListener('resize', onResize);
      return () => {
        clearTimeout(timer);
        if (ro) ro.disconnect();
        window.removeEventListener('resize', onResize);
      };
    }),
  );
}

export function toNum(v) {
  if (v === null || v === undefined) return null;
  if (typeof v === 'number') return Number.isFinite(v) ? v : null;
  const s = String(v).trim();
  if (!s || s === 'NA' || s === 'NaN') return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

export function fmtInt(v) {
  const n = toNum(v);
  if (n === null) return '—';
  return Math.round(n).toLocaleString('es-BO');
}

export function fmtDec(v, digits = 1) {
  const n = toNum(v);
  if (n === null) return '—';
  return n.toLocaleString('es-BO', {
    minimumFractionDigits: digits,
    maximumFractionDigits: digits,
  });
}

export function fmtPct(v, digits = 1) {
  const n = toNum(v);
  if (n === null) return '—';
  return `${fmtDec(n, digits)}%`;
}

export function normalizeText(value) {
  return normalizeSpanish(value);
}

function resolveLookupValue(valuesByDepto, depto) {
  if (!valuesByDepto) return null;
  if (valuesByDepto instanceof Map) {
    if (valuesByDepto.has(depto)) return toNum(valuesByDepto.get(depto));
    const norm = normalizeSpanish(depto);
    for (const [k, v] of valuesByDepto.entries()) {
      if (normalizeSpanish(k) === norm) return toNum(v);
    }
    return null;
  }
  if (typeof valuesByDepto === 'object') {
    if (Object.prototype.hasOwnProperty.call(valuesByDepto, depto)) {
      return toNum(valuesByDepto[depto]);
    }
    const norm = normalizeSpanish(depto);
    for (const [k, v] of Object.entries(valuesByDepto)) {
      if (normalizeSpanish(k) === norm) return toNum(v);
    }
  }
  return null;
}

const LABEL_OFFSETS = {
  Chuquisaca: [4, 4],
  Cochabamba: [0, 2],
  Oruro: [-2, 2],
  'La Paz': [-4, 10],
  Potosí: [-4, 6],
  Tarija: [2, 2],
  Beni: [0, 4],
  Pando: [0, 2],
  'Santa Cruz': [0, 0],
};

/**
 * Render an interactive offline SVG choropleth map of Bolivia's 9 departments.
 */
export function renderBoliviaChoropleth(container, options = {}) {
  const opts =
    container && typeof container === 'object' && !(container instanceof Element)
      ? container
      : options;
  const host =
    container instanceof Element || typeof container === 'string'
      ? resolveEl(container)
      : null;

  const {
    geojson,
    valuesByDepto = {},
    formatValue = (v) => fmtInt(v),
    legendLabel = 'Puntos de atención',
    selectedDepto = null,
    onSelect = null,
    colorRange = ['#EBF2F6', '#1D4E6E'],
    emptyLabel = 'Sin dato',
  } = opts;

  const wrap = document.createElement('div');
  wrap.className = 'choropleth-wrap';

  if (!geojson || !Array.isArray(geojson.features) || geojson.features.length === 0) {
    wrap.textContent = 'Mapa no disponible.';
    if (host) {
      host.innerHTML = '';
      host.appendChild(wrap);
    }
    return wrap;
  }

  const stage = document.createElement('div');
  stage.className = 'choropleth-stage';

  const tooltip = document.createElement('div');
  tooltip.className = 'choropleth-tooltip';
  tooltip.hidden = true;
  tooltip.setAttribute('aria-live', 'polite');

  const values = geojson.features
    .map((f) => resolveLookupValue(valuesByDepto, f.properties?.departamento))
    .filter((v) => v !== null);

  const minVal = values.length ? d3.min(values) : 0;
  const maxVal = values.length ? d3.max(values) : 1;
  const domainMax = maxVal === minVal ? minVal + 1 : maxVal;

  const colorScale = d3
    .scaleSequential()
    .domain([minVal, domainMax])
    .interpolator(d3.interpolateRgb(colorRange[0], colorRange[1]));

  const width = 460;
  const height = 490;
  const projection = d3.geoMercator().fitExtent(
    [
      [18, 16],
      [width - 18, height - 16],
    ],
    geojson,
  );
  const pathGen = d3.geoPath(projection);

  const svg = d3
    .create('svg')
    .attr('class', 'choropleth-svg')
    .attr('viewBox', `0 0 ${width} ${height}`)
    .attr('role', 'group')
    .attr('aria-label', 'Mapa departamental de Bolivia');

  const mapGroup = svg.append('g').attr('class', 'choropleth-departments');

  function showTooltip(feature, val) {
    const depto = feature.properties?.departamento || '';
    const capital = feature.properties?.capital || '';
    const formatted = val !== null ? formatValue(val) : emptyLabel;
    tooltip.innerHTML = '';
    const titleEl = document.createElement('strong');
    titleEl.textContent = depto;
    const valEl = document.createElement('div');
    valEl.textContent = formatted;
    tooltip.append(titleEl, valEl);
    if (capital) {
      const capEl = document.createElement('div');
      capEl.style.color = '#5A626A';
      capEl.style.fontSize = '0.72rem';
      capEl.textContent = `Capital: ${capital}`;
      tooltip.appendChild(capEl);
    }
    tooltip.hidden = false;
  }

  function hideTooltip() {
    tooltip.hidden = true;
  }

  for (const feature of geojson.features) {
    const depto = feature.properties?.departamento || '';
    const slug = feature.properties?.slug || '';
    const val = resolveLookupValue(valuesByDepto, depto);
    const formatted = val !== null ? formatValue(val) : emptyLabel;
    const isSelected = Boolean(
      selectedDepto && normalizeSpanish(selectedDepto) === normalizeSpanish(depto),
    );

    const pathEl = mapGroup
      .append('path')
      .datum(feature)
      .attr('d', pathGen)
      .attr('class', isSelected ? 'dept-path is-selected' : 'dept-path')
      .attr('data-depto', depto)
      .attr('data-slug', slug)
      .attr('fill', val !== null ? colorScale(val) : '#F0EEE9')
      .attr('role', 'button')
      .attr('tabindex', '0')
      .attr('aria-label', `${depto}: ${formatted}`)
      .attr('aria-pressed', isSelected ? 'true' : 'false');

    pathEl
      .on('mouseenter', () => showTooltip(feature, val))
      .on('focus', () => showTooltip(feature, val))
      .on('mouseleave', () => hideTooltip())
      .on('blur', () => hideTooltip())
      .on('click', () => {
        if (typeof onSelect === 'function') {
          onSelect(depto, feature, val);
        }
      })
      .on('keydown', (event) => {
        if (event.key === 'Enter' || event.key === ' ') {
          event.preventDefault();
          if (typeof onSelect === 'function') {
            onSelect(depto, feature, val);
          }
        }
      });
  }

  const labelGroup = svg
    .append('g')
    .attr('class', 'choropleth-labels')
    .attr('aria-hidden', 'true');
  for (const feature of geojson.features) {
    const depto = feature.properties?.departamento || '';
    const [cx, cy] = pathGen.centroid(feature);
    if (!Number.isFinite(cx) || !Number.isFinite(cy)) continue;
    const [dx, dy] = LABEL_OFFSETS[depto] || [0, 0];
    labelGroup
      .append('text')
      .attr('class', 'dept-label')
      .attr('x', cx + dx)
      .attr('y', cy + dy)
      .text(depto);
  }

  stage.append(svg.node(), tooltip);
  wrap.appendChild(stage);

  const legend = document.createElement('div');
  legend.className = 'choropleth-legend';

  const legendTitle = document.createElement('span');
  legendTitle.textContent = legendLabel;

  const legendBar = document.createElement('span');
  legendBar.className = 'choropleth-legend-bar';

  const minLabel = document.createElement('span');
  minLabel.textContent = values.length ? formatValue(minVal) : emptyLabel;

  const grad = document.createElement('span');
  grad.className = 'choropleth-gradient';
  grad.style.background = `linear-gradient(90deg, ${colorRange[0]} 0%, ${colorRange[1]} 100%)`;

  const maxLabel = document.createElement('span');
  maxLabel.textContent = values.length ? formatValue(maxVal) : emptyLabel;

  legendBar.append(minLabel, grad, maxLabel);
  legend.append(legendTitle, legendBar);
  wrap.appendChild(legend);

  if (host) {
    host.innerHTML = '';
    host.appendChild(wrap);
  }
  return wrap;
}

let tableCounter = 0;

function isNumericCol(col) {
  return (
    col.align === 'right' ||
    col.type === 'int' ||
    col.type === 'dec' ||
    col.type === 'pct'
  );
}

function formatTableCell(col, rawVal, row) {
  if (typeof col.format === 'function') {
    return col.format(rawVal, row);
  }
  if (col.type === 'int') return fmtInt(rawVal);
  if (col.type === 'dec') return fmtDec(rawVal, col.digits ?? 1);
  if (col.type === 'pct') return fmtPct(rawVal, col.digits ?? 1);
  if (rawVal === null || rawVal === undefined || String(rawVal).trim() === '') return '—';
  return String(rawVal);
}

/**
 * Accessible borderless sortable editorial table implementing Modern Web Guidance:
 * - commandfor / command="--sort" on sortable <th> buttons ONLY (feature-detected click fallback)
 * - Plain <th> text (NO button) for non-sortable columns
 * - aria-sort ONLY on active sorted <th> (NEVER aria-sort="none")
 * - Intl.Collator('es') for text, raw numeric sort for numbers
 * - Visually-hidden role="status" announcer outside <table>
 * - In-place moveBefore reordering for non-paginated tables; windowed slice when pageSize > 0
 */
export function renderEditorialTable(container, options = {}) {
  const opts =
    container && typeof container === 'object' && !(container instanceof Element)
      ? container
      : options;
  const host =
    container instanceof Element || typeof container === 'string'
      ? resolveEl(container)
      : null;

  const {
    rows = [],
    columns = [],
    caption = 'Tabla de registros',
    initialSort = null,
    initialPage = null,
    emptyMessage = 'Sin resultados para los filtros seleccionados.',
    pageSize = 0,
    highlightRow = null,
    onRowClick = null,
  } = opts;

  tableCounter += 1;
  const tableId = `editorial-table-${tableCounter}`;
  const captionId = `${tableId}-caption`;

  let sortKey = initialSort?.key || null;
  let sortDir =
    initialSort?.dir === 'asc'
      ? 'asc'
      : initialSort?.dir === 'desc'
        ? 'desc'
        : null;
  let currentPage = 1;

  const wrapper = document.createElement('div');
  wrapper.className = 'editorial-table-wrap';

  const scrollRegion = document.createElement('div');
  scrollRegion.className = 'table-scroll';
  scrollRegion.setAttribute('tabindex', '0');
  scrollRegion.setAttribute('role', 'region');
  scrollRegion.setAttribute('aria-labelledby', captionId);

  const table = document.createElement('table');
  table.id = tableId;
  table.className = 'editorial-table';

  const captionEl = document.createElement('caption');
  captionEl.id = captionId;
  captionEl.className = 'visually-hidden';
  captionEl.textContent = caption;

  const thead = document.createElement('thead');
  const tbody = document.createElement('tbody');
  table.append(captionEl, thead, tbody);
  scrollRegion.appendChild(table);

  const metaEl = document.createElement('div');
  metaEl.className = 'table-meta';

  const countSpan = document.createElement('span');
  const pagerNav = document.createElement('nav');
  pagerNav.className = 'table-pagination';
  pagerNav.setAttribute('aria-label', 'Paginación');

  const announcer = document.createElement('div');
  announcer.className = 'visually-hidden';
  announcer.setAttribute('role', 'status');
  announcer.setAttribute('aria-live', 'polite');

  metaEl.append(countSpan, pagerNav);
  wrapper.append(scrollRegion, metaEl, announcer);

  const indexedRows = rows.map((row, idx) => ({ row, idx }));

  function compareEntries(a, b) {
    if (!sortKey || !sortDir) return a.idx - b.idx;
    const col = columns.find((c) => c.key === sortKey);
    if (!col) return a.idx - b.idx;
    const numeric = isNumericCol(col);
    const factor = sortDir === 'asc' ? 1 : -1;
    const av = typeof col.sortValue === 'function' ? col.sortValue(a.row) : a.row?.[sortKey];
    const bv = typeof col.sortValue === 'function' ? col.sortValue(b.row) : b.row?.[sortKey];

    if (numeric) {
      const an = toNum(av);
      const bn = toNum(bv);
      if (an === null && bn === null) return a.idx - b.idx;
      if (an === null) return 1;
      if (bn === null) return -1;
      if (an !== bn) return (an - bn) * factor;
      return a.idx - b.idx;
    }

    const as = av === null || av === undefined ? '' : String(av).trim();
    const bs = bv === null || bv === undefined ? '' : String(bv).trim();
    if (!as && !bs) return a.idx - b.idx;
    if (!as) return 1;
    if (!bs) return -1;
    const cmp = ES_COLLATOR.compare(as, bs);
    return cmp !== 0 ? cmp * factor : a.idx - b.idx;
  }

  function buildRowElement(entry) {
    const { row } = entry;
    const tr = document.createElement('tr');
    if (typeof highlightRow === 'function' && highlightRow(row)) {
      tr.classList.add('is-highlighted');
    }
    if (typeof onRowClick === 'function') {
      tr.style.cursor = 'pointer';
      tr.addEventListener('click', (event) => {
        if (event.target instanceof Element && event.target.closest('a, button')) return;
        onRowClick(row, tr);
      });
    }

    for (const col of columns) {
      const td = document.createElement('td');
      if (isNumericCol(col)) td.classList.add('num');
      const rawVal = row?.[col.key];
      if (isNumericCol(col)) {
        const n = toNum(rawVal);
        if (n !== null) td.dataset.value = String(n);
      }
      const formatted = formatTableCell(col, rawVal, row);
      if (formatted instanceof Node) {
        td.appendChild(formatted);
      } else {
        td.textContent = String(formatted);
      }
      tr.appendChild(td);
    }
    return tr;
  }

  // Pre-build DOM rows once for non-paginated tables to enable in-place moveBefore sorting
  const useInPlaceMove = !(pageSize > 0) && indexedRows.length > 0;
  if (useInPlaceMove) {
    for (const entry of indexedRows) {
      entry.tr = buildRowElement(entry);
    }
  }

  const headerCells = [];

  function buildHeader() {
    thead.innerHTML = '';
    headerCells.length = 0;
    const tr = document.createElement('tr');
    for (const col of columns) {
      const th = document.createElement('th');
      th.scope = 'col';
      const numeric = isNumericCol(col);
      if (numeric) th.classList.add('num');
      th.dataset.type = numeric ? 'number' : 'string';

      const sortable = col.sortable !== false && col.type !== 'url';
      if (sortable) {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'sort-btn';
        btn.setAttribute('commandfor', tableId);
        btn.setAttribute('command', '--sort');
        btn.setAttribute('aria-description', 'Ordenable');
        btn.dataset.sortKey = col.key;

        const labelSpan = document.createElement('span');
        labelSpan.textContent = col.label;

        const indicator = document.createElement('span');
        indicator.className = 'sort-indicator';
        indicator.setAttribute('aria-hidden', 'true');

        btn.append(labelSpan, indicator);
        th.appendChild(btn);
      } else {
        th.textContent = col.label;
      }

      tr.appendChild(th);
      headerCells.push({ th, col, sortable, numeric });
    }
    thead.appendChild(tr);
  }

  function updateHeaderState() {
    for (const { th, col, sortable } of headerCells) {
      if (sortable && sortKey === col.key && sortDir) {
        th.setAttribute('aria-sort', sortDir === 'asc' ? 'ascending' : 'descending');
      } else {
        th.removeAttribute('aria-sort');
      }
    }
  }

  function renderPagination(totalPages) {
    pagerNav.innerHTML = '';
    if (!(pageSize > 0) || totalPages <= 1) {
      pagerNav.hidden = true;
      return;
    }
    pagerNav.hidden = false;

    const prevBtn = document.createElement('button');
    prevBtn.type = 'button';
    prevBtn.className = 'editorial-btn is-compact';
    prevBtn.textContent = 'Anterior';
    prevBtn.disabled = currentPage <= 1;
    prevBtn.addEventListener('click', () => {
      if (currentPage > 1) {
        currentPage -= 1;
        renderBody();
      }
    });

    const pageInfo = document.createElement('span');
    pageInfo.textContent = `Página ${fmtInt(currentPage)} de ${fmtInt(totalPages)}`;

    const nextBtn = document.createElement('button');
    nextBtn.type = 'button';
    nextBtn.className = 'editorial-btn is-compact';
    nextBtn.textContent = 'Siguiente';
    nextBtn.disabled = currentPage >= totalPages;
    nextBtn.addEventListener('click', () => {
      if (currentPage < totalPages) {
        currentPage += 1;
        renderBody();
      }
    });

    pagerNav.append(prevBtn, pageInfo, nextBtn);
  }

  function renderBody() {
    const sorted = [...indexedRows].sort(compareEntries);

    if (sorted.length === 0) {
      tbody.innerHTML = '';
      const tr = document.createElement('tr');
      const td = document.createElement('td');
      td.colSpan = Math.max(1, columns.length);
      td.className = 'table-empty';
      td.textContent = emptyMessage;
      tr.appendChild(td);
      tbody.appendChild(tr);
      countSpan.textContent = '0 registros';
      pagerNav.hidden = true;
      return;
    }

    if (useInPlaceMove) {
      if (tbody.childElementCount === 0) {
        const frag = document.createDocumentFragment();
        for (const entry of sorted) {
          frag.appendChild(entry.tr);
        }
        tbody.appendChild(frag);
      } else {
        for (const entry of sorted) {
          if (typeof tbody.moveBefore === 'function') {
            tbody.moveBefore(entry.tr, null);
          } else {
            tbody.appendChild(entry.tr);
          }
        }
      }
      countSpan.textContent = `${fmtInt(sorted.length)} ${sorted.length === 1 ? 'registro' : 'registros'}`;
      pagerNav.hidden = true;
      return;
    }

    const totalPages = Math.max(1, Math.ceil(sorted.length / pageSize));
    if (currentPage > totalPages) currentPage = totalPages;
    const startIdx = (currentPage - 1) * pageSize;
    const slice = sorted.slice(startIdx, startIdx + pageSize);

    tbody.innerHTML = '';
    const fragment = document.createDocumentFragment();
    for (const entry of slice) {
      fragment.appendChild(buildRowElement(entry));
    }
    tbody.appendChild(fragment);

    const endIdx = startIdx + slice.length;
    countSpan.textContent = `Mostrando ${fmtInt(startIdx + 1)}–${fmtInt(endIdx)} de ${fmtInt(sorted.length)} registros`;
    renderPagination(totalPages);
  }

  function handleSortAction(triggerEl) {
    if (!(triggerEl instanceof Element)) return;
    const key = triggerEl.dataset.sortKey;
    if (!key) return;
    const col = columns.find((c) => c.key === key);
    if (!col || col.sortable === false || col.type === 'url') return;

    if (sortKey === key) {
      sortDir = sortDir === 'asc' ? 'desc' : 'asc';
    } else {
      sortKey = key;
      sortDir = isNumericCol(col) ? 'desc' : 'asc';
    }
    currentPage = 1;
    updateHeaderState();
    renderBody();

    const dirLabel = sortDir === 'asc' ? 'ascendente' : 'descendente';
    announcer.textContent = `Ordenado por ${col.label}, ${dirLabel}, ${fmtInt(indexedRows.length)} registros.`;
  }

  table.addEventListener('command', (event) => {
    if (event.command === '--sort') {
      handleSortAction(event.source);
    }
  });

  // Feature-detected fallback for browsers without Invoker Commands (prevents double-sorting)
  if (!('commandForElement' in HTMLButtonElement.prototype)) {
    thead.addEventListener('click', (event) => {
      const btn = event.target instanceof Element ? event.target.closest('button[command="--sort"]') : null;
      if (btn) handleSortAction(btn);
    });
  }

  if (pageSize > 0 && indexedRows.length > 0) {
    const totalPages = Math.max(1, Math.ceil(indexedRows.length / pageSize));
    const explicitPage = toNum(initialPage);
    if (explicitPage !== null && explicitPage >= 1) {
      currentPage = Math.min(totalPages, Math.max(1, Math.floor(explicitPage)));
    } else if (typeof highlightRow === 'function') {
      const initialSorted = [...indexedRows].sort(compareEntries);
      const matchIdx = initialSorted.findIndex((entry) => Boolean(highlightRow(entry.row)));
      if (matchIdx >= 0) {
        currentPage = Math.min(totalPages, Math.max(1, Math.floor(matchIdx / pageSize) + 1));
      }
    }
  }

  buildHeader();
  updateHeaderState();
  renderBody();

  if (host) {
    host.innerHTML = '';
    host.appendChild(wrapper);
  }
  return wrapper;
}
