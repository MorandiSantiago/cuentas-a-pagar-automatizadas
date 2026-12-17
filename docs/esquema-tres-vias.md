# Control de 3 vías: entradas, reglas y salidas (etapa B)

**Versión:** 1 (v0.2.0)

Compara cada línea de factura contra la línea de orden de compra (OC) y lo recibido en depósito. El resultado es cada documento **aprobable** o **retenido**, con el motivo y la fila de origen.

## Entradas

CSV UTF-8 (con o sin BOM), con separador `,` o `;` (se detecta solo). Importes `1234.56` o `1.234,56`; fechas `AAAA-MM-DD` o `dd/mm/aaaa`. En un archivo con `;`, un número sin coma con forma de miles (`1.234`) es ambiguo y la fila se rechaza con `DATOS_INCOMPLETOS`. El número de fila que se informa en las excepciones es el de la planilla (el encabezado es la fila 1).

| Archivo | Una fila por | Clave única | Columnas |
|---|---|---|---|
| `ordenes_compra.csv` | línea de OC | `nro_oc, linea_oc` | `cuit_proveedor, material, descripcion, unidad, cantidad, precio_unitario, moneda, fecha` |
| `recepciones.csv` | recepción de una línea | `nro_recepcion, nro_oc, linea_oc` | `fecha, cantidad` |
| `facturas_lineas.csv` | línea de factura cargada en el ERP | `nro_documento, linea` | `clave_comprobante, nro_oc, linea_oc, material, cantidad, precio_unitario, alicuota_iva` |
| `facturas_tributos.csv` (opcional) | tributo del documento | — | `nro_documento, concepto, importe` |
| `facturas.csv` (etapa A) | PDF procesado | `archivo` | Encabezado fiscal: `clave_comprobante, cuit_emisor, fecha, importe, moneda, naturaleza, estado` |

- `nro_documento` es el número interno del ERP. Si el mismo comprobante fiscal se carga dos veces, hay dos documentos con la misma `clave_comprobante`. Así se detecta `FACTURA_DUPLICADA`.
- Un documento corresponde a un solo comprobante fiscal (se valida).
- `clave_comprobante` es la de la etapa A: `CUIT-TTT-PPPPP-NNNNNNNN`.

### Convención de precios e IVA

- **Todos los precios unitarios son netos de IVA**, en la moneda del documento, tanto en la OC como en la factura.
- **Factura A:** el neto está discriminado. `alicuota_iva` es 0.21, 0.105, etc.
- **Factura C** (monotributo): no hay IVA. El precio es el neto y `alicuota_iva = 0`.
- **Factura B:** el ERP debe exportar el **precio neto** de la línea, sin IVA, para compararlo contra el neto de la OC. Un comprador Responsable Inscripto recibe A o C, por eso el escenario sintético no incluye B.
- **Otros tributos** (percepciones de IIBB o IVA, impuestos internos): van en `facturas_tributos.csv` y entran al control del total.

## Antes de cruzar

1. **Validación por fila.** Una fila con campos faltantes o inválidos se rechaza con `DATOS_INCOMPLETOS`, indicando archivo y fila, y no entra al cruce. Si es una línea de factura, su documento queda retenido.
2. **Cardinalidad.** Si una clave única aparece repetida, **la corrida se detiene** con el detalle de las filas. Cruzar con claves duplicadas multiplicaría registros sin aviso.

## Cómo se cruza

Una línea de OC tiene 0..n recepciones y 0..n líneas de factura. No se cruzan filas contra filas: se llevan **acumulados por línea de OC**. Los documentos se procesan en orden reproducible: fecha del comprobante, clave, número de documento y línea.

Al **facturado acumulado** suman las líneas que identifican bien su OC (existe y es del mismo proveedor) y que no pertenecen a un comprobante duplicado ni a una nota de crédito. Una línea retenida por precio **sí** suma, porque sigue siendo un reclamo de pago contra esa OC. Lo recibido se toma completo, a la fecha de proceso.

## Reglas

### Por documento

| Código | Severidad | Cuándo |
|---|---|---|
| `FACTURA_NO_VALIDADA` | error | La `clave_comprobante` no está en la salida de la etapa A (falta el PDF) o quedó en "revisar" |
| `NC_NO_SOPORTADA` | error | Es una nota de crédito (fuera del alcance de v0.2): sus líneas no se cotejan ni acumulan |
| `FACTURA_DUPLICADA` | error | La misma clave ya se cargó en un documento anterior: sus líneas no acumulan |
| `TOTAL_NO_CONCILIA` | error | Neto + IVA (redondeado por alícuota) + otros tributos difiere del total del QR en más que la tolerancia |
| `DATOS_INCOMPLETOS` | error | Alguna línea del documento se rechazó en la carga (el control del total se omite) |

