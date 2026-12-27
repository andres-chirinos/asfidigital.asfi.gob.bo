"""Deterministic ODKN v0.4 / OKF v0.3 knowledge package builder for ASFI Digital Bolivia."""

from __future__ import annotations

import csv
import hashlib
import io
import json
import shutil
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import yaml

from asfidigital.extract import sha256_file

DEFAULT_GENERATED_AT = "2026-04-04T00:00:00Z"
GENERATOR_ACTOR = "asfidigital-odkn/0.1.0"

BASE_URI = "https://www.andreschirinos.com/asfidigital.asfi.gob.bo/knowledge/"
REPO_URL = "https://github.com/andres-chirinos/asfidigital.asfi.gob.bo"
RAW_PROCESSED_BASE_URL = (
    "https://raw.githubusercontent.com/andres-chirinos/"
    "asfidigital.asfi.gob.bo/main/data/processed/"
)
ASFI_PORTAL_URL = "https://asfidigital.asfi.gob.bo/"
ASFI_API_BASE_URL = "https://asfidigitalapi.asfi.gob.bo/api"
INE_DPA_BASE_URI = "https://datos.bo/bundles/ine-dpa/"
INE_DPA_DEPARTAMENTOS_URI = "https://datos.bo/bundles/ine-dpa/departamentos"
BOLIVIA_SPATIAL_BBOX = [-69.64, -22.90, -57.45, -9.67]
VALID_FROM_DATE = "2011-10-13"
CROSSWALK_RULE_REF = "/rules/correspondencia_departamentos_asfi_ine_dpa.md"

PUBLISHER_ASFI = {
    "name": "Autoridad de Supervisión del Sistema Financiero (ASFI)",
    "ref": ASFI_PORTAL_URL,
}

# Live-verified Bolivian department catalog (ASFI 1..9 <-> INE-DPA 01..09 <-> Wikidata).
# Fixes the legacy mesh.yml bug where Chuquisaca duplicated Santa Cruz's QID (Q235106).
DEPARTAMENTOS_CATALOG: tuple[dict[str, str], ...] = (
    {
        "code": "1",
        "ine_code": "01",
        "label": "Chuquisaca",
        "sigla_ine": "CHQ",
        "iso_3166_2": "BO-H",
        "capital": "Sucre",
        "wikidata_qid": "Q235110",
        "wikidata_uri": "http://www.wikidata.org/entity/Q235110",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "QID verificado en Wikidata (Q235110); corrige duplicado histórico de mesh.yml.",
    },
    {
        "code": "2",
        "ine_code": "02",
        "label": "La Paz",
        "sigla_ine": "LPZ",
        "iso_3166_2": "BO-L",
        "capital": "La Paz",
        "wikidata_qid": "Q272784",
        "wikidata_uri": "http://www.wikidata.org/entity/Q272784",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "",
    },
    {
        "code": "3",
        "ine_code": "03",
        "label": "Cochabamba",
        "sigla_ine": "CBB",
        "iso_3166_2": "BO-C",
        "capital": "Cochabamba",
        "wikidata_qid": "Q233917",
        "wikidata_uri": "http://www.wikidata.org/entity/Q233917",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "",
    },
    {
        "code": "4",
        "ine_code": "04",
        "label": "Oruro",
        "sigla_ine": "ORU",
        "iso_3166_2": "BO-O",
        "capital": "Oruro",
        "wikidata_qid": "Q1061368",
        "wikidata_uri": "http://www.wikidata.org/entity/Q1061368",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "",
    },
    {
        "code": "5",
        "ine_code": "05",
        "label": "Potosí",
        "sigla_ine": "PTS",
        "iso_3166_2": "BO-P",
        "capital": "Potosí",
        "wikidata_qid": "Q238079",
        "wikidata_uri": "http://www.wikidata.org/entity/Q238079",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "En los datos crudos figura sin tilde (Potosi); normalizado preservando departamento_raw.",
    },
    {
        "code": "6",
        "ine_code": "06",
        "label": "Tarija",
        "sigla_ine": "TJA",
        "iso_3166_2": "BO-T",
        "capital": "Tarija",
        "wikidata_qid": "Q233933",
        "wikidata_uri": "http://www.wikidata.org/entity/Q233933",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "",
    },
    {
        "code": "7",
        "ine_code": "07",
        "label": "Santa Cruz",
        "sigla_ine": "SCZ",
        "iso_3166_2": "BO-S",
        "capital": "Santa Cruz de la Sierra",
        "wikidata_qid": "Q235106",
        "wikidata_uri": "http://www.wikidata.org/entity/Q235106",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "QID verificado en Wikidata (Q235106).",
    },
    {
        "code": "8",
        "ine_code": "08",
        "label": "Beni",
        "sigla_ine": "BEN",
        "iso_3166_2": "BO-B",
        "capital": "Trinidad",
        "wikidata_qid": "Q233169",
        "wikidata_uri": "http://www.wikidata.org/entity/Q233169",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "",
    },
    {
        "code": "9",
        "ine_code": "09",
        "label": "Pando",
        "sigla_ine": "PND",
        "iso_3166_2": "BO-N",
        "capital": "Cobija",
        "wikidata_qid": "Q235362",
        "wikidata_uri": "http://www.wikidata.org/entity/Q235362",
        "valid_from": VALID_FROM_DATE,
        "valid_to": "",
        "notes": "",
    },
)


@dataclass(frozen=True)
class OdknBuildResult:
    """Summary of a completed ODKN v0.4 / OKF v0.3 bundle build."""

    output_dir: Path
    generated_at: str
    concepts_written: int
    files_written: int
    total_bytes: int
    schema_index_result: dict[str, Any] | None
    profile_result: dict[str, Any] | None


@dataclass(frozen=True)
class BundleMetrics:
    """Dynamic dataset and reconciliation summary metrics derived strictly from input data."""

    snapshot_date: str
    min_fecha_modificacion: str
    max_fecha_modificacion: str
    # PAF counts
    paf_raw_count: int
    paf_count: int
    dedup_dropped: int
    dedup_duplicate_rows: int
    dedup_ties: int
    dedup_remaining_mismatches: int
    # Coordinate quality counts
    native_valid_count: int
    repaired_count: int
    quarantined_count: int
    mappable_count: int
    quarantined_ids: tuple[int, ...]
    # Entities & entity types
    ent_count: int
    ent_with_paf: int
    ent_without_paf: int
    tipo_ent_count: int
    tipo_ent_codes: tuple[str, ...]
    zero_paf_tipo_ent_codes: tuple[str, ...]
    # PAF groups & subtypes
    grupo_count: int
    grupo_codes: tuple[str, ...]
    tipo_paf_count: int
    tipo_paf_codes: tuple[str, ...]
    active_subtypes_count: int
    zero_subtypes_count: int
    zero_subtypes_codes: tuple[str, ...]
    # Departments & ATMs
    depto_count: int
    active_depto_count: int
    atm_count: int
    # Normalization counts
    ctipo_trimmed_count: int
    tentidad_sigla_trimmed_count: int
    entidades_sigla_trimmed_count: int
    potosi_norm_count: int
    missing_phone_count: int
    embedded_crlf_count: int
    # Vigente entity subset (for computation 2 with solo_vigentes=true)
    vigente_tipo_ent_count: int
    vigente_ent_count: int
    vigente_ent_with_paf: int
    vigente_ent_without_paf: int
    vigente_paf_count: int
    vigente_atm_count: int


def _fmt_int(value: int) -> str:
    """Format an integer with comma thousands separators for Markdown prose."""
    return f"{value:,}"


def _plural(count: int, singular: str, plural: str) -> str:
    """Return Spanish singular form for 1 and plural form otherwise."""
    return singular if count == 1 else plural


def _format_code_list(codes: tuple[str, ...]) -> str:
    """Format codes as backtick-quoted comma-separated list."""
    return ", ".join(f"`{code}`" for code in codes)


def _format_int_code_list(codes: tuple[int, ...]) -> str:
    """Format integer IDs as backtick-quoted comma-separated list (no thousands commas)."""
    return ", ".join(f"`{code}`" for code in codes)


def _format_code_list_paren(codes: tuple[str, ...]) -> str:
    """Format codes in backticks inside parentheses with leading space, or empty string if empty."""
    if not codes:
        return ""
    return f" ({_format_code_list(codes)})"


def _format_code_list_plain_paren(codes: tuple[str, ...]) -> str:
    """Format plain codes inside parentheses with leading space, or empty string if empty."""
    if not codes:
        return ""
    return f" ({', '.join(codes)})"


def _format_code_range_paren(codes: tuple[str, ...]) -> str:
    """Format a backtick code range in parentheses with leading space, or empty string if empty."""
    if not codes:
        return ""
    if len(codes) == 1:
        return f" (`{codes[0]}`)"
    return f" (`{codes[0]}` a `{codes[-1]}`)"


def _format_code_range_plain_paren(codes: tuple[str, ...]) -> str:
    """Format a plain code range in parentheses with leading space, or empty string if empty."""
    if not codes:
        return ""
    if len(codes) == 1:
        return f" ({codes[0]})"
    return f" ({codes[0]} a {codes[-1]})"


def _parse_rfc3339_utc(timestamp: str) -> datetime:
    """Validate and parse an RFC 3339 timestamp with explicit timezone offset."""
    if not isinstance(timestamp, str) or not timestamp.strip():
        raise ValueError("generated_at must be a non-empty RFC 3339 timestamp.")
    raw = timestamp.strip()
    if "T" not in raw:
        raise ValueError(f"generated_at must include time and timezone offset: {timestamp!r}")
    normalized = raw[:-1] + "+00:00" if raw.endswith(("Z", "z")) else raw
    try:
        parsed = datetime.fromisoformat(normalized)
    except ValueError as exc:
        raise ValueError(f"Invalid RFC 3339 timestamp: {timestamp!r}") from exc
    if parsed.tzinfo is None:
        raise ValueError(f"generated_at must include an explicit timezone offset: {timestamp!r}")
    return parsed.astimezone(timezone.utc)


def _format_utc_z(dt: datetime) -> str:
    """Format a timezone-aware datetime as canonical UTC RFC 3339 with Z suffix."""
    return dt.astimezone(timezone.utc).replace(microsecond=0).strftime("%Y-%m-%dT%H:%M:%SZ")


def _write_text_lf(path: Path, text: str) -> None:
    """Write UTF-8 (no BOM) text with strict LF endings and IPI/HTML-comment guard."""
    normalized = text.replace("\r\n", "\n").replace("\r", "\n")
    if "\ufeff" in normalized:
        raise ValueError(f"Refusing to write UTF-8 BOM into {path}")
    if "<!--" in normalized and path.suffix == ".md":
        raise ValueError(f"Refusing to write HTML comment into Markdown file {path}")
    if not normalized.endswith("\n"):
        normalized += "\n"
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="\n") as fh:
        fh.write(normalized)


