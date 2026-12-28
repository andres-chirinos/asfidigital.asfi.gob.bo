---
type: API Endpoint
title: API Pública de Búsqueda de Puntos de Atención (ASFI Digital)
description: Servicio REST de solo lectura de ASFI Digital Bolivia que expone los catálogos de entidades
  financieras supervisadas, tipos de punto de atención y búsqueda de puntos de atención financiera por
  departamento, entidad y grupo.
tags:
- TLP:CLEAR
- asfi
- api
- openapi
- rest
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: asfi-portal
  resource: https://asfidigital.asfi.gob.bo/
  title: Portal público ASFI Digital Bolivia
- id: openapi-spec
  resource: /services/asfidigital_api.openapi.yaml
  title: Especificación OpenAPI 3.1.0 de ASFI Digital API
x-odkn:
  labels:
    es: API Pública de Búsqueda de Puntos de Atención (ASFI Digital)
    en: ASFI Digital Public Financial Access Points Search API
  coverage:
    spatial_bbox:
    - -69.64
    - -22.9
    - -57.45
    - -9.67
  contracts:
  - path: /services/asfidigital_api.openapi.yaml
    sha256: ccd9d6fca4c10dc7be246c5c3fbdc2b40361ada067c6198fbee110e1c337ee2b
    standard: openapi/3.1.0
    format: yaml
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /datasets/puntos_atencion.md
  - predicate: skos:related
    path: /datasets/entidades_mercado.md
  - predicate: skos:related
    path: /datasets/tipos_punto_atencion.md
  - predicate: skos:related
    path: /rules/deduplicacion_codigo_paf.md
---

# API Pública de Búsqueda de Puntos de Atención (ASFI Digital)

Servicio HTTP REST de solo lectura operado por la Autoridad de Supervisión del Sistema Financiero (ASFI) como backend del portal público ASFI Digital[^asfi-portal].

## Operación y Seguridad

- **Endpoints expuestos** sobre `https://asfidigitalapi.asfi.gob.bo`:
  - `GET /api/v1/entidadesMercado` — catálogo de [entidades financieras supervisadas](../datasets/entidades_mercado.md).
  - `GET /api/v1/puntosAtencion/tipos` — catálogo de [grupos y subtipos de punto de atención](../datasets/tipos_punto_atencion.md).
  - `GET /api/v1/puntosAtencion/busqueda/{cod_departamento}/{cod_entidad}/{cgrupo}` — búsqueda de [puntos de atención financiera](../datasets/puntos_atencion.md).
- **Autenticación:** cabecera HTTP `apikey` provista en tiempo de ejecución mediante la variable de entorno `ASFI_API_KEY` (nunca embebida en el repositorio ni en contratos).
- **Política de extracción cortés:** el cliente reproducible ejecuta consultas secuenciales (`concurrency=1`) con espera de `0.35s` entre peticiones, caché local de respuestas JSON y reintentos con retroceso exponencial respetando `Retry-After`.
- **Comportamiento conocido de respuesta:** los endpoints pueden devolver un arreglo JSON directo o un objeto envolvente `{ "content": [...] }`, y el endpoint de búsqueda ocasionalmente incluye registros cuyo `codigoEntidad` o `cgrupo` difiere de los parámetros de ruta consultados. Este comportamiento se documenta y resuelve determinísticamente mediante la regla de [deduplicación por clave compuesta](../rules/deduplicacion_codigo_paf.md).

## Contrato OpenAPI 3.1.0

Las tres operaciones `GET`, parámetros de ruta, códigos de respuesta y esquemas locales (`TipoEntidadAPIObject`, `EntidadMercadoAPIItem`, `TipoPuntoAtencionAPIItem` y `PuntoAtencionAPIItem`) se encuentran especificados en [asfidigital_api.openapi.yaml](asfidigital_api.openapi.yaml)[^openapi-spec].
