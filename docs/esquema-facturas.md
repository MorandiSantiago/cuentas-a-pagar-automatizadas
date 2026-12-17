# Esquema intermedio: `facturas.csv` y `excepciones.csv`

Contrato de salida de la etapa A. La etapa B (control de 3 vías) lee estos archivos. Cualquier cambio de columnas implica una nueva versión del esquema.

**Versión del esquema:** 1 (v0.1.0)

## Convenciones del archivo

- CSV UTF-8, separador `,`, finales de línea LF, encabezado en la primera fila.
- Decimales con punto (`12100.50`), sin separador de miles. Son importes exactos (`Decimal`), no `float`.
- Fechas ISO `AAAA-MM-DD`.
- Un valor vacío significa "no se pudo determinar".
- CUIT y códigos se guardan como texto, para no perder ceros a la izquierda.
- **Cardinalidad: una fila por archivo PDF de entrada**, siempre, aunque falle la lectura. Un PDF con varios comprobantes queda fuera del alcance de v0.1 (`QR_MULTIPLES`).
- Las filas se ordenan por `archivo`. Con la misma carpeta de entrada, la salida es idéntica byte a byte.

## `facturas.csv`

| Columna | Tipo | Origen | Regla |
|---|---|---|---|
| `archivo` | texto | ruta relativa a la carpeta de entrada | — |
| `sha256` | texto (64 hex) | hash del archivo | Detecta el mismo archivo cargado dos veces |
| `metodo` | `qr` \| `texto` \| `ninguno` | pipeline | Fuente de los datos de la fila |
| `estado` | `ok` \| `revisar` | validación | `revisar` si hay al menos una excepción con severidad `error` |
| `pagina_qr` | entero | lector de QR | Página (desde 1) donde se encontró el QR |
| `clave_comprobante` | texto | calculado | `CUIT-TTT-PPPPP-NNNNNNNN` (emisor, tipo, punto de venta, número). Clave de duplicados |
| `cuit_emisor` | texto (11 díg.) | QR `cuit` / texto | Dígito verificador válido |
| `tipo_cmp` | entero | QR `tipoCmp` / texto | Debe existir en la tabla de comprobantes de ARCA |
| `tipo_cmp_desc` | texto | tabla de ARCA | Descripción oficial |
| `letra` | `A` \| `B` \| `C` \| vacío | tabla propia (`tablas.LETRA`) | Solo para los comprobantes habituales |
| `naturaleza` | `factura` \| `nota_credito` \| `nota_debito` \| `recibo` \| `otro` | derivado de la descripción | La etapa B usará el signo de las notas de crédito |
| `pto_vta` | entero 1–99999 | QR `ptoVta` / texto | — |
| `nro_cmp` | entero 1–99999999 | QR `nroCmp` / texto | — |
| `fecha` | fecha | QR `fecha` / texto | No puede ser posterior a la fecha de proceso |
| `importe` | decimal (2) | QR `importe` / texto | Total del comprobante, en su moneda, mayor que 0 |
| `moneda` | texto (3) | QR `moneda` / texto | Código de la tabla de monedas de ARCA (`PES`, `DOL`, `060`…) |
| `ctz` | decimal (hasta 6) | QR `ctz` / texto | Mayor que 0. Igual a 1 si la moneda es `PES` |
| `importe_ars` | decimal (2) | calculado | `importe × ctz`, redondeado a 2 decimales (mitad hacia arriba) |
| `tipo_doc_rec` | entero | QR `tipoDocRec` | De corresponder. `80` = CUIT |
| `nro_doc_rec` | texto | QR `nroDocRec` | Si `tipo_doc_rec` = 80, se valida el dígito verificador |
| `tipo_cod_aut` | `E` \| `A` | QR `tipoCodAut` | `E` = CAE, `A` = CAEA |
| `cod_aut` | texto (14 díg.) | QR `codAut` / texto | Solo se valida el formato (no se consulta a ARCA) |
| `errores` | entero | validación | Cantidad de excepciones con severidad `error` |
| `advertencias` | entero | validación | Cantidad de excepciones con severidad `advertencia` |

