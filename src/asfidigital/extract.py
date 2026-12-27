"""Reproducible, polite extractor and raw-snapshot verifier for ASFI Digital Bolivia."""

from __future__ import annotations

import csv
import hashlib
import json
import math
import os
import re
import time
import unicodedata
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import quote, urlparse

import httpx
from bs4 import BeautifulSoup, NavigableString

ASFI_PORTAL_URL = "https://asfidigital.asfi.gob.bo/"
ASFI_BASE_URL = "https://asfidigitalapi.asfi.gob.bo"
ENTIDADES_MERCADO_PATH = "/api/v1/entidadesMercado"
PAF_TIPOS_PATH = "/api/v1/puntosAtencion/tipos"
PAF_BUSQUEDA_PATH = (
    "/api/v1/puntosAtencion/busqueda/{cod_departamento}/{cod_entidad}/{cgrupo}"
)
DEFAULT_SNAPSHOT_DATE = "2026-04-04"

DEPARTAMENTOS: dict[str, str] = {
    "1": "Chuquisaca",
    "2": "La Paz",
    "3": "Cochabamba",
    "4": "Oruro",
    "5": "Potosí",
    "6": "Tarija",
    "7": "Santa Cruz",
    "8": "Beni",
    "9": "Pando",
}

DEFAULT_DELAY_SECONDS = 0.35
DEFAULT_TIMEOUT_SECONDS = 15.0
DEFAULT_MAX_RETRIES = 3
DEFAULT_BACKOFF_BASE_SECONDS = 0.5
MAX_RETRY_AFTER_SECONDS = 60.0
RETRYABLE_STATUS_CODES = frozenset({429, 500, 502, 503, 504})

# Intentionally omit Accept-Encoding so httpx only advertises encodings it can decode.
# Intentionally omit apikey; inject dynamically from ASFI_API_KEY env var or config.
DEFAULT_HEADERS: dict[str, str] = {
    "Accept": "application/json, text/plain, */*",
    "Accept-Language": "es,en;q=0.9",
    "Origin": "https://asfidigital.asfi.gob.bo",
    "Referer": "https://asfidigital.asfi.gob.bo/",
    "User-Agent": "asfidigital-odkn-pipeline/0.1.0 (+https://github.com/andres-chirinos/asfidigital.asfi.gob.bo)",
}

RAW_SNAPSHOT_FILES: tuple[str, ...] = (
    "entidades_mercado.csv",
    "puntosAtencion_busqueda_completo.csv",
    "puntosAtencion_tipos.csv",
)

ENTIDADES_RAW_FIELDNAMES: tuple[str, ...] = (
    "codEntidad",
    "codEnvio",
    "razonSocial",
    "sigla",
    "estadoRegistro",
    "tipoEntidad",
)

TIPOS_RAW_FIELDNAMES: tuple[str, ...] = (
    "desGrupo",
    "ccodigo",
    "tdescripcion",
    "tnombre",
    "cgrupo",
)

EXTRACTED_PAF_FIELDNAMES: tuple[str, ...] = (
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
    "cod_departamento",
    "query_cod_departamento",
    "query_cod_entidad",
    "query_cgrupo",
    "html_direccion",
    "html_telefono",
    "html_horarios_json",
    "slug_paf",
)

_STRONG_TAG_RE = re.compile(r"(?is)<strong\b[^>]*>\s*(.*?)\s*</strong>")
_FLOATIFIED_INT_RE = re.compile(r"^[+-]?[0-9]+(?:\.0+)?$")
_BLOCK_TAGS = ("p", "div", "li")
_SECTION_KEY_MAP = {
    "direccion": "direccion",
    "telefono": "telefono",
    "horarios_de_atencion": "horarios",
}


class ASFIAuthError(RuntimeError):
    """Raised when ASFI_API_KEY is missing or rejected (HTTP 401/403)."""


class ASFIRequestError(RuntimeError):
    """Raised when an ASFI API request fails after retries or returns invalid data."""


class ASFICacheError(ASFIRequestError):
    """Raised when a local raw JSON cache snapshot fails integrity verification."""


@dataclass(frozen=True)
class ExtractConfig:
    """Configuration for polite sequential ASFI API extraction."""

    api_key: str | None = None
    base_url: str = ASFI_BASE_URL
    timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS
    delay_seconds: float = DEFAULT_DELAY_SECONDS
    max_retries: int = DEFAULT_MAX_RETRIES
    backoff_base_seconds: float = DEFAULT_BACKOFF_BASE_SECONDS
    concurrency: int = 1
    cache_dir: Path | None = None
    use_cache: bool = True
    fail_fast: bool = False

    def __post_init__(self) -> None:
        if not isinstance(self.base_url, str) or not self.base_url.strip():
            raise ValueError(
                f"base_url must be a non-empty http:// or https:// URL (got {self.base_url!r})."
            )
        parsed_base = urlparse(self.base_url.strip())
        if parsed_base.scheme not in ("http", "https") or not parsed_base.netloc:
            raise ValueError(
                f"base_url must be a valid http:// or https:// URL (got {self.base_url!r})."
            )
        if isinstance(self.concurrency, bool) or self.concurrency != 1:
            raise ValueError(
                f"Polite extraction requires concurrency=1 (got {self.concurrency})."
            )
        if not math.isfinite(self.delay_seconds) or self.delay_seconds < 0:
            raise ValueError(
                f"delay_seconds must be a finite number >= 0 (got {self.delay_seconds})."
            )
        if not math.isfinite(self.timeout_seconds) or self.timeout_seconds <= 0:
            raise ValueError(
                f"timeout_seconds must be a finite number > 0 (got {self.timeout_seconds})."
            )
        if isinstance(self.max_retries, bool) or self.max_retries < 1:
            raise ValueError(
                f"max_retries must be >= 1 (got {self.max_retries})."
            )
        if (
            not math.isfinite(self.backoff_base_seconds)
            or self.backoff_base_seconds < 0
        ):
            raise ValueError(
                f"backoff_base_seconds must be a finite number >= 0 (got {self.backoff_base_seconds})."
            )


