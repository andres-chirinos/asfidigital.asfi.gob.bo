---
type: Variable
title: 'Variable: coordenada_fuera_bolivia'
description: Bandera booleana de cuarentena geoespacial para 7 puntos cuyas coordenadas permanecen fuera
  de Bolivia sin borrar filas.
resource: /datasets/puntos_atencion.schema.json#/fields/coordenada_fuera_bolivia
tags:
- TLP:CLEAR
- variable
- calidad
- geoespacial
- cuarentena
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

# Variable: `coordenada_fuera_bolivia`

Indicador booleano declarado en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf] que aísla en cuarentena geoespacial los puntos cuyas coordenadas reportadas por ASFI no corresponden al territorio de Bolivia ni admiten reparación por inversión de signos.

## Uso Analítico y Cartográfico

- En el corte vigente marca `7` puntos (`17885`, `19355`, `21218`, `21646`, `34102`, `37085`, `37089`), los cuales se conservan en las distribuciones tabulares (CSV y Parquet) para preservar la cuenta total de `11,814` PAFs y se excluyen de la capa cartográfica GeoJSON (`11,807` geometrías) conforme a la regla de [reconciliación de coordenadas en Bolivia](../rules/reconciliacion_coordenadas_bolivia.md)[^regla-geo].
