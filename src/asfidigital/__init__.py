"""ASFI Digital Bolivia data extraction, auditable reconciliation, and ODKN pipeline."""

__version__ = "0.1.0"

from asfidigital.extract import (
    ASFIAuthError,
    ASFICacheError,
    ASFIExtractor,
    ASFIRequestError,
    DEPARTAMENTOS,
    ExtractConfig,
    ExtractSummary,
    build_raw_manifest,
    build_slug_paf,
    count_csv_rows,
    enrich_paf_record,
    parse_strong_html_sections,
    sha256_file,
    verify_raw_manifest,
    write_raw_manifest,
)

from asfidigital.transform import (
    BOLIVIA_BBOX,
    ENTIDADES_SCHEMA,
    PUNTOS_SCHEMA,
    TIPOS_SCHEMA,
    TransformResult,
    deduplicate_paf_rows,
    is_within_bolivia,
    parse_tipo_entidad,
    reconcile_coordinates,
    run_transform,
)

from asfidigital.odkn_builder import (
    DEFAULT_GENERATED_AT,
    DEPARTAMENTOS_CATALOG,
    OdknBuildResult,
    build_odkn_bundle,
)

__all__ = [
    "__version__",
    "ASFIAuthError",
    "ASFICacheError",
    "ASFIExtractor",
    "ASFIRequestError",
    "BOLIVIA_BBOX",
    "DEFAULT_GENERATED_AT",
    "DEPARTAMENTOS",
    "DEPARTAMENTOS_CATALOG",
    "ENTIDADES_SCHEMA",
    "ExtractConfig",
    "ExtractSummary",
    "OdknBuildResult",
    "PUNTOS_SCHEMA",
    "TIPOS_SCHEMA",
    "TransformResult",
    "build_odkn_bundle",
    "build_raw_manifest",
    "build_slug_paf",
    "count_csv_rows",
    "deduplicate_paf_rows",
    "enrich_paf_record",
    "is_within_bolivia",
    "parse_strong_html_sections",
    "parse_tipo_entidad",
    "reconcile_coordinates",
    "run_transform",
    "sha256_file",
    "verify_raw_manifest",
    "write_raw_manifest",
]