def _write_json_lf(path: Path, payload: Any) -> None:
    """Write deterministic UTF-8 no-BOM LF JSON."""
    serialized = json.dumps(payload, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    _write_text_lf(path, serialized)


def _write_yaml_lf(path: Path, payload: Any) -> None:
    """Write deterministic UTF-8 no-BOM LF YAML without aliases."""
    serialized = yaml.safe_dump(
        payload,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=100,
    )
    _write_text_lf(path, serialized)


def _write_csv_lf(
    path: Path,
    fieldnames: list[str],
    rows: list[dict[str, str]],
) -> None:
    """Write UTF-8 no-BOM LF CSV with RFC 4180 quoting."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=fieldnames,
            lineterminator="\n",
            quoting=csv.QUOTE_MINIMAL,
        )
        writer.writeheader()
        for row in rows:
            writer.writerow({k: str(row.get(k, "")).replace("\r\n", " ").replace("\r", " ") for k in fieldnames})


def _render_md_with_frontmatter(frontmatter: dict[str, Any], body: str) -> str:
    """Render an OKF Markdown document with YAML frontmatter and LF body."""
    fm_yaml = yaml.safe_dump(
        frontmatter,
        sort_keys=False,
        allow_unicode=True,
        default_flow_style=False,
        width=100,
    ).rstrip("\n")
    return f"---\n{fm_yaml}\n---\n\n{body.strip()}\n"


def _file_meta(path: Path) -> tuple[str, int]:
    """Return (sha256_hex, byte_size) for an existing file."""
    return sha256_file(path), path.stat().st_size


def _read_and_validate_processed_csv(
    src: Path,
    *,
    required_columns: tuple[str, ...],
) -> tuple[bytes, list[dict[str, str]]]:
    """Read and validate a processed CSV (UTF-8, no BOM, LF only, required columns)."""
    if not src.is_file():
        raise FileNotFoundError(f"Required processed CSV not found: {src}")
    raw = src.read_bytes()
    if raw.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"Processed CSV contains UTF-8 BOM: {src}")
    if b"\r" in raw:
        raise ValueError(f"Processed CSV contains CR bytes: {src}")
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ValueError(f"Processed CSV is not valid UTF-8: {src}") from exc
    reader = csv.DictReader(io.StringIO(text))
    fieldnames = set(reader.fieldnames or [])
    missing = [col for col in required_columns if col not in fieldnames]
    if missing:
        raise ValueError(f"Processed CSV {src} is missing required columns: {', '.join(missing)}")
    return raw, list(reader)


def _write_verified_csv_bytes(raw: bytes, dst: Path) -> tuple[str, int]:
    """Write pre-validated UTF-8 no-BOM LF CSV bytes into the bundle."""
    dst.parent.mkdir(parents=True, exist_ok=True)
    dst.write_bytes(raw)
    return _file_meta(dst)


def _load_json_file(path: Path) -> dict[str, Any]:
    """Load a JSON object from disk."""
    if not path.is_file():
        raise FileNotFoundError(f"Required JSON file not found: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        raise ValueError(f"Malformed JSON in {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise ValueError(f"Expected JSON object in {path}")
    return data


def _require_dict(container: dict[str, Any], key: str, *, context: str) -> dict[str, Any]:
    val = container.get(key)
    if not isinstance(val, dict):
        raise ValueError(f"Invalid {context}: missing or non-object key '{key}'")
    return val


def _require_str(container: dict[str, Any], key: str, *, context: str) -> str:
    val = container.get(key)
    if not isinstance(val, str) or not val.strip():
        raise ValueError(f"Invalid {context}: missing or empty string key '{key}'")
    return val


def _require_int(container: dict[str, Any], key: str, *, context: str) -> int:
    val = container.get(key)
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"Invalid {context}: missing or non-integer key '{key}'")
    return val


def _validate_reconciliation_report(report: dict[str, Any], path: Path) -> None:
    """Strictly validate all required sections and keys of reconciliation_report.json."""
    ctx = f"reconciliation report ({path})"

    temporal = _require_dict(report, "temporal_coverage", context=ctx)
    _require_str(temporal, "min_fecha_modificacion", context=f"{ctx}.temporal_coverage")
    _require_str(temporal, "max_fecha_modificacion", context=f"{ctx}.temporal_coverage")

    outputs = _require_dict(report, "outputs", context=ctx)
    for out_key in (
        "puntos_atencion.csv",
        "puntos_atencion.parquet",
        "puntos_atencion.geojson",
        "entidades_mercado.csv",
        "entidades_mercado.parquet",
        "tipos_punto_atencion.csv",
        "tipos_punto_atencion.parquet",
    ):
        entry = _require_dict(outputs, out_key, context=f"{ctx}.outputs")
        _require_str(entry, "sha256", context=f"{ctx}.outputs['{out_key}']")
        _require_int(entry, "byte_size", context=f"{ctx}.outputs['{out_key}']")
        if out_key.endswith(".csv"):
            _require_int(entry, "rows_or_features", context=f"{ctx}.outputs['{out_key}']")

    dedup = _require_dict(report, "deduplication", context=ctx)
    for key in ("raw_rows", "kept_rows", "dropped_rows"):
        _require_int(dedup, key, context=f"{ctx}.deduplication")

    coords = _require_dict(report, "coordinates", context=ctx)
    for key in ("valid_native_rows", "repaired_rows", "quarantined_rows", "mappable_bolivia_rows"):
        _require_int(coords, key, context=f"{ctx}.coordinates")

    norms = _require_dict(report, "normalization", context=ctx)
    for key in (
        "ctipo_sucursal_trimmed_rows",
        "tentidad_sigla_trimmed_rows",
        "entidades_sigla_trimmed_rows",
        "departamento_accent_repaired_rows",
    ):
        _require_int(norms, key, context=f"{ctx}.normalization")


def _compute_bundle_metrics(
    *,
    report: dict[str, Any],
    raw_manifest: dict[str, Any],
    paf_rows: list[dict[str, str]],
    entidades_rows: list[dict[str, str]],
    tipos_rows: list[dict[str, str]],
) -> BundleMetrics:
    """Compute all dynamic counts and code inventories strictly from validated inputs."""
    temporal = report["temporal_coverage"]
    dedup = report["deduplication"]
    coords = report["coordinates"]
    norms = report["normalization"]

    snapshot_date = str(raw_manifest.get("snapshot_date") or "2026-04-04").strip()
    paf_raw_count = int(dedup["raw_rows"])
    paf_count = len(paf_rows)
    dedup_dropped = int(dedup["dropped_rows"])
    dropped_details = dedup.get("dropped_details")
    if isinstance(dropped_details, list) and dropped_details:
        distinct_dup_pafs = {item.get("codigoPAF") for item in dropped_details if isinstance(item, dict)}
        dedup_duplicate_rows = len(distinct_dup_pafs) + len(dropped_details)
    else:
        dedup_duplicate_rows = 2 * dedup_dropped if dedup_dropped > 0 else 0

    dedup_ties = int(dedup.get("ties", 0))
    dedup_remaining_mismatches = int(dedup.get("remaining_mismatches", 0))

    native_valid_count = int(coords["valid_native_rows"])
    repaired_count = int(coords["repaired_rows"])
    quarantined_count = int(coords["quarantined_rows"])
    mappable_count = int(coords["mappable_bolivia_rows"])

    quarantined_id_list: list[int] = []
    for row in paf_rows:
        if row["coordenada_fuera_bolivia"].strip().lower() == "true":
            try:
                quarantined_id_list.append(int(row["codigoPAF"]))
            except ValueError as exc:
                raise ValueError(f"Invalid integer codigoPAF in puntos_atencion.csv: {row['codigoPAF']!r}") from exc
    quarantined_ids = tuple(sorted(quarantined_id_list))

    # Entities and entity types
    paf_by_entidad: dict[str, list[dict[str, str]]] = {}
    for row in paf_rows:
        paf_by_entidad.setdefault(row["codigoEntidad"].strip(), []).append(row)

    ent_count = len(entidades_rows)
    ent_with_paf = sum(1 for row in entidades_rows if row["codEntidad"].strip() in paf_by_entidad)
    ent_without_paf = ent_count - ent_with_paf

    tipos_ent_order: dict[int, str] = {}
    paf_count_by_tipo_ent: dict[str, int] = {}
    for row in entidades_rows:
        try:
            cent = int(row["centidad_tipo"])
        except ValueError as exc:
            raise ValueError(
                f"Invalid integer centidad_tipo in entidades_mercado.csv: {row['centidad_tipo']!r}"
            ) from exc
        code = row["tipo_entidad_codigo"].strip()
        tipos_ent_order.setdefault(cent, code)
        paf_count_by_tipo_ent[code] = paf_count_by_tipo_ent.get(code, 0) + len(
            paf_by_entidad.get(row["codEntidad"].strip(), ())
        )

    tipo_ent_codes = tuple(tipos_ent_order[k] for k in sorted(tipos_ent_order))
    zero_paf_tipo_ent_codes = tuple(c for c in tipo_ent_codes if paf_count_by_tipo_ent.get(c, 0) == 0)

    # Vigente entity subset (matches computation 2 with solo_vigentes=true)
    vigente_ent_rows = [
        row for row in entidades_rows if row["tipo_entidad_vigente"].strip().lower() == "true"
    ]
    vigente_tipo_ent_count = len({row["tipo_entidad_codigo"].strip() for row in vigente_ent_rows})
    vigente_ent_count = len(vigente_ent_rows)
    vigente_ent_with_paf = sum(1 for row in vigente_ent_rows if row["codEntidad"].strip() in paf_by_entidad)
    vigente_ent_without_paf = vigente_ent_count - vigente_ent_with_paf
    vigente_paf_count = sum(
        len(paf_by_entidad.get(row["codEntidad"].strip(), ())) for row in vigente_ent_rows
    )
    vigente_atm_count = sum(
        sum(1 for p in paf_by_entidad.get(row["codEntidad"].strip(), ()) if p["cgrupo"].strip() == "CA")
        for row in vigente_ent_rows
    )

    # PAF groups and subtypes
    grupo_codes = tuple(sorted({row["cgrupo"].strip() for row in tipos_rows}))
    tipo_paf_codes = tuple(sorted({row["ccodigo"].strip() for row in tipos_rows}))
    active_subtype_set = {row["ctipoSucursal"].strip() for row in paf_rows}
    active_subtypes_count = sum(1 for code in tipo_paf_codes if code in active_subtype_set)
    zero_subtypes_codes = tuple(code for code in tipo_paf_codes if code not in active_subtype_set)

    # Departments & ATMs & normalization
    active_depto_count = len({row["cod_departamento"].strip() for row in paf_rows})
    atm_count = sum(1 for row in paf_rows if row["cgrupo"].strip() == "CA")
    missing_phone_count = sum(1 for row in paf_rows if not row["html_telefono"].strip())

    embedded_crlf_count = int(norms.get("embedded_crlf_eliminated", 0))

    return BundleMetrics(
        snapshot_date=snapshot_date,
        min_fecha_modificacion=str(temporal["min_fecha_modificacion"]),
        max_fecha_modificacion=str(temporal["max_fecha_modificacion"]),
        paf_raw_count=paf_raw_count,
        paf_count=paf_count,
        dedup_dropped=dedup_dropped,
        dedup_duplicate_rows=dedup_duplicate_rows,
        dedup_ties=dedup_ties,
        dedup_remaining_mismatches=dedup_remaining_mismatches,
        native_valid_count=native_valid_count,
        repaired_count=repaired_count,
        quarantined_count=quarantined_count,
        mappable_count=mappable_count,
        quarantined_ids=quarantined_ids,
        ent_count=ent_count,
        ent_with_paf=ent_with_paf,
        ent_without_paf=ent_without_paf,
        tipo_ent_count=len(tipo_ent_codes),
        tipo_ent_codes=tipo_ent_codes,
        zero_paf_tipo_ent_codes=zero_paf_tipo_ent_codes,
        grupo_count=len(grupo_codes),
        grupo_codes=grupo_codes,
        tipo_paf_count=len(tipo_paf_codes),
        tipo_paf_codes=tipo_paf_codes,
        active_subtypes_count=active_subtypes_count,
        zero_subtypes_count=len(zero_subtypes_codes),
        zero_subtypes_codes=zero_subtypes_codes,
        depto_count=len(DEPARTAMENTOS_CATALOG),
        active_depto_count=active_depto_count,
        atm_count=atm_count,
        ctipo_trimmed_count=int(norms["ctipo_sucursal_trimmed_rows"]),
        tentidad_sigla_trimmed_count=int(norms["tentidad_sigla_trimmed_rows"]),
        entidades_sigla_trimmed_count=int(norms["entidades_sigla_trimmed_rows"]),
        potosi_norm_count=int(norms["departamento_accent_repaired_rows"]),
        missing_phone_count=missing_phone_count,
        embedded_crlf_count=embedded_crlf_count,
        vigente_tipo_ent_count=vigente_tipo_ent_count,
        vigente_ent_count=vigente_ent_count,
        vigente_ent_with_paf=vigente_ent_with_paf,
        vigente_ent_without_paf=vigente_ent_without_paf,
        vigente_paf_count=vigente_paf_count,
        vigente_atm_count=vigente_atm_count,
    )


def _build_classification_csvs(
    entidades_rows: list[dict[str, str]],
    tipos_paf_src: list[dict[str, str]],
    out_dir: Path,
) -> dict[str, dict[str, Any]]:
    """Generate the 4 canonical classification CSV files from parsed processed rows & verified catalog."""
    cls_dir = out_dir / "classifications"
    cls_dir.mkdir(parents=True, exist_ok=True)

    # 1. departamentos_asfi.csv
    depto_path = cls_dir / "departamentos_asfi.csv"
    depto_fields = [
        "code",
        "label",
        "sigla_ine",
        "iso_3166_2",
        "ine_code",
        "capital",
        "wikidata_qid",
        "wikidata_uri",
        "valid_from",
        "valid_to",
        "notes",
    ]
    _write_csv_lf(depto_path, depto_fields, [dict(r) for r in DEPARTAMENTOS_CATALOG])

    # 2. tipos_entidad.csv (derived dynamically from entidades_mercado.csv)
    tipos_ent_map: dict[int, dict[str, str]] = {}
    for row in entidades_rows:
        cent = int(row["centidad_tipo"])
        if cent not in tipos_ent_map:
            tipos_ent_map[cent] = {
                "code": row["tipo_entidad_codigo"].strip(),
                "centidad_tipo": str(cent),
                "label": row["tipo_entidad_nombre"].strip(),
                "estado": row["tipo_entidad_estado"].strip(),
                "vigente": row["tipo_entidad_vigente"].strip().lower(),
                "valid_from": VALID_FROM_DATE,
                "valid_to": "",
                "notes": "",
            }
    tipos_ent_rows = [tipos_ent_map[k] for k in sorted(tipos_ent_map)]
    tipos_ent_path = cls_dir / "tipos_entidad.csv"
    _write_csv_lf(
        tipos_ent_path,
        ["code", "centidad_tipo", "label", "estado", "vigente", "valid_from", "valid_to", "notes"],
        tipos_ent_rows,
    )

    # 3. grupos_paf.csv and 4. tipos_paf.csv (derived dynamically from tipos_punto_atencion.csv)
    grupos_map: dict[str, dict[str, str]] = {}
    tipos_paf_rows: list[dict[str, str]] = []
    for row in tipos_paf_src:
        cgrupo = row["cgrupo"].strip()
        des_grupo = row["desGrupo"].strip()
        if cgrupo not in grupos_map:
            grupos_map[cgrupo] = {
                "code": cgrupo,
                "label": des_grupo,
                "valid_from": VALID_FROM_DATE,
                "valid_to": "",
                "notes": "",
            }
        tipos_paf_rows.append(
            {
                "code": row["ccodigo"].strip(),
                "parent_code": cgrupo,
                "label": row["tnombre"].strip(),
                "description": row["tdescripcion"].strip(),
                "valid_from": VALID_FROM_DATE,
                "valid_to": "",
            }
        )
    grupos_rows = [grupos_map[k] for k in sorted(grupos_map)]
    tipos_paf_rows.sort(key=lambda r: (r["parent_code"], r["code"]))

    grupos_path = cls_dir / "grupos_paf.csv"
    _write_csv_lf(grupos_path, ["code", "label", "valid_from", "valid_to", "notes"], grupos_rows)

    tipos_paf_path = cls_dir / "tipos_paf.csv"
    _write_csv_lf(
        tipos_paf_path,
        ["code", "parent_code", "label", "description", "valid_from", "valid_to"],
        tipos_paf_rows,
    )

    return {
        "departamentos_asfi": {"path": depto_path, "rows": len(DEPARTAMENTOS_CATALOG)},
        "tipos_entidad": {"path": tipos_ent_path, "rows": len(tipos_ent_rows)},
        "grupos_paf": {"path": grupos_path, "rows": len(grupos_rows)},
        "tipos_paf": {"path": tipos_paf_path, "rows": len(tipos_paf_rows)},
    }


def _build_crosswalk_csv(out_dir: Path) -> Path:
    """Generate crosswalks/departamentos_asfi_to_ine_dpa.csv."""
    cw_path = out_dir / "crosswalks" / "departamentos_asfi_to_ine_dpa.csv"
    rows = [
        {
            "source_code": item["code"],
            "target_code": item["ine_code"],
            "valid_from": VALID_FROM_DATE,
            "valid_to": "",
            "cardinality": "1:1",
            "rule_ref": CROSSWALK_RULE_REF,
        }
        for item in DEPARTAMENTOS_CATALOG
    ]
    _write_csv_lf(
        cw_path,
        ["source_code", "target_code", "valid_from", "valid_to", "cardinality", "rule_ref"],
        rows,
    )
    return cw_path


# ---------------------------------------------------------------------------
# Plane 0 Contract Definitions
# ---------------------------------------------------------------------------

def _puntos_fields_spec() -> list[dict[str, Any]]:
    return [
        {"name": "codigoPAF", "type": "integer", "physical": "BIGINT", "required": True, "description": "Identificador único del punto de atención financiera (PAF) en ASFI; clave primaria tras deduplicación compuesta."},
        {"name": "numeroSucursal", "type": "integer", "physical": "BIGINT", "required": True, "description": "Número correlativo de sucursal o punto asignado dentro de la entidad financiera."},
        {"name": "codigoEntidad", "type": "integer", "physical": "BIGINT", "required": True, "description": "Identificador oficial de la entidad financiera supervisada (clave foránea a entidades_mercado.codEntidad)."},
        {"name": "entidad", "type": "string", "physical": "VARCHAR", "required": True, "description": "Razón social de la entidad financiera titular del punto de atención."},
        {"name": "tentidadSigla", "type": "string", "physical": "VARCHAR", "required": True, "description": "Sigla de la entidad financiera con espacios extremos normalizados."},
        {"name": "centidadTipo", "type": "integer", "physical": "BIGINT", "required": True, "description": "Código numérico del tipo de entidad financiera (corresponde a entidades_mercado.centidad_tipo)."},
        {"name": "tipoPAF", "type": "string", "physical": "VARCHAR", "required": True, "enum": ["C", "S"], "description": "Categoría macro del PAF: C (cajero automático/autoservicio) o S (oficina/sucursal/corresponsal)."},
        {"name": "cgrupo", "type": "string", "physical": "VARCHAR", "required": True, "enum": ["AF", "AM", "CA", "OC", "OE", "SU", "VC"], "description": "Código del grupo funcional de PAF (clave foránea lógica a grupos_paf)."},
        {"name": "desGrupo", "type": "string", "physical": "VARCHAR", "required": True, "description": "Descripción oficial del grupo funcional del punto de atención."},
        {"name": "ctipoSucursal", "type": "string", "physical": "VARCHAR", "required": True, "description": "Código normalizado (sin espacios finales) del subtipo de PAF (clave foránea a tipos_punto_atencion.ccodigo)."},
        {"name": "tdescripcion", "type": "string", "physical": "VARCHAR", "required": True, "description": "Descripción oficial del subtipo de punto de atención financiera."},
        {"name": "cod_departamento", "type": "string", "physical": "VARCHAR", "required": True, "enum": ["1", "2", "3", "4", "5", "6", "7", "8", "9"], "description": "Código departamental ASFI (1 a 9) almacenado como cadena para cruces deterministas con crosswalk INE-DPA."},
        {"name": "departamento", "type": "string", "physical": "VARCHAR", "required": True, "description": "Nombre oficial normalizado del departamento de Bolivia (con acento en Potosí)."},
        {"name": "departamento_raw", "type": "string", "physical": "VARCHAR", "required": True, "description": "Nombre departamental original reportado por la API de ASFI antes de normalización ortográfica."},
        {"name": "fechaModificacion", "type": "datetime", "format": "%Y-%m-%dT%H:%M:%SZ", "odcs_format": "date-time", "physical": "TIMESTAMP", "required": True, "description": "Marca temporal UTC RFC 3339 de última modificación registrada por ASFI para el PAF."},
        {"name": "estado", "type": "boolean", "physical": "BOOLEAN", "required": True, "description": "Indicador booleano de vigencia activa del punto de atención en el registro ASFI."},
        {"name": "latitud", "type": "number", "physical": "DOUBLE", "required": True, "description": "Latitud WGS84 reconciliada del punto de atención (signo reparado cuando corresponde)."},
        {"name": "longitud", "type": "number", "physical": "DOUBLE", "required": True, "description": "Longitud WGS84 reconciliada del punto de atención (signo reparado cuando corresponde)."},
        {"name": "latitud_raw", "type": "number", "physical": "DOUBLE", "required": True, "description": "Latitud WGS84 original sin modificar tal como fue entregada por la API de ASFI."},
        {"name": "longitud_raw", "type": "number", "physical": "DOUBLE", "required": True, "description": "Longitud WGS84 original sin modificar tal como fue entregada por la API de ASFI."},
        {"name": "coordenada_reparada", "type": "boolean", "physical": "BOOLEAN", "required": True, "description": "Bandera de auditoría verdadera cuando (+lat, +lon) fue reparado determinísticamente a (-lat, -lon) dentro de Bolivia."},
        {"name": "coordenada_fuera_bolivia", "type": "boolean", "physical": "BOOLEAN", "required": True, "description": "Bandera de cuarentena geoespacial verdadera cuando ni (lat, lon) ni (-lat, -lon) caen dentro del bbox de Bolivia."},
        {"name": "html_direccion", "type": "string", "physical": "VARCHAR", "required": True, "description": "Dirección física extraída y normalizada desde la ficha HTML publicada por ASFI."},
        {"name": "html_telefono", "type": "string", "physical": "VARCHAR", "required": False, "description": "Número telefónico parseado desde la ficha HTML de ASFI; vacío/nulo cuando no está declarado."},
        {"name": "html_horarios_json", "type": "string", "physical": "VARCHAR", "required": True, "description": "Arreglo JSON compacto con las líneas de horarios de atención parseadas de la ficha HTML."},
        {"name": "slug_paf", "type": "string", "physical": "VARCHAR", "required": True, "description": "Identificador ASCII legible y único en kebab-case generado para el punto de atención."},
    ]


def _entidades_fields_spec() -> list[dict[str, Any]]:
    return [
        {"name": "codEntidad", "type": "integer", "physical": "BIGINT", "required": True, "description": "Identificador único de la entidad financiera supervisada por ASFI (clave primaria)."},
        {"name": "codEnvio", "type": "string", "physical": "VARCHAR", "required": True, "description": "Código institucional de envío de información regulatoria asignado por ASFI."},
        {"name": "razonSocial", "type": "string", "physical": "VARCHAR", "required": True, "description": "Razón social legal completa de la entidad financiera supervisada."},
        {"name": "sigla", "type": "string", "physical": "VARCHAR", "required": True, "description": "Sigla oficial de la entidad con espacios extremos normalizados."},
        {"name": "estadoRegistro", "type": "string", "physical": "VARCHAR", "required": True, "description": "Código de estado de registro en el padrón ASFI (A = activo)."},
        {"name": "tipo_entidad_codigo", "type": "string", "physical": "VARCHAR", "required": True, "pattern": "^T\\d{3}$", "description": "Código alfanumérico de tipo de entidad (patrón T###) parseado desde tipoEntidad."},
        {"name": "centidad_tipo", "type": "integer", "physical": "BIGINT", "required": True, "description": "Código numérico de tipo de entidad correspondiente a puntos_atencion.centidadTipo."},
        {"name": "tipo_entidad_nombre", "type": "string", "physical": "VARCHAR", "required": True, "description": "Denominación oficial del tipo de entidad financiera supervisada."},
        {"name": "tipo_entidad_estado", "type": "string", "physical": "VARCHAR", "required": True, "description": "Estado del catálogo del tipo de entidad en ASFI."},
        {"name": "tipo_entidad_vigente", "type": "boolean", "physical": "BOOLEAN", "required": True, "description": "Indicador booleano de vigencia del tipo de entidad financiera."},
    ]


def _tipos_fields_spec() -> list[dict[str, Any]]:
    return [
        {"name": "cgrupo", "type": "string", "physical": "VARCHAR", "required": True, "enum": ["AF", "AM", "CA", "OC", "OE", "SU", "VC"], "description": "Código del grupo funcional de punto de atención financiera."},
        {"name": "desGrupo", "type": "string", "physical": "VARCHAR", "required": True, "description": "Nombre descriptivo del grupo funcional de punto de atención."},
        {"name": "ccodigo", "type": "string", "physical": "VARCHAR", "required": True, "description": "Código único del subtipo de punto de atención financiera (clave primaria, p. ej. C01, S03)."},
        {"name": "tnombre", "type": "string", "physical": "VARCHAR", "required": True, "description": "Nombre corto oficial del subtipo de punto de atención."},
        {"name": "tdescripcion", "type": "string", "physical": "VARCHAR", "required": True, "description": "Descripción normativa completa del subtipo de punto de atención."},
    ]


def _to_table_schema(
    fields_spec: list[dict[str, Any]],
    *,
    primary_key: list[str],
    foreign_keys: list[dict[str, Any]] | None = None,
) -> dict[str, Any]:
    fields: list[dict[str, Any]] = []
    for item in fields_spec:
        f: dict[str, Any] = {
            "name": item["name"],
            "type": item["type"],
            "description": item["description"],
        }
        if "format" in item:
            f["format"] = item["format"]
        constraints: dict[str, Any] = {"required": bool(item.get("required", False))}
        if "enum" in item:
            constraints["enum"] = item["enum"]
        if "pattern" in item:
            constraints["pattern"] = item["pattern"]
        f["constraints"] = constraints
        fields.append(f)

    schema: dict[str, Any] = {
        "fields": fields,
        "missingValues": [""],
        "primaryKey": primary_key,
    }
    if foreign_keys:
        schema["foreignKeys"] = foreign_keys
    return schema


def _to_odcs_contract(
    *,
    contract_id: str,
    name: str,
    description: str,
    table_name: str,
    fields_spec: list[dict[str, Any]],
    snapshot_date: str,
) -> dict[str, Any]:
    properties: list[dict[str, Any]] = []
    for item in fields_spec:
        logical_type = item["type"]
        prop: dict[str, Any] = {
            "name": item["name"],
            "logicalType": "string" if logical_type == "datetime" else logical_type,
            "physicalType": item["physical"],
            "required": bool(item.get("required", False)),
            "description": item["description"],
        }
        if "odcs_format" in item:
            prop["logicalTypeOptions"] = {"format": item["odcs_format"]}
        elif "pattern" in item:
            prop["logicalTypeOptions"] = {"pattern": item["pattern"]}
        properties.append(prop)

    return {
        "apiVersion": "v3.2.0",
        "kind": "DataContract",
        "id": contract_id,
        "name": name,
        "version": "1.0.0",
        "status": "active",
        "domain": "sistema-financiero-bolivia",
        "dataProduct": "asfidigital-asfi-gob-bo",
        "description": {
            "purpose": description,
            "limitations": f"Corte estático reconciliado ({snapshot_date}) del portal público ASFI Digital; no sustituye certificados regulatorios en tiempo real.",
            "usage": "Consumo analítico, geoespacial e interoperabilidad DataMesh bajo licencia CC-BY-4.0 (TLP:CLEAR).",
        },
        "schema": [
            {
                "name": table_name,
                "physicalType": "csv",
                "description": description,
                "properties": properties,
            }
        ],
        "slaProperties": [
            {
                "property": "freshness",
                "value": 90,
                "unit": "days",
                "driver": "analytics",
                "description": "Actualización periódica por corte reproducible desde asfidigital.asfi.gob.bo.",
            }
        ],
    }


def _build_openapi_spec() -> dict[str, Any]:
    """Build the OpenAPI 3.1.0 contract for the public ASFI Digital REST API (local $refs only)."""
    def _error_responses() -> dict[str, dict[str, str]]:
        return {
            "204": {"description": "Sin resultados para la consulta solicitada."},
            "401": {"description": "Cabecera apikey ausente o inválida."},
            "403": {"description": "Acceso denegado por política del gateway ASFI."},
            "404": {"description": "Recurso o combinación sin registros disponibles."},
            "429": {"description": "Límite de tasa excedido; respetar cabecera Retry-After."},
            "500": {"description": "Error interno transitorio del servidor ASFI."},
            "502": {"description": "Error de pasarela transitorio (Bad Gateway)."},
            "503": {"description": "Servicio temporalmente no disponible."},
            "504": {"description": "Tiempo de espera agotado en pasarela."},
        }

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "ASFI Digital Bolivia — API de Búsqueda de Puntos de Atención Financiera",
            "version": "1.0.0",
            "description": (
                "Contrato OpenAPI 3.1.0 del servicio público REST de ASFI Digital Bolivia "
                "para la consulta de entidades financieras supervisadas, catálogo de grupos "
                "y subtipos de Puntos de Atención Financiera (PAF), y búsqueda de PAF por "
                "departamento, entidad y grupo funcional."
            ),
            "license": {"name": "CC-BY-4.0", "identifier": "CC-BY-4.0"},
        },
        "servers": [
            {
                "url": "https://asfidigitalapi.asfi.gob.bo",
                "description": "Servidor público de producción de ASFI Digital Bolivia",
            }
        ],
        "security": [{"AsfiApiKey": []}],
        "paths": {
            "/api/v1/entidadesMercado": {
                "get": {
                    "operationId": "listarEntidadesMercado",
                    "summary": "Listar entidades financieras supervisadas del mercado boliviano",
                    "description": (
                        "Retorna el catálogo completo de entidades financieras supervisadas "
                        "registradas por ASFI junto con su objeto de tipología (tipoEntidad). "
                        "Requiere cabecera apikey."
                    ),
                    "responses": {
                        "200": {
                            "description": "Lista de entidades financieras o sobre JSON con propiedad content.",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "oneOf": [
                                            {
                                                "type": "array",
                                                "items": {
                                                    "$ref": "#/components/schemas/EntidadMercadoAPIItem"
                                                },
                                            },
                                            {
                                                "$ref": "#/components/schemas/EntidadesMercadoEnvelope"
                                            },
                                        ]
                                    }
                                }
                            },
                        },
                        **_error_responses(),
                    },
                }
            },
            "/api/v1/puntosAtencion/tipos": {
                "get": {
                    "operationId": "listarTiposPuntoAtencion",
                    "summary": "Listar catálogo de grupos y subtipos de Puntos de Atención Financiera",
                    "description": (
                        "Retorna el catálogo oficial de grupos funcionales (cgrupo) y subtipos "
                        "de punto de atención financiera (ccodigo) publicados por ASFI. "
                        "Requiere cabecera apikey."
                    ),
                    "responses": {
                        "200": {
                            "description": "Lista de tipos de punto de atención o sobre JSON con propiedad content.",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "oneOf": [
                                            {
                                                "type": "array",
                                                "items": {
                                                    "$ref": "#/components/schemas/TipoPuntoAtencionAPIItem"
                                                },
                                            },
                                            {
                                                "$ref": "#/components/schemas/TiposPuntoAtencionEnvelope"
                                            },
                                        ]
                                    }
                                }
                            },
                        },
                        **_error_responses(),
                    },
                }
            },
            "/api/v1/puntosAtencion/busqueda/{cod_departamento}/{cod_entidad}/{cgrupo}": {
                "get": {
                    "operationId": "buscarPuntosAtencion",
                    "summary": "Buscar Puntos de Atención Financiera por departamento, entidad y grupo",
                    "description": (
                        "Retorna los PAF registrados para una combinación de departamento ASFI (1..9), "
                        "código de entidad financiera y grupo funcional de PAF. Requiere cabecera apikey "
                        "y consumo secuencial cortés (concurrency=1)."
                    ),
                    "parameters": [
                        {
                            "name": "cod_departamento",
                            "in": "path",
                            "required": True,
                            "description": "Código departamental ASFI (1 Chuquisaca a 9 Pando).",
                            "schema": {
                                "type": "string",
                                "enum": ["1", "2", "3", "4", "5", "6", "7", "8", "9"],
                            },
                        },
                        {
                            "name": "cod_entidad",
                            "in": "path",
                            "required": True,
                            "description": "Identificador numérico de la entidad financiera (entidades_mercado.codEntidad).",
                            "schema": {"type": "integer", "format": "int64", "minimum": 1},
                        },
                        {
                            "name": "cgrupo",
                            "in": "path",
                            "required": True,
                            "description": "Código del grupo funcional de punto de atención.",
                            "schema": {
                                "type": "string",
                                "enum": ["AF", "AM", "CA", "OC", "OE", "SU", "VC"],
                            },
                        },
                    ],
                    "responses": {
                        "200": {
                            "description": "Lista de puntos de atención o sobre JSON con propiedad content.",
                            "content": {
                                "application/json": {
                                    "schema": {
                                        "oneOf": [
                                            {
                                                "type": "array",
                                                "items": {
                                                    "$ref": "#/components/schemas/PuntoAtencionAPIItem"
                                                },
                                            },
                                            {
                                                "$ref": "#/components/schemas/BusquedaPAFEnvelope"
                                            },
                                        ]
                                    }
                                }
                            },
                        },
                        "204": {"description": "Sin resultados para la combinación consultada."},
                        "401": {"description": "Cabecera apikey ausente o inválida."},
                        "403": {"description": "Acceso denegado por política del gateway ASFI."},
                        "404": {"description": "Combinación sin puntos de atención registrados."},
                        "429": {"description": "Límite de tasa excedido; respetar cabecera Retry-After."},
                        "500": {"description": "Error interno transitorio del servidor ASFI."},
                        "502": {"description": "Error de pasarela transitorio (Bad Gateway)."},
                        "503": {"description": "Servicio temporalmente no disponible."},
                        "504": {"description": "Tiempo de espera agotado en pasarela."},
                    },
                }
            },
        },
        "components": {
            "securitySchemes": {
                "AsfiApiKey": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "apikey",
                    "description": "Clave de acceso al API gateway de ASFI Digital (inyectada vía variable de entorno ASFI_API_KEY).",
                }
            },
            "schemas": {
                "TipoEntidadAPIObject": {
                    "type": "object",
                    "description": "Objeto embebido de tipología institucional retornado dentro de cada entidad supervisada.",
                    "required": ["bvigente", "codTipo", "estadoRegistro", "nombre"],
                    "properties": {
                        "bvigente": {"type": "boolean", "description": "Indicador de vigencia de la categoría tipológica."},
                        "codTipo": {"type": "string", "pattern": "^T\\d{3}$", "description": "Código alfanumérico de tipo de entidad (T001..T021)."},
                        "estadoRegistro": {"type": "string", "description": "Estado del registro tipológico en ASFI."},
                        "nombre": {"type": "string", "description": "Nombre oficial de la categoría de entidad financiera."},
                    },
                },
                "EntidadMercadoAPIItem": {
                    "type": "object",
                    "description": "Registro nativo de una entidad financiera supervisada retornado por GET /api/v1/entidadesMercado.",
                    "required": [
                        "codEntidad",
                        "codEnvio",
                        "razonSocial",
                        "sigla",
                        "estadoRegistro",
                        "tipoEntidad",
                    ],
                    "properties": {
                        "codEntidad": {"type": "integer", "format": "int64", "description": "Identificador numérico único de la entidad financiera."},
                        "codEnvio": {"type": "string", "description": "Código de envío institucional asignado por ASFI."},
                        "razonSocial": {"type": "string", "description": "Razón social oficial de la entidad financiera."},
                        "sigla": {"type": "string", "description": "Sigla institucional de la entidad (puede incluir espacios finales)."},
                        "estadoRegistro": {"type": "string", "description": "Estado del registro institucional en ASFI."},
                        "tipoEntidad": {"$ref": "#/components/schemas/TipoEntidadAPIObject"},
                    },
                },
                "EntidadesMercadoEnvelope": {
                    "type": "object",
                    "description": "Sobre opcional retornado por GET /api/v1/entidadesMercado cuando envuelve la lista en content.",
                    "properties": {
                        "content": {
                            "type": ["array", "null"],
                            "description": "Arreglo de entidades supervisadas o nulo cuando no existen registros.",
                            "items": {"$ref": "#/components/schemas/EntidadMercadoAPIItem"},
                        }
                    },
                },
                "TipoPuntoAtencionAPIItem": {
                    "type": "object",
                    "description": "Registro nativo del catálogo de grupos y subtipos de PAF retornado por GET /api/v1/puntosAtencion/tipos.",
                    "required": [
                        "desGrupo",
                        "ccodigo",
                        "tdescripcion",
                        "tnombre",
                        "cgrupo",
                    ],
                    "properties": {
                        "desGrupo": {"type": "string", "description": "Descripción del grupo funcional de punto de atención."},
                        "ccodigo": {"type": "string", "description": "Código único del subtipo de punto de atención (p. ej. S01, C01)."},
                        "tdescripcion": {"type": "string", "description": "Descripción detallada del subtipo de punto de atención."},
                        "tnombre": {"type": "string", "description": "Nombre corto del subtipo de punto de atención."},
                        "cgrupo": {"type": "string", "enum": ["AF", "AM", "CA", "OC", "OE", "SU", "VC"], "description": "Código del grupo funcional padre."},
                    },
                },
                "TiposPuntoAtencionEnvelope": {
                    "type": "object",
                    "description": "Sobre opcional retornado por GET /api/v1/puntosAtencion/tipos cuando envuelve la lista en content.",
                    "properties": {
                        "content": {
                            "type": ["array", "null"],
                            "description": "Arreglo de subtipos de PAF o nulo cuando no existen registros.",
                            "items": {"$ref": "#/components/schemas/TipoPuntoAtencionAPIItem"},
                        }
                    },
                },
                "BusquedaPAFEnvelope": {
                    "type": "object",
                    "description": "Sobre opcional retornado por el endpoint cuando envuelve la lista en content.",
                    "properties": {
                        "content": {
                            "type": ["array", "null"],
                            "description": "Arreglo de registros PAF o nulo cuando no existen registros.",
                            "items": {"$ref": "#/components/schemas/PuntoAtencionAPIItem"},
                        }
                    },
                },
                "PuntoAtencionAPIItem": {
                    "type": "object",
                    "description": "Registro nativo de un punto de atención financiera retornado por la API de ASFI Digital.",
                    "required": [
                        "codigoPAF",
                        "numeroSucursal",
                        "codigoEntidad",
                        "entidad",
                        "fechaModificacion",
                        "estado",
                        "latitud",
                        "longitud",
                        "contenidoHTML",
                        "tipoPAF",
                        "departamento",
                        "centidadTipo",
                        "desGrupo",
                        "tdescripcion",
                        "cgrupo",
                        "tentidadSigla",
                        "ctipoSucursal",
                    ],
                    "properties": {
                        "codigoPAF": {"type": "integer", "format": "int64", "description": "Identificador único del PAF."},
                        "numeroSucursal": {"type": "integer", "format": "int64", "description": "Número de sucursal."},
                        "codigoEntidad": {"type": "integer", "format": "int64", "description": "Código oficial de entidad financiera."},
                        "entidad": {"type": "string", "description": "Razón social de la entidad."},
                        "fechaModificacion": {"type": "string", "format": "date-time", "description": "Fecha de última modificación reportada por ASFI."},
                        "estado": {"type": "boolean", "description": "Estado de vigencia del punto de atención."},
                        "latitud": {"type": "number", "format": "double", "description": "Latitud WGS84 cruda."},
                        "longitud": {"type": "number", "format": "double", "description": "Longitud WGS84 cruda."},
                        "contenidoHTML": {"type": "string", "description": "Ficha HTML cruda con dirección, teléfono y horarios."},
                        "tipoPAF": {"type": "string", "enum": ["C", "S"], "description": "Tipo macro de punto (C o S)."},
                        "departamento": {"type": "string", "description": "Nombre de departamento reportado (puede omitir tilde en Potosi)."},
                        "centidadTipo": {"type": "integer", "format": "int64", "description": "Código numérico de tipo de entidad."},
                        "desGrupo": {"type": "string", "description": "Descripción del grupo funcional."},
                        "tdescripcion": {"type": "string", "description": "Descripción del subtipo de PAF."},
                        "cgrupo": {"type": "string", "enum": ["AF", "AM", "CA", "OC", "OE", "SU", "VC"], "description": "Código de grupo funcional."},
                        "tentidadSigla": {"type": "string", "description": "Sigla de entidad (puede incluir espacios finales)."},
                        "ctipoSucursal": {"type": "string", "description": "Código de subtipo de PAF (puede incluir espacios finales)."},
                    },
                },
            },
        },
    }


def _build_plane0_contracts(
    out_dir: Path,
    dataset_csv_meta: dict[str, tuple[str, int]],
    cls_meta: dict[str, dict[str, Any]],
    cw_csv_path: Path,
    snapshot_date: str,
) -> dict[str, tuple[str, int]]:
    """Write all Plane 0 schemas, ODCS contracts, datapackages, and OpenAPI 3.1.0 spec."""
    hashes: dict[str, tuple[str, int]] = {}

    # 1. Dataset Table Schemas + ODCS contracts
    puntos_fields = _puntos_fields_spec()
    entidades_fields = _entidades_fields_spec()
    tipos_fields = _tipos_fields_spec()

    ds_specs = [
        (
            "puntos_atencion",
            "Puntos de Atención Financiera (PAF) de Bolivia",
            "Catálogo reconciliado de puntos de atención financiera supervisados por ASFI en Bolivia.",
            puntos_fields,
            ["codigoPAF"],
            [
                {
                    "fields": ["codigoEntidad"],
                    "reference": {"resource": "entidades_mercado", "fields": ["codEntidad"]},
                },
                {
                    "fields": ["ctipoSucursal"],
                    "reference": {"resource": "tipos_punto_atencion", "fields": ["ccodigo"]},
                },
            ],
        ),
        (
            "entidades_mercado",
            "Entidades Financieras Supervisadas de Bolivia",
            "Padrón de entidades financieras supervisadas por la ASFI con clasificación tipada de tipo de entidad.",
            entidades_fields,
            ["codEntidad"],
            None,
        ),
        (
            "tipos_punto_atencion",
            "Catálogo de Tipos de Punto de Atención Financiera",
            "Nomenclatura oficial de subtipos y grupos funcionales de puntos de atención financiera definidos por ASFI.",
            tipos_fields,
            ["ccodigo"],
            None,
        ),
    ]

    dp_resources: list[dict[str, Any]] = []
    for ds_name, title, desc, fields, pk, fks in ds_specs:
        schema_path = out_dir / "datasets" / f"{ds_name}.schema.json"
        _write_json_lf(schema_path, _to_table_schema(fields, primary_key=pk, foreign_keys=fks))
        hashes[f"datasets/{ds_name}.schema.json"] = _file_meta(schema_path)

        odcs_path = out_dir / "datasets" / f"{ds_name}.odcs.yaml"
        _write_yaml_lf(
            odcs_path,
            _to_odcs_contract(
                contract_id=f"asfidigital-{ds_name.replace('_', '-')}",
                name=title,
                description=desc,
                table_name=ds_name,
                fields_spec=fields,
                snapshot_date=snapshot_date,
            ),
        )
        hashes[f"datasets/{ds_name}.odcs.yaml"] = _file_meta(odcs_path)

        csv_sha, csv_bytes = dataset_csv_meta[ds_name]
        dp_resources.append(
            {
                "name": ds_name,
                "title": title,
                "description": desc,
                "path": f"{ds_name}.csv",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "bytes": csv_bytes,
                "hash": f"sha256:{csv_sha}",
                "schema": f"{ds_name}.schema.json",
            }
        )

    dp_datasets_path = out_dir / "datasets" / "datapackage.yaml"
    _write_yaml_lf(
        dp_datasets_path,
        {
            "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
            "name": "asfidigital-datasets",
            "title": "ASFI Digital Bolivia — Datasets Reconciliados",
            "description": "Paquete tabular Frictionless v2.0 con los 3 conjuntos reconciliados de ASFI Digital Bolivia.",
            "version": "1.0.0",
            "licenses": [
                {
                    "name": "CC-BY-4.0",
                    "title": "Creative Commons Attribution 4.0 International",
                    "path": "https://creativecommons.org/licenses/by/4.0/",
                }
            ],
            "resources": dp_resources,
        },
    )
    hashes["datasets/datapackage.yaml"] = _file_meta(dp_datasets_path)

    # 2. Classification Table Schemas + datapackage.yaml (NO shared classification.schema.json)
    cls_schemas: dict[str, tuple[str, list[dict[str, Any]], list[str]]] = {
        "departamentos_asfi": (
            "Clasificación de Departamentos de Bolivia (Codificación ASFI)",
            [
                {"name": "code", "type": "string", "required": True, "enum": ["1", "2", "3", "4", "5", "6", "7", "8", "9"], "description": "Código departamental ASFI (1 a 9)."},
                {"name": "label", "type": "string", "required": True, "description": "Nombre oficial del departamento de Bolivia."},
                {"name": "sigla_ine", "type": "string", "required": True, "description": "Sigla departamental de tres letras del INE."},
                {"name": "iso_3166_2", "type": "string", "required": True, "description": "Código ISO 3166-2:BO del departamento."},
                {"name": "ine_code", "type": "string", "required": True, "description": "Código oficial de dos dígitos INE-DPA (01 a 09)."},
                {"name": "capital", "type": "string", "required": True, "description": "Ciudad capital del departamento."},
                {"name": "wikidata_qid", "type": "string", "required": True, "description": "Identificador QID verificado en Wikidata."},
                {"name": "wikidata_uri", "type": "string", "required": True, "description": "URI persistente en Wikidata."},
                {"name": "valid_from", "type": "date", "required": True, "description": "Inicio inclusivo de vigencia [valid_from, valid_to)."},
                {"name": "valid_to", "type": "date", "required": False, "description": "Fin exclusivo de vigencia; vacío indica código vigente."},
                {"name": "notes", "type": "string", "required": False, "description": "Notas metodológicas o aclaraciones de normalización."},
            ],
            ["code"],
        ),
        "tipos_entidad": (
            "Clasificación de Tipos de Entidad Financiera Supervisada (ASFI)",
            [
                {"name": "code", "type": "string", "required": True, "pattern": "^T\\d{3}$", "description": "Código alfanumérico oficial del tipo de entidad (patrón T###)."},
                {"name": "centidad_tipo", "type": "integer", "required": True, "description": "Identificador numérico equivalente al campo centidadTipo."},
                {"name": "label", "type": "string", "required": True, "description": "Nombre oficial del tipo de entidad financiera."},
                {"name": "estado", "type": "string", "required": True, "description": "Estado del registro en el catálogo ASFI."},
                {"name": "vigente", "type": "boolean", "required": True, "description": "Indicador booleano de vigencia."},
                {"name": "valid_from", "type": "date", "required": True, "description": "Inicio inclusivo de vigencia."},
                {"name": "valid_to", "type": "date", "required": False, "description": "Fin exclusivo de vigencia; vacío indica vigente."},
                {"name": "notes", "type": "string", "required": False, "description": "Notas de curaduría."},
            ],
            ["code"],
        ),
        "grupos_paf": (
            "Clasificación de Grupos Funcionales de Punto de Atención (ASFI)",
            [
                {"name": "code", "type": "string", "required": True, "enum": ["AF", "AM", "CA", "OC", "OE", "SU", "VC"], "description": "Código oficial de grupo funcional de PAF."},
                {"name": "label", "type": "string", "required": True, "description": "Denominación oficial del grupo funcional."},
                {"name": "valid_from", "type": "date", "required": True, "description": "Inicio inclusivo de vigencia."},
                {"name": "valid_to", "type": "date", "required": False, "description": "Fin exclusivo de vigencia; vacío indica vigente."},
                {"name": "notes", "type": "string", "required": False, "description": "Notas de curaduría."},
            ],
            ["code"],
        ),
        "tipos_paf": (
            "Clasificación de Subtipos de Punto de Atención Financiera (ASFI)",
            [
                {"name": "code", "type": "string", "required": True, "description": "Código oficial del subtipo de PAF (p. ej. C01, S03)."},
                {"name": "parent_code", "type": "string", "required": True, "enum": ["AF", "AM", "CA", "OC", "OE", "SU", "VC"], "description": "Código del grupo funcional padre (grupos_paf.code)."},
                {"name": "label", "type": "string", "required": True, "description": "Nombre corto oficial del subtipo de PAF."},
                {"name": "description", "type": "string", "required": True, "description": "Descripción normativa del subtipo de PAF."},
                {"name": "valid_from", "type": "date", "required": True, "description": "Inicio inclusivo de vigencia."},
                {"name": "valid_to", "type": "date", "required": False, "description": "Fin exclusivo de vigencia; vacío indica vigente."},
            ],
            ["code"],
        ),
    }

    cls_dp_resources: list[dict[str, Any]] = []
    for cls_name, (title, fields, pk) in cls_schemas.items():
        schema_path = out_dir / "classifications" / f"{cls_name}.schema.json"
        _write_json_lf(schema_path, _to_table_schema(fields, primary_key=pk))
        hashes[f"classifications/{cls_name}.schema.json"] = _file_meta(schema_path)
        csv_sha, csv_bytes = _file_meta(cls_meta[cls_name]["path"])
        hashes[f"classifications/{cls_name}.csv"] = (csv_sha, csv_bytes)
        cls_dp_resources.append(
            {
                "name": cls_name,
                "title": title,
                "path": f"{cls_name}.csv",
                "format": "csv",
                "mediatype": "text/csv",
                "encoding": "utf-8",
                "bytes": csv_bytes,
                "hash": f"sha256:{csv_sha}",
                "schema": f"{cls_name}.schema.json",
            }
        )

    cls_dp_path = out_dir / "classifications" / "datapackage.yaml"
    _write_yaml_lf(
        cls_dp_path,
        {
            "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
            "name": "asfidigital-classifications",
            "title": "ASFI Digital Bolivia — Clasificaciones Canónicas",
            "description": "Catálogos de clasificación de departamentos, tipos de entidad, grupos PAF y subtipos PAF.",
            "version": "1.0.0",
            "licenses": [
                {
                    "name": "CC-BY-4.0",
                    "title": "Creative Commons Attribution 4.0 International",
                    "path": "https://creativecommons.org/licenses/by/4.0/",
                }
            ],
            "resources": cls_dp_resources,
        },
    )
    hashes["classifications/datapackage.yaml"] = _file_meta(cls_dp_path)

    # 3. Crosswalk schema + datapackage.yaml
    cw_fields = [
        {"name": "source_code", "type": "string", "required": True, "enum": ["1", "2", "3", "4", "5", "6", "7", "8", "9"], "description": "Código departamental ASFI (origen)."},
        {"name": "target_code", "type": "string", "required": True, "enum": ["01", "02", "03", "04", "05", "06", "07", "08", "09"], "description": "Código departamental oficial INE-DPA (destino)."},
        {"name": "valid_from", "type": "date", "required": True, "description": "Inicio inclusivo del intervalo de vigencia [valid_from, valid_to)."},
        {"name": "valid_to", "type": "date", "required": False, "description": "Fin exclusivo del intervalo de vigencia; vacío indica vigencia abierta."},
        {"name": "cardinality", "type": "string", "required": True, "enum": ["1:1", "1:N", "N:1", "M:N", "1:0", "0:1"], "description": "Cardinalidad XKOS de la correspondencia (1:1 biyectiva para los 9 departamentos)."},
        {"name": "rule_ref", "type": "string", "required": True, "pattern": "^/rules/[a-z0-9][a-z0-9._-]*\\.md$", "description": "Ruta absoluta en el paquete hacia el concepto Rule que gobierna la correspondencia."},
    ]
    cw_schema_path = out_dir / "crosswalks" / "departamentos_asfi_to_ine_dpa.schema.json"
    _write_json_lf(cw_schema_path, _to_table_schema(cw_fields, primary_key=["source_code", "valid_from"]))
    hashes["crosswalks/departamentos_asfi_to_ine_dpa.schema.json"] = _file_meta(cw_schema_path)

    cw_sha, cw_bytes = _file_meta(cw_csv_path)
    hashes["crosswalks/departamentos_asfi_to_ine_dpa.csv"] = (cw_sha, cw_bytes)

    cw_dp_path = out_dir / "crosswalks" / "datapackage.yaml"
    _write_yaml_lf(
        cw_dp_path,
        {
            "$schema": "https://datapackage.org/profiles/2.0/datapackage.json",
            "name": "asfidigital-crosswalks",
            "title": "ASFI Digital Bolivia — Crosswalks Oficiales",
            "description": "Tabla de correspondencia oficial entre la codificación departamental ASFI y datos-bo/ine-dpa.",
            "version": "1.0.0",
            "licenses": [
                {
                    "name": "CC-BY-4.0",
                    "title": "Creative Commons Attribution 4.0 International",
                    "path": "https://creativecommons.org/licenses/by/4.0/",
                }
            ],
            "resources": [
                {
                    "name": "departamentos_asfi_to_ine_dpa",
                    "title": "Crosswalk ASFI (1..9) a INE-DPA (01..09)",
                    "path": "departamentos_asfi_to_ine_dpa.csv",
                    "format": "csv",
                    "mediatype": "text/csv",
                    "encoding": "utf-8",
                    "bytes": cw_bytes,
                    "hash": f"sha256:{cw_sha}",
                    "schema": "departamentos_asfi_to_ine_dpa.schema.json",
                }
            ],
        },
    )
    hashes["crosswalks/datapackage.yaml"] = _file_meta(cw_dp_path)

    # 4. OpenAPI 3.1.0 contract
    openapi_path = out_dir / "services" / "asfidigital_api.openapi.yaml"
    _write_yaml_lf(openapi_path, _build_openapi_spec())
    hashes["services/asfidigital_api.openapi.yaml"] = _file_meta(openapi_path)

    return hashes


# ---------------------------------------------------------------------------
# Plane 1 Concept Builders
# ---------------------------------------------------------------------------

def _base_generated(generated_at: str) -> dict[str, str]:
    return {"by": GENERATOR_ACTOR, "at": generated_at}


def _build_datasets_and_service(
    out_dir: Path,
    *,
    generated_at: str,
    report: dict[str, Any],
    metrics: BundleMetrics,
    dataset_csv_meta: dict[str, tuple[str, int]],
    contract_hashes: dict[str, tuple[str, int]],
) -> None:
    outputs = report["outputs"]
    m = metrics

    dp_sha, _ = contract_hashes["datasets/datapackage.yaml"]
    paf_schema_sha, _ = contract_hashes["datasets/puntos_atencion.schema.json"]
    paf_odcs_sha, _ = contract_hashes["datasets/puntos_atencion.odcs.yaml"]
    ent_schema_sha, _ = contract_hashes["datasets/entidades_mercado.schema.json"]
    ent_odcs_sha, _ = contract_hashes["datasets/entidades_mercado.odcs.yaml"]
    tip_schema_sha, _ = contract_hashes["datasets/tipos_punto_atencion.schema.json"]
    tip_odcs_sha, _ = contract_hashes["datasets/tipos_punto_atencion.odcs.yaml"]
    openapi_sha, _ = contract_hashes["services/asfidigital_api.openapi.yaml"]

    paf_csv_sha, paf_csv_bytes = dataset_csv_meta["puntos_atencion"]
    ent_csv_sha, ent_csv_bytes = dataset_csv_meta["entidades_mercado"]
    tip_csv_sha, tip_csv_bytes = dataset_csv_meta["tipos_punto_atencion"]

    # 1. datasets/puntos_atencion.md
    paf_fm = {
        "type": "Dataset",
        "title": "Puntos de Atención Financiera (PAF) de Bolivia",
        "description": (
            f"Directorio georreferenciado y reconciliado de {_fmt_int(m.paf_count)} "
            f"{_plural(m.paf_count, 'punto', 'puntos')} de atención financiera supervisados por la ASFI en Bolivia."
        ),
        "tags": ["TLP:CLEAR", "asfi", "bolivia", "paf", "inclusion-financiera", "geoespacial"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "asfi-portal",
                "resource": ASFI_PORTAL_URL,
                "title": "Portal ASFI Digital — Ubicación de Puntos de Atención Financiera",
            },
            {
                "id": "dp-datasets",
                "resource": "/datasets/datapackage.yaml",
                "title": "Frictionless Data Package v2.0 de ASFI Digital Bolivia",
            },
            {
                "id": "odcs-paf",
                "resource": "/datasets/puntos_atencion.odcs.yaml",
                "title": "Contrato ODCS v3.2.0 de puntos_atencion",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "Puntos de Atención Financiera (PAF) de Bolivia",
                "en": "Financial Service Access Points (PAF) of Bolivia",
            },
            "coverage": {
                "temporal": {
                    "start": m.min_fecha_modificacion,
                    "end": m.max_fecha_modificacion,
                },
                "spatial_bbox": BOLIVIA_SPATIAL_BBOX,
            },
            "metadata": [
                {
                    "path": "/datasets/datapackage.yaml",
                    "sha256": dp_sha,
                    "standard": "datapackage/2.0",
                    "format": "yaml",
                    "license": "CC-BY-4.0",
                    "publisher": PUBLISHER_ASFI,
                }
            ],
            "contracts": [
                {
                    "path": "/datasets/puntos_atencion.schema.json",
                    "sha256": paf_schema_sha,
                    "standard": "tableschema/2.0",
                    "format": "json",
                },
                {
                    "path": "/datasets/puntos_atencion.odcs.yaml",
                    "sha256": paf_odcs_sha,
                    "standard": "odcs/3.2.0",
                    "format": "yaml",
                },
            ],
            "distributions": [
                {
                    "path": "/datasets/puntos_atencion.csv",
                    "ref": f"{RAW_PROCESSED_BASE_URL}puntos_atencion.csv",
                    "sha256": paf_csv_sha,
                    "media_type": "text/csv",
                    "format": "csv",
                    "byte_size": paf_csv_bytes,
                },
                {
                    "ref": f"{RAW_PROCESSED_BASE_URL}puntos_atencion.parquet",
                    "sha256": outputs["puntos_atencion.parquet"]["sha256"],
                    "media_type": "application/vnd.apache.parquet",
                    "format": "parquet",
                    "byte_size": outputs["puntos_atencion.parquet"]["byte_size"],
                },
                {
                    "ref": f"{RAW_PROCESSED_BASE_URL}puntos_atencion.geojson",
                    "sha256": outputs["puntos_atencion.geojson"]["sha256"],
                    "media_type": "application/geo+json",
                    "format": "geojson",
                    "byte_size": outputs["puntos_atencion.geojson"]["byte_size"],
                },
            ],
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/services/asfidigital_api.md"},
                {"relation": "prov:used", "path": "/datasets/entidades_mercado.md"},
                {"relation": "prov:used", "path": "/datasets/tipos_punto_atencion.md"},
                {"relation": "prov:wasGeneratedBy", "ref": REPO_URL},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/classifications/departamentos_asfi.md"},
                {"predicate": "skos:related", "path": "/classifications/grupos_paf.md"},
                {"predicate": "skos:related", "path": "/classifications/tipos_paf.md"},
                {"predicate": "skos:related", "path": "/rules/deduplicacion_codigo_paf.md"},
                {"predicate": "skos:related", "path": "/rules/reconciliacion_coordenadas_bolivia.md"},
                {"predicate": "skos:related", "path": "/rules/normalizacion_codigos_y_departamentos.md"},
            ],
        },
    }
    paf_body = f"""# Puntos de Atención Financiera (PAF) de Bolivia

Este conjunto documenta el inventario consolidado de puntos de atención financiera (oficinas centrales, sucursales, agencias, corresponsales y cajeros automáticos) supervisados por la Autoridad de Supervisión del Sistema Financiero (ASFI) en el Estado Plurinacional de Bolivia[^asfi-portal]. El corte de referencia ({m.snapshot_date}) abarca modificaciones registradas entre `{m.min_fecha_modificacion}` y `{m.max_fecha_modificacion}`.

## Alcance y Reconciliación Auditable

A partir de los `{_fmt_int(m.paf_raw_count)}` registros crudos extraídos del [servicio API de ASFI Digital](../services/asfidigital_api.md), el proceso reproducible genera `{_fmt_int(m.paf_count)}` registros únicos sin borrados silenciosos:

- **Deduplicación compuesta:** se resuelven `{_fmt_int(m.dedup_dropped)}` {_plural(m.dedup_dropped, "duplicado", "duplicados")} de `codigoPAF` aplicando la regla de [deduplicación por clave compuesta](../rules/deduplicacion_codigo_paf.md) (`{_fmt_int(m.dedup_ties)}` empates).
- **Calidad geoespacial:** `{_fmt_int(m.native_valid_count)}` {_plural(m.native_valid_count, "punto cuenta", "puntos cuentan")} con coordenadas nativas válidas en Bolivia, `{_fmt_int(m.repaired_count)}` {_plural(m.repaired_count, "presenta", "presentan")} inversión determinista de signos reparada (`coordenada_reparada`) y `{_fmt_int(m.quarantined_count)}` {_plural(m.quarantined_count, "permanece", "permanecen")} en cuarentena geoespacial (`coordenada_fuera_bolivia`), conservando `{_fmt_int(m.mappable_count)}` {_plural(m.mappable_count, "punto mapeable", "puntos mapeables")} en la distribución GeoJSON según la regla de [reconciliación de coordenadas](../rules/reconciliacion_coordenadas_bolivia.md).
- **Normalización textual y limpieza:** se recortan espacios finales en `ctipoSucursal` (`{_fmt_int(m.ctipo_trimmed_count)}` filas) y `tentidadSigla` (`{_fmt_int(m.tentidad_sigla_trimmed_count)}` filas), se corrige `"Potosi"` a `"Potosí"` (`{_fmt_int(m.potosi_norm_count)}` filas preservando `departamento_raw`) y se excluye el bloque crudo `contenidoHTML` manteniendo los campos estructurados de dirección, teléfono y horarios conforme a la regla de [normalización de códigos y departamentos](../rules/normalizacion_codigos_y_departamentos.md).

## Contratos Técnicos y Semántica

El esquema completo de columnas, tipos de datos, obligatoriedad y claves foráneas se declara exclusivamente en los contratos de Plano 0: [esquema tabular Frictionless](puntos_atencion.schema.json), [paquete de datos](datapackage.yaml)[^dp-datasets] y [contrato ODCS v3.2.0](puntos_atencion.odcs.yaml)[^odcs-paf]. Las variables de mayor relevancia semántica están documentadas en el [índice de variables](../variables/index.md), y la armonización territorial hacia `datos-bo/ine-dpa` se realiza mediante el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md).

