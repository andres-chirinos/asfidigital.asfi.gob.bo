---
type: Variable
title: 'Variable: coordenada_reparada'
description: Bandera booleana de auditoría que identifica 33 puntos cuya coordenada (+lat, +lon) fue reparada
  a (-lat, -lon).
resource: /datasets/puntos_atencion.schema.json#/fields/coordenada_reparada
tags:
- TLP:CLEAR
- variable
- calidad
- geoespacial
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
    path: /rules/reconciliacion_coordenadas_bolivia.md
  - predicate: skos:related
    path: /variables/latitud.md
  - predicate: skos:related
    path: /variables/longitud.md
---

# Variable: `coordenada_reparada`

Indicador booleano declarado en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf] que marca con `true` los registros sometidos a reparación determinista de signo hemisférico.

## Trazabilidad

Se activa únicamente cuando `(latitud_raw, longitud_raw)` cae fuera de Bolivia y `(-latitud_raw, -longitud_raw)` cae dentro de la caja delimitadora oficial, conforme a la regla de [reconciliación de coordenadas en Bolivia](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo]. En el corte actual registra exactamente `33` filas verdaderas.
