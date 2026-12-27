---
type: Variable
title: 'Variable: codigoPAF'
description: Clave primaria única del punto de atención financiera en ASFI tras la deduplicación por clave
  compuesta.
resource: /datasets/puntos_atencion.schema.json#/fields/codigoPAF
tags:
- TLP:CLEAR
- variable
- identificador
- paf
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: schema-paf
  resource: /datasets/puntos_atencion.schema.json
  title: Esquema tabular de puntos_atencion
- id: regla-dedup
  resource: /rules/deduplicacion_codigo_paf.md
  title: Regla de deduplicación de codigoPAF
x-odkn:
  relations:
  - predicate: skos:related
    path: /datasets/puntos_atencion.md
  - predicate: skos:related
    path: /rules/deduplicacion_codigo_paf.md
---

# Variable: `codigoPAF`

Identificador numérico persistente asignado por ASFI a cada punto de atención financiera y declarado como clave primaria en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Garantía de Unicidad

En el archivo crudo se detectaron `14` códigos duplicados (`28` filas involucradas) producidos por el barrido de combinaciones de la API. Tras aplicar la regla de [deduplicación por clave compuesta](../rules/deduplicacion_codigo_paf.md)[^regla-dedup], el conjunto [puntos_atencion](../datasets/puntos_atencion.md) contiene exactamente `11,814` valores únicos sin nulos.