## Cómputos y Catálogos Relacionados

- Catálogos enlazados: [entidades del mercado](entidades_mercado.md), [tipos de punto de atención](tipos_punto_atencion.md), [departamentos ASFI](../classifications/departamentos_asfi.md), [grupos PAF](../classifications/grupos_paf.md) y [subtipos PAF](../classifications/tipos_paf.md).
- Consultas analíticas en DuckDB: [cobertura departamental INE](../computations/cobertura_paf_por_departamento_ine.md), [concentración de entidades por tipo](../computations/concentracion_entidades_por_tipo.md) y [auditoría de calidad geoespacial](../computations/auditoria_calidad_geoespacial.md).
"""
    _write_text_lf(out_dir / "datasets" / "puntos_atencion.md", _render_md_with_frontmatter(paf_fm, paf_body))

    # 2. datasets/entidades_mercado.md
    ent_fm = {
        "type": "Dataset",
        "title": "Entidades Financieras Supervisadas de Bolivia",
        "description": (
            f"Padrón reconciliado de {_fmt_int(m.ent_count)} "
            f"{_plural(m.ent_count, 'entidad financiera supervisada', 'entidades financieras supervisadas')} "
            f"por la ASFI con clasificación tipada en {_fmt_int(m.tipo_ent_count)} "
            f"{_plural(m.tipo_ent_count, 'tipo', 'tipos')} de entidad."
        ),
        "tags": ["TLP:CLEAR", "asfi", "bolivia", "entidades-financieras", "supervision"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "asfi-portal",
                "resource": ASFI_PORTAL_URL,
                "title": "Portal ASFI Digital — Entidades del Mercado Financiero",
            },
            {
                "id": "dp-datasets",
                "resource": "/datasets/datapackage.yaml",
                "title": "Frictionless Data Package v2.0 de ASFI Digital Bolivia",
            },
            {
                "id": "odcs-entidades",
                "resource": "/datasets/entidades_mercado.odcs.yaml",
                "title": "Contrato ODCS v3.2.0 de entidades_mercado",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "Entidades Financieras Supervisadas de Bolivia",
                "en": "Supervised Financial Entities of Bolivia",
            },
            "coverage": {
                "temporal": {
                    "start": m.min_fecha_modificacion,
                    "end": m.max_fecha_modificacion,
                },
                "spatial_bbox": BOLIVIA_SPATIAL_BBOX,
            },
            "metadata": [
                {
                    "path": "/datasets/datapackage.yaml",
                    "sha256": dp_sha,
                    "standard": "datapackage/2.0",
                    "format": "yaml",
                    "license": "CC-BY-4.0",
                    "publisher": PUBLISHER_ASFI,
                }
            ],
            "contracts": [
                {
                    "path": "/datasets/entidades_mercado.schema.json",
                    "sha256": ent_schema_sha,
                    "standard": "tableschema/2.0",
                    "format": "json",
                },
                {
                    "path": "/datasets/entidades_mercado.odcs.yaml",
                    "sha256": ent_odcs_sha,
                    "standard": "odcs/3.2.0",
                    "format": "yaml",
                },
            ],
            "distributions": [
                {
                    "path": "/datasets/entidades_mercado.csv",
                    "ref": f"{RAW_PROCESSED_BASE_URL}entidades_mercado.csv",
                    "sha256": ent_csv_sha,
                    "media_type": "text/csv",
                    "format": "csv",
                    "byte_size": ent_csv_bytes,
                },
                {
                    "ref": f"{RAW_PROCESSED_BASE_URL}entidades_mercado.parquet",
                    "sha256": outputs["entidades_mercado.parquet"]["sha256"],
                    "media_type": "application/vnd.apache.parquet",
                    "format": "parquet",
                    "byte_size": outputs["entidades_mercado.parquet"]["byte_size"],
                },
            ],
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/services/asfidigital_api.md"},
                {"relation": "prov:wasGeneratedBy", "ref": REPO_URL},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/classifications/tipos_entidad.md"},
                {"predicate": "skos:related", "path": "/datasets/puntos_atencion.md"},
                {"predicate": "skos:related", "path": "/rules/normalizacion_codigos_y_departamentos.md"},
            ],
        },
    }
    zero_ent_types_clause = (
        f" (incluyendo tipos sin PAF: {_format_code_list(m.zero_paf_tipo_ent_codes)})"
        if m.zero_paf_tipo_ent_codes
        else ""
    )
    ent_body = f"""# Entidades Financieras Supervisadas de Bolivia

