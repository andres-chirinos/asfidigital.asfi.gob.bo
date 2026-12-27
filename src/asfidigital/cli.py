"""Command-line interface for the ASFI Digital Bolivia data pipeline."""

from __future__ import annotations

import csv
import json
import os
from pathlib import Path

import click

from asfidigital import __version__
from asfidigital.extract import (
    ASFI_BASE_URL,
    ASFIAuthError,
    ASFIExtractor,
    ASFIRequestError,
    DEFAULT_DELAY_SECONDS,
    DEFAULT_MAX_RETRIES,
    DEFAULT_TIMEOUT_SECONDS,
    DEPARTAMENTOS,
    ExtractConfig,
    verify_raw_manifest,
    write_raw_manifest,
)
from asfidigital.odkn_builder import DEFAULT_GENERATED_AT, build_odkn_bundle
from asfidigital.transform import run_transform


@click.group(context_settings={"help_option_names": ["-h", "--help"]})
@click.version_option(version=__version__, prog_name="asfidigital")
def main() -> None:
    """ASFI Digital Bolivia reproducible extraction and data pipeline CLI."""


@main.command("extract")
@click.option(
    "--raw-dir",
    "--output-dir",
    "raw_dir",
    type=click.Path(path_type=Path),
    default=Path("data/raw"),
    show_default=True,
    help="Target directory for raw CSV snapshots and manifest.json.",
)
@click.option(
    "--output",
    type=click.Path(path_type=Path),
    default=None,
    help="Output CSV path (defaults to <raw-dir>/puntosAtencion_busqueda_completo.csv).",
)
@click.option(
    "--base-url",
    type=str,
    default=None,
    help=(
        "Base URL for the ASFI API (defaults to ASFI_BASE_URL / ASFI_API_BASE_URL "
        f"environment variable or {ASFI_BASE_URL})."
    ),
)
@click.option(
    "--cache-dir",
    type=click.Path(path_type=Path),
    default=None,
    help="Directory for raw JSON response snapshots (defaults to <raw-dir>/.cache).",
)
@click.option(
    "--api-key",
    type=str,
    default=None,
    envvar="ASFI_API_KEY",
    help="ASFI API key (reads ASFI_API_KEY environment variable by default).",
)
@click.option(
    "--delay",
    type=float,
    default=DEFAULT_DELAY_SECONDS,
    show_default=True,
    help="Polite delay in seconds between sequential HTTP requests.",
)
@click.option(
    "--timeout",
    type=float,
    default=DEFAULT_TIMEOUT_SECONDS,
    show_default=True,
    help="Per-request HTTP timeout in seconds.",
)
@click.option(
    "--max-retries",
    "--retries",
    "max_retries",
    type=int,
    default=DEFAULT_MAX_RETRIES,
    show_default=True,
    help="Maximum retries on transient HTTP 429/5xx or transport errors.",
)
@click.option(
    "--no-cache",
    is_flag=True,
    default=False,
    help="Disable reading from the raw JSON response cache.",
)
@click.option(
    "--dept",
    "departamentos",
    multiple=True,
    help="Filter to specific ASFI department codes (repeatable, e.g. --dept 1 --dept 2).",
)
@click.option(
    "--entidad",
    "entidades",
    multiple=True,
    type=int,
    help="Filter to specific entity codes (repeatable).",
)
@click.option(
    "--grupo",
    "grupos",
    multiple=True,
    help="Filter to specific PAF group codes (repeatable, e.g. --grupo CA).",
)
@click.option(
    "--dry-run",
    is_flag=True,
    default=False,
    help="Print planned combination count and configuration without issuing HTTP requests.",
)
def extract_cmd(
    raw_dir: Path,
    output: Path | None,
    base_url: str | None,
    cache_dir: Path | None,
    api_key: str | None,
    delay: float,
    timeout: float,
    max_retries: int,
    no_cache: bool,
    departamentos: tuple[str, ...],
    entidades: tuple[int, ...],
    grupos: tuple[str, ...],
    dry_run: bool,
) -> None:
    """Fetch PAF records politely (concurrency=1) from the ASFI API."""
    resolved_cache = cache_dir if cache_dir is not None else raw_dir / ".cache"
    raw_key = api_key if api_key is not None else os.environ.get("ASFI_API_KEY")
    cleaned_key = raw_key.strip() if isinstance(raw_key, str) else ""
    api_key_configured = bool(cleaned_key)
    resolved_base_url = (
        base_url
        if base_url is not None
        else (
            os.environ.get("ASFI_BASE_URL")
            or os.environ.get("ASFI_API_BASE_URL")
            or ASFI_BASE_URL
        )
    )

    try:
        config = ExtractConfig(
            api_key=cleaned_key or None,
            base_url=resolved_base_url,
            delay_seconds=delay,
            timeout_seconds=timeout,
            max_retries=max_retries,
            concurrency=1,
            cache_dir=resolved_cache,
            use_cache=not no_cache,
        )
    except ValueError as exc:
        raise click.ClickException(str(exc)) from exc

    if departamentos:
        cleaned_depts = [str(d).strip() for d in departamentos]
        if any(not d for d in cleaned_depts):
            raise click.ClickException(
                "Departamento filter values must be non-empty strings."
            )
        dept_codes = list(dict.fromkeys(cleaned_depts))
    else:
        dept_codes = list(DEPARTAMENTOS.keys())
    entidad_ids: list[int] | None = (
        sorted({int(e) for e in entidades}) if entidades else None
    )
    if grupos:
        cleaned_grupos = [str(g).strip() for g in grupos]
        if any(not g for g in cleaned_grupos):
            raise click.ClickException(
                "Grupo filter values must be non-empty strings."
            )
        grupo_codes: list[str] | None = sorted(set(cleaned_grupos))
    else:
        grupo_codes = None

    if dry_run:
        if entidad_ids is None:
            entidades_csv = raw_dir / "entidades_mercado.csv"
            if entidades_csv.is_file():
                try:
                    with entidades_csv.open("r", encoding="utf-8", newline="") as fh:
                        entidad_ids = sorted(
                            {int(row["codEntidad"]) for row in csv.DictReader(fh)}
                        )
                except (OSError, UnicodeDecodeError, csv.Error, KeyError, ValueError) as exc:
                    raise click.ClickException(
                        f"Failed to read {entidades_csv}: {exc}"
                    ) from exc

        if grupo_codes is None:
            tipos_csv = raw_dir / "puntosAtencion_tipos.csv"
            if tipos_csv.is_file():
                try:
                    with tipos_csv.open("r", encoding="utf-8", newline="") as fh:
                        grupo_codes = sorted(
                            {row["cgrupo"].strip() for row in csv.DictReader(fh)}
                        )
                except (OSError, UnicodeDecodeError, csv.Error, KeyError) as exc:
                    raise click.ClickException(
                        f"Failed to read {tipos_csv}: {exc}"
                    ) from exc

        dept_count = len(dept_codes)
        entidades_count = len(entidad_ids) if entidad_ids is not None else None
        grupos_count = len(grupo_codes) if grupo_codes is not None else None
        total_combinations = (
            dept_count * entidades_count * grupos_count
            if entidades_count is not None and grupos_count is not None
            else None
        )

        click.echo(
            json.dumps(
                {
                    "dry_run": True,
                    "base_url": config.base_url,
                    "raw_dir": raw_dir.as_posix(),
                    "output": (
                        output or (raw_dir / "puntosAtencion_busqueda_completo.csv")
                    ).as_posix(),
                    "cache_dir": resolved_cache.as_posix(),
                    "use_cache": not no_cache,
                    "concurrency": config.concurrency,
                    "delay_seconds": config.delay_seconds,
                    "timeout_seconds": config.timeout_seconds,
                    "max_retries": config.max_retries,
                    "departamentos_count": dept_count,
                    "entidades_count": entidades_count,
                    "grupos_count": grupos_count,
                    "total_combinations": total_combinations,
                    "api_key_configured": api_key_configured,
                },
                indent=2,
                allow_nan=False,
            )
        )
        return

    if not api_key_configured:
        raise click.ClickException(
            "Missing ASFI_API_KEY environment variable (or --api-key option)."
        )

    try:
        with ASFIExtractor(config) as extractor:
            summary = extractor.extract_all(
                raw_dir,
                output_csv=output,
                departamentos=dept_codes,
                entidades=entidad_ids,
                grupos=grupo_codes,
            )
    except (
        ValueError,
        FileNotFoundError,
        KeyError,
        OSError,
        csv.Error,
        ASFIAuthError,
        ASFIRequestError,
    ) as exc:
        raise click.ClickException(str(exc)) from exc

    click.echo(
        f"Extracted {summary.rows_written} rows from "
        f"{summary.successful_combinations}/{summary.total_combinations} combinations "
        f"(http={summary.http_requests}, cache_hits={summary.cache_hits}, "
        f"mismatches_filtered={summary.mismatched_items_filtered}, "
        f"duplicates_skipped={summary.duplicate_pafs_skipped}) -> {summary.output_csv}"
    )


