"""Auditable reconciliation and transformation pipeline for ASFI Digital Bolivia."""

from __future__ import annotations

import ast
import csv
import json
import math
import re
from collections import defaultdict
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq

from asfidigital.extract import sha256_file, verify_raw_manifest

BOLIVIA_LAT_MIN = -23.0
BOLIVIA_LAT_MAX = -9.5
BOLIVIA_LON_MIN = -70.0
BOLIVIA_LON_MAX = -57.0

BOLIVIA_BBOX: dict[str, float] = {
    "lat_min": BOLIVIA_LAT_MIN,
    "lat_max": BOLIVIA_LAT_MAX,
    "lon_min": BOLIVIA_LON_MIN,
    "lon_max": BOLIVIA_LON_MAX,
}

DEPARTMENT_NORMALIZATION: dict[str, str] = {
    "Potosi": "Potosí",
}

TIPO_ENTIDAD_CODE_RE = re.compile(r"^T(\d{3})$")
EXPECTED_TIPO_ENTIDAD_KEYS = frozenset(
    {"bvigente", "codTipo", "estadoRegistro", "nombre"}
)

DEDUPLICATION_RULE = (
    "codigoEntidad == cod_entidad AND cgrupo == tipos[ctipoSucursal.strip()].cgrupo"
)

TIPOS_SCHEMA = pa.schema(
    [
        pa.field("cgrupo", pa.string(), nullable=False),
        pa.field("desGrupo", pa.string(), nullable=False),
        pa.field("ccodigo", pa.string(), nullable=False),
        pa.field("tnombre", pa.string(), nullable=False),
        pa.field("tdescripcion", pa.string(), nullable=False),
    ]
)

ENTIDADES_SCHEMA = pa.schema(
    [
        pa.field("codEntidad", pa.int64(), nullable=False),
        pa.field("codEnvio", pa.string(), nullable=False),
        pa.field("razonSocial", pa.string(), nullable=False),
        pa.field("sigla", pa.string(), nullable=False),
        pa.field("estadoRegistro", pa.string(), nullable=False),
        pa.field("tipo_entidad_codigo", pa.string(), nullable=False),
        pa.field("centidad_tipo", pa.int64(), nullable=False),
        pa.field("tipo_entidad_nombre", pa.string(), nullable=False),
        pa.field("tipo_entidad_estado", pa.string(), nullable=False),
        pa.field("tipo_entidad_vigente", pa.bool_(), nullable=False),
    ]
)

PUNTOS_SCHEMA = pa.schema(
    [
        pa.field("codigoPAF", pa.int64(), nullable=False),
        pa.field("numeroSucursal", pa.int64(), nullable=False),
        pa.field("codigoEntidad", pa.int64(), nullable=False),
        pa.field("entidad", pa.string(), nullable=False),
        pa.field("tentidadSigla", pa.string(), nullable=False),
        pa.field("centidadTipo", pa.int64(), nullable=False),
        pa.field("tipoPAF", pa.string(), nullable=False),
        pa.field("cgrupo", pa.string(), nullable=False),
        pa.field("desGrupo", pa.string(), nullable=False),
        pa.field("ctipoSucursal", pa.string(), nullable=False),
        pa.field("tdescripcion", pa.string(), nullable=False),
        pa.field("cod_departamento", pa.string(), nullable=False),
        pa.field("departamento", pa.string(), nullable=False),
        pa.field("departamento_raw", pa.string(), nullable=False),
        pa.field("fechaModificacion", pa.timestamp("ms", tz="UTC"), nullable=False),
        pa.field("estado", pa.bool_(), nullable=False),
        pa.field("latitud", pa.float64(), nullable=False),
        pa.field("longitud", pa.float64(), nullable=False),
        pa.field("latitud_raw", pa.float64(), nullable=False),
        pa.field("longitud_raw", pa.float64(), nullable=False),
        pa.field("coordenada_reparada", pa.bool_(), nullable=False),
        pa.field("coordenada_fuera_bolivia", pa.bool_(), nullable=False),
        pa.field("html_direccion", pa.string(), nullable=False),
        pa.field("html_telefono", pa.string(), nullable=True),
        pa.field("html_horarios_json", pa.string(), nullable=False),
        pa.field("slug_paf", pa.string(), nullable=False),
    ]
)


@dataclass(frozen=True)
class TransformResult:
    """Summary returned by run_transform."""

    processed_dir: Path
    report_path: Path
    report: dict[str, Any]


