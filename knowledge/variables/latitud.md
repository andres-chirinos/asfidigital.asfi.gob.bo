---
type: Variable
title: 'Variable: latitud'
description: Latitud geográfica WGS84 reconciliada del punto de atención financiera tras la auditoría
  de signos invertidos.
resource: /datasets/puntos_atencion.schema.json#/fields/latitud
tags:
- TLP:CLEAR
- variable
- geoespacial
- coordenadas
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: schema-paf
  resource: /datasets/puntos_atencion.schema.json
  title: Esquema tabular de puntos_atencion
- id: regla-geo
  resource: /rules/reconciliacion_coordenadas_bolivia.md
  title: Regla de reconciliación de coordenadas en Bolivia
x-odkn:
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /rules/reconciliacion_coordenadas_bolivia.md
  - predicate: skos:related
    path: /variables/coordenada_reparada.md
---

# Variable: `latitud`

Coordenada de latitud en grados decimales WGS84 declarada en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Relación con el Valor Crudo y las Banderas de Calidad

- Para `33` registros con signos invertidos `(+lat, +lon)` detectados dentro del territorio boliviano, almacena `-latitud_raw` y marca [coordenada_reparada](coordenada_reparada.md) como verdadera.
- Para `7` registros en cuarentena (`coordenada_fuera_bolivia = true`), conserva el valor original sin invención de coordenadas y debe filtrarse en visualizaciones cartográficas conforme a la regla de [reconciliación de coordenadas](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo].
