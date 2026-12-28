import {
  formatBytes,
  formatEstadoPunto,
  formatTelefono,
  normalizeSpanish,
} from '../data/catalog.js';
import {
  fmtInt,
  renderEditorialTable,
  resolveAppHref,
  resolveDataUrl,
} from './runtime.js';

function normalizeRawField(value) {
  return String(value ?? '')
    .normalize('NFC')
    .toLowerCase()
    .replace(/\s+/g, ' ')
    .trim();
}

function extractFieldWords(normalizedField) {
  if (!normalizedField) return [];
  const words = new Set();
  for (const part of normalizedField.split(/\s+/)) {
    if (part) words.add(part);
  }
  for (const part of normalizedField.split(/[^\p{L}\p{N}]+/u)) {
    if (part) words.add(part);
  }
  return [...words];
}

function buildSearchIndex(primaryValues, allValues) {
  const primaryRaw = primaryValues.map(normalizeRawField).filter(Boolean);
  const rawFields = allValues.map(normalizeRawField).filter(Boolean);
  const primary = primaryRaw.map(normalizeSpanish).filter(Boolean);
  const primaryWords = new Set();
  for (const field of primary) {
    for (const word of extractFieldWords(field)) {
      primaryWords.add(word);
    }
  }
  const search = rawFields.map(normalizeSpanish).join(' ');
  return {
    _primaryRaw: primaryRaw,
    _rawFields: rawFields,
    _primary: primary,
    _primaryWords: primaryWords,
    _search: search,
  };
}

function scoreRow(row, query, rawQuery, queryTerms) {
  let score = 0;

  if (query) {
    if (row._primary.some((field) => field === query)) {
      score += 120;
    } else if (row._primary.some((field) => field.includes(query))) {
      score += 50;
    }
  }

  if (rawQuery) {
    if (row._primaryRaw.some((field) => field.includes(rawQuery))) {
      score += 30;
    } else if (row._rawFields.some((field) => field.includes(rawQuery))) {
      score += 15;
    }
  }

  for (const { tok, rawTok } of queryTerms) {
    if (row._primary.some((field) => field === tok)) {
      score += 60;
    } else if (row._primaryWords.has(tok)) {
      score += 40;
    } else if (row._primary.some((field) => field.includes(tok))) {
      score += 20;
    }

    if (rawTok && row._rawFields.some((field) => field.includes(rawTok))) {
      score += 15;
    }
  }

  return score;
}

