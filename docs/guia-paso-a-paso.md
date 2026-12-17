# Guía paso a paso (sin saber programar)

Esta guía es para quien trabaja en administración o cuentas a pagar y quiere usar el programa con doble clic, sin escribir comandos.

**Qué hace el programa**
- **Paso 1:** lee las facturas PDF de proveedores (a partir del código QR de ARCA) y arma una planilla con los datos de cada una. Marca las que conviene revisar: QR dudoso, factura duplicada, datos que no coinciden.
- **Paso 2 (opcional):** compara cada factura contra la orden de compra y lo que llegó al depósito, y dice cuáles retener antes de pagar y por qué.

Tus datos no salen de tu computadora: el programa solo usa internet durante la instalación.

**Qué necesitás:** Windows 10 u 11, conexión a internet la primera vez y unos 20 minutos.

---

## 1. Instalar Python (una sola vez)

El programa está hecho en Python, un lenguaje de programación gratuito. Hay que instalarlo una vez; después no hace falta tocarlo.

1. Entrá a **https://www.python.org/downloads/windows/**.
2. Buscá una versión **3.12** o **3.13** que diga **"Windows installer (64-bit)"** y descargala.
   - Las versiones más nuevas (3.14 en adelante) **no** sirven para este programa.
   - Algunas actualizaciones de seguridad no traen instalador para Windows. En ese caso, elegí la versión anterior que sí lo tenga.
3. Abrí el archivo descargado. En la **primera pantalla**, abajo, **marcá la casilla "Add python.exe to PATH"**. Este paso es importante: sin ese tilde, el programa no encuentra Python.
4. Hacé clic en **"Install Now"** y esperá a que termine. Al final podés cerrar la ventana.

> Si ya tenías Python 3.12 o 3.13 instalado, no hace falta reinstalarlo.

## 2. Bajar el programa

1. Entrá a **https://github.com/MorandiSantiago/cuentas-a-pagar-automatizadas**.
2. Hacé clic en el botón verde **"Code"** y después en **"Download ZIP"**.
3. **Antes de descomprimir:** clic derecho en el ZIP descargado → **Propiedades**. Si abajo aparece la casilla **"Desbloquear"**, marcala y hacé clic en **Aceptar**. Así Windows no muestra avisos al usar los archivos.
4. Clic derecho en el ZIP → **"Extraer todo…"**. Como destino, escribí una ruta corta, por ejemplo:

   ```
   C:\cuentas-a-pagar\
   ```

   Evitá el Escritorio, Documentos y cualquier carpeta de **OneDrive**: suelen tener rutas largas o sincronizarse mientras el programa trabaja.
