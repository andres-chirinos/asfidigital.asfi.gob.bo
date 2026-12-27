import * as d3 from 'd3';
import boliviaGeo from '../data/bolivia-departamentos.json';
import {
  GROUP_COLORS,
  formatDistance,
  formatEstadoPunto,
  formatTelefono,
  haversineKm,
  isInsideBolivia,
  normalizeSpanish,
  parseDecimalCoord,
} from '../data/catalog.js';
import {
  ES_COLLATOR,
  PALETTE,
  fmtDec,
  fmtInt,
  resolveAppHref,
  resolveDataUrl,
} from './runtime.js';

export function mountMapa() {
  const stage = document.getElementById('mapa-stage');
  const canvas = document.getElementById('mapa-canvas');
  const tooltipEl = document.getElementById('mapa-tooltip');
  const legendEl = document.getElementById('mapa-legend');
  const statusEl = document.getElementById('mapa-status');
  const detailEl = document.getElementById('mapa-detail');

  const deptoSel = document.getElementById('mapa-depto');
  const entidadSel = document.getElementById('mapa-entidad');
  const grupoSel = document.getElementById('mapa-grupo');
  const tipoSel = document.getElementById('mapa-tipo');
  const textoInput = document.getElementById('mapa-texto');
  const activosCheck = document.getElementById('mapa-activos');
  const clearBtn = document.getElementById('mapa-clear');

  const geoLocateBtn = document.getElementById('geo-locate-btn');
  const geoForm = document.getElementById('geo-form');
  const geoLatInput = document.getElementById('geo-lat');
  const geoLonInput = document.getElementById('geo-lon');
  const geoStatusEl = document.getElementById('geo-status');
  const nearestListEl = document.getElementById('nearest-list');

  if (
    !stage ||
    !(canvas instanceof HTMLCanvasElement) ||
    !tooltipEl ||
    !legendEl ||
    !statusEl ||
    !detailEl ||
    !deptoSel ||
    !entidadSel ||
    !grupoSel ||
    !tipoSel ||
    !textoInput ||
    !activosCheck ||
    !clearBtn
  ) {
    return;
  }

  const ctx = canvas.getContext('2d');
  if (!ctx) return;

  let allPoints = [];
  let filteredPoints = [];
  let quadtree = d3.quadtree();
  let selectedPoint = null;
  let hoveredPoint = null;
  let userLocation = null; // { lat, lon, px, py, label }
  let nearestResults = [];
  let unmatchedEntidadParam = null;

  let width = 760;
  let height = 560;
  let dpr = Math.min(window.devicePixelRatio || 1, 2);
  let projection = null;
  let deptPaths = []; // [{ depto, path2d, centroid, bounds }]
  let currentTransform = d3.zoomIdentity;
  let rafPending = false;
  let zoomBehavior = null;

  function buildLegend() {
    legendEl.innerHTML = '';
    for (const [grupo, color] of Object.entries(GROUP_COLORS)) {
      const item = document.createElement('span');
      item.className = 'map-legend-item';
      const dot = document.createElement('span');
      dot.className = 'map-legend-dot';
      dot.style.backgroundColor = color;
      const text = document.createElement('span');
      text.textContent = grupo;
      item.append(dot, text);
      legendEl.appendChild(item);
    }
  }

  function populateSelect(selectEl, options, defaultLabel, currentValue = '') {
    const prev = currentValue;
    selectEl.innerHTML = '';
    const allOpt = document.createElement('option');
    allOpt.value = '';
    allOpt.textContent = defaultLabel;
    selectEl.appendChild(allOpt);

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
      if (o.value === prev) matched = true;
      selectEl.appendChild(o);
    }
    selectEl.value = matched ? prev : '';
  }

  function updateCascadingOptions() {
    const chosenDepto = deptoSel.value;
    const chosenGrupo = grupoSel.value;

    const entityMap = new Map();
    for (const pt of allPoints) {
      if (chosenDepto && pt.departamento !== chosenDepto) continue;
      if (!entityMap.has(pt.codigoEntidad)) {
        entityMap.set(pt.codigoEntidad, {
          value: String(pt.codigoEntidad),
          label: `${pt.entidad} (${pt.sigla})`,
          name: pt.entidad,
          sigla: pt.sigla,
          sortName: pt.entidad,
        });
      }
    }
    const entityOpts = [...entityMap.values()].sort((a, b) =>
      ES_COLLATOR.compare(a.sortName, b.sortName),
    );
    populateSelect(entidadSel, entityOpts, 'Todas', entidadSel.value);

    const typeSet = new Set();
    for (const pt of allPoints) {
      if (chosenGrupo && pt.grupo !== chosenGrupo) continue;
      typeSet.add(pt.tipo);
    }
    const typeOpts = [...typeSet].sort((a, b) => ES_COLLATOR.compare(a, b));
    populateSelect(tipoSel, typeOpts, 'Todos', tipoSel.value);
  }

  function projectGeometry() {
    const canvasRect = canvas.getBoundingClientRect();
    const rawW = canvasRect.width || stage.clientWidth || 760;
    const rawH = canvasRect.height || stage.clientHeight || 560;
    width = Math.max(160, Math.floor(rawW));
    height = Math.max(160, Math.floor(rawH));
    dpr = Math.min(window.devicePixelRatio || 1, 2);

    canvas.width = Math.floor(width * dpr);
    canvas.height = Math.floor(height * dpr);

    projection = d3.geoMercator().fitExtent(
      [
        [24, 24],
        [width - 24, height - 24],
      ],
      boliviaGeo,
    );

    const svgPathGen = d3.geoPath(projection);
    deptPaths = (boliviaGeo.features || []).map((feature) => {
      const pathStr = svgPathGen(feature) || '';
      const centroid = svgPathGen.centroid(feature);
      const bounds = svgPathGen.bounds(feature);
      return {
        depto: feature.properties?.departamento || '',
        path2d: new Path2D(pathStr),
        centroid,
        bounds,
      };
    });

    for (const pt of allPoints) {
      const coords = projection([pt.lon, pt.lat]);
      if (coords) {
        pt.px = coords[0];
        pt.py = coords[1];
      } else {
        pt.px = -9999;
        pt.py = -9999;
      }
    }

    if (userLocation) {
      const coords = projection([userLocation.lon, userLocation.lat]);
      if (coords) {
        userLocation.px = coords[0];
        userLocation.py = coords[1];
      }
    }

    rebuildQuadtree();
  }

  function rebuildQuadtree() {
    quadtree = d3
      .quadtree()
      .x((d) => d.px)
      .y((d) => d.py)
      .addAll(filteredPoints);
  }

  function scheduleRender() {
    if (rafPending) return;
    rafPending = true;
    requestAnimationFrame(() => {
      rafPending = false;
      renderCanvas();
    });
  }

  function renderCanvas() {
    if (!projection) return;
    ctx.save();
    ctx.scale(dpr, dpr);

    // Warm paper background
    ctx.fillStyle = PALETTE.bg;
    ctx.fillRect(0, 0, width, height);

    const t = currentTransform;
    const chosenDepto = deptoSel.value;

    // 1. Bolivia 9 departments vector boundaries (precomputed Path2D)
    ctx.save();
    ctx.translate(t.x, t.y);
    ctx.scale(t.k, t.k);

    for (const dept of deptPaths) {
      const isActiveDept = chosenDepto && dept.depto === chosenDepto;
      ctx.fillStyle = isActiveDept ? PALETTE.accentSoft : PALETTE.surface;
      ctx.fill(dept.path2d);
      ctx.strokeStyle = isActiveDept ? PALETTE.accent : PALETTE.borderStrong;
      ctx.lineWidth = (isActiveDept ? 1.6 : 1) / t.k;
      ctx.stroke(dept.path2d);
    }
    ctx.restore();

    // 2. Department names in screen space for crisp typography at any zoom
    ctx.save();
    ctx.font = '600 10.5px Inter, system-ui, sans-serif';
    ctx.textAlign = 'center';
    ctx.textBaseline = 'middle';
    for (const dept of deptPaths) {
      const [cx, cy] = dept.centroid;
      if (!Number.isFinite(cx) || !Number.isFinite(cy)) continue;
      const sx = cx * t.k + t.x;
      const sy = cy * t.k + t.y;
      if (sx < -40 || sx > width + 40 || sy < -20 || sy > height + 20) continue;
      ctx.lineWidth = 3;
      ctx.strokeStyle = 'rgba(255, 255, 255, 0.88)';
      ctx.strokeText(dept.depto, sx, sy);
      ctx.fillStyle = PALETTE.inkMuted;
      ctx.fillText(dept.depto, sx, sy);
    }
    ctx.restore();

    // 3. Viewport-culled PAF points colored by group
    const baseRadius = t.k < 3 ? 2.4 : t.k < 10 ? 3.2 : 4.6;
    const alpha = t.k < 3 ? 0.82 : 0.94;
    const pad = 12;

    ctx.save();
    ctx.globalAlpha = alpha;
    // Batch draw by group color to minimize canvas state changes
    const byColor = new Map();
    for (const pt of filteredPoints) {
      const sx = pt.px * t.k + t.x;
      const sy = pt.py * t.k + t.y;
      if (sx < -pad || sx > width + pad || sy < -pad || sy > height + pad) continue;
      let bucket = byColor.get(pt.color);
      if (!bucket) {
        bucket = [];
        byColor.set(pt.color, bucket);
      }
      bucket.push(sx, sy);
    }

    for (const [color, coords] of byColor.entries()) {
      ctx.fillStyle = color;
      ctx.beginPath();
      for (let i = 0; i < coords.length; i += 2) {
        const sx = coords[i];
        const sy = coords[i + 1];
        ctx.moveTo(sx + baseRadius, sy);
        ctx.arc(sx, sy, baseRadius, 0, Math.PI * 2);
      }
      ctx.fill();
    }
    ctx.restore();

    // 4. Nearest-point dashed connecting line + user reference pin
    if (userLocation && Number.isFinite(userLocation.px) && Number.isFinite(userLocation.py)) {
      const ux = userLocation.px * t.k + t.x;
      const uy = userLocation.py * t.k + t.y;

      if (selectedPoint) {
        const sx = selectedPoint.px * t.k + t.x;
        const sy = selectedPoint.py * t.k + t.y;
        ctx.save();
        ctx.beginPath();
        ctx.setLineDash([6, 4]);
        ctx.moveTo(ux, uy);
        ctx.lineTo(sx, sy);
        ctx.strokeStyle = PALETTE.danger;
        ctx.lineWidth = 2;
        ctx.stroke();
        ctx.restore();
      }

      // User pin crosshair + circle
      ctx.save();
      ctx.beginPath();
      ctx.arc(ux, uy, 7, 0, Math.PI * 2);
      ctx.fillStyle = '#FFFFFF';
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = PALETTE.danger;
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(ux, uy, 3, 0, Math.PI * 2);
      ctx.fillStyle = PALETTE.danger;
      ctx.fill();
      ctx.restore();
    }

    // 5. Hover ring
    if (hoveredPoint && hoveredPoint !== selectedPoint) {
      const hx = hoveredPoint.px * t.k + t.x;
      const hy = hoveredPoint.py * t.k + t.y;
      ctx.save();
      ctx.beginPath();
      ctx.arc(hx, hy, baseRadius + 4, 0, Math.PI * 2);
      ctx.strokeStyle = PALETTE.ink;
      ctx.lineWidth = 1.5;
      ctx.stroke();
      ctx.restore();
    }

    // 6. Selected point focus halo
    if (selectedPoint) {
      const sx = selectedPoint.px * t.k + t.x;
      const sy = selectedPoint.py * t.k + t.y;
      ctx.save();
      ctx.beginPath();
      ctx.arc(sx, sy, baseRadius + 5.5, 0, Math.PI * 2);
      ctx.fillStyle = '#FFFFFF';
      ctx.fill();
      ctx.lineWidth = 2.5;
      ctx.strokeStyle = PALETTE.ink;
      ctx.stroke();

      ctx.beginPath();
      ctx.arc(sx, sy, baseRadius + 1.5, 0, Math.PI * 2);
      ctx.fillStyle = selectedPoint.color;
      ctx.fill();
      ctx.restore();
    }

    ctx.restore();
  }

  function renderDetail(pt) {
    detailEl.innerHTML = '';
    if (!pt) {
      stage.dataset.selectedPaf = '';
      const p = document.createElement('p');
      p.className = 'card-note';
      p.textContent =
        'Seleccione un punto en el mapa o en la lista de cercanos para ver su ficha completa.';
      detailEl.appendChild(p);
      return;
    }

    stage.dataset.selectedPaf = String(pt.codigoPAF);

    const title = document.createElement('p');
    title.className = 'detail-title';
    title.textContent = `${pt.entidad} (${pt.sigla})`;

    const dl = document.createElement('dl');
    dl.className = 'detail-list';

    const rows = [
      ['Grupo', pt.grupo],
      ['Tipo', pt.tipo],
      ['Departamento', pt.departamento],
      ['Dirección', pt.direccion || 'No informada'],
      ['Teléfono', formatTelefono(pt.telefono)],
      ['Horario', pt.horario || 'Horario no registrado'],
      ['Estado', formatEstadoPunto(pt.estado)],
      ['Coordenadas', `${fmtDec(pt.lat, 5)}, ${fmtDec(pt.lon, 5)}`],
    ];

    if (userLocation) {
      const distKm = haversineKm(userLocation.lat, userLocation.lon, pt.lat, pt.lon);
      rows.splice(0, 0, ['Distancia', formatDistance(distKm)]);
    }

    for (const [k, v] of rows) {
      const dt = document.createElement('dt');
      dt.textContent = k;
      const dd = document.createElement('dd');
      dd.textContent = v;
      dl.append(dt, dd);
    }

    const actions = document.createElement('div');
    actions.className = 'detail-actions';

    const dirLink = document.createElement('a');
    dirLink.className = 'editorial-btn is-compact';
    dirLink.href = resolveAppHref(
      `directorio/?entidad=${encodeURIComponent(String(pt.codigoEntidad))}&paf=${encodeURIComponent(String(pt.codigoPAF))}`,
    );
    dirLink.textContent = 'Ver en directorio →';

    const entLink = document.createElement('a');
    entLink.className = 'editorial-btn is-compact';
    entLink.href = resolveAppHref(
      `entidades/?entidad=${encodeURIComponent(String(pt.codigoEntidad))}`,
    );
    entLink.textContent = 'Ficha de entidad →';

    actions.append(dirLink, entLink);
    detailEl.append(title, dl, actions);
  }

  function applyZoomTransform(nextTransform, animate = false) {
    if (!zoomBehavior) return;
    const sel = d3.select(canvas);
    if (animate) {
      sel.transition().duration(320).call(zoomBehavior.transform, nextTransform);
    } else {
      sel.call(zoomBehavior.transform, nextTransform);
    }
  }

  function fitBounds(minX, minY, maxX, maxY, maxScale = 18) {
    const bw = Math.max(10, maxX - minX);
    const bh = Math.max(10, maxY - minY);
    const k = Math.max(1, Math.min(maxScale, 0.84 / Math.max(bw / width, bh / height)));
    const tx = width / 2 - k * ((minX + maxX) / 2);
    const ty = height / 2 - k * ((minY + maxY) / 2);
    applyZoomTransform(d3.zoomIdentity.translate(tx, ty).scale(k), false);
  }

  function zoomToDepartment(deptoName) {
    const found = deptPaths.find((d) => d.depto === deptoName);
    if (!found) return;
    const [[x0, y0], [x1, y1]] = found.bounds;
    fitBounds(x0, y0, x1, y1, 10);
  }

  function zoomToPoint(pt, targetK = 14) {
    if (!pt || !Number.isFinite(pt.px)) return;
    const k = Math.max(1, Math.min(48, targetK));
    const tx = width / 2 - pt.px * k;
    const ty = height / 2 - pt.py * k;
    applyZoomTransform(d3.zoomIdentity.translate(tx, ty).scale(k), false);
  }

  function zoomToFiltered() {
    if (deptoSel.value && !entidadSel.value && !textoInput.value.trim()) {
      zoomToDepartment(deptoSel.value);
      return;
    }
    if (!filteredPoints.length) {
      applyZoomTransform(d3.zoomIdentity, false);
      return;
    }
    let minX = Infinity;
    let minY = Infinity;
    let maxX = -Infinity;
    let maxY = -Infinity;
    for (const pt of filteredPoints) {
      if (pt.px < minX) minX = pt.px;
      if (pt.py < minY) minY = pt.py;
      if (pt.px > maxX) maxX = pt.px;
      if (pt.py > maxY) maxY = pt.py;
    }
    fitBounds(minX, minY, maxX, maxY, 18);
  }

  function zoomToUserAndPoint(pt) {
    if (!userLocation || !pt) return;
    if (isInsideBolivia(userLocation.lat, userLocation.lon)) {
      const minX = Math.min(userLocation.px, pt.px);
      const maxX = Math.max(userLocation.px, pt.px);
      const minY = Math.min(userLocation.py, pt.py);
      const maxY = Math.max(userLocation.py, pt.py);
      fitBounds(minX - 6, minY - 6, maxX + 6, maxY + 6, 28);
    } else {
      zoomToPoint(pt, 14);
    }
  }

  function computeNearest(lat, lon, sourceLabel = '') {
    const coords = projection ? projection([lon, lat]) : null;
    userLocation = {
      lat,
      lon,
      px: coords ? coords[0] : -9999,
      py: coords ? coords[1] : -9999,
      label: sourceLabel,
    };

    if (!filteredPoints.length) {
      nearestResults = [];
      nearestListEl.innerHTML = '';
      geoStatusEl.className = 'geo-status is-error';
      geoStatusEl.textContent =
        'No hay puntos visibles con los filtros actuales. Limpie los filtros e intente nuevamente.';
      scheduleRender();
      return;
    }

    const top = [];
    for (const pt of filteredPoints) {
      const km = haversineKm(lat, lon, pt.lat, pt.lon);
      if (top.length < 5) {
        top.push({ pt, km });
        top.sort((a, b) => a.km - b.km);
      } else if (km < top[4].km) {
        top[4] = { pt, km };
        top.sort((a, b) => a.km - b.km);
      }
    }

    nearestResults = top;
    renderNearestList();

    const outsideNote = isInsideBolivia(lat, lon)
      ? ''
      : ' Las coordenadas están fuera de Bolivia; se muestran los puntos bolivianos más próximos.';
    const count = nearestResults.length;
    const total = filteredPoints.length;
    const foundText =
      count === 1
        ? '1 punto más cercano calculado'
        : `${count} puntos más cercanos calculados`;
    const totalText =
      total === 1 ? '1 ubicación visible' : `${fmtInt(total)} ubicaciones visibles`;
    const prefix = sourceLabel ? `${sourceLabel}: ` : '';
    geoStatusEl.className = 'geo-status';
    geoStatusEl.textContent = `${prefix}${foundText} entre ${totalText}.${outsideNote}`;

    if (nearestResults[0]) {
      selectedPoint = nearestResults[0].pt;
      renderDetail(selectedPoint);
      zoomToUserAndPoint(selectedPoint);
      renderNearestList();
    }
    scheduleRender();
  }

  function renderNearestList() {
    nearestListEl.innerHTML = '';
    for (const item of nearestResults) {
      const { pt, km } = item;
      const li = document.createElement('li');
      const btn = document.createElement('button');
      btn.type = 'button';
      btn.className =
        selectedPoint && selectedPoint.codigoPAF === pt.codigoPAF
          ? 'nearest-item is-selected'
          : 'nearest-item';
      btn.dataset.paf = String(pt.codigoPAF);
      btn.dataset.distanceM = String(Math.round(km * 1000));

      const main = document.createElement('span');
      main.className = 'nearest-item-main';

      const title = document.createElement('span');
      title.className = 'nearest-item-title';
      title.textContent = `${pt.entidad} (${pt.sigla})`;

      const meta = document.createElement('span');
      meta.className = 'nearest-item-meta';
      meta.textContent = `${pt.grupo} · ${pt.direccion || pt.departamento}`;

      main.append(title, meta);

      const dist = document.createElement('span');
      dist.className = 'nearest-item-dist';
      dist.textContent = formatDistance(km);

      btn.append(main, dist);
      btn.addEventListener('click', () => {
        selectedPoint = pt;
        renderDetail(pt);
        zoomToUserAndPoint(pt);
        renderNearestList();
        scheduleRender();
      });

      li.appendChild(btn);
      nearestListEl.appendChild(li);
    }
  }

  function applyFilters({ autoFit = false } = {}) {
    const depto = deptoSel.value;
    const entidad = entidadSel.value;
    const grupo = grupoSel.value;
    const tipo = tipoSel.value;
    const onlyActive = activosCheck.checked;
    const query = normalizeSpanish(textoInput.value);
    const tokens = query ? query.split(/\s+/).filter(Boolean) : [];

    filteredPoints = unmatchedEntidadParam
      ? []
      : allPoints.filter((pt) => {
          if (depto && pt.departamento !== depto) return false;
          if (entidad && String(pt.codigoEntidad) !== entidad) return false;
          if (grupo && pt.grupo !== grupo) return false;
          if (tipo && pt.tipo !== tipo) return false;
          if (onlyActive && !pt.estado) return false;
          if (tokens.length && !tokens.every((tok) => pt._search.includes(tok))) return false;
          return true;
        });

    stage.dataset.visibleCount = String(filteredPoints.length);
    statusEl.textContent = unmatchedEntidadParam
      ? 'No se encontraron puntos para la entidad consultada.'
      : `Mostrando ${fmtInt(filteredPoints.length)} de ${fmtInt(allPoints.length)} puntos ubicados en Bolivia`;

    if (!selectedPoint || !filteredPoints.includes(selectedPoint)) {
      selectedPoint = null;
      renderDetail(null);
    }

    rebuildQuadtree();

    if (userLocation) {
      computeNearest(userLocation.lat, userLocation.lon, userLocation.label);
    } else if (autoFit) {
      zoomToFiltered();
    }
    scheduleRender();
  }

  function findPointAtScreen(screenX, screenY) {
    const t = currentTransform;
    const worldX = (screenX - t.x) / t.k;
    const worldY = (screenY - t.y) / t.k;
    const searchRadius = 14 / t.k;
    return quadtree.find(worldX, worldY, searchRadius) || null;
  }

  function showHoverTooltip(pt, screenX, screenY) {
    if (!pt) {
      tooltipEl.hidden = true;
      return;
    }
    tooltipEl.innerHTML = '';
    const strong = document.createElement('strong');
    strong.textContent = `${pt.entidad} (${pt.sigla})`;
    const line1 = document.createElement('div');
    line1.textContent = `${pt.grupo} · ${pt.departamento}`;
    const line2 = document.createElement('div');
    line2.style.color = PALETTE.inkMuted;
    line2.textContent = pt.direccion || pt.tipo;
    tooltipEl.append(strong, line1, line2);
    tooltipEl.hidden = false;

    const tipWidth = Math.min(260, tooltipEl.offsetWidth || 220);
    const tipHeight = tooltipEl.offsetHeight || 72;
    const left = Math.max(8, Math.min(width - tipWidth - 8, screenX + 14));
    const top = Math.max(8, Math.min(height - tipHeight - 8, screenY - 12));
    tooltipEl.style.left = `${left}px`;
    tooltipEl.style.top = `${top}px`;
  }

  function wireInteractions() {
    zoomBehavior = d3
      .zoom()
      .scaleExtent([1, 48])
      .on('zoom', (event) => {
        currentTransform = event.transform;
        stage.dataset.zoomK = String(Number(currentTransform.k.toFixed(2)));
        scheduleRender();
      });

    d3.select(canvas).call(zoomBehavior);

    canvas.addEventListener('pointermove', (event) => {
      const rect = canvas.getBoundingClientRect();
      const x = rect.width > 0 ? ((event.clientX - rect.left) * width) / rect.width : 0;
      const y = rect.height > 0 ? ((event.clientY - rect.top) * height) / rect.height : 0;
      const hit = findPointAtScreen(x, y);
      if (hit !== hoveredPoint) {
        hoveredPoint = hit;
        canvas.style.cursor = hit ? 'pointer' : 'grab';
        scheduleRender();
      }
      showHoverTooltip(hit, x, y);
    });

    canvas.addEventListener('pointerleave', () => {
      hoveredPoint = null;
      tooltipEl.hidden = true;
      scheduleRender();
    });

    canvas.addEventListener('click', (event) => {
      const rect = canvas.getBoundingClientRect();
      const x = rect.width > 0 ? ((event.clientX - rect.left) * width) / rect.width : 0;
      const y = rect.height > 0 ? ((event.clientY - rect.top) * height) / rect.height : 0;
      const hit = findPointAtScreen(x, y);
      if (hit) {
        selectedPoint = hit;
        renderDetail(hit);
        renderNearestList();
        scheduleRender();
      }
    });

    stage.querySelectorAll('[data-map-action]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const action = btn.getAttribute('data-map-action');
        if (action === 'zoom-in') {
          d3.select(canvas).call(zoomBehavior.scaleBy, 1.6);
        } else if (action === 'zoom-out') {
          d3.select(canvas).call(zoomBehavior.scaleBy, 1 / 1.6);
        } else if (action === 'fit') {
          zoomToFiltered();
        } else if (action === 'reset') {
          applyZoomTransform(d3.zoomIdentity, false);
        }
      });
    });

    deptoSel.addEventListener('change', () => {
      unmatchedEntidadParam = null;
      updateCascadingOptions();
      applyFilters({ autoFit: true });
    });

    entidadSel.addEventListener('change', () => {
      unmatchedEntidadParam = null;
      applyFilters({ autoFit: true });
    });

    grupoSel.addEventListener('change', () => {
      unmatchedEntidadParam = null;
      updateCascadingOptions();
      applyFilters({ autoFit: false });
    });

    tipoSel.addEventListener('change', () => {
      unmatchedEntidadParam = null;
      applyFilters({ autoFit: false });
    });

    activosCheck.addEventListener('change', () => {
      unmatchedEntidadParam = null;
      applyFilters({ autoFit: false });
    });

    let searchDebounce = null;
    textoInput.addEventListener('input', () => {
      clearTimeout(searchDebounce);
      searchDebounce = setTimeout(() => {
        unmatchedEntidadParam = null;
        applyFilters({ autoFit: false });
      }, 120);
    });

    textoInput.addEventListener('keydown', (event) => {
      if (event.key === 'Enter' && (event.isComposing || event.keyCode === 229)) {
        return;
      }
    });

    clearBtn.addEventListener('click', () => {
      deptoSel.value = '';
      entidadSel.value = '';
      grupoSel.value = '';
      tipoSel.value = '';
      textoInput.value = '';
      activosCheck.checked = true;
      unmatchedEntidadParam = null;
      userLocation = null;
      nearestResults = [];
      nearestListEl.innerHTML = '';
      selectedPoint = null;
      renderDetail(null);
      geoStatusEl.className = 'geo-status';
      geoStatusEl.textContent =
        'Use su ubicación o ingrese coordenadas para calcular distancias exactas.';
      updateCascadingOptions();
      applyFilters({ autoFit: false });
      applyZoomTransform(d3.zoomIdentity, false);
      window.history.replaceState({}, '', window.location.pathname);
    });

    // User-triggered Geolocation ONLY (never called on page load)
    geoLocateBtn?.addEventListener('click', () => {
      if (typeof navigator === 'undefined' || !navigator.geolocation) {
        geoStatusEl.className = 'geo-status is-error';
        geoStatusEl.textContent =
          'Su navegador no dispone de geolocalización. Ingrese latitud y longitud manualmente.';
        geoLatInput?.focus();
        return;
      }

      geoStatusEl.className = 'geo-status';
      geoStatusEl.textContent = 'Consultando ubicación del dispositivo...';

      navigator.geolocation.getCurrentPosition(
        (pos) => {
          const lat = pos.coords.latitude;
          const lon = pos.coords.longitude;
          if (geoLatInput) geoLatInput.value = lat.toFixed(5);
          if (geoLonInput) geoLonInput.value = lon.toFixed(5);
          computeNearest(lat, lon, 'Mi ubicación');
        },
        (err) => {
          geoStatusEl.className = 'geo-status is-error';
          if (err && err.code === 1) {
            geoStatusEl.textContent =
              'Permiso de ubicación denegado. Ingrese latitud y longitud manualmente o elija una ciudad de referencia.';
          } else if (err && err.code === 2) {
            geoStatusEl.textContent =
              'No se pudo determinar su ubicación actual. Ingrese coordenadas manualmente o elija una ciudad de referencia.';
          } else if (err && err.code === 3) {
            geoStatusEl.textContent =
              'Tiempo de espera agotado al consultar ubicación. Intente nuevamente o ingrese coordenadas manualmente.';
          } else {
            geoStatusEl.textContent =
              'No fue posible obtener su ubicación. Ingrese latitud y longitud manualmente.';
          }
          geoLatInput?.focus();
        },
        { enableHighAccuracy: false, timeout: 8000, maximumAge: 60000 },
      );
    });

    geoForm?.addEventListener('submit', (event) => {
      event.preventDefault();
      const lat = parseDecimalCoord(geoLatInput?.value);
      const lon = parseDecimalCoord(geoLonInput?.value);

      if (lat === null || lon === null || lat < -90 || lat > 90 || lon < -180 || lon > 180) {
        userLocation = null;
        nearestResults = [];
        nearestListEl.innerHTML = '';
        renderDetail(selectedPoint);
        scheduleRender();
        geoStatusEl.className = 'geo-status is-error';
        geoStatusEl.textContent =
          'Ingrese valores numéricos válidos: latitud entre -90 y 90, longitud entre -180 y 180 (use punto o coma decimal).';
        if (lat === null || lat < -90 || lat > 90) geoLatInput?.focus();
        else geoLonInput?.focus();
        return;
      }

      computeNearest(lat, lon, 'Coordenadas');
    });

    document.querySelectorAll('[data-city-preset]').forEach((btn) => {
      btn.addEventListener('click', () => {
        const lat = Number(btn.getAttribute('data-lat'));
        const lon = Number(btn.getAttribute('data-lon'));
        const city = btn.getAttribute('data-city') || 'Referencia';
        if (geoLatInput) geoLatInput.value = String(lat).replace('.', ',');
        if (geoLonInput) geoLonInput.value = String(lon).replace('.', ',');
        computeNearest(lat, lon, city);
      });
    });

    if (typeof ResizeObserver !== 'undefined') {
      let resizeTimer = null;
      const ro = new ResizeObserver(() => {
        clearTimeout(resizeTimer);
        resizeTimer = setTimeout(() => {
          projectGeometry();
          scheduleRender();
        }, 120);
      });
      ro.observe(stage);
    }
  }

  function applyInitialParams() {
    const params = new URLSearchParams(window.location.search);
    const paramDepto = params.get('depto');
    const paramEntidad = params.get('entidad');
    const paramGrupo = params.get('grupo');
    const paramTipo = params.get('tipo');
    const paramQ = params.get('q');
    const paramPaf = params.get('paf');

    if (paramDepto) {
      const targetNorm = normalizeSpanish(paramDepto);
      if (targetNorm) {
        const opt = [...deptoSel.options].find(
          (o) => o.value !== '' && normalizeSpanish(o.value) === targetNorm,
        );
        if (opt) deptoSel.value = opt.value;
      }
    }

    if (paramGrupo) {
      const targetNorm = normalizeSpanish(paramGrupo);
      if (targetNorm) {
        const opt = [...grupoSel.options].find(
          (o) => o.value !== '' && normalizeSpanish(o.value) === targetNorm,
        );
        if (opt) grupoSel.value = opt.value;
      }
    }

    updateCascadingOptions();

    const trimmedEntidad = paramEntidad ? paramEntidad.trim() : '';
    if (trimmedEntidad) {
      const targetNorm = normalizeSpanish(trimmedEntidad);
      const opts = [...entidadSel.options].filter((o) => o.value !== '');
      const opt =
        opts.find((o) => o.value === trimmedEntidad) ||
        (targetNorm
          ? opts.find(
              (o) =>
                (o.dataset.name && normalizeSpanish(o.dataset.name) === targetNorm) ||
                (o.dataset.sigla && normalizeSpanish(o.dataset.sigla) === targetNorm) ||
                normalizeSpanish(o.textContent) === targetNorm,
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
      const targetNorm = normalizeSpanish(paramTipo);
      if (targetNorm) {
        const opt = [...tipoSel.options].find(
          (o) => o.value !== '' && normalizeSpanish(o.value) === targetNorm,
        );
        if (opt) tipoSel.value = opt.value;
      }
    }

    if (paramQ) {
      textoInput.value = paramQ;
    }

    applyFilters({ autoFit: Boolean(deptoSel.value || entidadSel.value) });

    const trimmedPaf = (paramPaf || '').trim();
    if (trimmedPaf) {
      const pafNum = /^\d+$/.test(trimmedPaf) ? Number(trimmedPaf) : NaN;
      const found =
        Number.isInteger(pafNum) && pafNum > 0
          ? filteredPoints.find((p) => p.codigoPAF === pafNum)
          : null;
      if (found) {
        selectedPoint = found;
        renderDetail(found);
        zoomToPoint(found, 14);
        scheduleRender();
      } else {
        selectedPoint = null;
        stage.dataset.selectedPaf = '';
        detailEl.innerHTML = '';
        const note = document.createElement('p');
        note.className = 'card-note';
        const existsOutsideFilters =
          Number.isInteger(pafNum) &&
          pafNum > 0 &&
          allPoints.some((p) => p.codigoPAF === pafNum);
        note.textContent = existsOutsideFilters
          ? 'Este punto no coincide con los filtros seleccionados.'
          : 'Este punto no cuenta con ubicación verificada en el mapa.';
        detailEl.appendChild(note);
      }
    }
  }

  async function init() {
    buildLegend();
    const res = await fetch(resolveDataUrl('data/map-points.json'));
    if (!res.ok) throw new Error(`HTTP ${res.status}`);
    const payload = await res.json();

    const { departments, entities, siglas, groups, types, schedules, points } = payload;
    allPoints = points.map((row) => {
      const departamento = departments[row[3]] || '';
      const entidad = entities[row[4]] || '';
      const sigla = siglas[row[5]] || '';
      const grupo = groups[row[6]] || '';
      const tipo = types[row[7]] || '';
      const direccion = row[9] || '';
      const telefono = row[10] || '';
      const horario = schedules[row[11]] || 'Horario no registrado';
      return {
        codigoPAF: row[0],
        lat: row[1],
        lon: row[2],
        departamento,
        entidad,
        sigla,
        grupo,
        tipo,
        estado: row[8] === 1,
        direccion,
        telefono,
        horario,
        codigoEntidad: row[12],
        color: GROUP_COLORS[grupo] || PALETTE.accent,
        px: 0,
        py: 0,
        _search: normalizeSpanish(`${entidad} ${sigla} ${departamento} ${grupo} ${tipo} ${direccion} ${telefono}`),
      };
    });

    const deptOpts = [...departments].sort((a, b) => ES_COLLATOR.compare(a, b));
    const groupOpts = [...groups].sort((a, b) => ES_COLLATOR.compare(a, b));
    populateSelect(deptoSel, deptOpts, 'Todos');
    populateSelect(grupoSel, groupOpts, 'Todos');
    updateCascadingOptions();

    projectGeometry();
    wireInteractions();
    applyInitialParams();
    stage.removeAttribute('aria-busy');
  }

  init().catch(() => {
    statusEl.textContent = 'No se pudo cargar el mapa de ubicaciones.';
    stage.removeAttribute('aria-busy');
  });
}
