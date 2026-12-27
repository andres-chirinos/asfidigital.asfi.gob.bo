---
type: Attested Computation
title: Cobertura de Puntos de Atención Financiera por Departamento (INE-DPA)
description: Cómputo DuckDB que agrega 11,814 puntos de atención financiera por código departamental oficial
  INE-DPA (01..09) preservando explícitamente códigos 1:0.
tags:
- TLP:CLEAR
- computo
- duckdb
- ine-dpa
- cobertura
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
runtime: duckdb
parameters:
- name: fecha_corte
  type: date
  required: true
  default: '2026-04-04'
  description: Fecha de corte ISO (YYYY-MM-DD) para evaluar la vigencia [valid_from, valid_to) del crosswalk
    ASFI a INE-DPA.
- name: cgrupo_filtro
  type: string
  required: true
  default: ALL
  description: Código de grupo funcional PAF (AF, AM, CA, OC, OE, SU, VC) o 'ALL' para incluir todos los
    grupos.
sources:
- id: ds-paf
  resource: /datasets/puntos_atencion.md
  title: Dataset puntos_atencion
- id: cw-ine
  resource: /crosswalks/departamentos_asfi_to_ine_dpa.md
  title: Crosswalk departamentos_asfi_to_ine_dpa
x-odkn:
  lineage:
  - relation: prov:used
    path: /datasets/puntos_atencion.md
  - relation: prov:used
    path: /crosswalks/departamentos_asfi_to_ine_dpa.md
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /rules/correspondencia_departamentos_asfi_ine_dpa.md
---

# Cobertura de Puntos de Atención Financiera por Departamento (INE-DPA)

Calcula la distribución departamental de puntos de atención financiera a partir de [puntos_atencion](../datasets/puntos_atencion.md)[^ds-paf], traducida a códigos oficiales de dos dígitos `datos-bo/ine-dpa` mediante el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md)[^cw-ine].

## Garantías de Ejecución

- Ejecutable desde el directorio raíz del paquete (`knowledge/`) en DuckDB con `all_varchar=true` para conservar los ceros iniciales (`01`..`09`).
- Emplea `LEFT JOIN` y preserva explícitamente cualquier código sin destino (`1:0` -> `'UNMAPPED_1_0'`, ausente -> `'UNMAPPED'`) sin descartar filas.
- Con `$fecha_corte = '2026-04-04'` y `$cgrupo_filtro = 'ALL'`, totaliza `11,814` PAFs (`11,807` mapeables, `33` reparados, `7` en cuarentena) distribuidos en `9` departamentos.

# Computation

```sql
WITH cw_vigente AS (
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
ORDER BY total_paf DESC, codigo_ine ASC;
```
