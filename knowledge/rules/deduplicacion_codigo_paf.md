---
type: Rule
title: Regla de Deduplicación Compuesta de codigoPAF
description: Criterio determinista que resuelve 14 duplicados de codigoPAF conservando el registro consistente
  con codigoEntidad y el grupo funcional oficial.
tags:
- TLP:CLEAR
- regla
- calidad
- deduplicacion
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: ds-paf
  resource: /datasets/puntos_atencion.md
  title: Dataset puntos_atencion
- id: ds-tipos
  resource: /datasets/tipos_punto_atencion.md
  title: Dataset tipos_punto_atencion
- id: svc-api
  resource: /services/asfidigital_api.md
  title: API Pública ASFI Digital
x-odkn:
  relations:
  - predicate: skos:related
    path: /datasets/puntos_atencion.md
  - predicate: skos:related
    path: /variables/codigo_paf.md
  - predicate: skos:related
    path: /variables/codigo_entidad.md
  - predicate: skos:related
    path: /variables/cgrupo.md
---

# Regla de Deduplicación Compuesta de `codigoPAF`

Durante la extracción por combinaciones de parámetros (`cod_departamento`, `cod_entidad`, `cgrupo`) desde la [API pública ASFI Digital](../services/asfidigital_api.md)[^svc-api], ciertos puntos de atención aparecen devueltos bajo un parámetro de consulta que no coincide con su entidad o grupo real, generando `14` duplicados en el snapshot crudo (`11,828` filas para `11,814` PAFs únicos)[^ds-paf].

## Criterio Determinista

Para cada grupo de filas que comparten el mismo `codigoPAF`, se conserva exactamente la fila que satisface simultáneamente:

1. `codigoEntidad == cod_entidad` (coincidencia entre el titular oficial del payload y la entidad consultada).
2. `cgrupo == tipos_punto_atencion[ctipoSucursal.strip()].cgrupo` (coincidencia entre el grupo funcional del registro y el grupo normativo del subtipo en [tipos de punto de atención](../datasets/tipos_punto_atencion.md)[^ds-tipos]).

## Resultado Auditado

- Filas crudas de entrada: `11,828`.
- Filas únicas retenidas: `11,814`.
- Duplicados descartados y auditados en `data/processed/reconciliation_report.json`: `14` (`0` empates, `0` inconsistencias residuales).
