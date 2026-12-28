# ASFI Digital Bolivia — Paquete ODKN v0.4 / OKF v0.3

Catálogo abierto, reproducible y autodescriptivo de las **entidades financieras supervisadas** y **Puntos de Atención Financiera (PAF)** del Estado Plurinacional de Bolivia publicados por la Autoridad de Supervisión del Sistema Financiero ([ASFI Digital](https://asfidigital.asfi.gob.bo/)).

- **Cobertura temporal del corte:** `2011-10-13T16:01:00Z` a `2026-04-02T22:34:38Z` (corte `2026-04-04`).
- **Volumen reconciliado:** `344` entidades financieras supervisadas (`18` tipos), `31` subtipos de PAF (`7` grupos) y `11,814` puntos de atención únicos (`11,807` mapeables en Bolivia).
- **Estándar:** ODKN v0.4 / OKF v0.3 (`knowledge/`), licencia `CC-BY-4.0`, clasificación `TLP:CLEAR`, estado `draft` para revisión humana.

---

## Estructura del Repositorio

```text
.
├── data/
│   ├── raw/                  # 3 snapshots CSV inmutables de ASFI + manifest.json (SHA-256)
│   └── processed/            # CSV UTF-8 sin BOM (LF), Parquet, GeoJSON compacto y reconciliation_report.json
├── src/asfidigital/
│   ├── extract.py            # Extractor HTTP cortés (concurrency=1, retries, caché raw, ASFI_API_KEY)
│   ├── transform.py          # Reconciliación auditable (deduplicación, coordenadas, normalización)
│   ├── odkn_builder.py       # Generador determinista del paquete ODKN v0.4 / OKF v0.3
│   └── cli.py                # CLI `asfidigital` (extract, verify-raw, manifest-raw, transform, build-odkn)
├── knowledge/                # Paquete ODKN v0.4 / OKF v0.3 (Planos 0, 1 y 2)
│   ├── index.md              # Raíz OKF v0.3 + configuración x-odkn
│   ├── log.md                # Registro cronológico de cambios (sin frontmatter)
│   ├── datasets/             # 3 datasets + datapackage.yaml + *.schema.json + *.odcs.yaml + CSVs
│   ├── services/             # Servicio API REST + asfidigital_api.openapi.yaml (OpenAPI 3.1.0)
│   ├── classifications/      # departamentos_asfi, tipos_entidad, grupos_paf, tipos_paf
│   ├── crosswalks/           # departamentos_asfi_to_ine_dpa (ASFI 1..9 ↔ datos-bo/ine-dpa 01..09)
│   ├── variables/            # 10 variables clave + Schema Index sincronizado
│   ├── rules/                # 4 reglas auditables de calidad y correspondencia
│   ├── computations/         # 3 cómputos DuckDB (`Attested Computation`, all_varchar=true)
│   └── .odkn/                # Plano 2: access/ (0.4), policy/ (0.3), drift/ y manifest.json (0.3)
└── tests/                    # Pruebas offline del pipeline, validaciones estrictas, MCP y DuckDB
```

---

## Pipeline de Datos y CLI (`uv` + `asfidigital`)

### Instalación reproducible

```bash
uv sync --frozen
```

### Comandos principales

```bash
# 1. Verificar integridad SHA-256 de los 3 snapshots inmutables en data/raw/
uv run asfidigital verify-raw

# 2. (Opcional) Simular o ejecutar re-extracción cortés contra la API pública de ASFI
#    Requiere la variable de entorno ASFI_API_KEY (nunca embebida en el repositorio)
uv run asfidigital extract --dry-run
ASFI_API_KEY="..." uv run asfidigital extract

# 3. Reconciliar data/raw/ -> data/processed/ con auditoría completa
uv run asfidigital transform

# 4. Construir de forma determinista el paquete ODKN v0.4 / OKF v0.3 en knowledge/
uv run asfidigital build-odkn
```

### Reconciliación Auditable (Cero Borrados Silenciosos)

Todas las transformaciones quedan registradas en `data/processed/reconciliation_report.json` y documentadas como conceptos `Rule` en `knowledge/rules/`:

1. **Deduplicación compuesta (`11,828 -> 11,814`):** elimina `14` filas duplicadas de `codigoPAF` originadas por el barrido de parámetros, conservando la fila consistente con `codigoEntidad == cod_entidad` y `cgrupo == tipos[ctipoSucursal.strip()].cgrupo` (`0` empates).
2. **Reconciliación y cuarentena geoespacial (`Bolivia bbox: lat [-23.0, -9.5], lon [-70.0, -57.0]`):** preserva `latitud_raw`/`longitud_raw`, repara determinísticamente `33` inversiones de signos `(+lat, +lon) -> (-lat, -lon)` (`coordenada_reparada = true`) y marca en cuarentena `7` puntos fuera de Bolivia (`coordenada_fuera_bolivia = true`) sin borrar filas en CSV/Parquet, produciendo `11,807` puntos mapeables en `puntos_atencion.geojson`.
3. **Normalización textual y tipada:** recorta espacios en `ctipoSucursal` (`11,814` filas), `tentidadSigla` (`16` filas) y `entidades_mercado.sigla` (`19` filas); corrige `"Potosi"` a `"Potosí"` (`602` filas preservando `departamento_raw`); descompone `tipoEntidad` en 5 columnas tipadas; y excluye `contenidoHTML` (eliminando `3,986` CRLF embebidos) conservando dirección, teléfono y horarios parseados.

---

## Arquitectura del Paquete ODKN v0.4 / OKF v0.3 (`knowledge/`)

- **Plano 0 (Contratos y Distribuciones):**
  - Frictionless Data Package v2.0 (`datapackage.yaml`), Table Schema 2.0 (`*.schema.json`), Open Data Contract Standard v3.2.0 (`*.odcs.yaml`) y OpenAPI 3.1.0 (`services/asfidigital_api.openapi.yaml`).
  - Distribuciones CSV UTF-8 sin BOM (LF) vendoreadas localmente para perfilado y cómputos 100% offline (`~6.52 MiB` en total, `86` archivos), más punteros verificados (`ref` + `sha256` + `byte_size`) hacia Parquet y GeoJSON en `data/processed/`.
- **Plano 1 (Grafo Semántico — 26 Conceptos):**
  - **3 Datasets** (`puntos_atencion`, `entidades_mercado`, `tipos_punto_atencion`) y **1 API Endpoint** (`asfidigital_api`).
  - **4 Clasificaciones** (`departamentos_asfi`, `tipos_entidad`, `grupos_paf`, `tipos_paf`) con intervalos semiabiertos `[valid_from, valid_to)`.
  - **1 Crosswalk Oficial** (`departamentos_asfi_to_ine_dpa`): traduce códigos departamentales ASFI (`1..9`) a `datos-bo/ine-dpa` (`01..09`) con QIDs verificados en Wikidata (**`Q235110` Chuquisaca**, **`Q235106` Santa Cruz**, corrigiendo el duplicado histórico de `mesh.yml`).
  - **10 Variables** enlazadas por fragmento `#/fields/<columna>`, **4 Reglas** y **3 Cómputos DuckDB** (`Attested Computation`).
- **Plano 2 (`.odkn/`):**
  - Descriptores de acceso `0.4` (`.odkn/access/`), sugerencias de gobernanza `0.3` (`.odkn/policy/`, `authoritative: false`, `L0`, `TLP:CLEAR`), reportes de perfilado y verificación de crosswalk (`.odkn/drift/`) y manifiesto `.odkn/manifest.json` (`0.3`).

---

## Validación Dual Estricta (6 Compuertas + Pytest)

Todas las compuertas deben completar con **0 errores y 0 advertencias**:

```bash
# 1. Validación estricta OKF v0.3 (script oficial de andres-chirinos/odkn)
uv run python tests/_okf_validate.py --strict knowledge

# 2. Validación estricta ODKN v0.4 + integridad de crosswalks y enlaces de variables
uv run odkn validate --check-crosswalk --strict --json knowledge

# 3. Verificación de sincronización de variables/index.md (## Schema Index)
uv run odkn schema-index --check knowledge

# 4. Empaquetado portable (.tar.gz)
uv run odkn pack knowledge -o /tmp/asfidigital-odkn.tar.gz

# 5. Verificación fail-closed de todos los conceptos en modo discovery
uv run odkn verify --all --min-trust discovery --no-default-trust-config /tmp/asfidigital-odkn.tar.gz

# 6. Servidor MCP offline sobre stdin/stdout (JSON-RPC 2.0, 6 herramientas)
uv run odkn mcp serve --bundle knowledge --min-trust discovery --no-default-trust-config

# 7. Suite completa offline de pruebas unitarias, reconciliación, ODKN, MCP y DuckDB
uv run pytest -v
```

---

## Cómputos DuckDB (`Attested Computation`)

Los 3 cómputos en `knowledge/computations/` utilizan `read_csv(..., header=true, all_varchar=true)` para preservar los ceros iniciales (`01..09`) y `LEFT JOIN` para conservar explícitamente códigos `1:0` o entidades sin PAF:

```bash
uv run python -c "
import os, re, duckdb
from pathlib import Path

os.chdir('knowledge')
md = Path('computations/cobertura_paf_por_departamento_ine.md').read_text(encoding='utf-8')
sql = re.findall(r'\`\`\`sql\n(.*?)\n\`\`\`', md, flags=re.DOTALL)[0]
con = duckdb.connect(':memory:')
for row in con.execute(sql, {'fecha_corte': '2026-04-04', 'cgrupo_filtro': 'ALL'}).fetchall():
    print(row)
"
```

---

## Registro en `datos-bo/bundles.yaml`

Bloque listo para incorporar en `andres-chirinos/datos-bo` (`bundles.yaml`, sección `external:`). Se usa `id: asfidigital` para evitar colisión con el paquete local `financial-entities` ya existente en `datos-bo`:

```yaml
  - id: asfidigital
    title: Puntos de Atención y Entidades Financieras de Bolivia (ASFI Digital)
    repo: https://github.com/andres-chirinos/asfidigital.asfi.gob.bo.git
    sha: "<40-char-commit-sha-after-merge>"
    subpath: knowledge
    status: active
    max_size_mb: 50
    attributions:
      - name: Autoridad de Supervisión del Sistema Financiero (ASFI)
        role: publisher
        uri: https://asfidigital.asfi.gob.bo/
      - name: Andres Chirinos
        role: curator
        uri: https://github.com/andres-chirinos/asfidigital.asfi.gob.bo
    notes: Catálogo ODKN v0.4 / OKF v0.3 de entidades financieras supervisadas y puntos de atención financiera (PAF) de Bolivia extraído de asfidigital.asfi.gob.bo, con contratos Frictionless/ODCS/OpenAPI 3.1, crosswalk oficial ASFI ↔ INE-DPA y cómputos DuckDB.
```
