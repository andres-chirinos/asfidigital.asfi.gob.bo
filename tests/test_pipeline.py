"""Offline unit, reconciliation, parity, and determinism tests for the ASFI pipeline."""

from __future__ import annotations

import csv
import http.server
import json
import math
import re
import shutil
import socketserver
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import duckdb
import httpx
import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from click.testing import CliRunner

from asfidigital import ASFICacheError as ExportedASFICacheError
from asfidigital.cli import main as cli_main
from asfidigital.extract import (
    ASFIAuthError,
    ASFICacheError,
    ASFIExtractor,
    ASFIRequestError,
    DEFAULT_DELAY_SECONDS,
    EXTRACTED_PAF_FIELDNAMES,
    ExtractConfig,
    _parse_retry_after,
    _parse_timestamp_utc,
    _safe_int,
    build_raw_manifest,
    build_slug_paf,
    count_csv_rows,
    extract_payload_items,
    parse_strong_html_sections,
    sha256_file,
    verify_raw_manifest,
    write_raw_manifest,
)
from asfidigital.transform import (
    BOLIVIA_LAT_MAX,
    BOLIVIA_LAT_MIN,
    BOLIVIA_LON_MAX,
    BOLIVIA_LON_MIN,
    _parse_bool,
    _parse_utc_timestamp,
    deduplicate_paf_rows,
    parse_tipo_entidad,
    reconcile_coordinates,
    run_transform,
)

REPO_ROOT = Path(__file__).resolve().parents[1]
RAW_DIR = REPO_ROOT / "data" / "raw"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"
SRC_DIR = REPO_ROOT / "src" / "asfidigital"

EXPECTED_RAW_SNAPSHOTS: dict[str, tuple[str, int, int]] = {
    "entidades_mercado.csv": (
        "a63dd6df1e8a783e25dfa1dbdf7a8f491dbe877fdd11806cc8d4a2396d737334",
        51619,
        344,
    ),
    "puntosAtencion_tipos.csv": (
        "e96e83ca3fa19ce3d4a933c3329d314b9db6d115954727f7bc1f9f4bcd53914c",
        2961,
        31,
    ),
    "puntosAtencion_busqueda_completo.csv": (
        "e468941916847b73ba7f31da8c452bc61864fc673dfe98838fa27aedbb366bf1",
        11988359,
        11828,
    ),
}

EXPECTED_DUPLICATE_PAF_IDS = {
    1634,
    18246,
    19515,
    20780,
    20782,
    21008,
    21091,
    21154,
    23351,
    23352,
    23745,
    29616,
    36990,
    36991,
}

EXPECTED_QUARANTINE_PAF_IDS = {
    17885,
    19355,
    21218,
    21646,
    34102,
    37085,
    37089,
}

EXPECTED_REPAIRED_COUNT = 33


def _load_csv_dicts(path: Path) -> list[dict[str, str]]:
    with path.open("r", encoding="utf-8", newline="") as fh:
        return list(csv.DictReader(fh))


# =============================================================================
# Group A — Raw Snapshot Preservation, Manifest & Legacy Cleanup
# =============================================================================


def test_raw_manifest_exists_and_valid_schema() -> None:
    manifest_path = RAW_DIR / "manifest.json"
    assert manifest_path.is_file()

    raw_bytes = manifest_path.read_bytes()
    assert not raw_bytes.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw_bytes

    manifest = json.loads(raw_bytes.decode("utf-8"))
    assert manifest["schema_version"] == "1.0"
    assert manifest["source_portal"] == "https://asfidigital.asfi.gob.bo/"
    assert "temporal_coverage" in manifest

    files = manifest["files"]
    assert isinstance(files, list)
    assert [f["filename"] for f in files] == sorted(EXPECTED_RAW_SNAPSHOTS.keys())
    for entry in files:
        for key in (
            "filename",
            "path",
            "rows",
            "columns",
            "column_names",
            "byte_size",
            "sha256",
            "encoding",
            "has_bom",
            "embedded_crlf_count",
        ):
            assert key in entry

    assert build_raw_manifest(RAW_DIR) == manifest
    assert verify_raw_manifest(RAW_DIR) == []


def test_raw_csv_exact_sha256_bytes_and_rows(tmp_path: Path) -> None:
    manifest = json.loads((RAW_DIR / "manifest.json").read_text(encoding="utf-8"))
    by_name = {entry["filename"]: entry for entry in manifest["files"]}

    for filename, (exp_sha, exp_bytes, exp_rows) in EXPECTED_RAW_SNAPSHOTS.items():
        path = RAW_DIR / filename
        assert path.is_file()
        raw_bytes = path.read_bytes()
        assert not raw_bytes.startswith(b"\xef\xbb\xbf")
        assert len(raw_bytes) == exp_bytes
        assert sha256_file(path) == exp_sha
        assert count_csv_rows(path) == exp_rows

        entry = by_name[filename]
        assert entry["sha256"] == exp_sha
        assert entry["byte_size"] == exp_bytes
        assert entry["rows"] == exp_rows

    # CLI verify-raw exits 0 on intact data and 1 on tampered data
    runner = CliRunner()
    ok_res = runner.invoke(cli_main, ["verify-raw", "--raw-dir", str(RAW_DIR)])
    assert ok_res.exit_code == 0

    tampered_dir = tmp_path / "tampered_raw"
    shutil.copytree(RAW_DIR, tampered_dir)
    tipos_copy = tampered_dir / "puntosAtencion_tipos.csv"
    tipos_copy.write_bytes(tipos_copy.read_bytes() + b"\n")
    bad_res = runner.invoke(cli_main, ["verify-raw", "--raw-dir", str(tampered_dir)])
    assert bad_res.exit_code == 1


def test_legacy_artifacts_removed_and_brand_assets_preserved() -> None:
    removed_paths = [
        REPO_ROOT / "mesh.yml",
        REPO_ROOT / "notebooks",
        REPO_ROOT / "scripts" / "extract.ipynb",
        REPO_ROOT / "data" / "puntosAtencion_busqueda_checkpoint.jsonl",
        REPO_ROOT / "data" / "puntosAtencion_busqueda_progress.txt",
        REPO_ROOT / "data" / "puntosAtencion_busqueda_completo.geojson",
    ]
    for path in removed_paths:
        assert not path.exists(), f"Legacy artifact still exists: {path}"

    assert (REPO_ROOT / "logo.png").is_file()
    assert (REPO_ROOT / "logo_1024.png").is_file()


# =============================================================================
# Group B — Polite Extractor CLI, Auth, Rate Limiting, Retries & No-Stamping
# =============================================================================


def test_no_hardcoded_api_key_or_local_paths_in_src() -> None:
    legacy_secret = "h6zjAJUxQz9QzcylhUmjuyLoHktHulpr"
    legacy_home = "/home/andreschirinos"
    py_files = list(SRC_DIR.rglob("*.py"))
    assert py_files
    for py_file in py_files:
        text = py_file.read_text(encoding="utf-8")
        assert legacy_secret not in text, f"Hardcoded legacy key in {py_file}"
        assert legacy_home not in text, f"Hardcoded local path in {py_file}"


def test_extractor_requires_asfi_api_key_env_var(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.delenv("ASFI_API_KEY", raising=False)
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200, json=[])

    with ASFIExtractor(
        ExtractConfig(api_key=None, delay_seconds=0.0),
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    ) as extractor:
        with pytest.raises(ASFIAuthError, match="ASFI_API_KEY"):
            extractor.fetch_combination("1", 3, "CA")

    assert called is False

    runner = CliRunner()
    res = runner.invoke(cli_main, ["extract", "--raw-dir", str(RAW_DIR)])
    assert res.exit_code != 0
    assert "ASFI_API_KEY" in res.output


def test_extractor_injects_api_key_header_and_parses_payload_shapes(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASFI_API_KEY", "unit-test-token")
    seen_headers: list[dict[str, str]] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen_headers.append(dict(request.headers))
        path = request.url.path
        if path.endswith("/1/3/CA"):
            return httpx.Response(
                200,
                json=[{"codigoPAF": 101, "codigoEntidad": 3, "cgrupo": "CA"}],
            )
        if path.endswith("/2/3/SU"):
            return httpx.Response(
                200,
                json={
                    "content": [
                        {"codigoPAF": 102, "codigoEntidad": 3, "cgrupo": "SU"}
                    ]
                },
            )
        return httpx.Response(200, json=[])

    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.0),
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    ) as extractor:
        items_list, _ = extractor.fetch_combination("1", 3, "CA")
        items_wrapped, _ = extractor.fetch_combination("2", 3, "SU")
        items_empty, _ = extractor.fetch_combination("3", 3, "OE")

    assert len(items_list) == 1 and items_list[0]["codigoPAF"] == 101
    assert len(items_wrapped) == 1 and items_wrapped[0]["codigoPAF"] == 102
    assert items_empty == []

    assert len(seen_headers) == 3
    for hdrs in seen_headers:
        assert hdrs["apikey"] == "unit-test-token"
        assert hdrs["origin"] == "https://asfidigital.asfi.gob.bo"
        assert "application/json" in hdrs["accept"]


def test_extractor_enforces_sequential_concurrency_and_polite_delay(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASFI_API_KEY", "unit-test-token")
    assert 0.3 <= DEFAULT_DELAY_SECONDS <= 0.5

    with pytest.raises(ValueError, match="concurrency=1"):
        ExtractConfig(concurrency=2)
    with pytest.raises(ValueError, match="concurrency=1"):
        ExtractConfig(concurrency=0)

    in_flight = 0
    max_in_flight = 0
    recorded_delays: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal in_flight, max_in_flight
        in_flight += 1
        max_in_flight = max(max_in_flight, in_flight)
        try:
            return httpx.Response(200, json=[])
        finally:
            in_flight -= 1

    with ASFIExtractor(
        ExtractConfig(delay_seconds=DEFAULT_DELAY_SECONDS, concurrency=1),
        transport=httpx.MockTransport(handler),
        sleep_fn=recorded_delays.append,
    ) as extractor:
        for dept in ("1", "2", "3", "4"):
            extractor.fetch_combination(dept, 3, "CA")

    assert max_in_flight == 1
    assert len(recorded_delays) == 3
    assert all(0.3 <= d <= 0.5 for d in recorded_delays)


def test_extractor_retries_with_exponential_backoff_on_5xx_429_and_timeout(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASFI_API_KEY", "unit-test-token")

    # 1. 503 -> 503 -> 200 with exponential backoff
    calls_503 = 0
    delays_503: list[float] = []

    def h_503(request: httpx.Request) -> httpx.Response:
        nonlocal calls_503
        calls_503 += 1
        if calls_503 < 3:
            return httpx.Response(503)
        return httpx.Response(200, json=[{"codigoPAF": 1}])

    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.0, max_retries=3, backoff_base_seconds=0.5),
        transport=httpx.MockTransport(h_503),
        sleep_fn=delays_503.append,
    ) as extractor:
        items, _ = extractor.fetch_combination("1", 3, "CA")
    assert len(items) == 1
    assert calls_503 == 3
    assert len(delays_503) == 2
    assert delays_503[1] > delays_503[0] > 0

    # 2. 429 with Retry-After -> 200
    calls_429 = 0
    delays_429: list[float] = []

    def h_429(request: httpx.Request) -> httpx.Response:
        nonlocal calls_429
        calls_429 += 1
        if calls_429 == 1:
            return httpx.Response(429, headers={"Retry-After": "2"})
        return httpx.Response(200, json=[{"codigoPAF": 2}])

    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.35, max_retries=2),
        transport=httpx.MockTransport(h_429),
        sleep_fn=delays_429.append,
    ) as extractor:
        items, _ = extractor.fetch_combination("1", 3, "CA")
    assert len(items) == 1
    assert calls_429 == 2
    assert delays_429 == [2.0]

    # 3. httpx.ReadTimeout -> 200
    calls_to = 0
    delays_to: list[float] = []

    def h_timeout(request: httpx.Request) -> httpx.Response:
        nonlocal calls_to
        calls_to += 1
        if calls_to == 1:
            raise httpx.ReadTimeout("simulated timeout", request=request)
        return httpx.Response(200, json=[{"codigoPAF": 3}])

    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.0, max_retries=2, backoff_base_seconds=0.25),
        transport=httpx.MockTransport(h_timeout),
        sleep_fn=delays_to.append,
    ) as extractor:
        items, _ = extractor.fetch_combination("1", 3, "CA")
    assert len(items) == 1
    assert calls_to == 2
    assert delays_to == [0.25]

    # 4. Persistent 500 terminates after max_retries + 1 attempts
    calls_500 = 0

    def h_500(request: httpx.Request) -> httpx.Response:
        nonlocal calls_500
        calls_500 += 1
        return httpx.Response(500)

    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.0, max_retries=2, backoff_base_seconds=0.1),
        transport=httpx.MockTransport(h_500),
        sleep_fn=lambda _: None,
    ) as extractor:
        with pytest.raises(ASFIRequestError):
            extractor.fetch_combination("1", 3, "CA")
    assert calls_500 == 3  # max_retries + 1

    # 5. 404 returns empty in 1 attempt, 400 raises ASFIRequestError in 1 attempt, 401 raises ASFIAuthError in 1 attempt
    for code, expected_exc in [(404, None), (400, ASFIRequestError), (401, ASFIAuthError)]:
        calls = 0

        def h_code(request: httpx.Request, status: int = code) -> httpx.Response:
            nonlocal calls
            calls += 1
            return httpx.Response(status)

        with ASFIExtractor(
            ExtractConfig(delay_seconds=0.0, max_retries=3),
            transport=httpx.MockTransport(h_code),
            sleep_fn=lambda _: None,
        ) as extractor:
            if expected_exc is None:
                res, _ = extractor.fetch_combination("1", 3, "CA")
                assert res == []
            else:
                with pytest.raises(expected_exc):
                    extractor.fetch_combination("1", 3, "CA")
        assert calls == 1


def test_extractor_no_query_param_stamping_and_raw_cache_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    secret = "super-secret-do-not-cache"
    monkeypatch.setenv("ASFI_API_KEY", secret)
    cache_dir = tmp_path / "cache"
    http_calls = 0
    sleeps: list[float] = []

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal http_calls
        http_calls += 1
        return httpx.Response(
            200,
            json=[
                {
                    "codigoPAF": 19515,
                    "codigoEntidad": 19,
                    "cgrupo": "VC",
                    "ctipoSucursal": "S04 ",
                    "desGrupo": "Ventanilla de Cobranza",
                    "entidad": "BANCO FIE S.A.",
                    "departamento": "La Paz",
                    "contenidoHTML": "<div><strong>Direccion:</strong> Av. Arce 123</div>",
                }
            ],
        )

    config = ExtractConfig(delay_seconds=0.35, cache_dir=cache_dir, use_cache=True)
    with ASFIExtractor(
        config,
        transport=httpx.MockTransport(handler),
        sleep_fn=sleeps.append,
    ) as extractor:
        rows_1, hit_1 = extractor.fetch_combination("2", 20, "SU")
        cache_manifest_path = extractor.write_cache_manifest()
        rows_2, hit_2 = extractor.fetch_combination("2", 20, "SU")

    assert hit_1 is False
    assert hit_2 is True
    assert http_calls == 1
    assert sleeps == []

    # Authoritative API keys MUST NOT be overwritten by query parameters
    assert rows_1[0]["codigoEntidad"] == 19
    assert rows_1[0]["cgrupo"] == "VC"
    assert rows_1[0]["ctipoSucursal"] == "S04 "
    assert rows_1[0]["desGrupo"] == "Ventanilla de Cobranza"
    # Query provenance stored separately
    assert rows_1[0]["query_cod_departamento"] == "2"
    assert rows_1[0]["query_cod_entidad"] == 20
    assert rows_1[0]["query_cgrupo"] == "SU"
    assert rows_2 == rows_1

    # Cache manifest integrity & zero secret leakage
    assert cache_manifest_path is not None and cache_manifest_path.is_file()
    cache_manifest = json.loads(cache_manifest_path.read_text(encoding="utf-8"))
    assert cache_manifest["cache_files_count"] == 1
    cached_entry = cache_manifest["files"][0]
    cached_file = cache_dir / cached_entry["filename"]
    assert sha256_file(cached_file) == cached_entry["sha256"]
    assert secret not in cached_file.read_text(encoding="utf-8")
    assert secret not in cache_manifest_path.read_text(encoding="utf-8")