def is_within_bolivia(lat: float, lon: float) -> bool:
    """Return True iff (lat, lon) lies inside the inclusive Bolivia bounding box."""
    return (
        BOLIVIA_LAT_MIN <= lat <= BOLIVIA_LAT_MAX
        and BOLIVIA_LON_MIN <= lon <= BOLIVIA_LON_MAX
    )


def _normalize_lf(value: str) -> str:
    """Normalize embedded CRLF and standalone CR line endings to LF."""
    return value.replace("\r\n", "\n").replace("\r", "\n")


def reconcile_coordinates(
    lat_raw: float,
    lon_raw: float,
) -> tuple[float, float, bool, bool]:
    """Reconcile a coordinate pair against the Bolivia bounding box.

    Returns (lat, lon, coordenada_reparada, coordenada_fuera_bolivia).
    """
    if not (math.isfinite(lat_raw) and math.isfinite(lon_raw)):
        raise ValueError(
            f"Coordinates must be finite numbers (got lat={lat_raw!r}, lon={lon_raw!r})."
        )

    if is_within_bolivia(lat_raw, lon_raw):
        return (lat_raw, lon_raw, False, False)

    neg_lat = -lat_raw
    neg_lon = -lon_raw
    if is_within_bolivia(neg_lat, neg_lon):
        return (neg_lat, neg_lon, True, False)

    return (lat_raw, lon_raw, False, True)


def parse_tipo_entidad(raw_value: str) -> dict[str, Any]:
    """Parse ASFI entidades_mercado.tipoEntidad Python dict literal into typed fields."""
    parsed = ast.literal_eval(raw_value)
    if not isinstance(parsed, dict):
        raise ValueError(f"Expected dict in tipoEntidad, got {type(parsed).__name__}")
    keys = set(parsed.keys())
    if keys != EXPECTED_TIPO_ENTIDAD_KEYS:
        raise ValueError(
            f"Unexpected tipoEntidad keys {sorted(keys)}; expected {sorted(EXPECTED_TIPO_ENTIDAD_KEYS)}"
        )
    if not isinstance(parsed["codTipo"], str):
        raise ValueError(
            f"Expected str for tipoEntidad['codTipo'], got {type(parsed['codTipo']).__name__}"
        )
    cod_tipo = _normalize_lf(parsed["codTipo"]).strip()
    match = TIPO_ENTIDAD_CODE_RE.match(cod_tipo)
    if not match:
        raise ValueError(f"Invalid tipoEntidad codTipo: {cod_tipo!r}")
    if not isinstance(parsed["nombre"], str):
        raise ValueError(
            f"Expected str for tipoEntidad['nombre'], got {type(parsed['nombre']).__name__}"
        )
    if not isinstance(parsed["estadoRegistro"], str):
        raise ValueError(
            f"Expected str for tipoEntidad['estadoRegistro'], got {type(parsed['estadoRegistro']).__name__}"
        )
    if not isinstance(parsed["bvigente"], bool):
        raise ValueError(
            f"Expected bool for tipoEntidad['bvigente'], got {type(parsed['bvigente']).__name__}"
        )
    return {
        "tipo_entidad_codigo": cod_tipo,
        "centidad_tipo": int(match.group(1)),
        "tipo_entidad_nombre": _normalize_lf(parsed["nombre"]),
        "tipo_entidad_estado": _normalize_lf(parsed["estadoRegistro"]).strip(),
        "tipo_entidad_vigente": bool(parsed["bvigente"]),
    }


def _parse_bool(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    cleaned = str(value).strip().lower()
    if cleaned == "true":
        return True
    if cleaned == "false":
        return False
    raise ValueError(f"Cannot parse boolean value: {value!r}")


def _parse_utc_timestamp(value: str) -> datetime:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Timestamp string must not be empty.")
    if cleaned.endswith(("Z", "z")):
        dt = datetime.fromisoformat(cleaned[:-1] + "+00:00")
    else:
        try:
            dt = datetime.strptime(cleaned, "%Y-%m-%dT%H:%M:%S.%f%z")
        except ValueError:
            dt = datetime.fromisoformat(cleaned)
    if dt.tzinfo is None:
        raise ValueError(
            f"Timestamp must include an explicit timezone offset: {value!r}"
        )
    return dt.astimezone(timezone.utc)


def _format_utc_rfc3339(dt: datetime) -> str:
    utc_dt = dt.astimezone(timezone.utc)
    ms = utc_dt.microsecond // 1000
    if ms == 0:
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms:03d}Z"


def _resolve_query_cod_entidad(row: Mapping[str, Any]) -> int:
    """Resolve query-time entity code across legacy and new extractor schemas."""
    for key in ("cod_entidad", "query_cod_entidad"):
        val = row.get(key)
        if val not in (None, ""):
            return int(val)
    return int(row["codigoEntidad"])