@main.command("verify-raw")
@click.option(
    "--raw-dir",
    type=click.Path(path_type=Path),
    default=Path("data/raw"),
    show_default=True,
    help="Directory containing raw ASFI CSV snapshots.",
)
@click.option(
    "--manifest",
    type=click.Path(path_type=Path),
    default=None,
    help="Path to raw manifest JSON (defaults to <raw-dir>/manifest.json).",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    default=False,
    help="Emit machine-readable verification result.",
)
def verify_raw_cmd(raw_dir: Path, manifest: Path | None, as_json: bool) -> None:
    """Verify SHA-256 checksums, sizes, and row counts against data/raw/manifest.json."""
    errors = verify_raw_manifest(raw_dir, manifest_path=manifest)
    ok = len(errors) == 0

    if as_json:
        click.echo(
            json.dumps(
                {"ok": ok, "errors": errors},
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )
        )
    elif ok:
        click.echo(f"OK: all raw snapshots in {raw_dir} match manifest.")
    else:
        for err in errors:
            click.echo(f"ERROR: {err}", err=True)

    if not ok:
        raise SystemExit(1)


@main.command("manifest-raw")
@click.option(
    "--raw-dir",
    type=click.Path(path_type=Path),
    default=Path("data/raw"),
    show_default=True,
    help="Directory containing raw ASFI CSV snapshots.",
)
@click.option(
    "--manifest",
    type=click.Path(path_type=Path),
    default=None,
    help="Output manifest path (defaults to <raw-dir>/manifest.json).",
)
def manifest_raw_cmd(raw_dir: Path, manifest: Path | None) -> None:
    """Generate or refresh data/raw/manifest.json for the 3 raw CSV snapshots."""
    try:
        written = write_raw_manifest(raw_dir, manifest_path=manifest)
    except (FileNotFoundError, ValueError, OSError, csv.Error) as exc:
        raise click.ClickException(str(exc)) from exc
    click.echo(f"Wrote raw manifest to {written}")