# =============================================================================
# Group C — HTML Parsing & Slug Generation Unit Tests + Full Raw Parity
# =============================================================================


def test_parse_strong_html_sections_primary_strong_tags() -> None:
    sample_html = (
        '<body><div id="content">'
        "<strong>Entidad:</strong> Banco Demo<br/>"
        "<strong>Direccion:</strong> Av. 16 de Julio N&deg; 1490<br/>Zona Central\r\n"
        "<strong>Tel&eacute;fono:</strong> 2-2312345<br/>"
        "<strong>Horarios de Atenci&oacute;n:</strong><br/>"
        "LU-08:30-16:30<br/>MA-08:30-16:30<br/>"
        "</div></body>"
    )
    parsed = parse_strong_html_sections(sample_html)
    assert parsed["direccion"] == "Av. 16 de Julio N° 1490 | Zona Central"
    assert parsed["telefono"] == "2-2312345"
    assert parsed["horarios"] == ["LU-08:30-16:30", "MA-08:30-16:30"]


def test_parse_strong_html_sections_edge_cases_and_fallback() -> None:
    for non_digit in ("-", "S/N", "   ", "No disponible"):
        html = f"<strong>Direccion:</strong> Calle A<strong>Teléfono:</strong> {non_digit}"
        assert parse_strong_html_sections(html)["telefono"] is None

    # Accented fallback without <strong> tags
    plain = (
        "Dirección: Plaza 25 de Mayo 10\n"
        "Teléfono: 4-6451234\n"
        "Horarios de Atención:\n"
        "LU-09:00-15:00\n"
        "VI-09:00-15:00"
    )
    parsed = parse_strong_html_sections(plain)
    assert parsed["direccion"] == "Plaza 25 de Mayo 10"
    assert parsed["telefono"] == "4-6451234"
    assert parsed["horarios"] == ["LU-09:00-15:00", "VI-09:00-15:00"]

    assert parse_strong_html_sections("") == {
        "direccion": None,
        "telefono": None,
        "horarios": [],
    }
    assert parse_strong_html_sections(None) == {
        "direccion": None,
        "telefono": None,
        "horarios": [],
    }


def test_build_slug_paf_deterministic_and_accent_folding() -> None:
    row = {
        "codigoPAF": "19705.0",
        "entidad": "Banco Múltiple Ñandú S.A.",
        "html_direccion": "Av. Arce #123 / Esq. Colón",
        "departamento": "Potosí",
    }
    slug_1 = build_slug_paf(row)
    slug_2 = build_slug_paf(row)
    assert slug_1 == slug_2
    assert slug_1 == "19705-banco-multiple-nandu-s-a-av-arce-123-esq-colon-potosi"
    assert re.fullmatch(r"[a-z0-9-]+", slug_1) is not None

    # Accent folding invariance: "Potosi" vs "Potosí"
    row_unaccented = dict(row, departamento="Potosi")
    assert build_slug_paf(row_unaccented) == slug_1


def test_html_parser_and_slug_100pct_parity_across_all_raw_rows() -> None:
    raw_rows = _load_csv_dicts(RAW_DIR / "puntosAtencion_busqueda_completo.csv")
    assert len(raw_rows) == 11828

    for row in raw_rows:
        parsed = parse_strong_html_sections(row["contenidoHTML"])
        assert (parsed["direccion"] or "") == row["html_direccion"]
        assert (parsed["telefono"] or "") == row["html_telefono"]
        assert json.dumps(parsed["horarios"], ensure_ascii=False) == row["html_horarios_json"]
        assert (build_slug_paf(row) or "") == row["slug_paf"]


# =============================================================================
# Group D — Composite Deduplication Tests
# =============================================================================


def test_composite_deduplication_real_snapshot() -> None:
    puntos = _load_csv_dicts(PROCESSED_DIR / "puntos_atencion.csv")
    tipos = _load_csv_dicts(PROCESSED_DIR / "tipos_punto_atencion.csv")
    tipo_to_cgrupo = {r["ccodigo"]: r["cgrupo"] for r in tipos}

    assert len(puntos) == 11814
    by_paf = {int(r["codigoPAF"]): r for r in puntos}
    assert len(by_paf) == 11814
    assert len({r["slug_paf"] for r in puntos}) == 11814

    # Pattern A: entity + group mismatch
    assert int(by_paf[19515]["codigoEntidad"]) == 19
    assert by_paf[19515]["cgrupo"] == "VC"

    # Pattern B: entity-only mismatch
    assert int(by_paf[18246]["codigoEntidad"]) == 181
    assert by_paf[18246]["cgrupo"] == "AF"

    # Pattern C: group-only mismatch (same cod_entidad == codigoEntidad == 50)
    assert int(by_paf[1634]["codigoEntidad"]) == 50
    assert by_paf[1634]["cgrupo"] == "SU"
    assert int(by_paf[21008]["codigoEntidad"]) == 50
    assert by_paf[21008]["cgrupo"] == "SU"

    # Global invariant: 0 mismatches between cgrupo and tipos[ctipoSucursal]
    for r in puntos:
        assert r["cgrupo"] == tipo_to_cgrupo[r["ctipoSucursal"]]


def test_composite_deduplication_synthetic_patterns_and_order_invariance() -> None:
    tipo_map = {"S04": "VC", "S03": "AF", "S02": "SU"}
    synthetic = [
        # Pattern A (entity + group mismatch)
        {"codigoPAF": "1", "codigoEntidad": "19", "cod_entidad": "20", "ctipoSucursal": "S04 ", "cgrupo": "SU", "slug_paf": "s1"},
        {"codigoPAF": "1", "codigoEntidad": "19", "cod_entidad": "19", "ctipoSucursal": "S04 ", "cgrupo": "VC", "slug_paf": "s1"},
        # Pattern B (entity-only mismatch)
        {"codigoPAF": "2", "codigoEntidad": "181", "cod_entidad": "182", "ctipoSucursal": "S03 ", "cgrupo": "AF", "slug_paf": "s2"},
        {"codigoPAF": "2", "codigoEntidad": "181", "cod_entidad": "181", "ctipoSucursal": "S03 ", "cgrupo": "AF", "slug_paf": "s2"},
        # Pattern C (group-only mismatch)
        {"codigoPAF": "3", "codigoEntidad": "50", "cod_entidad": "50", "ctipoSucursal": "S02 ", "cgrupo": "OE", "slug_paf": "s3"},
        {"codigoPAF": "3", "codigoEntidad": "50", "cod_entidad": "50", "ctipoSucursal": "S02 ", "cgrupo": "SU", "slug_paf": "s3"},
        # Synthetic exact tie
        {"codigoPAF": "4", "codigoEntidad": "50", "cod_entidad": "50", "ctipoSucursal": "S02 ", "cgrupo": "SU", "slug_paf": "s4-b"},
        {"codigoPAF": "4", "codigoEntidad": "50", "cod_entidad": "50", "ctipoSucursal": "S02 ", "cgrupo": "SU", "slug_paf": "s4-a"},
    ]

    kept_fwd, audit_fwd = deduplicate_paf_rows(synthetic, tipo_map)
    kept_rev, audit_rev = deduplicate_paf_rows(list(reversed(synthetic)), tipo_map)

    assert kept_fwd == kept_rev
    assert len(kept_fwd) == 4
    by_id = {int(r["codigoPAF"]): r for r in kept_fwd}
    assert by_id[1]["cod_entidad"] == "19" and by_id[1]["cgrupo"] == "VC"
    assert by_id[2]["cod_entidad"] == "181" and by_id[2]["cgrupo"] == "AF"
    assert by_id[3]["cod_entidad"] == "50" and by_id[3]["cgrupo"] == "SU"
    assert by_id[4]["slug_paf"] == "s4-a"

    assert audit_fwd["dropped_rows"] == 4
    assert audit_rev["dropped_rows"] == 4
    assert audit_fwd["ties"] == 1
    assert audit_rev["ties"] == 1
    assert audit_fwd["remaining_mismatches"] == 0
    for detail in audit_fwd["dropped_details"]:
        assert "codigoPAF" in detail
        assert detail["reason"]


# =============================================================================
# Group E — Coordinate Sign-Repair & Quarantine Tests
# =============================================================================


def test_coordinate_reconciliation_real_snapshot() -> None:
    puntos = _load_csv_dicts(PROCESSED_DIR / "puntos_atencion.csv")

    repaired_rows = [r for r in puntos if r["coordenada_reparada"] == "true"]
    quarantined_rows = [r for r in puntos if r["coordenada_fuera_bolivia"] == "true"]
    native_valid_rows = [
        r
        for r in puntos
        if r["coordenada_reparada"] == "false" and r["coordenada_fuera_bolivia"] == "false"
    ]

    assert len(repaired_rows) == EXPECTED_REPAIRED_COUNT
    assert len(quarantined_rows) == len(EXPECTED_QUARANTINE_PAF_IDS)
    assert len(native_valid_rows) == 11774
    assert len(repaired_rows) + len(native_valid_rows) == 11807

    for r in repaired_rows:
        assert r["coordenada_fuera_bolivia"] == "false"
        lat = float(r["latitud"])
        lon = float(r["longitud"])
        lat_raw = float(r["latitud_raw"])
        lon_raw = float(r["longitud_raw"])
        assert math.isclose(lat, -lat_raw, abs_tol=1e-12)
        assert math.isclose(lon, -lon_raw, abs_tol=1e-12)
        assert BOLIVIA_LAT_MIN <= lat <= BOLIVIA_LAT_MAX
        assert BOLIVIA_LON_MIN <= lon <= BOLIVIA_LON_MAX

    by_paf = {int(r["codigoPAF"]): r for r in puntos}
    # Spot-check E-fectivo ESPM S.A. (31671) and Pro Mujer IFD (19705)
    assert by_paf[31671]["coordenada_reparada"] == "true"
    assert math.isclose(float(by_paf[31671]["latitud"]), -float(by_paf[31671]["latitud_raw"]), abs_tol=1e-12)
    assert by_paf[19705]["coordenada_reparada"] == "true"

    quarantined_ids = {int(r["codigoPAF"]) for r in quarantined_rows}
    assert quarantined_ids == EXPECTED_QUARANTINE_PAF_IDS
    for r in quarantined_rows:
        assert r["coordenada_reparada"] == "false"
        assert float(r["latitud"]) == float(r["latitud_raw"])
        assert float(r["longitud"]) == float(r["longitud_raw"])

    for r in native_valid_rows:
        assert float(r["latitud"]) == float(r["latitud_raw"])
        assert float(r["longitud"]) == float(r["longitud_raw"])


def test_coordinate_reconciliation_synthetic_boundaries() -> None:
    # Exact inclusive bbox corners
    assert reconcile_coordinates(-23.0, -70.0) == (-23.0, -70.0, False, False)
    assert reconcile_coordinates(-9.5, -57.0) == (-9.5, -57.0, False, False)

    # Just outside bbox -> quarantined
    assert reconcile_coordinates(-23.0001, -65.0) == (-23.0001, -65.0, False, True)
    assert reconcile_coordinates(-16.0, -70.0001) == (-16.0, -70.0001, False, True)

    # Both signs inverted -> repaired
    assert reconcile_coordinates(16.5, 68.15) == (-16.5, -68.15, True, False)

    # Single-axis sign error -> NOT guessed, quarantined
    assert reconcile_coordinates(16.5, -68.15) == (16.5, -68.15, False, True)

    # Origin (0, 0) -> quarantined
    assert reconcile_coordinates(0.0, 0.0) == (0.0, 0.0, False, True)


# =============================================================================
# Group F — Normalization, tipoEntidad Parsing & File Hygiene
# =============================================================================


def test_whitespace_trimming_and_potosi_normalization() -> None:
    puntos = _load_csv_dicts(PROCESSED_DIR / "puntos_atencion.csv")
    entidades = _load_csv_dicts(PROCESSED_DIR / "entidades_mercado.csv")
    tipos = _load_csv_dicts(PROCESSED_DIR / "tipos_punto_atencion.csv")

    for r in puntos:
        assert r["ctipoSucursal"] == r["ctipoSucursal"].strip()
        assert r["tentidadSigla"] == r["tentidadSigla"].strip()
        assert r["departamento"] != "Potosi"

    potosi_rows = [r for r in puntos if r["departamento"] == "Potosí"]
    assert len(potosi_rows) == 602
    assert all(r["departamento_raw"] == "Potosi" for r in potosi_rows)

    for r in entidades:
        assert r["sigla"] == r["sigla"].strip()

    assert len(tipos) == 31
    for r in tipos:
        for val in r.values():
            assert val == val.strip()


def test_tipo_entidad_dict_parsing_and_referential_integrity() -> None:
    entidades = _load_csv_dicts(PROCESSED_DIR / "entidades_mercado.csv")
    tipos = _load_csv_dicts(PROCESSED_DIR / "tipos_punto_atencion.csv")
    puntos = _load_csv_dicts(PROCESSED_DIR / "puntos_atencion.csv")

    assert len(entidades) == 344
    assert "tipoEntidad" not in entidades[0]

    distinct_codes: set[str] = set()
    entidad_by_id: dict[int, dict[str, str]] = {}
    for r in entidades:
        code = r["tipo_entidad_codigo"]
        m = re.fullmatch(r"T(\d{3})", code)
        assert m is not None
        assert int(r["centidad_tipo"]) == int(m.group(1))
        assert r["tipo_entidad_nombre"].strip() != ""
        assert r["tipo_entidad_estado"] == "A"
        assert r["tipo_entidad_vigente"] == "true"
        distinct_codes.add(code)
        entidad_by_id[int(r["codEntidad"])] = r

    assert len(distinct_codes) == 18

    valid_tipo_codes = {r["ccodigo"] for r in tipos}
    for p in puntos:
        ent_id = int(p["codigoEntidad"])
        assert ent_id in entidad_by_id
        assert p["ctipoSucursal"] in valid_tipo_codes
        assert int(p["centidadTipo"]) == int(entidad_by_id[ent_id]["centidad_tipo"])


