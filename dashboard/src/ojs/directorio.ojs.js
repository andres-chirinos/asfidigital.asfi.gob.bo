import {
  formatEstadoPunto,
  formatTelefono,
  normalizeSpanish,
} from '../data/catalog.js';
import {
  ES_COLLATOR,
  fmtInt,
  renderEditorialTable,
  resolveAppHref,
  resolveDataUrl,
} from './runtime.js';

export function mountDirectorio() {
  const deptoSel = document.getElementById('dir-depto');
  const entidadSel = document.getElementById('dir-entidad');
  const grupoSel = document.getElementById('dir-grupo');
  const tipoSel = document.getElementById('dir-tipo');
  const textoInput = document.getElementById('dir-texto');
  const activosCheck = document.getElementById('dir-activos');
  const clearBtn = document.getElementById('dir-clear');
  const statusEl = document.getElementById('dir-status');
  const tableEl = document.getElementById('dir-table');

  if (
    !deptoSel ||
    !entidadSel ||
    !grupoSel ||
    !tipoSel ||
    !textoInput ||
    !activosCheck ||
    !clearBtn ||
    !statusEl ||
    !tableEl
  ) {
    return;
  }

  let allRows = [];
  let highlightPafId = null;
  let unmatchedEntidadParam = null;

  function populateSelect(selectEl, options, defaultLabel, currentValue = '') {
    selectEl.innerHTML = '';
    const first = document.createElement('option');
    first.value = '';
    first.textContent = defaultLabel;
    selectEl.appendChild(first);

    let matched = false;
    for (const opt of options) {
      const o = document.createElement('option');
      if (typeof opt === 'string') {
        o.value = opt;
        o.textContent = opt;
      } else {
        o.value = opt.value;
        o.textContent = opt.label;
        if (opt.name !== undefined) o.dataset.name = opt.name;
        if (opt.sigla !== undefined) o.dataset.sigla = opt.sigla;
      }
      if (o.value === currentValue) matched = true;
      selectEl.appendChild(o);
    }
    selectEl.value = matched ? currentValue : '';
  }

  function updateCascadingOptions() {
    const chosenDepto = deptoSel.value;
    const chosenGrupo = grupoSel.value;

    const entityMap = new Map();
    for (const r of allRows) {
      if (chosenDepto && r.departamento !== chosenDepto) continue;
      if (!entityMap.has(r.codigoEntidad)) {
        entityMap.set(r.codigoEntidad, {
          value: String(r.codigoEntidad),
          label: `${r.entidad} (${r.sigla})`,
          name: r.entidad,
          sigla: r.sigla,
          sortName: r.entidad,
        });
      }
    }
    const entityOpts = [...entityMap.values()].sort((a, b) =>
      ES_COLLATOR.compare(a.sortName, b.sortName),
    );
    populateSelect(entidadSel, entityOpts, 'Todas', entidadSel.value);

    const typeSet = new Set();
    for (const r of allRows) {
      if (chosenGrupo && r.grupo !== chosenGrupo) continue;
      typeSet.add(r.tipo);
    }
    const typeOpts = [...typeSet].sort((a, b) => ES_COLLATOR.compare(a, b));
    populateSelect(tipoSel, typeOpts, 'Todos', tipoSel.value);
  }

  function applyFilters() {
    const depto = deptoSel.value;
    const entidad = entidadSel.value;
    const grupo = grupoSel.value;
    const tipo = tipoSel.value;
    const onlyActive = activosCheck.checked;
    const query = normalizeSpanish(textoInput.value);
    const tokens = query ? query.split(/\s+/).filter(Boolean) : [];

    const filtered = unmatchedEntidadParam
      ? []
      : allRows.filter((r) => {
          if (depto && r.departamento !== depto) return false;
          if (entidad && String(r.codigoEntidad) !== entidad) return false;
          if (grupo && r.grupo !== grupo) return false;
          if (tipo && r.tipo !== tipo) return false;
          if (onlyActive && !r.activo) return false;
          if (tokens.length && !tokens.every((tok) => r._search.includes(tok))) return false;
          return true;
        });

    statusEl.textContent = unmatchedEntidadParam
      ? 'No se encontraron puntos para la entidad consultada.'
      : `${fmtInt(filtered.length)} de ${fmtInt(allRows.length)} puntos de atención`;

    renderEditorialTable(tableEl, {
      rows: filtered,
      caption: 'Directorio de puntos de atención financiera en Bolivia',
      pageSize: 50,
      highlightRow: (row) => highlightPafId !== null && row.codigoPAF === highlightPafId,
      columns: [
        {
          key: 'entidad',
          label: 'Entidad',
          format: (val, row) => {
            const frag = document.createDocumentFragment();
            const main = document.createElement('span');
            main.className = 'cell-entity';
            main.textContent = String(val || '—');
            const sub = document.createElement('span');
            sub.className = 'cell-sub';
            sub.textContent = row.sigla;
            frag.append(main, sub);
            return frag;
          },
        },
        {
          key: 'tipo',
          label: 'Tipo',
          format: (val, row) => {
            const frag = document.createDocumentFragment();
            const main = document.createElement('span');
            main.textContent = String(val || '—');
            const sub = document.createElement('span');
            sub.className = 'cell-sub';
            sub.textContent = row.grupo;
            frag.append(main, sub);
            return frag;
          },
        },
        { key: 'departamento', label: 'Departamento' },
        { key: 'direccion', label: 'Dirección' },
        {
          key: 'telefonoDisplay',
          label: 'Teléfono',
        },
        {
          key: 'horario',
          label: 'Horario',
          sortable: false,
        },
        {
          key: 'estadoLabel',
          label: 'Estado',
          format: (val) => {
            const badge = document.createElement('span');
            badge.className =
              val === 'Activo' ? 'editorial-badge is-accent' : 'editorial-badge';
            badge.textContent = String(val);
            return badge;
          },
        },
        {
          key: 'codigoPAF',
          label: 'Mapa',
          sortable: false,
          format: (val, row) => {
            if (!row.mappable) {
              const span = document.createElement('span');
              span.className = 'cell-muted';
              span.textContent = 'Sin mapa';
              return span;
            }
            const a = document.createElement('a');
            a.href = resolveAppHref(`mapa/?paf=${encodeURIComponent(String(val))}`);
            a.textContent = 'Ubicar →';
            return a;
          },
        },
      ],
    });
    tableEl.removeAttribute('aria-busy');
  }

  async function init() {
    const res = await fetch(resolveDataUrl('data/directory.json'));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();

    const { departments, entities, siglas, groups, types, schedules, rows } = payload;
    allRows = rows.map((r) => {
      const entidad = entities[r[2]] || '';
      const sigla = siglas[r[3]] || '';
      const tipo = types[r[4]] || '';
      const grupo = groups[r[5]] || '';
      const departamento = departments[r[6]] || '';
      const direccion = r[7] || '';
      const telefono = r[8] || '';
      const telefonoDisplay = formatTelefono(telefono);
      const horario = schedules[r[9]] || 'Horario no registrado';
      const activo = r[10] === 1;
      const mappable = r[11] === 1;
      return {
        codigoPAF: r[0],
        codigoEntidad: r[1],
        entidad,
        sigla,
        tipo,
        grupo,
        departamento,
        direccion,
        telefono,
        telefonoDisplay,
        horario,
        activo,
        estadoLabel: formatEstadoPunto(activo),
        mappable,
        _search: normalizeSpanish(
          `${r[0]} ${entidad} ${sigla} ${tipo} ${grupo} ${departamento} ${direccion} ${telefono} ${horario}`,
        ),
      };
    });

    const deptOpts = [...departments].sort((a, b) => ES_COLLATOR.compare(a, b));
    const groupOpts = [...groups].sort((a, b) => ES_COLLATOR.compare(a, b));
    populateSelect(deptoSel, deptOpts, 'Todos');
    populateSelect(grupoSel, groupOpts, 'Todos');
    updateCascadingOptions();

    const params = new URLSearchParams(window.location.search);
    const paramDepto = params.get('depto');
    const paramEntidad = params.get('entidad');
    const paramGrupo = params.get('grupo');
    const paramTipo = params.get('tipo');
    const paramQ = params.get('q');
    const paramPaf = params.get('paf');

    if (paramDepto) {
      const target = normalizeSpanish(paramDepto);
      if (target) {
        const opt = [...deptoSel.options].find(
          (o) => o.value !== '' && normalizeSpanish(o.value) === target,
        );
        if (opt) deptoSel.value = opt.value;
      }
    }
    if (paramGrupo) {
      const target = normalizeSpanish(paramGrupo);
      if (target) {
        const opt = [...grupoSel.options].find(
          (o) => o.value !== '' && normalizeSpanish(o.value) === target,
        );
        if (opt) grupoSel.value = opt.value;
      }
    }

    updateCascadingOptions();

    const trimmedEntidad = paramEntidad ? paramEntidad.trim() : '';
    if (trimmedEntidad) {
      const target = normalizeSpanish(trimmedEntidad);
      const opts = [...entidadSel.options].filter((o) => o.value !== '');
      const opt =
        opts.find((o) => o.value === trimmedEntidad) ||
        (target
          ? opts.find(
              (o) =>
                (o.dataset.name && normalizeSpanish(o.dataset.name) === target) ||
                (o.dataset.sigla && normalizeSpanish(o.dataset.sigla) === target) ||
                normalizeSpanish(o.textContent) === target,
            )
          : null);
      if (opt) {
        entidadSel.value = opt.value;
        unmatchedEntidadParam = null;
      } else {
        entidadSel.value = '';
        unmatchedEntidadParam = trimmedEntidad;
      }
    }
    if (paramTipo) {
      const target = normalizeSpanish(paramTipo);
      if (target) {
        const opt = [...tipoSel.options].find(
          (o) => o.value !== '' && normalizeSpanish(o.value) === target,
        );
        if (opt) tipoSel.value = opt.value;
      }
    }
    if (paramQ) {
      textoInput.value = paramQ;
    }
    const trimmedPaf = (paramPaf || '').trim();
    if (trimmedPaf) {
      const id = /^\d+$/.test(trimmedPaf) ? Number(trimmedPaf) : NaN;
      if (Number.isInteger(id) && id > 0) highlightPafId = id;
    }

    applyFilters();

    const onManualFilterChange = () => {
      highlightPafId = null;
      unmatchedEntidadParam = null;
      applyFilters();
    };

    deptoSel.addEventListener('change', () => {
      highlightPafId = null;
      unmatchedEntidadParam = null;
      updateCascadingOptions();
      applyFilters();
    });
    entidadSel.addEventListener('change', onManualFilterChange);
    grupoSel.addEventListener('change', () => {
      highlightPafId = null;
      unmatchedEntidadParam = null;
      updateCascadingOptions();
      applyFilters();
    });
    tipoSel.addEventListener('change', onManualFilterChange);
    activosCheck.addEventListener('change', onManualFilterChange);

    let debounce = null;
    textoInput.addEventListener('input', () => {
      clearTimeout(debounce);
      debounce = setTimeout(onManualFilterChange, 110);
    });

    clearBtn.addEventListener('click', () => {
      deptoSel.value = '';
      entidadSel.value = '';
      grupoSel.value = '';
      tipoSel.value = '';
      textoInput.value = '';
      activosCheck.checked = true;
      highlightPafId = null;
      unmatchedEntidadParam = null;
      updateCascadingOptions();
      applyFilters();
      window.history.replaceState({}, '', window.location.pathname);
    });
  }

  init().catch(() => {
    statusEl.textContent = 'No se pudo cargar el directorio de puntos.';
    tableEl.removeAttribute('aria-busy');
  });
}
