---
type: Variable
title: 'Variable: codigoEntidad'
description: Identificador oficial de la entidad financiera supervisada titular del punto de atención
  financiera.
resource: /datasets/puntos_atencion.schema.json#/fields/codigoEntidad
tags:
- TLP:CLEAR
- variable
- entidad
- clave-foranea
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: schema-paf
  resource: /datasets/puntos_atencion.schema.json
  title: Esquema tabular de puntos_atencion
- id: ds-ent
  resource: /datasets/entidades_mercado.md
  title: Dataset entidades_mercado
x-odkn:
  relations:
  - predicate: skos:related
    path: /datasets/entidades_mercado.md
  - predicate: skos:related
    path: /rules/deduplicacion_codigo_paf.md
---

# Variable: `codigoEntidad`

Clave foránea hacia `codEntidad` del catálogo [entidades del mercado](../datasets/entidades_mercado.md)[^ds-ent], definida en [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Semántica y Prevalencia

Representa la entidad financiera oficialmente propietaria del PAF en el payload nativo de ASFI y prevalece sobre el parámetro de consulta `cod_entidad` durante la [deduplicación de codigoPAF](../rules/deduplicacion_codigo_paf.md). En el corte actual participan `282` entidades distintas de un padrón de `344` supervisadas.
