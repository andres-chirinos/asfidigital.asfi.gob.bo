export const GROUP_COLORS = {
  'Oficina Externa': '#1D4E6E',
  'Cajero Automático': '#B84A39',
  'Agencia Fija': '#C27D2C',
  'Oficina Central': '#3D6B5E',
  Sucursal: '#3A748A',
  'Ventanilla de Cobranza': '#6B5478',
  'Agencia Móvil': '#8C5A4B',
};

export const GROUP_CODE_COLORS = {
  OE: '#1D4E6E',
  CA: '#B84A39',
  AF: '#C27D2C',
  OC: '#3D6B5E',
  SU: '#3A748A',
  VC: '#6B5478',
  AM: '#8C5A4B',
};

export const CITY_PRESETS = [
  { label: 'La Paz', lat: -16.4957, lon: -68.1336 },
  { label: 'Santa Cruz', lat: -17.7833, lon: -63.1821 },
  { label: 'Cochabamba', lat: -17.3935, lon: -66.157 },
  { label: 'Sucre', lat: -19.0478, lon: -65.2596 },
  { label: 'El Alto', lat: -16.5048, lon: -68.1636 },
];

export const BOLIVIA_BBOX = {
  minLat: -23.0,
  maxLat: -9.5,
  minLon: -70.0,
  maxLon: -57.0,
};

export function normalizeSpanish(value) {
  return String(value ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .trim();
}

export function formatBytes(bytes) {
  const n = Number(bytes);
  if (!Number.isFinite(n) || n <= 0) return '—';
  if (n < 1024) return `${Math.round(n)} B`;
  if (n < 1024 * 1024) {
    return `${(n / 1024).toLocaleString('es-BO', { maximumFractionDigits: 1 })} KB`;
  }
  return `${(n / (1024 * 1024)).toLocaleString('es-BO', { minimumFractionDigits: 1, maximumFractionDigits: 2 })} MB`;
}

export function formatDistance(km) {
  const n = Number(km);
  if (!Number.isFinite(n) || n < 0) return '—';
  if (n < 1) {
    return `${Math.round(n * 1000).toLocaleString('es-BO')} m`;
  }
  return `${n.toLocaleString('es-BO', { minimumFractionDigits: 2, maximumFractionDigits: 2 })} km`;
}

export function formatEstadoPunto(estado) {
  if (estado === true || estado === 1 || String(estado).toLowerCase() === 'true') {
    return 'Activo';
  }
  return 'Inactivo';
}

export function formatEstadoEntidad(code) {
  const clean = String(code ?? '').trim().toUpperCase();
  if (clean === 'A' || clean === 'ACTIVA' || clean === 'ACTIVO') return 'Activa';
  return clean || 'Vigente';
}

export function formatTelefono(phone) {
  const clean = String(phone ?? '').trim();
  if (!clean || /^0+$/.test(clean)) return 'No informado';
  return clean;
}

const DAY_ORDER = ['LU', 'MA', 'MI', 'JU', 'VI', 'SA', 'DO'];
const DAY_LABELS = {
  LU: 'Lun',
  MA: 'Mar',
  MI: 'Mié',
  JU: 'Jue',
  VI: 'Vie',
  SA: 'Sáb',
  DO: 'Dom',
};

function cleanScheduleSlot(rawBody) {
  const trimmed = String(rawBody ?? '').trim();
  if (!trimmed) return '';
  if (/^-?\s*24\s*HORAS$/i.test(trimmed)) return '24 horas';
  return trimmed
    .split(/\s*;\s*/)
    .map((part) => part.trim().replace(/(\d{2}:\d{2})\s*-\s*(\d{2}:\d{2})/g, '$1–$2'))
    .filter(Boolean)
    .join(' y ');
}

/**
 * Convert an ASFI JSON schedule string or array into concise citizen-friendly Spanish.
 */
export function formatHorarios(raw) {
  let items = [];
  if (Array.isArray(raw)) {
    items = raw;
  } else if (typeof raw === 'string') {
    const s = raw.trim();
    if (!s || s === '[]') return 'Horario no registrado';
    if (!s.startsWith('[')) return s;
    try {
      const parsed = JSON.parse(s);
      items = Array.isArray(parsed) ? parsed : [];
    } catch {
      return 'Horario no registrado';
    }
  }
  if (!items.length) return 'Horario no registrado';

  const parsedDays = [];
  for (const item of items) {
    const match = String(item ?? '')
      .trim()
      .match(/^(LU|MA|MI|JU|VI|SA|DO)-(.*)$/i);
    if (!match) continue;
    const code = match[1].toUpperCase();
    const idx = DAY_ORDER.indexOf(code);
    const slot = cleanScheduleSlot(match[2]);
    if (idx >= 0 && slot) {
      parsedDays.push({ idx, code, slot });
    }
  }
  if (!parsedDays.length) return 'Horario no registrado';

  parsedDays.sort((a, b) => a.idx - b.idx);

  const groups = [];
  for (const entry of parsedDays) {
    const prev = groups[groups.length - 1];
    if (prev && prev.slot === entry.slot && entry.idx === prev.endIdx + 1) {
      prev.endIdx = entry.idx;
      prev.endCode = entry.code;
      prev.count += 1;
    } else {
      groups.push({
        startIdx: entry.idx,
        endIdx: entry.idx,
        startCode: entry.code,
        endCode: entry.code,
        count: 1,
        slot: entry.slot,
      });
    }
  }

  return groups
    .map((g) => {
      const start = DAY_LABELS[g.startCode] || g.startCode;
      const end = DAY_LABELS[g.endCode] || g.endCode;
      if (g.count === 1) return `${start}: ${g.slot}`;
      if (g.count === 2) return `${start} y ${end}: ${g.slot}`;
      return `${start}–${end}: ${g.slot}`;
    })
    .join(' · ');
}

export function haversineKm(lat1, lon1, lat2, lon2) {
  const R = 6371.0088;
  const toRad = Math.PI / 180;
  const dLat = (lat2 - lat1) * toRad;
  const dLon = (lon2 - lon1) * toRad;
  const a =
    Math.sin(dLat / 2) * Math.sin(dLat / 2) +
    Math.cos(lat1 * toRad) *
      Math.cos(lat2 * toRad) *
      Math.sin(dLon / 2) *
      Math.sin(dLon / 2);
  const clamped = Math.min(1, Math.max(0, a));
  return 2 * R * Math.atan2(Math.sqrt(clamped), Math.sqrt(1 - clamped));
}

export function parseDecimalCoord(raw) {
  const normalized = String(raw ?? '')
    .trim()
    .replace(/^\u2212/, '-')
    .replace(',', '.');
  if (!normalized || !/^[+-]?\d+(?:\.\d+)?$/.test(normalized)) return null;
  const num = Number(normalized);
  return Number.isFinite(num) ? (num === 0 ? 0 : num) : null;
}

export function isInsideBolivia(lat, lon) {
  return (
    lat >= BOLIVIA_BBOX.minLat &&
    lat <= BOLIVIA_BBOX.maxLat &&
    lon >= BOLIVIA_BBOX.minLon &&
    lon <= BOLIVIA_BBOX.maxLon
  );
}
