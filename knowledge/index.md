---
okf_version: '0.3'
title: Puntos de Atención y Entidades Financieras de Bolivia (ASFI Digital)
description: Paquete ODKN v0.4 / OKF v0.3 del catálogo de entidades financieras supervisadas y puntos
  de atención financiera (PAF) de Bolivia publicados por la ASFI.
license: CC-BY-4.0
x-odkn:
  base_uri: https://www.andreschirinos.com/asfidigital.asfi.gob.bo/knowledge/
  tlp_ceiling: TLP:CLEAR
  trust_policy: gradual
  prefixes:
    asfi: https://www.andreschirinos.com/asfidigital.asfi.gob.bo/knowledge/
    ine-dpa: https://datos.bo/bundles/ine-dpa/
    dct: http://purl.org/dc/terms/
    dcat: http://www.w3.org/ns/dcat#
    skos: http://www.w3.org/2004/02/skos/core#
    prov: http://www.w3.org/ns/prov#
    wd: http://www.wikidata.org/entity/
    schema: https://schema.org/
  type_map:
    Classification: data
    Crosswalk: data
    Variable: generic
    Rule: generic
---

# Puntos de Atención y Entidades Financieras de Bolivia (ASFI Digital)

Paquete abierto de conocimiento en formato **ODKN v0.4 / OKF v0.3** (`TLP:CLEAR`, licencia `CC-BY-4.0`, estado inicial `draft`) construido a partir de los datos públicos publicados por la Autoridad de Supervisión del Sistema Financiero (ASFI) de Bolivia (`2011-10-13T16:01:00Z` a `2026-04-02T22:34:38Z`).

## Navegación del Paquete

- [Datasets](datasets/index.md) — `puntos_atencion` (`11,814` PAFs), `entidades_mercado` (`344` entidades) y `tipos_punto_atencion` (`31` subtipos) con contratos Frictionless v2.0 y ODCS v3.2.0.
- [Servicios API](services/index.md) — especificación OpenAPI 3.1.0 de la API pública de búsqueda de ASFI Digital.
- [Clasificaciones](classifications/index.md) — catálogos canónicos de departamentos ASFI, tipos de entidad, grupos PAF y subtipos PAF.
- [Crosswalks](crosswalks/index.md) — correspondencia oficial `1:1` entre departamentos ASFI (`1..9`) y `datos-bo/ine-dpa` (`01..09`) con QIDs verificados de Wikidata.
- [Variables](variables/index.md) — diccionario selectivo de 10 variables clave enlazadas por fragmento de contrato y tabla de índice de esquemas sincronizada.
- [Reglas de Calidad](rules/index.md) — reglas auditables de deduplicación, reconciliación geoespacial, normalización y correspondencia territorial.
- [Cómputos](computations/index.md) — 3 consultas DuckDB reproducibles (`all_varchar=true`, preservación explícita `1:0`).
- [Registro de Cambios](log.md) — historial cronológico de construcción y curaduría.
