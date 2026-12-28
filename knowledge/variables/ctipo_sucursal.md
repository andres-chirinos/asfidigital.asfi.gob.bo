---
type: Variable
title: 'Variable: ctipoSucursal'
description: Código normalizado de subtipo de punto de atención financiera (C01 a S20) conforme a la clasificación
  tipos_paf.
resource: /datasets/puntos_atencion.schema.json#/fields/ctipoSucursal
tags:
- TLP:CLEAR
- variable
- tipos-paf
- normalizacion
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: schema-paf
  resource: /datasets/puntos_atencion.schema.json
  title: Esquema tabular de puntos_atencion
- id: cls-tipos
  resource: /classifications/tipos_paf.md
  title: Clasificación tipos_paf
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/tipos_paf.md
  - predicate: skos:exactMatch
    path: /classifications/tipos_paf.md
  - predicate: skos:related
    path: /rules/normalizacion_codigos_y_departamentos.md
---

# Variable: `ctipoSucursal`

Código de subtipo de punto de atención financiera declarado en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf] y gobernado por la clasificación [subtipos PAF](../classifications/tipos_paf.md)[^cls-tipos].

## Normalización Aplicada

En los datos crudos de ASFI, este campo incluye espacios en blanco al final (por ejemplo `"S05 "`). La transformación aplica recorte sistemático (`strip()`) en todas las filas conforme a la regla de [normalización de códigos y departamentos](../rules/normalizacion_codigos_y_departamentos.md), garantizando coincidencia exacta con `tipos_punto_atencion.ccodigo`.