def test_processed_csv_no_contenido_html_no_bom_pure_lf() -> None:
    for filename in (
        "puntos_atencion.csv",
        "entidades_mercado.csv",
        "tipos_punto_atencion.csv",
    ):
        raw_bytes = (PROCESSED_DIR / filename).read_bytes()
        assert not raw_bytes.startswith(b"\xef\xbb\xbf"), f"BOM found in {filename}"
        assert b"\r" not in raw_bytes, f"CR byte found in {filename}"
        raw_bytes.decode("utf-8")

    puntos = _load_csv_dicts(PROCESSED_DIR / "puntos_atencion.csv")
    cols = set(puntos[0].keys())
    assert "contenidoHTML" not in cols
    assert "cod_entidad" not in cols
    for required in ("html_direccion", "html_telefono", "html_horarios_json", "slug_paf"):
        assert required in cols

    empty_phones = 0
    for r in puntos:
        if r["html_telefono"] == "":
            empty_phones += 1
        horarios = json.loads(r["html_horarios_json"])
        assert isinstance(horarios, list)
        assert all(isinstance(h, str) for h in horarios)
    assert empty_phones == 5771


# =============================================================================
# Group G — CSV <-> Parquet Parity & Compact GeoJSON
# =============================================================================


@pytest.mark.parametrize(
    ("dataset_name", "expected_rows"),
    [
        ("puntos_atencion", 11814),
        ("entidades_mercado", 344),
        ("tipos_punto_atencion", 31),
    ],
)
def test_csv_parquet_exact_parity_all_datasets(
    dataset_name: str,
    expected_rows: int,
) -> None:
    csv_path = PROCESSED_DIR / f"{dataset_name}.csv"
    pq_path = PROCESSED_DIR / f"{dataset_name}.parquet"

    with csv_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        csv_cols = reader.fieldnames
        csv_rows = list(reader)

    table = pq.read_table(pq_path)
    assert table.schema.names == csv_cols
    assert len(csv_rows) == expected_rows
    assert table.num_rows == expected_rows

    pq_rows = table.to_pylist()
    for csv_row, pq_row in zip(csv_rows, pq_rows, strict=True):
        for field in table.schema:
            name = field.name
            cv = csv_row[name]
            pv = pq_row[name]
            if pv is None:
                assert cv == ""
            elif pa.types.is_integer(field.type):
                assert int(cv) == int(pv)
            elif pa.types.is_floating(field.type):
                assert math.isclose(float(cv), float(pv), rel_tol=0.0, abs_tol=1e-12)
            elif pa.types.is_boolean(field.type):
                assert (cv == "true") is bool(pv)
            elif pa.types.is_timestamp(field.type):
                dt_csv = datetime.fromisoformat(cv.replace("Z", "+00:00")).astimezone(
                    timezone.utc
                )
                assert dt_csv == pv.astimezone(timezone.utc)
            else:
                assert cv == str(pv)

    # DuckDB count parity between CSV (all_varchar=true) and Parquet
    con = duckdb.connect()
    try:
        csv_count = con.execute(
            f"SELECT COUNT(*) FROM read_csv_auto('{csv_path.as_posix()}', all_varchar=true)"
        ).fetchone()[0]
        pq_count = con.execute(
            f"SELECT COUNT(*) FROM read_parquet('{pq_path.as_posix()}')"
        ).fetchone()[0]
    finally:
        con.close()
    assert csv_count == expected_rows
    assert pq_count == expected_rows


def test_processed_geojson_compact_valid_bolivia_features() -> None:
    geo_path = PROCESSED_DIR / "puntos_atencion.geojson"
    raw_bytes = geo_path.read_bytes()
    assert not raw_bytes.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw_bytes
    assert b"\n  " not in raw_bytes
    # Compact minified GeoJSON (~10.02 MiB, nearly half of legacy 20.09 MiB)
    assert len(raw_bytes) < 12 * 1024 * 1024

    fc = json.loads(raw_bytes.decode("utf-8"))
    assert fc["type"] == "FeatureCollection"
    features = fc["features"]
    assert len(features) == 11807

    seen_ids: set[int] = set()
    repaired_count = 0
    for feat in features:
        assert feat["type"] == "Feature"
        geom = feat["geometry"]
        assert geom["type"] == "Point"
        lon, lat = geom["coordinates"]
        assert BOLIVIA_LON_MIN <= lon <= BOLIVIA_LON_MAX
        assert BOLIVIA_LAT_MIN <= lat <= BOLIVIA_LAT_MAX

        props = feat["properties"]
        assert "contenidoHTML" not in props
        assert isinstance(props["horarios"], list)
        paf_id = int(props["codigoPAF"])
        assert paf_id not in EXPECTED_QUARANTINE_PAF_IDS
        seen_ids.add(paf_id)
        if props["coordenada_reparada"]:
            repaired_count += 1

    assert len(seen_ids) == 11807
    assert repaired_count == EXPECTED_REPAIRED_COUNT


# =============================================================================
# Group H — Audit Report Accuracy, Determinism & End-to-End CLI
# =============================================================================


def test_reconciliation_report_accuracy_and_sha256_integrity() -> None:
    report_path = PROCESSED_DIR / "reconciliation_report.json"
    raw_bytes = report_path.read_bytes()
    assert not raw_bytes.startswith(b"\xef\xbb\xbf")
    assert b"\r" not in raw_bytes

    report = json.loads(raw_bytes.decode("utf-8"))
    assert report["schema_version"] == "1.0"
    assert report["deduplication"]["raw_rows"] == 11828
    assert report["deduplication"]["kept_rows"] == 11814
    assert report["deduplication"]["dropped_rows"] == 14
    assert report["deduplication"]["ties"] == 0
    assert report["deduplication"]["remaining_mismatches"] == 0
    assert {
        d["codigoPAF"] for d in report["deduplication"]["dropped_details"]
    } == EXPECTED_DUPLICATE_PAF_IDS

    coords = report["coordinates"]
    assert coords["total_rows"] == 11814
    assert coords["valid_native_rows"] == 11774
    assert coords["repaired_rows"] == EXPECTED_REPAIRED_COUNT
    assert coords["quarantined_rows"] == len(EXPECTED_QUARANTINE_PAF_IDS)
    assert coords["mappable_bolivia_rows"] == 11807
    assert {
        d["codigoPAF"] for d in coords["quarantined_details"]
    } == EXPECTED_QUARANTINE_PAF_IDS

    norm = report["normalization"]
    assert norm["ctipo_sucursal_trimmed_rows"] == 11814
    assert norm["tentidad_sigla_trimmed_rows"] == 16
    assert norm["entidades_sigla_trimmed_rows"] == 19
    assert norm["departamento_accent_repaired_rows"] == 602
    assert norm["tipo_entidad_parsed_rows"] == 344
    assert norm["tipo_entidad_parse_errors"] == 0
    assert norm["contenido_html_dropped"] is True
    assert norm["embedded_crlf_eliminated"] == 3986
    assert norm["html_telefono_null_rows"] == 5771

    for check_ok in report["parity_checks"].values():
        assert check_ok is True

    # Live SHA-256 verification for all raw inputs and processed outputs
    for info in report["inputs"].values():
        disk_path = REPO_ROOT / info["path"]
        assert sha256_file(disk_path) == info["sha256"]
        assert disk_path.stat().st_size == info["byte_size"]

    for filename, info in report["outputs"].items():
        disk_path = PROCESSED_DIR / filename
        assert sha256_file(disk_path) == info["sha256"]
        assert disk_path.stat().st_size == info["byte_size"]


def test_cli_transform_end_to_end_and_deterministic_reproducibility(
    tmp_path: Path,
) -> None:
    out_dir = tmp_path / "processed"
    runner = CliRunner()
    result = runner.invoke(
        cli_main,
        [
            "transform",
            "--raw-dir",
            str(RAW_DIR),
            "--processed-dir",
            str(out_dir),
        ],
    )
    assert result.exit_code == 0, result.output

    expected_files = [
        "entidades_mercado.csv",
        "entidades_mercado.parquet",
        "puntos_atencion.csv",
        "puntos_atencion.geojson",
        "puntos_atencion.parquet",
        "reconciliation_report.json",
        "tipos_punto_atencion.csv",
        "tipos_punto_atencion.parquet",
    ]
    for filename in expected_files:
        committed = PROCESSED_DIR / filename
        regenerated = out_dir / filename
        assert regenerated.is_file(), f"Missing regenerated file {filename}"
        assert sha256_file(regenerated) == sha256_file(committed), (
            f"Non-deterministic output detected for {filename}"
        )


# =============================================================================
# Group I — Regression & Adversarial Hardening Tests (M1 Remediation)
# =============================================================================


def _write_synthetic_catalogs(raw_dir: Path, *, razon_social: str = "Banco Demo S.A.") -> None:
    raw_dir.mkdir(parents=True, exist_ok=True)
    with (raw_dir / "entidades_mercado.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["codEntidad", "codEnvio", "razonSocial", "sigla", "tipoEntidad", "estadoRegistro"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow(
            {
                "codEntidad": "100",
                "codEnvio": "E100",
                "razonSocial": razon_social,
                "sigla": "BMD ",
                "tipoEntidad": "{'codTipo': 'T001', 'nombre': 'Banco Múltiple', 'estadoRegistro': 'A', 'bvigente': True}",
                "estadoRegistro": "A",
            }
        )
    with (raw_dir / "puntosAtencion_tipos.csv").open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=["cgrupo", "desGrupo", "ccodigo", "tnombre", "tdescripcion"],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow(
            {
                "cgrupo": "CA",
                "desGrupo": "Cajero Automático",
                "ccodigo": "S05",
                "tnombre": "Cajero",
                "tdescripcion": "Cajero Automático",
            }
        )


def test_extract_all_to_run_transform_offline_round_trip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASFI_API_KEY", "offline-roundtrip-token")
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    _write_synthetic_catalogs(raw_dir)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json={
                "content": [
                    {
                        "codigoPAF": 5001,
                        "numeroSucursal": 1,
                        "codigoEntidad": 100,
                        "entidad": "Banco Demo S.A.",
                        "fechaModificacion": "2025-06-15T14:30:45.000+0000",
                        "estado": True,
                        "latitud": -16.5,
                        "longitud": -68.15,
                        "contenidoHTML": "<strong>Direccion:</strong> Av. Arce 100<strong>Teléfono:</strong> 2-2111111<strong>Horarios de Atención:</strong><br/>LU-08:30-16:30",
                        "tipoPAF": "Cajero",
                        "departamento": "La Paz",
                        "centidadTipo": 1,
                        "desGrupo": "Cajero Automático",
                        "tdescripcion": "Cajero Automático",
                        "cgrupo": "CA",
                        "tentidadSigla": "BMD ",
                        "ctipoSucursal": "S05 ",
                    },
                    # Cross-contaminated wrong entity (must be filtered)
                    {
                        "codigoPAF": 5002,
                        "numeroSucursal": 2,
                        "codigoEntidad": 999,
                        "entidad": "Wrong Bank",
                        "fechaModificacion": "2025-06-15T14:30:45.000+0000",
                        "estado": True,
                        "latitud": -16.5,
                        "longitud": -68.15,
                        "contenidoHTML": "<strong>Direccion:</strong> Calle X",
                        "tipoPAF": "Cajero",
                        "departamento": "La Paz",
                        "centidadTipo": 1,
                        "desGrupo": "Cajero Automático",
                        "tdescripcion": "Cajero Automático",
                        "cgrupo": "CA",
                        "tentidadSigla": "WRG",
                        "ctipoSucursal": "S05 ",
                    },
                ]
            },
        )

    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.0),
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    ) as extractor:
        summary = extractor.extract_all(
            raw_dir,
            departamentos=["2"],
            entidades=[100],
            grupos=["CA"],
        )

    assert summary.mismatched_items_filtered == 1
    assert summary.rows_written == 1
    assert summary.manifest_path == raw_dir / "manifest.json"
    assert verify_raw_manifest(raw_dir) == []

    # Verify extracted CSV contains cod_departamento AND query provenance columns
    extracted_rows = _load_csv_dicts(summary.output_csv)
    assert len(extracted_rows) == 1
    assert extracted_rows[0]["cod_departamento"] == "2"
    assert extracted_rows[0]["query_cod_departamento"] == "2"
    assert extracted_rows[0]["query_cod_entidad"] == "100"
    assert extracted_rows[0]["query_cgrupo"] == "CA"

    result = run_transform(raw_dir=raw_dir, processed_dir=proc_dir, verify_raw=True)
    assert result.report["deduplication"]["kept_rows"] == 1
    assert result.report["coordinates"]["mappable_bolivia_rows"] == 1
    assert all(result.report["parity_checks"].values())
    assert (proc_dir / "puntos_atencion.csv").is_file()
    assert (proc_dir / "puntos_atencion.parquet").is_file()
    assert (proc_dir / "puntos_atencion.geojson").is_file()
    assert result.report_path.is_file()

    # Also verify run_transform falls back to query_cod_departamento / query_cod_entidad
    # when cod_departamento is absent in a synthetic CSV
    fallback_raw = tmp_path / "fallback_raw"
    _write_synthetic_catalogs(fallback_raw)
    fallback_fields = [c for c in extracted_rows[0].keys() if c != "cod_departamento"]
    with (fallback_raw / "puntosAtencion_busqueda_completo.csv").open(
        "w", encoding="utf-8", newline=""
    ) as fh:
        writer = csv.DictWriter(fh, fieldnames=fallback_fields, lineterminator="\n")
        writer.writeheader()
        writer.writerow({k: extracted_rows[0][k] for k in fallback_fields})
    res_fallback = run_transform(
        raw_dir=fallback_raw,
        processed_dir=tmp_path / "fallback_processed",
        verify_raw=False,
    )
    assert res_fallback.report["deduplication"]["kept_rows"] == 1

    # Verify deduplicate_paf_rows uses query_cod_entidad when cod_entidad is absent
    kept_q, audit_q = deduplicate_paf_rows(
        [
            {
                "codigoPAF": "5001",
                "codigoEntidad": "100",
                "query_cod_entidad": "999",
                "ctipoSucursal": "S05 ",
                "cgrupo": "CA",
            },
            {
                "codigoPAF": "5001",
                "codigoEntidad": "100",
                "query_cod_entidad": "100",
                "ctipoSucursal": "S05 ",
                "cgrupo": "CA",
            },
        ],
        {"S05": "CA"},
    )
    assert len(kept_q) == 1
    assert kept_q[0]["query_cod_entidad"] == "100"
    assert audit_q["dropped_rows"] == 1
    assert audit_q["remaining_mismatches"] == 0

    # Verify missing both cod_departamento and query_cod_departamento raises ValueError
    missing_dept_raw = tmp_path / "missing_dept_raw"
    _write_synthetic_catalogs(missing_dept_raw)
    no_dept_fields = [
        c
        for c in extracted_rows[0].keys()
        if c not in ("cod_departamento", "query_cod_departamento")
    ]
    with (missing_dept_raw / "puntosAtencion_busqueda_completo.csv").open(
        "w", encoding="utf-8", newline=""
    ) as fh:
        writer = csv.DictWriter(fh, fieldnames=no_dept_fields, lineterminator="\n")
        writer.writeheader()
        writer.writerow({k: extracted_rows[0][k] for k in no_dept_fields})
    with pytest.raises(ValueError, match="Missing cod_departamento"):
        run_transform(
            raw_dir=missing_dept_raw,
            processed_dir=tmp_path / "missing_dept_processed",
            verify_raw=False,
        )