def _canonical_tiebreak_key(row: Mapping[str, Any]) -> tuple[Any, ...]:
    """Order-invariant tie-breaking key for synthetic duplicate ties."""
    raw_query_ent = (
        row.get("cod_entidad")
        if row.get("cod_entidad") not in (None, "")
        else row.get("query_cod_entidad", "")
    )
    return (
        int(row["codigoPAF"]),
        int(row["codigoEntidad"]),
        str(raw_query_ent),
        str(row.get("cgrupo", "")).strip(),
        str(row.get("ctipoSucursal", "")).strip(),
        str(row.get("fechaModificacion", "")),
        str(row.get("slug_paf", "")),
        json.dumps(dict(row), ensure_ascii=False, sort_keys=True, allow_nan=False),
    )


def deduplicate_paf_rows(
    rows: Sequence[Mapping[str, Any]],
    tipo_to_cgrupo: Mapping[str, str],
) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    """Deduplicate PAF rows by codigoPAF using the composite authoritative predicate.

    Predicate:
        codigoEntidad == cod_entidad AND cgrupo == tipos[ctipoSucursal.strip()].cgrupo

    Returns (kept_rows, dedup_audit_dict).
    """
    grouped: dict[int, list[tuple[int, dict[str, Any]]]] = defaultdict(list)
    for idx, row in enumerate(rows, start=1):
        paf_id = int(row["codigoPAF"])
        grouped[paf_id].append((idx, dict(row)))

    kept_rows: list[dict[str, Any]] = []
    dropped_details: list[dict[str, Any]] = []
    ties = 0
    remaining_mismatches = 0

    for paf_id in sorted(grouped):
        candidates = grouped[paf_id]
        if len(candidates) == 1:
            _, sole = candidates[0]
            ctipo = str(sole["ctipoSucursal"]).strip()
            if ctipo not in tipo_to_cgrupo:
                raise ValueError(
                    f"Unknown ctipoSucursal {ctipo!r} for codigoPAF={paf_id}"
                )
            expected_cgrupo = tipo_to_cgrupo[ctipo]
            codigo_entidad = int(sole["codigoEntidad"])
            cod_entidad = _resolve_query_cod_entidad(sole)
            cgrupo = str(sole["cgrupo"]).strip()
            if cod_entidad != codigo_entidad or cgrupo != expected_cgrupo:
                remaining_mismatches += 1
            kept_rows.append(sole)
            continue

        scored: list[tuple[int, int, int, tuple[Any, ...], int, dict[str, Any]]] = []
        for raw_idx, item in candidates:
            ctipo = str(item["ctipoSucursal"]).strip()
            if ctipo not in tipo_to_cgrupo:
                raise ValueError(
                    f"Unknown ctipoSucursal {ctipo!r} for codigoPAF={paf_id}"
                )
            expected_cgrupo = tipo_to_cgrupo[ctipo]
            codigo_entidad = int(item["codigoEntidad"])
            cod_entidad = _resolve_query_cod_entidad(item)
            cgrupo = str(item["cgrupo"]).strip()
            ent_ok = int(cod_entidad == codigo_entidad)
            grp_ok = int(cgrupo == expected_cgrupo)
            both_ok = int(ent_ok == 1 and grp_ok == 1)
            scored.append(
                (both_ok, ent_ok, grp_ok, _canonical_tiebreak_key(item), raw_idx, item)
            )

        best_score = max((s[0], s[1], s[2]) for s in scored)
        top_candidates = [s for s in scored if (s[0], s[1], s[2]) == best_score]
        if len(top_candidates) > 1:
            ties += len(top_candidates) - 1
        # Sort top candidates by order-invariant canonical key so winner is independent of input order.
        top_candidates.sort(key=lambda s: s[3])
        winner = top_candidates[0]
        _, _, _, _, kept_idx, kept_item = winner

        ctipo_kept = str(kept_item["ctipoSucursal"]).strip()
        if ctipo_kept not in tipo_to_cgrupo:
            raise ValueError(
                f"Unknown ctipoSucursal {ctipo_kept!r} for codigoPAF={paf_id}"
            )
        expected_cgrupo = tipo_to_cgrupo[ctipo_kept]
        codigo_entidad = int(kept_item["codigoEntidad"])
        kept_cod_entidad = _resolve_query_cod_entidad(kept_item)
        kept_cgrupo = str(kept_item["cgrupo"]).strip()

        if kept_cod_entidad != codigo_entidad or kept_cgrupo != expected_cgrupo:
            remaining_mismatches += 1

        kept_rows.append(kept_item)

        for _, _, _, _, drop_idx, drop_item in scored:
            if drop_idx == kept_idx:
                continue
            drop_cod_entidad = _resolve_query_cod_entidad(drop_item)
            drop_cgrupo = str(drop_item["cgrupo"]).strip()

            all_keys = sorted(set(kept_item.keys()) | set(drop_item.keys()))
            differing_cols = [
                k for k in all_keys if str(kept_item.get(k)) != str(drop_item.get(k))
            ]

            reasons: list[str] = []
            if drop_cod_entidad != codigo_entidad:
                reasons.append(
                    f"cod_entidad ({drop_cod_entidad}) != codigoEntidad ({codigo_entidad})"
                )
            if drop_cgrupo != expected_cgrupo:
                reasons.append(
                    f"cgrupo ({drop_cgrupo}) != expected_cgrupo ({expected_cgrupo})"
                )
            if not reasons:
                reasons.append("deterministic tie-break on identical predicate score")

            dropped_details.append(
                {
                    "codigoPAF": paf_id,
                    "codigoEntidad": codigo_entidad,
                    "ctipoSucursal": ctipo_kept,
                    "expected_cgrupo": expected_cgrupo,
                    "differing_columns": differing_cols,
                    "reason": "; ".join(reasons),
                    "kept": {
                        "raw_row_index": kept_idx,
                        "cod_entidad": kept_cod_entidad,
                        "cgrupo": kept_cgrupo,
                    },
                    "dropped": {
                        "raw_row_index": drop_idx,
                        "cod_entidad": drop_cod_entidad,
                        "cgrupo": drop_cgrupo,
                    },
                }
            )

    dropped_details.sort(
        key=lambda d: (
            d["codigoPAF"],
            d["dropped"]["cod_entidad"],
            d["dropped"]["cgrupo"],
            d["dropped"]["raw_row_index"],
        )
    )

    audit = {
        "rule": DEDUPLICATION_RULE,
        "raw_rows": len(rows),
        "kept_rows": len(kept_rows),
        "dropped_rows": len(dropped_details),
        "ties": ties,
        "remaining_mismatches": remaining_mismatches,
        "dropped_details": dropped_details,
    }
    return kept_rows, audit


