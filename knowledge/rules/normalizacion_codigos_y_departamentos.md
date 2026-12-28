---
type: Rule
title: Regla de Normalización de Códigos, Departamentos y Textos
description: Procedimiento reproducible de recorte de espacios, corrección ortográfica de Potosí, descomposición
  de tipoEntidad y exclusión de HTML crudo.
tags:
- TLP:CLEAR
- regla
- normalizacion
- calidad
status: draft
generated:
  by: asfidigital-odkn/0.1.0
  at: '2026-04-04T00:00:00Z'
sources:
- id: ds-paf
  resource: /datasets/puntos_atencion.md
  title: Dataset puntos_atencion
- id: ds-ent
  resource: /datasets/entidades_mercado.md
  title: Dataset entidades_mercado
x-odkn:
  relations:
  - predicate: skos:related
    path: /datasets/puntos_atencion.md
  - predicate: skos:related
    path: /datasets/entidades_mercado.md
  - predicate: skos:related
    path: /variables/ctipo_sucursal.md
  - predicate: skos:related
    path: /variables/tipo_entidad_codigo.md
---

# Regla de Normalización de Códigos, Departamentos y Textos

Esta regla estandariza los atributos textuales y codificados de [puntos_atencion](../datasets/puntos_atencion.md)[^ds-paf] y [entidades_mercado](../datasets/entidades_mercado.md)[^ds-ent] manteniendo trazabilidad completa respecto de los archivos inmutables en `data/raw/`.

## Transformaciones Deterministas

- **Recorte de espacios finales:** limpieza de `ctipoSucursal` (`11,814` filas), `tentidadSigla` (`16` filas) y `entidades_mercado.sigla` (`19` filas).
- **Normalización ortográfica departamental:** reemplazo de `"Potosi"` por `"Potosí"` en `602` filas preservando la columna original `departamento_raw`.
- **Descomposición tipada de `tipoEntidad`:** extracción segura vía `ast.literal_eval()` de los 5 atributos tipados (`tipo_entidad_codigo`, `centidad_tipo`, `tipo_entidad_nombre`, `tipo_entidad_estado`, `tipo_entidad_vigente`) en `344` entidades.
- **Higiene de codificación y exclusión de HTML:** remoción del campo `contenidoHTML` de las salidas procesadas (eliminando `3,986` saltos CRLF embebidos) conservando `html_direccion`, `html_telefono`, `html_horarios_json` y `slug_paf` en CSV UTF-8 sin BOM con terminación LF.
