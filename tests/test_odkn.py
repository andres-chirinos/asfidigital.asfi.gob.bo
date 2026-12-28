"""Comprehensive offline validation, MCP, determinism, and DuckDB tests for the ODKN v0.4 bundle."""

from __future__ import annotations

import csv
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import duckdb
import pytest
import yaml
from click.testing import CliRunner

from asfidigital.cli import main as cli_main
from asfidigital.extract import (
    ENTIDADES_MERCADO_PATH,
    ENTIDADES_RAW_FIELDNAMES,
    PAF_BUSQUEDA_PATH,
    PAF_TIPOS_PATH,
    TIPOS_RAW_FIELDNAMES,
    sha256_file,
)
from asfidigital.odkn_builder import (
    DEFAULT_GENERATED_AT,
    _validate_output_dir,
    build_odkn_bundle,
)
from asfidigital.transform import EXPECTED_TIPO_ENTIDAD_KEYS

REPO_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_DIR = REPO_ROOT / "knowledge"
PROCESSED_DIR = REPO_ROOT / "data" / "processed"
OKF_VALIDATE_SCRIPT = Path(__file__).resolve().parent / "_okf_validate.py"

CONCEPT_ID_RE = re.compile(r"^[a-z0-9][a-z0-9/_-]*$")
VERIFIED_WIKIDATA_QIDS = {
    "1": ("01", "Chuquisaca", "Q235110"),
    "2": ("02", "La Paz", "Q272784"),
    "3": ("03", "Cochabamba", "Q233917"),
    "4": ("04", "Oruro", "Q1061368"),
    "5": ("05", "Potosí", "Q238079"),
    "6": ("06", "Tarija", "Q233933"),
    "7": ("07", "Santa Cruz", "Q235106"),
    "8": ("08", "Beni", "Q233169"),
    "9": ("09", "Pando", "Q235362"),
}


def _odkn_cmd(*args: str) -> subprocess.CompletedProcess[str]:
    """Run the installed odkn CLI from the active Python environment."""
    odkn_bin = Path(sys.executable).parent / "odkn"
    cmd = [str(odkn_bin), *args] if odkn_bin.is_file() else [sys.executable, "-m", "odkn", *args]
    return subprocess.run(cmd, cwd=REPO_ROOT, text=True, capture_output=True, check=False)


def _parse_frontmatter(md_path: Path) -> tuple[dict | None, str]:
    text = md_path.read_text(encoding="utf-8")
    if not text.startswith("---\n"):
        return None, text
    parts = text.split("\n---\n", 1)
    assert len(parts) == 2, f"Unclosed YAML frontmatter in {md_path}"
    fm = yaml.safe_load(parts[0][4:])
    return fm, parts[1]


def _extract_computation_sql(md_path: Path) -> str:
    """Extract the single SQL block under `# Computation` from an Attested Computation concept."""
    _, body = _parse_frontmatter(md_path)
    match = re.search(r"^#\s+Computation\s*$", body, flags=re.MULTILINE)
    assert match is not None, f"Missing `# Computation` heading in {md_path}"
    section = body[match.end() :]
    next_h1 = re.search(r"^#\s+\S", section, flags=re.MULTILINE)
    if next_h1:
        section = section[: next_h1.start()]
    blocks = re.findall(r"```sql\n(.*?)\n```", section, flags=re.DOTALL)
    assert len(blocks) == 1, f"Expected exactly 1 SQL fence under # Computation in {md_path}, got {len(blocks)}"
    return blocks[0]


def _run_duckdb_in_dir(workdir: Path, sql: str, params: dict) -> list[dict]:
    """Execute a DuckDB SQL query with cwd set to workdir (bundle root)."""
    prev = Path.cwd()
    os.chdir(workdir)
    try:
        con = duckdb.connect(":memory:")
        try:
            rel = con.execute(sql, params)
            cols = [desc[0] for desc in rel.description]
            return [dict(zip(cols, row)) for row in rel.fetchall()]
        finally:
            con.close()
    finally:
        os.chdir(prev)


# ---------------------------------------------------------------------------
# Gate 1: Strict OKF v0.3 Validation (verbatim upstream validate.py)
# ---------------------------------------------------------------------------

def test_gate1_okf_strict_validation_zero_errors_zero_warnings() -> None:
    assert OKF_VALIDATE_SCRIPT.is_file(), "Vendored upstream OKF validate.py is missing"
    proc = subprocess.run(
        [sys.executable, str(OKF_VALIDATE_SCRIPT), "--strict", "--json", str(KNOWLEDGE_DIR)],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, f"OKF validate.py --strict failed:\n{proc.stdout}\n{proc.stderr}"
    payload = json.loads(proc.stdout)
    assert payload["okf_version"] == "0.3"
    assert payload["errors"] == 0, f"OKF errors: {payload['findings']}"
    assert payload["warnings"] == 0, f"OKF warnings: {payload['findings']}"
    assert payload["files_checked"] == 35


# ---------------------------------------------------------------------------
# Gate 2: Strict ODKN v0.4 + Crosswalk Validation
# ---------------------------------------------------------------------------

def test_gate2_odkn_validate_crosswalk_strict_zero_findings() -> None:
    proc = _odkn_cmd("validate", "--check-crosswalk", "--strict", "--json", str(KNOWLEDGE_DIR))
    assert proc.returncode == 0, f"odkn validate failed:\n{proc.stdout}\n{proc.stderr}"
    findings = json.loads(proc.stdout)
    assert findings == [], f"Expected [] findings, got: {findings}"


# ---------------------------------------------------------------------------
# Gate 3: Schema Index Sync Check & Zero Duplicate Rows
# ---------------------------------------------------------------------------

def test_gate3_odkn_schema_index_check_unchanged_and_zero_duplicates() -> None:
    proc = _odkn_cmd("schema-index", "--check", str(KNOWLEDGE_DIR))
    assert proc.returncode == 0, f"odkn schema-index --check failed:\n{proc.stdout}\n{proc.stderr}"
    assert "unchanged" in proc.stdout.lower()

    var_index = (KNOWLEDGE_DIR / "variables" / "index.md").read_text(encoding="utf-8")
    assert "## Schema Index" in var_index
    rows: list[tuple[str, str]] = []
    linked_vars: set[str] = set()
    for line in var_index.splitlines():
        if line.startswith("| `"):
            cells = [c.strip() for c in line.strip("|").split("|")]
            resource = cells[0].strip("`")
            column = cells[1].strip("`")
            rows.append((resource, column))
            if cells[3].startswith("["):
                linked_vars.add(cells[3])

    assert len(rows) == len(set(rows)), "Duplicate (Resource, Column) rows detected in variables/index.md"
    assert not any(r == "classification" for r, _ in rows), "Phantom shared 'classification' resource found"
    assert len(linked_vars) == 10, f"Expected all 10 curated Variable concepts linked, got {len(linked_vars)}"


# ---------------------------------------------------------------------------
# Gates 4 & 5: Pack (.tar.gz) & Verify (--all --min-trust discovery)
# ---------------------------------------------------------------------------

def test_gates4_5_odkn_pack_and_verify_all_concepts_ok(tmp_path: Path) -> None:
    archive = tmp_path / "asfidigital-odkn.tar.gz"
    pack_proc = _odkn_cmd("pack", str(KNOWLEDGE_DIR), "-o", str(archive))
    assert pack_proc.returncode == 0, f"odkn pack failed:\n{pack_proc.stdout}\n{pack_proc.stderr}"
    assert archive.is_file()
    assert archive.stat().st_size < 50 * 1024 * 1024

    verify_proc = _odkn_cmd(
        "verify",
        "--all",
        "--min-trust",
        "discovery",
        "--no-default-trust-config",
        str(archive),
    )
    assert verify_proc.returncode == 0, f"odkn verify failed:\n{verify_proc.stdout}\n{verify_proc.stderr}"
    results = json.loads(verify_proc.stdout)
    assert len(results) == 26
    for entry in results:
        assert entry["ok"] is True, f"Concept failed verification: {entry}"
        assert entry["effective_tlp"] == "TLP:CLEAR"
        assert entry["restricted"] is False


# ---------------------------------------------------------------------------
# Gate 6: MCP Server JSON-RPC 2.0 6-Tool Smoke Test
# ---------------------------------------------------------------------------

def test_gate6_odkn_mcp_serve_all_six_tools() -> None:
    odkn_bin = Path(sys.executable).parent / "odkn"
    cmd = (
        [str(odkn_bin), "mcp", "serve", "--bundle", str(KNOWLEDGE_DIR), "--min-trust", "discovery", "--no-default-trust-config"]
        if odkn_bin.is_file()
        else [sys.executable, "-m", "odkn", "mcp", "serve", "--bundle", str(KNOWLEDGE_DIR), "--min-trust", "discovery", "--no-default-trust-config"]
    )
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "list_concepts", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 4, "method": "tools/call", "params": {"name": "get_concept", "arguments": {"concept_id": "datasets/puntos_atencion"}}},
        {"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {"name": "get_trust_report", "arguments": {"concept_id": "datasets/puntos_atencion"}}},
        {"jsonrpc": "2.0", "id": 6, "method": "tools/call", "params": {"name": "get_access_descriptor", "arguments": {"concept_id": "services/asfidigital_api"}}},
        {"jsonrpc": "2.0", "id": 7, "method": "tools/call", "params": {"name": "get_governance_hint", "arguments": {"concept_id": "datasets/puntos_atencion"}}},
        {"jsonrpc": "2.0", "id": 8, "method": "tools/call", "params": {"name": "get_schema_markdown", "arguments": {"concept_id": "datasets/puntos_atencion"}}},
    ]
    proc = subprocess.run(
        cmd,
        cwd=REPO_ROOT,
        input="\n".join(json.dumps(r) for r in requests) + "\n",
        text=True,
        capture_output=True,
        check=False,
    )
    assert proc.returncode == 0, f"odkn mcp serve failed:\n{proc.stderr}"
    responses = [json.loads(line) for line in proc.stdout.strip().splitlines()]
    assert len(responses) == len(requests)
    for resp in responses:
        assert "error" not in resp, f"Unexpected MCP JSON-RPC error: {resp}"

    init_res = responses[0]["result"]
    assert init_res["capabilities"]["experimental"]["odkn"]["bundle_tlp_ceiling"] == "TLP:CLEAR"
    assert init_res["capabilities"]["experimental"]["odkn"]["restricted"] is False

    tool_names = [t["name"] for t in responses[1]["result"]["tools"]]
    assert tool_names == [
        "list_concepts",
        "get_concept",
        "get_trust_report",
        "get_access_descriptor",
        "get_governance_hint",
        "get_schema_markdown",
    ]

    concepts = responses[2]["result"]["concepts"]
    assert len(concepts) == 26
    assert "crosswalks/departamentos_asfi_to_ine_dpa" in concepts
    assert "services/asfidigital_api" in concepts

    assert responses[3]["result"]["tlp"] == "TLP:CLEAR"
    assert responses[3]["result"]["allow_external_llm_context"] is True
    assert responses[4]["result"]["drift_status"] == "ok"
    assert responses[5]["result"]["descriptor"]["resources"][0]["access_kind"] == "data-service"
    assert responses[5]["result"]["descriptor"]["resources"][0]["read_only"] is True
    assert responses[6]["result"]["hint"]["authoritative"] is False
    assert responses[6]["result"]["hint"]["access_tier_hint"] == "L0"
    assert "## Schema Index" in responses[7]["result"]["markdown"]
    assert "cod_departamento" in responses[7]["result"]["markdown"]


