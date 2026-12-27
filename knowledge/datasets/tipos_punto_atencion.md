---
type: Dataset
title: Catálogo de Tipos de Punto de Atención Financiera
description: Catálogo normativo de 31 subtipos de puntos de atención financiera de ASFI organizados en
  7 grupos funcionales.
tags:
- TLP:CLEAR
- asfi
- bolivia
- catalogo
- tipos-paf
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: asfi-portal
  resource: https://asfidigital.asfi.gob.bo/
  title: Portal ASFI Digital — Catálogo de Tipos de Punto de Atención
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Frictionless Data Package v2.0 de ASFI Digital Bolivia
- id: odcs-tipos
  resource: /datasets/tipos_punto_atencion.odcs.yaml
  title: Contrato ODCS v3.2.0 de tipos_punto_atencion
x-odkn:
  labels:
    es: Catálogo de Tipos de Punto de Atención Financiera
    en: Catalog of Financial Service Access Point Types
  coverage:
    temporal:
      start: '2011-10-13T16:01:00Z'
      end: '2026-04-02T22:34:38Z'
    spatial_bbox:
    - -69.64
    - -22.9
    - -57.45
    - -9.67
  metadata:
  - path: /datasets/datapackage.yaml
    sha256: fffa31c6abd5b61772cd01b9575870788a40ffa77b3fa275ea52f4e611bd5ae6
    standard: datapackage/2.0
    format: yaml
    license: CC-BY-4.0
    publisher:
      name: Autoridad de Supervisión del Sistema Financiero (ASFI)
      ref: https://asfidigital.asfi.gob.bo/
  contracts:
  - path: /datasets/tipos_punto_atencion.schema.json
    sha256: 8a986d04b46dda8fc571a62c28498c89c74baaa7081c880be22e9ff9c5fd81d0
    standard: tableschema/2.0
    format: json
  - path: /datasets/tipos_punto_atencion.odcs.yaml
    sha256: 3198e574f83effa5bd7b5f9ac0ec8559f0d2d6d29ae55af1d2e71e4bfabe25bf
    standard: odcs/3.2.0
    format: yaml
  distributions:
  - path: /datasets/tipos_punto_atencion.csv
    ref: https://raw.githubusercontent.com/andres-chirinos/asfidigital.asfi.gob.bo/main/data/processed/tipos_punto_atencion.csv
    sha256: 5af3f2a6b82f2b5996b85f6d75ec2c5d2b31ada3cc887c4376e356b42fa9c758
    media_type: text/csv
    format: csv
    byte_size: 2961
  - ref: https://raw.githubusercontent.com/andres-chirinos/asfidigital.asfi.gob.bo/main/data/processed/tipos_punto_atencion.parquet
    sha256: 6a87a063574dfe0afdc691b8497692b17b54d8ede0a873a3effb9b388d8c82c6
    media_type: application/vnd.apache.parquet
    format: parquet
    byte_size: 2725
  lineage:
  - relation: prov:wasDerivedFrom
    path: /services/asfidigital_api.md
  - relation: prov:wasGeneratedBy
    ref: https://github.com/andres-chirinos/asfidigital.asfi.gob.bo
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /classifications/grupos_paf.md
  - predicate: skos:related
    path: /classifications/tipos_paf.md
  - predicate: skos:related
    path: /datasets/puntos_atencion.md
---

# Catálogo de Tipos de Punto de Atención Financiera

Este conjunto contiene `31` subtipos normativos de puntos de atención financiera definidos por ASFI[^asfi-portal] y su agrupación en `7` grupos funcionales (`AF`, `AM`, `CA`, `OC`, `OE`, `SU`, `VC`).

## Rol en la Integridad del Paquete

- Actúa como tabla de referencia autoritativa para validar la pertenencia `ctipoSucursal -> cgrupo` durante la [deduplicación por clave compuesta](../rules/deduplicacion_codigo_paf.md) de [puntos de atención financiera](puntos_atencion.md).
- De los `31` subtipos normativos, `23` presentan puntos activos en el corte 2026-04-04 y `8` (`C12`, `S06`, `S09`, `S11`, `S13`, `S15`, `S16`, `S19`) tienen conteo cero pero permanecen en el catálogo para preservar la completitud normativa.

## Contratos y Clasificaciones

El esquema técnico reside en [tipos_punto_atencion.schema.json](tipos_punto_atencion.schema.json), [datapackage.yaml](datapackage.yaml)[^dp-datasets] y [tipos_punto_atencion.odcs.yaml](tipos_punto_atencion.odcs.yaml)[^odcs-tipos]. Su vista de clasificación jerárquica está disponible en [grupos PAF](../classifications/grupos_paf.md) y [subtipos PAF](../classifications/tipos_paf.md).