Este catálogo reúne `{_fmt_int(m.ent_count)}` {_plural(m.ent_count, "entidad financiera supervisada registrada", "entidades financieras supervisadas registradas")} en ASFI Digital[^asfi-portal], abarcando `{_fmt_int(m.tipo_ent_count)}` {_plural(m.tipo_ent_count, "categoría institucional", "categorías institucionales")}{_format_code_range_paren(m.tipo_ent_codes)}. Constituye la tabla maestra de entidades a la que hace referencia [puntos de atención financiera](puntos_atencion.md) mediante `codigoEntidad`.

## Notas Metodológicas

- **Descomposición tipada:** el campo crudo `tipoEntidad` (diccionario serializado en texto Python) se descompone en columnas estructuradas (`tipo_entidad_codigo`, `centidad_tipo`, `tipo_entidad_nombre`, `tipo_entidad_estado`, `tipo_entidad_vigente`) sin pérdida de información, según la regla de [normalización de códigos y departamentos](../rules/normalizacion_codigos_y_departamentos.md).
- **Cobertura física asimétrica:** del total de `{_fmt_int(m.ent_count)}` entidades supervisadas, `{_fmt_int(m.ent_with_paf)}` {_plural(m.ent_with_paf, "registra", "registran")} al menos un punto de atención en el corte vigente y `{_fmt_int(m.ent_without_paf)}` {_plural(m.ent_without_paf, "carece", "carecen")} de puntos físicos propios{zero_ent_types_clause}. Por esta razón, los agregados analíticos como [concentración de entidades por tipo](../computations/concentracion_entidades_por_tipo.md) emplean `LEFT JOIN` para no descartar entidades sin PAF.
- **Limpieza de siglas:** se normalizaron espacios finales en `{_fmt_int(m.entidades_sigla_trimmed_count)}` siglas institucionales.

## Contratos de Plano 0

La definición completa de atributos y restricciones reside en [el esquema tabular](entidades_mercado.schema.json), [el paquete Frictionless](datapackage.yaml)[^dp-datasets] y [el contrato ODCS v3.2.0](entidades_mercado.odcs.yaml)[^odcs-entidades]. Véase también la clasificación de [tipos de entidad](../classifications/tipos_entidad.md) y la variable [tipo_entidad_codigo](../variables/tipo_entidad_codigo.md).
"""
    _write_text_lf(out_dir / "datasets" / "entidades_mercado.md", _render_md_with_frontmatter(ent_fm, ent_body))

    # 3. datasets/tipos_punto_atencion.md
    tip_fm = {
        "type": "Dataset",
        "title": "Catálogo de Tipos de Punto de Atención Financiera",
        "description": (
            f"Catálogo normativo de {_fmt_int(m.tipo_paf_count)} "
            f"{_plural(m.tipo_paf_count, 'subtipo', 'subtipos')} de puntos de atención financiera de ASFI "
            f"organizados en {_fmt_int(m.grupo_count)} {_plural(m.grupo_count, 'grupo funcional', 'grupos funcionales')}."
        ),
        "tags": ["TLP:CLEAR", "asfi", "bolivia", "catalogo", "tipos-paf"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "asfi-portal",
                "resource": ASFI_PORTAL_URL,
                "title": "Portal ASFI Digital — Catálogo de Tipos de Punto de Atención",
            },
            {
                "id": "dp-datasets",
                "resource": "/datasets/datapackage.yaml",
                "title": "Frictionless Data Package v2.0 de ASFI Digital Bolivia",
            },
            {
                "id": "odcs-tipos",
                "resource": "/datasets/tipos_punto_atencion.odcs.yaml",
                "title": "Contrato ODCS v3.2.0 de tipos_punto_atencion",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "Catálogo de Tipos de Punto de Atención Financiera",
                "en": "Catalog of Financial Service Access Point Types",
            },
            "coverage": {
                "temporal": {
                    "start": m.min_fecha_modificacion,
                    "end": m.max_fecha_modificacion,
                },
                "spatial_bbox": BOLIVIA_SPATIAL_BBOX,
            },
            "metadata": [
                {
                    "path": "/datasets/datapackage.yaml",
                    "sha256": dp_sha,
                    "standard": "datapackage/2.0",
                    "format": "yaml",
                    "license": "CC-BY-4.0",
                    "publisher": PUBLISHER_ASFI,
                }
            ],
            "contracts": [
                {
                    "path": "/datasets/tipos_punto_atencion.schema.json",
                    "sha256": tip_schema_sha,
                    "standard": "tableschema/2.0",
                    "format": "json",
                },
                {
                    "path": "/datasets/tipos_punto_atencion.odcs.yaml",
                    "sha256": tip_odcs_sha,
                    "standard": "odcs/3.2.0",
                    "format": "yaml",
                },
            ],
            "distributions": [
                {
                    "path": "/datasets/tipos_punto_atencion.csv",
                    "ref": f"{RAW_PROCESSED_BASE_URL}tipos_punto_atencion.csv",
                    "sha256": tip_csv_sha,
                    "media_type": "text/csv",
                    "format": "csv",
                    "byte_size": tip_csv_bytes,
                },
                {
                    "ref": f"{RAW_PROCESSED_BASE_URL}tipos_punto_atencion.parquet",
                    "sha256": outputs["tipos_punto_atencion.parquet"]["sha256"],
                    "media_type": "application/vnd.apache.parquet",
                    "format": "parquet",
                    "byte_size": outputs["tipos_punto_atencion.parquet"]["byte_size"],
                },
            ],
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/services/asfidigital_api.md"},
                {"relation": "prov:wasGeneratedBy", "ref": REPO_URL},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/classifications/grupos_paf.md"},
                {"predicate": "skos:related", "path": "/classifications/tipos_paf.md"},
                {"predicate": "skos:related", "path": "/datasets/puntos_atencion.md"},
            ],
        },
    }
    if m.zero_subtypes_count > 0:
        subtypes_activity_line = (
            f"De los `{_fmt_int(m.tipo_paf_count)}` subtipos normativos, `{_fmt_int(m.active_subtypes_count)}` "
            f"{_plural(m.active_subtypes_count, 'presenta', 'presentan')} puntos activos en el corte {m.snapshot_date} "
            f"y `{_fmt_int(m.zero_subtypes_count)}` ({_format_code_list(m.zero_subtypes_codes)}) "
            f"{_plural(m.zero_subtypes_count, 'tiene', 'tienen')} conteo cero pero permanecen en el catálogo "
            "para preservar la completitud normativa."
        )
    else:
        subtypes_activity_line = (
            f"De los `{_fmt_int(m.tipo_paf_count)}` subtipos normativos, `{_fmt_int(m.active_subtypes_count)}` "
            f"{_plural(m.active_subtypes_count, 'presenta', 'presentan')} puntos activos en el corte {m.snapshot_date} "
            "(`0` subtipos con conteo cero)."
        )

    tip_body = f"""# Catálogo de Tipos de Punto de Atención Financiera

Este conjunto contiene `{_fmt_int(m.tipo_paf_count)}` {_plural(m.tipo_paf_count, "subtipo normativo", "subtipos normativos")} de puntos de atención financiera definidos por ASFI[^asfi-portal] y su agrupación en `{_fmt_int(m.grupo_count)}` {_plural(m.grupo_count, "grupo funcional", "grupos funcionales")}{_format_code_list_paren(m.grupo_codes)}.

## Rol en la Integridad del Paquete

- Actúa como tabla de referencia autoritativa para validar la pertenencia `ctipoSucursal -> cgrupo` durante la [deduplicación por clave compuesta](../rules/deduplicacion_codigo_paf.md) de [puntos de atención financiera](puntos_atencion.md).
- {subtypes_activity_line}

## Contratos y Clasificaciones

El esquema técnico reside en [tipos_punto_atencion.schema.json](tipos_punto_atencion.schema.json), [datapackage.yaml](datapackage.yaml)[^dp-datasets] y [tipos_punto_atencion.odcs.yaml](tipos_punto_atencion.odcs.yaml)[^odcs-tipos]. Su vista de clasificación jerárquica está disponible en [grupos PAF](../classifications/grupos_paf.md) y [subtipos PAF](../classifications/tipos_paf.md).
"""
    _write_text_lf(out_dir / "datasets" / "tipos_punto_atencion.md", _render_md_with_frontmatter(tip_fm, tip_body))

    # 4. services/asfidigital_api.md
    svc_fm = {
        "type": "API Endpoint",
        "title": "API Pública de Búsqueda de Puntos de Atención (ASFI Digital)",
        "description": "Servicio REST de solo lectura de ASFI Digital Bolivia que expone los catálogos de entidades financieras supervisadas, tipos de punto de atención y búsqueda de puntos de atención financiera por departamento, entidad y grupo.",
        "tags": ["TLP:CLEAR", "asfi", "api", "openapi", "rest"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "asfi-portal",
                "resource": ASFI_PORTAL_URL,
                "title": "Portal público ASFI Digital Bolivia",
            },
            {
                "id": "openapi-spec",
                "resource": "/services/asfidigital_api.openapi.yaml",
                "title": "Especificación OpenAPI 3.1.0 de ASFI Digital API",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "API Pública de Búsqueda de Puntos de Atención (ASFI Digital)",
                "en": "ASFI Digital Public Financial Access Points Search API",
            },
            "coverage": {
                "spatial_bbox": BOLIVIA_SPATIAL_BBOX,
            },
            "contracts": [
                {
                    "path": "/services/asfidigital_api.openapi.yaml",
                    "sha256": openapi_sha,
                    "standard": "openapi/3.1.0",
                    "format": "yaml",
                }
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/datasets/puntos_atencion.md"},
                {"predicate": "skos:related", "path": "/datasets/entidades_mercado.md"},
                {"predicate": "skos:related", "path": "/datasets/tipos_punto_atencion.md"},
                {"predicate": "skos:related", "path": "/rules/deduplicacion_codigo_paf.md"},
            ],
        },
    }
    svc_body = """# API Pública de Búsqueda de Puntos de Atención (ASFI Digital)

Servicio HTTP REST de solo lectura operado por la Autoridad de Supervisión del Sistema Financiero (ASFI) como backend del portal público ASFI Digital[^asfi-portal].

## Operación y Seguridad

- **Endpoints expuestos** sobre `https://asfidigitalapi.asfi.gob.bo`:
  - `GET /api/v1/entidadesMercado` — catálogo de [entidades financieras supervisadas](../datasets/entidades_mercado.md).
  - `GET /api/v1/puntosAtencion/tipos` — catálogo de [grupos y subtipos de punto de atención](../datasets/tipos_punto_atencion.md).
  - `GET /api/v1/puntosAtencion/busqueda/{cod_departamento}/{cod_entidad}/{cgrupo}` — búsqueda de [puntos de atención financiera](../datasets/puntos_atencion.md).
- **Autenticación:** cabecera HTTP `apikey` provista en tiempo de ejecución mediante la variable de entorno `ASFI_API_KEY` (nunca embebida en el repositorio ni en contratos).
- **Política de extracción cortés:** el cliente reproducible ejecuta consultas secuenciales (`concurrency=1`) con espera de `0.35s` entre peticiones, caché local de respuestas JSON y reintentos con retroceso exponencial respetando `Retry-After`.
- **Comportamiento conocido de respuesta:** los endpoints pueden devolver un arreglo JSON directo o un objeto envolvente `{ "content": [...] }`, y el endpoint de búsqueda ocasionalmente incluye registros cuyo `codigoEntidad` o `cgrupo` difiere de los parámetros de ruta consultados. Este comportamiento se documenta y resuelve determinísticamente mediante la regla de [deduplicación por clave compuesta](../rules/deduplicacion_codigo_paf.md).

## Contrato OpenAPI 3.1.0

