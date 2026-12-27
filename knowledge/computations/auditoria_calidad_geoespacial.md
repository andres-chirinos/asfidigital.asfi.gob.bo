---
type: Attested Computation
title: Auditoría de Calidad Geoespacial y Normalización por Departamento
description: Cómputo DuckDB que desglosa coordenadas nativas válidas, signos reparados, cuarentena fuera
  de Bolivia, normalizaciones de Potosí y teléfonos faltantes por departamento INE-DPA.
tags:
- TLP:CLEAR
- computo
- duckdb
- calidad
- geoespacial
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
  description: Fecha de corte ISO (YYYY-MM-DD) para resolver el crosswalk vigente ASFI a INE-DPA.
- name: codigo_territorial_filtro
  type: string
  required: true
  default: ALL
  description: Código departamental INE-DPA ('01'..'09') o 'ALL' para los 9 departamentos.
sources:
- id: ds-paf
  resource: /datasets/puntos_atencion.md
  title: Dataset puntos_atencion
- id: cw-ine
  resource: /crosswalks/departamentos_asfi_to_ine_dpa.md
  title: Crosswalk departamentos_asfi_to_ine_dpa
- id: regla-geo
  resource: /rules/reconciliacion_coordenadas_bolivia.md
  title: Regla de reconciliación de coordenadas en Bolivia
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
    path: /rules/reconciliacion_coordenadas_bolivia.md
  - predicate: skos:related
    path: /rules/normalizacion_codigos_y_departamentos.md
---

# Auditoría de Calidad Geoespacial y Normalización por Departamento

Cuantifica de manera reproducible las banderas de reconciliación definidas en la regla de [reconciliación de coordenadas en Bolivia](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo] sobre [puntos_atencion](../datasets/puntos_atencion.md)[^ds-paf], agrupadas por código oficial INE-DPA mediante el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md)[^cw-ine].

## Garantías de Ejecución

- Trata de forma segura celdas vacías como `NULL` en DuckDB mediante `NULLIF(TRIM(COALESCE(..., '')), '') IS NULL`.
- Preserva explícitamente correspondencias `1:0` (`UNMAPPED_1_0`) o no mapeadas (`UNMAPPED`) mediante `LEFT JOIN`.
- Con `$fecha_corte = '2026-04-04'` y `$codigo_territorial_filtro = 'ALL'`, verifica `11,774` nativas válidas, `33` signos reparados, `7` en cuarentena, `602` normalizaciones de Potosí y `5,771` registros sin teléfono.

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
ORDER BY codigo_ine ASC;
```