def _format_csv_cell(value: Any, field_type: pa.DataType) -> str:
    if value is None:
        return ""
    if pa.types.is_boolean(field_type):
        return "true" if value else "false"
    if pa.types.is_timestamp(field_type):
        return _format_utc_rfc3339(value)
    if pa.types.is_floating(field_type):
        return repr(float(value))
    return str(value)


def _write_csv_and_parquet(
    rows: Sequence[Mapping[str, Any]],
    schema: pa.Schema,
    csv_path: Path,
    parquet_path: Path,
) -> None:
    field_names = schema.names
    csv_path.parent.mkdir(parents=True, exist_ok=True)
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh, quoting=csv.QUOTE_MINIMAL, lineterminator="\n")
        writer.writerow(field_names)
        for row in rows:
            writer.writerow(
                [
                    _format_csv_cell(row[field.name], field.type)
                    for field in schema
                ]
            )

    columns = {
        field.name: pa.array([row[field.name] for row in rows], type=field.type)
        for field in schema
    }
    table = pa.table(columns, schema=schema)
    pq.write_table(
        table,
        parquet_path,
        compression="zstd",
        compression_level=3,
        use_dictionary=True,
        write_statistics=True,
        version="2.6",
        store_schema=True,
    )


def _check_csv_hygiene(csv_path: Path) -> bool:
    raw = csv_path.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        return False
    if b"\r" in raw:
        return False
    raw.decode("utf-8")
    return True


def _verify_csv_parquet_parity(
    csv_path: Path,
    parquet_path: Path,
    schema: pa.Schema,
) -> bool:
    table = pq.read_table(parquet_path)
    if table.schema.names != schema.names:
        return False

    pq_rows = table.to_pylist()
    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if reader.fieldnames != schema.names:
            return False
        csv_rows = list(reader)

    if len(csv_rows) != len(pq_rows):
        return False

    for csv_row, pq_row in zip(csv_rows, pq_rows, strict=True):
        for field in schema:
            name = field.name
            csv_val = csv_row[name]
            pq_val = pq_row[name]

            if pq_val is None:
                if csv_val != "":
                    return False
                continue

            if pa.types.is_integer(field.type):
                if int(csv_val) != int(pq_val):
                    return False
            elif pa.types.is_floating(field.type):
                if not math.isclose(
                    float(csv_val), float(pq_val), rel_tol=0.0, abs_tol=1e-12
                ):
                    return False
            elif pa.types.is_boolean(field.type):
                if _parse_bool(csv_val) != bool(pq_val):
                    return False
            elif pa.types.is_timestamp(field.type):
                if _format_utc_rfc3339(_parse_utc_timestamp(csv_val)) != _format_utc_rfc3339(
                    pq_val
                ):
                    return False
            else:
                if csv_val != str(pq_val):
                    return False

    return True