## `excepciones.csv`

Una fila por problema detectado. Un archivo puede tener varias.

| Columna | Tipo | Descripción |
|---|---|---|
| `archivo` | texto | Mismo valor que en `facturas.csv` (clave de unión) |
| `pagina` | entero | Página relacionada, si corresponde |
| `campo` | texto | Campo afectado, si corresponde |
| `codigo` | texto | Código estable (ver catálogo) |
| `severidad` | `error` \| `advertencia` | — |
| `detalle` | texto | Explicación para quien revisa |

### Catálogo de códigos

Definido en `src/cuentas_pagar/modelos.py` (`CATALOGO`).

| Código | Severidad | Significado |
|---|---|---|
| `ARCHIVO_ILEGIBLE` | error | El PDF no se pudo abrir |
| `QR_NO_ENCONTRADO` | advertencia | No hay QR fiscal; se intenta leer el texto |
| `QR_MULTIPLES` | error | Más de un QR fiscal distinto en el mismo PDF |
| `QR_URL_NO_OFICIAL` | error | El QR no apunta a `arca.gob.ar` ni a `afip.gob.ar` `/fe/qr/` |
| `QR_BASE64_INVALIDO` | error | El parámetro `p` no es Base64 válido |
| `QR_JSON_INVALIDO` | error | El contenido decodificado no es JSON |
| `QR_VERSION_DESCONOCIDA` | error | `ver` distinto de 1 |
| `QR_CAMPO_INVALIDO` | error | Un campo no cumple la especificación (tipo, longitud, decimales) |
| `CUIT_EMISOR_INVALIDO` | error | Dígito verificador del emisor inválido |
| `CUIT_RECEPTOR_INVALIDO` | error | Dígito verificador del receptor inválido |
| `TIPO_CMP_DESCONOCIDO` | error | Tipo de comprobante fuera de la tabla |
| `MONEDA_DESCONOCIDA` | advertencia | Moneda fuera de la tabla publicada (que es de 2010) |
| `TIPO_DOC_DESCONOCIDO` | advertencia | Tipo de documento fuera de la tabla |
| `FECHA_FUTURA` | error | Fecha posterior a la de proceso |
| `COTIZACION_INCONSISTENTE` | error | `ctz` ≤ 0, o distinta de 1 con moneda `PES` |
| `IMPORTE_NO_POSITIVO` | error | Importe ≤ 0 |
| `QR_TEXTO_DISCREPANCIA` | error | QR y texto difieren en CUIT, número, importe o CAE |
| `SIN_TEXTO_PARA_CRUCE` | advertencia | No hay texto para cruzar con el QR (por ejemplo, un escaneo) |
| `TEXTO_INCOMPLETO` | error | Sin QR, y el texto no tiene todos los campos obligatorios |
| `SIN_DATOS` | error | Sin QR ni texto: carga manual |
| `DUPLICADO_ARCHIVO` | error | Mismo SHA-256 que un archivo anterior del lote |
| `DUPLICADO_COMPROBANTE` | error | Misma `clave_comprobante` que un archivo anterior del lote |
| `DUPLICADO_HISTORICO` | error | La clave ya figura en el histórico (`--historico`) |

En los duplicados, el primer archivo (en orden alfabético) queda como válido y los siguientes se marcan.

## Fuentes

- Especificación del QR: ARCA, [QRespecificaciones.pdf](https://www.afip.gob.ar/fe/qr/documentos/QRespecificaciones.pdf) (consultado el 17/12/2026).
- Tablas del sistema: ARCA, [tablas.asp](https://www.afip.gob.ar/fe/ayuda/tablas.asp) (consultado el 17/12/2026).