# ---------------------------------------------------------------------------
# Hygiene, Trust Boundaries, Plane 0/1/2 Invariants & Wikidata QIDs
# ---------------------------------------------------------------------------

def test_bundle_hygiene_caps_and_control_plane_invariants() -> None:
    all_files = [p for p in KNOWLEDGE_DIR.rglob("*") if p.is_file()]
    total_bytes = sum(p.stat().st_size for p in all_files)

    assert len(all_files) < 2000
    assert total_bytes < 50 * 1024 * 1024
    assert not list(KNOWLEDGE_DIR.rglob("README.md")), "README.md must not exist inside knowledge/"

    for fpath in all_files:
        raw = fpath.read_bytes()
        assert not raw.startswith(b"\xef\xbb\xbf"), f"UTF-8 BOM detected in {fpath}"
        assert b"\r" not in raw, f"CR byte detected in {fpath}"
        if fpath.suffix == ".md":
            text = raw.decode("utf-8")
            assert "<!--" not in text, f"HTML comment detected in {fpath}"

    # Control plane: log.md and all 7 subdir index.md files must NOT have frontmatter
    assert _parse_frontmatter(KNOWLEDGE_DIR / "log.md")[0] is None
    for subdir in ("datasets", "services", "classifications", "crosswalks", "variables", "rules", "computations"):
        assert _parse_frontmatter(KNOWLEDGE_DIR / subdir / "index.md")[0] is None

    # Root index.md invariants
    root_fm, _ = _parse_frontmatter(KNOWLEDGE_DIR / "index.md")
    assert root_fm is not None
    assert root_fm["okf_version"] == "0.3"
    assert root_fm["license"] == "CC-BY-4.0"
    assert root_fm["x-odkn"]["tlp_ceiling"] == "TLP:CLEAR"
    assert root_fm["x-odkn"]["prefixes"]["ine-dpa"] == "https://datos.bo/bundles/ine-dpa/"

    # Concept invariants: draft, TLP:CLEAR, no verified[], lowercase concept_ids, no lineage on Variable/Rule
    concept_files = [
        p
        for p in KNOWLEDGE_DIR.rglob("*.md")
        if p.name not in ("index.md", "log.md")
    ]
    assert len(concept_files) == 26
    for cpath in concept_files:
        cid = cpath.relative_to(KNOWLEDGE_DIR).with_suffix("").as_posix()
        assert CONCEPT_ID_RE.match(cid), f"Non-canonical concept_id: {cid}"
        fm, _ = _parse_frontmatter(cpath)
        assert fm is not None
        assert fm["status"] == "draft"
        assert "verified" not in fm, f"Fabricated verified[] found in {cpath}"
        assert "TLP:CLEAR" in fm["tags"]
        assert fm["generated"]["by"] == "asfidigital-odkn/0.1.0"
        xodkn = fm.get("x-odkn", {})
        if fm["type"] in ("Variable", "Rule"):
            assert "lineage" not in xodkn, f"Unexpected lineage on {fm['type']} in {cpath}"
            assert "contracts" not in xodkn, f"Unexpected contracts on {fm['type']} in {cpath}"
        for contract in xodkn.get("contracts", []):
            assert not contract["standard"].startswith("datapackage/"), "datapackage/2.0 must live in metadata[]"

    # Vendored CSVs must match data/processed/ byte-for-byte
    for ds_name in ("puntos_atencion", "entidades_mercado", "tipos_punto_atencion"):
        assert sha256_file(KNOWLEDGE_DIR / "datasets" / f"{ds_name}.csv") == sha256_file(
            PROCESSED_DIR / f"{ds_name}.csv"
        )


