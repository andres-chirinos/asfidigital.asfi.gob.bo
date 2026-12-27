---
type: Variable
title: 'Variable: cgrupo'
description: Código del grupo funcional del punto de atención financiera (AF, AM, CA, OC, OE, SU, VC)
  conforme a grupos_paf.
resource: /datasets/puntos_atencion.schema.json#/fields/cgrupo
tags:
- TLP:CLEAR
- variable
- grupos-paf
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: schema-paf
  resource: /datasets/puntos_atencion.schema.json
  title: Esquema tabular de puntos_atencion
- id: cls-grupos
  resource: /classifications/grupos_paf.md
  title: Clasificación grupos_paf
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/grupos_paf.md
  - predicate: skos:exactMatch
    path: /classifications/grupos_paf.md
  - predicate: skos:related
    path: /rules/deduplicacion_codigo_paf.md
---

# Variable: `cgrupo`

Clasifica cada punto de atención financiera en uno de los `7` grupos funcionales oficiales declarados en [grupos PAF](../classifications/grupos_paf.md)[^cls-grupos] y especificados en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Consistencia con `ctipoSucursal`

Cada valor reconciliado de `cgrupo` coincide estrictamente con el grupo padre de `ctipoSucursal` en [tipos_punto_atencion](../datasets/tipos_punto_atencion.md), verificación utilizada como segunda condición de la regla de [deduplicación de codigoPAF](../rules/deduplicacion_codigo_paf.md).
