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
  const cache = new Map();

  async function loadDatasetRows(slug) {
    if (cache.has(slug)) return cache.get(slug);

    if (slug === 'puntos') {
      const res = await fetch(resolveDataUrl('data/directory.json'));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      const payload = await res.json();
      const { departments, entities, siglas, groups, types, rows } = payload;
      const inflated = rows.map((r) => {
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
          _search: normalizeSpanish(
            `${entidad} ${sigla} ${grupo} ${tipo} ${departamento} ${direccion} ${telefono}`,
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
      const inflated = (payload.entities || []).map((e) => ({
        razonSocial: e.razonSocial,
        sigla: e.sigla,
        tipoEntidadNombre: e.tipoEntidadNombre,
        pafCount: e.pafCount,
        estado: e.estado,
        _search: normalizeSpanish(`${e.razonSocial} ${e.sigla} ${e.tipoEntidadNombre} ${e.estado}`),
      }));
      cache.set(slug, inflated);
      return inflated;
    }

    const res = await fetch(resolveDataUrl('data/summary.json'));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();
    const inflated = (payload.byType || []).map((t) => ({
      grupo: t.grupo,
      nombre: t.nombre,
      descripcion: t.descripcion,
      total: t.total,
      _search: normalizeSpanish(`${t.grupo} ${t.nombre} ${t.descripcion}`),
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
    const allRows = await loadDatasetRows(ds.slug);
    const query = normalizeSpanish(filterInput.value);
    const tokens = query ? query.split(/\s+/).filter(Boolean) : [];
    const filtered = tokens.length
      ? allRows.filter((r) => tokens.every((tok) => r._search.includes(tok)))
      : allRows;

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
      initialSort:
        ds.slug === 'entidades'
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
      filterInput.value = '';
      renderActiveTab();
    });
  }

  async function init() {
    const res = await fetch(resolveDataUrl('data/manifest.json'));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    manifest = await res.json();

    const params = new URLSearchParams(window.location.search);
    const tabla = params.get('tabla');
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
