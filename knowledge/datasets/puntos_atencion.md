---
type: Dataset
title: Puntos de Atención Financiera (PAF) de Bolivia
description: Directorio georreferenciado y reconciliado de 11,814 puntos de atención financiera supervisados
  por la ASFI en Bolivia.
tags:
- TLP:CLEAR
- asfi
- bolivia
- paf
- inclusion-financiera
- geoespacial
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: asfi-portal
  resource: https://asfidigital.asfi.gob.bo/
  title: Portal ASFI Digital — Ubicación de Puntos de Atención Financiera
- id: dp-datasets
  resource: /datasets/datapackage.yaml
  title: Frictionless Data Package v2.0 de ASFI Digital Bolivia
- id: odcs-paf
  resource: /datasets/puntos_atencion.odcs.yaml
  title: Contrato ODCS v3.2.0 de puntos_atencion
x-odkn:
  labels:
    es: Puntos de Atención Financiera (PAF) de Bolivia
    en: Financial Service Access Points (PAF) of Bolivia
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
  - path: /datasets/puntos_atencion.schema.json
    sha256: 60fe5c79e31420ed14a28dee5fe00c2d33f3201c1b1052c2b8c01872aae51692
    standard: tableschema/2.0
    format: json
  - path: /datasets/puntos_atencion.odcs.yaml
    sha256: 69d395488aa3a4d922056f5dceb47fe64c7d6d3c4dbdf4493b80bf08668cbb42
    standard: odcs/3.2.0
    format: yaml
  distributions:
  - path: /datasets/puntos_atencion.csv
    ref: https://raw.githubusercontent.com/andres-chirinos/asfidigital.asfi.gob.bo/main/data/processed/puntos_atencion.csv
    sha256: f5b8e2904d548384cbba3fec07668c1eaba629e79923c17dee2618d27391b476
    media_type: text/csv
    format: csv
    byte_size: 6659097
  - ref: https://raw.githubusercontent.com/andres-chirinos/asfidigital.asfi.gob.bo/main/data/processed/puntos_atencion.parquet
    sha256: 3879c8455ab697df8d677cfd82b434de0f302dc8cfac927ae89a3d54e9be6912
    media_type: application/vnd.apache.parquet
    format: parquet
    byte_size: 1303983
  - ref: https://raw.githubusercontent.com/andres-chirinos/asfidigital.asfi.gob.bo/main/data/processed/puntos_atencion.geojson
    sha256: 7a4a48999bf6662cf8053fbd79d6de236c1cee36d9414709d612ace409f9ce6d
    media_type: application/geo+json
    format: geojson
    byte_size: 10505639
  lineage:
  - relation: prov:wasDerivedFrom
    path: /services/asfidigital_api.md
  - relation: prov:used
    path: /datasets/entidades_mercado.md
  - relation: prov:used
    path: /datasets/tipos_punto_atencion.md
  - relation: prov:wasGeneratedBy
    ref: https://github.com/andres-chirinos/asfidigital.asfi.gob.bo
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /classifications/departamentos_asfi.md
  - predicate: skos:related
    path: /classifications/grupos_paf.md
  - predicate: skos:related
    path: /classifications/tipos_paf.md
  - predicate: skos:related
    path: /rules/deduplicacion_codigo_paf.md
  - predicate: skos:related
    path: /rules/reconciliacion_coordenadas_bolivia.md
  - predicate: skos:related
    path: /rules/normalizacion_codigos_y_departamentos.md
---

# Puntos de Atención Financiera (PAF) de Bolivia

Este conjunto documenta el inventario consolidado de puntos de atención financiera (oficinas centrales, sucursales, agencias, corresponsales y cajeros automáticos) supervisados por la Autoridad de Supervisión del Sistema Financiero (ASFI) en el Estado Plurinacional de Bolivia[^asfi-portal]. El corte de referencia (2026-04-04) abarca modificaciones registradas entre `2011-10-13T16:01:00Z` y `2026-04-02T22:34:38Z`.

## Alcance y Reconciliación Auditable

A partir de los `11,828` registros crudos extraídos del [servicio API de ASFI Digital](../services/asfidigital_api.md), el proceso reproducible genera `11,814` registros únicos sin borrados silenciosos:

- **Deduplicación compuesta:** se resuelven `14` duplicados de `codigoPAF` aplicando la regla de [deduplicación por clave compuesta](../rules/deduplicacion_codigo_paf.md) (`0` empates).
- **Calidad geoespacial:** `11,774` puntos cuentan con coordenadas nativas válidas en Bolivia, `33` presentan inversión determinista de signos reparada (`coordenada_reparada`) y `7` permanecen en cuarentena geoespacial (`coordenada_fuera_bolivia`), conservando `11,807` puntos mapeables en la distribución GeoJSON según la regla de [reconciliación de coordenadas](../rules/reconciliacion_coordenadas_bolivia.md).
- **Normalización textual y limpieza:** se recortan espacios finales en `ctipoSucursal` (`11,814` filas) y `tentidadSigla` (`16` filas), se corrige `"Potosi"` a `"Potosí"` (`602` filas preservando `departamento_raw`) y se excluye el bloque crudo `contenidoHTML` manteniendo los campos estructurados de dirección, teléfono y horarios conforme a la regla de [normalización de códigos y departamentos](../rules/normalizacion_codigos_y_departamentos.md).

## Contratos Técnicos y Semántica

El esquema completo de columnas, tipos de datos, obligatoriedad y claves foráneas se declara exclusivamente en los contratos de Plano 0: [esquema tabular Frictionless](puntos_atencion.schema.json), [paquete de datos](datapackage.yaml)[^dp-datasets] y [contrato ODCS v3.2.0](puntos_atencion.odcs.yaml)[^odcs-paf]. Las variables de mayor relevancia semántica están documentadas en el [índice de variables](../variables/index.md), y la armonización territorial hacia `datos-bo/ine-dpa` se realiza mediante el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md).

## Cómputos y Catálogos Relacionados

- Catálogos enlazados: [entidades del mercado](entidades_mercado.md), [tipos de punto de atención](tipos_punto_atencion.md), [departamentos ASFI](../classifications/departamentos_asfi.md), [grupos PAF](../classifications/grupos_paf.md) y [subtipos PAF](../classifications/tipos_paf.md).
- Consultas analíticas en DuckDB: [cobertura departamental INE](../computations/cobertura_paf_por_departamento_ine.md), [concentración de entidades por tipo](../computations/concentracion_entidades_por_tipo.md) y [auditoría de calidad geoespacial](../computations/auditoria_calidad_geoespacial.md).