@dataclass(frozen=True)
class ExtractSummary:
    """Summary of an ASFI extraction run."""

    total_combinations: int
    cache_hits: int
    http_requests: int
    successful_combinations: int
    failed_combinations: int
    raw_items_received: int
    mismatched_items_filtered: int
    duplicate_pafs_skipped: int
    rows_written: int
    output_csv: Path
    manifest_path: Path
    cache_manifest_path: Path | None = None


def _is_missing(value: object) -> bool:
    if value is None:
        return True
    if isinstance(value, float) and math.isnan(value):
        return True
    return False


def clean_inline_text(value: object) -> str:
    """Collapse internal whitespace and strip ends."""
    if _is_missing(value):
        return ""
    return re.sub(r"\s+", " ", str(value)).strip()


def normalize_empty_to_none(value: object) -> str | None:
    """Return cleaned inline text or None when blank."""
    cleaned = clean_inline_text(value)
    return cleaned if cleaned else None


def slugify(text: str) -> str:
    """Fold accents to ASCII lowercase underscore-separated identifier."""
    folded = clean_inline_text(text).lower()
    folded = unicodedata.normalize("NFKD", folded)
    folded = "".join(ch for ch in folded if not unicodedata.combining(ch))
    return re.sub(r"[^a-z0-9]+", "_", folded).strip("_")


def html_to_lines(value: object) -> list[str]:
    """Parse an HTML fragment into clean non-empty lines using BeautifulSoup."""
    if _is_missing(value):
        return []
    raw_text = str(value)
    if not raw_text:
        return []

    soup = BeautifulSoup(raw_text, "html.parser")
    for br_tag in soup.find_all("br"):
        br_tag.replace_with(NavigableString("\n"))
    for block_tag in soup.find_all(_BLOCK_TAGS):
        block_tag.append(NavigableString("\n"))

    text = soup.get_text(" ")
    text = text.replace("\r", "\n")
    text = re.sub(r"\n\s+", "\n", text)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n{2,}", "\n", text)
    return [line.strip() for line in text.split("\n") if line.strip()]


