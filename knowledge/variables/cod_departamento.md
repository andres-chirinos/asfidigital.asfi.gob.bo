---
type: Variable
title: 'Variable: cod_departamento'
description: Código departamental ASFI de un dígito (1 a 9) almacenado como cadena para cruces deterministas
  con el crosswalk INE-DPA.
resource: /datasets/puntos_atencion.schema.json#/fields/cod_departamento
tags:
- TLP:CLEAR
- variable
- territorio
- departamentos
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: schema-paf
  resource: /datasets/puntos_atencion.schema.json
  title: Esquema tabular de puntos_atencion
- id: cw-ine
  resource: /crosswalks/departamentos_asfi_to_ine_dpa.md
  title: Crosswalk ASFI a INE-DPA
x-odkn:
  relations:
  - predicate: dct:conformsTo
    path: /classifications/departamentos_asfi.md
  - predicate: skos:exactMatch
    path: /classifications/departamentos_asfi.md
  - predicate: skos:closeMatch
    ref: ine-dpa:departamentos
  - predicate: skos:related
    path: /crosswalks/departamentos_asfi_to_ine_dpa.md
  - predicate: skos:related
    ref: wd:Q750
---

# Variable: `cod_departamento`

Identifica el departamento de Bolivia donde opera un punto de atención financiera mediante el código de un dígito (`"1"` a `"9"`) definido en [departamentos ASFI](../classifications/departamentos_asfi.md) y enlazado al campo del contrato [puntos_atencion.schema.json](../datasets/puntos_atencion.schema.json)[^schema-paf].

## Reglas de Interoperabilidad

- Se serializa como cadena de texto (`VARCHAR`) en CSV y Parquet para evitar conversiones implícitas de tipo al ejecutar cruces en DuckDB (`all_varchar=true`).
- Para integrar indicadores con `datos-bo/ine-dpa` (`"01"` a `"09"`), empléese exclusivamente el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md)[^cw-ine] y la regla de [correspondencia departamental](../rules/correspondencia_departamentos_asfi_ine_dpa.md).