def test_extract_all_output_outside_raw_dir_preserves_raw_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASFI_API_KEY", "offline-token")
    raw_dir = tmp_path / "raw"
    other_dir = tmp_path / "exports"
    _write_synthetic_catalogs(raw_dir)
    sentinel_manifest = raw_dir / "manifest.json"
    sentinel_bytes = b'{"sentinel": true}\n'
    sentinel_manifest.write_bytes(sentinel_bytes)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[{"codigoPAF": 7001, "codigoEntidad": 100, "cgrupo": "CA"}],
        )

    out_csv = other_dir / "out.csv"
    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.0),
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    ) as extractor:
        summary = extractor.extract_all(
            raw_dir,
            output_csv=out_csv,
            departamentos=["1"],
            entidades=[100],
            grupos=["CA"],
        )

    assert sentinel_manifest.read_bytes() == sentinel_bytes
    assert summary.manifest_path == other_dir / "manifest.json"
    assert summary.manifest_path.is_file()
    out_manifest = json.loads(summary.manifest_path.read_text(encoding="utf-8"))
    assert [f["filename"] for f in out_manifest["files"]] == ["out.csv"]
    assert verify_raw_manifest(other_dir) == []


def test_verify_raw_manifest_handles_invalid_utf8_and_non_dict_manifest(
    tmp_path: Path,
) -> None:
    raw_copy = tmp_path / "raw_copy"
    _write_synthetic_catalogs(raw_copy)
    write_raw_manifest(
        raw_copy,
        files=["entidades_mercado.csv", "puntosAtencion_tipos.csv"],
    )

    # 1. Corrupt 1 byte to invalid UTF-8 (0xFF)
    target_csv = raw_copy / "entidades_mercado.csv"
    original = bytearray(target_csv.read_bytes())
    original[0] = 0xFF
    target_csv.write_bytes(bytes(original))

    errors = verify_raw_manifest(raw_copy)
    assert any("sha256 mismatch" in e for e in errors)
    assert any("failed to parse as UTF-8 CSV" in e for e in errors)

    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        ["verify-raw", "--raw-dir", str(raw_copy), "--json"],
    )
    assert res.exit_code == 1
    payload = json.loads(res.output)
    assert payload["ok"] is False
    assert any("sha256 mismatch" in e for e in payload["errors"])
    assert any("failed to parse as UTF-8 CSV" in e for e in payload["errors"])

    # 2. Non-dict JSON manifest ([]) and non-dict file entry
    list_manifest = tmp_path / "list_manifest.json"
    list_manifest.write_text("[]\n", encoding="utf-8")
    list_errors = verify_raw_manifest(raw_copy, manifest_path=list_manifest)
    assert len(list_errors) == 1
    assert "JSON object" in list_errors[0]

    bad_entry_manifest = tmp_path / "bad_entry_manifest.json"
    bad_entry_manifest.write_text('{"files": ["not-a-dict"]}\n', encoding="utf-8")
    entry_errors = verify_raw_manifest(raw_copy, manifest_path=bad_entry_manifest)
    assert any("must be a JSON object" in e for e in entry_errors)


def test_extract_payload_items_rejects_error_dict_without_content() -> None:
    assert extract_payload_items({"content": None}) == []
    assert extract_payload_items({"content": [{"codigoPAF": 1}]}) == [{"codigoPAF": 1}]
    with pytest.raises(ASFIRequestError):
        extract_payload_items({"error": "internal failure", "status": 500})


def test_safe_int_and_extract_all_filter_and_dedup_floatified_ids(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _safe_int(True) is None
    assert _safe_int(False) is None
    assert _safe_int(200.0) == 200
    assert _safe_int("999.0") == 999
    assert _safe_int("200.5") is None
    assert _safe_int(float("nan")) is None
    assert _safe_int(float("inf")) is None

    monkeypatch.setenv("ASFI_API_KEY", "offline-token")
    raw_dir = tmp_path / "raw"
    _write_synthetic_catalogs(raw_dir)

    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(
            200,
            json=[
                {"codigoPAF": "100.0", "codigoEntidad": "999.0", "cgrupo": "CA"},
                {"codigoPAF": 200.0, "codigoEntidad": 100.0, "cgrupo": "CA"},
                {"codigoPAF": 200, "codigoEntidad": 100, "cgrupo": "CA"},
            ],
        )

    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.0),
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    ) as extractor:
        summary = extractor.extract_all(
            raw_dir,
            departamentos=["2"],
            entidades=[100],
            grupos=["CA"],
        )

    assert summary.mismatched_items_filtered == 1
    assert summary.duplicate_pafs_skipped == 1
    assert summary.rows_written == 1


def test_nan_inf_rejected_in_extract_config_and_retry_after() -> None:
    for bad in (float("nan"), float("inf"), float("-inf")):
        with pytest.raises(ValueError):
            ExtractConfig(delay_seconds=bad)
        with pytest.raises(ValueError):
            ExtractConfig(timeout_seconds=bad)
        with pytest.raises(ValueError):
            ExtractConfig(backoff_base_seconds=bad)

    assert _parse_retry_after("nan") is None
    assert _parse_retry_after("NaN") is None
    assert _parse_retry_after("inf") is None
    assert _parse_retry_after("-inf") is None
    assert _parse_retry_after("-5") is None
    assert _parse_retry_after("2.5") == 2.5


def test_cli_extract_dry_run_validation_whitespace_key_and_total_combinations(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    runner = CliRunner()

    # Invalid numeric params rejected even with --dry-run
    for bad_args in (
        ["--delay", "-1"],
        ["--delay", "nan"],
        ["--timeout", "0"],
        ["--timeout", "inf"],
        ["--max-retries", "0"],
    ):
        res = runner.invoke(
            cli_main,
            ["extract", "--raw-dir", str(RAW_DIR), "--dry-run", *bad_args],
        )
        assert res.exit_code != 0

    # Whitespace-only ASFI_API_KEY reports api_key_configured: false
    monkeypatch.setenv("ASFI_API_KEY", "   ")
    res_ws = runner.invoke(
        cli_main,
        ["extract", "--raw-dir", str(RAW_DIR), "--dry-run"],
    )
    assert res_ws.exit_code == 0, res_ws.output
    data_ws = json.loads(res_ws.output)
    assert data_ws["api_key_configured"] is False
    assert data_ws["departamentos_count"] == 9
    assert data_ws["entidades_count"] == 344
    assert data_ws["grupos_count"] == 7
    assert data_ws["total_combinations"] == 9 * 344 * 7

    # Deduplicated --dept / --entidad / --grupo reflected in dry-run total_combinations
    monkeypatch.setenv("ASFI_API_KEY", "valid-key")
    res_filtered = runner.invoke(
        cli_main,
        [
            "extract",
            "--raw-dir",
            str(RAW_DIR),
            "--dry-run",
            "--dept",
            "1",
            "--dept",
            "1",
            "--dept",
            "2",
            "--entidad",
            "3",
            "--entidad",
            "3",
            "--grupo",
            "CA",
        ],
    )
    assert res_filtered.exit_code == 0, res_filtered.output
    data_filtered = json.loads(res_filtered.output)
    assert data_filtered["api_key_configured"] is True
    assert data_filtered["departamentos_count"] == 2
    assert data_filtered["entidades_count"] == 1
    assert data_filtered["grupos_count"] == 1
    assert data_filtered["total_combinations"] == 2

    # Missing raw-dir catalogs handled gracefully with null counts
    res_missing = runner.invoke(
        cli_main,
        ["extract", "--raw-dir", str(tmp_path / "does_not_exist"), "--dry-run"],
    )
    assert res_missing.exit_code == 0, res_missing.output
    data_missing = json.loads(res_missing.output)
    assert data_missing["departamentos_count"] == 9
    assert data_missing["entidades_count"] is None
    assert data_missing["grupos_count"] is None
    assert data_missing["total_combinations"] is None


def test_html_fallback_unrelated_strong_reordered_fields_and_dept_dedup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # Unrelated <strong> tag must not block plain-text fallback
    html_unrelated_strong = (
        "<div><strong>Aviso Importante</strong><br/>"
        "Teléfono: 2-2445566<br/>"
        "Dirección: Av. Camacho N° 500<br/>"
        "Horarios de Atención:<br/>LU-08:30-16:30</div>"
    )
    parsed = parse_strong_html_sections(html_unrelated_strong)
    assert parsed["telefono"] == "2-2445566"
    assert parsed["direccion"] == "Av. Camacho N° 500"
    assert parsed["horarios"] == ["LU-08:30-16:30"]

    # Reordered plain text without <strong>: Teléfono before Dirección
    reordered_plain = "Teléfono: 3-3112233\nDirección: Calle Libertad 42\nHorarios de Atención:\nLU-09:00-15:00"
    parsed_reordered = parse_strong_html_sections(reordered_plain)
    assert parsed_reordered["telefono"] == "3-3112233"
    assert parsed_reordered["direccion"] == "Calle Libertad 42"
    assert parsed_reordered["horarios"] == ["LU-09:00-15:00"]

    # Duplicate departamentos deduplicated in extract_all()
    monkeypatch.setenv("ASFI_API_KEY", "offline-token")
    raw_dir = tmp_path / "raw"
    _write_synthetic_catalogs(raw_dir)
    requested_paths: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        requested_paths.append(request.url.path)
        return httpx.Response(200, json=[])

    with ASFIExtractor(
        ExtractConfig(delay_seconds=0.0),
        transport=httpx.MockTransport(handler),
        sleep_fn=lambda _: None,
    ) as extractor:
        summary = extractor.extract_all(
            raw_dir,
            departamentos=["1", "1", "2", "1"],
            entidades=[100],
            grupos=["CA"],
        )
    assert summary.total_combinations == 2
    assert len(requested_paths) == 2
    assert requested_paths[0].endswith("/1/100/CA")
    assert requested_paths[1].endswith("/2/100/CA")


def test_build_raw_manifest_mixed_precision_utc_timestamp_ordering(
    tmp_path: Path,
) -> None:
    raw_dir = tmp_path / "raw_ts"
    raw_dir.mkdir()
    csv_path = raw_dir / "puntosAtencion_busqueda_completo.csv"
    with csv_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=["codigoPAF", "fechaModificacion"], lineterminator="\n")
        writer.writeheader()
        writer.writerow({"codigoPAF": "1", "fechaModificacion": "2026-04-02T22:34:38Z"})
        writer.writerow({"codigoPAF": "2", "fechaModificacion": "2026-04-02T22:34:38.500Z"})

    manifest = build_raw_manifest(raw_dir, files=["puntosAtencion_busqueda_completo.csv"])
    assert manifest["temporal_coverage"]["min_fecha_modificacion"] == "2026-04-02T22:34:38Z"
    assert manifest["temporal_coverage"]["max_fecha_modificacion"] == "2026-04-02T22:34:38.500Z"


def test_transform_normalizes_embedded_crlf_and_cr_to_lf(tmp_path: Path) -> None:
    raw_dir = tmp_path / "raw_crlf"
    proc_dir = tmp_path / "proc_crlf"
    _write_synthetic_catalogs(raw_dir, razon_social="Banco Test\r\nS.A.\rCentral")

    with (raw_dir / "puntosAtencion_busqueda_completo.csv").open(
        "w", encoding="utf-8", newline=""
    ) as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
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
                "cod_entidad",
                "html_direccion",
                "html_telefono",
                "html_horarios_json",
                "slug_paf",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow(
            {
                "codigoPAF": "9001",
                "numeroSucursal": "1",
                "codigoEntidad": "100",
                "entidad": 'Banco "Andino",\r\nS.A.',
                "fechaModificacion": "2025-06-15T14:30:45.000+0000",
                "estado": "True",
                "latitud": "-16.5",
                "longitud": "-68.15",
                "contenidoHTML": "<div>raw\r\nhtml</div>",
                "tipoPAF": "Cajero",
                "departamento": "La Paz",
                "centidadTipo": "1",
                "desGrupo": "Cajero Automático",
                "tdescripcion": "Cajero\r\nAutomático",
                "cgrupo": "CA",
                "tentidadSigla": "BMD ",
                "ctipoSucursal": "S05 ",
                "cod_departamento": "2",
                "cod_entidad": "100",
                "html_direccion": 'Av. "6 de Agosto", N° 123\r\nPiso 2\rOf. 4',
                "html_telefono": "2-2111111\r\nInt. 2",
                "html_horarios_json": json.dumps(["LU-08:30\r\n16:30"]),
                "slug_paf": "9001-banco-andino",
            }
        )

    result = run_transform(raw_dir=raw_dir, processed_dir=proc_dir, verify_raw=False)
    assert all(result.report["parity_checks"].values())
    for csv_name in (
        "puntos_atencion.csv",
        "entidades_mercado.csv",
        "tipos_punto_atencion.csv",
    ):
        assert b"\r" not in (proc_dir / csv_name).read_bytes()

    puntos = _load_csv_dicts(proc_dir / "puntos_atencion.csv")
    assert puntos[0]["html_direccion"] == 'Av. "6 de Agosto", N° 123\nPiso 2\nOf. 4'
    assert puntos[0]["entidad"] == 'Banco "Andino",\nS.A.'
    assert json.loads(puntos[0]["html_horarios_json"]) == ["LU-08:30\n16:30"]
    entidades = _load_csv_dicts(proc_dir / "entidades_mercado.csv")
    assert entidades[0]["razonSocial"] == "Banco Test\nS.A.\nCentral"


def test_transform_rejects_non_finite_coordinates(tmp_path: Path) -> None:
    for lat, lon in (
        (float("nan"), -68.15),
        (-16.5, float("nan")),
        (float("inf"), -68.15),
        (-16.5, float("-inf")),
    ):
        with pytest.raises(ValueError, match="finite"):
            reconcile_coordinates(lat, lon)

    for bad_lat in ("nan", "inf", "-inf"):
        raw_dir = tmp_path / f"raw_{bad_lat}"
        _write_synthetic_catalogs(raw_dir)
        with (raw_dir / "puntosAtencion_busqueda_completo.csv").open(
            "w", encoding="utf-8", newline=""
        ) as fh:
            writer = csv.DictWriter(
                fh,
                fieldnames=[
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
                    "cod_entidad",
                    "html_direccion",
                    "html_telefono",
                    "html_horarios_json",
                    "slug_paf",
                ],
                lineterminator="\n",
            )
            writer.writeheader()
            writer.writerow(
                {
                    "codigoPAF": "9100",
                    "numeroSucursal": "1",
                    "codigoEntidad": "100",
                    "entidad": "Banco Demo S.A.",
                    "fechaModificacion": "2025-06-15T14:30:45.000+0000",
                    "estado": "True",
                    "latitud": bad_lat,
                    "longitud": "-68.15",
                    "contenidoHTML": "",
                    "tipoPAF": "Cajero",
                    "departamento": "La Paz",
                    "centidadTipo": "1",
                    "desGrupo": "Cajero Automático",
                    "tdescripcion": "Cajero Automático",
                    "cgrupo": "CA",
                    "tentidadSigla": "BMD",
                    "ctipoSucursal": "S05 ",
                    "cod_departamento": "2",
                    "cod_entidad": "100",
                    "html_direccion": "Av. Arce",
                    "html_telefono": "",
                    "html_horarios_json": "[]",
                    "slug_paf": "9100-banco-demo",
                }
            )

        with pytest.raises(ValueError, match="Non-finite coordinates"):
            run_transform(
                raw_dir=raw_dir,
                processed_dir=tmp_path / f"proc_{bad_lat}",
                verify_raw=False,
            )


