---
type: Dataset
title: Entidades Financieras Supervisadas de Bolivia
description: Padrón reconciliado de 344 entidades financieras supervisadas por la ASFI con clasificación
  tipada en 18 tipos de entidad.
tags:
- TLP:CLEAR
- asfi
- bolivia
- entidades-financieras
- supervision
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: asfi-portal
  resource: https://asfidigital.asfi.gob.bo/
  title: Portal ASFI Digital — Entidades del Mercado Financiero
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Frictionless Data Package v2.0 de ASFI Digital Bolivia
- id: odcs-entidades
  resource: /datasets/entidades_mercado.odcs.yaml
  title: Contrato ODCS v3.2.0 de entidades_mercado
x-odkn:
  labels:
    es: Entidades Financieras Supervisadas de Bolivia
    en: Supervised Financial Entities of Bolivia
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
  - path: /datasets/entidades_mercado.schema.json
    sha256: ce6bed6a615f36325e77e2669cfe782b9d52b4bfe9ca04423cc9425c0344d0c1
    standard: tableschema/2.0
    format: json
  - path: /datasets/entidades_mercado.odcs.yaml
    sha256: ecd0a8fd6576e3d245f3b59f6cd2d101cbfac83083d97d49c77d480de1a67d0c
    standard: odcs/3.2.0
    format: yaml
  distributions:
  - path: /datasets/entidades_mercado.csv
    ref: https://raw.githubusercontent.com/andres-chirinos/asfidigital.asfi.gob.bo/main/data/processed/entidades_mercado.csv
    sha256: 07881abc08429e60c05b069c8bd0d531fa4badafc7ef89e28137685e0bf61e9c
    media_type: text/csv
    format: csv
    byte_size: 30400
  - ref: https://raw.githubusercontent.com/andres-chirinos/asfidigital.asfi.gob.bo/main/data/processed/entidades_mercado.parquet
    sha256: 5dc357f110eeefdaf6759e67a8860e0aa75729c9bc881113e30164df9b4bd63c
    media_type: application/vnd.apache.parquet
    format: parquet
    byte_size: 11485
  lineage:
  - relation: prov:wasDerivedFrom
    path: /services/asfidigital_api.md
  - relation: prov:wasGeneratedBy
    ref: https://github.com/andres-chirinos/asfidigital.asfi.gob.bo
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /classifications/tipos_entidad.md
  - predicate: skos:related
    path: /datasets/puntos_atencion.md
  - predicate: skos:related
    path: /rules/normalizacion_codigos_y_departamentos.md
---

# Entidades Financieras Supervisadas de Bolivia

Este catálogo reúne `344` entidades financieras supervisadas registradas en ASFI Digital[^asfi-portal], abarcando `18` categorías institucionales (`T001` a `T077`). Constituye la tabla maestra de entidades a la que hace referencia [puntos de atención financiera](puntos_atencion.md) mediante `codigoEntidad`.

## Notas Metodológicas

- **Descomposición tipada:** el campo crudo `tipoEntidad` (diccionario serializado en texto Python) se descompone en columnas estructuradas (`tipo_entidad_codigo`, `centidad_tipo`, `tipo_entidad_nombre`, `tipo_entidad_estado`, `tipo_entidad_vigente`) sin pérdida de información, según la regla de [normalización de códigos y departamentos](../rules/normalizacion_codigos_y_departamentos.md).
- **Cobertura física asimétrica:** del total de `344` entidades supervisadas, `282` registran al menos un punto de atención en el corte vigente y `62` carecen de puntos físicos propios (incluyendo tipos sin PAF: `T028`, `T076`, `T077`). Por esta razón, los agregados analíticos como [concentración de entidades por tipo](../computations/concentracion_entidades_por_tipo.md) emplean `LEFT JOIN` para no descartar entidades sin PAF.
- **Limpieza de siglas:** se normalizaron espacios finales en `19` siglas institucionales.

## Contratos de Plano 0

La definición completa de atributos y restricciones reside en [el esquema tabular](entidades_mercado.schema.json), [el paquete Frictionless](datapackage.yaml)[^dp-datasets] y [el contrato ODCS v3.2.0](entidades_mercado.odcs.yaml)[^odcs-entidades]. Véase también la clasificación de [tipos de entidad](../classifications/tipos_entidad.md) y la variable [tipo_entidad_codigo](../variables/tipo_entidad_codigo.md).
