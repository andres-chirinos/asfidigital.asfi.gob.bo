---
type: Classification
title: Departamentos de Bolivia (Codificación ASFI)
description: Clasificación canónica de los 9 departamentos de Bolivia según la codificación numérica 1
  a 9 de ASFI Digital, enlazada con Wikidata e INE-DPA.
resource: /classifications/departamentos_asfi.csv
tags:
- TLP:CLEAR
- clasificacion
- departamentos
- bolivia
- asfi
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: asfi-portal
  resource: https://asfidigital.asfi.gob.bo/
  title: Portal ASFI Digital — Codificación departamental de búsqueda
- id: ine-dpa-deptos
  resource: https://datos.bo/bundles/ine-dpa/departamentos
  title: datos-bo/ine-dpa — Clasificación oficial de departamentos de Bolivia (01..09)
- id: cls-dp
  resource: /classifications/datapackage.yaml
  title: Frictionless Data Package v2.0 de clasificaciones ASFI
x-odkn:
  labels:
    es: Departamentos de Bolivia (Codificación ASFI)
    en: Departments of Bolivia (ASFI Coding)
  coverage:
    spatial_bbox:
    - -69.64
    - -22.9
    - -57.45
    - -9.67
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
  - path: /classifications/departamentos_asfi.schema.json
    sha256: 099e25de77f0e05b64c40d3af62d2d4ff65448bbc9bd41063851fe849b5fd783
    standard: tableschema/2.0
    format: json
  distributions:
  - path: /classifications/departamentos_asfi.csv
    sha256: bb82f96b35cb788600ad6d943d5967784935c449acd5dbc3b0dc0e4e5fa3d84f
    media_type: text/csv
    format: csv
    byte_size: 1130
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:relatedMatch
    ref: ine-dpa:departamentos
  - predicate: skos:related
    path: /crosswalks/departamentos_asfi_to_ine_dpa.md
---

# Departamentos de Bolivia (Codificación ASFI)

Clasificación externa en formato tabular ([departamentos_asfi.csv](departamentos_asfi.csv)) que define los 9 códigos departamentales de un dígito (`1` a `9`) empleados por la API de ASFI Digital[^asfi-portal] junto con sus equivalentes ISO 3166-2:BO, códigos INE-DPA (`01` a `09`)[^ine-dpa-deptos], capitales y URIs verificadas en Wikidata.

## Corrección de Identificadores Wikidata

A diferencia de la definición heredada anterior del repositorio (donde Chuquisaca repetía erróneamente el identificador de Santa Cruz `Q235106`), esta clasificación fija los QIDs verificados directamente contra Wikidata: **Chuquisaca (`1`) = `Q235110`** y **Santa Cruz (`7`) = `Q235106`**, junto con los identificadores verificados de los siete departamentos restantes.

## Vigencia, Contrato e Interoperabilidad

- Cada registro utiliza intervalos semiabiertos `[valid_from, valid_to)` iniciando en `2011-10-13` con `valid_to` vacío para códigos vigentes.
- El esquema técnico se declara en [departamentos_asfi.schema.json](departamentos_asfi.schema.json) y [datapackage.yaml](datapackage.yaml)[^cls-dp].
- Para cruces estrictos con otros paquetes del DataMesh boliviano (`datos-bo/ine-dpa`), utilícese el [crosswalk oficial ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md).