def test_plane2_sidecars_drift_and_manifest_integrity() -> None:
    manifest = json.loads((KNOWLEDGE_DIR / ".odkn" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["schema_version"] == "0.3"
    assert len(manifest["concepts"]) == 26

    access_files = list((KNOWLEDGE_DIR / ".odkn" / "access").rglob("*.access.json"))
    policy_files = list((KNOWLEDGE_DIR / ".odkn" / "policy").rglob("*.policy.json"))
    assert len(access_files) == 9
    assert len(policy_files) == 9

    for apath in access_files:
        data = json.loads(apath.read_text(encoding="utf-8"))
        assert data["schema_version"] == "0.4"
        for res in data["resources"]:
            for ref_key in ("distribution_ref", "contract_ref"):
                if ref_key in res:
                    assert not res[ref_key].startswith("/"), f"Leading slash in {apath}: {res[ref_key]}"
            assert res.get("max_bytes_hint", 0) >= 1
            if res["access_kind"] == "data-service":
                assert res["read_only"] is True
                assert res["conforms_to"] == "openapi:3.1"
                assert res["endpoint_uri"] == "https://asfidigitalapi.asfi.gob.bo/api"

    for ppath in policy_files:
        data = json.loads(ppath.read_text(encoding="utf-8"))
        assert data["schema_version"] == "0.3"
        assert data["authoritative"] is False
        assert data["access_tier_hint"] == "L0"
        assert data["client_guardrails"] == {
            "allow_external_llm_context": True,
            "has_personal_data": False,
        }

    # Verify manifest sidecar hashes match disk
    for entry in manifest["concepts"]:
        for key in ("access", "policy"):
            ptr = entry.get(key)
            if ptr is not None:
                disk_file = KNOWLEDGE_DIR / ptr["path"]
                assert disk_file.is_file()
                assert sha256_file(disk_file) == ptr["sha256"]

    # Drift checks: observed_temporal on puntos_atencion + crosswalk-integrity pass
    paf_drift = json.loads((KNOWLEDGE_DIR / ".odkn" / "drift" / "datasets" / "puntos_atencion.json").read_text(encoding="utf-8"))
    assert paf_drift["status"] == "ok"
    obs = paf_drift["distributions"][0]["observed_profile"]
    assert obs["row_count"] == 11814
    assert obs["observed_temporal"] == {
        "start": "2011-10-13T16:01:00Z",
        "end": "2026-04-02T22:34:38Z",
    }

    cw_drift = json.loads((KNOWLEDGE_DIR / ".odkn" / "drift" / "crosswalks" / "departamentos_asfi_to_ine_dpa.json").read_text(encoding="utf-8"))
    assert cw_drift["status"] == "ok"
    checks = cw_drift["distributions"][0]["observed_profile"]["checks"]
    assert any(c["rule_id"] == "crosswalk-integrity" and c["status"] == "pass" and c["affected_count"] == 0 for c in checks)


def test_wikidata_qids_classifications_and_crosswalk_integrity() -> None:
    with (KNOWLEDGE_DIR / "classifications" / "departamentos_asfi.csv").open("r", encoding="utf-8", newline="") as fh:
        depto_rows = list(csv.DictReader(fh))
    assert len(depto_rows) == 9
    seen_qids: set[str] = set()
    for row in depto_rows:
        expected_ine, expected_label, expected_qid = VERIFIED_WIKIDATA_QIDS[row["code"]]
        assert row["ine_code"] == expected_ine
        assert row["label"] == expected_label
        assert row["wikidata_qid"] == expected_qid
        assert row["wikidata_uri"] == f"http://www.wikidata.org/entity/{expected_qid}"
        seen_qids.add(row["wikidata_qid"])
    assert len(seen_qids) == 9, "All 9 department Wikidata QIDs must be distinct"

    with (KNOWLEDGE_DIR / "crosswalks" / "departamentos_asfi_to_ine_dpa.csv").open("r", encoding="utf-8", newline="") as fh:
        cw_rows = list(csv.DictReader(fh))
    assert len(cw_rows) == 9
    for row in cw_rows:
        expected_ine, _, _ = VERIFIED_WIKIDATA_QIDS[row["source_code"]]
        assert row["target_code"] == expected_ine
        assert row["valid_from"] == "2011-10-13"
        assert row["valid_to"] == ""
        assert row["cardinality"] == "1:1"
        assert row["rule_ref"] == "/rules/correspondencia_departamentos_asfi_ine_dpa.md"
        assert (KNOWLEDGE_DIR / row["rule_ref"].lstrip("/")).is_file()

    # Dynamic classifications match processed data cardinalities
    with (KNOWLEDGE_DIR / "classifications" / "tipos_entidad.csv").open("r", encoding="utf-8", newline="") as fh:
        assert len(list(csv.DictReader(fh))) == 18
    with (KNOWLEDGE_DIR / "classifications" / "grupos_paf.csv").open("r", encoding="utf-8", newline="") as fh:
        assert len(list(csv.DictReader(fh))) == 7
    with (KNOWLEDGE_DIR / "classifications" / "tipos_paf.csv").open("r", encoding="utf-8", newline="") as fh:
        assert len(list(csv.DictReader(fh))) == 31


# ---------------------------------------------------------------------------
# Builder Determinism & CLI Subcommand
# ---------------------------------------------------------------------------

def test_odkn_builder_byte_for_byte_determinism_and_cli_clean_rebuild(tmp_path: Path) -> None:
    out_dir = tmp_path / "knowledge"
    # Pre-seed an orphan file to verify clean rebuild removes stale artifacts
    out_dir.mkdir(parents=True)
    stale_file = out_dir / "stale_orphan.md"
    stale_file.write_text("stale\n", encoding="utf-8")

    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(PROCESSED_DIR),
            "--raw-manifest",
            str(REPO_ROOT / "data" / "raw" / "manifest.json"),
            "--output",
            str(out_dir),
            "--generated-at",
            DEFAULT_GENERATED_AT,
            "--json",
        ],
    )
    assert res.exit_code == 0, f"build-odkn CLI failed: {res.output}"
    summary = json.loads(res.output)
    assert summary["concepts_written"] == 26
    assert not stale_file.exists(), "Stale orphan file was not cleaned on rebuild"

    committed_files = sorted(p.relative_to(KNOWLEDGE_DIR).as_posix() for p in KNOWLEDGE_DIR.rglob("*") if p.is_file())
    rebuilt_files = sorted(p.relative_to(out_dir).as_posix() for p in out_dir.rglob("*") if p.is_file())
    assert rebuilt_files == committed_files

    for rel in committed_files:
        assert (out_dir / rel).read_bytes() == (KNOWLEDGE_DIR / rel).read_bytes(), f"Non-deterministic output in {rel}"

    # Direct Python API call produces identical result
    out_dir_2 = tmp_path / "knowledge_2"
    build_res = build_odkn_bundle(
        processed_dir=PROCESSED_DIR,
        raw_manifest=REPO_ROOT / "data" / "raw" / "manifest.json",
        output_dir=out_dir_2,
        generated_at=DEFAULT_GENERATED_AT,
    )
    assert build_res.concepts_written == 26
    assert build_res.files_written == len(committed_files)


# ---------------------------------------------------------------------------
# Live DuckDB Execution of All 3 Attested Computations + 1:0 Preservation
# ---------------------------------------------------------------------------

def test_duckdb_computation_1_cobertura_paf_por_departamento_ine() -> None:
    sql = _extract_computation_sql(KNOWLEDGE_DIR / "computations" / "cobertura_paf_por_departamento_ine.md")
    rows = _run_duckdb_in_dir(
        KNOWLEDGE_DIR,
        sql,
        {"fecha_corte": "2026-04-04", "cgrupo_filtro": "ALL"},
    )
    assert len(rows) == 9
    assert {r["codigo_ine"] for r in rows} == {"01", "02", "03", "04", "05", "06", "07", "08", "09"}
    assert sum(r["total_paf"] for r in rows) == 11_814
    assert sum(r["paf_georreferenciados_bolivia"] for r in rows) == 11_807
    assert sum(r["paf_coordenada_reparada"] for r in rows) == 33
    assert sum(r["paf_fuera_bolivia"] for r in rows) == 7

    by_ine = {r["codigo_ine"]: r for r in rows}
    assert by_ine["07"]["departamento"] == "Santa Cruz"
    assert by_ine["07"]["total_paf"] == 4_006
    assert by_ine["02"]["departamento"] == "La Paz"
    assert by_ine["02"]["total_paf"] == 2_545
    assert by_ine["05"]["departamento"] == "Potosí"
    assert by_ine["05"]["total_paf"] == 602

    # Filter by cgrupo='CA' (Cajeros Automáticos)
    ca_rows = _run_duckdb_in_dir(
        KNOWLEDGE_DIR,
        sql,
        {"fecha_corte": "2026-04-04", "cgrupo_filtro": "CA"},
    )
    assert len(ca_rows) == 9
    assert sum(r["total_paf"] for r in ca_rows) == 3_961