def _build_geojson(puntos_rows: Sequence[Mapping[str, Any]]) -> dict[str, Any]:
    features: list[dict[str, Any]] = []
    for row in puntos_rows:
        if row["coordenada_fuera_bolivia"]:
            continue
        horarios = json.loads(row["html_horarios_json"])
        features.append(
            {
                "type": "Feature",
                "geometry": {
                    "type": "Point",
                    "coordinates": [row["longitud"], row["latitud"]],
                },
                "properties": {
                    "codigoPAF": row["codigoPAF"],
                    "numeroSucursal": row["numeroSucursal"],
                    "codigoEntidad": row["codigoEntidad"],
                    "entidad": row["entidad"],
                    "tentidadSigla": row["tentidadSigla"],
                    "centidadTipo": row["centidadTipo"],
                    "tipoPAF": row["tipoPAF"],
                    "cgrupo": row["cgrupo"],
                    "desGrupo": row["desGrupo"],
                    "ctipoSucursal": row["ctipoSucursal"],
                    "tdescripcion": row["tdescripcion"],
                    "cod_departamento": row["cod_departamento"],
                    "departamento": row["departamento"],
                    "fechaModificacion": _format_utc_rfc3339(row["fechaModificacion"]),
                    "estado": row["estado"],
                    "html_direccion": row["html_direccion"],
                    "html_telefono": row["html_telefono"],
                    "horarios": horarios,
                    "slug_paf": row["slug_paf"],
                    "coordenada_reparada": row["coordenada_reparada"],
                },
            }
        )
    return {
        "type": "FeatureCollection",
        "features": features,
    }


