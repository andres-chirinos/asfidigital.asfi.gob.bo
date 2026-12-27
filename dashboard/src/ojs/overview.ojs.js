import * as Plot from '@observablehq/plot';
import boliviaGeo from '../data/bolivia-departamentos.json';
import { GROUP_COLORS } from '../data/catalog.js';
import {
  PALETTE,
  PLOT_STYLE,
  createOjsModule,
  defineChart,
  defineResponsiveWidth,
  fmtInt,
  fmtPct,
  renderBoliviaChoropleth,
  resolveAppHref,
  resolveDataUrl,
} from './runtime.js';

function truncateLabel(str, maxLen = 28) {
  const s = String(str ?? '');
  return s.length > maxLen ? `${s.slice(0, maxLen - 1)}…` : s;
}

function renderUnavailable(el, message = 'No se pudo cargar esta sección.') {
  el.removeAttribute('aria-busy');
  const p = document.createElement('p');
  p.className = 'card-note';
  p.textContent = message;
  return p;
}

export function mountOverview() {
  const choroEl = document.getElementById('overview-choropleth');
  const deptBarsEl = document.getElementById('overview-dept-bars');
  const groupBarsEl = document.getElementById('overview-group-bars');
  const topEntitiesEl = document.getElementById('overview-top-entities');
  if (!choroEl || !deptBarsEl || !groupBarsEl || !topEntitiesEl) return;

  const { main } = createOjsModule();
  defineResponsiveWidth(main, deptBarsEl, 280, 560);

  main.define('summary', async () => {
    try {
      const res = await fetch(resolveDataUrl('data/summary.json'));
      if (!res.ok) throw new Error(`HTTP ${res.status}`);
      return await res.json();
    } catch {
      return null;
    }
  });

  defineChart(
    main,
    'choroplethChart',
    choroEl,
    (summary) => {
      if (!summary) return renderUnavailable(choroEl);
      const valuesByDepto = new Map(
        (summary.byDepartment || []).map((d) => [d.departamento, d.total]),
      );
      const node = renderBoliviaChoropleth(null, {
        geojson: boliviaGeo,
        valuesByDepto,
        legendLabel: 'Puntos de atención',
        formatValue: (v) => `${fmtInt(v)} puntos`,
        colorRange: ['#EBF2F6', '#1D4E6E'],
        onSelect: (depto) => {
          window.location.assign(resolveAppHref(`mapa/?depto=${encodeURIComponent(depto)}`));
        },
      });
      choroEl.removeAttribute('aria-busy');
      return node;
    },
    ['summary'],
  );

  defineChart(
    main,
    'deptBarsChart',
    deptBarsEl,
    (summary, width) => {
      if (!summary) return renderUnavailable(deptBarsEl);
      const data = summary.byDepartment || [];
      const maxVal = Math.max(...data.map((d) => d.total), 1);
      const chart = Plot.plot({
        width,
        height: Math.max(300, data.length * 36 + 34),
        marginLeft: 100,
        marginRight: 58,
        marginTop: 10,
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
          domain: data.map((d) => d.departamento),
        },
        marks: [
          Plot.barX(data, {
            x: 'total',
            y: 'departamento',
            fill: PALETTE.accent,
            rx: 2,
            title: (d) =>
              `${d.departamento}: ${fmtInt(d.total)} puntos (${fmtPct(d.share)}) · ${fmtInt(d.atms)} cajeros`,
          }),
          Plot.text(data, {
            x: 'total',
            y: 'departamento',
            text: (d) => fmtInt(d.total),
            dx: 6,
            textAnchor: 'start',
            fill: PALETTE.ink,
            fontSize: 11,
            fontWeight: 600,
          }),
          Plot.ruleX([0], { stroke: PALETTE.borderStrong }),
        ],
      });
      deptBarsEl.removeAttribute('aria-busy');
      return chart;
    },
    ['summary', 'width'],
  );

  defineChart(
    main,
    'groupBarsChart',
    groupBarsEl,
    (summary, width) => {
      if (!summary) return renderUnavailable(groupBarsEl);
      const data = summary.byGroup || [];
      const maxVal = Math.max(...data.map((d) => d.total), 1);
      const chart = Plot.plot({
        width,
        height: Math.max(260, data.length * 38 + 34),
        marginLeft: 146,
        marginRight: 60,
        marginTop: 10,
        marginBottom: 28,
        style: PLOT_STYLE,
        x: {
          domain: [0, maxVal * 1.18],
          grid: true,
          label: null,
          tickFormat: (d) => fmtInt(d),
        },
        y: {
          label: null,
          domain: data.map((d) => d.grupo),
          tickFormat: (d) => truncateLabel(d, 22),
        },
        marks: [
          Plot.barX(data, {
            x: 'total',
            y: 'grupo',
            fill: (d) => GROUP_COLORS[d.grupo] || PALETTE.accent,
            rx: 2,
            title: (d) => `${d.grupo}: ${fmtInt(d.total)} puntos (${fmtPct(d.share)})`,
          }),
          Plot.text(data, {
            x: 'total',
            y: 'grupo',
            text: (d) => fmtInt(d.total),
            dx: 6,
            textAnchor: 'start',
            fill: PALETTE.ink,
            fontSize: 11,
            fontWeight: 600,
          }),
          Plot.ruleX([0], { stroke: PALETTE.borderStrong }),
        ],
      });
      groupBarsEl.removeAttribute('aria-busy');
      return chart;
    },
    ['summary', 'width'],
  );

  defineChart(
    main,
    'topEntitiesList',
    topEntitiesEl,
    (summary) => {
      if (!summary) return renderUnavailable(topEntitiesEl);
      const top10 = (summary.topEntities || []).slice(0, 10);
      const ol = document.createElement('ol');
      ol.className = 'ranking-list';
      top10.forEach((entity, idx) => {
        const li = document.createElement('li');
        li.className = 'ranking-item';

        const pos = document.createElement('span');
        pos.className = 'ranking-pos';
        pos.textContent = `${idx + 1}.`;

        const nameWrap = document.createElement('span');
        nameWrap.className = 'ranking-name';

        const link = document.createElement('a');
        link.href = resolveAppHref(
          `directorio/?entidad=${encodeURIComponent(String(entity.codEntidad))}`,
        );
        link.textContent = entity.razonSocial;

        const sub = document.createElement('span');
        sub.className = 'cell-sub';
        sub.textContent = `${entity.sigla} · ${entity.tipoEntidad} · ${fmtPct(entity.share)}`;

        nameWrap.append(link, sub);

        const val = document.createElement('span');
        val.className = 'ranking-val';
        val.textContent = fmtInt(entity.total);

        li.append(pos, nameWrap, val);
        ol.appendChild(li);
      });
      topEntitiesEl.removeAttribute('aria-busy');
      return ol;
    },
    ['summary'],
  );
}