def test_duckdb_computation_2_concentracion_entidades_por_tipo() -> None:
    sql = _extract_computation_sql(KNOWLEDGE_DIR / "computations" / "concentracion_entidades_por_tipo.md")
    rows = _run_duckdb_in_dir(KNOWLEDGE_DIR, sql, {"solo_vigentes": True})
    assert len(rows) == 18
    assert sum(r["entidades_registradas"] for r in rows) == 344
    assert sum(r["entidades_con_paf"] for r in rows) == 282
    assert sum(r["entidades_sin_paf"] for r in rows) == 62
    assert sum(r["total_paf"] for r in rows) == 11_814
    assert sum(r["total_cajeros"] for r in rows) == 3_961

    assert rows[0]["tipo_entidad_codigo"] == "T001"
    assert rows[0]["total_paf"] == 8_459
    assert float(rows[0]["participacion_paf_pct"]) == pytest.approx(71.60, abs=0.01)

    zero_paf_types = {r["tipo_entidad_codigo"] for r in rows if r["total_paf"] == 0}
    assert zero_paf_types == {"T028", "T076", "T077"}


def test_duckdb_computation_3_auditoria_calidad_geoespacial() -> None:
    sql = _extract_computation_sql(KNOWLEDGE_DIR / "computations" / "auditoria_calidad_geoespacial.md")
    rows = _run_duckdb_in_dir(
        KNOWLEDGE_DIR,
        sql,
        {"fecha_corte": "2026-04-04", "codigo_territorial_filtro": "ALL"},
    )
    assert len(rows) == 9
    assert sum(r["total_paf"] for r in rows) == 11_814
    assert sum(r["nativa_valida"] for r in rows) == 11_774
    assert sum(r["signo_reparado"] for r in rows) == 33
    assert sum(r["fuera_bolivia_cuarentena"] for r in rows) == 7
    assert sum(r["departamento_normalizado"] for r in rows) == 602
    assert sum(r["sin_telefono"] for r in rows) == 5_771

    potosi = _run_duckdb_in_dir(
        KNOWLEDGE_DIR,
        sql,
        {"fecha_corte": "2026-04-04", "codigo_territorial_filtro": "05"},
    )
    assert len(potosi) == 1
    assert potosi[0]["departamento"] == "Potosí"
    assert potosi[0]["departamento_normalizado"] == 602


def test_duckdb_computations_preserve_synthetic_1_to_0_and_unmapped_codes(tmp_path: Path) -> None:
    """Verify LEFT JOIN explicitly preserves 1:0 and missing crosswalk rows without silent drops."""
    bundle_copy = tmp_path / "knowledge"
    shutil.copytree(KNOWLEDGE_DIR, bundle_copy)

    # Append a 1:0 mapping for synthetic code '99' to crosswalk
    cw_path = bundle_copy / "crosswalks" / "departamentos_asfi_to_ine_dpa.csv"
    with cw_path.open("a", encoding="utf-8", newline="") as fh:
        fh.write("99,,2011-10-13,,1:0,/rules/correspondencia_departamentos_asfi_ine_dpa.md\n")

    # Append 2 synthetic PAF rows: one hitting 1:0 ('99') and one totally unmapped ('98')
    paf_path = bundle_copy / "datasets" / "puntos_atencion.csv"
    with paf_path.open("r", encoding="utf-8", newline="") as fh:
        reader = csv.DictReader(fh)
        fieldnames = list(reader.fieldnames or [])
        sample = next(reader)

    row_99 = dict(sample, codigoPAF="9999991", cod_departamento="99", departamento="Zona Especial 1:0", departamento_raw="Zona Especial 1:0")
    row_98 = dict(sample, codigoPAF="9999992", cod_departamento="98", departamento="Zona Sin Mapeo", departamento_raw="Zona Sin Mapeo")
    with paf_path.open("a", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=fieldnames, lineterminator="\n")
        writer.writerow(row_99)
        writer.writerow(row_98)

    sql_1 = _extract_computation_sql(bundle_copy / "computations" / "cobertura_paf_por_departamento_ine.md")
    rows_1 = _run_duckdb_in_dir(bundle_copy, sql_1, {"fecha_corte": "2026-04-04", "cgrupo_filtro": "ALL"})
    assert sum(r["total_paf"] for r in rows_1) == 11_816
    by_code_1 = {r["codigo_ine"]: r["total_paf"] for r in rows_1}
    assert by_code_1["UNMAPPED_1_0"] == 1
    assert by_code_1["UNMAPPED"] == 1

    sql_3 = _extract_computation_sql(bundle_copy / "computations" / "auditoria_calidad_geoespacial.md")
    rows_3 = _run_duckdb_in_dir(bundle_copy, sql_3, {"fecha_corte": "2026-04-04", "codigo_territorial_filtro": "ALL"})
    assert sum(r["total_paf"] for r in rows_3) == 11_816
    by_code_3 = {r["codigo_ine"]: r["total_paf"] for r in rows_3}
    assert by_code_3["UNMAPPED_1_0"] == 1
    assert by_code_3["UNMAPPED"] == 1


# ---------------------------------------------------------------------------
# Remediation Regressions: Dynamic Synthetic Counts (D1), Non-Destructive (D2),
# Clean CLI Errors (D3), and RFC 3339 Lowercase 'z' (D4)
# ---------------------------------------------------------------------------