@main.command("transform")
@click.option(
    "--raw-dir",
    type=click.Path(path_type=Path),
    default=Path("data/raw"),
    show_default=True,
    help="Directory containing raw ASFI CSV snapshots and manifest.json.",
)
@click.option(
    "--processed-dir",
    type=click.Path(path_type=Path),
    default=Path("data/processed"),
    show_default=True,
    help="Output directory for reconciled CSV, Parquet, GeoJSON, and report.",
)
@click.option(
    "--verify-raw/--no-verify-raw",
    default=True,
    show_default=True,
    help="Verify data/raw/manifest.json SHA-256 checksums before transforming.",
)
def transform_cmd(raw_dir: Path, processed_dir: Path, verify_raw: bool) -> None:
    """Reconcile data/raw/ into clean CSV, Parquet, compact GeoJSON, and audit report."""
    try:
        result = run_transform(
            raw_dir=raw_dir,
            processed_dir=processed_dir,
            verify_raw=verify_raw,
        )
    except (ValueError, FileNotFoundError, RuntimeError, KeyError, OSError, csv.Error) as exc:
        raise click.ClickException(str(exc)) from exc

    dedup = result.report["deduplication"]
    coords = result.report["coordinates"]
    click.echo(
        f"Reconciled {dedup['raw_rows']} -> {dedup['kept_rows']} PAFs "
        f"(dropped={dedup['dropped_rows']}, repaired={coords['repaired_rows']}, "
        f"quarantined={coords['quarantined_rows']}, mappable={coords['mappable_bolivia_rows']}) "
        f"-> {result.processed_dir} (report: {result.report_path})"
    )


