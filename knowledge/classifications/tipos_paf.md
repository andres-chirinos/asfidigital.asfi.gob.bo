---
type: Classification
title: Subtipos de Punto de Atención Financiera (ASFI)
description: Clasificación detallada de 31 subtipos oficiales de puntos de atención financiera (C01 a
  S20) vinculados a su grupo funcional padre.
resource: /classifications/tipos_paf.csv
tags:
- TLP:CLEAR
- clasificacion
- tipos-paf
- asfi
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: tipos-ds
  resource: /datasets/tipos_punto_atencion.md
  title: Dataset tipos_punto_atencion de ASFI Digital Bolivia
- id: cls-dp
  resource: /classifications/datapackage.yaml
  title: Frictionless Data Package v2.0 de clasificaciones ASFI
x-odkn:
  labels:
    es: Subtipos de Punto de Atención Financiera (ASFI)
    en: Financial Access Point Subtypes (ASFI)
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
  - path: /classifications/tipos_paf.schema.json
    sha256: a8225678567128a31b6d06ffd8cb4b2c9a9147dfa9b022479c2c3407e146f235
    standard: tableschema/2.0
    format: json
  distributions:
  - path: /classifications/tipos_paf.csv
    sha256: c3a0d4ad24d403f8f32d768c9231403ea3edb7b0514c67a2ef0c71abcee22066
    media_type: text/csv
    format: csv
    byte_size: 2857
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/tipos_punto_atencion.md
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:broader
    path: /classifications/grupos_paf.md
  - predicate: skos:related
    path: /variables/ctipo_sucursal.md
---

# Subtipos de Punto de Atención Financiera (ASFI)

Nivel jerárquico detallado ([tipos_paf.csv](tipos_paf.csv)) con `31` códigos de subtipo de punto de atención financiera (`C01` a `S20`), derivados de [tipos de punto de atención](../datasets/tipos_punto_atencion.md)[^tipos-ds].

## Relación Jerárquica y Contrato

- Cada registro vincula `code` con `parent_code` perteneciente a [grupos PAF](grupos_paf.md), constituyendo la referencia oficial de la variable [ctipo_sucursal](../variables/ctipo_sucursal.md).
- Contrato tabular en [tipos_paf.schema.json](tipos_paf.schema.json) y [datapackage.yaml](datapackage.yaml)[^cls-dp].