def test_unknown_ctipo_sucursal_raises_value_error_and_clean_cli_exit(
    tmp_path: Path,
) -> None:
    with pytest.raises(ValueError, match="Unknown ctipoSucursal"):
        deduplicate_paf_rows(
            [
                {
                    "codigoPAF": "10",
                    "codigoEntidad": "100",
                    "cod_entidad": "100",
                    "ctipoSucursal": "Z99 ",
                    "cgrupo": "CA",
                }
            ],
            {"S05": "CA"},
        )

    raw_dir = tmp_path / "raw_unknown_ctipo"
    _write_synthetic_catalogs(raw_dir)
    with (raw_dir / "puntosAtencion_busqueda_completo.csv").open(
        "w", encoding="utf-8", newline=""
    ) as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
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
                "cod_entidad",
                "html_direccion",
                "html_telefono",
                "html_horarios_json",
                "slug_paf",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow(
            {
                "codigoPAF": "9200",
                "numeroSucursal": "1",
                "codigoEntidad": "100",
                "entidad": "Banco Demo S.A.",
                "fechaModificacion": "2025-06-15T14:30:45.000+0000",
                "estado": "True",
                "latitud": "-16.5",
                "longitud": "-68.15",
                "contenidoHTML": "",
                "tipoPAF": "Cajero",
                "departamento": "La Paz",
                "centidadTipo": "1",
                "desGrupo": "Cajero Automático",
                "tdescripcion": "Cajero Automático",
                "cgrupo": "CA",
                "tentidadSigla": "BMD",
                "ctipoSucursal": "Z99 ",
                "cod_departamento": "2",
                "cod_entidad": "100",
                "html_direccion": "Av. Arce",
                "html_telefono": "",
                "html_horarios_json": "[]",
                "slug_paf": "9200-banco-demo",
            }
        )

    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "transform",
            "--raw-dir",
            str(raw_dir),
            "--processed-dir",
            str(tmp_path / "proc_unknown_ctipo"),
            "--no-verify-raw",
        ],
    )
    assert res.exit_code == 1
    assert "Unknown ctipoSucursal" in res.output
    assert "Traceback" not in res.output


def test_sub_millisecond_timestamp_consistency_and_strict_tipo_entidad(
    tmp_path: Path,
) -> None:
    # parse_tipo_entidad rejects non-str nombre / estadoRegistro
    with pytest.raises(ValueError, match="nombre"):
        parse_tipo_entidad(
            "{'codTipo': 'T001', 'nombre': None, 'estadoRegistro': 'A', 'bvigente': True}"
        )
    with pytest.raises(ValueError, match="estadoRegistro"):
        parse_tipo_entidad(
            "{'codTipo': 'T001', 'nombre': 'Banco', 'estadoRegistro': None, 'bvigente': True}"
        )

    raw_dir = tmp_path / "raw_subms"
    proc_dir = tmp_path / "proc_subms"
    _write_synthetic_catalogs(raw_dir)
    with (raw_dir / "puntosAtencion_busqueda_completo.csv").open(
        "w", encoding="utf-8", newline=""
    ) as fh:
        writer = csv.DictWriter(
            fh,
            fieldnames=[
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
                "cod_entidad",
                "html_direccion",
                "html_telefono",
                "html_horarios_json",
                "slug_paf",
            ],
            lineterminator="\n",
        )
        writer.writeheader()
        writer.writerow(
            {
                "codigoPAF": "9300",
                "numeroSucursal": "1",
                "codigoEntidad": "100",
                "entidad": "Banco Demo S.A.",
                "fechaModificacion": "2025-06-15T14:30:45.000500+0000",
                "estado": "True",
                "latitud": "-16.5",
                "longitud": "-68.15",
                "contenidoHTML": "",
                "tipoPAF": "Cajero",
                "departamento": "La Paz",
                "centidadTipo": "1",
                "desGrupo": "Cajero Automático",
                "tdescripcion": "Cajero Automático",
                "cgrupo": "CA",
                "tentidadSigla": "BMD",
                "ctipoSucursal": "S05 ",
                "cod_departamento": "2",
                "cod_entidad": "100",
                "html_direccion": "Av. Arce",
                "html_telefono": "",
                "html_horarios_json": "[]",
                "slug_paf": "9300-banco-demo",
            }
        )

    result = run_transform(raw_dir=raw_dir, processed_dir=proc_dir, verify_raw=False)
    assert all(result.report["parity_checks"].values())
    csv_ts = _load_csv_dicts(proc_dir / "puntos_atencion.csv")[0]["fechaModificacion"]
    geo_ts = json.loads((proc_dir / "puntos_atencion.geojson").read_text(encoding="utf-8"))[
        "features"
    ][0]["properties"]["fechaModificacion"]
    pq_dt = pq.read_table(proc_dir / "puntos_atencion.parquet").to_pylist()[0][
        "fechaModificacion"
    ]
    assert csv_ts == "2025-06-15T14:30:45Z"
    assert geo_ts == "2025-06-15T14:30:45Z"
    assert pq_dt.astimezone(timezone.utc) == datetime(
        2025, 6, 15, 14, 30, 45, tzinfo=timezone.utc
    )


# =============================================================================
# Group J — Full 3-Endpoint Ephemeral HTTPServer CLI Extraction & Failure Modes
# =============================================================================


class _ThreadingTestHTTPServer(socketserver.ThreadingMixIn, http.server.HTTPServer):
    daemon_threads = True
    allow_reuse_address = True


class _LocalMockASFIServer:
    """Ephemeral 127.0.0.1:0 server mocking all 3 ASFI Digital endpoints."""

    def __init__(
        self,
        *,
        always_500: bool = False,
        busqueda_always_500: bool = False,
        malformed_json: bool = False,
        stamping_trap: bool = False,
        request_sleep: float = 0.005,
    ) -> None:
        self.always_500 = always_500
        self.busqueda_always_500 = busqueda_always_500
        self.malformed_json = malformed_json
        self.stamping_trap = stamping_trap
        self.request_sleep = request_sleep
        self._lock = threading.Lock()
        self.in_flight = 0
        self.max_in_flight = 0
        self.requests: list[tuple[str, dict[str, str]]] = []
        self._server: _ThreadingTestHTTPServer | None = None
        self._thread: threading.Thread | None = None
        self.port = 0

    @property
    def base_url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _payload_for(self, path: str) -> bytes:
        if self.malformed_json:
            return b"{invalid json"
        low = path.lower()
        if "entidadesmercado" in low:
            return json.dumps(
                [
                    {
                        "codEntidad": 19,
                        "codEnvio": "E019",
                        "razonSocial": "Banco Solidario S.A.",
                        "sigla": "BSO ",
                        "estadoRegistro": "A",
                        "tipoEntidad": {
                            "codTipo": "T001",
                            "nombre": "Bancos Múltiples",
                            "estadoRegistro": "A",
                            "bvigente": True,
                        },
                    },
                    {
                        "codEntidad": 20,
                        "codEnvio": "E020",
                        "razonSocial": "Banco Ganadero S.A.",
                        "sigla": "BGA",
                        "estadoRegistro": "A",
                        "tipoEntidad": {
                            "codTipo": "T001",
                            "nombre": "Bancos Múltiples",
                            "estadoRegistro": "A",
                            "bvigente": True,
                        },
                    },
                ]
            ).encode("utf-8")
        if "tipos" in low:
            return json.dumps(
                [
                    {
                        "desGrupo": "Ventanilla de Cobranza",
                        "ccodigo": "S04",
                        "tdescripcion": "Ventanilla de Cobranza",
                        "tnombre": "Ventanilla de Cobranza",
                        "cgrupo": "VC",
                    },
                    {
                        "desGrupo": "Sucursal",
                        "ccodigo": "S02",
                        "tdescripcion": "Sucursal",
                        "tnombre": "Sucursal",
                        "cgrupo": "SU",
                    },
                ]
            ).encode("utf-8")
        if "busqueda" in low:
            canonical_paf = {
                "codigoPAF": 19515,
                "numeroSucursal": 1,
                "codigoEntidad": 19,
                "entidad": "Banco Solidario S.A.",
                "fechaModificacion": "2026-04-01T12:00:00.000+0000",
                "estado": True,
                "latitud": -16.5,
                "longitud": -68.15,
                "contenidoHTML": "<strong>Dirección:</strong> Av. Camacho 100<br/><strong>Teléfono:</strong> 2-2222222",
                "tipoPAF": "Ventanilla de Cobranza",
                "departamento": "La Paz",
                "centidadTipo": 1,
                "desGrupo": "Ventanilla de Cobranza",
                "tdescripcion": "Ventanilla de Cobranza",
                "cgrupo": "VC",
                "tentidadSigla": "BSO ",
                "ctipoSucursal": "S04 ",
            }
            if self.stamping_trap:
                return json.dumps({"content": [canonical_paf]}).encode("utf-8")
            if "/19/" in path:
                return json.dumps({"content": [canonical_paf]}).encode("utf-8")
            return json.dumps({"content": []}).encode("utf-8")
        return b"[]"

    def __enter__(self) -> _LocalMockASFIServer:
        parent = self

        class _Handler(http.server.BaseHTTPRequestHandler):
            def log_message(self, format: str, *args: object) -> None:
                return

            def do_GET(self) -> None:
                with parent._lock:
                    parent.in_flight += 1
                    parent.max_in_flight = max(parent.max_in_flight, parent.in_flight)
                    parent.requests.append(
                        (self.path, {k.lower(): v for k, v in self.headers.items()})
                    )
                try:
                    if parent.request_sleep > 0:
                        time.sleep(parent.request_sleep)
                    if parent.always_500 or (
                        parent.busqueda_always_500 and "busqueda" in self.path.lower()
                    ):
                        body = b'{"error": "server error"}'
                        self.send_response(500)
                        self.send_header("Content-Type", "application/json")
                        self.send_header("Content-Length", str(len(body)))
                        self.end_headers()
                        self.wfile.write(body)
                        return
                    body = parent._payload_for(self.path)
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json; charset=utf-8")
                    self.send_header("Content-Length", str(len(body)))
                    self.end_headers()
                    self.wfile.write(body)
                finally:
                    with parent._lock:
                        parent.in_flight -= 1

        self._server = _ThreadingTestHTTPServer(("127.0.0.1", 0), _Handler)
        self.port = int(self._server.server_address[1])
        self._thread = threading.Thread(
            target=self._server.serve_forever,
            kwargs={"poll_interval": 0.02},
            daemon=True,
        )
        self._thread.start()
        return self

    def __exit__(self, exc_type: object, exc: object, tb: object) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=3.0)
            self._thread = None


def test_cli_extract_3_endpoints_http_server_and_transform_roundtrip(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out_dir = tmp_path / "extracted_raw"
    proc_dir = tmp_path / "processed"
    monkeypatch.setenv("ASFI_API_KEY", "test-ephemeral-key")
    monkeypatch.delenv("ASFI_BASE_URL", raising=False)
    monkeypatch.delenv("ASFI_API_BASE_URL", raising=False)

    runner = CliRunner()
    with _LocalMockASFIServer() as srv:
        res = runner.invoke(
            cli_main,
            [
                "extract",
                "--output-dir",
                str(out_dir),
                "--base-url",
                srv.base_url,
                "--delay",
                "0",
                "--retries",
                "1",
                "--dept",
                "2",
            ],
        )
        assert res.exit_code == 0, res.output
        assert srv.max_in_flight == 1
        assert len(srv.requests) >= 3
        for _, hdrs in srv.requests:
            assert hdrs.get("apikey") == "test-ephemeral-key"

    for fname in (
        "entidades_mercado.csv",
        "puntosAtencion_tipos.csv",
        "puntosAtencion_busqueda_completo.csv",
        "manifest.json",
    ):
        assert (out_dir / fname).is_file(), f"Missing {fname}"

    assert verify_raw_manifest(out_dir) == []
    manifest = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
    assert sorted(f["filename"] for f in manifest["files"]) == [
        "entidades_mercado.csv",
        "puntosAtencion_busqueda_completo.csv",
        "puntosAtencion_tipos.csv",
    ]

    # Full extract -> transform round-trip verifies tipoEntidad repr serialization & manifest
    transform_result = run_transform(
        raw_dir=out_dir, processed_dir=proc_dir, verify_raw=True
    )
    assert transform_result.report["deduplication"]["kept_rows"] == 1
    assert transform_result.report["normalization"]["tipo_entidad_parsed_rows"] == 2
    assert all(transform_result.report["parity_checks"].values())


def test_cli_extract_base_url_env_fallback_and_stamping_trap(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    out_dir = tmp_path / "stamping_raw"
    monkeypatch.setenv("ASFI_API_KEY", "stamping-key")
    runner = CliRunner()

    with _LocalMockASFIServer(stamping_trap=True) as srv:
        monkeypatch.setenv("ASFI_BASE_URL", srv.base_url)
        dry = runner.invoke(
            cli_main,
            ["extract", "--output-dir", str(out_dir), "--dry-run"],
        )
        assert dry.exit_code == 0, dry.output
        assert json.loads(dry.output)["base_url"] == srv.base_url

        res = runner.invoke(
            cli_main,
            [
                "extract",
                "--output-dir",
                str(out_dir),
                "--delay",
                "0",
                "--retries",
                "1",
                "--dept",
                "2",
            ],
        )
        assert res.exit_code == 0, res.output

    rows = _load_csv_dicts(out_dir / "puntosAtencion_busqueda_completo.csv")
    assert len(rows) == 1
    assert rows[0]["codigoPAF"] == "19515"
    assert rows[0]["codigoEntidad"] == "19"
    assert rows[0]["cgrupo"] == "VC"


def test_cli_extract_failure_modes_never_write_manifest(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("ASFI_API_KEY", "fail-test-key")
    runner = CliRunner()

    # 1. Permanent HTTP 500 across all endpoints -> non-zero exit, no manifest.json
    out_500 = tmp_path / "fail_500"
    with _LocalMockASFIServer(always_500=True, request_sleep=0.0) as srv:
        res_500 = runner.invoke(
            cli_main,
            [
                "extract",
                "--output-dir",
                str(out_500),
                "--base-url",
                srv.base_url,
                "--delay",
                "0",
                "--retries",
                "1",
                "--dept",
                "2",
            ],
        )
    assert res_500.exit_code != 0
    assert "Traceback" not in res_500.output
    assert not (out_500 / "manifest.json").exists()

    # 2. Catalogs succeed, all busqueda combinations return HTTP 500 -> non-zero exit, no manifest.json
    out_combo_500 = tmp_path / "fail_combo_500"
    with _LocalMockASFIServer(busqueda_always_500=True, request_sleep=0.0) as srv:
        res_combo = runner.invoke(
            cli_main,
            [
                "extract",
                "--output-dir",
                str(out_combo_500),
                "--base-url",
                srv.base_url,
                "--delay",
                "0",
                "--retries",
                "1",
                "--dept",
                "2",
            ],
        )
    assert res_combo.exit_code != 0
    assert "Traceback" not in res_combo.output
    assert not (out_combo_500 / "manifest.json").exists()

    # 3. Malformed JSON -> non-zero exit, no manifest.json
    out_bad_json = tmp_path / "fail_bad_json"
    with _LocalMockASFIServer(malformed_json=True, request_sleep=0.0) as srv:
        res_bad = runner.invoke(
            cli_main,
            [
                "extract",
                "--output-dir",
                str(out_bad_json),
                "--base-url",
                srv.base_url,
                "--delay",
                "0",
                "--retries",
                "1",
                "--dept",
                "2",
            ],
        )
    assert res_bad.exit_code != 0
    assert "Traceback" not in res_bad.output
    assert not (out_bad_json / "manifest.json").exists()

    # 4. Regular file passed as --output-dir -> rejected before any HTTP call
    blocker = tmp_path / "not_a_dir"
    blocker.write_text("blocker\n", encoding="utf-8")
    with _LocalMockASFIServer(request_sleep=0.0) as srv:
        res_file = runner.invoke(
            cli_main,
            [
                "extract",
                "--output-dir",
                str(blocker),
                "--base-url",
                srv.base_url,
                "--delay",
                "0",
                "--retries",
                "1",
            ],
        )
        assert res_file.exit_code != 0
        assert "Traceback" not in res_file.output
        assert srv.requests == []

    # 5. Invalid base_url rejected
    res_url = runner.invoke(
        cli_main,
        [
            "extract",
            "--output-dir",
            str(tmp_path / "bad_url"),
            "--base-url",
            "ftp://invalid.example",
            "--dry-run",
        ],
    )
    assert res_url.exit_code != 0
    assert "Traceback" not in res_url.output


def _write_synthetic_paf_csv(
    path: Path,
    rows: list[dict[str, Any]],
    *,
    fieldnames: list[str] | None = None,
) -> None:
    cols = fieldnames or [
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
        "cod_entidad",
        "html_direccion",
        "html_telefono",
        "html_horarios_json",
        "slug_paf",
    ]
    with path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cols, lineterminator="\n")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in cols})


