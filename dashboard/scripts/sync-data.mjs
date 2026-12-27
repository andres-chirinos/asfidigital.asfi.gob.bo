import fs from 'node:fs';
import path from 'node:path';
import crypto from 'node:crypto';
import { fileURLToPath } from 'node:url';
import {
  formatEstadoEntidad,
  formatHorarios,
  normalizeSpanish,
} from '../src/data/catalog.js';

const __filename = fileURLToPath(import.meta.url);
const __dirname = path.dirname(__filename);
const DASHBOARD_ROOT = path.resolve(__dirname, '..');
const REPO_ROOT = path.resolve(DASHBOARD_ROOT, '..');
const PROCESSED_DIR = path.join(REPO_ROOT, 'data', 'processed');
const KNOWLEDGE_DIR = path.join(REPO_ROOT, 'knowledge');
const PUBLIC_DATA_DIR = path.join(DASHBOARD_ROOT, 'public', 'data');
const GEO_PATH = path.join(DASHBOARD_ROOT, 'src', 'data', 'bolivia-departamentos.json');

const ES_COLLATOR = new Intl.Collator('es', { numeric: true, sensitivity: 'base' });

function assertExistsNonEmpty(filePath, label) {
  if (!fs.existsSync(filePath)) {
    throw new Error(`Falta el archivo requerido (${label}): ${filePath}`);
  }
  const stat = fs.statSync(filePath);
  if (!stat.isFile() || stat.size === 0) {
    throw new Error(`El archivo requerido está vacío (${label}): ${filePath}`);
  }
  return stat.size;
}

function sha256File(filePath) {
  const hash = crypto.createHash('sha256');
  hash.update(fs.readFileSync(filePath));
  return hash.digest('hex');
}

/**
 * RFC-4180 compliant CSV parser handling quoted fields, embedded quotes, and LF/CRLF.
 */