### Por línea

| Código | Severidad | Cuándo |
|---|---|---|
| `OC_INEXISTENTE` | error | La línea de OC no existe |
| `PROVEEDOR_DISTINTO` | error | El CUIT emisor no es el proveedor de la OC |
| `MONEDA_DISTINTA` | error | La moneda de la factura no es la de la OC. El precio no se compara |
| `PRECIO_FUERA_TOLERANCIA` | error | Precio facturado **mayor** al de la OC y fuera de tolerancia (ver abajo) |
| `PRECIO_MENOR_OC` | advertencia | Precio facturado **menor** al de la OC |
| `CANTIDAD_EXCEDE_OC` | error | Facturado acumulado **o** recibido acumulado > pedido × (1 + tolerancia de cantidad) |
| `RECEPCION_INSUFICIENTE` | error | Facturado acumulado > recibido acumulado |
| `POSIBLE_DUPLICADO` | advertencia | Otro comprobante del mismo proveedor ya facturó la misma línea de OC con la misma cantidad y precio |

Un documento queda **retenido** si tiene al menos una excepción con severidad `error`. Las advertencias se informan, pero no retienen.

### Tolerancia de precio: se exigen las dos condiciones

Una suba de precio **se tolera solo si cumple ambas**:

- `(precio factura − precio OC) / precio OC ≤ tol_precio_pct` (por defecto 2 %), **y**
- `(precio factura − precio OC) × cantidad ≤ tol_precio_monto` (por defecto 1.000, en la moneda de la OC).

Si supera cualquiera de las dos, la línea se retiene. Es el criterio más estricto ("el menor entre X % y $Y"): evita que un 1 % sobre una línea de $10 M (100.000 de exceso) pase sin control, y que un 10 % sobre una línea chica pase desapercibido. El costo es que algunas diferencias chicas en monto pero altas en % van a revisión. Ambos valores se configuran: `--tol-precio-pct` y `--tol-precio-monto`.

**Inflación:** el tope en monto está en la moneda de la OC. En pesos, un tope fijo se vuelve cada vez más estricto: con la inflación, $1.000 representa cada vez menos y el control termina reteniendo diferencias irrelevantes. Conviene actualizarlo periódicamente (por ejemplo, por IPC). El porcentaje no necesita ajuste.

### Otras tolerancias

| Parámetro | Por defecto | Uso |
|---|---|---|
| `--tol-cantidad-pct` | 0 | Exceso admitido sobre lo pedido en `CANTIDAD_EXCEDE_OC` |
| `--tol-total` | 0,05 | Diferencia de redondeo admitida en `TOTAL_NO_CONCILIA` |

## Salidas

| Archivo | Contenido |
|---|---|
| `documentos_tres_vias.csv` | Un documento por fila: estado, motivos, total del QR, total de las líneas, otros tributos y PDF de origen |
| `lineas_tres_vias.csv` | Cada línea: precio de factura y de OC, diferencia %, pedido, recibido y facturado acumulados, estado, motivos y filas de origen (factura, OC, recepciones) |
| `saldos_oc.csv` | Cada línea de OC: pedido, recibido, facturado, pendiente de recibir y pendiente de facturar |
| `excepciones_tres_vias.csv` | Cada excepción con documento, línea, código, severidad, detalle, archivo y fila de origen |
| `tres_vias.xlsx` | Las mismas tablas, más un resumen, con lo retenido en rojo |

Con las mismas entradas, las salidas son idénticas byte a byte. El tiempo de proceso se guarda aparte, en `tiempos_tres_vias.csv`.

## Limitaciones (v0.2)

- **Notas de crédito:** se retienen con `NC_NO_SOPORTADA` para tratamiento manual. No restan de lo facturado.
- **Moneda:** una OC en USD con factura en ARS se retiene con `MONEDA_DISTINTA`. La conversión por cotización queda para una versión posterior.
- **Una unidad por línea:** no hay conversión de unidades (caja vs. unidad).
- **Devoluciones al proveedor:** no se modelan (no hay recepciones negativas).
- **Sin contabilización:** el resultado es un reporte para revisión, no un asiento ni una orden de pago.
- **Factura B:** el escenario sintético no la incluye. La convención del precio neto está documentada, pero no se probó con datos.
- **Recepciones posteriores a la factura** cuentan igual, porque se coteja a la fecha de proceso.