def _sample_paf_raw_row(**overrides: Any) -> dict[str, Any]:
    row: dict[str, Any] = {
        "codigoPAF": "9001",
        "numeroSucursal": "1",
        "codigoEntidad": "100",
        "entidad": "Banco Demo S.A.",
        "fechaModificacion": "2026-04-02T22:34:38.000+0000",
        "estado": "True",
        "latitud": "-16.5",
        "longitud": "-68.15",
        "contenidoHTML": "<strong>DIRECCION:</strong> Av. Arce 123",
        "tipoPAF": "C",
        "departamento": "La Paz",
        "centidadTipo": "1",
        "desGrupo": "Cajero Automático",
        "tdescripcion": "Cajero Automático",
        "cgrupo": "CA",
        "tentidadSigla": "BMD",
        "ctipoSucursal": "S05 ",
        "cod_departamento": "2",
        "cod_entidad": "100",
        "html_direccion": "Av. Arce 123",
        "html_telefono": "2222222",
        "html_horarios_json": '["Lunes a Viernes 08:30-16:30"]',
        "slug_paf": "banco-demo-sa-cajero-9001",
    }
    row.update(overrides)
    return row


def test_extractor_rejects_corrupted_and_tampered_cache_snapshots(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PR1-GAP-02: fail-closed cache verification catches tampering and malformed JSON."""
    monkeypatch.setenv("ASFI_API_KEY", "cache-guard-key")
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    raw_dir = tmp_path / "raw"
    _write_synthetic_catalogs(raw_dir)

    cfg = ExtractConfig(
        api_key="cache-guard-key",
        delay_seconds=0.0,
        max_retries=1,
        cache_dir=cache_dir,
        use_cache=True,
    )
    transport = httpx.MockTransport(
        lambda req: httpx.Response(200, json=[])
    )

    bad_cases: list[tuple[str, str]] = [
        (
            "tampered_sha",
            json.dumps(
                {
                    "query": {"cod_departamento": "2", "cod_entidad": 100, "cgrupo": "CA"},
                    "items": [{"codigoPAF": 777, "codigoEntidad": 100, "cgrupo": "CA"}],
                    "raw_sha256": "0" * 64,
                }
            ),
        ),
        ("truncated_json", "{truncated"),
        ("non_dict_root", "[]"),
        (
            "null_items",
            json.dumps(
                {
                    "query": {"cod_departamento": "2", "cod_entidad": 100, "cgrupo": "CA"},
                    "items": None,
                    "raw_sha256": "a" * 64,
                }
            ),
        ),
        (
            "non_dict_item",
            json.dumps(
                {
                    "query": {"cod_departamento": "2", "cod_entidad": 100, "cgrupo": "CA"},
                    "items": ["not-a-dict"],
                    "raw_sha256": "a" * 64,
                }
            ),
        ),
    ]

    with httpx.Client(transport=transport) as client:
        extractor = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
        cache_file = cache_dir / "paf_2_100_CA.json"
        for label, body in bad_cases:
            cache_file.write_text(body, encoding="utf-8")
            with pytest.raises(ASFIRequestError, match="Cache integrity check failed"):
                extractor.fetch_combination("2", 100, "CA")

    # Verify CLI exits non-zero cleanly without traceback on corrupted cache snapshot
    (cache_dir / "paf_2_100_CA.json").write_text(bad_cases[0][1], encoding="utf-8")
    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "extract",
            "--raw-dir",
            str(raw_dir),
            "--cache-dir",
            str(cache_dir),
            "--delay",
            "0",
            "--retries",
            "1",
            "--dept",
            "2",
            "--entidad",
            "100",
            "--grupo",
            "CA",
        ],
    )
    assert res.exit_code != 0
    assert "Error:" in res.output
    assert "Traceback" not in res.output
    assert res.exception is None or isinstance(res.exception, SystemExit)


def test_cli_transform_and_manifest_raw_emit_clean_errors_without_tracebacks(
    tmp_path: Path,
) -> None:
    """PR1-GAP-03: transform and manifest-raw wrap OSError/KeyError/ValueError/csv.Error cleanly."""
    runner = CliRunner()

    # 1. transform --processed-dir <regular_file>
    blocker = tmp_path / "regular_file"
    blocker.write_text("blocker\n", encoding="utf-8")
    res_1 = runner.invoke(
        cli_main,
        [
            "transform",
            "--raw-dir",
            str(RAW_DIR),
            "--processed-dir",
            str(blocker),
            "--no-verify-raw",
        ],
    )
    assert res_1.exit_code != 0
    assert "Error:" in res_1.output
    assert "Traceback" not in res_1.output
    assert res_1.exception is None or isinstance(res_1.exception, SystemExit)

    # 2. transform --no-verify-raw with missing CSV column
    bad_col_dir = tmp_path / "missing_col"
    _write_synthetic_catalogs(bad_col_dir)
    _write_synthetic_paf_csv(
        bad_col_dir / "puntosAtencion_busqueda_completo.csv",
        [{"codigoPAF": "1"}],
        fieldnames=["codigoPAF"],
    )
    res_2 = runner.invoke(
        cli_main,
        [
            "transform",
            "--raw-dir",
            str(bad_col_dir),
            "--processed-dir",
            str(tmp_path / "out_2"),
            "--no-verify-raw",
        ],
    )
    assert res_2.exit_code != 0
    assert "Error:" in res_2.output
    assert "Traceback" not in res_2.output
    assert res_2.exception is None or isinstance(res_2.exception, SystemExit)

    # 3. manifest-raw --manifest <existing_dir>
    existing_dir = tmp_path / "existing_manifest_dir"
    existing_dir.mkdir()
    res_3 = runner.invoke(
        cli_main,
        [
            "manifest-raw",
            "--raw-dir",
            str(RAW_DIR),
            "--manifest",
            str(existing_dir),
        ],
    )
    assert res_3.exit_code != 0
    assert "Error:" in res_3.output
    assert "Traceback" not in res_3.output
    assert res_3.exception is None or isinstance(res_3.exception, SystemExit)

    # 4. manifest-raw with invalid fechaModificacion
    bad_ts_dir = tmp_path / "bad_ts_raw"
    _write_synthetic_catalogs(bad_ts_dir)
    _write_synthetic_paf_csv(
        bad_ts_dir / "puntosAtencion_busqueda_completo.csv",
        [_sample_paf_raw_row(fechaModificacion="not-a-timestamp")],
    )
    res_4 = runner.invoke(
        cli_main,
        [
            "manifest-raw",
            "--raw-dir",
            str(bad_ts_dir),
        ],
    )
    assert res_4.exit_code != 0
    assert "Error:" in res_4.output
    assert "Traceback" not in res_4.output
    assert res_4.exception is None or isinstance(res_4.exception, SystemExit)

    # 5. manifest-raw with missing raw snapshot file
    empty_raw_dir = tmp_path / "empty_raw"
    empty_raw_dir.mkdir()
    res_5 = runner.invoke(
        cli_main,
        [
            "manifest-raw",
            "--raw-dir",
            str(empty_raw_dir),
        ],
    )
    assert res_5.exit_code != 0
    assert "Error:" in res_5.output
    assert "Traceback" not in res_5.output
    assert res_5.exception is None or isinstance(res_5.exception, SystemExit)


def test_timestamp_parsers_accept_lowercase_z_and_reject_naive_timestamps() -> None:
    """PR1-GAP-04: accept RFC 3339 lowercase 'z' and reject host-dependent naive timestamps."""
    for parser in (_parse_timestamp_utc, _parse_utc_timestamp):
        dt_whole = parser("2026-04-02T22:34:38z")
        assert dt_whole == datetime(2026, 4, 2, 22, 34, 38, tzinfo=timezone.utc)

        dt_ms = parser("2026-04-02T22:34:38.500z")
        assert dt_ms == datetime(2026, 4, 2, 22, 34, 38, 500_000, tzinfo=timezone.utc)

        with pytest.raises(ValueError, match="timezone offset"):
            parser("2026-04-02T12:00:00")


def test_blank_filters_duplicate_catalog_pks_and_whitespace_phone(
    tmp_path: Path,
) -> None:
    """PR1-GAP-06: reject blank CLI/API filters, duplicate catalog PKs, and strip whitespace phone."""
    runner = CliRunner()

    for args in (
        ["extract", "--dry-run", "--dept", "   "],
        ["extract", "--dry-run", "--grupo", "  "],
    ):
        res = runner.invoke(cli_main, args)
        assert res.exit_code != 0
        assert "Error:" in res.output
        assert "Traceback" not in res.output

    cfg = ExtractConfig(api_key="filter-guard", delay_seconds=0.0)
    transport = httpx.MockTransport(lambda req: httpx.Response(200, json=[]))
    with httpx.Client(transport=transport) as client:
        extractor = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
        with pytest.raises(ValueError, match="Departamento filter values"):
            extractor.extract_all(
                tmp_path / "f1",
                departamentos=["  "],
                entidades=[100],
                grupos=["CA"],
            )
        with pytest.raises(ValueError, match="Grupo filter values"):
            extractor.extract_all(
                tmp_path / "f2",
                departamentos=["2"],
                entidades=[100],
                grupos=["   "],
            )

    # Duplicate codEntidad in entidades_mercado.csv -> raises ValueError
    dup_ent_dir = tmp_path / "dup_ent"
    _write_synthetic_catalogs(dup_ent_dir)
    ent_path = dup_ent_dir / "entidades_mercado.csv"
    ent_lines = ent_path.read_text(encoding="utf-8").splitlines()
    ent_path.write_text("\n".join([ent_lines[0], ent_lines[1], ent_lines[1]]) + "\n", encoding="utf-8")
    _write_synthetic_paf_csv(
        dup_ent_dir / "puntosAtencion_busqueda_completo.csv",
        [_sample_paf_raw_row()],
    )
    with pytest.raises(ValueError, match="Duplicate codEntidad"):
        run_transform(dup_ent_dir, tmp_path / "proc_dup_ent", verify_raw=False)

    # Duplicate ccodigo in puntosAtencion_tipos.csv -> raises ValueError
    dup_tip_dir = tmp_path / "dup_tip"
    _write_synthetic_catalogs(dup_tip_dir)
    tip_path = dup_tip_dir / "puntosAtencion_tipos.csv"
    tip_lines = tip_path.read_text(encoding="utf-8").splitlines()
    tip_path.write_text("\n".join([tip_lines[0], tip_lines[1], tip_lines[1]]) + "\n", encoding="utf-8")
    _write_synthetic_paf_csv(
        dup_tip_dir / "puntosAtencion_busqueda_completo.csv",
        [_sample_paf_raw_row()],
    )
    with pytest.raises(ValueError, match="Duplicate ccodigo"):
        run_transform(dup_tip_dir, tmp_path / "proc_dup_tip", verify_raw=False)

    # Whitespace-only html_telefono -> None ("" in CSV, null in Parquet, counted in report)
    ws_phone_dir = tmp_path / "ws_phone"
    _write_synthetic_catalogs(ws_phone_dir)
    _write_synthetic_paf_csv(
        ws_phone_dir / "puntosAtencion_busqueda_completo.csv",
        [_sample_paf_raw_row(html_telefono="   \t  ")],
    )
    ws_proc = tmp_path / "proc_ws_phone"
    result = run_transform(ws_phone_dir, ws_proc, verify_raw=False)
    assert result.report["normalization"]["html_telefono_null_rows"] == 1
    csv_rows = _load_csv_dicts(ws_proc / "puntos_atencion.csv")
    assert csv_rows[0]["html_telefono"] == ""
    pq_table = pq.read_table(ws_proc / "puntos_atencion.parquet")
    assert pq_table.column("html_telefono").to_pylist() == [None]


def test_extract_all_local_catalogs_cache_hits_fail_fast_and_auth_abort(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PR1-GAP-07 (1/3): local catalogs, cache hits, fail_fast, auth abort, timeout, custom output, dir guard."""
    monkeypatch.setenv("ASFI_API_KEY", "cov-extract-key")
    raw_dir = tmp_path / "raw_local"
    cache_dir = tmp_path / "cache_local"
    _write_synthetic_catalogs(raw_dir)

    item_payload = [
        {
            "codigoPAF": 8001,
            "numeroSucursal": 1,
            "codigoEntidad": 100,
            "entidad": "Banco Demo S.A.",
            "fechaModificacion": "2026-04-02T22:34:38.000+0000",
            "estado": True,
            "latitud": -16.5,
            "longitud": -68.15,
            "contenidoHTML": "<strong>DIRECCION:</strong> Calle 1",
            "tipoPAF": "C",
            "departamento": "La Paz",
            "centidadTipo": 1,
            "desGrupo": "Cajero Automático",
            "tdescripcion": "Cajero Automático",
            "cgrupo": "CA",
            "tentidadSigla": "BMD",
            "ctipoSucursal": "S05",
        }
    ]

    # 1. Local catalogs (entidades=None, grupos=None) + custom output filename inside raw_dir
    cfg = ExtractConfig(
        api_key="cov-extract-key",
        delay_seconds=0.0,
        max_retries=1,
        cache_dir=cache_dir,
        use_cache=True,
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=item_payload))
    ) as client:
        ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
        custom_out = raw_dir / "custom_busqueda.csv"
        s1 = ext.extract_all(raw_dir, output_csv=custom_out, departamentos=["2"])
        assert s1.total_combinations == 1
        assert s1.http_requests == 1
        assert s1.cache_hits == 0
        manifest = json.loads((raw_dir / "manifest.json").read_text(encoding="utf-8"))
        assert "custom_busqueda.csv" in [f["filename"] for f in manifest["files"]]

        # Second run hits cache with 0 HTTP requests
        s2 = ext.extract_all(raw_dir, output_csv=custom_out, departamentos=["2"])
        assert s2.cache_hits == s2.total_combinations == 1
        assert s2.http_requests == 0

    # 2. output_csv pointing to an existing directory -> ValueError
    existing_out_dir = tmp_path / "is_a_dir"
    existing_out_dir.mkdir()
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[]))
    ) as client:
        ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
        with pytest.raises(ValueError, match="Output CSV path is a directory"):
            ext.extract_all(
                raw_dir,
                output_csv=existing_out_dir,
                departamentos=["2"],
                entidades=[100],
                grupos=["CA"],
            )

    # 3. fail_fast=False tolerates partial failure vs fail_fast=True aborts on first 500
    def partial_500_handler(req: httpx.Request) -> httpx.Response:
        if "/busqueda/1/" in str(req.url):
            return httpx.Response(500, text="server error")
        return httpx.Response(200, json=item_payload)

    cfg_partial = ExtractConfig(
        api_key="cov-extract-key",
        delay_seconds=0.0,
        max_retries=1,
        use_cache=False,
        fail_fast=False,
    )
    with httpx.Client(transport=httpx.MockTransport(partial_500_handler)) as client:
        ext = ASFIExtractor(cfg_partial, client=client, sleep_fn=lambda _: None)
        s_partial = ext.extract_all(
            tmp_path / "partial_raw",
            departamentos=["1", "2"],
            entidades=[100],
            grupos=["CA"],
        )
        assert s_partial.successful_combinations == 1
        assert s_partial.failed_combinations == 1

    cfg_ff = ExtractConfig(
        api_key="cov-extract-key",
        delay_seconds=0.0,
        max_retries=1,
        use_cache=False,
        fail_fast=True,
    )
    with httpx.Client(transport=httpx.MockTransport(partial_500_handler)) as client:
        ext = ASFIExtractor(cfg_ff, client=client, sleep_fn=lambda _: None)
        with pytest.raises(ASFIRequestError):
            ext.extract_all(
                tmp_path / "ff_raw",
                departamentos=["1", "2"],
                entidades=[100],
                grupos=["CA"],
            )

    # 4. ASFIAuthError (401) aborts immediately even when fail_fast=False
    auth_calls = 0

    def auth_401_handler(req: httpx.Request) -> httpx.Response:
        nonlocal auth_calls
        auth_calls += 1
        return httpx.Response(401, text="unauthorized")

    with httpx.Client(transport=httpx.MockTransport(auth_401_handler)) as client:
        ext = ASFIExtractor(cfg_partial, client=client, sleep_fn=lambda _: None)
        with pytest.raises(ASFIAuthError):
            ext.extract_all(
                tmp_path / "auth_raw",
                departamentos=["1", "2"],
                entidades=[100],
                grupos=["CA"],
            )
        assert auth_calls == 1

    # 5. Timeout retry exhaustion -> ASFIRequestError
    def always_timeout(req: httpx.Request) -> httpx.Response:
        raise httpx.ReadTimeout("timed out")

    with httpx.Client(transport=httpx.MockTransport(always_timeout)) as client:
        ext = ASFIExtractor(cfg_ff, client=client, sleep_fn=lambda _: None)
        with pytest.raises(ASFIRequestError, match="timed out"):
            ext.fetch_combination("2", 100, "CA")