export function mountDatos() {
  const tablist = document.getElementById('datos-tablist');
  const tabpanel = document.getElementById('datos-tabpanel');
  const activeMetaEl = document.getElementById('datos-active-meta');
  const filterInput = document.getElementById('datos-filter-input');
  const clearBtn = document.getElementById('datos-clear');
  const activeDownloadsEl = document.getElementById('datos-active-downloads');
  const statusEl = document.getElementById('datos-status');
  const downloadsListEl = document.getElementById('datos-downloads-list');

  if (
    !tablist ||
    !tabpanel ||
    !activeMetaEl ||
    !filterInput ||
    !clearBtn ||
    !activeDownloadsEl ||
    !statusEl ||
    !downloadsListEl
  ) {
    return;
  }

  const tabs = [...tablist.querySelectorAll('[role="tab"]')];
  let manifest = null;
  let activeSlug = 'puntos';
  let renderSeq = 0;
  const cache = new Map();

  async function loadDatasetRows(slug) {
    if (cache.has(slug)) return cache.get(slug);

    if (slug === 'puntos') {
      const res = await fetch(resolveDataUrl('data/directory.json'));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const payload = await res.json();
      const { departments, entities, siglas, groups, types, rows } = payload;
      const inflated = rows.map((r, idx) => {
        const entidad = entities[r[2]] || '';
        const sigla = siglas[r[3]] || '';
        const tipo = types[r[4]] || '';
        const grupo = groups[r[5]] || '';
        const departamento = departments[r[6]] || '';
        const direccion = r[7] || '';
        const telefono = formatTelefono(r[8]);
        const estado = formatEstadoPunto(r[10] === 1);
        return {
          entidad,
          sigla,
          grupo,
          tipo,
          departamento,
          direccion,
          telefono,
          estado,
          _idx: idx,
          ...buildSearchIndex(
            [departamento, entidad, sigla, grupo, tipo],
            [entidad, sigla, grupo, tipo, departamento, direccion, telefono],
          ),
        };
      });
      cache.set(slug, inflated);
      return inflated;
    }

    if (slug === 'entidades') {
      const res = await fetch(resolveDataUrl('data/entities.json'));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const payload = await res.json();
      const inflated = (payload.entities || []).map((e, idx) => ({
        razonSocial: e.razonSocial,
        sigla: e.sigla,
        tipoEntidadNombre: e.tipoEntidadNombre,
        pafCount: e.pafCount,
        estado: e.estado,
        _idx: idx,
        ...buildSearchIndex(
          [e.razonSocial, e.sigla, e.tipoEntidadNombre],
          [e.razonSocial, e.sigla, e.tipoEntidadNombre, e.estado],
        ),
      }));
      cache.set(slug, inflated);
      return inflated;
    }

    const res = await fetch(resolveDataUrl('data/summary.json'));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();
    const inflated = (payload.byType || []).map((t, idx) => ({
      grupo: t.grupo,
      nombre: t.nombre,
      descripcion: t.descripcion,
      total: t.total,
      _idx: idx,
      ...buildSearchIndex([t.nombre, t.grupo], [t.grupo, t.nombre, t.descripcion]),
    }));
    cache.set(slug, inflated);
    return inflated;
  }

  function renderDownloadsCatalog() {
    downloadsListEl.innerHTML = '';
    const datasets = manifest?.datasets || [];
    for (const ds of datasets) {
      const row = document.createElement('div');
      row.className = 'download-row';

      const info = document.createElement('div');
      info.className = 'download-info';

      const title = document.createElement('p');
      title.className = 'download-title';
      title.textContent = `${ds.title} (${fmtInt(ds.rows)} registros)`;

      const desc = document.createElement('p');
      desc.className = 'download-desc';
      desc.textContent = ds.description;

      info.append(title, desc);

      const actions = document.createElement('div');
      actions.className = 'download-actions';

      for (const dl of ds.downloads || []) {
        const a = document.createElement('a');
        a.className = 'editorial-btn is-compact';
        a.href = resolveAppHref(dl.href);
        a.setAttribute('download', dl.file);
        a.dataset.downloadFormat = dl.format;
        a.textContent = `${dl.format} (${formatBytes(dl.bytes)})`;
        actions.appendChild(a);
      }

      row.append(info, actions);
      downloadsListEl.appendChild(row);
    }
    downloadsListEl.removeAttribute('aria-busy');
  }

  function renderActiveDownloads(ds) {
    activeDownloadsEl.innerHTML = '';
    for (const dl of ds?.downloads || []) {
      const a = document.createElement('a');
      a.className = 'editorial-btn is-compact';
      a.href = resolveAppHref(dl.href);
      a.setAttribute('download', dl.file);
      a.textContent = `Descargar ${dl.format}`;
      activeDownloadsEl.appendChild(a);
    }
  }

  async function renderActiveTab() {
    const seq = ++renderSeq;
    const ds = (manifest?.datasets || []).find((d) => d.slug === activeSlug) || manifest?.datasets?.[0];
    if (!ds) return;

    tabs.forEach((btn) => {
      const selected = btn.dataset.datasetSlug === ds.slug;
      btn.setAttribute('aria-selected', selected ? 'true' : 'false');
      btn.tabIndex = selected ? 0 : -1;
      if (selected) {
        tabpanel.setAttribute('aria-labelledby', btn.id);
      }
    });

    activeMetaEl.textContent = `${ds.title} · ${fmtInt(ds.rows)} registros`;
    renderActiveDownloads(ds);

    tabpanel.setAttribute('aria-busy', 'true');
    let allRows;
    try {
      allRows = await loadDatasetRows(ds.slug);
    } catch {
      if (seq !== renderSeq) return;
      tabpanel.innerHTML = '';
      statusEl.textContent = `No se pudo cargar la vista previa de ${ds.tabLabel}.`;
      tabpanel.removeAttribute('aria-busy');
      return;
    }
    if (seq !== renderSeq) return;
    const rawQuery = filterInput.value.normalize('NFC').trim().toLowerCase().replace(/\s+/g, ' ');
    const rawTokens = rawQuery ? rawQuery.split(' ') : [];
    const queryTerms = rawTokens
      .map((rawTok) => ({ tok: normalizeSpanish(rawTok), rawTok }))
      .filter((term) => term.tok);
    const tokens = queryTerms.map((term) => term.tok);
    const query = tokens.join(' ');
    let filtered = tokens.length
      ? allRows.filter((r) => tokens.every((tok) => r._search.includes(tok)))
      : allRows;

    if (queryTerms.length && filtered.length > 1) {
      filtered = filtered
        .map((row) => ({ row, score: scoreRow(row, query, rawQuery, queryTerms) }))
        .sort((a, b) => b.score - a.score || a.row._idx - b.row._idx)
        .map((entry) => entry.row);
    }

    statusEl.textContent = `Mostrando ${fmtInt(filtered.length)} de ${fmtInt(allRows.length)} registros en ${ds.tabLabel}`;

    const columns = (ds.previewColumns || []).map((col) => ({
      key: col.key,
      label: col.label,
      type: col.type === 'int' ? 'int' : undefined,
    }));

    renderEditorialTable(tabpanel, {
      rows: filtered,
      caption: `Vista previa de ${ds.title}`,
      columns,
      pageSize: ds.slug === 'puntos' ? 50 : 0,
      initialSort: tokens.length
        ? null
        : ds.slug === 'entidades'
          ? { key: 'pafCount', dir: 'desc' }
          : ds.slug === 'tipos'
            ? { key: 'total', dir: 'desc' }
            : null,
    });
    tabpanel.removeAttribute('aria-busy');
  }

  function activateTab(slug, focusTab = false) {
    activeSlug = slug;
    if (focusTab) {
      const target = tabs.find((t) => t.dataset.datasetSlug === slug);
      target?.focus();
    }
    renderActiveTab();
  }

  function wireTabs() {
    tabs.forEach((btn, idx) => {
      btn.addEventListener('click', () => {
        activateTab(btn.dataset.datasetSlug || 'puntos', false);
      });

      btn.addEventListener('keydown', (event) => {
        let nextIdx = null;
        if (event.key === 'ArrowRight') nextIdx = (idx + 1) % tabs.length;
        else if (event.key === 'ArrowLeft') nextIdx = (idx - 1 + tabs.length) % tabs.length;
        else if (event.key === 'Home') nextIdx = 0;
        else if (event.key === 'End') nextIdx = tabs.length - 1;
        if (nextIdx !== null) {
          event.preventDefault();
          const nextBtn = tabs[nextIdx];
          activateTab(nextBtn.dataset.datasetSlug || 'puntos', true);
        }
      });
    });

    let debounce = null;
    filterInput.addEventListener('input', () => {
      clearTimeout(debounce);
      debounce = setTimeout(() => renderActiveTab(), 110);
    });

    clearBtn.addEventListener('click', () => {
      clearTimeout(debounce);
      filterInput.value = '';
      renderActiveTab();
    });
  }

  async function init() {
    const res = await fetch(resolveDataUrl('data/manifest.json'));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    manifest = await res.json();

    const params = new URLSearchParams(window.location.search);
    const tabla = normalizeSpanish(params.get('tabla'));
    if (tabla && ['puntos', 'entidades', 'tipos'].includes(tabla)) {
      activeSlug = tabla;
    }

    renderDownloadsCatalog();
    wireTabs();
    await renderActiveTab();
  }

  init().catch(() => {
    statusEl.textContent = 'No se pudo cargar el catálogo de datos.';
    tabpanel.removeAttribute('aria-busy');
    downloadsListEl.removeAttribute('aria-busy');
  });
}
