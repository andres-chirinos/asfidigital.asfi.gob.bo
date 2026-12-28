import * as Plot from '@observablehq/plot';
import { normalizeSpanish } from '../data/catalog.js';
import {
  ES_COLLATOR,
  PALETTE,
  PLOT_STYLE,
  fmtInt,
  renderEditorialTable,
  resolveAppHref,
  resolveDataUrl,
} from './runtime.js';

function truncateLabel(str, maxLen = 28) {
  const s = String(str ?? '');
  return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s;
}

export function mountEntidades() {
  const tipoSel = document.getElementById('ent-tipo');
  const deptoSel = document.getElementById('ent-depto');
  const coberturaSel = document.getElementById('ent-cobertura');
  const textoInput = document.getElementById('ent-texto');
  const clearBtn = document.getElementById('ent-clear');
  const statusEl = document.getElementById('ent-status');
  const topChartEl = document.getElementById('ent-top-chart');
  const typesChartEl = document.getElementById('ent-types-chart');
  const detailEl = document.getElementById('ent-detail');
  const tableEl = document.getElementById('ent-table');

  if (
    !tipoSel ||
    !deptoSel ||
    !coberturaSel ||
    !textoInput ||
    !clearBtn ||
    !statusEl ||
    !topChartEl ||
    !typesChartEl ||
    !detailEl ||
    !tableEl
  ) {
    return;
  }

  let allEntities = [];
  let allTypes = [];
  let lastFiltered = [];
  let selectedEntityId = null;
  let lastTopWidth = 0;
  let lastTypesWidth = 0;

  function measureChartWidth(el) {
    return Math.max(280, Math.min(540, Math.floor(el.getBoundingClientRect().width || 500)));
  }

  function populateSelect(selectEl, options, defaultLabel) {
    selectEl.innerHTML = '';
    const first = document.createElement('option');
    first.value = '';
    first.textContent = defaultLabel;
    selectEl.appendChild(first);
    for (const opt of options) {
      const o = document.createElement('option');
      o.value = opt;
      o.textContent = opt;
      selectEl.appendChild(o);
    }
  }

  function renderDetail(entity) {
    detailEl.innerHTML = '';
    if (!entity) {
      const p = document.createElement('p');
      p.className = 'card-note';
      p.textContent =
        'Haga clic en cualquier entidad del listado para consultar su presencia departamental y enlaces directos.';
      detailEl.appendChild(p);
      return;
    }

    selectedEntityId = entity.codEntidad;

    const title = document.createElement('p');
    title.className = 'detail-title';
    title.textContent = `${entity.razonSocial} (${entity.sigla})`;

    const dl = document.createElement('dl');
    dl.className = 'detail-list';

    const rows = [
      ['Tipo institucional', entity.tipoEntidadNombre],
      ['Estado', entity.estado],
      ['Puntos de atención', fmtInt(entity.pafCount)],
      ['Cajeros automáticos', fmtInt(entity.atmCount)],
      [
        'Departamentos',
        entity.departmentCount > 0 ? fmtInt(entity.departmentCount) : 'Sin presencia física',
      ],
    ];
    for (const [k, v] of rows) {
      const dt = document.createElement('dt');
      dt.textContent = k;
      const dd = document.createElement('dd');
      dd.textContent = v;
      dl.append(dt, dd);
    }

    detailEl.append(title, dl);

    if (entity.departments && entity.departments.length > 0) {
      const pills = document.createElement('div');
      pills.className = 'pill-list';
      for (const dep of entity.departments) {
        const badge = document.createElement('span');
        badge.className = 'editorial-badge is-accent';
        badge.textContent = dep;
        pills.appendChild(badge);
      }
      detailEl.appendChild(pills);
    }

    if (entity.pafCount > 0) {
      const actions = document.createElement('div');
      actions.className = 'detail-actions';

      const dirLink = document.createElement('a');
      dirLink.className = 'editorial-btn is-primary is-compact';
      dirLink.href = resolveAppHref(
        `directorio/?entidad=${encodeURIComponent(String(entity.codEntidad))}`,
      );
      dirLink.textContent = 'Ver puntos en directorio →';
      actions.appendChild(dirLink);

      const mapLink = document.createElement('a');
      mapLink.className = 'editorial-btn is-compact';
      mapLink.href = resolveAppHref(
        `mapa/?entidad=${encodeURIComponent(String(entity.codEntidad))}`,
      );
      mapLink.textContent = 'Ver en mapa →';
      actions.appendChild(mapLink);

      detailEl.appendChild(actions);
    } else {
      const note = document.createElement('p');
      note.className = 'card-note';
      note.textContent = 'Sin puntos de atención registrados.';
      detailEl.appendChild(note);
    }
  }

  function renderTopChart(filtered) {
    topChartEl.innerHTML = '';
    const top12 = filtered.filter((e) => e.pafCount > 0).slice(0, 12);
    if (!top12.length) {
      const p = document.createElement('p');
      p.className = 'card-note';
      p.textContent = 'Sin entidades con puntos físicos para los filtros seleccionados.';
      topChartEl.appendChild(p);
      topChartEl.removeAttribute('aria-busy');
      return;
    }

    const width = measureChartWidth(topChartEl);
    lastTopWidth = width;
    const maxVal = Math.max(...top12.map((e) => e.pafCount), 1);

    const chart = Plot.plot({
      width,
      height: Math.max(260, top12.length * 30 + 34),
      marginLeft: 148,
      marginRight: 52,
      marginTop: 8,
      marginBottom: 28,
      style: PLOT_STYLE,
      x: {
        domain: [0, maxVal * 1.16],
        grid: true,
        label: null,
        tickFormat: (d) => fmtInt(d),
      },
      y: {
        label: null,
        domain: top12.map((e) => e.razonSocial),
        tickFormat: (d) => truncateLabel(d, 22),
      },
      marks: [
        Plot.barX(top12, {
          x: 'pafCount',
          y: 'razonSocial',
          fill: PALETTE.accent,
          rx: 2,
          title: (d) =>
            `${d.razonSocial} (${d.sigla}): ${fmtInt(d.pafCount)} puntos · ${fmtInt(d.atmCount)} cajeros`,
        }),
        Plot.text(top12, {
          x: 'pafCount',
          y: 'razonSocial',
          text: (d) => fmtInt(d.pafCount),
          dx: 6,
          textAnchor: 'start',
          fill: PALETTE.ink,
          fontSize: 11,
          fontWeight: 600,
        }),
        Plot.ruleX([0], { stroke: PALETTE.borderStrong }),
      ],
    });
    topChartEl.appendChild(chart);
    topChartEl.removeAttribute('aria-busy');
  }

  function renderTypesChart() {
    typesChartEl.innerHTML = '';
    const data = allTypes.slice(0, 12);
    const width = measureChartWidth(typesChartEl);
    lastTypesWidth = width;
    const maxVal = Math.max(...data.map((t) => t.entities), 1);

    const chart = Plot.plot({
      width,
      height: Math.max(260, data.length * 30 + 34),
      marginLeft: 162,
      marginRight: 44,
      marginTop: 8,
      marginBottom: 28,
      style: PLOT_STYLE,
      x: {
        domain: [0, maxVal * 1.15],
        grid: true,
        label: null,
        tickFormat: (d) => fmtInt(d),
      },
      y: {
        label: null,
        domain: data.map((t) => t.nombre),
        tickFormat: (d) => truncateLabel(d, 24),
      },
      marks: [
        Plot.barX(data, {
          x: 'entities',
          y: 'nombre',
          fill: PALETTE.warn,
          rx: 2,
          title: (d) => `${d.nombre}: ${fmtInt(d.entities)} entidades · ${fmtInt(d.pafs)} puntos`,
        }),
        Plot.text(data, {
          x: 'entities',
          y: 'nombre',
          text: (d) => fmtInt(d.entities),
          dx: 6,
          textAnchor: 'start',
          fill: PALETTE.ink,
          fontSize: 11,
          fontWeight: 600,
        }),
        Plot.ruleX([0], { stroke: PALETTE.borderStrong }),
      ],
    });
    typesChartEl.appendChild(chart);
    typesChartEl.removeAttribute('aria-busy');
  }

  function applyFilters() {
    const tipo = tipoSel.value;
    const depto = deptoSel.value;
    const cobertura = coberturaSel.value;
    const query = normalizeSpanish(textoInput.value);
    const tokens = query ? query.split(/\s+/).filter(Boolean) : [];

    const filtered = allEntities.filter((e) => {
      if (tipo && e.tipoEntidadNombre !== tipo) return false;
      if (depto && !e.departments.includes(depto)) return false;
      if (cobertura === 'con-puntos' && e.pafCount <= 0) return false;
      if (cobertura === 'sin-puntos' && e.pafCount > 0) return false;
      if (tokens.length && !tokens.every((tok) => e._search.includes(tok))) return false;
      return true;
    });

    lastFiltered = filtered;
    statusEl.textContent = `Mostrando ${fmtInt(filtered.length)} de ${fmtInt(allEntities.length)} entidades`;

    renderTopChart(filtered);

    function selectEntityRow(row, tr) {
      renderDetail(row);
      tableEl.querySelectorAll('tbody tr.is-highlighted').forEach((el) => {
        el.classList.remove('is-highlighted');
      });
      tr?.classList.add('is-highlighted');
      tableEl.querySelectorAll('tbody .table-row-btn').forEach((btn) => {
        btn.setAttribute('aria-pressed', btn.closest('tr') === tr ? 'true' : 'false');
      });
    }

    renderEditorialTable(tableEl, {
      rows: filtered,
      caption: 'Listado de entidades financieras supervisadas',
      initialSort: { key: 'pafCount', dir: 'desc' },
      highlightRow: (row) => row.codEntidad === selectedEntityId,
      onRowClick: (row, tr) => {
        selectEntityRow(row, tr);
      },
      columns: [
        {
          key: 'razonSocial',
          label: 'Entidad',
          format: (val, row) => {
            const btn = document.createElement('button');
            btn.type = 'button';
            btn.className = 'cell-entity table-row-btn';
            btn.setAttribute(
              'aria-pressed',
              row.codEntidad === selectedEntityId ? 'true' : 'false',
            );
            btn.textContent = String(val || '—');
            btn.addEventListener('click', () => {
              selectEntityRow(row, btn.closest('tr'));
            });
            return btn;
          },
        },
        { key: 'sigla', label: 'Sigla' },
        { key: 'tipoEntidadNombre', label: 'Tipo' },
        { key: 'pafCount', label: 'Puntos', type: 'int' },
        { key: 'atmCount', label: 'Cajeros', type: 'int' },
        { key: 'departmentCount', label: 'Departamentos', type: 'int' },
        {
          key: 'codEntidad',
          label: 'Directorio',
          sortable: false,
          format: (val, row) => {
            if (row.pafCount <= 0) {
              const span = document.createElement('span');
              span.className = 'cell-muted';
              span.textContent = 'Sin puntos';
              return span;
            }
            const a = document.createElement('a');
            a.href = resolveAppHref(`directorio/?entidad=${encodeURIComponent(String(val))}`);
            a.textContent = 'Ver →';
            return a;
          },
        },
      ],
    });
    tableEl.removeAttribute('aria-busy');
  }

  async function init() {
    const res = await fetch(resolveDataUrl('data/entities.json'));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();

    allTypes = payload.types || [];
    allEntities = (payload.entities || []).map((e) => ({
      ...e,
      _search: normalizeSpanish(`${e.razonSocial} ${e.sigla} ${e.tipoEntidadNombre}`),
    }));

    const tipoOpts = allTypes.map((t) => t.nombre).sort((a, b) => ES_COLLATOR.compare(a, b));
    const deptSet = new Set();
    for (const e of allEntities) {
      for (const d of e.departments || []) deptSet.add(d);
    }
    const deptoOpts = [...deptSet].sort((a, b) => ES_COLLATOR.compare(a, b));

    populateSelect(tipoSel, tipoOpts, 'Todos');
    populateSelect(deptoSel, deptoOpts, 'Todos');

    const params = new URLSearchParams(window.location.search);
    const paramTipo = params.get('tipo');
    const paramDepto = params.get('depto');
    const paramQ = params.get('q');
    const paramEntidad = params.get('entidad');

    if (paramTipo) {
      const target = normalizeSpanish(paramTipo);
      const match = tipoOpts.find((t) => normalizeSpanish(t) === target);
      if (match) tipoSel.value = match;
    }
    if (paramDepto) {
      const target = normalizeSpanish(paramDepto);
      const match = deptoOpts.find((d) => normalizeSpanish(d) === target);
      if (match) deptoSel.value = match;
    }
    if (paramQ) {
      textoInput.value = paramQ;
    }

    renderTypesChart();

    if (paramEntidad) {
      const id = Number(paramEntidad);
      const found = allEntities.find((e) => e.codEntidad === id);
      if (found) renderDetail(found);
    }

    applyFilters();

    tipoSel.addEventListener('change', applyFilters);
    deptoSel.addEventListener('change', applyFilters);
    coberturaSel.addEventListener('change', applyFilters);

    let debounce = null;
    textoInput.addEventListener('input', () => {
      clearTimeout(debounce);
      debounce = setTimeout(applyFilters, 100);
    });

    clearBtn.addEventListener('click', () => {
      tipoSel.value = '';
      deptoSel.value = '';
      coberturaSel.value = '';
      textoInput.value = '';
      selectedEntityId = null;
      renderDetail(null);
      applyFilters();
      window.history.replaceState({}, '', window.location.pathname);
    });

    let resizeRaf = 0;
    let chartObserver = null;

    const cleanupResize = () => {
      if (resizeRaf) {
        window.cancelAnimationFrame(resizeRaf);
        resizeRaf = 0;
      }
      if (chartObserver) {
        chartObserver.disconnect();
        chartObserver = null;
      }
      window.removeEventListener('resize', scheduleChartResize);
    };

    const scheduleChartResize = () => {
      if (resizeRaf) return;
      resizeRaf = window.requestAnimationFrame(() => {
        resizeRaf = 0;
        if (!topChartEl.isConnected || !typesChartEl.isConnected) {
          cleanupResize();
          return;
        }
        const nextTopWidth = measureChartWidth(topChartEl);
        if (Math.abs(nextTopWidth - lastTopWidth) >= 4) {
          renderTopChart(lastFiltered);
        }
        const nextTypesWidth = measureChartWidth(typesChartEl);
        if (Math.abs(nextTypesWidth - lastTypesWidth) >= 4) {
          renderTypesChart();
        }
      });
    };

    if (typeof ResizeObserver !== 'undefined') {
      chartObserver = new ResizeObserver(scheduleChartResize);
      chartObserver.observe(topChartEl);
      chartObserver.observe(typesChartEl);
    } else {
      window.addEventListener('resize', scheduleChartResize);
    }
    window.addEventListener('pagehide', cleanupResize, { once: true });
  }

  init().catch(() => {
    statusEl.textContent = 'No se pudo cargar el catálogo de entidades.';
    topChartEl.removeAttribute('aria-busy');
    typesChartEl.removeAttribute('aria-busy');
    tableEl.removeAttribute('aria-busy');
  });
}