def _write_synthetic_raw_dataset(raw_dir: Path, *, include_quarantine: bool = True) -> None:
    """Create a tiny valid ASFI raw snapshot for end-to-end pipeline + ODKN testing."""
    raw_dir.mkdir(parents=True, exist_ok=True)

    ent_fields = ["codEntidad", "codEnvio", "razonSocial", "sigla", "estadoRegistro", "tipoEntidad"]
    ent_rows = [
        {
            "codEntidad": "11",
            "codEnvio": "E011",
            "razonSocial": "Banco Sintetico Uno S.A.",
            "sigla": "BSU ",
            "estadoRegistro": "A",
            "tipoEntidad": "{'codTipo': 'T001', 'nombre': 'Bancos Múltiples', 'estadoRegistro': 'A', 'bvigente': True}",
        },
        {
            "codEntidad": "22",
            "codEnvio": "E022",
            "razonSocial": "Entidad Sintetica Dos S.A.",
            "sigla": "ESD",
            "estadoRegistro": "A",
            "tipoEntidad": "{'codTipo': 'T003', 'nombre': 'Bancos PYME', 'estadoRegistro': 'A', 'bvigente': True}",
        },
    ]
    with (raw_dir / "entidades_mercado.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=ent_fields, lineterminator="\n")
        w.writeheader()
        w.writerows(ent_rows)

    tip_fields = ["desGrupo", "ccodigo", "tdescripcion", "tnombre", "cgrupo"]
    tip_rows = [
        {
            "desGrupo": "Sucursal",
            "ccodigo": "S02",
            "tdescripcion": "Sucursal Sintetica",
            "tnombre": "Sucursal",
            "cgrupo": "SU",
        },
        {
            "desGrupo": "Cajero Automatico",
            "ccodigo": "C01",
            "tdescripcion": "Cajero Sintetico",
            "tnombre": "Cajero",
            "cgrupo": "CA",
        },
    ]
    with (raw_dir / "puntosAtencion_tipos.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=tip_fields, lineterminator="\n")
        w.writeheader()
        w.writerows(tip_rows)

    paf_fields = [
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
    third_lat = "40.7128" if include_quarantine else "-19.5836"
    third_lon = "-74.0060" if include_quarantine else "-65.7531"
    paf_rows = [
        # Valid native point in La Paz
        {
            "codigoPAF": "90001",
            "numeroSucursal": "1",
            "codigoEntidad": "11",
            "entidad": "Banco Sintetico Uno S.A.",
            "fechaModificacion": "2026-03-01T10:00:00Z",
            "estado": "True",
            "latitud": "-16.5000",
            "longitud": "-68.1500",
            "contenidoHTML": "<p>Dir 1</p>\r\n<p>Tel 2220001</p>",
            "tipoPAF": "S",
            "departamento": "La Paz",
            "centidadTipo": "1",
            "desGrupo": "Sucursal",
            "tdescripcion": "Sucursal Sintetica",
            "cgrupo": "SU",
            "tentidadSigla": "BSU ",
            "ctipoSucursal": "S02 ",
            "cod_departamento": "2",
            "cod_entidad": "11",
            "html_direccion": "Av. Camacho 100",
            "html_telefono": "2220001",
            "html_horarios_json": '["Lunes a Viernes: 09:00 - 16:00"]',
            "slug_paf": "bsu-sucursal-1",
        },
        # Duplicate of 90001 with mismatched cod_entidad (dropped by composite dedup)
        {
            "codigoPAF": "90001",
            "numeroSucursal": "1",
            "codigoEntidad": "11",
            "entidad": "Banco Sintetico Uno S.A.",
            "fechaModificacion": "2026-03-01T10:00:00Z",
            "estado": "True",
            "latitud": "-16.5000",
            "longitud": "-68.1500",
            "contenidoHTML": "<p>Dir 1</p>",
            "tipoPAF": "S",
            "departamento": "La Paz",
            "centidadTipo": "1",
            "desGrupo": "Sucursal",
            "tdescripcion": "Sucursal Sintetica",
            "cgrupo": "SU",
            "tentidadSigla": "BSU",
            "ctipoSucursal": "S02 ",
            "cod_departamento": "2",
            "cod_entidad": "22",
            "html_direccion": "Av. Camacho 100",
            "html_telefono": "2220001",
            "html_horarios_json": '["Lunes a Viernes: 09:00 - 16:00"]',
            "slug_paf": "bsu-sucursal-1",
        },
        # Inverted-sign coordinate in Potosi (repaired + accent normalized + missing phone)
        {
            "codigoPAF": "90002",
            "numeroSucursal": "2",
            "codigoEntidad": "11",
            "entidad": "Banco Sintetico Uno S.A.",
            "fechaModificacion": "2026-03-15T12:00:00Z",
            "estado": "True",
            "latitud": "19.5836",
            "longitud": "65.7531",
            "contenidoHTML": "<p>Dir 2</p>",
            "tipoPAF": "C",
            "departamento": "Potosi",
            "centidadTipo": "1",
            "desGrupo": "Cajero Automatico",
            "tdescripcion": "Cajero Sintetico",
            "cgrupo": "CA",
            "tentidadSigla": "BSU",
            "ctipoSucursal": "C01 ",
            "cod_departamento": "5",
            "cod_entidad": "11",
            "html_direccion": "Plaza 10 de Noviembre",
            "html_telefono": "",
            "html_horarios_json": '["24 horas"]',
            "slug_paf": "bsu-cajero-2",
        },
        # Quarantined (or valid if include_quarantine=False) point for Entity 22
        {
            "codigoPAF": "90003",
            "numeroSucursal": "1",
            "codigoEntidad": "22",
            "entidad": "Entidad Sintetica Dos S.A.",
            "fechaModificacion": "2026-04-01T15:00:00Z",
            "estado": "True",
            "latitud": third_lat,
            "longitud": third_lon,
            "contenidoHTML": "<p>Dir 3</p>",
            "tipoPAF": "S",
            "departamento": "La Paz",
            "centidadTipo": "3",
            "desGrupo": "Sucursal",
            "tdescripcion": "Sucursal Sintetica",
            "cgrupo": "SU",
            "tentidadSigla": "ESD",
            "ctipoSucursal": "S02",
            "cod_departamento": "2",
            "cod_entidad": "22",
            "html_direccion": "Calle Comercio 55",
            "html_telefono": "2220003",
            "html_horarios_json": '["Lunes a Viernes: 08:30 - 16:30"]',
            "slug_paf": "esd-sucursal-1",
        },
    ]
    with (raw_dir / "puntosAtencion_busqueda_completo.csv").open("w", encoding="utf-8", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=paf_fields, lineterminator="\n")
        w.writeheader()
        w.writerows(paf_rows)


def test_synthetic_end_to_end_has_zero_hardcoded_production_counts_and_passes_all_gates(tmp_path: Path) -> None:
    """D1 regression: synthetic dataset generates 100% dynamic Markdown prose and passes all 5 strict gates."""
    raw_dir = tmp_path / "raw"
    proc_dir = tmp_path / "processed"
    bundle_dir = tmp_path / "knowledge"
    _write_synthetic_raw_dataset(raw_dir, include_quarantine=True)

    runner = CliRunner()
    r1 = runner.invoke(cli_main, ["manifest-raw", "--raw-dir", str(raw_dir)])
    assert r1.exit_code == 0, r1.output

    r2 = runner.invoke(
        cli_main,
        ["transform", "--raw-dir", str(raw_dir), "--processed-dir", str(proc_dir)],
    )
    assert r2.exit_code == 0, r2.output

    r3 = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(proc_dir),
            "--raw-manifest",
            str(raw_dir / "manifest.json"),
            "--output",
            str(bundle_dir),
            "--generated-at",
            "2026-04-04T00:00:00Z",
            "--json",
        ],
    )
    assert r3.exit_code == 0, r3.output
    summary = json.loads(r3.output)
    assert summary["concepts_written"] == 26

    # Assert ZERO hardcoded production counts or snapshot-specific IDs leak into ANY synthetic Markdown file
    forbidden_patterns = (
        r"11,814",
        r"\b11814\b",
        r"11,828",
        r"\b11828\b",
        r"11,807",
        r"\b11807\b",
        r"11,774",
        r"\b11774\b",
        r"\b344\b",
        r"\b282\b",
        r"\b62\b",
        r"\b31\b",
        r"\b23\b",
        r"\b18\b",
        r"\b33\b",
        r"\b14\b",
        r"\b28\b",
        r"\b602\b",
        r"5,771",
        r"\b5771\b",
        r"3,986",
        r"\b3986\b",
        r"3,961",
        r"\b3961\b",
        r"\b17885\b",
        r"\b19355\b",
        r"\b21218\b",
        r"\b21646\b",
        r"\b34102\b",
        r"\b37085\b",
        r"\b37089\b",
        r"\bC12\b",
        r"\bS06\b",
        r"\bS20\b",
        r"\bT077\b",
        r"\bT076\b",
        r"\bT028\b",
    )
    combined_regex = re.compile("|".join(forbidden_patterns))

    for md_path in sorted(bundle_dir.rglob("*.md")):
        content = md_path.read_text(encoding="utf-8")
        # Exclude fenced SQL blocks (SQL may contain numeric literals like -23.0 or 100.0)
        prose_only = re.sub(r"```sql.*?```", "", content, flags=re.DOTALL)
        # Exclude geographic bounding box expression [-23.0, -9.5]
        prose_only = prose_only.replace("-23.0", "")
        matches = combined_regex.findall(prose_only)
        assert not matches, f"Hardcoded production literal(s) {matches} leaked into synthetic {md_path.relative_to(bundle_dir)}"
        assert " ()" not in prose_only, f"Empty parentheses ' ()' found in {md_path.relative_to(bundle_dir)}"

    # Verify dynamic synthetic counts appear accurately across key Markdown docs
    assert "`3` PAFs" in (bundle_dir / "index.md").read_text(encoding="utf-8")
    assert "`2` entidades" in (bundle_dir / "index.md").read_text(encoding="utf-8")
    assert "`90003`" in (bundle_dir / "variables" / "coordenada_fuera_bolivia.md").read_text(encoding="utf-8")
    assert "`90003`" in (bundle_dir / "rules" / "reconciliacion_coordenadas_bolivia.md").read_text(encoding="utf-8")
    assert "`2` registran al menos un punto de atención en el corte vigente y `0` carecen" in (
        bundle_dir / "datasets" / "entidades_mercado.md"
    ).read_text(encoding="utf-8")

    # All 5 strict validation gates must pass on the synthetic bundle
    okf_proc = subprocess.run(
        [sys.executable, str(OKF_VALIDATE_SCRIPT), "--strict", "--json", str(bundle_dir)],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert okf_proc.returncode == 0, f"Synthetic OKF validate failed:\n{okf_proc.stdout}\n{okf_proc.stderr}"
    okf_payload = json.loads(okf_proc.stdout)
    assert okf_payload["errors"] == 0 and okf_payload["warnings"] == 0

    odkn_proc = _odkn_cmd("validate", "--check-crosswalk", "--strict", "--json", str(bundle_dir))
    assert odkn_proc.returncode == 0, f"Synthetic odkn validate failed:\n{odkn_proc.stdout}\n{odkn_proc.stderr}"
    assert json.loads(odkn_proc.stdout) == []

    si_proc = _odkn_cmd("schema-index", "--check", str(bundle_dir))
    assert si_proc.returncode == 0, f"Synthetic schema-index failed:\n{si_proc.stdout}\n{si_proc.stderr}"

    archive = tmp_path / "synthetic.tar.gz"
    pack_proc = _odkn_cmd("pack", str(bundle_dir), "-o", str(archive))
    assert pack_proc.returncode == 0, pack_proc.stderr

    verify_proc = _odkn_cmd("verify", "--all", "--min-trust", "discovery", "--no-default-trust-config", str(archive))
    assert verify_proc.returncode == 0, verify_proc.stderr
    assert all(entry["ok"] is True for entry in json.loads(verify_proc.stdout))

    # Edge case: zero quarantined coordinates must never emit empty "()"
    raw_dir_no_q = tmp_path / "raw_no_q"
    proc_dir_no_q = tmp_path / "proc_no_q"
    bundle_no_q = tmp_path / "knowledge_no_q"
    _write_synthetic_raw_dataset(raw_dir_no_q, include_quarantine=False)
    assert runner.invoke(cli_main, ["manifest-raw", "--raw-dir", str(raw_dir_no_q)]).exit_code == 0
    assert runner.invoke(
        cli_main, ["transform", "--raw-dir", str(raw_dir_no_q), "--processed-dir", str(proc_dir_no_q)]
    ).exit_code == 0
    res_no_q = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(proc_dir_no_q),
            "--raw-manifest",
            str(raw_dir_no_q / "manifest.json"),
            "--output",
            str(bundle_no_q),
        ],
    )
    assert res_no_q.exit_code == 0, res_no_q.output
    for md_path in sorted(bundle_no_q.rglob("*.md")):
        prose = re.sub(r"```sql.*?```", "", md_path.read_text(encoding="utf-8"), flags=re.DOTALL)
        assert " ()" not in prose, f"Empty parentheses found in zero-quarantine {md_path.relative_to(bundle_no_q)}"