@main.command("build-odkn")
@click.option(
    "--processed-dir",
    type=click.Path(path_type=Path),
    default=Path("data/processed"),
    show_default=True,
    help="Directory containing reconciled processed datasets and reconciliation_report.json.",
)
@click.option(
    "--raw-manifest",
    type=click.Path(path_type=Path),
    default=Path("data/raw/manifest.json"),
    show_default=True,
    help="Path to data/raw/manifest.json for provenance metadata.",
)
@click.option(
    "--output",
    "output_dir",
    type=click.Path(path_type=Path),
    default=Path("knowledge"),
    show_default=True,
    help="Output directory for the ODKN v0.4 / OKF v0.3 knowledge bundle.",
)
@click.option(
    "--generated-at",
    type=str,
    default=DEFAULT_GENERATED_AT,
    show_default=True,
    help="Fixed UTC RFC 3339 timestamp for deterministic bundle generation.",
)
@click.option(
    "--profile/--skip-profile",
    "run_profile",
    default=True,
    show_default=True,
    help="Run odkn profile to generate .odkn/drift/ sidecars.",
)
@click.option(
    "--schema-index/--skip-schema-index",
    "run_schema_index",
    default=True,
    show_default=True,
    help="Run odkn schema-index to sync variables/index.md.",
)
@click.option(
    "--json",
    "as_json",
    is_flag=True,
    default=False,
    help="Emit machine-readable build summary JSON.",
)
def build_odkn_cmd(
    processed_dir: Path,
    raw_manifest: Path,
    output_dir: Path,
    generated_at: str,
    run_profile: bool,
    run_schema_index: bool,
    as_json: bool,
) -> None:
    """Build the deterministic ODKN v0.4 / OKF v0.3 knowledge package."""
    try:
        result = build_odkn_bundle(
            processed_dir=processed_dir,
            raw_manifest=raw_manifest,
            output_dir=output_dir,
            generated_at=generated_at,
            run_schema_index=run_schema_index,
            run_profile=run_profile,
        )
    except (
        ValueError,
        FileNotFoundError,
        RuntimeError,
        KeyError,
        OSError,
        csv.Error,
    ) as exc:
        raise click.ClickException(str(exc)) from exc

    if as_json:
        click.echo(
            json.dumps(
                {
                    "output_dir": result.output_dir.as_posix(),
                    "generated_at": result.generated_at,
                    "concepts_written": result.concepts_written,
                    "files_written": result.files_written,
                    "total_bytes": result.total_bytes,
                    "schema_index_result": result.schema_index_result,
                    "profile_result": result.profile_result,
                },
                indent=2,
                ensure_ascii=False,
                allow_nan=False,
            )
        )
        return

    click.echo(
        f"Built ODKN v0.4 / OKF v0.3 bundle -> {result.output_dir} "
        f"(concepts={result.concepts_written}, files={result.files_written}, "
        f"bytes={result.total_bytes}, generated_at={result.generated_at})"
    )


