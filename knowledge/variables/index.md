# Variables

Variables clave enlazadas por fragmento de contrato (`#/fields/<columna>`) para documentar semántica de dominio, normalizaciones y vínculos de clasificación:

- [cod_departamento](cod_departamento.md)
- [codigoPAF](codigo_paf.md)
- [codigoEntidad](codigo_entidad.md)
- [ctipoSucursal](ctipo_sucursal.md)
- [cgrupo](cgrupo.md)
- [tipo_entidad_codigo](tipo_entidad_codigo.md)
- [latitud](latitud.md)
- [longitud](longitud.md)
- [coordenada_reparada](coordenada_reparada.md)
- [coordenada_fuera_bolivia](coordenada_fuera_bolivia.md)

## Schema Index

| Resource | Column | Type | Local Variable | Relation |
| :--- | :--- | :--- | :--- | :--- |
| `BusquedaPAFEnvelope` | `content` | `array` | — | — |
| `EntidadMercadoAPIItem` | `codEntidad` | `integer (int64)` | — | — |
| `EntidadMercadoAPIItem` | `codEnvio` | `string` | — | — |
| `EntidadMercadoAPIItem` | `estadoRegistro` | `string` | — | — |
| `EntidadMercadoAPIItem` | `razonSocial` | `string` | — | — |
| `EntidadMercadoAPIItem` | `sigla` | `string` | — | — |
| `EntidadMercadoAPIItem` | `tipoEntidad` | `object` | — | — |
| `EntidadesMercadoEnvelope` | `content` | `array` | — | — |
| `PuntoAtencionAPIItem` | `centidadTipo` | `integer (int64)` | — | — |
| `PuntoAtencionAPIItem` | `cgrupo` | `string` | — | — |
| `PuntoAtencionAPIItem` | `codigoEntidad` | `integer (int64)` | — | — |
| `PuntoAtencionAPIItem` | `codigoPAF` | `integer (int64)` | — | — |
| `PuntoAtencionAPIItem` | `contenidoHTML` | `string` | — | — |
| `PuntoAtencionAPIItem` | `ctipoSucursal` | `string` | — | — |
| `PuntoAtencionAPIItem` | `departamento` | `string` | — | — |
| `PuntoAtencionAPIItem` | `desGrupo` | `string` | — | — |
| `PuntoAtencionAPIItem` | `entidad` | `string` | — | — |
| `PuntoAtencionAPIItem` | `estado` | `boolean` | — | — |
| `PuntoAtencionAPIItem` | `fechaModificacion` | `string (date-time)` | — | — |
| `PuntoAtencionAPIItem` | `latitud` | `number (double)` | — | — |
| `PuntoAtencionAPIItem` | `longitud` | `number (double)` | — | — |
| `PuntoAtencionAPIItem` | `numeroSucursal` | `integer (int64)` | — | — |
| `PuntoAtencionAPIItem` | `tdescripcion` | `string` | — | — |
| `PuntoAtencionAPIItem` | `tentidadSigla` | `string` | — | — |
| `PuntoAtencionAPIItem` | `tipoPAF` | `string` | — | — |
| `TipoEntidadAPIObject` | `bvigente` | `boolean` | — | — |
| `TipoEntidadAPIObject` | `codTipo` | `string` | — | — |
| `TipoEntidadAPIObject` | `estadoRegistro` | `string` | — | — |
| `TipoEntidadAPIObject` | `nombre` | `string` | — | — |
| `TipoPuntoAtencionAPIItem` | `ccodigo` | `string` | — | — |
| `TipoPuntoAtencionAPIItem` | `cgrupo` | `string` | — | — |
| `TipoPuntoAtencionAPIItem` | `desGrupo` | `string` | — | — |
| `TipoPuntoAtencionAPIItem` | `tdescripcion` | `string` | — | — |
| `TipoPuntoAtencionAPIItem` | `tnombre` | `string` | — | — |
| `TiposPuntoAtencionEnvelope` | `content` | `array` | — | — |
| `departamentos_asfi` | `capital` | `string` | — | — |
| `departamentos_asfi` | `code` | `string` | — | — |
| `departamentos_asfi` | `ine_code` | `string` | — | — |
| `departamentos_asfi` | `iso_3166_2` | `string` | — | — |
| `departamentos_asfi` | `label` | `string` | — | — |
| `departamentos_asfi` | `notes` | `string` | — | — |
| `departamentos_asfi` | `sigla_ine` | `string` | — | — |
| `departamentos_asfi` | `valid_from` | `date` | — | — |
| `departamentos_asfi` | `valid_to` | `date` | — | — |
| `departamentos_asfi` | `wikidata_qid` | `string` | — | — |
| `departamentos_asfi` | `wikidata_uri` | `string` | — | — |
| `departamentos_asfi_to_ine_dpa` | `cardinality` | `string` | — | — |
| `departamentos_asfi_to_ine_dpa` | `rule_ref` | `string` | — | — |
| `departamentos_asfi_to_ine_dpa` | `source_code` | `string` | — | — |
| `departamentos_asfi_to_ine_dpa` | `target_code` | `string` | — | — |
| `departamentos_asfi_to_ine_dpa` | `valid_from` | `date` | — | — |
| `departamentos_asfi_to_ine_dpa` | `valid_to` | `date` | — | — |
| `entidades_mercado` | `centidad_tipo` | `integer` | — | — |
| `entidades_mercado` | `codEntidad` | `integer` | — | — |
| `entidades_mercado` | `codEnvio` | `string` | — | — |
| `entidades_mercado` | `estadoRegistro` | `string` | — | — |
| `entidades_mercado` | `razonSocial` | `string` | — | — |
| `entidades_mercado` | `sigla` | `string` | — | — |
| `entidades_mercado` | `tipo_entidad_codigo` | `string` | [tipo_entidad_codigo.md](tipo_entidad_codigo.md) | `dct:conformsTo` -> `/classifications/tipos_entidad.md`; `skos:exactMatch` -> `/classifications/tipos_entidad.md` |
| `entidades_mercado` | `tipo_entidad_estado` | `string` | — | — |
| `entidades_mercado` | `tipo_entidad_nombre` | `string` | — | — |
| `entidades_mercado` | `tipo_entidad_vigente` | `boolean` | — | — |
| `grupos_paf` | `code` | `string` | — | — |
| `grupos_paf` | `label` | `string` | — | — |
| `grupos_paf` | `notes` | `string` | — | — |
| `grupos_paf` | `valid_from` | `date` | — | — |
| `grupos_paf` | `valid_to` | `date` | — | — |
| `puntos_atencion` | `centidadTipo` | `integer` | — | — |
| `puntos_atencion` | `cgrupo` | `string` | [cgrupo.md](cgrupo.md) | `dct:conformsTo` -> `/classifications/grupos_paf.md`; `skos:exactMatch` -> `/classifications/grupos_paf.md` |
| `puntos_atencion` | `cod_departamento` | `string` | [cod_departamento.md](cod_departamento.md) | `dct:conformsTo` -> `/classifications/departamentos_asfi.md`; `skos:closeMatch` -> `ine-dpa:departamentos`; `skos:exactMatch` -> `/classifications/departamentos_asfi.md` |
| `puntos_atencion` | `codigoEntidad` | `integer` | [codigo_entidad.md](codigo_entidad.md) | — |
| `puntos_atencion` | `codigoPAF` | `integer` | [codigo_paf.md](codigo_paf.md) | — |
| `puntos_atencion` | `coordenada_fuera_bolivia` | `boolean` | [coordenada_fuera_bolivia.md](coordenada_fuera_bolivia.md) | — |
| `puntos_atencion` | `coordenada_reparada` | `boolean` | [coordenada_reparada.md](coordenada_reparada.md) | — |
| `puntos_atencion` | `ctipoSucursal` | `string` | [ctipo_sucursal.md](ctipo_sucursal.md) | `dct:conformsTo` -> `/classifications/tipos_paf.md`; `skos:exactMatch` -> `/classifications/tipos_paf.md` |
| `puntos_atencion` | `departamento` | `string` | — | — |
| `puntos_atencion` | `departamento_raw` | `string` | — | — |
| `puntos_atencion` | `desGrupo` | `string` | — | — |
| `puntos_atencion` | `entidad` | `string` | — | — |
| `puntos_atencion` | `estado` | `boolean` | — | — |
| `puntos_atencion` | `fechaModificacion` | `datetime (%Y-%m-%dT%H:%M:%SZ)` | — | — |
| `puntos_atencion` | `html_direccion` | `string` | — | — |
| `puntos_atencion` | `html_horarios_json` | `string` | — | — |
| `puntos_atencion` | `html_telefono` | `string` | — | — |
| `puntos_atencion` | `latitud` | `number` | [latitud.md](latitud.md) | — |
| `puntos_atencion` | `latitud_raw` | `number` | — | — |
| `puntos_atencion` | `longitud` | `number` | [longitud.md](longitud.md) | — |
| `puntos_atencion` | `longitud_raw` | `number` | — | — |
| `puntos_atencion` | `numeroSucursal` | `integer` | — | — |
| `puntos_atencion` | `slug_paf` | `string` | — | — |
| `puntos_atencion` | `tdescripcion` | `string` | — | — |
| `puntos_atencion` | `tentidadSigla` | `string` | — | — |
| `puntos_atencion` | `tipoPAF` | `string` | — | — |
| `tipos_entidad` | `centidad_tipo` | `integer` | — | — |
| `tipos_entidad` | `code` | `string` | — | — |
| `tipos_entidad` | `estado` | `string` | — | — |
| `tipos_entidad` | `label` | `string` | — | — |
| `tipos_entidad` | `notes` | `string` | — | — |
| `tipos_entidad` | `valid_from` | `date` | — | — |
| `tipos_entidad` | `valid_to` | `date` | — | — |
| `tipos_entidad` | `vigente` | `boolean` | — | — |
| `tipos_paf` | `code` | `string` | — | — |
| `tipos_paf` | `description` | `string` | — | — |
| `tipos_paf` | `label` | `string` | — | — |
| `tipos_paf` | `parent_code` | `string` | — | — |
| `tipos_paf` | `valid_from` | `date` | — | — |
| `tipos_paf` | `valid_to` | `date` | — | — |
| `tipos_punto_atencion` | `ccodigo` | `string` | — | — |
| `tipos_punto_atencion` | `cgrupo` | `string` | — | — |
| `tipos_punto_atencion` | `desGrupo` | `string` | — | — |
| `tipos_punto_atencion` | `tdescripcion` | `string` | — | — |
| `tipos_punto_atencion` | `tnombre` | `string` | — | — |