def test_build_odkn_non_destructive_on_input_failure_and_clean_cli_errors(tmp_path: Path) -> None:
    """D2 & D3 regression: failed builds preserve existing output_dir and emit clean CLI errors (no tracebacks)."""
    runner = CliRunner()
    existing_out = tmp_path / "existing_knowledge"
    existing_out.mkdir()
    precious = existing_out / "precious.txt"
    precious.write_text("do-not-delete\n", encoding="utf-8")

    # Case 1 (D2): reconciliation_report.json exists, but puntos_atencion.csv is missing
    partial_proc = tmp_path / "partial_proc"
    partial_proc.mkdir()
    shutil.copy2(PROCESSED_DIR / "reconciliation_report.json", partial_proc / "reconciliation_report.json")
    r_missing_csv = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(partial_proc),
            "--raw-manifest",
            str(REPO_ROOT / "data" / "raw" / "manifest.json"),
            "--output",
            str(existing_out),
        ],
    )
    assert r_missing_csv.exit_code != 0
    assert "Error:" in r_missing_csv.output
    assert "Traceback" not in r_missing_csv.output
    assert precious.is_file() and precious.read_text(encoding="utf-8") == "do-not-delete\n"

    # Case 2 (D2 + D3): empty JSON object '{}' report must fail cleanly without deleting existing_out or KeyError traceback
    empty_report_proc = tmp_path / "empty_report_proc"
    shutil.copytree(PROCESSED_DIR, empty_report_proc)
    (empty_report_proc / "reconciliation_report.json").write_text("{}\n", encoding="utf-8")
    r_empty_report = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(empty_report_proc),
            "--raw-manifest",
            str(REPO_ROOT / "data" / "raw" / "manifest.json"),
            "--output",
            str(existing_out),
        ],
    )
    assert r_empty_report.exit_code != 0
    assert "Error:" in r_empty_report.output
    assert "Traceback" not in r_empty_report.output
    assert r_empty_report.exception is None or isinstance(r_empty_report.exception, SystemExit)
    assert precious.is_file() and precious.read_text(encoding="utf-8") == "do-not-delete\n"

    # Case 3 (D3): --output pointing to an existing regular file must fail cleanly without NotADirectoryError traceback
    regular_file = tmp_path / "not_a_dir.txt"
    regular_file.write_text("keep-me\n", encoding="utf-8")
    r_file_out = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(PROCESSED_DIR),
            "--raw-manifest",
            str(REPO_ROOT / "data" / "raw" / "manifest.json"),
            "--output",
            str(regular_file),
        ],
    )
    assert r_file_out.exit_code != 0
    assert "Error:" in r_file_out.output
    assert "Traceback" not in r_file_out.output
    assert r_file_out.exception is None or isinstance(r_file_out.exception, SystemExit)
    assert regular_file.is_file() and regular_file.read_text(encoding="utf-8") == "keep-me\n"