def test_verify_raw_manifest_all_mismatch_branches_and_dry_run_corrupt_catalogs(
    tmp_path: Path,
) -> None:
    """PR1-GAP-07 (2/3): exercise every verify_raw_manifest error branch & dry-run corrupt catalogs."""
    # Missing manifest
    missing_errs = verify_raw_manifest(tmp_path / "no_manifest")
    assert any("Manifest file not found" in e for e in missing_errs)

    # Malformed JSON manifest
    bad_json_dir = tmp_path / "bad_json"
    bad_json_dir.mkdir()
    (bad_json_dir / "manifest.json").write_text("{broken", encoding="utf-8")
    assert any("Failed to read manifest" in e for e in verify_raw_manifest(bad_json_dir))

    # Empty files list
    empty_files_dir = tmp_path / "empty_files"
    empty_files_dir.mkdir()
    (empty_files_dir / "manifest.json").write_text(json.dumps({"files": []}), encoding="utf-8")
    assert any("empty 'files' list" in e for e in verify_raw_manifest(empty_files_dir))

    # Missing filename key + missing raw file
    missing_entries_dir = tmp_path / "missing_entries"
    missing_entries_dir.mkdir()
    (missing_entries_dir / "manifest.json").write_text(
        json.dumps({"files": ["not-a-dict", {}, {"filename": "ghost.csv"}]}),
        encoding="utf-8",
    )
    entry_errs = verify_raw_manifest(missing_entries_dir)
    assert any("must be a JSON object" in e for e in entry_errs)
    assert any("missing 'filename'" in e for e in entry_errs)
    assert any("Missing raw file:" in e and "ghost.csv" in e for e in entry_errs)

    # BOM, CRLF, column count, and column name mismatches
    mismatch_dir = tmp_path / "mismatch"
    mismatch_dir.mkdir()
    sample_csv = mismatch_dir / "sample.csv"
    sample_csv.write_bytes(b"\xef\xbb\xbfa,b\r\n1,2\r\n")
    (mismatch_dir / "manifest.json").write_text(
        json.dumps(
            {
                "files": [
                    {
                        "filename": "sample.csv",
                        "sha256": sha256_file(sample_csv),
                        "byte_size": sample_csv.stat().st_size,
                        "rows": 1,
                        "has_bom": False,
                        "embedded_crlf_count": 0,
                        "columns": 3,
                        "column_names": ["x", "y"],
                    }
                ]
            }
        ),
        encoding="utf-8",
    )
    mm_errs = verify_raw_manifest(mismatch_dir)
    assert any("has_bom mismatch" in e for e in mm_errs)
    assert any("embedded_crlf_count mismatch" in e for e in mm_errs)
    assert any("column count mismatch" in e for e in mm_errs)
    assert any("column_names mismatch" in e for e in mm_errs)

    # extract --dry-run on malformed entidades_mercado.csv and puntosAtencion_tipos.csv
    runner = CliRunner()
    corrupt_ent = tmp_path / "corrupt_ent"
    corrupt_ent.mkdir()
    (corrupt_ent / "entidades_mercado.csv").write_text("badcol\n1\n", encoding="utf-8")
    r_ent = runner.invoke(cli_main, ["extract", "--dry-run", "--raw-dir", str(corrupt_ent)])
    assert r_ent.exit_code != 0
    assert "Error:" in r_ent.output
    assert "Traceback" not in r_ent.output

    corrupt_tip = tmp_path / "corrupt_tip"
    corrupt_tip.mkdir()
    (corrupt_tip / "puntosAtencion_tipos.csv").write_text("badcol\n1\n", encoding="utf-8")
    r_tip = runner.invoke(
        cli_main,
        ["extract", "--dry-run", "--raw-dir", str(corrupt_tip), "--entidad", "100"],
    )
    assert r_tip.exit_code != 0
    assert "Error:" in r_tip.output
    assert "Traceback" not in r_tip.output


def test_transform_validation_guards_remaining_mismatches_and_nonzero_ms(
    tmp_path: Path,
) -> None:
    """PR1-GAP-07 (3/3): verify_raw failure, parse_tipo_entidad/_parse_bool/horarios guards, dedup mismatches, nonzero ms."""
    # 1. parse_tipo_entidad validation branches
    with pytest.raises(ValueError, match="Expected dict in tipoEntidad"):
        parse_tipo_entidad("['not', 'dict']")
    with pytest.raises(ValueError, match="Unexpected tipoEntidad keys"):
        parse_tipo_entidad("{'codTipo': 'T001'}")
    with pytest.raises(ValueError, match="Invalid tipoEntidad codTipo"):
        parse_tipo_entidad(
            "{'codTipo': 'BAD', 'nombre': 'X', 'estadoRegistro': 'A', 'bvigente': True}"
        )
    with pytest.raises(ValueError, match="Expected bool for tipoEntidad\\['bvigente'\\]"):
        parse_tipo_entidad(
            "{'codTipo': 'T001', 'nombre': 'X', 'estadoRegistro': 'A', 'bvigente': 'yes'}"
        )

    # 2. _parse_bool error
    with pytest.raises(ValueError, match="Cannot parse boolean"):
        _parse_bool("maybe")

    # 3. deduplicate_paf_rows: remaining_mismatches > 0 (sole & multi-row) + unknown ctipoSucursal in duplicate group
    sole_mismatch = _sample_paf_raw_row(codigoPAF="10", codigoEntidad="100", cod_entidad="999")
    _, audit_sole = deduplicate_paf_rows([sole_mismatch], {"S05": "CA"})
    assert audit_sole["remaining_mismatches"] == 1

    dup_a = _sample_paf_raw_row(codigoPAF="20", codigoEntidad="100", cod_entidad="999")
    dup_b = _sample_paf_raw_row(codigoPAF="20", codigoEntidad="100", cod_entidad="888")
    _, audit_dup = deduplicate_paf_rows([dup_a, dup_b], {"S05": "CA"})
    assert audit_dup["remaining_mismatches"] == 1

    unknown_a = _sample_paf_raw_row(codigoPAF="30", ctipoSucursal="Z99")
    unknown_b = _sample_paf_raw_row(codigoPAF="30", ctipoSucursal="Z99")
    with pytest.raises(ValueError, match="Unknown ctipoSucursal"):
        deduplicate_paf_rows([unknown_a, unknown_b], {"S05": "CA"})

    # 4. run_transform(verify_raw=True) rejects tampered raw file
    tampered_dir = tmp_path / "tampered_raw"
    _write_synthetic_catalogs(tampered_dir)
    _write_synthetic_paf_csv(
        tampered_dir / "puntosAtencion_busqueda_completo.csv",
        [_sample_paf_raw_row()],
    )
    write_raw_manifest(tampered_dir)
    (tampered_dir / "puntosAtencion_tipos.csv").write_text("tampered\n", encoding="utf-8")
    with pytest.raises(ValueError, match="Raw manifest verification failed"):
        run_transform(tampered_dir, tmp_path / "proc_tampered", verify_raw=True)

    # 5. run_transform wraps tipoEntidad parse error with codEntidad
    bad_tipo_dir = tmp_path / "bad_tipo"
    _write_synthetic_catalogs(bad_tipo_dir)
    with (bad_tipo_dir / "entidades_mercado.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(
            fh,
            fieldnames=["codEntidad", "codEnvio", "razonSocial", "sigla", "tipoEntidad", "estadoRegistro"],
            lineterminator="\n",
        )
        w.writeheader()
        w.writerow(
            {
                "codEntidad": "100",
                "codEnvio": "E100",
                "razonSocial": "Bad Bank",
                "sigla": "BB",
                "tipoEntidad": "{invalid",
                "estadoRegistro": "A",
            }
        )
    _write_synthetic_paf_csv(
        bad_tipo_dir / "puntosAtencion_busqueda_completo.csv",
        [_sample_paf_raw_row()],
    )
    with pytest.raises(ValueError, match="Failed to parse tipoEntidad for codEntidad=100"):
        run_transform(bad_tipo_dir, tmp_path / "proc_bad_tipo", verify_raw=False)

    # 6. Invalid html_horarios_json -> ValueError
    bad_hor_dir = tmp_path / "bad_horarios"
    _write_synthetic_catalogs(bad_hor_dir)
    _write_synthetic_paf_csv(
        bad_hor_dir / "puntosAtencion_busqueda_completo.csv",
        [_sample_paf_raw_row(html_horarios_json='{"not": "a list"}')],
    )
    with pytest.raises(ValueError, match="Invalid html_horarios_json"):
        run_transform(bad_hor_dir, tmp_path / "proc_bad_hor", verify_raw=False)

    # 7. Non-zero millisecond timestamp parity across CSV, Parquet, and GeoJSON
    ms_dir = tmp_path / "ms_raw"
    _write_synthetic_catalogs(ms_dir)
    _write_synthetic_paf_csv(
        ms_dir / "puntosAtencion_busqueda_completo.csv",
        [_sample_paf_raw_row(fechaModificacion="2025-06-15T14:30:45.500+0000")],
    )
    ms_proc = tmp_path / "proc_ms"
    run_transform(ms_dir, ms_proc, verify_raw=False)
    csv_row = _load_csv_dicts(ms_proc / "puntos_atencion.csv")[0]
    assert csv_row["fechaModificacion"] == "2025-06-15T14:30:45.500Z"
    pq_dt = pq.read_table(ms_proc / "puntos_atencion.parquet").column("fechaModificacion").to_pylist()[0]
    assert pq_dt == datetime(2025, 6, 15, 14, 30, 45, 500_000, tzinfo=timezone.utc)
    gj = json.loads((ms_proc / "puntos_atencion.geojson").read_text(encoding="utf-8"))
    assert gj["features"][0]["properties"]["fechaModificacion"] == "2025-06-15T14:30:45.500Z"


