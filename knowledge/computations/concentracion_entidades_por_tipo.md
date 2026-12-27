---
type: Attested Computation
title: Concentración de Entidades y Puntos de Atención por Tipo de Entidad
description: Cómputo DuckDB que cruza 344 entidades supervisadas con sus puntos de atención mediante LEFT
  JOIN preservando 62 entidades sin PAF.
tags:
- TLP:CLEAR
- computo
- duckdb
- entidades
- concentracion
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
runtime: duckdb
parameters:
- name: solo_vigentes
  type: boolean
  required: true
  default: true
  description: Si es true, filtra únicamente tipos de entidad con tipo_entidad_vigente = 'true'.
sources:
- id: ds-ent
  resource: /datasets/entidades_mercado.md
  title: Dataset entidades_mercado
- id: ds-paf
  resource: /datasets/puntos_atencion.md
  title: Dataset puntos_atencion
- id: cls-te
  resource: /classifications/tipos_entidad.md
  title: Clasificación tipos_entidad
x-odkn:
  lineage:
  - relation: prov:used
    path: /datasets/entidades_mercado.md
  - relation: prov:used
    path: /datasets/puntos_atencion.md
  - relation: prov:used
    path: /classifications/tipos_entidad.md
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /variables/tipo_entidad_codigo.md
---

# Concentración de Entidades y Puntos de Atención por Tipo de Entidad

Mide la participación de cada categoría de [tipos de entidad](../classifications/tipos_entidad.md)[^cls-te] en la red física de [puntos de atención financiera](../datasets/puntos_atencion.md)[^ds-paf], tomando como universo base `344` entidades supervisadas en [entidades_mercado](../datasets/entidades_mercado.md)[^ds-ent].

## Garantías de Ejecución

- Utiliza `LEFT JOIN` sobre el padrón completo de entidades para preservar explícitamente `62` entidades sin puntos físicos (`entidades_sin_paf`), incluyendo 3 tipos sin PAF (`T028`, `T076`, `T077`).
- Con `$solo_vigentes = true`, retorna `18` filas sumando `344` entidades registradas, `282` con PAF, `62` sin PAF, `11,814` PAFs totales y `3,961` cajeros automáticos.

# Computation

```sql
WITH paf_por_entidad AS (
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
ORDER BY total_paf DESC, entidades_registradas DESC, CAST(centidad_tipo AS INTEGER) ASC;
```
