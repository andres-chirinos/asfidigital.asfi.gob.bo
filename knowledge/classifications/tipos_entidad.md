---
type: Classification
title: Tipos de Entidad Financiera Supervisada (ASFI)
description: Clasificación de 18 tipos de entidades financieras supervisadas por ASFI (T001 a T077) derivados
  del padrón de entidades.
resource: /classifications/tipos_entidad.csv
tags:
- TLP:CLEAR
- clasificacion
- tipos-entidad
- asfi
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: entidades-ds
  resource: /datasets/entidades_mercado.md
  title: Dataset entidades_mercado de ASFI Digital Bolivia
- id: cls-dp
  resource: /classifications/datapackage.yaml
  title: Frictionless Data Package v2.0 de clasificaciones ASFI
x-odkn:
  labels:
    es: Tipos de Entidad Financiera Supervisada (ASFI)
    en: Supervised Financial Entity Types (ASFI)
  metadata:
  - path: /classifications/datapackage.yaml
    sha256: b839487770b41df915f4e5aaa9439e1f3af2c698414dce8d3ed970f5b6959aae
    standard: datapackage/2.0
    format: yaml
    license: CC-BY-4.0
    publisher:
      name: Autoridad de Supervisión del Sistema Financiero (ASFI)
      ref: https://asfidigital.asfi.gob.bo/
  contracts:
  - path: /classifications/tipos_entidad.schema.json
    sha256: 129951d240a36952a4d1a51dcc653f2a0878793995cc11695a66bfff35170adf
    standard: tableschema/2.0
    format: json
  distributions:
  - path: /classifications/tipos_entidad.csv
    sha256: a36a3eaad2621b74308082ca141fc055b92af40ac41119ae31b9416f1867b45a
    media_type: text/csv
    format: csv
    byte_size: 1194
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/entidades_mercado.md
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /variables/tipo_entidad_codigo.md
---

# Tipos de Entidad Financiera Supervisada (ASFI)

Catálogo tabular externo ([tipos_entidad.csv](tipos_entidad.csv)) con `18` tipos de entidades financieras supervisadas vigentes (`T001` a `T077`) derivados determinísticamente del padrón [entidades_mercado](../datasets/entidades_mercado.md)[^entidades-ds].

## Uso Semántico y Contrato

- Vincula el código alfanumérico (`T001` a `T077`) con su identificador entero `centidad_tipo` utilizado en [puntos de atención financiera](../datasets/puntos_atencion.md).
- 3 categorías (`T028`, `T076`, `T077`) agrupan entidades supervisadas sin puntos físicos de atención propios; su presencia garantiza cobertura institucional completa.
- Esquema y metadatos en [tipos_entidad.schema.json](tipos_entidad.schema.json) y [datapackage.yaml](datapackage.yaml)[^cls-dp].