5. Queda una carpeta `C:\cuentas-a-pagar\cuentas-a-pagar-automatizadas-main\`. Todo lo que sigue se hace **desde esa carpeta**.

> No hagas doble clic en los archivos mientras los ves **dentro** del ZIP: primero hay que extraerlo.

## 3. Instalar el programa (una sola vez)

1. En la carpeta del programa, hacé doble clic en **`instalar.bat`**.
2. Puede aparecer un aviso de Windows, porque el archivo se bajó de internet:
   - **Pantalla azul "Windows protegió tu PC":** hacé clic en **"Más información"** y después en **"Ejecutar de todas formas"**.
   - **Ventana "Advertencia de seguridad. ¿Desea ejecutar este archivo?":** hacé clic en **"Ejecutar"**.
   - Si en tu empresa un antivirus bloquea el archivo, consultá con sistemas.
3. Se abre una ventana negra que muestra lo que va haciendo. Tarda entre 1 y 3 minutos. Al final dice **"Listo. Próximos pasos"**. Apretá una tecla para cerrarla.

Además, el instalador crea estas carpetas, cada una con un archivo `LEEME.txt`:

| Carpeta | Para qué |
|---|---|
| `mis-facturas` | Acá copiás los PDF de las facturas |
| `mis-datos-erp` | Acá van las exportaciones del ERP (solo para el paso 2) |
| `historico` | Opcional: los `facturas.csv` de meses ya cerrados |
| `resultados` | Acá aparecen los reportes |

**Si algo falla, la ventana lo explica.** Los casos más comunes:

| Mensaje | Qué hacer |
|---|---|
| "No se encontró Python 3.12 ni 3.13" | Volvé al punto 1. Si dice "Se encontró Python 3.15…", esa versión no sirve: instalá la 3.12 o la 3.13 (pueden convivir). |
| "La carpeta del programa está en una ruta demasiado larga" | Mové la carpeta a `C:\cuentas-a-pagar\` y volvé a hacer doble clic en `instalar.bat`. |
| "No se pudo instalar el programa" | Revisá la conexión a internet. Si la carpeta está en OneDrive, movela. Volvé a intentar. |

> Si más adelante movés la carpeta a otro lugar, volvé a hacer doble clic en `instalar.bat`.

## 4. Paso 1: leer las facturas

1. Copiá los PDF de las facturas de proveedores en la carpeta **`mis-facturas`** (pueden estar en subcarpetas).
2. Hacé doble clic en **`procesar-facturas.bat`**.
3. Al terminar se abre la carpeta **`resultados\facturas`**.

Para abrir los reportes alcanza con Excel, con LibreOffice (gratuito) o con Excel en la web.

### Cómo leer `reporte.xlsx`

| Hoja | Qué muestra |
|---|---|
| **Resumen** | Cuántas facturas se leyeron, cuántas están bien y cuántas hay que revisar, y por qué motivos |
| **Facturas** | Una fila por PDF. **En rojo, las que hay que revisar.** Columnas útiles: `archivo`, `estado`, `cuit_emisor`, `tipo_cmp_desc`, `pto_vta`, `nro_cmp`, `fecha`, `importe`, `moneda`, `cod_aut` (CAE) |
| **Excepciones** | Un renglón por cada problema: archivo, campo, **código** y **detalle** en palabras |

**Estados de cada factura:**
- **`ok`**: los datos son confiables y se pueden cargar.
- **`revisar`**: hay al menos un problema. Buscá la factura en la hoja *Excepciones* y seguí la tabla de abajo.

Algunas excepciones son **advertencias**: informan algo, pero la factura sigue `ok`.

| Código | Qué significa | Qué hacer |
|---|---|---|
| `QR_URL_NO_OFICIAL` | El QR no lleva a la página de ARCA | **Posible factura falsa.** No pagar. Verificala con el proveedor y en ARCA |
| `QR_TEXTO_DISCREPANCIA` | Lo impreso no coincide con el QR (por ejemplo, el importe) | **Posible adulteración o error.** No cargar. Pedí la factura correcta y verificala escaneando el QR con el celular |
| `DUPLICADO_COMPROBANTE` · `DUPLICADO_ARCHIVO` | La misma factura aparece en dos archivos (o el mismo archivo dos veces) | Cargala una sola vez |
| `DUPLICADO_HISTORICO` | La factura ya figura en un período anterior (carpeta `historico`) | No volver a cargar ni pagar |
| `CUIT_EMISOR_INVALIDO` · `CUIT_RECEPTOR_INVALIDO` | El CUIT no es válido | Verificalo con la constancia del proveedor |
| `QR_BASE64_INVALIDO` · `QR_JSON_INVALIDO` · `QR_VERSION_DESCONOCIDA` · `QR_CAMPO_INVALIDO` · `QR_MULTIPLES` | El QR está dañado o es raro, o hay varios en el PDF | Cargá los datos a mano mirando el PDF y verificá la factura en ARCA. Si el PDF trae varias facturas, separalas |
| `TEXTO_INCOMPLETO` · `SIN_DATOS` · `ARCHIVO_ILEGIBLE` | No se pudieron leer los datos (por ejemplo, un escaneo sin QR) | Cargala a mano. Si el PDF está dañado, pedilo de nuevo |
| `FECHA_FUTURA` · `IMPORTE_NO_POSITIVO` · `COTIZACION_INCONSISTENTE` · `TIPO_CMP_DESCONOCIDO` | Un dato fuera de lo normal | Revisá la factura con el proveedor |
| `QR_NO_ENCONTRADO` *(advertencia)* | No hay QR: los datos salieron del texto del PDF | Controlá los datos a ojo |
| `SIN_TEXTO_PARA_CRUCE` *(advertencia)* | Es un escaneo: no se pudo comparar el QR con lo impreso | Mirá que el importe impreso coincida |
| `MONEDA_DESCONOCIDA` · `TIPO_DOC_DESCONOCIDO` *(advertencia)* | Un código poco común | Solo informativo |

> El archivo `facturas.csv` de esa carpeta lo usa el paso 2. **No lo modifiques.**

## 5. Paso 2: control de 3 vías (opcional)

Este paso compara cada factura con la **orden de compra** (qué se pidió y a qué precio) y con la **recepción** (qué llegó al depósito).

**Necesita datos del ERP.** Hay que exportar del sistema de compras tres listados, y opcionalmente un cuarto:

| Archivo | Qué contiene |
|---|---|
| `ordenes_compra` | Las líneas de las órdenes de compra |
| `recepciones` | Lo recibido en depósito por cada línea de OC |
| `facturas_lineas` | Las líneas de las facturas cargadas en el ERP |
| `facturas_tributos` *(opcional)* | Percepciones e impuestos internos de cada factura |

En la carpeta **`plantillas`** hay modelos vacíos de cada archivo, en Excel y en CSV. Cada planilla Excel tiene una hoja **"instrucciones"** que explica cada columna con un ejemplo.

> **La primera vez, armar estas exportaciones suele requerir la ayuda de un analista o de quien administra el ERP.** Hay que elegir los campos correctos y, para las facturas, armar la clave del comprobante (CUIT, tipo, punto de venta y número). Una vez armadas, exportarlas cada semana es rutina.

1. Guardá los archivos en la carpeta **`mis-datos-erp`**, con esos nombres exactos, en `.xlsx` o `.csv`. No dejes los dos formatos del mismo archivo.
2. Asegurate de haber hecho antes el paso 1, con los PDF de **todas** las facturas que figuran en la exportación.
3. Hacé doble clic en **`conciliar.bat`**. Al terminar se abre **`resultados\conciliacion`**.

### Cómo leer `tres_vias.xlsx`

| Hoja | Qué muestra |
|---|---|
| **Resumen** | Cuántas facturas quedaron aprobables y cuántas retenidas, por motivo |
| **Documentos** | Una fila por factura cargada en el ERP. **En rojo, las retenidas**, con la columna `motivos` |
| **Líneas** | Cada línea de factura: precio facturado contra precio de la OC, y cuánto se pidió, recibió y facturó |
| **Saldos OC** | Cada línea de OC: pedido, recibido, facturado y lo que falta recibir o facturar |
| **Excepciones** | Detalle de cada motivo, con el **archivo y la fila** donde mirar |

**Estados:**
- **`aprobable`**: coincide con la OC y con lo recibido. Puede seguir el circuito de pago.
- **`retenida`**: no pagar todavía. Resolvé el motivo:

| Código | Qué significa | Qué hacer |
|---|---|---|
| `PRECIO_FUERA_TOLERANCIA` | Cobra más que el precio de la OC | Pedir una nota de crédito al proveedor, o que compras actualice la OC si el aumento estaba acordado |
| `RECEPCION_INSUFICIENTE` | Se facturó más de lo que llegó al depósito | Esperar la recepción, o reclamar al proveedor |
| `CANTIDAD_EXCEDE_OC` | Se facturó o recibió más de lo pedido | Confirmar con compras y con depósito |
| `FACTURA_DUPLICADA` | La misma factura se cargó dos veces en el ERP | Anular la carga repetida |
| `OC_INEXISTENTE` | La OC indicada no está en la exportación | Verificar el número de OC con compras |
| `PROVEEDOR_DISTINTO` | La factura es de otro proveedor que el de la OC | Revisar con compras |
| `MONEDA_DISTINTA` | La OC y la factura están en monedas distintas | Revisar a mano, convirtiendo con la cotización |
| `TOTAL_NO_CONCILIA` | Las líneas cargadas en el ERP no suman el total de la factura | Revisar la carga en el ERP (falta una línea, un tributo o hay un importe mal) |
| `FACTURA_NO_VALIDADA` | No está el PDF de esa factura, o en el paso 1 quedó "revisar" | Copiar el PDF en `mis-facturas` y repetir el paso 1, o resolver lo que marcó el paso 1 |
| `NC_NO_SOPORTADA` | Es una nota de crédito | Tratarla a mano (esta versión no las procesa) |
| `DATOS_INCOMPLETOS` | Una fila de la exportación tiene datos vacíos o mal escritos | Corregir la fila indicada en la hoja *Excepciones* |
| `PRECIO_MENOR_OC` *(advertencia)* | Cobra menos que la OC | Solo informativo |
| `POSIBLE_DUPLICADO` *(advertencia)* | Otra factura tiene la misma línea, cantidad y precio | Verificar que no sea la misma factura con otro número |

El reporte no guarda decisiones: cuando resuelvas algo, actualizá los datos y volvé a hacer doble clic en `conciliar.bat`.

### Cambiar las tolerancias

Por defecto se toleran subas de precio de hasta el **2 %** y hasta **$1.000 por línea** (deben cumplirse las dos condiciones). Para cambiarlas:

1. Clic derecho en `conciliar.bat` → **Editar** (o *Abrir con → Bloc de notas*).
2. Al principio están las líneas `set "TOL_PRECIO_PCT=2"`, `set "TOL_PRECIO_MONTO=1000"`, etc. Cambiá solo el número, **con punto decimal** (por ejemplo `0.05`).
3. Guardá y cerrá.

El tope en pesos conviene actualizarlo por inflación de vez en cuando.

## 6. Uso semanal

1. Copiá las facturas nuevas en `mis-facturas` y hacé doble clic en `procesar-facturas.bat`.
2. Si usás el paso 2: exportá del ERP los archivos actualizados a `mis-datos-erp` y hacé doble clic en `conciliar.bat`.
3. Revisá lo que quedó en rojo en los dos reportes.

**Al cerrar un mes** (o el período que uses):
1. Copiá `resultados\facturas\facturas.csv` a la carpeta **`historico`**, con el nombre del período, por ejemplo `facturas-2026-11.csv`.
2. Vaciá `mis-facturas` para empezar el período siguiente.

> En `historico` van **solo períodos ya cerrados**. Si ponés ahí el `facturas.csv` del período en curso, todas las facturas van a aparecer como ya cargadas (`DUPLICADO_HISTORICO`).

> Si usás el paso 2, `mis-facturas` tiene que tener los PDF de todas las facturas que aparecen en la exportación del ERP. Las que falten salen `FACTURA_NO_VALIDADA`.

## 7. Antes de confiar en el resultado

Durante las primeras semanas, usalo **en paralelo** con el control que ya hacen:
- Compará lo que el programa marca con lo que decidió la persona que revisa.
- Anotá las diferencias y ajustá las tolerancias si hace falta.

Recién cuando las diferencias estén explicadas, usalo como control previo al pago. Aun así, el programa avisa y **la decisión final es de una persona**.

## 8. Actualizar a una versión nueva

1. Bajá el ZIP nuevo y extraelo en una carpeta nueva, por ejemplo `C:\cuentas-a-pagar\v2\`.
2. Copiá desde la carpeta anterior `mis-facturas`, `mis-datos-erp` e `historico` (y `resultados`, si querés conservar los reportes).
3. Hacé doble clic en `instalar.bat` en la carpeta nueva.

## 9. Problemas frecuentes

| Problema | Solución |
|---|---|
| La ventana negra se cierra enseguida sin mostrar nada | Probablemente abriste el archivo desde dentro del ZIP. Extraelo primero (punto 2) |
| Aparecen caracteres raros en lugar de acentos | Es solo la pantalla: los reportes no se ven afectados. Si molesta, avisá a quien te pasó el programa |
| "El programa no está instalado" | Hacé doble clic en `instalar.bat` |
| "No hay archivos PDF en la carpeta mis-facturas" | Copiá las facturas en esa carpeta |
| "[AVISO] … ya figuran en el histórico" | Casi todas las facturas aparecen como ya cargadas: seguramente pusiste en `historico` el `facturas.csv` del período en curso. Sacalo de esa carpeta y volvé a hacer doble clic en `procesar-facturas.bat` |
| "Todavía no se leyeron las facturas" (paso 2) | Hacé primero el paso 1 |
| "Faltan en … mis-datos-erp: ordenes_compra (.csv o .xlsx)" | Falta ese archivo, o tiene otro nombre. Revisá el nombre exacto |
| "… están X.csv y X.xlsx: dejá uno solo" | Borrá o mové una de las dos versiones |
| Un importe sale rechazado como "ambiguo" | En planillas en formato argentino, `1.234` sin coma no se sabe si es mil doscientos o 1,234. Escribí `1234` o `1.234,00` |
| Un antivirus bloquea los archivos | Consultá con el área de sistemas |

¿Algo no funcionó o no se entendió? Abrí un aviso en la página del proyecto en GitHub (pestaña **Issues**) contando qué paso estabas haciendo y qué mensaje apareció. **Nunca subas facturas ni datos reales.**