Las tres operaciones `GET`, parámetros de ruta, códigos de respuesta y esquemas locales (`TipoEntidadAPIObject`, `EntidadMercadoAPIItem`, `TipoPuntoAtencionAPIItem` y `PuntoAtencionAPIItem`) se encuentran especificados en [asfidigital_api.openapi.yaml](asfidigital_api.openapi.yaml)[^openapi-spec].
"""
    _write_text_lf(out_dir / "services" / "asfidigital_api.md", _render_md_with_frontmatter(svc_fm, svc_body))


def _build_classifications_and_crosswalk(
    out_dir: Path,
    *,
    generated_at: str,
    metrics: BundleMetrics,
    contract_hashes: dict[str, tuple[str, int]],
) -> None:
    cls_dp_sha, _ = contract_hashes["classifications/datapackage.yaml"]
    m = metrics

    # 1. classifications/departamentos_asfi.md
    dep_csv_sha, dep_csv_bytes = contract_hashes["classifications/departamentos_asfi.csv"]
    dep_schema_sha, _ = contract_hashes["classifications/departamentos_asfi.schema.json"]
    dep_fm = {
        "type": "Classification",
        "title": "Departamentos de Bolivia (Codificación ASFI)",
        "description": "Clasificación canónica de los 9 departamentos de Bolivia según la codificación numérica 1 a 9 de ASFI Digital, enlazada con Wikidata e INE-DPA.",
        "resource": "/classifications/departamentos_asfi.csv",
        "tags": ["TLP:CLEAR", "clasificacion", "departamentos", "bolivia", "asfi"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "asfi-portal",
                "resource": ASFI_PORTAL_URL,
                "title": "Portal ASFI Digital — Codificación departamental de búsqueda",
            },
            {
                "id": "ine-dpa-deptos",
                "resource": INE_DPA_DEPARTAMENTOS_URI,
                "title": "datos-bo/ine-dpa — Clasificación oficial de departamentos de Bolivia (01..09)",
            },
            {
                "id": "cls-dp",
                "resource": "/classifications/datapackage.yaml",
                "title": "Frictionless Data Package v2.0 de clasificaciones ASFI",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "Departamentos de Bolivia (Codificación ASFI)",
                "en": "Departments of Bolivia (ASFI Coding)",
            },
            "coverage": {
                "spatial_bbox": BOLIVIA_SPATIAL_BBOX,
            },
            "metadata": [
                {
                    "path": "/classifications/datapackage.yaml",
                    "sha256": cls_dp_sha,
                    "standard": "datapackage/2.0",
                    "format": "yaml",
                    "license": "CC-BY-4.0",
                    "publisher": PUBLISHER_ASFI,
                }
            ],
            "contracts": [
                {
                    "path": "/classifications/departamentos_asfi.schema.json",
                    "sha256": dep_schema_sha,
                    "standard": "tableschema/2.0",
                    "format": "json",
                }
            ],
            "distributions": [
                {
                    "path": "/classifications/departamentos_asfi.csv",
                    "sha256": dep_csv_sha,
                    "media_type": "text/csv",
                    "format": "csv",
                    "byte_size": dep_csv_bytes,
                }
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:relatedMatch", "ref": "ine-dpa:departamentos"},
                {"predicate": "skos:related", "path": "/crosswalks/departamentos_asfi_to_ine_dpa.md"},
            ],
        },
    }
    dep_body = """# Departamentos de Bolivia (Codificación ASFI)

Clasificación externa en formato tabular ([departamentos_asfi.csv](departamentos_asfi.csv)) que define los 9 códigos departamentales de un dígito (`1` a `9`) empleados por la API de ASFI Digital[^asfi-portal] junto con sus equivalentes ISO 3166-2:BO, códigos INE-DPA (`01` a `09`)[^ine-dpa-deptos], capitales y URIs verificadas en Wikidata.

## Corrección de Identificadores Wikidata

A diferencia de la definición heredada anterior del repositorio (donde Chuquisaca repetía erróneamente el identificador de Santa Cruz `Q235106`), esta clasificación fija los QIDs verificados directamente contra Wikidata: **Chuquisaca (`1`) = `Q235110`** y **Santa Cruz (`7`) = `Q235106`**, junto con los identificadores verificados de los siete departamentos restantes.

## Vigencia, Contrato e Interoperabilidad

- Cada registro utiliza intervalos semiabiertos `[valid_from, valid_to)` iniciando en `2011-10-13` con `valid_to` vacío para códigos vigentes.
- El esquema técnico se declara en [departamentos_asfi.schema.json](departamentos_asfi.schema.json) y [datapackage.yaml](datapackage.yaml)[^cls-dp].
- Para cruces estrictos con otros paquetes del DataMesh boliviano (`datos-bo/ine-dpa`), utilícese el [crosswalk oficial ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md).
"""
    _write_text_lf(out_dir / "classifications" / "departamentos_asfi.md", _render_md_with_frontmatter(dep_fm, dep_body))

    # 2. classifications/tipos_entidad.md
    te_csv_sha, te_csv_bytes = contract_hashes["classifications/tipos_entidad.csv"]
    te_schema_sha, _ = contract_hashes["classifications/tipos_entidad.schema.json"]
    te_fm = {
        "type": "Classification",
        "title": "Tipos de Entidad Financiera Supervisada (ASFI)",
        "description": (
            f"Clasificación de {_fmt_int(m.tipo_ent_count)} "
            f"{_plural(m.tipo_ent_count, 'tipo', 'tipos')} de entidades financieras supervisadas por ASFI"
            f"{_format_code_range_plain_paren(m.tipo_ent_codes)} derivados del padrón de entidades."
        ),
        "resource": "/classifications/tipos_entidad.csv",
        "tags": ["TLP:CLEAR", "clasificacion", "tipos-entidad", "asfi"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "entidades-ds",
                "resource": "/datasets/entidades_mercado.md",
                "title": "Dataset entidades_mercado de ASFI Digital Bolivia",
            },
            {
                "id": "cls-dp",
                "resource": "/classifications/datapackage.yaml",
                "title": "Frictionless Data Package v2.0 de clasificaciones ASFI",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "Tipos de Entidad Financiera Supervisada (ASFI)",
                "en": "Supervised Financial Entity Types (ASFI)",
            },
            "metadata": [
                {
                    "path": "/classifications/datapackage.yaml",
                    "sha256": cls_dp_sha,
                    "standard": "datapackage/2.0",
                    "format": "yaml",
                    "license": "CC-BY-4.0",
                    "publisher": PUBLISHER_ASFI,
                }
            ],
            "contracts": [
                {
                    "path": "/classifications/tipos_entidad.schema.json",
                    "sha256": te_schema_sha,
                    "standard": "tableschema/2.0",
                    "format": "json",
                }
            ],
            "distributions": [
                {
                    "path": "/classifications/tipos_entidad.csv",
                    "sha256": te_csv_sha,
                    "media_type": "text/csv",
                    "format": "csv",
                    "byte_size": te_csv_bytes,
                }
            ],
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/entidades_mercado.md"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/variables/tipo_entidad_codigo.md"},
            ],
        },
    }
    if m.zero_paf_tipo_ent_codes:
        zero_te_line = (
            f"{_fmt_int(len(m.zero_paf_tipo_ent_codes))} "
            f"{_plural(len(m.zero_paf_tipo_ent_codes), 'categoría', 'categorías')} "
            f"({_format_code_list(m.zero_paf_tipo_ent_codes)}) "
            f"{_plural(len(m.zero_paf_tipo_ent_codes), 'agrupa', 'agrupan')} entidades supervisadas sin puntos físicos "
            "de atención propios; su presencia garantiza cobertura institucional completa."
        )
    else:
        zero_te_line = (
            "En el corte vigente todas las categorías tipológicas registradas cuentan con al menos un punto físico "
            "de atención; cualquier categoría sin PAF se preserva para garantizar cobertura institucional completa."
        )
    te_body = f"""# Tipos de Entidad Financiera Supervisada (ASFI)

Catálogo tabular externo ([tipos_entidad.csv](tipos_entidad.csv)) con `{_fmt_int(m.tipo_ent_count)}` {_plural(m.tipo_ent_count, "tipo", "tipos")} de entidades financieras supervisadas vigentes{_format_code_range_paren(m.tipo_ent_codes)} derivados determinísticamente del padrón [entidades_mercado](../datasets/entidades_mercado.md)[^entidades-ds].

## Uso Semántico y Contrato

- Vincula el código alfanumérico{_format_code_range_paren(m.tipo_ent_codes)} con su identificador entero `centidad_tipo` utilizado en [puntos de atención financiera](../datasets/puntos_atencion.md).
- {zero_te_line}
- Esquema y metadatos en [tipos_entidad.schema.json](tipos_entidad.schema.json) y [datapackage.yaml](datapackage.yaml)[^cls-dp].
"""
    _write_text_lf(out_dir / "classifications" / "tipos_entidad.md", _render_md_with_frontmatter(te_fm, te_body))

    # 3. classifications/grupos_paf.md
    gp_csv_sha, gp_csv_bytes = contract_hashes["classifications/grupos_paf.csv"]
    gp_schema_sha, _ = contract_hashes["classifications/grupos_paf.schema.json"]
    gp_fm = {
        "type": "Classification",
        "title": "Grupos Funcionales de Puntos de Atención (ASFI)",
        "description": (
            f"Clasificación superior de {_fmt_int(m.grupo_count)} "
            f"{_plural(m.grupo_count, 'grupo funcional', 'grupos funcionales')} de puntos de atención financiera "
            f"definidos por la ASFI{_format_code_list_plain_paren(m.grupo_codes)}."
        ),
        "resource": "/classifications/grupos_paf.csv",
        "tags": ["TLP:CLEAR", "clasificacion", "grupos-paf", "asfi"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "tipos-ds",
                "resource": "/datasets/tipos_punto_atencion.md",
                "title": "Dataset tipos_punto_atencion de ASFI Digital Bolivia",
            },
            {
                "id": "cls-dp",
                "resource": "/classifications/datapackage.yaml",
                "title": "Frictionless Data Package v2.0 de clasificaciones ASFI",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "Grupos Funcionales de Puntos de Atención (ASFI)",
                "en": "Functional Groups of Financial Access Points (ASFI)",
            },
            "metadata": [
                {
                    "path": "/classifications/datapackage.yaml",
                    "sha256": cls_dp_sha,
                    "standard": "datapackage/2.0",
                    "format": "yaml",
                    "license": "CC-BY-4.0",
                    "publisher": PUBLISHER_ASFI,
                }
            ],
            "contracts": [
                {
                    "path": "/classifications/grupos_paf.schema.json",
                    "sha256": gp_schema_sha,
                    "standard": "tableschema/2.0",
                    "format": "json",
                }
            ],
            "distributions": [
                {
                    "path": "/classifications/grupos_paf.csv",
                    "sha256": gp_csv_sha,
                    "media_type": "text/csv",
                    "format": "csv",
                    "byte_size": gp_csv_bytes,
                }
            ],
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/tipos_punto_atencion.md"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:narrower", "path": "/classifications/tipos_paf.md"},
                {"predicate": "skos:related", "path": "/variables/cgrupo.md"},
            ],
        },
    }
    gp_body = f"""# Grupos Funcionales de Puntos de Atención (ASFI)

Nivel jerárquico superior ([grupos_paf.csv](grupos_paf.csv)) que agrupa a los puntos de atención financiera en `{_fmt_int(m.grupo_count)}` {_plural(m.grupo_count, "código funcional oficial", "códigos funcionales oficiales")}{_format_code_list_paren(m.grupo_codes)} derivados de [tipos de punto de atención](../datasets/tipos_punto_atencion.md)[^tipos-ds].

## Estructura y Contrato

- Cada grupo funcional agrega uno o más subtipos declarados en la clasificación hija [subtipos PAF](tipos_paf.md).
- Este código coincide con el parámetro `cgrupo` de la [API pública ASFI Digital](../services/asfidigital_api.md) y gobierna la variable [cgrupo](../variables/cgrupo.md).
- Contrato tabular en [grupos_paf.schema.json](grupos_paf.schema.json) y [datapackage.yaml](datapackage.yaml)[^cls-dp].
"""
    _write_text_lf(out_dir / "classifications" / "grupos_paf.md", _render_md_with_frontmatter(gp_fm, gp_body))

    # 4. classifications/tipos_paf.md
    tp_csv_sha, tp_csv_bytes = contract_hashes["classifications/tipos_paf.csv"]
    tp_schema_sha, _ = contract_hashes["classifications/tipos_paf.schema.json"]
    tp_fm = {
        "type": "Classification",
        "title": "Subtipos de Punto de Atención Financiera (ASFI)",
        "description": (
            f"Clasificación detallada de {_fmt_int(m.tipo_paf_count)} "
            f"{_plural(m.tipo_paf_count, 'subtipo oficial', 'subtipos oficiales')} de puntos de atención financiera"
            f"{_format_code_range_plain_paren(m.tipo_paf_codes)} vinculados a su grupo funcional padre."
        ),
        "resource": "/classifications/tipos_paf.csv",
        "tags": ["TLP:CLEAR", "clasificacion", "tipos-paf", "asfi"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "tipos-ds",
                "resource": "/datasets/tipos_punto_atencion.md",
                "title": "Dataset tipos_punto_atencion de ASFI Digital Bolivia",
            },
            {
                "id": "cls-dp",
                "resource": "/classifications/datapackage.yaml",
                "title": "Frictionless Data Package v2.0 de clasificaciones ASFI",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "Subtipos de Punto de Atención Financiera (ASFI)",
                "en": "Financial Access Point Subtypes (ASFI)",
            },
            "metadata": [
                {
                    "path": "/classifications/datapackage.yaml",
                    "sha256": cls_dp_sha,
                    "standard": "datapackage/2.0",
                    "format": "yaml",
                    "license": "CC-BY-4.0",
                    "publisher": PUBLISHER_ASFI,
                }
            ],
            "contracts": [
                {
                    "path": "/classifications/tipos_paf.schema.json",
                    "sha256": tp_schema_sha,
                    "standard": "tableschema/2.0",
                    "format": "json",
                }
            ],
            "distributions": [
                {
                    "path": "/classifications/tipos_paf.csv",
                    "sha256": tp_csv_sha,
                    "media_type": "text/csv",
                    "format": "csv",
                    "byte_size": tp_csv_bytes,
                }
            ],
            "lineage": [
                {"relation": "prov:wasDerivedFrom", "path": "/datasets/tipos_punto_atencion.md"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:broader", "path": "/classifications/grupos_paf.md"},
                {"predicate": "skos:related", "path": "/variables/ctipo_sucursal.md"},
            ],
        },
    }
    tp_body = f"""# Subtipos de Punto de Atención Financiera (ASFI)

Nivel jerárquico detallado ([tipos_paf.csv](tipos_paf.csv)) con `{_fmt_int(m.tipo_paf_count)}` {_plural(m.tipo_paf_count, "código", "códigos")} de subtipo de punto de atención financiera{_format_code_range_paren(m.tipo_paf_codes)}, derivados de [tipos de punto de atención](../datasets/tipos_punto_atencion.md)[^tipos-ds].

## Relación Jerárquica y Contrato

- Cada registro vincula `code` con `parent_code` perteneciente a [grupos PAF](grupos_paf.md), constituyendo la referencia oficial de la variable [ctipo_sucursal](../variables/ctipo_sucursal.md).
- Contrato tabular en [tipos_paf.schema.json](tipos_paf.schema.json) y [datapackage.yaml](datapackage.yaml)[^cls-dp].
"""
    _write_text_lf(out_dir / "classifications" / "tipos_paf.md", _render_md_with_frontmatter(tp_fm, tp_body))

    # 5. crosswalks/departamentos_asfi_to_ine_dpa.md
    cw_dp_sha, _ = contract_hashes["crosswalks/datapackage.yaml"]
    cw_schema_sha, _ = contract_hashes["crosswalks/departamentos_asfi_to_ine_dpa.schema.json"]
    cw_csv_sha, cw_csv_bytes = contract_hashes["crosswalks/departamentos_asfi_to_ine_dpa.csv"]

    cw_fm = {
        "type": "Crosswalk",
        "title": "Correspondencia Oficial de Departamentos: ASFI (1..9) a INE-DPA (01..09)",
        "description": "Crosswalk oficial XKOS 1:1 que traduce la codificación departamental de un dígito de ASFI Digital hacia la División Político-Administrativa de Bolivia (datos-bo/ine-dpa).",
        "resource": "/crosswalks/departamentos_asfi_to_ine_dpa.csv",
        "tags": ["TLP:CLEAR", "crosswalk", "xkos", "ine-dpa", "departamentos", "bolivia"],
        "status": "draft",
        "generated": _base_generated(generated_at),
        "sources": [
            {
                "id": "asfi-deptos",
                "resource": "/classifications/departamentos_asfi.md",
                "title": "Clasificación de Departamentos de Bolivia (Codificación ASFI)",
            },
            {
                "id": "ine-dpa-deptos",
                "resource": INE_DPA_DEPARTAMENTOS_URI,
                "title": "datos-bo/ine-dpa — Departamentos de Bolivia (01..09)",
            },
            {
                "id": "regla-cw",
                "resource": CROSSWALK_RULE_REF,
                "title": "Regla de correspondencia departamental ASFI a INE-DPA",
            },
            {
                "id": "cw-dp",
                "resource": "/crosswalks/datapackage.yaml",
                "title": "Frictionless Data Package v2.0 de crosswalks ASFI",
            },
        ],
        "x-odkn": {
            "labels": {
                "es": "Correspondencia Oficial de Departamentos: ASFI a INE-DPA",
                "en": "Official Department Crosswalk: ASFI (1..9) to INE-DPA (01..09)",
            },
            "coverage": {
                "temporal": {
                    "start": f"{VALID_FROM_DATE}T00:00:00Z",
                },
                "spatial_bbox": BOLIVIA_SPATIAL_BBOX,
            },
            "metadata": [
                {
                    "path": "/crosswalks/datapackage.yaml",
                    "sha256": cw_dp_sha,
                    "standard": "datapackage/2.0",
                    "format": "yaml",
                    "license": "CC-BY-4.0",
                    "publisher": PUBLISHER_ASFI,
                }
            ],
            "contracts": [
                {
                    "path": "/crosswalks/departamentos_asfi_to_ine_dpa.schema.json",
                    "sha256": cw_schema_sha,
                    "standard": "tableschema/2.0",
                    "format": "json",
                }
            ],
            "distributions": [
                {
                    "path": "/crosswalks/departamentos_asfi_to_ine_dpa.csv",
                    "sha256": cw_csv_sha,
                    "media_type": "text/csv",
                    "format": "csv",
                    "byte_size": cw_csv_bytes,
                }
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/classifications/departamentos_asfi.md"},
                {"relation": "prov:used", "ref": "ine-dpa:departamentos"},
            ],
            "relations": [
                {"predicate": "skos:exactMatch", "ref": "ine-dpa:departamentos"},
                {"predicate": "skos:related", "path": CROSSWALK_RULE_REF},
                {"predicate": "skos:related", "ref": "wd:Q750"},
            ],
        },
    }
    cw_body = """# Correspondencia Oficial de Departamentos: ASFI (1..9) a INE-DPA (01..09)

Tabla de correspondencia independiente ([departamentos_asfi_to_ine_dpa.csv](departamentos_asfi_to_ine_dpa.csv)) que vincula de forma biyectiva (`1:1`) los códigos departamentales de un dígito utilizados por ASFI Digital[^asfi-deptos] con los códigos oficiales de dos dígitos (`01` a `09`) del paquete federado `datos-bo/ine-dpa`[^ine-dpa-deptos].

## Reglas de Integridad y Corrección Histórica de Wikidata

- **Intervalos y gobernanza:** cada fila declara vigencia semiabierta `[2011-10-13, )` y apunta mediante `rule_ref` a la regla de [correspondencia departamental ASFI a INE-DPA](../rules/correspondencia_departamentos_asfi_ine_dpa.md)[^regla-cw].
- **Corrección del error de `mesh.yml`:** el manifiesto heredado `mesh.yml` asignaba por error el identificador Wikidata de Santa Cruz (`Q235106`) tanto a Chuquisaca (`1`) como a Santa Cruz (`7`). En este paquete ODKN, la clasificación origen [departamentos ASFI](../classifications/departamentos_asfi.md) y este crosswalk corrigen definitivamente los QIDs verificados en Wikidata: **`Q235110` para Chuquisaca (`1` -> `01`)** y **`Q235106` para Santa Cruz (`7` -> `07`)**.
- **Seguridad en cruces DuckDB:** al consumir este archivo en SQL, léase siempre con `read_csv(..., header=true, all_varchar=true)` para preservar los ceros iniciales (`01`..`09`) y utilícese `LEFT JOIN` preservando explícitamente cualquier futura correspondencia `1:0`.

## Contrato de Plano 0

La definición formal de columnas, patrones y restricciones de la tabla de correspondencia se encuentra en [departamentos_asfi_to_ine_dpa.schema.json](departamentos_asfi_to_ine_dpa.schema.json) y [datapackage.yaml](datapackage.yaml)[^cw-dp].
"""
    _write_text_lf(
        out_dir / "crosswalks" / "departamentos_asfi_to_ine_dpa.md",
        _render_md_with_frontmatter(cw_fm, cw_body),
    )


def _build_variables(out_dir: Path, *, generated_at: str, metrics: BundleMetrics) -> None:
    """Write the 10 selective Variable concepts (strictly NO x-odkn.lineage and NO x-odkn.contracts)."""
    m = metrics
    if m.dedup_dropped > 0:
        dedup_var_sentence = (
            f"En el archivo crudo se detectaron `{_fmt_int(m.dedup_dropped)}` "
            f"{_plural(m.dedup_dropped, 'código duplicado', 'códigos duplicados')} "
            f"(`{_fmt_int(m.dedup_duplicate_rows)}` filas involucradas) producidos por el barrido de combinaciones de la API."
        )
    else:
        dedup_var_sentence = "En el archivo crudo no se detectaron códigos duplicados (`0` descartados)."

    q_ids_clause = f" ({_format_int_code_list(m.quarantined_ids)})" if m.quarantined_ids else ""

    variables_spec: list[dict[str, Any]] = [
        {
            "filename": "cod_departamento.md",
            "title": "Variable: cod_departamento",
            "description": "Código departamental ASFI de un dígito (1 a 9) almacenado como cadena para cruces deterministas con el crosswalk INE-DPA.",
            "resource": "/datasets/puntos_atencion.schema.json#/fields/cod_departamento",
            "tags": ["TLP:CLEAR", "variable", "territorio", "departamentos"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "cw-ine", "resource": "/crosswalks/departamentos_asfi_to_ine_dpa.md", "title": "Crosswalk ASFI a INE-DPA"},
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/departamentos_asfi.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/departamentos_asfi.md"},
                {"predicate": "skos:closeMatch", "ref": "ine-dpa:departamentos"},
                {"predicate": "skos:related", "path": "/crosswalks/departamentos_asfi_to_ine_dpa.md"},
                {"predicate": "skos:related", "ref": "wd:Q750"},
            ],
            "body": """# Variable: `cod_departamento`

Identifica el departamento de Bolivia donde opera un punto de atención financiera mediante el código de un dígito (`"1"` a `"9"`) definido en [departamentos ASFI](../classifications/departamentos_asfi.md) y enlazado al campo del contrato [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Reglas de Interoperabilidad

- Se serializa como cadena de texto (`VARCHAR`) en CSV y Parquet para evitar conversiones implícitas de tipo al ejecutar cruces en DuckDB (`all_varchar=true`).
- Para integrar indicadores con `datos-bo/ine-dpa` (`"01"` a `"09"`), empléese exclusivamente el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md)[^cw-ine] y la regla de [correspondencia departamental](../rules/correspondencia_departamentos_asfi_ine_dpa.md).
""",
        },
        {
            "filename": "codigo_paf.md",
            "title": "Variable: codigoPAF",
            "description": "Clave primaria única del punto de atención financiera en ASFI tras la deduplicación por clave compuesta.",
            "resource": "/datasets/puntos_atencion.schema.json#/fields/codigoPAF",
            "tags": ["TLP:CLEAR", "variable", "identificador", "paf"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "regla-dedup", "resource": "/rules/deduplicacion_codigo_paf.md", "title": "Regla de deduplicación de codigoPAF"},
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/datasets/puntos_atencion.md"},
                {"predicate": "skos:related", "path": "/rules/deduplicacion_codigo_paf.md"},
            ],
            "body": f"""# Variable: `codigoPAF`