def test_multi_combo_cache_corruption_and_query_mismatch_abort_fail_closed(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PR1-I2-GAP-01: ASFICacheError aborts multi-combo extract_all/CLI even with fail_fast=False, and verifies query envelope."""
    assert ExportedASFICacheError is ASFICacheError
    assert issubclass(ASFICacheError, ASFIRequestError)

    monkeypatch.setenv("ASFI_API_KEY", "cache-i2-key")
    cache_dir = tmp_path / "cache"
    cache_dir.mkdir()
    raw_dir = tmp_path / "raw"
    _write_synthetic_catalogs(raw_dir)

    valid_item = [
        {
            "codigoPAF": 8102,
            "numeroSucursal": 1,
            "codigoEntidad": 100,
            "entidad": "Banco Demo S.A.",
            "fechaModificacion": "2026-04-02T22:34:38.000+0000",
            "estado": True,
            "latitud": -16.5,
            "longitud": -68.15,
            "contenidoHTML": "<strong>Direccion:</strong> Calle 2",
            "tipoPAF": "C",
            "departamento": "La Paz",
            "centidadTipo": 1,
            "desGrupo": "Cajero Automático",
            "tdescripcion": "Cajero Automático",
            "cgrupo": "CA",
            "tentidadSigla": "BMD",
            "ctipoSucursal": "S05",
        }
    ]
    import hashlib

    valid_sha = hashlib.sha256(
        json.dumps(
            valid_item,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
            allow_nan=False,
        ).encode("utf-8")
    ).hexdigest()

    # Combo 2 (dept=2) is completely valid in cache
    (cache_dir / "paf_2_100_CA.json").write_text(
        json.dumps(
            {
                "query": {"cod_departamento": "2", "cod_entidad": 100, "cgrupo": "CA"},
                "items": valid_item,
                "raw_sha256": valid_sha,
            }
        ),
        encoding="utf-8",
    )
    # Combo 1 (dept=1) has tampered raw_sha256
    (cache_dir / "paf_1_100_CA.json").write_text(
        json.dumps(
            {
                "query": {"cod_departamento": "1", "cod_entidad": 100, "cgrupo": "CA"},
                "items": valid_item,
                "raw_sha256": "0" * 64,
            }
        ),
        encoding="utf-8",
    )

    # 1. Python API with default fail_fast=False MUST still raise ASFICacheError and write nothing
    cfg = ExtractConfig(
        api_key="cache-i2-key",
        delay_seconds=0.0,
        max_retries=1,
        cache_dir=cache_dir,
        use_cache=True,
        fail_fast=False,
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[]))
    ) as client:
        ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
        with pytest.raises(ASFICacheError, match="raw_sha256 mismatch"):
            ext.extract_all(
                raw_dir,
                departamentos=["1", "2"],
                entidades=[100],
                grupos=["CA"],
            )
    assert not (raw_dir / "puntosAtencion_busqueda_completo.csv").exists()
    assert not (raw_dir / "manifest.json").exists()

    # 2. CLI 2-combination run MUST exit non-zero cleanly without traceback and write nothing
    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "extract",
            "--raw-dir",
            str(raw_dir),
            "--cache-dir",
            str(cache_dir),
            "--delay",
            "0",
            "--retries",
            "1",
            "--dept",
            "1",
            "--dept",
            "2",
            "--entidad",
            "100",
            "--grupo",
            "CA",
        ],
    )
    assert res.exit_code != 0
    assert "Error:" in res.output
    assert "Traceback" not in res.output
    assert res.exception is None or isinstance(res.exception, SystemExit)
    assert not (raw_dir / "puntosAtencion_busqueda_completo.csv").exists()
    assert not (raw_dir / "manifest.json").exists()

    # 3. Truncated JSON in combo 1 also aborts 2-combo run fail-closed
    (cache_dir / "paf_1_100_CA.json").write_text("{truncated", encoding="utf-8")
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[]))
    ) as client:
        ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
        with pytest.raises(ASFICacheError, match="Cache integrity check failed"):
            ext.extract_all(
                raw_dir,
                departamentos=["1", "2"],
                entidades=[100],
                grupos=["CA"],
            )
    assert not (raw_dir / "puntosAtencion_busqueda_completo.csv").exists()
    assert not (raw_dir / "manifest.json").exists()

    # 4. Swapped-query cache file (valid raw_sha256 for items, mismatched query metadata)
    (cache_dir / "paf_2_100_CA.json").write_text(
        json.dumps(
            {
                "query": {"cod_departamento": "1", "cod_entidad": 100, "cgrupo": "CA"},
                "items": valid_item,
                "raw_sha256": valid_sha,
            }
        ),
        encoding="utf-8",
    )
    with httpx.Client(
        transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[]))
    ) as client:
        ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
        with pytest.raises(ASFICacheError, match="query mismatch"):
            ext.fetch_combination("2", 100, "CA")

        # Also reject bool cod_entidad (True == 1 in Python)
        (cache_dir / "paf_2_1_CA.json").write_text(
            json.dumps(
                {
                    "query": {"cod_departamento": "2", "cod_entidad": True, "cgrupo": "CA"},
                    "items": valid_item,
                    "raw_sha256": valid_sha,
                }
            ),
            encoding="utf-8",
        )
        with pytest.raises(ASFICacheError, match="query mismatch"):
            ext.fetch_combination("2", 1, "CA")


def test_schema_drift_non_dict_items_and_empty_catalogs_fail_fast(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """PR1-I2-GAP-02: reject non-dict payload items, drifted/empty live catalogs, and empty/malformed local catalogs."""
    # 1. Non-dict elements in payload lists
    with pytest.raises(ASFIRequestError, match="non-object"):
        extract_payload_items(["oops", 123])
    with pytest.raises(ASFIRequestError, match="non-object"):
        extract_payload_items({"content": [None]})
    with pytest.raises(ASFIRequestError, match="non-object"):
        extract_payload_items([{"codigoPAF": 1}, "bad"])

    monkeypatch.setenv("ASFI_API_KEY", "schema-drift-key")
    cfg = ExtractConfig(
        api_key="schema-drift-key",
        delay_seconds=0.0,
        max_retries=1,
        use_cache=False,
    )

    valid_entidades = [
        {
            "codEntidad": 100,
            "codEnvio": "IBDEM",
            "razonSocial": "Banco Demo S.A.",
            "sigla": "BMD",
            "estadoRegistro": "A",
            "tipoEntidad": {
                "codTipo": "T001",
                "nombre": "Bancos Múltiples",
                "estadoRegistro": "A",
                "bvigente": True,
            },
        }
    ]
    valid_tipos = [
        {
            "desGrupo": "Cajero Automático",
            "ccodigo": "S05",
            "tdescripcion": "Cajero Automático",
            "tnombre": "Cajero Automático",
            "cgrupo": "CA",
        }
    ]

    # 2. Live entidadesMercado schema drift & empty catalog abort before writing any files
    for label, ent_payload, match_msg in [
        ("drifted_entidades", [{"idEntidad": 19, "nombre": "Banco Drift"}], "Schema drift"),
        ("empty_entidades", [], "empty catalog"),
        (
            "bad_cod_entidad",
            [{**valid_entidades[0], "codEntidad": "not-an-int"}],
            "Invalid codEntidad",
        ),
    ]:
        out_dir = tmp_path / label
        def _ent_handler(req: httpx.Request, payload: Any = ent_payload) -> httpx.Response:
            if req.url.path.endswith("/entidadesMercado"):
                return httpx.Response(200, json=payload)
            if req.url.path.endswith("/puntosAtencion/tipos"):
                return httpx.Response(200, json=valid_tipos)
            return httpx.Response(200, json=[])

        with httpx.Client(transport=httpx.MockTransport(_ent_handler)) as client:
            ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
            with pytest.raises(ASFIRequestError, match=match_msg):
                ext.extract_all(out_dir, departamentos=["2"])
        assert not (out_dir / "entidades_mercado.csv").exists()
        assert not (out_dir / "puntosAtencion_busqueda_completo.csv").exists()
        assert not (out_dir / "manifest.json").exists()

    # 3. Live puntosAtencion/tipos schema drift & empty catalog abort before writing any files
    for label, tip_payload, match_msg in [
        ("drifted_tipos", [{"codigoGrupo": "CA", "codigo": "C01"}], "Schema drift"),
        ("empty_tipos", [], "empty catalog"),
        ("blank_cgrupo", [{**valid_tipos[0], "cgrupo": "   "}], "Empty cgrupo"),
        ("blank_ccodigo", [{**valid_tipos[0], "ccodigo": ""}], "Empty ccodigo"),
    ]:
        out_dir = tmp_path / label
        def _tip_handler(req: httpx.Request, payload: Any = tip_payload) -> httpx.Response:
            if req.url.path.endswith("/entidadesMercado"):
                return httpx.Response(200, json=valid_entidades)
            if req.url.path.endswith("/puntosAtencion/tipos"):
                return httpx.Response(200, json=payload)
            return httpx.Response(200, json=[])

        with httpx.Client(transport=httpx.MockTransport(_tip_handler)) as client:
            ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
            with pytest.raises(ASFIRequestError, match=match_msg):
                ext.extract_all(out_dir, departamentos=["2"])
        assert not (out_dir / "entidades_mercado.csv").exists()
        assert not (out_dir / "puntosAtencion_tipos.csv").exists()
        assert not (out_dir / "puntosAtencion_busqueda_completo.csv").exists()
        assert not (out_dir / "manifest.json").exists()

    # 4. Valid live catalogs succeed cleanly and write all 3 CSVs + manifest.json
    live_ok_dir = tmp_path / "live_ok"
    def _ok_handler(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("/entidadesMercado"):
            return httpx.Response(200, json=valid_entidades)
        if req.url.path.endswith("/puntosAtencion/tipos"):
            return httpx.Response(200, json=valid_tipos)
        return httpx.Response(200, json=[])

    with httpx.Client(transport=httpx.MockTransport(_ok_handler)) as client:
        ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
        summary = ext.extract_all(live_ok_dir, departamentos=["2"])
    assert summary.total_combinations == 1
    assert (live_ok_dir / "entidades_mercado.csv").is_file()
    assert (live_ok_dir / "puntosAtencion_tipos.csv").is_file()
    assert (live_ok_dir / "manifest.json").is_file()

    # 5. Local empty (header-only) or missing-column catalogs raise ValueError without writing output
    for label, ent_csv_text, tip_csv_text, match_msg in [
        (
            "local_empty_ent",
            "codEntidad,codEnvio,razonSocial,sigla,estadoRegistro,tipoEntidad\n",
            "desGrupo,ccodigo,tdescripcion,tnombre,cgrupo\nCajero,S05,Cajero,Cajero,CA\n",
            "contains no entity records",
        ),
        (
            "local_missing_col_ent",
            "wrong_col\n1\n",
            "desGrupo,ccodigo,tdescripcion,tnombre,cgrupo\nCajero,S05,Cajero,Cajero,CA\n",
            "missing required column 'codEntidad'",
        ),
        (
            "local_empty_tip",
            "codEntidad,codEnvio,razonSocial,sigla,estadoRegistro,tipoEntidad\n100,E,B,B,A,\"{}\"\n",
            "desGrupo,ccodigo,tdescripcion,tnombre,cgrupo\n",
            "contains no PAF type records",
        ),
        (
            "local_missing_col_tip",
            "codEntidad,codEnvio,razonSocial,sigla,estadoRegistro,tipoEntidad\n100,E,B,B,A,\"{}\"\n",
            "wrong_col\n1\n",
            "missing required column 'cgrupo'",
        ),
    ]:
        local_dir = tmp_path / label
        local_dir.mkdir()
        (local_dir / "entidades_mercado.csv").write_text(ent_csv_text, encoding="utf-8")
        (local_dir / "puntosAtencion_tipos.csv").write_text(tip_csv_text, encoding="utf-8")
        with httpx.Client(
            transport=httpx.MockTransport(lambda req: httpx.Response(200, json=[]))
        ) as client:
            ext = ASFIExtractor(cfg, client=client, sleep_fn=lambda _: None)
            with pytest.raises(ValueError, match=match_msg):
                ext.extract_all(local_dir, departamentos=["2"])
        assert not (local_dir / "puntosAtencion_busqueda_completo.csv").exists()
        assert not (local_dir / "manifest.json").exists()


def test_cli_live_extract_rejects_malformed_local_catalogs_cleanly(
    tmp_path: Path,
) -> None:
    """PR1-I2-GAP-03: live `asfidigital extract` exits non-zero cleanly without traceback on malformed local catalogs."""
    runner = CliRunner()

    # 1. Missing codEntidad column in local entidades_mercado.csv
    bad_ent_dir = tmp_path / "cli_bad_ent"
    bad_ent_dir.mkdir()
    (bad_ent_dir / "entidades_mercado.csv").write_text("wrong_col\n1\n", encoding="utf-8")
    (bad_ent_dir / "puntosAtencion_tipos.csv").write_text(
        "desGrupo,ccodigo,tdescripcion,tnombre,cgrupo\nCajero,S05,Cajero,Cajero,CA\n",
        encoding="utf-8",
    )
    res_ent = runner.invoke(
        cli_main,
        [
            "extract",
            "--raw-dir",
            str(bad_ent_dir),
            "--api-key",
            "fake-key",
            "--delay",
            "0",
            "--dept",
            "2",
        ],
    )
    assert res_ent.exit_code != 0
    assert "Error:" in res_ent.output
    assert "Traceback" not in res_ent.output
    assert res_ent.exception is None or isinstance(res_ent.exception, SystemExit)

    # 2. Missing cgrupo column in local puntosAtencion_tipos.csv
    bad_tip_dir = tmp_path / "cli_bad_tip"
    bad_tip_dir.mkdir()
    (bad_tip_dir / "entidades_mercado.csv").write_text(
        "codEntidad,codEnvio,razonSocial,sigla,estadoRegistro,tipoEntidad\n100,E,B,B,A,\"{}\"\n",
        encoding="utf-8",
    )
    (bad_tip_dir / "puntosAtencion_tipos.csv").write_text("wrong_col\n1\n", encoding="utf-8")
    res_tip = runner.invoke(
        cli_main,
        [
            "extract",
            "--raw-dir",
            str(bad_tip_dir),
            "--api-key",
            "fake-key",
            "--delay",
            "0",
            "--dept",
            "2",
        ],
    )
    assert res_tip.exit_code != 0
    assert "Error:" in res_tip.output
    assert "Traceback" not in res_tip.output
    assert res_tip.exception is None or isinstance(res_tip.exception, SystemExit)


def test_cli_dry_run_rejects_short_empty_and_malformed_local_catalogs_cleanly(
    tmp_path: Path,
) -> None:
    """PR1-I3-GAP-01: `asfidigital extract --dry-run` matches live extract 1-for-1 on malformed/empty/short catalogs."""
    runner = CliRunner()
    valid_ent = (
        "codEntidad,codEnvio,razonSocial,sigla,estadoRegistro,tipoEntidad\n"
        '100,E,Banco Test,BT,A,"{}"\n'
    )
    valid_tip = (
        "desGrupo,ccodigo,tdescripcion,tnombre,cgrupo\n"
        "Cajero,C01,Cajero Automático,Cajero,CA\n"
    )

    cases = [
        (
            "short_tipos_row",
            valid_ent,
            "desGrupo,ccodigo,tdescripcion,tnombre,cgrupo\nCajero,C01,Desc\n",
        ),
        ("wrong_col_ent_header_only", "wrong_col\n", valid_tip),
        ("wrong_col_tip_header_only", valid_ent, "wrong_col\n"),
        (
            "empty_ent_header_only",
            "codEntidad,codEnvio,razonSocial,sigla,estadoRegistro,tipoEntidad\n",
            valid_tip,
        ),
        (
            "empty_tip_header_only",
            valid_ent,
            "desGrupo,ccodigo,tdescripcion,tnombre,cgrupo\n",
        ),
        ("zero_byte_ent", "", valid_tip),
        ("zero_byte_tip", valid_ent, ""),
        (
            "whitespace_cgrupo_row",
            valid_ent,
            "desGrupo,ccodigo,tdescripcion,tnombre,cgrupo\nCajero,C01,Desc,Nombre,   \n",
        ),
    ]

    for label, ent_text, tip_text in cases:
        case_dir = tmp_path / label
        case_dir.mkdir()
        (case_dir / "entidades_mercado.csv").write_text(ent_text, encoding="utf-8")
        (case_dir / "puntosAtencion_tipos.csv").write_text(tip_text, encoding="utf-8")

        dry_res = runner.invoke(
            cli_main,
            ["extract", "--dry-run", "--raw-dir", str(case_dir)],
        )
        assert dry_res.exit_code != 0, f"{label} (--dry-run): expected non-zero, got:\n{dry_res.output}"
        assert "Error:" in dry_res.output, f"{label} (--dry-run): missing 'Error:' in:\n{dry_res.output}"
        assert "Traceback" not in dry_res.output, f"{label} (--dry-run): unexpected traceback:\n{dry_res.output}"
        assert dry_res.exception is None or isinstance(dry_res.exception, SystemExit)

        live_res = runner.invoke(
            cli_main,
            [
                "extract",
                "--raw-dir",
                str(case_dir),
                "--api-key",
                "fake-key",
                "--delay",
                "0",
                "--dept",
                "2",
            ],
        )
        assert live_res.exit_code != 0, f"{label} (live): expected non-zero, got:\n{live_res.output}"
        assert "Error:" in live_res.output, f"{label} (live): missing 'Error:' in:\n{live_res.output}"
        assert "Traceback" not in live_res.output, f"{label} (live): unexpected traceback:\n{live_res.output}"
        assert live_res.exception is None or isinstance(live_res.exception, SystemExit)