function parseCsv(text) {
  const cleanText = text.charCodeAt(0) === 0xfeff ? text.slice(1) : text;
  const rows = [];
  let row = [];
  let field = '';
  let inQuotes = false;

  for (let i = 0; i < cleanText.length; i += 1) {
    const ch = cleanText[i];
    if (inQuotes) {
      if (ch === '"') {
        if (cleanText[i + 1] === '"') {
          field += '"';
          i += 1;
        } else {
          inQuotes = false;
        }
      } else {
        field += ch;
      }
    } else if (ch === '"') {
      inQuotes = true;
    } else if (ch === ',') {
      row.push(field);
      field = '';
    } else if (ch === '\r') {
      if (cleanText[i + 1] === '\n') i += 1;
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else if (ch === '\n') {
      row.push(field);
      rows.push(row);
      row = [];
      field = '';
    } else {
      field += ch;
    }
  }

  if (field.length > 0 || row.length > 0) {
    row.push(field);
    rows.push(row);
  }

  if (rows.length < 2) return [];
  const headers = rows[0];
  const records = [];
  for (let r = 1; r < rows.length; r += 1) {
    const values = rows[r];
    if (values.length === 1 && values[0] === '') continue;
    const obj = {};
    for (let c = 0; c < headers.length; c += 1) {
      obj[headers[c]] = values[c] ?? '';
    }
    records.push(obj);
  }
  return records;
}

function cleanPhone(raw) {
  const s = String(raw ?? '').trim();
  if (!s || /^0+$/.test(s)) return '';
  return s;
}

function round5(v) {
  const n = Number(v);
  return Number.isFinite(n) ? Math.round(n * 1e5) / 1e5 : 0;
}

function formatIntEs(value) {
  const n = Math.trunc(Number(value));
  if (!Number.isFinite(n)) return '0';
  const sign = n < 0 ? '-' : '';
  return `${sign}${Math.abs(n).toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.')}`;
}

function writeJson(fileName, data) {
  const dest = path.join(PUBLIC_DATA_DIR, fileName);
  fs.writeFileSync(dest, JSON.stringify(data), 'utf8');
  return fs.statSync(dest).size;
}

function copyVerbatim(fileName) {
  const src = path.join(PROCESSED_DIR, fileName);
  const bytes = assertExistsNonEmpty(src, fileName);
  const dest = path.join(PUBLIC_DATA_DIR, fileName);
  fs.copyFileSync(src, dest);
  return { file: fileName, bytes, sha256: sha256File(src) };
}

function createDictIndexer() {
  const map = new Map();
  const list = [];
  return {
    getIndex(val) {
      const key = String(val ?? '');
      if (map.has(key)) return map.get(key);
      const idx = list.length;
      map.set(key, idx);
      list.push(key);
      return idx;
    },
    values() {
      return list;
    },
  };
}

function main() {
  const startedAt = Date.now();

  // 1. Strictly read-only verification of upstream processed data & knowledge bundle
  assertExistsNonEmpty(path.join(KNOWLEDGE_DIR, 'index.md'), 'knowledge/index.md');
  assertExistsNonEmpty(
    path.join(KNOWLEDGE_DIR, '.odkn', 'manifest.json'),
    'knowledge/.odkn/manifest.json',
  );
  assertExistsNonEmpty(
    path.join(KNOWLEDGE_DIR, 'datasets', 'datapackage.yaml'),
    'knowledge/datasets/datapackage.yaml',
  );

  const reportPath = path.join(PROCESSED_DIR, 'reconciliation_report.json');
  assertExistsNonEmpty(reportPath, 'reconciliation_report.json');
  const report = JSON.parse(fs.readFileSync(reportPath, 'utf8'));

  const puntosCsvPath = path.join(PROCESSED_DIR, 'puntos_atencion.csv');
  const entidadesCsvPath = path.join(PROCESSED_DIR, 'entidades_mercado.csv');
  const tiposCsvPath = path.join(PROCESSED_DIR, 'tipos_punto_atencion.csv');
  assertExistsNonEmpty(puntosCsvPath, 'puntos_atencion.csv');
  assertExistsNonEmpty(entidadesCsvPath, 'entidades_mercado.csv');
  assertExistsNonEmpty(tiposCsvPath, 'tipos_punto_atencion.csv');

  const geo = JSON.parse(fs.readFileSync(GEO_PATH, 'utf8'));
  const geoByDepto = new Map();
  for (const feat of geo.features || []) {
    const props = feat.properties || {};
    geoByDepto.set(props.departamento, {
      slug: props.slug || normalizeSpanish(props.departamento).replace(/\s+/g, '-'),
      capital: props.capital || '',
    });
  }

  // 2. Parse CSVs (read-only)
  const puntosRaw = parseCsv(fs.readFileSync(puntosCsvPath, 'utf8'));
  const entidadesRaw = parseCsv(fs.readFileSync(entidadesCsvPath, 'utf8'));
  const tiposRaw = parseCsv(fs.readFileSync(tiposCsvPath, 'utf8'));

  if (puntosRaw.length === 0 || entidadesRaw.length === 0 || tiposRaw.length === 0) {
    throw new Error('Uno o más archivos procesados no contienen registros.');
  }

  // Canonical entity lookup by numeric codEntidad
  const entityById = new Map();
  for (const row of entidadesRaw) {
    const codEntidad = Number(row.codEntidad);
    entityById.set(codEntidad, {
      codEntidad,
      razonSocial: String(row.razonSocial || '').trim(),
      sigla: String(row.sigla || '').trim(),
      estado: formatEstadoEntidad(row.estadoRegistro),
      tipoEntidadCodigo: String(row.tipo_entidad_codigo || '').trim(),
      tipoEntidadNombre: String(row.tipo_entidad_nombre || '').trim(),
      tipoEntidadVigente: String(row.tipo_entidad_vigente).toLowerCase() === 'true',
      pafCount: 0,
      activePafCount: 0,
      atmCount: 0,
      deptSet: new Set(),
      groups: {},
    });
  }

  // Type lookup by ccodigo
  const typeByCode = new Map();
  for (const row of tiposRaw) {
    const code = String(row.ccodigo || '').trim();
    typeByCode.set(code, {
      code,
      groupCode: String(row.cgrupo || '').trim(),
      grupo: String(row.desGrupo || '').trim(),
      nombre: String(row.tnombre || '').trim(),
      descripcion: String(row.tdescripcion || '').trim(),
      total: 0,
    });
  }

  // Aggregators
  const deptAgg = new Map();
  const groupAgg = new Map();
  let mappableCount = 0;
  let atmCount = 0;

  // Dictionaries for compact payloads
  const mapDeptoDict = createDictIndexer();
  const mapEntityDict = createDictIndexer();
  const mapSiglaDict = createDictIndexer();
  const mapGroupDict = createDictIndexer();
  const mapTypeDict = createDictIndexer();
  const mapScheduleDict = createDictIndexer();
  const mapPoints = [];

  const dirDeptoDict = createDictIndexer();
  const dirEntityDict = createDictIndexer();
  const dirSiglaDict = createDictIndexer();
  const dirGroupDict = createDictIndexer();
  const dirTypeDict = createDictIndexer();
  const dirScheduleDict = createDictIndexer();
  const dirRows = [];

  for (const row of puntosRaw) {
    const codigoPAF = Number(row.codigoPAF);
    const codigoEntidad = Number(row.codigoEntidad);
    const canonicalEntity = entityById.get(codigoEntidad);
    const entidadNombre = canonicalEntity?.razonSocial || String(row.entidad || '').trim();
    const sigla = canonicalEntity?.sigla || String(row.tentidadSigla || '').trim();
    const deptoCode = String(row.cod_departamento || '').trim();
    const departamento = String(row.departamento || '').trim();
    const cgrupo = String(row.cgrupo || '').trim();
    const desGrupo = String(row.desGrupo || '').trim();
    const ctipo = String(row.ctipoSucursal || '').trim();
    const tipoNombre = String(row.tdescripcion || '').trim() || typeByCode.get(ctipo)?.nombre || ctipo;
    const active = String(row.estado).toLowerCase() === 'true';
    const fueraBolivia = String(row.coordenada_fuera_bolivia).toLowerCase() === 'true';
    const mappable = !fueraBolivia;
    const lat = round5(row.latitud);
    const lon = round5(row.longitud);
    const direccion = String(row.html_direccion || '').trim();
    const telefono = cleanPhone(row.html_telefono);
    const horario = formatHorarios(row.html_horarios_json);

    if (mappable) mappableCount += 1;
    if (cgrupo === 'CA') atmCount += 1;

    // Department aggregation
    if (!deptAgg.has(departamento)) {
      const gInfo = geoByDepto.get(departamento) || {
        slug: normalizeSpanish(departamento).replace(/\s+/g, '-'),
        capital: '',
      };
      deptAgg.set(departamento, {
        code: deptoCode,
        departamento,
        slug: gInfo.slug,
        capital: gInfo.capital,
        total: 0,
        mappable: 0,
        atms: 0,
        entitySet: new Set(),
      });
    }
    const dRec = deptAgg.get(departamento);
    dRec.total += 1;
    if (mappable) dRec.mappable += 1;
    if (cgrupo === 'CA') dRec.atms += 1;
    dRec.entitySet.add(codigoEntidad);

    // Group aggregation
    if (!groupAgg.has(cgrupo)) {
      groupAgg.set(cgrupo, {
        code: cgrupo,
        grupo: desGrupo,
        total: 0,
        mappable: 0,
      });
    }
    const gRec = groupAgg.get(cgrupo);
    gRec.total += 1;
    if (mappable) gRec.mappable += 1;

    // Type aggregation
    const tRec = typeByCode.get(ctipo);
    if (tRec) tRec.total += 1;

    // Entity aggregation
    if (canonicalEntity) {
      canonicalEntity.pafCount += 1;
      if (active) canonicalEntity.activePafCount += 1;
      if (cgrupo === 'CA') canonicalEntity.atmCount += 1;
      canonicalEntity.deptSet.add(departamento);
      canonicalEntity.groups[desGrupo] = (canonicalEntity.groups[desGrupo] || 0) + 1;
    }

    // Compact map point tuple (valid Bolivia points only)
    if (mappable) {
      mapPoints.push([
        codigoPAF,
        lat,
        lon,
        mapDeptoDict.getIndex(departamento),
        mapEntityDict.getIndex(entidadNombre),
        mapSiglaDict.getIndex(sigla),
        mapGroupDict.getIndex(desGrupo),
        mapTypeDict.getIndex(tipoNombre),
        active ? 1 : 0,
        direccion,
        telefono,
        mapScheduleDict.getIndex(horario),
        codigoEntidad,
      ]);
    }

    // Compact directory tuple (all 11,814 PAFs)
    dirRows.push([
      codigoPAF,
      codigoEntidad,
      dirEntityDict.getIndex(entidadNombre),
      dirSiglaDict.getIndex(sigla),
      dirTypeDict.getIndex(tipoNombre),
      dirGroupDict.getIndex(desGrupo),
      dirDeptoDict.getIndex(departamento),
      direccion,
      telefono,
      dirScheduleDict.getIndex(horario),
      active ? 1 : 0,
      mappable ? 1 : 0,
    ]);
  }

  // Finalize entities and entity types
  const entitiesList = [...entityById.values()]
    .map((e) => ({
      codEntidad: e.codEntidad,
      razonSocial: e.razonSocial,
      sigla: e.sigla,
      estado: e.estado,
      tipoEntidadCodigo: e.tipoEntidadCodigo,
      tipoEntidadNombre: e.tipoEntidadNombre,
      tipoEntidadVigente: e.tipoEntidadVigente,
      pafCount: e.pafCount,
      activePafCount: e.activePafCount,
      atmCount: e.atmCount,
      departmentCount: e.deptSet.size,
      departments: [...e.deptSet].sort((a, b) => ES_COLLATOR.compare(a, b)),
      groups: e.groups,
    }))
    .sort((a, b) => b.pafCount - a.pafCount || ES_COLLATOR.compare(a.razonSocial, b.razonSocial));

  const entityTypeMap = new Map();
  for (const e of entitiesList) {
    if (!entityTypeMap.has(e.tipoEntidadCodigo)) {
      entityTypeMap.set(e.tipoEntidadCodigo, {
        code: e.tipoEntidadCodigo,
        nombre: e.tipoEntidadNombre,
        entities: 0,
        withPafs: 0,
        pafs: 0,
      });
    }
    const rec = entityTypeMap.get(e.tipoEntidadCodigo);
    rec.entities += 1;
    if (e.pafCount > 0) rec.withPafs += 1;
    rec.pafs += e.pafCount;
  }
  const entityTypesList = [...entityTypeMap.values()].sort(
    (a, b) => b.entities - a.entities || b.pafs - a.pafs || ES_COLLATOR.compare(a.nombre, b.nombre),
  );

  const byDepartment = [...deptAgg.values()]
    .map((d) => ({
      code: d.code,
      departamento: d.departamento,
      slug: d.slug,
      capital: d.capital,
      total: d.total,
      mappable: d.mappable,
      atms: d.atms,
      entities: d.entitySet.size,
      share: Number(((d.total / puntosRaw.length) * 100).toFixed(2)),
    }))
    .sort((a, b) => b.total - a.total || ES_COLLATOR.compare(a.departamento, b.departamento));

  const byGroup = [...groupAgg.values()]
    .map((g) => ({
      code: g.code,
      grupo: g.grupo,
      total: g.total,
      mappable: g.mappable,
      share: Number(((g.total / puntosRaw.length) * 100).toFixed(2)),
    }))
    .sort((a, b) => b.total - a.total || ES_COLLATOR.compare(a.grupo, b.grupo));

  const byType = [...typeByCode.values()].sort(
    (a, b) => b.total - a.total || ES_COLLATOR.compare(a.nombre, b.nombre),
  );

  const entitiesWithPafs = entitiesList.filter((e) => e.pafCount > 0).length;
  const minDate = report?.temporal_coverage?.min_fecha_modificacion || '2011-10-13T16:01:00Z';
  const maxDate = report?.temporal_coverage?.max_fecha_modificacion || '2026-04-02T22:34:38Z';

  // 3. Emit files into gitignored dashboard/public/data/
  fs.mkdirSync(PUBLIC_DATA_DIR, { recursive: true });

  // Copy downloadable thematic datasets verbatim
  const dlPuntosCsv = copyVerbatim('puntos_atencion.csv');
  const dlPuntosParquet = copyVerbatim('puntos_atencion.parquet');
  const dlPuntosGeojson = copyVerbatim('puntos_atencion.geojson');
  const dlEntidadesCsv = copyVerbatim('entidades_mercado.csv');
  const dlEntidadesParquet = copyVerbatim('entidades_mercado.parquet');
  const dlTiposCsv = copyVerbatim('tipos_punto_atencion.csv');
  const dlTiposParquet = copyVerbatim('tipos_punto_atencion.parquet');

  const summary = {
    updatedAt: maxDate,
    kpis: {
      totalPafs: puntosRaw.length,
      mappablePafs: mappableCount,
      totalEntities: entitiesList.length,
      entitiesWithPafs,
      entitiesWithoutPafs: entitiesList.length - entitiesWithPafs,
      departments: byDepartment.length,
      atms: atmCount,
      atmSharePct: Number(((atmCount / puntosRaw.length) * 100).toFixed(1)),
      pafGroups: byGroup.length,
      pafTypes: byType.length,
      entityTypes: entityTypesList.length,
    },
    dateRange: {
      min: minDate,
      max: maxDate,
      label: `${minDate.slice(0, 4)}–${maxDate.slice(0, 4)}`,
    },
    byDepartment,
    byGroup,
    byType,
    topEntities: entitiesList.slice(0, 15).map((e) => ({
      codEntidad: e.codEntidad,
      sigla: e.sigla,
      razonSocial: e.razonSocial,
      tipoEntidad: e.tipoEntidadNombre,
      total: e.pafCount,
      atms: e.atmCount,
      departments: e.departmentCount,
      share: Number(((e.pafCount / puntosRaw.length) * 100).toFixed(1)),
    })),
    byEntityType: entityTypesList,
  };

  const mapPointsPayload = {
    count: mapPoints.length,
    columns: [
      'codigoPAF',
      'lat',
      'lon',
      'deptoIdx',
      'entidadIdx',
      'siglaIdx',
      'grupoIdx',
      'tipoIdx',
      'estado',
      'direccion',
      'telefono',
      'horarioIdx',
      'codigoEntidad',
    ],
    departments: mapDeptoDict.values(),
    entities: mapEntityDict.values(),
    siglas: mapSiglaDict.values(),
    groups: mapGroupDict.values(),
    types: mapTypeDict.values(),
    schedules: mapScheduleDict.values(),
    points: mapPoints,
  };

  const entitiesPayload = {
    total: entitiesList.length,
    withPafs: entitiesWithPafs,
    withoutPafs: entitiesList.length - entitiesWithPafs,
    types: entityTypesList,
    entities: entitiesList,
  };

  const directoryPayload = {
    count: dirRows.length,
    columns: [
      'codigoPAF',
      'codigoEntidad',
      'entidadIdx',
      'siglaIdx',
      'tipoIdx',
      'grupoIdx',
      'deptoIdx',
      'direccion',
      'telefono',
      'horarioIdx',
      'estado',
      'mappable',
    ],
    departments: dirDeptoDict.values(),
    entities: dirEntityDict.values(),
    siglas: dirSiglaDict.values(),
    groups: dirGroupDict.values(),
    types: dirTypeDict.values(),
    schedules: dirScheduleDict.values(),
    rows: dirRows,
  };

  // Search index (417 entries: 5 pages, 9 depts, 344 entities, 18 entity types, 7 groups, 31 types, 3 datasets)
  const searchEntries = [
    {
      kind: 'Sección',
      label: 'Resumen',
      detail: 'Indicadores nacionales, mapa departamental y principales entidades',
      href: '',
      keywords: 'resumen inicio indicadores portada nacional bolivia',
    },
    {
      kind: 'Sección',
      label: 'Mapa',
      detail: `Ubicación sin conexión de ${formatIntEs(mappableCount)} puntos y buscador de cercanos`,
      href: 'mapa/',
      keywords: 'mapa ubicaciones cercanos coordenadas cajeros agencias',
    },
    {
      kind: 'Sección',
      label: 'Entidades',
      detail: `Catálogo de ${formatIntEs(entitiesList.length)} entidades financieras supervisadas y ${formatIntEs(entityTypesList.length)} categorías`,
      href: 'entidades/',
      keywords: 'entidades bancos cooperativas casas de cambio tipos',
    },
    {
      kind: 'Sección',
      label: 'Directorio',
      detail: `Tabla filtrable de ${formatIntEs(puntosRaw.length)} puntos con dirección, teléfono y horarios`,
      href: 'directorio/',
      keywords: 'directorio direcciones telefonos horarios sucursales oficinas',
    },
    {
      kind: 'Sección',
      label: 'Datos',
      detail: 'Vista previa y descargas abiertas en CSV, Parquet y GeoJSON',
      href: 'datos/',
      keywords: 'datos descargas csv parquet geojson catalogo tablas',
    },
  ];

  for (const d of byDepartment) {
    searchEntries.push({
      kind: 'Departamento',
      label: d.departamento,
      detail: `${formatIntEs(d.total)} puntos · Capital: ${d.capital || d.departamento}`,
      href: `mapa/?depto=${encodeURIComponent(d.departamento)}`,
      keywords: normalizeSpanish(`${d.departamento} ${d.capital} departamento`),
    });
  }

  for (const e of entitiesList) {
    const pafText =
      e.pafCount === 1
        ? '1 punto de atención'
        : `${formatIntEs(e.pafCount)} puntos de atención`;
    searchEntries.push({
      kind: 'Entidad',
      label: e.razonSocial,
      detail: `${e.sigla} · ${e.tipoEntidadNombre} · ${pafText}`,
      href: `entidades/?entidad=${encodeURIComponent(String(e.codEntidad))}`,
      keywords: normalizeSpanish(`${e.razonSocial} ${e.sigla} ${e.tipoEntidadNombre}`),
    });
  }

  for (const t of entityTypesList) {
    searchEntries.push({
      kind: 'Tipo',
      label: t.nombre,
      detail: `${formatIntEs(t.entities)} entidades · ${formatIntEs(t.pafs)} puntos`,
      href: `entidades/?tipo=${encodeURIComponent(t.nombre)}`,
      keywords: normalizeSpanish(`${t.nombre} categoria entidad`),
    });
  }

  for (const g of byGroup) {
    searchEntries.push({
      kind: 'Grupo',
      label: g.grupo,
      detail: `${formatIntEs(g.total)} puntos de atención`,
      href: `mapa/?grupo=${encodeURIComponent(g.grupo)}`,
      keywords: normalizeSpanish(`${g.grupo} grupo punto`),
    });
  }

  for (const tp of byType) {
    searchEntries.push({
      kind: 'Subtipo',
      label: tp.nombre,
      detail: `${tp.grupo} · ${formatIntEs(tp.total)} puntos`,
      href:
        tp.total > 0
          ? `directorio/?tipo=${encodeURIComponent(tp.nombre)}`
          : 'datos/?tabla=tipos',
      keywords: normalizeSpanish(`${tp.nombre} ${tp.grupo} ${tp.descripcion}`),
    });
  }

  const datasetsCatalog = [
    {
      slug: 'puntos',
      tabLabel: 'Puntos',
      title: 'Puntos de atención financiera',
      description:
        'Registro consolidado de oficinas, agencias, sucursales, ventanillas y cajeros automáticos en los 9 departamentos de Bolivia.',
      rows: puntosRaw.length,
      previewColumns: [
        { key: 'entidad', label: 'Entidad', type: 'text' },
        { key: 'sigla', label: 'Sigla', type: 'text' },
        { key: 'grupo', label: 'Grupo', type: 'text' },
        { key: 'tipo', label: 'Tipo', type: 'text' },
        { key: 'departamento', label: 'Departamento', type: 'text' },
        { key: 'direccion', label: 'Dirección', type: 'text' },
        { key: 'telefono', label: 'Teléfono', type: 'text' },
        { key: 'estado', label: 'Estado', type: 'text' },
      ],
      downloads: [
        {
          format: 'CSV',
          file: dlPuntosCsv.file,
          href: `data/${dlPuntosCsv.file}`,
          bytes: dlPuntosCsv.bytes,
          sha256: dlPuntosCsv.sha256,
        },
        {
          format: 'Parquet',
          file: dlPuntosParquet.file,
          href: `data/${dlPuntosParquet.file}`,
          bytes: dlPuntosParquet.bytes,
          sha256: dlPuntosParquet.sha256,
        },
        {
          format: 'GeoJSON',
          file: dlPuntosGeojson.file,
          href: `data/${dlPuntosGeojson.file}`,
          bytes: dlPuntosGeojson.bytes,
          sha256: dlPuntosGeojson.sha256,
        },
      ],
    },
    {
      slug: 'entidades',
      tabLabel: 'Entidades',
      title: 'Entidades del sistema financiero',
      description:
        'Listado oficial de entidades supervisadas por ASFI con razón social, sigla, categoría institucional y estado de registro.',
      rows: entitiesList.length,
      previewColumns: [
        { key: 'razonSocial', label: 'Entidad', type: 'text' },
        { key: 'sigla', label: 'Sigla', type: 'text' },
        { key: 'tipoEntidadNombre', label: 'Tipo', type: 'text' },
        { key: 'pafCount', label: 'Puntos', type: 'int' },
        { key: 'estado', label: 'Estado', type: 'text' },
      ],
      downloads: [
        {
          format: 'CSV',
          file: dlEntidadesCsv.file,
          href: `data/${dlEntidadesCsv.file}`,
          bytes: dlEntidadesCsv.bytes,
          sha256: dlEntidadesCsv.sha256,
        },
        {
          format: 'Parquet',
          file: dlEntidadesParquet.file,
          href: `data/${dlEntidadesParquet.file}`,
          bytes: dlEntidadesParquet.bytes,
          sha256: dlEntidadesParquet.sha256,
        },
      ],
    },
    {
      slug: 'tipos',
      tabLabel: 'Tipos',
      title: 'Tipos de punto de atención',
      description:
        'Catálogo de modalidades de atención financiera agrupadas por categoría operativa y descripción funcional.',
      rows: byType.length,
      previewColumns: [
        { key: 'grupo', label: 'Grupo', type: 'text' },
        { key: 'nombre', label: 'Nombre', type: 'text' },
        { key: 'descripcion', label: 'Descripción', type: 'text' },
        { key: 'total', label: 'Puntos', type: 'int' },
      ],
      downloads: [
        {
          format: 'CSV',
          file: dlTiposCsv.file,
          href: `data/${dlTiposCsv.file}`,
          bytes: dlTiposCsv.bytes,
          sha256: dlTiposCsv.sha256,
        },
        {
          format: 'Parquet',
          file: dlTiposParquet.file,
          href: `data/${dlTiposParquet.file}`,
          bytes: dlTiposParquet.bytes,
          sha256: dlTiposParquet.sha256,
        },
      ],
    },
  ];

  for (const ds of datasetsCatalog) {
    searchEntries.push({
      kind: 'Conjunto',
      label: ds.tabLabel,
      detail: `${ds.title} · ${ds.rows.toLocaleString('es-BO')} registros`,
      href: `datos/?tabla=${encodeURIComponent(ds.slug)}`,
      keywords: normalizeSpanish(`${ds.tabLabel} ${ds.title} descargar tabla`),
    });
  }

  const manifest = {
    updatedAt: maxDate,
    dateRange: summary.dateRange,
    datasets: datasetsCatalog,
  };

  const summarySize = writeJson('summary.json', summary);
  const mapPointsSize = writeJson('map-points.json', mapPointsPayload);
  const entitiesSize = writeJson('entities.json', entitiesPayload);
  const directorySize = writeJson('directory.json', directoryPayload);
  const searchSize = writeJson('search-index.json', { count: searchEntries.length, entries: searchEntries });
  const manifestSize = writeJson('manifest.json', manifest);

  const elapsedMs = Date.now() - startedAt;
  console.log(
    `[sync-data] OK in ${elapsedMs}ms | PAFs=${puntosRaw.length} (mappable=${mappableCount}) | Entidades=${entitiesList.length} (withPafs=${entitiesWithPafs}) | Tipos=${byType.length} | Search=${searchEntries.length}`,
  );
  console.log(
    `[sync-data] JSON sizes: summary=${summarySize}B map=${mapPointsSize}B entities=${entitiesSize}B directory=${directorySize}B search=${searchSize}B manifest=${manifestSize}B`,
  );
}

main();
