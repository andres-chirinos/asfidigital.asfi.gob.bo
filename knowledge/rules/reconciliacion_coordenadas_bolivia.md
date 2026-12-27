---
type: Rule
title: Regla de Reconciliación y Cuarentena Geoespacial (Bolivia)
description: Política auditable de preservación de coordenadas crudas, reparación determinista de signos
  invertidos y cuarentena de puntos fuera de Bolivia.
tags:
- TLP:CLEAR
- regla
- calidad
- geoespacial
- bolivia
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: ds-paf
  resource: /datasets/puntos_atencion.md
  title: Dataset puntos_atencion
- id: var-rep
  resource: /variables/coordenada_reparada.md
  title: Variable coordenada_reparada
- id: var-out
  resource: /variables/coordenada_fuera_bolivia.md
  title: Variable coordenada_fuera_bolivia
x-odkn:
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /datasets/puntos_atencion.md
  - predicate: skos:related
    path: /variables/latitud.md
  - predicate: skos:related
    path: /variables/longitud.md
  - predicate: skos:related
    path: /variables/coordenada_reparada.md
  - predicate: skos:related
    path: /variables/coordenada_fuera_bolivia.md
---

# Regla de Reconciliación y Cuarentena Geoespacial (Bolivia)

Todo punto de atención en [puntos de atención financiera](../datasets/puntos_atencion.md)[^ds-paf] preserva íntegras sus coordenadas originales (`latitud_raw`, `longitud_raw`) y se evalúa frente a la envolvente geográfica de Bolivia (`latitud in [-23.0, -9.5]`, `longitud in [-70.0, -57.0]`, WGS84).

## Reglas de Clasificación

1. **Coordenada nativa válida (`11,774` filas):** `(latitud_raw, longitud_raw)` cae dentro de la envolvente; se conserva intacta con `coordenada_reparada = false` y `coordenada_fuera_bolivia = false`.
2. **Reparación determinista de signos (`33` filas):** cuando `(latitud_raw, longitud_raw)` cae fuera de Bolivia pero `(-latitud_raw, -longitud_raw)` cae dentro de la envolvente, se asignan los signos negativos correspondientes y se activa [coordenada_reparada](../variables/coordenada_reparada.md) (`true`)[^var-rep].
3. **Cuarentena geoespacial sin borrado (`7` filas):** cuando ni `(lat, lon)` ni `(-lat, -lon)` pertenecen a Bolivia (`17885`, `19355`, `21218`, `21646`, `34102`, `37085`, `37089`), la fila se conserva en CSV y Parquet con [coordenada_fuera_bolivia](../variables/coordenada_fuera_bolivia.md) (`true`)[^var-out] y se excluye de la capa cartográfica GeoJSON (`11,807` geometrías mapeables).