def test_build_odkn_accepts_rfc3339_lowercase_z_and_canonicalizes(tmp_path: Path) -> None:
    """D4 regression: RFC 3339 §5.6 lowercase 'z' suffix is accepted and canonicalized to uppercase 'Z'."""
    out_dir = tmp_path / "knowledge_lc_z"
    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(PROCESSED_DIR),
            "--raw-manifest",
            str(REPO_ROOT / "data" / "raw" / "manifest.json"),
            "--output",
            str(out_dir),
            "--generated-at",
            "2026-05-01T12:30:45z",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    payload = json.loads(res.output)
    assert payload["generated_at"] == "2026-05-01T12:30:45Z"
    assert "## 2026-05-01" in (out_dir / "log.md").read_text(encoding="utf-8")

    okf_proc = subprocess.run(
        [sys.executable, str(OKF_VALIDATE_SCRIPT), "--strict", "--json", str(out_dir)],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert okf_proc.returncode == 0, okf_proc.stdout
    odkn_proc = _odkn_cmd("validate", "--check-crosswalk", "--strict", "--json", str(out_dir))
    assert odkn_proc.returncode == 0 and json.loads(odkn_proc.stdout) == []


def test_all_concept_relation_predicates_canonical_vocabulary() -> None:
    """Every x-odkn.relations[].predicate must use canonical SKOS/DCT/DCAT predicates."""
    canonical_predicates = frozenset(
        {
            "skos:broader",
            "skos:narrower",
            "skos:related",
            "skos:exactMatch",
            "skos:closeMatch",
            "skos:broadMatch",
            "skos:narrowMatch",
            "skos:relatedMatch",
            "dct:isPartOf",
            "dct:hasPart",
            "dct:conformsTo",
            "dcat:servesDataset",
        }
    )
    checked_relations = 0
    for md_path in sorted(KNOWLEDGE_DIR.rglob("*.md")):
        if md_path.name in ("index.md", "log.md"):
            continue
        fm, _ = _parse_frontmatter(md_path)
        assert isinstance(fm, dict), f"Missing frontmatter in {md_path}"
        relations = (fm.get("x-odkn") or {}).get("relations") or []
        for rel in relations:
            pred = rel.get("predicate")
            assert pred in canonical_predicates, (
                f"{md_path}: non-canonical relation predicate {pred!r}"
            )
            checked_relations += 1
    assert checked_relations > 0


def test_all_computations_execute_with_frontmatter_defaults_only() -> None:
    """All 3 Attested Computation SQL queries must execute using only frontmatter defaults."""
    comp_dir = KNOWLEDGE_DIR / "computations"
    comp_files = sorted(
        p for p in comp_dir.glob("*.md") if p.name not in ("index.md", "log.md")
    )
    assert len(comp_files) == 3

    results_by_name: dict[str, list[dict]] = {}
    for md_path in comp_files:
        fm, _ = _parse_frontmatter(md_path)
        assert isinstance(fm, dict) and fm.get("type") == "Attested Computation"
        params_spec = fm.get("parameters") or []
        assert len(params_spec) >= 1
        default_params: dict[str, object] = {}
        for p in params_spec:
            assert "default" in p and p["default"] is not None, (
                f"{md_path.name}: parameter {p.get('name')!r} missing default"
            )
            default_params[p["name"]] = p["default"]

        sql = _extract_computation_sql(md_path)
        rows = _run_duckdb_in_dir(KNOWLEDGE_DIR, sql, default_params)
        assert len(rows) > 0, f"{md_path.name} returned 0 rows with defaults"
        results_by_name[md_path.stem] = rows

    cov_rows = results_by_name["cobertura_paf_por_departamento_ine"]
    assert len(cov_rows) == 9
    assert sum(r["total_paf"] for r in cov_rows) == 11_814

    conc_rows = results_by_name["concentracion_entidades_por_tipo"]
    assert len(conc_rows) == 18
    assert sum(r["entidades_registradas"] for r in conc_rows) == 344
    assert sum(r["total_paf"] for r in conc_rows) == 11_814

    aud_rows = results_by_name["auditoria_calidad_geoespacial"]
    assert len(aud_rows) == 9
    assert sum(r["total_paf"] for r in aud_rows) == 11_814
    assert sum(r["signo_reparado"] for r in aud_rows) == 33
    assert sum(r["fuera_bolivia_cuarentena"] for r in aud_rows) == 7


def _collect_refs(node: object) -> list[str]:
    refs: list[str] = []
    if isinstance(node, dict):
        for k, v in node.items():
            if k == "$ref" and isinstance(v, str):
                refs.append(v)
            else:
                refs.extend(_collect_refs(v))
    elif isinstance(node, list):
        for item in node:
            refs.extend(_collect_refs(item))
    return refs


def test_openapi_documents_all_three_extractor_endpoints_and_local_schemas() -> None:
    """PR1-GAP-01: OpenAPI 3.1.0 documents all 3 extractor GET paths with local-only schemas and dataset links."""
    spec_path = KNOWLEDGE_DIR / "services" / "asfidigital_api.openapi.yaml"
    spec = yaml.safe_load(spec_path.read_text(encoding="utf-8"))
    paths = spec["paths"]

    expected_paths = {ENTIDADES_MERCADO_PATH, PAF_TIPOS_PATH, PAF_BUSQUEDA_PATH}
    assert expected_paths.issubset(set(paths.keys()))
    for path_key in expected_paths:
        assert "get" in paths[path_key], f"Missing GET operation for {path_key}"
        assert paths[path_key]["get"].get("operationId")

    refs = _collect_refs(spec)
    assert len(refs) >= 8
    for ref in refs:
        assert ref.startswith("#/components/schemas/"), f"Non-local $ref forbidden: {ref}"

    schemas = spec["components"]["schemas"]
    assert set(ENTIDADES_RAW_FIELDNAMES).issubset(set(schemas["EntidadMercadoAPIItem"]["properties"].keys()))
    assert set(EXPECTED_TIPO_ENTIDAD_KEYS).issubset(set(schemas["TipoEntidadAPIObject"]["properties"].keys()))
    assert set(TIPOS_RAW_FIELDNAMES).issubset(set(schemas["TipoPuntoAtencionAPIItem"]["properties"].keys()))
    native_paf_fields = {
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
    }
    assert native_paf_fields.issubset(set(schemas["PuntoAtencionAPIItem"]["properties"].keys()))

    svc_fm, _ = _parse_frontmatter(KNOWLEDGE_DIR / "services" / "asfidigital_api.md")
    assert isinstance(svc_fm, dict)
    rel_paths = {r.get("path") for r in (svc_fm.get("x-odkn") or {}).get("relations", []) if "path" in r}
    assert {
        "/datasets/puntos_atencion.md",
        "/datasets/entidades_mercado.md",
        "/datasets/tipos_punto_atencion.md",
    }.issubset(rel_paths)


def test_build_odkn_rejects_stale_reconciliation_report_non_destructively(
    tmp_path: Path,
) -> None:
    """PR1-GAP-05: build-odkn fails closed in Phase 0 when processed CSV disagrees with reconciliation_report.json."""
    stale_proc = tmp_path / "stale_processed"
    shutil.copytree(PROCESSED_DIR, stale_proc)
    paf_csv = stale_proc / "puntos_atencion.csv"
    lines = paf_csv.read_text(encoding="utf-8").splitlines()
    paf_csv.write_text("\n".join(lines[:-1]) + "\n", encoding="utf-8")

    out_dir = tmp_path / "existing_bundle"
    out_dir.mkdir()
    sentinel = out_dir / "sentinel.txt"
    sentinel.write_text("must-survive\n", encoding="utf-8")

    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(stale_proc),
            "--raw-manifest",
            str(REPO_ROOT / "data" / "raw" / "manifest.json"),
            "--output",
            str(out_dir),
        ],
    )
    assert res.exit_code != 0
    assert "Error:" in res.output
    assert "Traceback" not in res.output
    assert sentinel.is_file() and sentinel.read_text(encoding="utf-8") == "must-survive\n"


def test_build_odkn_input_and_safety_guards_and_skip_flags(tmp_path: Path) -> None:
    """PR1-GAP-08 (1/2): .git safety guard, CSV BOM/CR/UTF-8/column guards, invalid generated_at, and --skip-* flags."""
    # (a) Refuse to clean an output_dir containing .git
    git_dir = tmp_path / "repo_like"
    (git_dir / ".git").mkdir(parents=True)
    with pytest.raises(ValueError, match="Refusing to clean"):
        _validate_output_dir(git_dir, clean_output=True)

    # (b) Reject processed CSV with BOM, CR, invalid UTF-8, or missing column (non-destructively)
    out_guard = tmp_path / "protected_out"
    out_guard.mkdir()
    sentinel = out_guard / "keep.txt"
    sentinel.write_text("intact\n", encoding="utf-8")

    def _make_corrupt_proc(name: str, raw_bytes: bytes) -> Path:
        p = tmp_path / name
        shutil.copytree(PROCESSED_DIR, p)
        (p / "tipos_punto_atencion.csv").write_bytes(raw_bytes)
        return p

    valid_tipos_bytes = (PROCESSED_DIR / "tipos_punto_atencion.csv").read_bytes()
    corrupt_cases = [
        ("bom", b"\xef\xbb\xbf" + valid_tipos_bytes, "UTF-8 BOM"),
        ("cr", valid_tipos_bytes.replace(b"\n", b"\r\n"), "CR bytes"),
        ("bad_utf8", b"\xff\xfeinvalid", "not valid UTF-8"),
        ("missing_col", b"cgrupo,desGrupo\nCA,Cajero\n", "missing required columns"),
    ]
    for label, payload, err_substr in corrupt_cases:
        proc_dir = _make_corrupt_proc(f"proc_{label}", payload)
        with pytest.raises(ValueError, match=err_substr):
            build_odkn_bundle(
                processed_dir=proc_dir,
                raw_manifest=REPO_ROOT / "data" / "raw" / "manifest.json",
                output_dir=out_guard,
            )
        assert sentinel.read_text(encoding="utf-8") == "intact\n"

    # (c) Reject invalid generated_at values
    for bad_ts in ("", "2026-04-04", "2026-04-04T00:00:00", "not-a-ts"):
        with pytest.raises(ValueError):
            build_odkn_bundle(
                processed_dir=PROCESSED_DIR,
                raw_manifest=REPO_ROOT / "data" / "raw" / "manifest.json",
                output_dir=out_guard,
                generated_at=bad_ts,
            )
    assert sentinel.read_text(encoding="utf-8") == "intact\n"

    # (d) --skip-profile and --skip-schema-index succeed with None results and no .odkn/drift/
    skip_out = tmp_path / "skip_bundle"
    runner = CliRunner()
    res = runner.invoke(
        cli_main,
        [
            "build-odkn",
            "--processed-dir",
            str(PROCESSED_DIR),
            "--raw-manifest",
            str(REPO_ROOT / "data" / "raw" / "manifest.json"),
            "--output",
            str(skip_out),
            "--skip-profile",
            "--skip-schema-index",
            "--json",
        ],
    )
    assert res.exit_code == 0, res.output
    data = json.loads(res.output)
    assert data["profile_result"] is None
    assert data["schema_index_result"] is None
    assert not (skip_out / ".odkn" / "drift").exists()


