---
type: Variable
title: 'Variable: tipo_entidad_codigo'
description: Código alfanumérico oficial del tipo de entidad financiera supervisada (T001 a T077) conforme
  a tipos_entidad.
resource: /datasets/entidades_mercado.schema.json#/fields/tipo_entidad_codigo
tags:
- TLP:CLEAR
- variable
- tipos-entidad
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: schema-ent
  resource: /datasets/entidades_mercado.schema.json
  title: Esquema tabular de entidades_mercado
- id: cls-te
  resource: /classifications/tipos_entidad.md
  title: Clasificación tipos_entidad
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/tipos_entidad.md
  - predicate: skos:exactMatch
    path: /classifications/tipos_entidad.md
  - predicate: skos:related
    path: /rules/normalizacion_codigos_y_departamentos.md
---

# Variable: `tipo_entidad_codigo`

Código tipológico alfanumérico (`T001` a `T077`) definido en [entidades_mercado.schema.json](../datasets/entidades_mercado.schema.json)[^schema-ent] y alineado de manera exacta con la clasificación [tipos de entidad](../classifications/tipos_entidad.md)[^cls-te].

## Extracción Determinista

Se obtiene al descomponer el campo compuesto `tipoEntidad` del archivo crudo mediante evaluación segura de literales Python según la regla de [normalización de códigos y departamentos](../rules/normalizacion_codigos_y_departamentos.md), eliminando la necesidad de parsear diccionarios embebidos en tiempo de consulta.
