---
type: Variable
title: 'Variable: longitud'
description: Longitud geográfica WGS84 reconciliada del punto de atención financiera tras la auditoría
  de signos invertidos.
resource: /datasets/puntos_atencion.schema.json#/fields/longitud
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

# Variable: `longitud`

Coordenada de longitud en grados decimales WGS84 declarada en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Relación con el Valor Crudo y las Banderas de Calidad

- Se empareja siempre con `longitud_raw`, [coordenada_reparada](coordenada_reparada.md) y [coordenada_fuera_bolivia](coordenada_fuera_bolivia.md) según la regla de [reconciliación de coordenadas en Bolivia](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo].
- Los `11,807` puntos con `coordenada_fuera_bolivia = false` se ubican estrictamente dentro de la caja delimitadora de Bolivia (`[-70.0, -57.0]` en longitud).