Identificador numérico persistente asignado por ASFI a cada punto de atención financiera y declarado como clave primaria en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Garantía de Unicidad

{dedup_var_sentence} Tras aplicar la regla de [deduplicación por clave compuesta](../rules/deduplicacion_codigo_paf.md)[^regla-dedup], el conjunto [puntos_atencion](../datasets/puntos_atencion.md) contiene exactamente `{_fmt_int(m.paf_count)}` {_plural(m.paf_count, "valor único", "valores únicos")} sin nulos.
""",
        },
        {
            "filename": "codigo_entidad.md",
            "title": "Variable: codigoEntidad",
            "description": "Identificador oficial de la entidad financiera supervisada titular del punto de atención financiera.",
            "resource": "/datasets/puntos_atencion.schema.json#/fields/codigoEntidad",
            "tags": ["TLP:CLEAR", "variable", "entidad", "clave-foranea"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "ds-ent", "resource": "/datasets/entidades_mercado.md", "title": "Dataset entidades_mercado"},
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/datasets/entidades_mercado.md"},
                {"predicate": "skos:related", "path": "/rules/deduplicacion_codigo_paf.md"},
            ],
            "body": f"""# Variable: `codigoEntidad`

Clave foránea hacia `codEntidad` del catálogo [entidades del mercado](../datasets/entidades_mercado.md)[^ds-ent], definida en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Semántica y Prevalencia

Representa la entidad financiera oficialmente propietaria del PAF en el payload nativo de ASFI y prevalece sobre el parámetro de consulta `cod_entidad` durante la [deduplicación de codigoPAF](../rules/deduplicacion_codigo_paf.md). En el corte actual participan `{_fmt_int(m.ent_with_paf)}` {_plural(m.ent_with_paf, "entidad distinta", "entidades distintas")} de un padrón de `{_fmt_int(m.ent_count)}` supervisadas.
""",
        },
        {
            "filename": "ctipo_sucursal.md",
            "title": "Variable: ctipoSucursal",
            "description": (
                f"Código normalizado de subtipo de punto de atención financiera"
                f"{_format_code_range_plain_paren(m.tipo_paf_codes)} conforme a la clasificación tipos_paf."
            ),
            "resource": "/datasets/puntos_atencion.schema.json#/fields/ctipoSucursal",
            "tags": ["TLP:CLEAR", "variable", "tipos-paf", "normalizacion"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "cls-tipos", "resource": "/classifications/tipos_paf.md", "title": "Clasificación tipos_paf"},
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/tipos_paf.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/tipos_paf.md"},
                {"predicate": "skos:related", "path": "/rules/normalizacion_codigos_y_departamentos.md"},
            ],
            "body": """# Variable: `ctipoSucursal`

Código de subtipo de punto de atención financiera declarado en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf] y gobernado por la clasificación [subtipos PAF](../classifications/tipos_paf.md)[^cls-tipos].

## Normalización Aplicada

En los datos crudos de ASFI, este campo incluye espacios en blanco al final (por ejemplo `"S05 "`). La transformación aplica recorte sistemático (`strip()`) en todas las filas conforme a la regla de [normalización de códigos y departamentos](../rules/normalizacion_codigos_y_departamentos.md), garantizando coincidencia exacta con `tipos_punto_atencion.ccodigo`.
""",
        },
        {
            "filename": "cgrupo.md",
            "title": "Variable: cgrupo",
            "description": (
                f"Código del grupo funcional del punto de atención financiera"
                f"{_format_code_list_plain_paren(m.grupo_codes)} conforme a grupos_paf."
            ),
            "resource": "/datasets/puntos_atencion.schema.json#/fields/cgrupo",
            "tags": ["TLP:CLEAR", "variable", "grupos-paf"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "cls-grupos", "resource": "/classifications/grupos_paf.md", "title": "Clasificación grupos_paf"},
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/grupos_paf.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/grupos_paf.md"},
                {"predicate": "skos:related", "path": "/rules/deduplicacion_codigo_paf.md"},
            ],
            "body": f"""# Variable: `cgrupo`

Clasifica cada punto de atención financiera en uno de los `{_fmt_int(m.grupo_count)}` {_plural(m.grupo_count, "grupo funcional oficial declarado", "grupos funcionales oficiales declarados")} en [grupos PAF](../classifications/grupos_paf.md)[^cls-grupos] y especificados en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Consistencia con `ctipoSucursal`

Cada valor reconciliado de `cgrupo` coincide estrictamente con el grupo padre de `ctipoSucursal` en [tipos_punto_atencion](../datasets/tipos_punto_atencion.md), verificación utilizada como segunda condición de la regla de [deduplicación de codigoPAF](../rules/deduplicacion_codigo_paf.md).
""",
        },
        {
            "filename": "tipo_entidad_codigo.md",
            "title": "Variable: tipo_entidad_codigo",
            "description": (
                f"Código alfanumérico oficial del tipo de entidad financiera supervisada"
                f"{_format_code_range_plain_paren(m.tipo_ent_codes)} conforme a tipos_entidad."
            ),
            "resource": "/datasets/entidades_mercado.schema.json#/fields/tipo_entidad_codigo",
            "tags": ["TLP:CLEAR", "variable", "tipos-entidad"],
            "sources": [
                {"id": "schema-ent", "resource": "/datasets/entidades_mercado.schema.json", "title": "Esquema tabular de entidades_mercado"},
                {"id": "cls-te", "resource": "/classifications/tipos_entidad.md", "title": "Clasificación tipos_entidad"},
            ],
            "relations": [
                {"predicate": "dct:conformsTo", "path": "/classifications/tipos_entidad.md"},
                {"predicate": "skos:exactMatch", "path": "/classifications/tipos_entidad.md"},
                {"predicate": "skos:related", "path": "/rules/normalizacion_codigos_y_departamentos.md"},
            ],
            "body": f"""# Variable: `tipo_entidad_codigo`

Código tipológico alfanumérico{_format_code_range_paren(m.tipo_ent_codes)} definido en [entidades_mercado.schema.json](../datasets/entidades_mercado.schema.json)[^schema-ent] y alineado de manera exacta con la clasificación [tipos de entidad](../classifications/tipos_entidad.md)[^cls-te].

## Extracción Determinista

Se obtiene al descomponer el campo compuesto `tipoEntidad` del archivo crudo mediante evaluación segura de literales Python según la regla de [normalización de códigos y departamentos](../rules/normalizacion_codigos_y_departamentos.md), eliminando la necesidad de parsear diccionarios embebidos en tiempo de consulta.
""",
        },
        {
            "filename": "latitud.md",
            "title": "Variable: latitud",
            "description": "Latitud geográfica WGS84 reconciliada del punto de atención financiera tras la auditoría de signos invertidos.",
            "resource": "/datasets/puntos_atencion.schema.json#/fields/latitud",
            "tags": ["TLP:CLEAR", "variable", "geoespacial", "coordenadas"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "regla-geo", "resource": "/rules/reconciliacion_coordenadas_bolivia.md", "title": "Regla de reconciliación de coordenadas en Bolivia"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/rules/reconciliacion_coordenadas_bolivia.md"},
                {"predicate": "skos:related", "path": "/variables/coordenada_reparada.md"},
            ],
            "body": f"""# Variable: `latitud`

Coordenada de latitud en grados decimales WGS84 declarada en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Relación con el Valor Crudo y las Banderas de Calidad

- Para `{_fmt_int(m.repaired_count)}` {_plural(m.repaired_count, "registro", "registros")} con signos invertidos `(+lat, +lon)` detectados dentro del territorio boliviano, almacena `-latitud_raw` y marca [coordenada_reparada](coordenada_reparada.md) como verdadera.
- Para `{_fmt_int(m.quarantined_count)}` {_plural(m.quarantined_count, "registro", "registros")} en cuarentena (`coordenada_fuera_bolivia = true`), conserva el valor original sin invención de coordenadas y debe filtrarse en visualizaciones cartográficas conforme a la regla de [reconciliación de coordenadas](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo].
""",
        },
        {
            "filename": "longitud.md",
            "title": "Variable: longitud",
            "description": "Longitud geográfica WGS84 reconciliada del punto de atención financiera tras la auditoría de signos invertidos.",
            "resource": "/datasets/puntos_atencion.schema.json#/fields/longitud",
            "tags": ["TLP:CLEAR", "variable", "geoespacial", "coordenadas"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "regla-geo", "resource": "/rules/reconciliacion_coordenadas_bolivia.md", "title": "Regla de reconciliación de coordenadas en Bolivia"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/rules/reconciliacion_coordenadas_bolivia.md"},
                {"predicate": "skos:related", "path": "/variables/coordenada_reparada.md"},
            ],
            "body": f"""# Variable: `longitud`

Coordenada de longitud en grados decimales WGS84 declarada en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Relación con el Valor Crudo y las Banderas de Calidad

- Se empareja siempre con `longitud_raw`, [coordenada_reparada](coordenada_reparada.md) y [coordenada_fuera_bolivia](coordenada_fuera_bolivia.md) según la regla de [reconciliación de coordenadas en Bolivia](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo].
- Los `{_fmt_int(m.mappable_count)}` {_plural(m.mappable_count, "punto", "puntos")} con `coordenada_fuera_bolivia = false` se ubican estrictamente dentro de la caja delimitadora de Bolivia (`[-70.0, -57.0]` en longitud).
""",
        },
        {
            "filename": "coordenada_reparada.md",
            "title": "Variable: coordenada_reparada",
            "description": (
                f"Bandera booleana de auditoría que identifica {_fmt_int(m.repaired_count)} "
                f"{_plural(m.repaired_count, 'punto cuya coordenada', 'puntos cuya coordenada')} "
                "(+lat, +lon) fue reparada a (-lat, -lon)."
            ),
            "resource": "/datasets/puntos_atencion.schema.json#/fields/coordenada_reparada",
            "tags": ["TLP:CLEAR", "variable", "calidad", "geoespacial"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "regla-geo", "resource": "/rules/reconciliacion_coordenadas_bolivia.md", "title": "Regla de reconciliación de coordenadas en Bolivia"},
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/rules/reconciliacion_coordenadas_bolivia.md"},
                {"predicate": "skos:related", "path": "/variables/latitud.md"},
                {"predicate": "skos:related", "path": "/variables/longitud.md"},
            ],
            "body": f"""# Variable: `coordenada_reparada`

Indicador booleano declarado en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf] que marca con `true` los registros sometidos a reparación determinista de signo hemisférico.

## Trazabilidad

Se activa únicamente cuando `(latitud_raw, longitud_raw)` cae fuera de Bolivia y `(-latitud_raw, -longitud_raw)` cae dentro de la caja delimitadora oficial, conforme a la regla de [reconciliación de coordenadas en Bolivia](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo]. En el corte actual registra exactamente `{_fmt_int(m.repaired_count)}` {_plural(m.repaired_count, "fila verdadera", "filas verdaderas")}.
""",
        },
        {
            "filename": "coordenada_fuera_bolivia.md",
            "title": "Variable: coordenada_fuera_bolivia",
            "description": (
                f"Bandera booleana de cuarentena geoespacial para {_fmt_int(m.quarantined_count)} "
                f"{_plural(m.quarantined_count, 'punto cuyas coordenadas permanecen', 'puntos cuyas coordenadas permanecen')} "
                "fuera de Bolivia sin borrar filas."
            ),
            "resource": "/datasets/puntos_atencion.schema.json#/fields/coordenada_fuera_bolivia",
            "tags": ["TLP:CLEAR", "variable", "calidad", "geoespacial", "cuarentena"],
            "sources": [
                {"id": "schema-paf", "resource": "/datasets/puntos_atencion.schema.json", "title": "Esquema tabular de puntos_atencion"},
                {"id": "regla-geo", "resource": "/rules/reconciliacion_coordenadas_bolivia.md", "title": "Regla de reconciliación de coordenadas en Bolivia"},
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/rules/reconciliacion_coordenadas_bolivia.md"},
                {"predicate": "skos:related", "path": "/variables/latitud.md"},
                {"predicate": "skos:related", "path": "/variables/longitud.md"},
            ],
            "body": f"""# Variable: `coordenada_fuera_bolivia`

Indicador booleano declarado en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf] que aísla en cuarentena geoespacial los puntos cuyas coordenadas reportadas por ASFI no corresponden al territorio de Bolivia ni admiten reparación por inversión de signos.

## Uso Analítico y Cartográfico

- En el corte vigente marca `{_fmt_int(m.quarantined_count)}` {_plural(m.quarantined_count, "punto", "puntos")}{q_ids_clause}, los cuales se conservan en las distribuciones tabulares (CSV y Parquet) para preservar la cuenta total de `{_fmt_int(m.paf_count)}` PAFs y se excluyen de la capa cartográfica GeoJSON (`{_fmt_int(m.mappable_count)}` {_plural(m.mappable_count, "geometría", "geometrías")}) conforme a la regla de [reconciliación de coordenadas en Bolivia](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo].
""",
        },
    ]

    for spec in variables_spec:
        fm = {
            "type": "Variable",
            "title": spec["title"],
            "description": spec["description"],
            "resource": spec["resource"],
            "tags": spec["tags"],
            "status": "draft",
            "generated": _base_generated(generated_at),
            "sources": spec["sources"],
            "x-odkn": {
                "relations": spec["relations"],
            },
        }
        _write_text_lf(out_dir / "variables" / spec["filename"], _render_md_with_frontmatter(fm, spec["body"]))


def _build_rules(out_dir: Path, *, generated_at: str, metrics: BundleMetrics) -> None:
    """Write the 4 Rule concepts (strictly NO x-odkn.lineage and NO x-odkn.contracts)."""
    m = metrics
    q_ids_clause = f" ({_format_int_code_list(m.quarantined_ids)})" if m.quarantined_ids else ""

    rules_spec: list[dict[str, Any]] = [
        {
            "filename": "deduplicacion_codigo_paf.md",
            "title": "Regla de Deduplicación Compuesta de codigoPAF",
            "description": (
                f"Criterio determinista que resuelve {_fmt_int(m.dedup_dropped)} "
                f"{_plural(m.dedup_dropped, 'duplicado', 'duplicados')} de codigoPAF conservando "
                "el registro consistente con codigoEntidad y el grupo funcional oficial."
            ),
            "tags": ["TLP:CLEAR", "regla", "calidad", "deduplicacion"],
            "sources": [
                {"id": "ds-paf", "resource": "/datasets/puntos_atencion.md", "title": "Dataset puntos_atencion"},
                {"id": "ds-tipos", "resource": "/datasets/tipos_punto_atencion.md", "title": "Dataset tipos_punto_atencion"},
                {"id": "svc-api", "resource": "/services/asfidigital_api.md", "title": "API Pública ASFI Digital"},
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/datasets/puntos_atencion.md"},
                {"predicate": "skos:related", "path": "/variables/codigo_paf.md"},
                {"predicate": "skos:related", "path": "/variables/codigo_entidad.md"},
                {"predicate": "skos:related", "path": "/variables/cgrupo.md"},
            ],
            "body": f"""# Regla de Deduplicación Compuesta de `codigoPAF`

Durante la extracción por combinaciones de parámetros (`cod_departamento`, `cod_entidad`, `cgrupo`) desde la [API pública ASFI Digital](../services/asfidigital_api.md)[^svc-api], ciertos puntos de atención aparecen devueltos bajo un parámetro de consulta que no coincide con su entidad o grupo real, generando `{_fmt_int(m.dedup_dropped)}` {_plural(m.dedup_dropped, "duplicado", "duplicados")} en el snapshot crudo (`{_fmt_int(m.paf_raw_count)}` filas para `{_fmt_int(m.paf_count)}` PAFs únicos)[^ds-paf].

## Criterio Determinista

Para cada grupo de filas que comparten el mismo `codigoPAF`, se conserva exactamente la fila que satisface simultáneamente:

1. `codigoEntidad == cod_entidad` (coincidencia entre el titular oficial del payload y la entidad consultada).
2. `cgrupo == tipos_punto_atencion[ctipoSucursal.strip()].cgrupo` (coincidencia entre el grupo funcional del registro y el grupo normativo del subtipo en [tipos de punto de atención](../datasets/tipos_punto_atencion.md)[^ds-tipos]).

## Resultado Auditado

- Filas crudas de entrada: `{_fmt_int(m.paf_raw_count)}`.
- Filas únicas retenidas: `{_fmt_int(m.paf_count)}`.
- Duplicados descartados y auditados en `data/processed/reconciliation_report.json`: `{_fmt_int(m.dedup_dropped)}` (`{_fmt_int(m.dedup_ties)}` empates, `{_fmt_int(m.dedup_remaining_mismatches)}` inconsistencias residuales).
""",
        },
        {
            "filename": "reconciliacion_coordenadas_bolivia.md",
            "title": "Regla de Reconciliación y Cuarentena Geoespacial (Bolivia)",
            "description": "Política auditable de preservación de coordenadas crudas, reparación determinista de signos invertidos y cuarentena de puntos fuera de Bolivia.",
            "tags": ["TLP:CLEAR", "regla", "calidad", "geoespacial", "bolivia"],
            "sources": [
                {"id": "ds-paf", "resource": "/datasets/puntos_atencion.md", "title": "Dataset puntos_atencion"},
                {"id": "var-rep", "resource": "/variables/coordenada_reparada.md", "title": "Variable coordenada_reparada"},
                {"id": "var-out", "resource": "/variables/coordenada_fuera_bolivia.md", "title": "Variable coordenada_fuera_bolivia"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/datasets/puntos_atencion.md"},
                {"predicate": "skos:related", "path": "/variables/latitud.md"},
                {"predicate": "skos:related", "path": "/variables/longitud.md"},
                {"predicate": "skos:related", "path": "/variables/coordenada_reparada.md"},
                {"predicate": "skos:related", "path": "/variables/coordenada_fuera_bolivia.md"},
            ],
            "body": f"""# Regla de Reconciliación y Cuarentena Geoespacial (Bolivia)

Todo punto de atención en [puntos de atención financiera](../datasets/puntos_atencion.md)[^ds-paf] preserva íntegras sus coordenadas originales (`latitud_raw`, `longitud_raw`) y se evalúa frente a la envolvente geográfica de Bolivia (`latitud in [-23.0, -9.5]`, `longitud in [-70.0, -57.0]`, WGS84).

## Reglas de Clasificación

1. **Coordenada nativa válida (`{_fmt_int(m.native_valid_count)}` {_plural(m.native_valid_count, "fila", "filas")}):** `(latitud_raw, longitud_raw)` cae dentro de la envolvente; se conserva intacta con `coordenada_reparada = false` y `coordenada_fuera_bolivia = false`.
2. **Reparación determinista de signos (`{_fmt_int(m.repaired_count)}` {_plural(m.repaired_count, "fila", "filas")}):** cuando `(latitud_raw, longitud_raw)` cae fuera de Bolivia pero `(-latitud_raw, -longitud_raw)` cae dentro de la envolvente, se asignan los signos negativos correspondientes y se activa [coordenada_reparada](../variables/coordenada_reparada.md) (`true`)[^var-rep].
3. **Cuarentena geoespacial sin borrado (`{_fmt_int(m.quarantined_count)}` {_plural(m.quarantined_count, "fila", "filas")}):** cuando ni `(lat, lon)` ni `(-lat, -lon)` pertenecen a Bolivia{q_ids_clause}, la fila se conserva en CSV y Parquet con [coordenada_fuera_bolivia](../variables/coordenada_fuera_bolivia.md) (`true`)[^var-out] y se excluye de la capa cartográfica GeoJSON (`{_fmt_int(m.mappable_count)}` {_plural(m.mappable_count, "geometría mapeable", "geometrías mapeables")}).
""",
        },
        {
            "filename": "normalizacion_codigos_y_departamentos.md",
            "title": "Regla de Normalización de Códigos, Departamentos y Textos",
            "description": "Procedimiento reproducible de recorte de espacios, corrección ortográfica de Potosí, descomposición de tipoEntidad y exclusión de HTML crudo.",
            "tags": ["TLP:CLEAR", "regla", "normalizacion", "calidad"],
            "sources": [
                {"id": "ds-paf", "resource": "/datasets/puntos_atencion.md", "title": "Dataset puntos_atencion"},
                {"id": "ds-ent", "resource": "/datasets/entidades_mercado.md", "title": "Dataset entidades_mercado"},
            ],
            "relations": [
                {"predicate": "skos:related", "path": "/datasets/puntos_atencion.md"},
                {"predicate": "skos:related", "path": "/datasets/entidades_mercado.md"},
                {"predicate": "skos:related", "path": "/variables/ctipo_sucursal.md"},
                {"predicate": "skos:related", "path": "/variables/tipo_entidad_codigo.md"},
            ],
            "body": f"""# Regla de Normalización de Códigos, Departamentos y Textos

Esta regla estandariza los atributos textuales y codificados de [puntos_atencion](../datasets/puntos_atencion.md)[^ds-paf] y [entidades_mercado](../datasets/entidades_mercado.md)[^ds-ent] manteniendo trazabilidad completa respecto de los archivos inmutables en `data/raw/`.

## Transformaciones Deterministas

