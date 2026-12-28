import { normalizeSpanish } from '../data/catalog.js';

function getNormalizedBase() {
  const raw = document.body?.dataset?.base || '/';
  return raw.endsWith('/') ? raw : `${raw}/`;
}

function resolveRouteHref(relativeHref) {
  const base = getNormalizedBase();
  const clean = String(relativeHref || '').replace(/^\/+/, '');
  return `${base}${clean}`;
}

function isEditableTarget(target) {
  if (!(target instanceof Element)) return false;
  const tag = target.tagName;
  if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return true;
  return Boolean(target.closest('[contenteditable="true"]'));
}

export function initSearchDialog() {
  const dialog = document.getElementById('editorial-search-dialog');
  const input = document.getElementById('editorial-search-input');
  const resultsEl = document.getElementById('editorial-search-results');
  const statusEl = document.getElementById('editorial-search-status');
  if (!(dialog instanceof HTMLDialogElement) || !input || !resultsEl || !statusEl) {
    return;
  }

  if (dialog.dataset.searchInitialized === 'true') return;
  dialog.dataset.searchInitialized = 'true';

  let entries = [];
  let loaded = false;
  let loadingPromise = null;
  let visibleItems = [];
  let activeIndex = -1;

  async function ensureLoaded() {
    if (loaded) return entries;
    if (loadingPromise) return loadingPromise;
    statusEl.textContent = 'Cargando índice local...';
    const url = resolveRouteHref('data/search-index.json');
    loadingPromise = fetch(url)
      .then((res) => {
        if (!res.ok) throw new Error(`HTTP ${res.status}`);
        return res.json();
      })
      .then((payload) => {
        const list = Array.isArray(payload) ? payload : payload?.entries || [];
        entries = list.map((item) => ({
          ...item,
          _search: normalizeSpanish(
            `${item.label || ''} ${item.detail || ''} ${item.kind || ''} ${item.keywords || ''}`,
          ),
        }));
        loaded = true;
        return entries;
      })
      .catch(() => {
        loadingPromise = null;
        visibleItems = [];
        activeIndex = -1;
        resultsEl.innerHTML = '';
        statusEl.textContent = 'No se pudo cargar el índice de búsqueda.';
        return [];
      });
    return loadingPromise;
  }

  function pickDefaultItems() {
    const order = ['Sección', 'Departamento', 'Entidad', 'Grupo', 'Conjunto', 'Tipo'];
    const picked = [];
    for (const kind of order) {
      let taken = 0;
      for (const item of entries) {
        if (item.kind === kind) {
          picked.push(item);
          taken += 1;
          if (taken >= 3) break;
        }
      }
      if (picked.length >= 15) break;
    }
    return picked.slice(0, 15);
  }

  function searchItems(rawQuery) {
    const query = normalizeSpanish(rawQuery);
    if (!query) return pickDefaultItems();
    const tokens = query.split(/\s+/).filter(Boolean);
    const scored = [];
    for (const item of entries) {
      if (!tokens.every((tok) => item._search.includes(tok))) continue;
      const labelNorm = normalizeSpanish(item.label);
      let score = 0;
      if (labelNorm === query) score += 100;
      else if (labelNorm.startsWith(query)) score += 60;
      else if (labelNorm.includes(query)) score += 30;
      if (item.kind === 'Departamento' || item.kind === 'Sección') score += 12;
      if (item.kind === 'Entidad') score += 6;
      scored.push({ item, score });
    }
    scored.sort((a, b) => b.score - a.score || (a.item.label || '').localeCompare(b.item.label || '', 'es'));
    return scored.slice(0, 24).map((s) => s.item);
  }

  function setActiveIndex(nextIdx) {
    if (!visibleItems.length) {
      activeIndex = -1;
      return;
    }
    const max = visibleItems.length - 1;
    if (nextIdx < 0) activeIndex = max;
    else if (nextIdx > max) activeIndex = 0;
    else activeIndex = nextIdx;

    const links = resultsEl.querySelectorAll('.search-result-link');
    links.forEach((link, idx) => {
      const active = idx === activeIndex;
      link.classList.toggle('is-active', active);
      link.setAttribute('aria-selected', active ? 'true' : 'false');
      if (active) {
        link.scrollIntoView({ block: 'nearest' });
      }
    });
  }

  function renderResults(rawQuery) {
    const queryClean = String(rawQuery || '').trim();
    visibleItems = searchItems(rawQuery);
    resultsEl.innerHTML = '';

    if (!visibleItems.length) {
      activeIndex = -1;
      const li = document.createElement('li');
      li.className = 'search-empty';
      li.textContent = 'Sin resultados para la búsqueda.';
      resultsEl.appendChild(li);
      statusEl.textContent = '0 resultados';
      return;
    }

    const fragment = document.createDocumentFragment();
    visibleItems.forEach((item) => {
      const li = document.createElement('li');
      li.className = 'search-result-item';
      li.setAttribute('role', 'presentation');

      const a = document.createElement('a');
      a.className = 'search-result-link';
      a.setAttribute('role', 'option');
      a.setAttribute('aria-selected', 'false');
      a.href = resolveRouteHref(item.href);

      const copy = document.createElement('span');
      copy.className = 'search-result-copy';

      const label = document.createElement('span');
      label.className = 'search-result-label';
      label.textContent = item.label || '';

      const detail = document.createElement('span');
      detail.className = 'search-result-detail';
      detail.textContent = item.detail || '';

      copy.append(label, detail);

      const kind = document.createElement('span');
      kind.className = 'search-result-kind';
      kind.textContent = item.kind || '';

      a.append(copy, kind);
      a.addEventListener('click', () => {
        closeDialog();
      });

      li.appendChild(a);
      fragment.appendChild(li);
    });

    resultsEl.appendChild(fragment);
    if (queryClean) {
      setActiveIndex(0);
    } else {
      activeIndex = -1;
    }

    statusEl.textContent = queryClean
      ? `${visibleItems.length} ${visibleItems.length === 1 ? 'resultado' : 'resultados'}`
      : `${entries.length.toLocaleString('es-BO')} elementos disponibles sin conexión`;
  }

  async function openDialog() {
    if (!dialog.open) {
      dialog.showModal();
    }
    input.focus();
    await ensureLoaded();
    if (!loaded) return;
    renderResults(input.value);
  }

  function closeDialog() {
    if (dialog.open) {
      dialog.close();
    }
  }

  document.querySelectorAll('[data-search-open]').forEach((btn) => {
    btn.addEventListener('click', () => {
      openDialog();
    });
  });

  dialog.querySelectorAll('[data-search-close]').forEach((btn) => {
    btn.addEventListener('click', () => {
      closeDialog();
    });
  });

  input.addEventListener('input', () => {
    if (!loaded) return;
    renderResults(input.value);
  });

  input.addEventListener('keydown', (event) => {
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActiveIndex(activeIndex + 1);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActiveIndex(activeIndex < 0 ? visibleItems.length - 1 : activeIndex - 1);
    } else if (event.key === 'Enter') {
      if (event.isComposing || event.keyCode === 229) return;
      event.preventDefault();
      if (activeIndex >= 0 && visibleItems[activeIndex]) {
        const targetHref = resolveRouteHref(visibleItems[activeIndex].href);
        closeDialog();
        window.location.assign(targetHref);
      }
    } else if (event.key === 'Escape') {
      event.preventDefault();
      closeDialog();
    }
  });

  document.addEventListener('keydown', (event) => {
    if ((event.metaKey || event.ctrlKey) && event.key.toLowerCase() === 'k') {
      event.preventDefault();
      if (dialog.open) closeDialog();
      else openDialog();
      return;
    }
    if (
      event.key === '/' &&
      !event.metaKey &&
      !event.ctrlKey &&
      !event.altKey &&
      !dialog.open &&
      !isEditableTarget(event.target)
    ) {
      event.preventDefault();
      openDialog();
    }
  });

  // Safari fallback for closedby="any" using bounding-box pointerdown/pointerup
  function isOutsideDialogBox(event) {
    const rect = dialog.getBoundingClientRect();
    return (
      event.clientY < rect.top ||
      event.clientY > rect.top + rect.height ||
      event.clientX < rect.left ||
      event.clientX > rect.left + rect.width
    );
  }

  if (!('closedBy' in HTMLDialogElement.prototype)) {
    let pointerStartedOnBackdrop = false;

    dialog.addEventListener('pointerdown', (event) => {
      pointerStartedOnBackdrop = event.target === dialog && isOutsideDialogBox(event);
    });

    dialog.addEventListener('pointerup', (event) => {
      if (pointerStartedOnBackdrop && event.target === dialog && isOutsideDialogBox(event)) {
        closeDialog();
      }
      pointerStartedOnBackdrop = false;
    });

    dialog.addEventListener('pointercancel', () => {
      pointerStartedOnBackdrop = false;
    });
  }
}