def parse_strong_html_sections(raw_html: object) -> dict[str, Any]:
    """Extract address, phone, and schedule lines from ASFI contenidoHTML."""
    extracted: dict[str, Any] = {
        "direccion": None,
        "telefono": None,
        "horarios": [],
    }
    if _is_missing(raw_html):
        return extracted

    html_str = str(raw_html)
    if not html_str.strip():
        return extracted

    matches = list(_STRONG_TAG_RE.finditer(html_str))
    if matches:
        matched_any_section = False
        for idx, match in enumerate(matches):
            key_raw = " ".join(html_to_lines(match.group(1)))
            key_norm = slugify(key_raw.rstrip(":"))
            field = _SECTION_KEY_MAP.get(key_norm)
            if field is None:
                continue
            matched_any_section = True

            section_start = match.end()
            section_end = (
                matches[idx + 1].start() if idx + 1 < len(matches) else len(html_str)
            )
            lines = html_to_lines(html_str[section_start:section_end])

            if field == "horarios":
                extracted["horarios"] = lines
            elif field == "direccion":
                extracted["direccion"] = normalize_empty_to_none(" | ".join(lines))
            elif field == "telefono":
                phone = normalize_empty_to_none(" | ".join(lines))
                extracted["telefono"] = (
                    phone if phone and re.search(r"\d", phone) else None
                )
        if matched_any_section:
            return extracted

    # Fallback path for plain/flattened text without recognized <strong> sections.
    lines = html_to_lines(html_str)
    if not lines:
        return extracted

    text = "\n".join(lines)

    m_dir = re.search(
        r"Direcci[oó]n\s*:\s*(.*?)(?=Tel[eé]fono\s*:|Horarios de Atenci[oó]n\s*:|$)",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if m_dir:
        dir_lines = [
            clean_inline_text(x)
            for x in m_dir.group(1).split("\n")
            if clean_inline_text(x)
        ]
        extracted["direccion"] = normalize_empty_to_none(" | ".join(dir_lines))

    m_tel = re.search(
        r"Tel[eé]fono\s*:\s*(.*?)(?=Direcci[oó]n\s*:|Horarios de Atenci[oó]n\s*:|$)",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if m_tel:
        tel_lines = [
            clean_inline_text(x)
            for x in m_tel.group(1).split("\n")
            if clean_inline_text(x)
        ]
        phone = normalize_empty_to_none(" | ".join(tel_lines))
        extracted["telefono"] = phone if phone and re.search(r"\d", phone) else None

    m_hor = re.search(
        r"Horarios de Atenci[oó]n\s*:\s*(.*?)(?=Direcci[oó]n\s*:|Tel[eé]fono\s*:|$)",
        text,
        flags=re.IGNORECASE | re.DOTALL,
    )
    if m_hor:
        extracted["horarios"] = [
            clean_inline_text(x)
            for x in m_hor.group(1).split("\n")
            if clean_inline_text(x)
        ]

    return extracted


def _value_for_slug(row: Mapping[str, Any], col_name: str) -> str:
    if col_name not in row:
        return ""
    value = row[col_name]
    if _is_missing(value):
        return ""
    cleaned = clean_inline_text(value)
    return re.sub(r"^([0-9]+)\.0$", r"\1", cleaned)


def build_slug_paf(row: Mapping[str, Any]) -> str | None:
    """Build deterministic ASCII kebab-case slug for a PAF record."""
    ordered_candidates = [
        _value_for_slug(row, "codigoPAF"),
        _value_for_slug(row, "entidad"),
        _value_for_slug(row, "html_direccion"),
        _value_for_slug(row, "departamento"),
    ]
    raw = "-".join(part for part in ordered_candidates if part)
    slug = slugify(raw).replace("_", "-")
    return slug or None


def enrich_paf_record(item: Mapping[str, Any]) -> dict[str, Any]:
    """Return a non-mutating copy of a PAF item enriched with parsed HTML fields and slug."""
    record = dict(item)
    parsed = parse_strong_html_sections(record.get("contenidoHTML"))
    record["html_direccion"] = parsed["direccion"]
    record["html_telefono"] = parsed["telefono"]
    record["html_horarios_json"] = json.dumps(
        parsed["horarios"], ensure_ascii=False, allow_nan=False
    )
    record["slug_paf"] = build_slug_paf(record)
    return record


def extract_payload_items(payload: Any) -> list[dict[str, Any]]:
    """Normalize ASFI API payloads whether bare JSON list or wrapped {'content': [...]}."""
    if isinstance(payload, list):
        items = payload
    elif isinstance(payload, dict) and isinstance(payload.get("content"), list):
        items = payload["content"]
    elif (
        isinstance(payload, dict)
        and "content" in payload
        and payload["content"] is None
    ):
        return []
    else:
        raise ASFIRequestError(
            f"Unexpected ASFI response payload type: {type(payload).__name__}"
        )
    if not all(isinstance(item, dict) for item in items):
        bad_types = sorted(
            {type(item).__name__ for item in items if not isinstance(item, dict)}
        )
        raise ASFIRequestError(
            "Unexpected non-object element(s) in ASFI response payload: "
            + ", ".join(bad_types)
        )
    return list(items)


def sha256_file(path: Path) -> str:
    """Compute SHA-256 hex digest of a file using streaming 64 KiB reads."""
    digest = hashlib.sha256()
    with path.open("rb") as fh:
        while chunk := fh.read(65536):
            digest.update(chunk)
    return digest.hexdigest()


def count_csv_rows(path: Path) -> int:
    """Count data rows in a UTF-8 CSV file (excluding header, handling embedded newlines)."""
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.reader(fh)
        header = next(reader, None)
        if header is None:
            return 0
        return sum(1 for _ in reader)


def _parse_timestamp_utc(value: str) -> datetime:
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


def _format_timestamp_rfc3339(dt: datetime) -> str:
    utc_dt = dt.astimezone(timezone.utc)
    ms = utc_dt.microsecond // 1000
    if ms == 0:
        return utc_dt.strftime("%Y-%m-%dT%H:%M:%SZ")
    return utc_dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{ms:03d}Z"


def _normalize_timestamp_rfc3339(value: str) -> str:
    return _format_timestamp_rfc3339(_parse_timestamp_utc(value))


def _manifest_display_path(raw_dir: Path, filename: str) -> str:
    full_path = raw_dir / filename
    if not raw_dir.is_absolute():
        return full_path.as_posix()
    try:
        return full_path.resolve().relative_to(Path.cwd().resolve()).as_posix()
    except ValueError:
        return full_path.as_posix()


def build_raw_manifest(
    raw_dir: Path,
    files: Sequence[str] = RAW_SNAPSHOT_FILES,
    *,
    source_portal: str = ASFI_PORTAL_URL,
    api_endpoint: str = f"{ASFI_BASE_URL}{PAF_BUSQUEDA_PATH}",
    snapshot_date: str = DEFAULT_SNAPSHOT_DATE,
) -> dict[str, Any]:
    """Build deterministic manifest dictionary for raw CSV snapshots in raw_dir."""
    files_meta: list[dict[str, Any]] = []
    min_dt: datetime | None = None
    max_dt: datetime | None = None

    for filename in sorted(files):
        file_path = raw_dir / filename
        if not file_path.is_file():
            raise FileNotFoundError(f"Expected raw snapshot file not found: {file_path}")

        raw_bytes = file_path.read_bytes()
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        has_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
        embedded_crlf_count = raw_bytes.count(b"\r\n")

        with file_path.open("r", encoding="utf-8", newline="") as fh:
            reader = csv.reader(fh)
            header = next(reader, [])
            ts_idx = (
                header.index("fechaModificacion")
                if "fechaModificacion" in header
                else None
            )
            row_count = 0
            for row in reader:
                row_count += 1
                if ts_idx is not None and ts_idx < len(row) and row[ts_idx]:
                    dt = _parse_timestamp_utc(row[ts_idx])
                    if min_dt is None or dt < min_dt:
                        min_dt = dt
                    if max_dt is None or dt > max_dt:
                        max_dt = dt

        files_meta.append(
            {
                "filename": filename,
                "path": _manifest_display_path(raw_dir, filename),
                "rows": row_count,
                "columns": len(header),
                "column_names": header,
                "byte_size": len(raw_bytes),
                "sha256": sha256,
                "encoding": "utf-8",
                "has_bom": has_bom,
                "embedded_crlf_count": embedded_crlf_count,
            }
        )

    return {
        "schema_version": "1.0",
        "source_portal": source_portal,
        "api_endpoint": api_endpoint,
        "snapshot_date": snapshot_date,
        "temporal_coverage": {
            "min_fecha_modificacion": (
                _format_timestamp_rfc3339(min_dt) if min_dt is not None else None
            ),
            "max_fecha_modificacion": (
                _format_timestamp_rfc3339(max_dt) if max_dt is not None else None
            ),
        },
        "files": files_meta,
    }


def write_raw_manifest(
    raw_dir: Path,
    manifest_path: Path | None = None,
    *,
    files: Sequence[str] = RAW_SNAPSHOT_FILES,
    snapshot_date: str = DEFAULT_SNAPSHOT_DATE,
) -> Path:
    """Write deterministic UTF-8 no-BOM LF manifest.json for raw snapshots."""
    target = manifest_path or (raw_dir / "manifest.json")
    manifest = build_raw_manifest(
        raw_dir,
        files=files,
        snapshot_date=snapshot_date,
    )
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(
        json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
        encoding="utf-8",
        newline="\n",
    )
    return target


def verify_raw_manifest(
    raw_dir: Path,
    manifest_path: Path | None = None,
) -> list[str]:
    """Verify raw CSV snapshots against manifest.json; returns list of mismatches."""
    target = manifest_path or (raw_dir / "manifest.json")
    if not target.is_file():
        return [f"Manifest file not found: {target}"]

    try:
        manifest = json.loads(target.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        return [f"Failed to read manifest {target}: {exc}"]

    if not isinstance(manifest, dict):
        return [f"Manifest {target} must be a JSON object."]

    entries = manifest.get("files")
    if not isinstance(entries, list) or not entries:
        return [f"Manifest {target} has missing or empty 'files' list."]

    errors: list[str] = []
    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            errors.append(f"Manifest entry #{idx} must be a JSON object.")
            continue

        filename = entry.get("filename")
        if not isinstance(filename, str) or not filename:
            errors.append("Manifest entry missing 'filename'.")
            continue

        file_path = raw_dir / filename
        if not file_path.is_file():
            errors.append(f"Missing raw file: {file_path}")
            continue

        raw_bytes = file_path.read_bytes()
        actual_size = len(raw_bytes)
        expected_size = entry.get("byte_size")
        if expected_size is not None and actual_size != expected_size:
            errors.append(
                f"{filename}: byte_size mismatch (expected {expected_size}, got {actual_size})"
            )

        actual_sha = hashlib.sha256(raw_bytes).hexdigest()
        expected_sha = entry.get("sha256")
        if actual_sha != expected_sha:
            errors.append(
                f"{filename}: sha256 mismatch (expected {expected_sha}, got {actual_sha})"
            )

        actual_bom = raw_bytes.startswith(b"\xef\xbb\xbf")
        if "has_bom" in entry and actual_bom != entry["has_bom"]:
            errors.append(
                f"{filename}: has_bom mismatch (expected {entry['has_bom']}, got {actual_bom})"
            )

        actual_crlf = raw_bytes.count(b"\r\n")
        if (
            "embedded_crlf_count" in entry
            and actual_crlf != entry["embedded_crlf_count"]
        ):
            errors.append(
                f"{filename}: embedded_crlf_count mismatch "
                f"(expected {entry['embedded_crlf_count']}, got {actual_crlf})"
            )

        try:
            with file_path.open("r", encoding="utf-8", newline="") as fh:
                reader = csv.reader(fh)
                header = next(reader, [])
                actual_rows = sum(1 for _ in reader)
        except (UnicodeDecodeError, csv.Error, OSError) as exc:
            errors.append(f"{filename}: failed to parse as UTF-8 CSV ({exc})")
            continue

        expected_rows = entry.get("rows")
        if expected_rows is not None and actual_rows != expected_rows:
            errors.append(
                f"{filename}: row count mismatch (expected {expected_rows}, got {actual_rows})"
            )

        expected_cols = entry.get("columns")
        if expected_cols is not None and len(header) != expected_cols:
            errors.append(
                f"{filename}: column count mismatch (expected {expected_cols}, got {len(header)})"
            )

        expected_names = entry.get("column_names")
        if expected_names is not None and header != expected_names:
            errors.append(f"{filename}: column_names mismatch")

    return errors


def _parse_retry_after(header_value: str | None) -> float | None:
    if not header_value:
        return None
    try:
        seconds = float(header_value.strip())
    except ValueError:
        return None
    if not math.isfinite(seconds) or seconds < 0:
        return None
    return min(seconds, MAX_RETRY_AFTER_SECONDS)


def _safe_int(value: Any) -> int | None:
    if _is_missing(value) or isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        if math.isfinite(value) and value.is_integer():
            return int(value)
        return None
    cleaned = str(value).strip()
    if _FLOATIFIED_INT_RE.fullmatch(cleaned):
        return int(cleaned.split(".", 1)[0])
    return None


def _validate_target_directory(path: Path, label: str) -> None:
    """Ensure neither path nor any existing ancestor is a regular file."""
    for candidate in (path, *path.parents):
        if candidate.exists() and not candidate.is_dir():
            raise ValueError(f"{label} is not a directory: {candidate}")


def _write_entidades_csv(path: Path, items: Sequence[Mapping[str, Any]]) -> None:
    """Write fetched entidadesMercado records as UTF-8 no-BOM LF CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=list(ENTIDADES_RAW_FIELDNAMES),
            extrasaction="ignore",
            lineterminator="\n",
        )
        writer.writeheader()
        for item in items:
            row: dict[str, Any] = {}
            for key in ENTIDADES_RAW_FIELDNAMES:
                val = item.get(key)
                if val is None:
                    row[key] = ""
                elif key == "tipoEntidad" and isinstance(val, (dict, list)):
                    row[key] = repr(val)
                else:
                    row[key] = val
            writer.writerow(row)


def _write_tipos_csv(path: Path, items: Sequence[Mapping[str, Any]]) -> None:
    """Write fetched puntosAtencion/tipos records as UTF-8 no-BOM LF CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=list(TIPOS_RAW_FIELDNAMES),
            extrasaction="ignore",
            lineterminator="\n",
        )
        writer.writeheader()
        for item in items:
            writer.writerow(
                {
                    key: ("" if item.get(key) is None else item.get(key))
                    for key in TIPOS_RAW_FIELDNAMES
                }
            )


def _validate_live_entidades_catalog(items: Sequence[Mapping[str, Any]]) -> list[int]:
    """Validate live /api/v1/entidadesMercado records fail-fast and return sorted codEntidad IDs."""
    if not items:
        raise ASFIRequestError(
            "ASFI entidadesMercado endpoint returned an empty catalog."
        )
    entidad_ids: set[int] = set()
    for idx, row in enumerate(items):
        missing = [k for k in ENTIDADES_RAW_FIELDNAMES if k not in row]
        if missing:
            raise ASFIRequestError(
                f"Schema drift in ASFI entidadesMercado record #{idx}: "
                f"missing required key(s) {', '.join(missing)}"
            )
        ent_id = _safe_int(row.get("codEntidad"))
        if ent_id is None:
            raise ASFIRequestError(
                f"Invalid codEntidad in ASFI entidadesMercado record #{idx}: "
                f"{row.get('codEntidad')!r}"
            )
        entidad_ids.add(ent_id)
    return sorted(entidad_ids)


def _validate_live_tipos_catalog(items: Sequence[Mapping[str, Any]]) -> list[str]:
    """Validate live /api/v1/puntosAtencion/tipos records fail-fast and return sorted cgrupo codes."""
    if not items:
        raise ASFIRequestError(
            "ASFI puntosAtencion/tipos endpoint returned an empty catalog."
        )
    grupo_codes: set[str] = set()
    for idx, row in enumerate(items):
        missing = [k for k in TIPOS_RAW_FIELDNAMES if k not in row]
        if missing:
            raise ASFIRequestError(
                f"Schema drift in ASFI puntosAtencion/tipos record #{idx}: "
                f"missing required key(s) {', '.join(missing)}"
            )
        raw_grupo = row.get("cgrupo")
        raw_codigo = row.get("ccodigo")
        cgrupo = "" if _is_missing(raw_grupo) else str(raw_grupo).strip()
        ccodigo = "" if _is_missing(raw_codigo) else str(raw_codigo).strip()
        if not cgrupo:
            raise ASFIRequestError(
                f"Empty cgrupo in ASFI puntosAtencion/tipos record #{idx}."
            )
        if not ccodigo:
            raise ASFIRequestError(
                f"Empty ccodigo in ASFI puntosAtencion/tipos record #{idx}."
            )
        grupo_codes.add(cgrupo)
    return sorted(grupo_codes)


def _load_local_entidades_ids(path: Path) -> list[int]:
    """Load and validate codEntidad IDs from a local entidades_mercado.csv catalog."""
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or "codEntidad" not in reader.fieldnames:
            raise ValueError(
                f"Local entidades catalog {path} is missing required column 'codEntidad'."
            )
        entidad_ids: set[int] = set()
        for row_num, row in enumerate(reader, start=2):
            ent_id = _safe_int(row.get("codEntidad"))
            if ent_id is None:
                raise ValueError(
                    f"Invalid codEntidad on row {row_num} of {path}: "
                    f"{row.get('codEntidad')!r}"
                )
            entidad_ids.add(ent_id)
    if not entidad_ids:
        raise ValueError(
            f"Local entidades catalog {path} contains no entity records."
        )
    return sorted(entidad_ids)


def _load_local_grupo_codes(path: Path) -> list[str]:
    """Load and validate cgrupo codes from a local puntosAtencion_tipos.csv catalog."""
    with path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        if not reader.fieldnames or "cgrupo" not in reader.fieldnames:
            raise ValueError(
                f"Local tipos catalog {path} is missing required column 'cgrupo'."
            )
        grupo_codes: set[str] = set()
        for row_num, row in enumerate(reader, start=2):
            raw_grp = row.get("cgrupo")
            grp = "" if raw_grp is None else str(raw_grp).strip()
            if not grp:
                raise ValueError(f"Empty cgrupo on row {row_num} of {path}.")
            grupo_codes.add(grp)
    if not grupo_codes:
        raise ValueError(
            f"Local tipos catalog {path} contains no PAF type records."
        )
    return sorted(grupo_codes)


class ASFIExtractor:
    """Polite, sequential, cache-backed ASFI Digital API extractor."""

    def __init__(
        self,
        config: ExtractConfig,
        *,
        client: httpx.Client | None = None,
        transport: httpx.BaseTransport | None = None,
        sleep_fn: Callable[[float], None] = time.sleep,
    ) -> None:
        self.config = config
        self._sleep_fn = sleep_fn
        self._owns_client = client is None
        if client is not None:
            self._client = client
        else:
            self._client = httpx.Client(
                timeout=config.timeout_seconds,
                transport=transport,
                follow_redirects=True,
            )
        self._http_requests = 0

    def __enter__(self) -> ASFIExtractor:
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        self.close()

    def close(self) -> None:
        if self._owns_client:
            self._client.close()

    def _resolve_api_key(self) -> str:
        key = self.config.api_key or os.environ.get("ASFI_API_KEY")
        if not key or not key.strip():
            raise ASFIAuthError(
                "ASFI API key is required for live HTTP extraction. "
                "Set the ASFI_API_KEY environment variable or pass --api-key."
            )
        return key.strip()

    def _build_url(self, cod_dept: str, cod_entidad: int, cgrupo: str) -> str:
        base = self.config.base_url.strip().rstrip("/")
        path = PAF_BUSQUEDA_PATH.format(
            cod_departamento=quote(str(cod_dept), safe=""),
            cod_entidad=quote(str(cod_entidad), safe=""),
            cgrupo=quote(str(cgrupo), safe=""),
        )
        return f"{base}{path}"

    def fetch_entidades(self) -> list[dict[str, Any]]:
        """Fetch market entities catalog from /api/v1/entidadesMercado."""
        base = self.config.base_url.strip().rstrip("/")
        return self._get_json(f"{base}{ENTIDADES_MERCADO_PATH}")

    def fetch_tipos(self) -> list[dict[str, Any]]:
        """Fetch PAF types catalog from /api/v1/puntosAtencion/tipos."""
        base = self.config.base_url.strip().rstrip("/")
        return self._get_json(f"{base}{PAF_TIPOS_PATH}")

    def _cache_file_path(
        self, cod_dept: str, cod_entidad: int, cgrupo: str
    ) -> Path | None:
        if self.config.cache_dir is None:
            return None
        safe_dept = re.sub(r"[^A-Za-z0-9_-]+", "_", str(cod_dept))
        safe_group = re.sub(r"[^A-Za-z0-9_-]+", "_", str(cgrupo))
        return self.config.cache_dir / f"paf_{safe_dept}_{cod_entidad}_{safe_group}.json"

    def _get_json(self, url: str) -> list[dict[str, Any]]:
        api_key = self._resolve_api_key()

        if self._http_requests > 0 and self.config.delay_seconds > 0:
            self._sleep_fn(self.config.delay_seconds)
        self._http_requests += 1

        headers = dict(DEFAULT_HEADERS)
        headers["apikey"] = api_key

        last_error: Exception | None = None
        for attempt in range(self.config.max_retries + 1):
            try:
                response = self._client.get(url, headers=headers)
            except (httpx.TimeoutException, httpx.TransportError) as exc:
                last_error = exc
                if attempt >= self.config.max_retries:
                    raise ASFIRequestError(
                        f"ASFI request failed after {attempt + 1} attempts for {url}: {exc}"
                    ) from exc
                wait = self.config.backoff_base_seconds * (2**attempt)
                self._sleep_fn(wait)
                continue

            status = response.status_code
            if status in (401, 403):
                raise ASFIAuthError(
                    f"ASFI API rejected credentials with HTTP {status} for {url}"
                )
            if status in (204, 404):
                return []
            if status in RETRYABLE_STATUS_CODES:
                last_error = ASFIRequestError(f"HTTP {status} for {url}")
                if attempt >= self.config.max_retries:
                    raise ASFIRequestError(
                        f"ASFI request returned HTTP {status} after {attempt + 1} attempts for {url}"
                    )
                retry_after = _parse_retry_after(response.headers.get("Retry-After"))
                if retry_after is not None:
                    wait = max(self.config.delay_seconds, retry_after)
                else:
                    wait = self.config.backoff_base_seconds * (2**attempt)
                self._sleep_fn(wait)
                continue
            if status >= 400:
                raise ASFIRequestError(
                    f"ASFI request failed with non-retryable HTTP {status} for {url}"
                )

            try:
                payload = response.json()
            except ValueError as exc:
                raise ASFIRequestError(
                    f"Invalid JSON response from ASFI for {url}: {exc}"
                ) from exc
            return extract_payload_items(payload)

        raise ASFIRequestError(f"ASFI request failed for {url}: {last_error}")

    def _write_cache_snapshot(
        self,
        cache_path: Path,
        *,
        cod_dept: str,
        cod_entidad: int,
        cgrupo: str,
        items: list[dict[str, Any]],
    ) -> None:
        cache_path.parent.mkdir(parents=True, exist_ok=True)
        canonical_items = json.dumps(
            items,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
        envelope = {
            "query": {
                "cod_departamento": str(cod_dept),
                "cod_entidad": int(cod_entidad),
                "cgrupo": str(cgrupo),
            },
            "items": items,
            "raw_sha256": hashlib.sha256(canonical_items).hexdigest(),
        }
        tmp_path = cache_path.with_suffix(".json.tmp")
        tmp_path.write_text(
            json.dumps(envelope, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        tmp_path.replace(cache_path)

    def write_cache_manifest(self) -> Path | None:
        """Write deterministic SHA-256 manifest for all raw response cache files."""
        if self.config.cache_dir is None or not self.config.cache_dir.exists():
            return None
        cache_files = sorted(
            p
            for p in self.config.cache_dir.glob("paf_*.json")
            if p.is_file()
        )
        entries = [
            {
                "filename": p.name,
                "byte_size": p.stat().st_size,
                "sha256": sha256_file(p),
            }
            for p in cache_files
        ]
        manifest = {
            "schema_version": "1.0",
            "cache_files_count": len(entries),
            "files": entries,
        }
        manifest_path = self.config.cache_dir / "cache_manifest.json"
        manifest_path.write_text(
            json.dumps(manifest, indent=2, ensure_ascii=False, allow_nan=False) + "\n",
            encoding="utf-8",
            newline="\n",
        )
        return manifest_path

    def _read_cache_snapshot(
        self,
        cache_path: Path,
        *,
        cod_dept: str,
        cod_entidad: int,
        cgrupo: str,
    ) -> list[dict[str, Any]]:
        """Read and verify a cached combination snapshot fail-closed."""
        try:
            cached = json.loads(cache_path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ASFICacheError(
                f"Cache integrity check failed for {cache_path}: {exc}"
            ) from exc

        if not isinstance(cached, dict):
            raise ASFICacheError(
                f"Cache integrity check failed for {cache_path}: "
                f"expected JSON object, got {type(cached).__name__}"
            )

        expected_query = {
            "cod_departamento": str(cod_dept),
            "cod_entidad": int(cod_entidad),
            "cgrupo": str(cgrupo),
        }
        cached_query = cached.get("query")
        if (
            not isinstance(cached_query, dict)
            or isinstance(cached_query.get("cod_entidad"), bool)
            or cached_query != expected_query
        ):
            raise ASFICacheError(
                f"Cache integrity check failed for {cache_path}: "
                f"query mismatch (expected {expected_query!r}, actual {cached_query!r})"
            )

        items = cached.get("items")
        if not isinstance(items, list) or not all(
            isinstance(item, dict) for item in items
        ):
            raise ASFICacheError(
                f"Cache integrity check failed for {cache_path}: "
                "'items' must be a list of JSON objects"
            )

        expected_sha = cached.get("raw_sha256")
        if not isinstance(expected_sha, str) or len(expected_sha) != 64:
            raise ASFICacheError(
                f"Cache integrity check failed for {cache_path}: "
                "missing or malformed 'raw_sha256'"
            )

        try:
            canonical_items = json.dumps(
                items,
                ensure_ascii=False,
                sort_keys=True,
                separators=(",", ":"),
                allow_nan=False,
            ).encode("utf-8")
        except (TypeError, ValueError) as exc:
            raise ASFICacheError(
                f"Cache integrity check failed for {cache_path}: "
                f"invalid items payload ({exc})"
            ) from exc

        actual_sha = hashlib.sha256(canonical_items).hexdigest()
        if expected_sha != actual_sha:
            raise ASFICacheError(
                f"Cache integrity check failed for {cache_path}: "
                f"raw_sha256 mismatch (expected {expected_sha!r}, actual {actual_sha!r})"
            )

        return items

    def fetch_combination(
        self,
        cod_dept: str,
        cod_entidad: int,
        cgrupo: str,
    ) -> tuple[list[dict[str, Any]], bool]:
        """Fetch one (dept, entity, group) query without overwriting native API keys."""
        cache_path = self._cache_file_path(cod_dept, cod_entidad, cgrupo)
        cache_hit = False

        if self.config.use_cache and cache_path is not None and cache_path.is_file():
            raw_items = self._read_cache_snapshot(
                cache_path,
                cod_dept=cod_dept,
                cod_entidad=cod_entidad,
                cgrupo=cgrupo,
            )
            cache_hit = True
        else:
            url = self._build_url(cod_dept, cod_entidad, cgrupo)
            raw_items = self._get_json(url)
            if cache_path is not None:
                self._write_cache_snapshot(
                    cache_path,
                    cod_dept=cod_dept,
                    cod_entidad=cod_entidad,
                    cgrupo=cgrupo,
                    items=raw_items,
                )

        # Preserve every native API key verbatim; attach query provenance separately.
        annotated: list[dict[str, Any]] = []
        for item in raw_items:
            row = dict(item)
            row.setdefault("cod_departamento", str(cod_dept))
            row["query_cod_departamento"] = str(cod_dept)
            row["query_cod_entidad"] = int(cod_entidad)
            row["query_cgrupo"] = str(cgrupo)
            annotated.append(row)

        return annotated, cache_hit

    def extract_all(
        self,
        raw_dir: Path,
        *,
        output_csv: Path | None = None,
        departamentos: Sequence[str] | None = None,
        entidades: Sequence[int] | None = None,
        grupos: Sequence[str] | None = None,
        refresh_catalogs: bool = False,
    ) -> ExtractSummary:
        """Run sequential extraction across catalogs and (departamento, entidad, grupo) combinations."""
        _validate_target_directory(raw_dir, "Raw/output directory path")
        target_csv = output_csv or (raw_dir / "puntosAtencion_busqueda_completo.csv")
        if target_csv.exists() and target_csv.is_dir():
            raise ValueError(f"Output CSV path is a directory: {target_csv}")
        _validate_target_directory(target_csv.parent, "Output CSV parent path")

        entidades_csv = raw_dir / "entidades_mercado.csv"
        tipos_csv = raw_dir / "puntosAtencion_tipos.csv"

        need_fetch_entidades = entidades is None and (
            refresh_catalogs or not entidades_csv.is_file()
        )
        need_fetch_tipos = grupos is None and (
            refresh_catalogs or not tipos_csv.is_file()
        )

        if need_fetch_entidades or need_fetch_tipos:
            self._resolve_api_key()

        start_requests = self._http_requests

        fetched_entidades: list[dict[str, Any]] | None = None
        if entidades is not None:
            entidad_ids = sorted({int(e) for e in entidades})
        elif not need_fetch_entidades:
            entidad_ids = _load_local_entidades_ids(entidades_csv)
        else:
            fetched_entidades = self.fetch_entidades()
            entidad_ids = _validate_live_entidades_catalog(fetched_entidades)

        fetched_tipos: list[dict[str, Any]] | None = None
        if grupos is not None:
            cleaned_grupos = [str(g).strip() for g in grupos]
            if any(not g for g in cleaned_grupos):
                raise ValueError("Grupo filter values must be non-empty strings.")
            grupo_codes = sorted(set(cleaned_grupos))
        elif not need_fetch_tipos:
            grupo_codes = _load_local_grupo_codes(tipos_csv)
        else:
            fetched_tipos = self.fetch_tipos()
            grupo_codes = _validate_live_tipos_catalog(fetched_tipos)

        if departamentos is not None:
            cleaned_depts = [str(d).strip() for d in departamentos]
            if any(not d for d in cleaned_depts):
                raise ValueError(
                    "Departamento filter values must be non-empty strings."
                )
            dept_codes = list(dict.fromkeys(cleaned_depts))
        else:
            dept_codes = list(DEPARTAMENTOS.keys())

        combinations = [
            (dept, ent, grp)
            for dept in dept_codes
            for ent in entidad_ids
            for grp in grupo_codes
        ]

        # Validate API key before the loop if any combination requires live HTTP.
        if combinations:
            needs_live_combo = any(
                not (
                    self.config.use_cache
                    and (cp := self._cache_file_path(d, e, g)) is not None
                    and cp.is_file()
                )
                for d, e, g in combinations
            )
            if needs_live_combo:
                self._resolve_api_key()

        cache_hits = 0
        successful = 0
        failed = 0
        raw_items_received = 0
        mismatched_filtered = 0
        duplicate_skipped = 0
        kept_by_paf: dict[int, dict[str, Any]] = {}
        fallback_rows: list[dict[str, Any]] = []
        last_request_error: ASFIRequestError | None = None

        for cod_dept, cod_entidad, cgrupo in combinations:
            try:
                items, was_cached = self.fetch_combination(
                    cod_dept, cod_entidad, cgrupo
                )
            except (ASFIAuthError, ASFICacheError):
                raise
            except ASFIRequestError as exc:
                failed += 1
                last_request_error = exc
                if self.config.fail_fast:
                    raise
                continue

            successful += 1
            if was_cached:
                cache_hits += 1

            raw_items_received += len(items)
            for item in items:
                native_ent = _safe_int(item.get("codigoEntidad"))
                native_grp = item.get("cgrupo")
                native_grp_clean = (
                    str(native_grp).strip() if native_grp is not None else None
                )

                ent_mismatch = native_ent is not None and native_ent != cod_entidad
                grp_mismatch = (
                    native_grp_clean is not None and native_grp_clean != cgrupo
                )
                if ent_mismatch or grp_mismatch:
                    mismatched_filtered += 1
                    continue

                paf_id = _safe_int(item.get("codigoPAF"))
                enriched = enrich_paf_record(item)
                if paf_id is None:
                    fallback_rows.append(enriched)
                elif paf_id in kept_by_paf:
                    duplicate_skipped += 1
                else:
                    kept_by_paf[paf_id] = enriched

        if combinations and successful == 0 and failed > 0:
            raise ASFIRequestError(
                f"All {failed} ASFI API combination requests failed "
                f"(last error: {last_request_error})"
            ) from last_request_error

        ordered_rows = [kept_by_paf[k] for k in sorted(kept_by_paf)] + fallback_rows

        if fetched_entidades is not None:
            _write_entidades_csv(entidades_csv, fetched_entidades)
        if fetched_tipos is not None:
            _write_tipos_csv(tipos_csv, fetched_tipos)

        target_csv.parent.mkdir(parents=True, exist_ok=True)
        with target_csv.open("w", encoding="utf-8", newline="") as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=list(EXTRACTED_PAF_FIELDNAMES),
                extrasaction="ignore",
                lineterminator="\n",
            )
            writer.writeheader()
            for row in ordered_rows:
                writer.writerow(
                    {
                        k: ("" if row.get(k) is None else row.get(k))
                        for k in EXTRACTED_PAF_FIELDNAMES
                    }
                )

        cache_manifest_path = self.write_cache_manifest()

        if target_csv.parent.resolve() == raw_dir.resolve():
            manifest_files = [
                name for name in RAW_SNAPSHOT_FILES if (raw_dir / name).is_file()
            ]
            if target_csv.name not in manifest_files:
                manifest_files.append(target_csv.name)
            manifest_path = write_raw_manifest(raw_dir, files=sorted(manifest_files))
        else:
            manifest_path = write_raw_manifest(
                target_csv.parent,
                files=[target_csv.name],
            )

        return ExtractSummary(
            total_combinations=len(combinations),
            cache_hits=cache_hits,
            http_requests=self._http_requests - start_requests,
            successful_combinations=successful,
            failed_combinations=failed,
            raw_items_received=raw_items_received,
            mismatched_items_filtered=mismatched_filtered,
            duplicate_pafs_skipped=duplicate_skipped,
            rows_written=len(ordered_rows),
            output_csv=target_csv,
            manifest_path=manifest_path,
            cache_manifest_path=cache_manifest_path,
        )
