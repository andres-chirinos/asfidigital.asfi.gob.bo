---
type: Classification
title: Grupos Funcionales de Puntos de Atención (ASFI)
description: Clasificación superior de 7 grupos funcionales de puntos de atención financiera definidos
  por la ASFI (AF, AM, CA, OC, OE, SU, VC).
resource: /classifications/grupos_paf.csv
tags:
- TLP:CLEAR
- clasificacion
- grupos-paf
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
    es: Grupos Funcionales de Puntos de Atención (ASFI)
    en: Functional Groups of Financial Access Points (ASFI)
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
  - path: /classifications/grupos_paf.schema.json
    sha256: 8ac53b68a8e182b4cb96b3302068fe87200dc72abda884d88c262692ee77ad50
    standard: tableschema/2.0
    format: json
  distributions:
  - path: /classifications/grupos_paf.csv
    sha256: f393225d64054eb8abfdf2588379a389b1f722b302d3b9b8b03503c5e9732785
    media_type: text/csv
    format: csv
    byte_size: 260
  lineage:
  - relation: prov:wasDerivedFrom
    path: /datasets/tipos_punto_atencion.md
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:narrower
    path: /classifications/tipos_paf.md
  - predicate: skos:related
    path: /variables/cgrupo.md
---

# Grupos Funcionales de Puntos de Atención (ASFI)

Nivel jerárquico superior ([grupos_paf.csv](grupos_paf.csv)) que agrupa a los puntos de atención financiera en `7` códigos funcionales oficiales (`AF`, `AM`, `CA`, `OC`, `OE`, `SU`, `VC`) derivados de [tipos de punto de atención](../datasets/tipos_punto_atencion.md)[^tipos-ds].

## Estructura y Contrato

- Cada grupo funcional agrega uno o más subtipos declarados en la clasificación hija [subtipos PAF](tipos_paf.md).
- Este código coincide con el parámetro `cgrupo` de la [API pública ASFI Digital](../services/asfidigital_api.md) y gobierna la variable [cgrupo](../variables/cgrupo.md).
- Contrato tabular en [grupos_paf.schema.json](grupos_paf.schema.json) y [datapackage.yaml](datapackage.yaml)[^cls-dp].
