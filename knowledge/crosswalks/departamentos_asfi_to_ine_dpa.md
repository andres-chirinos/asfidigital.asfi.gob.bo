---
type: Crosswalk
title: 'Correspondencia Oficial de Departamentos: ASFI (1..9) a INE-DPA (01..09)'
description: Crosswalk oficial XKOS 1:1 que traduce la codificación departamental de un dígito de ASFI
  Digital hacia la División Político-Administrativa de Bolivia (datos-bo/ine-dpa).
resource: /crosswalks/departamentos_asfi_to_ine_dpa.csv
tags:
- TLP:CLEAR
- crosswalk
- xkos
- ine-dpa
- departamentos
- bolivia
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: asfi-deptos
  resource: /classifications/departamentos_asfi.md
  title: Clasificación de Departamentos de Bolivia (Codificación ASFI)
- id: ine-dpa-deptos
  resource: https://datos.bo/bundles/ine-dpa/departamentos
  title: datos-bo/ine-dpa — Departamentos de Bolivia (01..09)
- id: regla-cw
  resource: /rules/correspondencia_departamentos_asfi_ine_dpa.md
  title: Regla de correspondencia departamental ASFI a INE-DPA
- id: cw-dp
  resource: /crosswalks/datapackage.yaml
  title: Frictionless Data Package v2.0 de crosswalks ASFI
x-odkn:
  labels:
    es: 'Correspondencia Oficial de Departamentos: ASFI a INE-DPA'
    en: 'Official Department Crosswalk: ASFI (1..9) to INE-DPA (01..09)'
  coverage:
    temporal:
      start: '2011-10-13T00:00:00Z'
    spatial_bbox:
    - -69.64
    - -22.9
    - -57.45
    - -9.67
  metadata:
  - path: /crosswalks/datapackage.yaml
    sha256: a4e0a5f399301f18f705553e519c3a7d034937006532a236712fa01db3938983
    standard: datapackage/2.0
    format: yaml
    license: CC-BY-4.0
    publisher:
      name: Autoridad de Supervisión del Sistema Financiero (ASFI)
      ref: https://asfidigital.asfi.gob.bo/
  contracts:
  - path: /crosswalks/departamentos_asfi_to_ine_dpa.schema.json
    sha256: a7cf68384ff0c47f38e96f9d6f2519699768cc6d3679da722cda9dc0cc5b786e
    standard: tableschema/2.0
    format: json
  distributions:
  - path: /crosswalks/departamentos_asfi_to_ine_dpa.csv
    sha256: c2b5a49e144f76e147dafe97fc56911ea9ecf854be67f70d3f077c80a1c55449
    media_type: text/csv
    format: csv
    byte_size: 731
  lineage:
  - relation: prov:used
    path: /classifications/departamentos_asfi.md
  - relation: prov:used
    ref: ine-dpa:departamentos
  relations:
  - predicate: skos:exactMatch
    ref: ine-dpa:departamentos
  - predicate: skos:related
    path: /rules/correspondencia_departamentos_asfi_ine_dpa.md
  - predicate: skos:related
    ref: wd:Q750
---

# Correspondencia Oficial de Departamentos: ASFI (1..9) a INE-DPA (01..09)

Tabla de correspondencia independiente ([departamentos_asfi_to_ine_dpa.csv](departamentos_asfi_to_ine_dpa.csv)) que vincula de forma biyectiva (`1:1`) los códigos departamentales de un dígito utilizados por ASFI Digital[^asfi-deptos] con los códigos oficiales de dos dígitos (`01` a `09`) del paquete federado `datos-bo/ine-dpa`[^ine-dpa-deptos].

## Reglas de Integridad y Corrección Histórica de Wikidata

- **Intervalos y gobernanza:** cada fila declara vigencia semiabierta `[2011-10-13, )` y apunta mediante `rule_ref` a la regla de [correspondencia departamental ASFI a INE-DPA](../rules/correspondencia_departamentos_asfi_ine_dpa.md)[^regla-cw].
- **Corrección del error de `mesh.yml`:** el manifiesto heredado `mesh.yml` asignaba por error el identificador Wikidata de Santa Cruz (`Q235106`) tanto a Chuquisaca (`1`) como a Santa Cruz (`7`). En este paquete ODKN, la clasificación origen [departamentos ASFI](../classifications/departamentos_asfi.md) y este crosswalk corrigen definitivamente los QIDs verificados en Wikidata: **`Q235110` para Chuquisaca (`1` -> `01`)** y **`Q235106` para Santa Cruz (`7` -> `07`)**.
- **Seguridad en cruces DuckDB:** al consumir este archivo en SQL, léase siempre con `read_csv(..., header=true, all_varchar=true)` para preservar los ceros iniciales (`01`..`09`) y utilícese `LEFT JOIN` preservando explícitamente cualquier futura correspondencia `1:0`.

## Contrato de Plano 0

La definición formal de columnas, patrones y restricciones de la tabla de correspondencia se encuentra en [departamentos_asfi_to_ine_dpa.schema.json](departamentos_asfi_to_ine_dpa.schema.json) y [datapackage.yaml](datapackage.yaml)[^cw-dp].