def run_transform(
    raw_dir: Path = Path("data/raw"),
    processed_dir: Path = Path("data/processed"),
    *,
    verify_raw: bool = True,
) -> TransformResult:
    """Reconcile raw ASFI snapshots into processed CSV, Parquet, GeoJSON, and audit report."""
    if verify_raw:
        errors = verify_raw_manifest(raw_dir)
        if errors:
            raise ValueError(
                "Raw manifest verification failed:\n" + "\n".join(f"  - {e}" for e in errors)
            )

    entidades_raw_path = raw_dir / "entidades_mercado.csv"
    tipos_raw_path = raw_dir / "puntosAtencion_tipos.csv"
    puntos_raw_path = raw_dir / "puntosAtencion_busqueda_completo.csv"

    # 1. Transform tipos_punto_atencion (31 rows, sorted by (cgrupo, ccodigo))
    with tipos_raw_path.open("r", encoding="utf-8", newline="") as fh:
        raw_tipos = list(csv.DictReader(fh))

    seen_tipo_codes: set[str] = set()
    tipos_rows: list[dict[str, Any]] = []
    for row in raw_tipos:
        ccodigo = _normalize_lf(row["ccodigo"]).strip()
        if not ccodigo:
            raise ValueError("Empty ccodigo in puntosAtencion_tipos.csv")
        if ccodigo in seen_tipo_codes:
            raise ValueError(
                f"Duplicate ccodigo in puntosAtencion_tipos.csv: {ccodigo!r}"
            )
        seen_tipo_codes.add(ccodigo)
        tipos_rows.append(
            {
                "cgrupo": _normalize_lf(row["cgrupo"]).strip(),
                "desGrupo": _normalize_lf(row["desGrupo"]).strip(),
                "ccodigo": ccodigo,
                "tnombre": _normalize_lf(row["tnombre"]).strip(),
                "tdescripcion": _normalize_lf(row["tdescripcion"]).strip(),
            }
        )
    tipos_rows.sort(key=lambda r: (r["cgrupo"], r["ccodigo"]))
    tipo_to_cgrupo = {r["ccodigo"]: r["cgrupo"] for r in tipos_rows}

    # 2. Transform entidades_mercado (344 rows, sorted by codEntidad)
    with entidades_raw_path.open("r", encoding="utf-8", newline="") as fh:
        raw_entidades = list(csv.DictReader(fh))

    entidades_sigla_trimmed = 0
    tipo_entidad_parse_errors = 0
    seen_entidad_ids: set[int] = set()
    entidades_rows: list[dict[str, Any]] = []
    for row in raw_entidades:
        cod_entidad_id = int(row["codEntidad"])
        if cod_entidad_id in seen_entidad_ids:
            raise ValueError(
                f"Duplicate codEntidad in entidades_mercado.csv: {cod_entidad_id}"
            )
        seen_entidad_ids.add(cod_entidad_id)

        raw_sigla = row["sigla"]
        clean_sigla = _normalize_lf(raw_sigla).strip()
        if clean_sigla != raw_sigla:
            entidades_sigla_trimmed += 1

        try:
            parsed_tipo = parse_tipo_entidad(row["tipoEntidad"])
        except Exception as exc:
            tipo_entidad_parse_errors += 1
            raise ValueError(
                f"Failed to parse tipoEntidad for codEntidad={row['codEntidad']}: {exc}"
            ) from exc

        entidades_rows.append(
            {
                "codEntidad": cod_entidad_id,
                "codEnvio": _normalize_lf(row["codEnvio"]).strip(),
                "razonSocial": _normalize_lf(row["razonSocial"]),
                "sigla": clean_sigla,
                "estadoRegistro": _normalize_lf(row["estadoRegistro"]).strip(),
                **parsed_tipo,
            }
        )
    entidades_rows.sort(key=lambda r: r["codEntidad"])

    # 3. Transform puntos_atencion (11,828 -> 11,814 rows, sorted by codigoPAF)
    embedded_crlf_eliminated = puntos_raw_path.read_bytes().count(b"\r\n")
    with puntos_raw_path.open("r", encoding="utf-8", newline="") as fh:
        raw_puntos = list(csv.DictReader(fh))

    dedup_rows, dedup_audit = deduplicate_paf_rows(raw_puntos, tipo_to_cgrupo)

    ctipo_trimmed_rows = 0
    tentidad_sigla_trimmed_rows = 0
    departamento_accent_repaired_rows = 0
    html_telefono_null_rows = 0

    repaired_details: list[dict[str, Any]] = []
    quarantined_details: list[dict[str, Any]] = []
    valid_native_rows = 0

    puntos_rows: list[dict[str, Any]] = []
    min_dt: datetime | None = None
    max_dt: datetime | None = None

    for row in dedup_rows:
        raw_ctipo = row["ctipoSucursal"]
        clean_ctipo = _normalize_lf(raw_ctipo).strip()
        if clean_ctipo != raw_ctipo:
            ctipo_trimmed_rows += 1

        raw_sigla = row["tentidadSigla"]
        clean_sigla = _normalize_lf(raw_sigla).strip()
        if clean_sigla != raw_sigla:
            tentidad_sigla_trimmed_rows += 1

        dept_raw = _normalize_lf(row["departamento"])
        dept_clean = DEPARTMENT_NORMALIZATION.get(dept_raw, dept_raw)
        if dept_clean != dept_raw:
            departamento_accent_repaired_rows += 1

        fecha_dt = _parse_utc_timestamp(row["fechaModificacion"])
        if min_dt is None or fecha_dt < min_dt:
            min_dt = fecha_dt
        if max_dt is None or fecha_dt > max_dt:
            max_dt = fecha_dt

        paf_id = int(row["codigoPAF"])
        cod_entidad = int(row["codigoEntidad"])
        cod_dept = _normalize_lf(
            str(row.get("cod_departamento") or row.get("query_cod_departamento") or "")
        ).strip()
        if not cod_dept:
            raise ValueError(f"Missing cod_departamento for codigoPAF={paf_id}")

        lat_raw = float(row["latitud"])
        lon_raw = float(row["longitud"])
        if not (math.isfinite(lat_raw) and math.isfinite(lon_raw)):
            raise ValueError(
                f"Non-finite coordinates for codigoPAF={paf_id}: "
                f"lat={lat_raw!r}, lon={lon_raw!r}"
            )
        lat, lon, repaired, outside_bolivia = reconcile_coordinates(lat_raw, lon_raw)

        html_direccion = _normalize_lf(row["html_direccion"])

        if repaired:
            repaired_details.append(
                {
                    "codigoPAF": paf_id,
                    "codigoEntidad": cod_entidad,
                    "cod_departamento": cod_dept,
                    "departamento": dept_clean,
                    "latitud_raw": lat_raw,
                    "longitud_raw": lon_raw,
                    "latitud": lat,
                    "longitud": lon,
                }
            )
        elif outside_bolivia:
            quarantined_details.append(
                {
                    "codigoPAF": paf_id,
                    "codigoEntidad": cod_entidad,
                    "cod_departamento": cod_dept,
                    "departamento": dept_clean,
                    "latitud_raw": lat_raw,
                    "longitud_raw": lon_raw,
                    "html_direccion": html_direccion,
                }
            )
        else:
            valid_native_rows += 1

        raw_phone = _normalize_lf(row.get("html_telefono", "")).strip()
        phone_val = raw_phone if raw_phone != "" else None
        if phone_val is None:
            html_telefono_null_rows += 1

        horarios_list = json.loads(row["html_horarios_json"])
        if not isinstance(horarios_list, list) or not all(
            isinstance(x, str) for x in horarios_list
        ):
            raise ValueError(
                f"Invalid html_horarios_json for codigoPAF={paf_id}: {row['html_horarios_json']!r}"
            )
        horarios_list = [_normalize_lf(x) for x in horarios_list]
        compact_horarios = json.dumps(
            horarios_list,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )

        puntos_rows.append(
            {
                "codigoPAF": paf_id,
                "numeroSucursal": int(row["numeroSucursal"]),
                "codigoEntidad": cod_entidad,
                "entidad": _normalize_lf(row["entidad"]),
                "tentidadSigla": clean_sigla,
                "centidadTipo": int(row["centidadTipo"]),
                "tipoPAF": _normalize_lf(row["tipoPAF"]).strip(),
                "cgrupo": _normalize_lf(row["cgrupo"]).strip(),
                "desGrupo": _normalize_lf(row["desGrupo"]).strip(),
                "ctipoSucursal": clean_ctipo,
                "tdescripcion": _normalize_lf(row["tdescripcion"]),
                "cod_departamento": cod_dept,
                "departamento": dept_clean,
                "departamento_raw": dept_raw,
                "fechaModificacion": fecha_dt,
                "estado": _parse_bool(row["estado"]),
                "latitud": lat,
                "longitud": lon,
                "latitud_raw": lat_raw,
                "longitud_raw": lon_raw,
                "coordenada_reparada": repaired,
                "coordenada_fuera_bolivia": outside_bolivia,
                "html_direccion": html_direccion,
                "html_telefono": phone_val,
                "html_horarios_json": compact_horarios,
                "slug_paf": _normalize_lf(row["slug_paf"]),
            }
        )

    puntos_rows.sort(key=lambda r: r["codigoPAF"])
    repaired_details.sort(key=lambda d: d["codigoPAF"])
    quarantined_details.sort(key=lambda d: d["codigoPAF"])

    # 4. Write all 7 data artifacts
    processed_dir.mkdir(parents=True, exist_ok=True)

    tipos_csv = processed_dir / "tipos_punto_atencion.csv"
    tipos_parquet = processed_dir / "tipos_punto_atencion.parquet"
    _write_csv_and_parquet(tipos_rows, TIPOS_SCHEMA, tipos_csv, tipos_parquet)

    entidades_csv = processed_dir / "entidades_mercado.csv"
    entidades_parquet = processed_dir / "entidades_mercado.parquet"
    _write_csv_and_parquet(
        entidades_rows, ENTIDADES_SCHEMA, entidades_csv, entidades_parquet
    )

    puntos_csv = processed_dir / "puntos_atencion.csv"
    puntos_parquet = processed_dir / "puntos_atencion.parquet"
    _write_csv_and_parquet(puntos_rows, PUNTOS_SCHEMA, puntos_csv, puntos_parquet)

    geojson_obj = _build_geojson(puntos_rows)
    puntos_geojson = processed_dir / "puntos_atencion.geojson"
    puntos_geojson.write_text(
        json.dumps(
            geojson_obj,
            ensure_ascii=False,
            separators=(",", ":"),
            allow_nan=False,
        )
        + "\n",
        encoding="utf-8",
        newline="\n",
    )

    # 5. Verify internal CSV <-> Parquet parity and UTF-8 no-BOM LF hygiene
    puntos_parity = _verify_csv_parquet_parity(puntos_csv, puntos_parquet, PUNTOS_SCHEMA)
    entidades_parity = _verify_csv_parquet_parity(
        entidades_csv, entidades_parquet, ENTIDADES_SCHEMA
    )
    tipos_parity = _verify_csv_parquet_parity(tipos_csv, tipos_parquet, TIPOS_SCHEMA)

    mappable_bolivia_rows = len(puntos_rows) - len(quarantined_details)
    geojson_matches = len(geojson_obj["features"]) == mappable_bolivia_rows
    all_csv_hygiene = all(
        _check_csv_hygiene(p) for p in (puntos_csv, entidades_csv, tipos_csv)
    )

    if not all(
        (puntos_parity, entidades_parity, tipos_parity, geojson_matches, all_csv_hygiene)
    ):
        raise RuntimeError(
            "Internal reconciliation verification failed: "
            f"puntos_parity={puntos_parity}, entidades_parity={entidades_parity}, "
            f"tipos_parity={tipos_parity}, geojson_matches={geojson_matches}, "
            f"all_csv_hygiene={all_csv_hygiene}"
        )

    # 6. Write 100%-deterministic reconciliation_report.json (zero wall-clock timestamps!)
    outputs_map = {
        "entidades_mercado.csv": (entidades_csv, len(entidades_rows)),
        "entidades_mercado.parquet": (entidades_parquet, len(entidades_rows)),
        "puntos_atencion.csv": (puntos_csv, len(puntos_rows)),
        "puntos_atencion.geojson": (puntos_geojson, len(geojson_obj["features"])),
        "puntos_atencion.parquet": (puntos_parquet, len(puntos_rows)),
        "tipos_punto_atencion.csv": (tipos_csv, len(tipos_rows)),
        "tipos_punto_atencion.parquet": (tipos_parquet, len(tipos_rows)),
    }

    report: dict[str, Any] = {
        "schema_version": "1.0",
        "bolivia_bbox": dict(BOLIVIA_BBOX),
        "temporal_coverage": {
            "min_fecha_modificacion": _format_utc_rfc3339(min_dt) if min_dt else None,
            "max_fecha_modificacion": _format_utc_rfc3339(max_dt) if max_dt else None,
        },
        "inputs": {
            "entidades_mercado": {
                "path": "data/raw/entidades_mercado.csv",
                "rows": len(raw_entidades),
                "byte_size": entidades_raw_path.stat().st_size,
                "sha256": sha256_file(entidades_raw_path),
            },
            "puntos_atencion_raw": {
                "path": "data/raw/puntosAtencion_busqueda_completo.csv",
                "rows": len(raw_puntos),
                "byte_size": puntos_raw_path.stat().st_size,
                "sha256": sha256_file(puntos_raw_path),
            },
            "tipos_punto_atencion": {
                "path": "data/raw/puntosAtencion_tipos.csv",
                "rows": len(raw_tipos),
                "byte_size": tipos_raw_path.stat().st_size,
                "sha256": sha256_file(tipos_raw_path),
            },
        },
        "outputs": {
            filename: {
                "path": f"data/processed/{filename}",
                "rows_or_features": count,
                "byte_size": out_path.stat().st_size,
                "sha256": sha256_file(out_path),
            }
            for filename, (out_path, count) in sorted(outputs_map.items())
        },
        "deduplication": dedup_audit,
        "coordinates": {
            "total_rows": len(puntos_rows),
            "valid_native_rows": valid_native_rows,
            "repaired_rows": len(repaired_details),
            "quarantined_rows": len(quarantined_details),
            "mappable_bolivia_rows": mappable_bolivia_rows,
            "repaired_details": repaired_details,
            "quarantined_details": quarantined_details,
        },
        "normalization": {
            "ctipo_sucursal_trimmed_rows": ctipo_trimmed_rows,
            "tentidad_sigla_trimmed_rows": tentidad_sigla_trimmed_rows,
            "entidades_sigla_trimmed_rows": entidades_sigla_trimmed,
            "departamento_accent_repaired_rows": departamento_accent_repaired_rows,
            "tipo_entidad_parsed_rows": len(entidades_rows),
            "tipo_entidad_parse_errors": tipo_entidad_parse_errors,
            "contenido_html_dropped": True,
            "embedded_crlf_eliminated": embedded_crlf_eliminated,
            "cod_entidad_redundant_dropped": True,
            "html_telefono_null_rows": html_telefono_null_rows,
        },
        "parity_checks": {
            "puntos_atencion_csv_parquet_match": puntos_parity,
            "entidades_mercado_csv_parquet_match": entidades_parity,
            "tipos_punto_atencion_csv_parquet_match": tipos_parity,
            "geojson_feature_count_matches_mappable": geojson_matches,
            "all_csv_bom_free_lf": all_csv_hygiene,
        },
    }

    report_path = processed_dir / "reconciliation_report.json"
    report_path.write_text(
        json.dumps(report, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )

    return TransformResult(
        processed_dir=processed_dir,
        report_path=report_path,
        report=report,
    )