- **Recorte de espacios finales:** limpieza de `ctipoSucursal` (`{_fmt_int(m.ctipo_trimmed_count)}` filas), `tentidadSigla` (`{_fmt_int(m.tentidad_sigla_trimmed_count)}` filas) y `entidades_mercado.sigla` (`{_fmt_int(m.entidades_sigla_trimmed_count)}` filas).
- **Normalización ortográfica departamental:** reemplazo de `"Potosi"` por `"Potosí"` en `{_fmt_int(m.potosi_norm_count)}` {_plural(m.potosi_norm_count, "fila", "filas")} preservando la columna original `departamento_raw`.
- **Descomposición tipada de `tipoEntidad`:** extracción segura vía `ast.literal_eval()` de los 5 atributos tipados (`tipo_entidad_codigo`, `centidad_tipo`, `tipo_entidad_nombre`, `tipo_entidad_estado`, `tipo_entidad_vigente`) en `{_fmt_int(m.ent_count)}` {_plural(m.ent_count, "entidad", "entidades")}.
- **Higiene de codificación y exclusión de HTML:** remoción del campo `contenidoHTML` de las salidas procesadas (eliminando `{_fmt_int(m.embedded_crlf_count)}` {_plural(m.embedded_crlf_count, "salto CRLF embebido", "saltos CRLF embebidos")}) conservando `html_direccion`, `html_telefono`, `html_horarios_json` y `slug_paf` en CSV UTF-8 sin BOM con terminación LF.
""",
        },
        {
            "filename": "correspondencia_departamentos_asfi_ine_dpa.md",
            "title": "Regla de Correspondencia Departamental ASFI a INE-DPA",
            "description": "Norma de correspondencia biyectiva 1:1 entre los códigos departamentales ASFI (1..9) y la División Político-Administrativa INE-DPA (01..09).",
            "tags": ["TLP:CLEAR", "regla", "crosswalk", "ine-dpa", "departamentos"],
            "sources": [
                {"id": "cw-ine", "resource": "/crosswalks/departamentos_asfi_to_ine_dpa.md", "title": "Crosswalk departamentos_asfi_to_ine_dpa"},
                {"id": "cls-dep", "resource": "/classifications/departamentos_asfi.md", "title": "Clasificación departamentos_asfi"},
                {"id": "ine-dpa", "resource": INE_DPA_DEPARTAMENTOS_URI, "title": "datos-bo/ine-dpa — Departamentos de Bolivia"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/crosswalks/departamentos_asfi_to_ine_dpa.md"},
                {"predicate": "skos:related", "path": "/classifications/departamentos_asfi.md"},
                {"predicate": "skos:related", "path": "/variables/cod_departamento.md"},
                {"predicate": "skos:related", "ref": "ine-dpa:departamentos"},
            ],
            "body": """# Regla de Correspondencia Departamental ASFI a INE-DPA

Define la correspondencia oficial aplicada en el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md)[^cw-ine] para traducir la codificación territorial de ASFI Digital[^cls-dep] al estándar nacional `datos-bo/ine-dpa`[^ine-dpa].

## Especificación de la Correspondencia

- **Regla de mapeo (`1:1`):** los 9 códigos departamentales ASFI (`"1"` a `"9"`) siguen el mismo orden administrativo histórico que los códigos de dos dígitos del INE (`"01"` Chuquisaca a `"09"` Pando), correspondiendo a relleno con cero a la izquierda (`LPAD(source_code, 2, '0')`).
- **Vigencia semiabierta:** cada correspondencia inicia en `2011-10-13` (primer registro de modificación observado en el corte ASFI) con `valid_to` vacío.
- **Identificadores Wikidata corregidos:** valida `Q235110` para Chuquisaca (`1` -> `01`) y `Q235106` para Santa Cruz (`7` -> `07`), corrigiendo el duplicado heredado de `mesh.yml`.
- **Seguridad de unión (`strict`):** todo cómputo SQL debe cargar ambos CSV con `all_varchar=true` y unir mediante `LEFT JOIN`, preservando explícitamente cualquier eventual código `1:0` o no mapeado bajo una etiqueta `UNMAPPED`.
""",
        },
    ]

    for spec in rules_spec:
        fm = {
            "type": "Rule",
            "title": spec["title"],
            "description": spec["description"],
            "tags": spec["tags"],
            "status": "draft",
            "generated": _base_generated(generated_at),
            "sources": spec["sources"],
            "x-odkn": {
                "relations": spec["relations"],
            },
        }
        _write_text_lf(out_dir / "rules" / spec["filename"], _render_md_with_frontmatter(fm, spec["body"]))


def _build_computations(out_dir: Path, *, generated_at: str, metrics: BundleMetrics) -> None:
    """Write the 3 DuckDB Attested Computation concepts (OKF §10 compliant)."""
    m = metrics
    zero_paf_types_clause = (
        f", incluyendo {_fmt_int(len(m.zero_paf_tipo_ent_codes))} "
        f"{_plural(len(m.zero_paf_tipo_ent_codes), 'tipo sin PAF', 'tipos sin PAF')} "
        f"({_format_code_list(m.zero_paf_tipo_ent_codes)})"
        if m.zero_paf_tipo_ent_codes
        else ""
    )

    computations_spec: list[dict[str, Any]] = [
        {
            "filename": "cobertura_paf_por_departamento_ine.md",
            "title": "Cobertura de Puntos de Atención Financiera por Departamento (INE-DPA)",
            "description": (
                f"Cómputo DuckDB que agrega {_fmt_int(m.paf_count)} "
                f"{_plural(m.paf_count, 'punto', 'puntos')} de atención financiera por código departamental "
                "oficial INE-DPA (01..09) preservando explícitamente códigos 1:0."
            ),
            "tags": ["TLP:CLEAR", "computo", "duckdb", "ine-dpa", "cobertura"],
            "parameters": [
                {
                    "name": "fecha_corte",
                    "type": "date",
                    "required": True,
                    "default": m.snapshot_date,
                    "description": "Fecha de corte ISO (YYYY-MM-DD) para evaluar la vigencia [valid_from, valid_to) del crosswalk ASFI a INE-DPA.",
                },
                {
                    "name": "cgrupo_filtro",
                    "type": "string",
                    "required": True,
                    "default": "ALL",
                    "description": "Código de grupo funcional PAF (AF, AM, CA, OC, OE, SU, VC) o 'ALL' para incluir todos los grupos.",
                },
            ],
            "sources": [
                {"id": "ds-paf", "resource": "/datasets/puntos_atencion.md", "title": "Dataset puntos_atencion"},
                {"id": "cw-ine", "resource": "/crosswalks/departamentos_asfi_to_ine_dpa.md", "title": "Crosswalk departamentos_asfi_to_ine_dpa"},
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/datasets/puntos_atencion.md"},
                {"relation": "prov:used", "path": "/crosswalks/departamentos_asfi_to_ine_dpa.md"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/rules/correspondencia_departamentos_asfi_ine_dpa.md"},
            ],
            "intro": f"""# Cobertura de Puntos de Atención Financiera por Departamento (INE-DPA)

Calcula la distribución departamental de puntos de atención financiera a partir de [puntos_atencion](../datasets/puntos_atencion.md)[^ds-paf], traducida a códigos oficiales de dos dígitos `datos-bo/ine-dpa` mediante el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md)[^cw-ine].

## Garantías de Ejecución

- Ejecutable desde el directorio raíz del paquete (`knowledge/`) en DuckDB con `all_varchar=true` para conservar los ceros iniciales (`01`..`09`).
- Emplea `LEFT JOIN` y preserva explícitamente cualquier código sin destino (`1:0` -> `'UNMAPPED_1_0'`, ausente -> `'UNMAPPED'`) sin descartar filas.
- Con `$fecha_corte = '{m.snapshot_date}'` y `$cgrupo_filtro = 'ALL'`, totaliza `{_fmt_int(m.paf_count)}` PAFs (`{_fmt_int(m.mappable_count)}` mapeables, `{_fmt_int(m.repaired_count)}` reparados, `{_fmt_int(m.quarantined_count)}` en cuarentena) distribuidos en `{_fmt_int(m.active_depto_count)}` {_plural(m.active_depto_count, "departamento", "departamentos")}.
""",
            "sql": """WITH cw_vigente AS (
  SELECT
    source_code,
    target_code,
    cardinality
  FROM read_csv('crosswalks/departamentos_asfi_to_ine_dpa.csv', header=true, all_varchar=true)
  WHERE CAST(valid_from AS DATE) <= CAST($fecha_corte AS DATE)
    AND (NULLIF(TRIM(COALESCE(valid_to, '')), '') IS NULL
         OR CAST(valid_to AS DATE) > CAST($fecha_corte AS DATE))
)
SELECT
  COALESCE(
    NULLIF(TRIM(c.target_code), ''),
    CASE
      WHEN c.cardinality = '1:0' THEN 'UNMAPPED_1_0'
      ELSE 'UNMAPPED'
    END
  ) AS codigo_ine,
  p.cod_departamento AS codigo_asfi,
  p.departamento,
  COUNT(*) AS total_paf,
  SUM(CASE WHEN p.coordenada_fuera_bolivia = 'false' THEN 1 ELSE 0 END) AS paf_georreferenciados_bolivia,
  SUM(CASE WHEN p.coordenada_reparada = 'true' THEN 1 ELSE 0 END) AS paf_coordenada_reparada,
  SUM(CASE WHEN p.coordenada_fuera_bolivia = 'true' THEN 1 ELSE 0 END) AS paf_fuera_bolivia,
  COUNT(DISTINCT p.codigoEntidad) AS entidades_activas
FROM read_csv('datasets/puntos_atencion.csv', header=true, all_varchar=true) AS p
LEFT JOIN cw_vigente AS c
  ON p.cod_departamento = c.source_code
WHERE ($cgrupo_filtro = 'ALL' OR p.cgrupo = $cgrupo_filtro)
GROUP BY 1, 2, 3
ORDER BY total_paf DESC, codigo_ine ASC;""",
        },
        {
            "filename": "concentracion_entidades_por_tipo.md",
            "title": "Concentración de Entidades y Puntos de Atención por Tipo de Entidad",
            "description": (
                f"Cómputo DuckDB que cruza {_fmt_int(m.ent_count)} "
                f"{_plural(m.ent_count, 'entidad supervisada', 'entidades supervisadas')} con sus puntos de atención "
                f"mediante LEFT JOIN preservando {_fmt_int(m.ent_without_paf)} "
                f"{_plural(m.ent_without_paf, 'entidad', 'entidades')} sin PAF."
            ),
            "tags": ["TLP:CLEAR", "computo", "duckdb", "entidades", "concentracion"],
            "parameters": [
                {
                    "name": "solo_vigentes",
                    "type": "boolean",
                    "required": True,
                    "default": True,
                    "description": "Si es true, filtra únicamente tipos de entidad con tipo_entidad_vigente = 'true'.",
                },
            ],
            "sources": [
                {"id": "ds-ent", "resource": "/datasets/entidades_mercado.md", "title": "Dataset entidades_mercado"},
                {"id": "ds-paf", "resource": "/datasets/puntos_atencion.md", "title": "Dataset puntos_atencion"},
                {"id": "cls-te", "resource": "/classifications/tipos_entidad.md", "title": "Clasificación tipos_entidad"},
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/datasets/entidades_mercado.md"},
                {"relation": "prov:used", "path": "/datasets/puntos_atencion.md"},
                {"relation": "prov:used", "path": "/classifications/tipos_entidad.md"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/variables/tipo_entidad_codigo.md"},
            ],
            "intro": f"""# Concentración de Entidades y Puntos de Atención por Tipo de Entidad

Mide la participación de cada categoría de [tipos de entidad](../classifications/tipos_entidad.md)[^cls-te] en la red física de [puntos de atención financiera](../datasets/puntos_atencion.md)[^ds-paf], tomando como universo base `{_fmt_int(m.ent_count)}` {_plural(m.ent_count, "entidad supervisada", "entidades supervisadas")} en [entidades_mercado](../datasets/entidades_mercado.md)[^ds-ent].

## Garantías de Ejecución

- Utiliza `LEFT JOIN` sobre el padrón completo de entidades para preservar explícitamente `{_fmt_int(m.ent_without_paf)}` {_plural(m.ent_without_paf, "entidad", "entidades")} sin puntos físicos (`entidades_sin_paf`){zero_paf_types_clause}.
- Con `$solo_vigentes = true`, retorna `{_fmt_int(m.vigente_tipo_ent_count)}` {_plural(m.vigente_tipo_ent_count, "fila", "filas")} sumando `{_fmt_int(m.vigente_ent_count)}` entidades registradas, `{_fmt_int(m.vigente_ent_with_paf)}` con PAF, `{_fmt_int(m.vigente_ent_without_paf)}` sin PAF, `{_fmt_int(m.vigente_paf_count)}` PAFs totales y `{_fmt_int(m.vigente_atm_count)}` cajeros automáticos.
""",
            "sql": """WITH paf_por_entidad AS (
  SELECT
    codigoEntidad,
    COUNT(*) AS total_paf,
    COUNT(DISTINCT cod_departamento) AS departamentos_con_cobertura,
    SUM(CASE WHEN cgrupo = 'CA' THEN 1 ELSE 0 END) AS total_cajeros
  FROM read_csv('datasets/puntos_atencion.csv', header=true, all_varchar=true)
  GROUP BY codigoEntidad
),
agregado AS (
  SELECT
    COALESCE(NULLIF(TRIM(e.tipo_entidad_codigo), ''), 'UNMAPPED') AS tipo_entidad_codigo,
    e.centidad_tipo,
    e.tipo_entidad_nombre,
    COUNT(*) AS entidades_registradas,
    SUM(CASE WHEN COALESCE(p.total_paf, 0) > 0 THEN 1 ELSE 0 END) AS entidades_con_paf,
    SUM(CASE WHEN COALESCE(p.total_paf, 0) = 0 THEN 1 ELSE 0 END) AS entidades_sin_paf,
    COALESCE(SUM(p.total_paf), 0) AS total_paf,
    COALESCE(SUM(p.total_cajeros), 0) AS total_cajeros
  FROM read_csv('datasets/entidades_mercado.csv', header=true, all_varchar=true) AS e
  LEFT JOIN paf_por_entidad AS p
    ON e.codEntidad = p.codigoEntidad
  WHERE (NOT $solo_vigentes OR e.tipo_entidad_vigente = 'true')
  GROUP BY 1, 2, 3
)
SELECT
  tipo_entidad_codigo,
  centidad_tipo,
  tipo_entidad_nombre,
  entidades_registradas,
  entidades_con_paf,
  entidades_sin_paf,
  total_paf,
  total_cajeros,
  ROUND(100.0 * total_paf / NULLIF(SUM(total_paf) OVER (), 0), 2) AS participacion_paf_pct
FROM agregado
ORDER BY total_paf DESC, entidades_registradas DESC, CAST(centidad_tipo AS INTEGER) ASC;""",
        },
        {
            "filename": "auditoria_calidad_geoespacial.md",
            "title": "Auditoría de Calidad Geoespacial y Normalización por Departamento",
            "description": "Cómputo DuckDB que desglosa coordenadas nativas válidas, signos reparados, cuarentena fuera de Bolivia, normalizaciones de Potosí y teléfonos faltantes por departamento INE-DPA.",
            "tags": ["TLP:CLEAR", "computo", "duckdb", "calidad", "geoespacial"],
            "parameters": [
                {
                    "name": "fecha_corte",
                    "type": "date",
                    "required": True,
                    "default": m.snapshot_date,
                    "description": "Fecha de corte ISO (YYYY-MM-DD) para resolver el crosswalk vigente ASFI a INE-DPA.",
                },
                {
                    "name": "codigo_territorial_filtro",
                    "type": "string",
                    "required": True,
                    "default": "ALL",
                    "description": "Código departamental INE-DPA ('01'..'09') o 'ALL' para los 9 departamentos.",
                },
            ],
            "sources": [
                {"id": "ds-paf", "resource": "/datasets/puntos_atencion.md", "title": "Dataset puntos_atencion"},
                {"id": "cw-ine", "resource": "/crosswalks/departamentos_asfi_to_ine_dpa.md", "title": "Crosswalk departamentos_asfi_to_ine_dpa"},
                {"id": "regla-geo", "resource": "/rules/reconciliacion_coordenadas_bolivia.md", "title": "Regla de reconciliación de coordenadas en Bolivia"},
            ],
            "lineage": [
                {"relation": "prov:used", "path": "/datasets/puntos_atencion.md"},
                {"relation": "prov:used", "path": "/crosswalks/departamentos_asfi_to_ine_dpa.md"},
            ],
            "relations": [
                {"predicate": "skos:related", "ref": "wd:Q750"},
                {"predicate": "skos:related", "path": "/rules/reconciliacion_coordenadas_bolivia.md"},
                {"predicate": "skos:related", "path": "/rules/normalizacion_codigos_y_departamentos.md"},
            ],
            "intro": f"""# Auditoría de Calidad Geoespacial y Normalización por Departamento

Cuantifica de manera reproducible las banderas de reconciliación definidas en la regla de [reconciliación de coordenadas en Bolivia](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo] sobre [puntos_atencion](../datasets/puntos_atencion.md)[^ds-paf], agrupadas por código oficial INE-DPA mediante el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md)[^cw-ine].

## Garantías de Ejecución

- Trata de forma segura celdas vacías como `NULL` en DuckDB mediante `NULLIF(TRIM(COALESCE(..., '')), '') IS NULL`.
- Preserva explícitamente correspondencias `1:0` (`UNMAPPED_1_0`) o no mapeadas (`UNMAPPED`) mediante `LEFT JOIN`.
- Con `$fecha_corte = '{m.snapshot_date}'` y `$codigo_territorial_filtro = 'ALL'`, verifica `{_fmt_int(m.native_valid_count)}` nativas válidas, `{_fmt_int(m.repaired_count)}` signos reparados, `{_fmt_int(m.quarantined_count)}` en cuarentena, `{_fmt_int(m.potosi_norm_count)}` normalizaciones de Potosí y `{_fmt_int(m.missing_phone_count)}` registros sin teléfono.
""",
            "sql": """WITH cw_vigente AS (
  SELECT
    source_code,
    target_code,
    cardinality
  FROM read_csv('crosswalks/departamentos_asfi_to_ine_dpa.csv', header=true, all_varchar=true)
  WHERE CAST(valid_from AS DATE) <= CAST($fecha_corte AS DATE)
    AND (NULLIF(TRIM(COALESCE(valid_to, '')), '') IS NULL
         OR CAST(valid_to AS DATE) > CAST($fecha_corte AS DATE))
)
SELECT
  COALESCE(
    NULLIF(TRIM(c.target_code), ''),
    CASE
      WHEN c.cardinality = '1:0' THEN 'UNMAPPED_1_0'
      ELSE 'UNMAPPED'
    END
  ) AS codigo_ine,
  p.cod_departamento AS codigo_asfi,
  p.departamento,
  COUNT(*) AS total_paf,
  SUM(CASE WHEN p.coordenada_reparada = 'false' AND p.coordenada_fuera_bolivia = 'false' THEN 1 ELSE 0 END) AS nativa_valida,
  SUM(CASE WHEN p.coordenada_reparada = 'true' THEN 1 ELSE 0 END) AS signo_reparado,
  SUM(CASE WHEN p.coordenada_fuera_bolivia = 'true' THEN 1 ELSE 0 END) AS fuera_bolivia_cuarentena,
  SUM(CASE WHEN p.departamento_raw <> p.departamento THEN 1 ELSE 0 END) AS departamento_normalizado,
  SUM(CASE WHEN NULLIF(TRIM(COALESCE(p.html_telefono, '')), '') IS NULL THEN 1 ELSE 0 END) AS sin_telefono,
  ROUND(100.0 * SUM(CASE WHEN p.coordenada_fuera_bolivia = 'false' THEN 1 ELSE 0 END) / NULLIF(COUNT(*), 0), 2) AS cobertura_mapa_pct
FROM read_csv('datasets/puntos_atencion.csv', header=true, all_varchar=true) AS p
LEFT JOIN cw_vigente AS c
  ON p.cod_departamento = c.source_code
WHERE ($codigo_territorial_filtro = 'ALL' OR COALESCE(NULLIF(TRIM(c.target_code), ''), CASE WHEN c.cardinality = '1:0' THEN 'UNMAPPED_1_0' ELSE 'UNMAPPED' END) = $codigo_territorial_filtro)
GROUP BY 1, 2, 3
ORDER BY codigo_ine ASC;""",
        },
    ]

    for spec in computations_spec:
        fm = {
            "type": "Attested Computation",
            "title": spec["title"],
            "description": spec["description"],
            "tags": spec["tags"],
            "status": "draft",
            "generated": _base_generated(generated_at),
            "runtime": "duckdb",
            "parameters": spec["parameters"],
            "sources": spec["sources"],
            "x-odkn": {
                "lineage": spec["lineage"],
                "relations": spec["relations"],
            },
        }
        body = f"{spec['intro'].strip()}\n\n# Computation\n\n```sql\n{spec['sql'].strip()}\n```\n"
        _write_text_lf(
            out_dir / "computations" / spec["filename"],
            _render_md_with_frontmatter(fm, body),
        )


def _build_navigation_files(
    out_dir: Path,
    *,
    generated_at: str,
    metrics: BundleMetrics,
) -> None:
    """Write root index.md (with frontmatter), log.md (no frontmatter), and 7 subdir index.md (no frontmatter)."""
    log_date = generated_at[:10]
    m = metrics

    root_fm = {
        "okf_version": "0.3",
        "title": "Puntos de Atención y Entidades Financieras de Bolivia (ASFI Digital)",
        "description": "Paquete ODKN v0.4 / OKF v0.3 del catálogo de entidades financieras supervisadas y puntos de atención financiera (PAF) de Bolivia publicados por la ASFI.",
        "license": "CC-BY-4.0",
        "x-odkn": {
            "base_uri": BASE_URI,
            "tlp_ceiling": "TLP:CLEAR",
            "trust_policy": "gradual",
            "prefixes": {
                "asfi": BASE_URI,
                "ine-dpa": INE_DPA_BASE_URI,
                "dct": "http://purl.org/dc/terms/",
                "dcat": "http://www.w3.org/ns/dcat#",
                "skos": "http://www.w3.org/2004/02/skos/core#",
                "prov": "http://www.w3.org/ns/prov#",
                "wd": "http://www.wikidata.org/entity/",
                "schema": "https://schema.org/",
            },
            "type_map": {
                "Classification": "data",
                "Crosswalk": "data",
                "Variable": "generic",
                "Rule": "generic",
            },
        },
    }
    root_body = f"""# Puntos de Atención y Entidades Financieras de Bolivia (ASFI Digital)

Paquete abierto de conocimiento en formato **ODKN v0.4 / OKF v0.3** (`TLP:CLEAR`, licencia `CC-BY-4.0`, estado inicial `draft`) construido a partir de los datos públicos publicados por la Autoridad de Supervisión del Sistema Financiero (ASFI) de Bolivia (`{m.min_fecha_modificacion}` a `{m.max_fecha_modificacion}`).

## Navegación del Paquete

- [Datasets](datasets/index.md) — `puntos_atencion` (`{_fmt_int(m.paf_count)}` PAFs), `entidades_mercado` (`{_fmt_int(m.ent_count)}` {_plural(m.ent_count, "entidad", "entidades")}) y `tipos_punto_atencion` (`{_fmt_int(m.tipo_paf_count)}` {_plural(m.tipo_paf_count, "subtipo", "subtipos")}) con contratos Frictionless v2.0 y ODCS v3.2.0.
- [Servicios API](services/index.md) — especificación OpenAPI 3.1.0 de la API pública de búsqueda de ASFI Digital.
- [Clasificaciones](classifications/index.md) — catálogos canónicos de departamentos ASFI, tipos de entidad, grupos PAF y subtipos PAF.
- [Crosswalks](crosswalks/index.md) — correspondencia oficial `1:1` entre departamentos ASFI (`1..9`) y `datos-bo/ine-dpa` (`01..09`) con QIDs verificados de Wikidata.
- [Variables](variables/index.md) — diccionario selectivo de 10 variables clave enlazadas por fragmento de contrato y tabla de índice de esquemas sincronizada.
- [Reglas de Calidad](rules/index.md) — reglas auditables de deduplicación, reconciliación geoespacial, normalización y correspondencia territorial.
- [Cómputos](computations/index.md) — 3 consultas DuckDB reproducibles (`all_varchar=true`, preservación explícita `1:0`).
- [Registro de Cambios](log.md) — historial cronológico de construcción y curaduría.
"""
    _write_text_lf(out_dir / "index.md", _render_md_with_frontmatter(root_fm, root_body))

    # log.md — STRICTLY NO YAML frontmatter, exact ## YYYY-MM-DD headings newest-first
    log_body = f"""# Registro de Cambios

