---
type: Rule
title: Regla de Correspondencia Departamental ASFI a INE-DPA
description: Norma de correspondencia biyectiva 1:1 entre los códigos departamentales ASFI (1..9) y la
  División Político-Administrativa INE-DPA (01..09).
tags:
- TLP:CLEAR
- regla
- crosswalk
- ine-dpa
- departamentos
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: cw-ine
  resource: /crosswalks/departamentos_asfi_to_ine_dpa.md
  title: Crosswalk departamentos_asfi_to_ine_dpa
- id: cls-dep
  resource: /classifications/departamentos_asfi.md
  title: Clasificación departamentos_asfi
- id: ine-dpa
  resource: https://datos.bo/bundles/ine-dpa/departamentos
  title: datos-bo/ine-dpa — Departamentos de Bolivia
x-odkn:
  relations:
  - predicate: skos:related
    ref: wd:Q750
  - predicate: skos:related
    path: /crosswalks/departamentos_asfi_to_ine_dpa.md
  - predicate: skos:related
    path: /classifications/departamentos_asfi.md
  - predicate: skos:related
    path: /variables/cod_departamento.md
  - predicate: skos:related
    ref: ine-dpa:departamentos
---

# Regla de Correspondencia Departamental ASFI a INE-DPA

Define la correspondencia oficial aplicada en el [crosswalk ASFI a INE-DPA](../crosswalks/departamentos_asfi_to_ine_dpa.md)[^cw-ine] para traducir la codificación territorial de ASFI Digital[^cls-dep] al estándar nacional `datos-bo/ine-dpa`[^ine-dpa].

## Especificación de la Correspondencia

- **Regla de mapeo (`1:1`):** los 9 códigos departamentales ASFI (`"1"` a `"9"`) siguen el mismo orden administrativo histórico que los códigos de dos dígitos del INE (`"01"` Chuquisaca a `"09"` Pando), correspondiendo a relleno con cero a la izquierda (`LPAD(source_code, 2, '0')`).
- **Vigencia semiabierta:** cada correspondencia inicia en `2011-10-13` (primer registro de modificación observado en el corte ASFI) con `valid_to` vacío.
- **Identificadores Wikidata corregidos:** valida `Q235110` para Chuquisaca (`1` -> `01`) y `Q235106` para Santa Cruz (`7` -> `07`), corrigiendo el duplicado heredado de `mesh.yml`.
- **Seguridad de unión (`strict`):** todo cómputo SQL debe cargar ambos CSV con `all_varchar=true` y unir mediante `LEFT JOIN`, preservando explícitamente cualquier eventual código `1:0` o no mapeado bajo una etiqueta `UNMAPPED`.