def test_duckdb_computations_temporal_half_open_boundaries_and_solo_vigentes_false(
    tmp_path: Path,
) -> None:
    """PR1-GAP-08 (2/2): half-open [valid_from, valid_to) boundaries, pre-validity UNMAPPED, and solo_vigentes=False."""
    bundle_copy = tmp_path / "knowledge_copy"
    shutil.copytree(KNOWLEDGE_DIR, bundle_copy)

    # Close valid_to='2026-04-04' on source_code='1' (Chuquisaca -> '01')
    cw_path = bundle_copy / "crosswalks" / "departamentos_asfi_to_ine_dpa.csv"
    with cw_path.open("r", encoding="utf-8", newline="") as fh:
        cw_rows = list(csv.DictReader(fh))
        cw_fields = list(cw_rows[0].keys())
    for row in cw_rows:
        if row["source_code"] == "1":
            row["valid_to"] = "2026-04-04"
    with cw_path.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.DictWriter(fh, fieldnames=cw_fields, lineterminator="\n")
        writer.writeheader()
        writer.writerows(cw_rows)

    # Append a synthetic non-vigente entity row (tipo_entidad_vigente='false')
    ent_path = bundle_copy / "datasets" / "entidades_mercado.csv"
    with ent_path.open("a", encoding="utf-8", newline="") as fh:
        fh.write(
            "999999,EX999,Entidad Histórica Inactiva S.A.,EHI,I,T099,99,Tipo Histórico No Vigente,I,false\n"
        )

    cov_sql = _extract_computation_sql(bundle_copy / "computations" / "cobertura_paf_por_departamento_ine.md")
    conc_sql = _extract_computation_sql(bundle_copy / "computations" / "concentracion_entidades_por_tipo.md")
    aud_sql = _extract_computation_sql(bundle_copy / "computations" / "auditoria_calidad_geoespacial.md")

    comp_queries = (
        (cov_sql, {"cgrupo_filtro": "ALL"}),
        (aud_sql, {"codigo_territorial_filtro": "ALL"}),
    )

    # 1. Pre-validity fecha_corte='2010-01-01': all 11,814 PAFs preserved as UNMAPPED (zero drops)
    for sql, extra_params in comp_queries:
        pre_rows = _run_duckdb_in_dir(bundle_copy, sql, {"fecha_corte": "2010-01-01", **extra_params})
        assert sum(r["total_paf"] for r in pre_rows) == 11_814
        assert {r["codigo_ine"] for r in pre_rows} == {"UNMAPPED"}

    # 2. Half-open [valid_from, valid_to): 2026-04-03 includes '01'; 2026-04-04 excludes '01' -> UNMAPPED
    for sql, extra_params in comp_queries:
        before_rows = _run_duckdb_in_dir(bundle_copy, sql, {"fecha_corte": "2026-04-03", **extra_params})
        assert sum(r["total_paf"] for r in before_rows) == 11_814
        before_codes = {r["codigo_ine"] for r in before_rows}
        assert "01" in before_codes and "UNMAPPED" not in before_codes

        at_end_rows = _run_duckdb_in_dir(bundle_copy, sql, {"fecha_corte": "2026-04-04", **extra_params})
        assert sum(r["total_paf"] for r in at_end_rows) == 11_814
        at_end_codes = {r["codigo_ine"] for r in at_end_rows}
        assert "01" not in at_end_codes and "UNMAPPED" in at_end_codes

    # 3. Computation 2: solo_vigentes=True excludes T099; solo_vigentes=False includes T099
    vig_true = _run_duckdb_in_dir(bundle_copy, conc_sql, {"solo_vigentes": True})
    assert sum(r["entidades_registradas"] for r in vig_true) == 344
    assert "T099" not in {r["tipo_entidad_codigo"] for r in vig_true}

    vig_false = _run_duckdb_in_dir(bundle_copy, conc_sql, {"solo_vigentes": False})
    assert sum(r["entidades_registradas"] for r in vig_false) == 345
    assert "T099" in {r["tipo_entidad_codigo"] for r in vig_false}


def test_package_and_cli_work_without_odkn_and_build_odkn_fails_cleanly_non_destructively(
    tmp_path: Path,
) -> None:
    """PR1-I3-GAP-02: package import & non-ODKN CLI work without `odkn`; `build-odkn` fails cleanly & non-destructively."""
    # 1. `import asfidigital`, `asfidigital --help`, and `asfidigital verify-raw` succeed when `odkn` is blocked.
    ok_script = (
        "import sys\n"
        "sys.modules['odkn'] = None\n"
        "import asfidigital\n"
        "from click.testing import CliRunner\n"
        "from asfidigital.cli import main\n"
        "runner = CliRunner()\n"
        "r_help = runner.invoke(main, ['--help'])\n"
        "assert r_help.exit_code == 0, r_help.output\n"
        "assert 'verify-raw' in r_help.output and 'build-odkn' in r_help.output\n"
        "r_verify = runner.invoke(main, ['verify-raw', '--raw-dir', sys.argv[1]])\n"
        "assert r_verify.exit_code == 0, r_verify.output\n"
        "assert 'OK:' in r_verify.output\n"
        "print('NO_ODKN_OK')\n"
    )
    ok_proc = subprocess.run(
        [sys.executable, "-c", ok_script, str(REPO_ROOT / "data" / "raw")],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    assert ok_proc.returncode == 0, f"Unexpected failure without odkn:\n{ok_proc.stdout}\n{ok_proc.stderr}"
    assert "NO_ODKN_OK" in ok_proc.stdout

    # 2. `asfidigital build-odkn` fails cleanly with actionable Error (no traceback) and preserves existing output_dir.
    protected_out = tmp_path / "protected_bundle"
    protected_out.mkdir()
    sentinel = protected_out / "sentinel.txt"
    sentinel.write_text("keep-me-intact\n", encoding="utf-8")

    build_script = (
        "import sys\n"
        "sys.modules['odkn'] = None\n"
        "from asfidigital.cli import main\n"
        "main(args=sys.argv[1:], standalone_mode=True)\n"
    )
    build_proc = subprocess.run(
        [
            sys.executable,
            "-c",
            build_script,
            "build-odkn",
            "--processed-dir",
            str(PROCESSED_DIR),
            "--raw-manifest",
            str(REPO_ROOT / "data" / "raw" / "manifest.json"),
            "--output",
            str(protected_out),
        ],
        cwd=REPO_ROOT,
        text=True,
        capture_output=True,
        check=False,
    )
    combined_output = f"{build_proc.stdout}\n{build_proc.stderr}"
    assert build_proc.returncode != 0, f"Expected non-zero exit when odkn is absent:\n{combined_output}"
    assert "Error:" in combined_output, f"Expected Click 'Error:' message:\n{combined_output}"
    assert "odkn" in combined_output.lower(), f"Expected actionable 'odkn' message:\n{combined_output}"
    assert "Traceback" not in combined_output, f"Unexpected traceback in output:\n{combined_output}"
    assert sentinel.is_file() and sentinel.read_text(encoding="utf-8") == "keep-me-intact\n"