## {log_date}

- Publicación inicial en borrador (`status: draft`, `TLP:CLEAR`) del paquete ODKN v0.4 / OKF v0.3 a partir del corte ASFI Digital (`{m.min_fecha_modificacion}` a `{m.max_fecha_modificacion}`).
- Reconciliación auditable de `{_fmt_int(m.paf_raw_count)}` a `{_fmt_int(m.paf_count)}` puntos de atención únicos (`{_fmt_int(m.dedup_dropped)}` {_plural(m.dedup_dropped, "duplicado resuelto", "duplicados resueltos")} por clave compuesta, `{_fmt_int(m.repaired_count)}` {_plural(m.repaired_count, "coordenada reparada", "coordenadas reparadas")} por signo invertido, `{_fmt_int(m.quarantined_count)}` en cuarentena geoespacial y `{_fmt_int(m.potosi_norm_count)}` {_plural(m.potosi_norm_count, "registro", "registros")} de Potosí normalizados).
- Incorporación de 3 datasets con contratos Frictionless v2.0 y ODCS v3.2.0, 1 contrato OpenAPI 3.1.0, 4 clasificaciones canónicas, crosswalk oficial `departamentos_asfi_to_ine_dpa` (`1..9` a `01..09`) con QIDs verificados en Wikidata (`Q235110` Chuquisaca, `Q235106` Santa Cruz), 10 variables clave, 4 reglas metodológicas, 3 cómputos DuckDB y sidecars Plane 2 en `.odkn/`.
"""
    _write_text_lf(out_dir / "log.md", log_body)

    # 7 subdirectory index.md files — STRICTLY NO YAML frontmatter (OKF E004)
    subdir_indexes: dict[str, str] = {
        "datasets/index.md": f"""# Datasets

Conjuntos de datos reconciliados del sistema financiero boliviano supervisado por la ASFI:

- [Puntos de Atención Financiera (PAF) de Bolivia](puntos_atencion.md) — `{_fmt_int(m.paf_count)}` {_plural(m.paf_count, "punto reconciliado", "puntos reconciliados")} (`{_fmt_int(m.mappable_count)}` {_plural(m.mappable_count, "mapeable", "mapeables")} en GeoJSON).
- [Entidades Financieras Supervisadas de Bolivia](entidades_mercado.md) — `{_fmt_int(m.ent_count)}` {_plural(m.ent_count, "entidad", "entidades")} en `{_fmt_int(m.tipo_ent_count)}` {_plural(m.tipo_ent_count, "categoría tipológica", "categorías tipológicas")}.
- [Catálogo de Tipos de Punto de Atención Financiera](tipos_punto_atencion.md) — `{_fmt_int(m.tipo_paf_count)}` {_plural(m.tipo_paf_count, "subtipo organizado", "subtipos organizados")} en `{_fmt_int(m.grupo_count)}` {_plural(m.grupo_count, "grupo funcional", "grupos funcionales")}.
""",
        "services/index.md": """# Servicios API

Interfaces HTTP de origen documentadas mediante contratos OpenAPI 3.1.0:

- [API Pública de Búsqueda de Puntos de Atención (ASFI Digital)](asfidigital_api.md) — servicio REST de solo lectura con 3 endpoints (`GET /api/v1/entidadesMercado`, `GET /api/v1/puntosAtencion/tipos` y `GET /api/v1/puntosAtencion/busqueda/{cod_departamento}/{cod_entidad}/{cgrupo}`).
""",
        "classifications/index.md": f"""# Clasificaciones

Catálogos externos en formato tabular UTF-8 sin BOM con intervalos de vigencia semiabiertos `[valid_from, valid_to)`:

- [Departamentos de Bolivia (Codificación ASFI)](departamentos_asfi.md) — `{_fmt_int(m.depto_count)}` departamentos (`1..9`) con ISO 3166-2:BO, INE-DPA y Wikidata verificados.
- [Tipos de Entidad Financiera Supervisada (ASFI)](tipos_entidad.md) — `{_fmt_int(m.tipo_ent_count)}` {_plural(m.tipo_ent_count, "tipo oficial", "tipos oficiales")}{_format_code_range_paren(m.tipo_ent_codes)}.
- [Grupos Funcionales de Puntos de Atención (ASFI)](grupos_paf.md) — `{_fmt_int(m.grupo_count)}` {_plural(m.grupo_count, "grupo", "grupos")}{_format_code_list_paren(m.grupo_codes)}.
- [Subtipos de Punto de Atención Financiera (ASFI)](tipos_paf.md) — `{_fmt_int(m.tipo_paf_count)}` {_plural(m.tipo_paf_count, "subtipo", "subtipos")}{_format_code_range_paren(m.tipo_paf_codes)} vinculados a su grupo padre.
""",
        "crosswalks/index.md": """# Crosswalks

Tablas de correspondencia oficiales en formato XKOS para interoperabilidad entre paquetes del DataMesh boliviano:

- [Correspondencia Oficial de Departamentos: ASFI (1..9) a INE-DPA (01..09)](departamentos_asfi_to_ine_dpa.md) — correspondencia `1:1` hacia `datos-bo/ine-dpa`.
""",
        "variables/index.md": """# Variables

Variables clave enlazadas por fragmento de contrato (`#/fields/<columna>`) para documentar semántica de dominio, normalizaciones y vínculos de clasificación:

- [cod_departamento](cod_departamento.md)
- [codigoPAF](codigo_paf.md)
- [codigoEntidad](codigo_entidad.md)
- [ctipoSucursal](ctipo_sucursal.md)
- [cgrupo](cgrupo.md)
- [tipo_entidad_codigo](tipo_entidad_codigo.md)
- [latitud](latitud.md)
- [longitud](longitud.md)
- [coordenada_reparada](coordenada_reparada.md)
- [coordenada_fuera_bolivia](coordenada_fuera_bolivia.md)
""",
        "rules/index.md": """# Reglas de Calidad y Transformación

Reglas documentadas que garantizan trazabilidad auditable sin borrados silenciosos:

- [Regla de Deduplicación Compuesta de codigoPAF](deduplicacion_codigo_paf.md)
- [Regla de Reconciliación y Cuarentena Geoespacial (Bolivia)](reconciliacion_coordenadas_bolivia.md)
- [Regla de Normalización de Códigos, Departamentos y Textos](normalizacion_codigos_y_departamentos.md)
- [Regla de Correspondencia Departamental ASFI a INE-DPA](correspondencia_departamentos_asfi_ine_dpa.md)
""",
        "computations/index.md": """# Cómputos (DuckDB)

Consultas analíticas reproducibles en DuckDB ejecutables offline desde el directorio raíz del paquete (`knowledge/`):

- [Cobertura de Puntos de Atención Financiera por Departamento (INE-DPA)](cobertura_paf_por_departamento_ine.md)
- [Concentración de Entidades y Puntos de Atención por Tipo de Entidad](concentracion_entidades_por_tipo.md)
- [Auditoría de Calidad Geoespacial y Normalización por Departamento](auditoria_calidad_geoespacial.md)
""",
    }
    for rel_path, content in subdir_indexes.items():
        _write_text_lf(out_dir / rel_path, content)


# ---------------------------------------------------------------------------
# Plane 2 Sidecars (.odkn/access, .odkn/policy)
# ---------------------------------------------------------------------------

def _build_plane2_access_and_policy(
    out_dir: Path,
    *,
    report: dict[str, Any],
    dataset_csv_meta: dict[str, tuple[str, int]],
    contract_hashes: dict[str, tuple[str, int]],
) -> None:
    """Write .odkn/access/*.access.json (0.4) and .odkn/policy/*.policy.json (0.3) for all 9 data/service concepts."""
    outputs = report["outputs"]
    paf_csv_bytes = dataset_csv_meta["puntos_atencion"][1]
    ent_csv_bytes = dataset_csv_meta["entidades_mercado"][1]
    tip_csv_bytes = dataset_csv_meta["tipos_punto_atencion"][1]

    access_specs: dict[str, list[dict[str, Any]]] = {
        "datasets/puntos_atencion": [
            {
                "id": "puntos-atencion-csv",
                "access_kind": "tabular-descriptor",
                "distribution_ref": "datasets/puntos_atencion.csv",
                "contract_ref": "datasets/puntos_atencion.odcs.yaml",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(10_485_760, paf_csv_bytes),
            },
            {
                "id": "puntos-atencion-parquet",
                "access_kind": "tabular-descriptor",
                "distribution_ref": f"{RAW_PROCESSED_BASE_URL}puntos_atencion.parquet",
                "contract_ref": "datasets/puntos_atencion.odcs.yaml",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(4_194_304, int(outputs["puntos_atencion.parquet"]["byte_size"])),
            },
            {
                "id": "puntos-atencion-geojson",
                "access_kind": "tabular-descriptor",
                "distribution_ref": f"{RAW_PROCESSED_BASE_URL}puntos_atencion.geojson",
                "contract_ref": "datasets/puntos_atencion.schema.json",
                "connector_id": "geojson-http",
                "capabilities": ["read"],
                "max_bytes_hint": max(16_777_216, int(outputs["puntos_atencion.geojson"]["byte_size"])),
            },
        ],
        "datasets/entidades_mercado": [
            {
                "id": "entidades-mercado-csv",
                "access_kind": "tabular-descriptor",
                "distribution_ref": "datasets/entidades_mercado.csv",
                "contract_ref": "datasets/entidades_mercado.odcs.yaml",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, ent_csv_bytes),
            },
            {
                "id": "entidades-mercado-parquet",
                "access_kind": "tabular-descriptor",
                "distribution_ref": f"{RAW_PROCESSED_BASE_URL}entidades_mercado.parquet",
                "contract_ref": "datasets/entidades_mercado.odcs.yaml",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, int(outputs["entidades_mercado.parquet"]["byte_size"])),
            },
        ],
        "datasets/tipos_punto_atencion": [
            {
                "id": "tipos-punto-atencion-csv",
                "access_kind": "tabular-descriptor",
                "distribution_ref": "datasets/tipos_punto_atencion.csv",
                "contract_ref": "datasets/tipos_punto_atencion.odcs.yaml",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, tip_csv_bytes),
            },
            {
                "id": "tipos-punto-atencion-parquet",
                "access_kind": "tabular-descriptor",
                "distribution_ref": f"{RAW_PROCESSED_BASE_URL}tipos_punto_atencion.parquet",
                "contract_ref": "datasets/tipos_punto_atencion.odcs.yaml",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, int(outputs["tipos_punto_atencion.parquet"]["byte_size"])),
            },
        ],
        "services/asfidigital_api": [
            {
                "id": "asfidigital-rest-api",
                "access_kind": "data-service",
                "endpoint_uri": ASFI_API_BASE_URL,
                "conforms_to": "openapi:3.1",
                "resource_selector": "v1/puntosAtencion/busqueda",
                "supported_formats": ["application/json"],
                "capabilities": ["read", "filter"],
                "contract_ref": "services/asfidigital_api.openapi.yaml",
                "max_bytes_hint": 10_485_760,
                "read_only": True,
                "connector_id": "asfidigital-http",
            }
        ],
        "classifications/departamentos_asfi": [
            {
                "id": "departamentos-asfi-csv",
                "access_kind": "tabular-descriptor",
                "distribution_ref": "classifications/departamentos_asfi.csv",
                "contract_ref": "classifications/departamentos_asfi.schema.json",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, contract_hashes["classifications/departamentos_asfi.csv"][1]),
            }
        ],
        "classifications/tipos_entidad": [
            {
                "id": "tipos-entidad-csv",
                "access_kind": "tabular-descriptor",
                "distribution_ref": "classifications/tipos_entidad.csv",
                "contract_ref": "classifications/tipos_entidad.schema.json",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, contract_hashes["classifications/tipos_entidad.csv"][1]),
            }
        ],
        "classifications/grupos_paf": [
            {
                "id": "grupos-paf-csv",
                "access_kind": "tabular-descriptor",
                "distribution_ref": "classifications/grupos_paf.csv",
                "contract_ref": "classifications/grupos_paf.schema.json",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, contract_hashes["classifications/grupos_paf.csv"][1]),
            }
        ],
        "classifications/tipos_paf": [
            {
                "id": "tipos-paf-csv",
                "access_kind": "tabular-descriptor",
                "distribution_ref": "classifications/tipos_paf.csv",
                "contract_ref": "classifications/tipos_paf.schema.json",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, contract_hashes["classifications/tipos_paf.csv"][1]),
            }
        ],
        "crosswalks/departamentos_asfi_to_ine_dpa": [
            {
                "id": "departamentos-asfi-to-ine-dpa-csv",
                "access_kind": "tabular-descriptor",
                "distribution_ref": "crosswalks/departamentos_asfi_to_ine_dpa.csv",
                "contract_ref": "crosswalks/departamentos_asfi_to_ine_dpa.schema.json",
                "connector_id": "duckdb-tabular",
                "capabilities": ["read", "filter"],
                "max_bytes_hint": max(1_048_576, contract_hashes["crosswalks/departamentos_asfi_to_ine_dpa.csv"][1]),
            }
        ],
    }

    for concept_id, resources in access_specs.items():
        access_path = out_dir / ".odkn" / "access" / f"{concept_id}.access.json"
        _write_json_lf(
            access_path,
            {
                "schema_version": "0.4",
                "concept_id": concept_id,
                "resources": resources,
            },
        )
        policy_path = out_dir / ".odkn" / "policy" / f"{concept_id}.policy.json"
        _write_json_lf(
            policy_path,
            {
                "schema_version": "0.3",
                "concept_id": concept_id,
                "authoritative": False,
                "access_tier_hint": "L0",
                "client_guardrails": {
                    "allow_external_llm_context": True,
                    "has_personal_data": False,
                },
            },
        )


def _validate_output_dir(output_dir: Path, *, clean_output: bool) -> None:
    """Validate that output_dir is safe to write/clean and is not an existing non-directory."""
    resolved = output_dir.resolve()
    if clean_output and (resolved == resolved.parent or (resolved / ".git").exists()):
        raise ValueError(f"Refusing to clean unsafe output directory: {resolved}")
    if output_dir.exists() and not output_dir.is_dir():
        raise ValueError(f"Output path exists and is not a directory: {output_dir}")


def _safe_clean_output_dir(output_dir: Path) -> None:
    """Safely clear an output directory without ever deleting filesystem root or a repo root."""
    _validate_output_dir(output_dir, clean_output=True)
    if output_dir.exists():
        shutil.rmtree(output_dir)
    output_dir.mkdir(parents=True, exist_ok=True)


def _import_odkn_tools() -> tuple[Any, Any, Any, Any]:
    """Lazy-import optional `odkn` build dependencies with an actionable error."""
    try:
        from odkn import (
            BundleFS,
            generate_manifest,
            profile_bundle_dir,
            sync_schema_indexes,
        )
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "The 'odkn' package is required to build the ODKN bundle; "
            "install with 'uv sync --frozen'."
        ) from exc
    return BundleFS, generate_manifest, profile_bundle_dir, sync_schema_indexes


def build_odkn_bundle(
    processed_dir: Path = Path("data/processed"),
    raw_manifest: Path = Path("data/raw/manifest.json"),
    output_dir: Path = Path("knowledge"),
    *,
    generated_at: str = DEFAULT_GENERATED_AT,
    run_schema_index: bool = True,
    run_profile: bool = True,
    clean_output: bool = True,
) -> OdknBuildResult:
    """Build the complete deterministic ODKN v0.4 / OKF v0.3 knowledge package."""
    # Phase 0: Validate ALL inputs and compute metrics BEFORE touching output_dir (non-destructive on error)
    parsed_dt = _parse_rfc3339_utc(generated_at)
    canonical_ts = _format_utc_z(parsed_dt)
    _validate_output_dir(output_dir, clean_output=clean_output)
    BundleFS, generate_manifest, profile_bundle_dir, sync_schema_indexes = (
        _import_odkn_tools()
    )

    report_path = processed_dir / "reconciliation_report.json"
    report = _load_json_file(report_path)
    _validate_reconciliation_report(report, report_path)
    raw_manifest_data = _load_json_file(raw_manifest)

    paf_raw_bytes, paf_rows = _read_and_validate_processed_csv(
        processed_dir / "puntos_atencion.csv",
        required_columns=(
            "codigoPAF",
            "codigoEntidad",
            "cgrupo",
            "ctipoSucursal",
            "cod_departamento",
            "departamento",
            "departamento_raw",
            "coordenada_reparada",
            "coordenada_fuera_bolivia",
            "html_telefono",
        ),
    )
    ent_raw_bytes, entidades_rows = _read_and_validate_processed_csv(
        processed_dir / "entidades_mercado.csv",
        required_columns=(
            "codEntidad",
            "tipo_entidad_codigo",
            "centidad_tipo",
            "tipo_entidad_nombre",
            "tipo_entidad_estado",
            "tipo_entidad_vigente",
        ),
    )
    tip_raw_bytes, tipos_rows = _read_and_validate_processed_csv(
        processed_dir / "tipos_punto_atencion.csv",
        required_columns=("cgrupo", "desGrupo", "ccodigo", "tnombre", "tdescripcion"),
    )

    report_outputs = report["outputs"]
    for dataset_name, raw_bytes, rows in (
        ("puntos_atencion", paf_raw_bytes, paf_rows),
        ("entidades_mercado", ent_raw_bytes, entidades_rows),
        ("tipos_punto_atencion", tip_raw_bytes, tipos_rows),
    ):
        csv_key = f"{dataset_name}.csv"
        expected_entry = report_outputs[csv_key]
        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        expected_sha = expected_entry["sha256"]
        if actual_sha != expected_sha:
            raise ValueError(
                f"Processed CSV desync for {csv_key}: SHA-256 mismatch against "
                f"{report_path} (expected {expected_sha}, actual {actual_sha})"
            )
        expected_rows = expected_entry["rows_or_features"]
        if len(rows) != expected_rows:
            raise ValueError(
                f"Processed CSV desync for {csv_key}: row count mismatch against "
                f"{report_path} (expected {expected_rows}, actual {len(rows)})"
            )

    metrics = _compute_bundle_metrics(
        report=report,
        raw_manifest=raw_manifest_data,
        paf_rows=paf_rows,
        entidades_rows=entidades_rows,
        tipos_rows=tipos_rows,
    )

    # All inputs verified cleanly; now safe to prepare/clean output_dir
    if clean_output:
        _safe_clean_output_dir(output_dir)
    else:
        output_dir.mkdir(parents=True, exist_ok=True)

    # 1. Write pre-verified processed CSVs into knowledge/datasets/
    dataset_csv_meta: dict[str, tuple[str, int]] = {
        "puntos_atencion": _write_verified_csv_bytes(paf_raw_bytes, output_dir / "datasets" / "puntos_atencion.csv"),
        "entidades_mercado": _write_verified_csv_bytes(
            ent_raw_bytes, output_dir / "datasets" / "entidades_mercado.csv"
        ),
        "tipos_punto_atencion": _write_verified_csv_bytes(
            tip_raw_bytes, output_dir / "datasets" / "tipos_punto_atencion.csv"
        ),
    }

    # 2. Build classification and crosswalk CSVs
    cls_meta = _build_classification_csvs(entidades_rows, tipos_rows, output_dir)
    cw_csv_path = _build_crosswalk_csv(output_dir)

    # 3. Build Plane 0 contracts & metadata (computing real SHA-256 checksums)
    contract_hashes = _build_plane0_contracts(
        output_dir,
        dataset_csv_meta=dataset_csv_meta,
        cls_meta=cls_meta,
        cw_csv_path=cw_csv_path,
        snapshot_date=metrics.snapshot_date,
    )

    # 4. Build Plane 1 Markdown concepts (26 concepts) and Control Plane (9 nav/log files)
    _build_datasets_and_service(
        output_dir,
        generated_at=canonical_ts,
        report=report,
        metrics=metrics,
        dataset_csv_meta=dataset_csv_meta,
        contract_hashes=contract_hashes,
    )
    _build_classifications_and_crosswalk(
        output_dir,
        generated_at=canonical_ts,
        metrics=metrics,
        contract_hashes=contract_hashes,
    )
    _build_variables(output_dir, generated_at=canonical_ts, metrics=metrics)
    _build_rules(output_dir, generated_at=canonical_ts, metrics=metrics)
    _build_computations(output_dir, generated_at=canonical_ts, metrics=metrics)
    _build_navigation_files(output_dir, generated_at=canonical_ts, metrics=metrics)

    # 5. Sync variables/index.md ## Schema Index via odkn
    schema_index_result: dict[str, Any] | None = None
    if run_schema_index:
        schema_index_result = sync_schema_indexes(output_dir, check=False, stdout_only=False)

    # 6. Write Plane 2 access (0.4) & policy (0.3) sidecars
    _build_plane2_access_and_policy(
        output_dir,
        report=report,
        dataset_csv_meta=dataset_csv_meta,
        contract_hashes=contract_hashes,
    )

    # 7. Run odkn profile for .odkn/drift/ with deterministic timestamp
    profile_result: dict[str, Any] | None = None
    if run_profile:
        profile_result = profile_bundle_dir(
            output_dir,
            now=parsed_dt,
            strict=False,
        )

    # 8. Generate .odkn/manifest.json LAST so all sidecar SHA-256 digests are captured
    manifest_bytes = generate_manifest(BundleFS(root_dir=output_dir), now=parsed_dt)
    manifest_text = manifest_bytes.decode("utf-8")
    _write_text_lf(output_dir / ".odkn" / "manifest.json", manifest_text)

    # Compute final bundle inventory stats
    manifest_data = json.loads(manifest_text)
    concepts_written = len(manifest_data.get("concepts", []))
    all_files = [p for p in output_dir.rglob("*") if p.is_file()]
    files_written = len(all_files)
    total_bytes = sum(p.stat().st_size for p in all_files)

    return OdknBuildResult(
        output_dir=output_dir,
        generated_at=canonical_ts,
        concepts_written=concepts_written,
        files_written=files_written,
        total_bytes=total_bytes,
        schema_index_result=schema_index_result,
        profile_result=profile_result,
    )
