# Cuentas a pagar automatizadas: del QR fiscal al control de 3 vías

> **¿Querés usarlo sin saber programar?** → **[Guía paso a paso](docs/guia-paso-a-paso.md)**: instalación con doble clic, cómo leer los reportes y qué hacer con cada resultado.

Automatiza dos tareas de cuentas a pagar en empresas argentinas, con reglas determinísticas:

| Etapa | Qué hace | Versión |
|---|---|---|
| **A. Lector de facturas** | Lee el **QR fiscal de ARCA** de cada PDF de proveedor, valida los datos y deja lo que se puede cargar y lo que necesita revisión | `v0.1.0` |
| **B. Control de 3 vías** | Coteja cada línea de factura contra la **orden de compra** y la **recepción**, y explica por qué una factura queda retenida | `v0.2.0` |
| **Uso sin programar** | Instalador y archivos `.bat` para usarlo con doble clic, plantillas de Excel y guía paso a paso | `v0.3.0` |

### En una mirada

[![tests](https://github.com/MorandiSantiago/cuentas-a-pagar-automatizadas/actions/workflows/tests.yml/badge.svg)](https://github.com/MorandiSantiago/cuentas-a-pagar-automatizadas/actions/workflows/tests.yml)

- **39/39** facturas con todos los campos correctos y **0** aceptadas con errores, en un lote de 40 PDF *(medido sobre datos sintéticos)*.
- **12/12** retenciones detectadas y **0** facturas aprobadas que debían retenerse, en 33 documentos del control de 3 vías *(medido sobre datos sintéticos)*.
- **≈ 0,3 s** por factura en una notebook sin GPU; la conciliación del lote completo tarda menos de 0,1 s *(medido sobre datos sintéticos)*.

![Documentos del control de 3 vías: retenidas en rojo con su motivo](docs/img/tres-vias-documentos.png)

> **Datos 100 % sintéticos.** Todas las facturas, órdenes y recepciones del repositorio son ficticias, generadas con Faker y marcadas "DOCUMENTO FICTICIO". No contienen CUITs, facturas ni datos personales reales.

## 1. Problema de negocio

**Carga de facturas.** Cada factura de proveedor que llega por mail se carga a mano en el ERP: CUIT, tipo, punto de venta, número, fecha, importe, moneda y CAE. Es repetitivo, con errores de tipeo, y una factura duplicada o adulterada puede terminar pagándose. Desde la [RG 4892/2020](https://www.argentina.gob.ar/normativa/nacional/norma-345661/texto), toda factura electrónica argentina trae un QR con esos datos en un JSON. **Para leerlos no hace falta IA**: hace falta leer el QR y validar bien.

**Control antes del pago.** Antes de pagar, alguien coteja la factura contra lo que se pidió (OC) y lo que realmente llegó (recepción). Las entregas parciales, las subas de precio, las facturas cargadas dos veces y las cantidades por encima de lo pedido terminan en pagos de más, o en pagos trabados sin una explicación clara.

## 2. Proceso actual

```mermaid
flowchart LR
    A[Factura PDF por mail] --> B[Tipear 9 campos en el ERP]
    B --> C[Buscar la OC y el remito]
    C --> D{¿Coinciden precio y cantidad?}
    D -- a ojo --> E[Aprobación y pago]
    D -- si alguien lo nota --> F[Reclamo al proveedor]
```

## 3. Solución

```mermaid
flowchart LR
    P[PDF de facturas] --> A[Etapa A: procesar]
    A --> F[facturas.csv<br/>encabezado fiscal validado]
    OC[ordenes_compra.csv] --> B[Etapa B: conciliar]
    R[recepciones.csv] --> B
    L[facturas_lineas.csv<br/>exportación del ERP] --> B
    F --> B
    B --> S[Aprobable / retenida<br/>con motivo y fila de origen]
```

### 3.1 Etapa A: lector de facturas por QR

1. **QR primero.** Cada página se renderiza como imagen y se busca el QR (funciona igual en PDF digital o escaneado). Se acepta solo si apunta a `arca.gob.ar` o `afip.gob.ar` `/fe/qr/` y si la versión del formato es conocida.
2. **Validación determinística.** La forma de cada campo según la especificación de ARCA (Pydantic). Después las reglas de negocio: dígito verificador del CUIT, tablas oficiales de comprobantes, monedas y documentos, fecha no futura, cotización coherente e importe positivo.
3. **Cruce QR vs. texto.** Si el QR dice un importe y el PDF muestra otro, la factura va a revisión: es una posible adulteración.
4. **Respaldo por texto** (pdfplumber + expresiones regulares) cuando no hay QR utilizable. Sin QR ni texto (un escaneo sin QR), la factura va a carga manual.
5. **Duplicados:** el mismo archivo dos veces (SHA-256), el mismo comprobante en otro archivo, o uno que ya figura en cargas previas (`--historico`).

![Excepciones de la etapa A](docs/img/reporte-excepciones.png)

### 3.2 Etapa B: control de 3 vías

1. **Validar antes de cruzar.** Una fila incompleta se rechaza con su número de fila. Si una clave que debe ser única se repite (por ejemplo, la misma línea de OC dos veces), la corrida se detiene.
2. **Acumulados por línea de OC**, no cruces fila contra fila: una OC puede tener varias recepciones y varias facturas. Los documentos se procesan en orden reproducible.
3. **Reglas** (detalle en [docs/esquema-tres-vias.md](docs/esquema-tres-vias.md)):

| Motivo | Retiene |
|---|---|
| OC inexistente, proveedor distinto al de la OC, moneda distinta | Sí |
| Precio **mayor** al de la OC fuera de tolerancia: se tolera solo si no supera **ni** el 2 % **ni** $1.000 por línea (configurables) | Sí |
| Precio **menor** al de la OC | No (advertencia) |
| Facturado o recibido acumulado mayor que lo pedido (`CANTIDAD_EXCEDE_OC`) | Sí |
| Facturado acumulado mayor que lo recibido (`RECEPCION_INSUFICIENTE`) | Sí |
| Mismo comprobante cargado dos veces en el ERP | Sí |
| Otro comprobante con la misma línea, cantidad y precio (`POSIBLE_DUPLICADO`) | No (advertencia) |
| Neto + IVA por alícuota + otros tributos (percepciones, impuestos internos) ≠ total del QR | Sí |
| Factura sin PDF validado en la etapa A, o nota de crédito (fuera de alcance) | Sí |

> **Tope en pesos e inflación.** El tope de $1.000 por línea es un parámetro (`--tol-precio-monto`), no un valor fijo del sistema. Con inflación, un tope fijo en pesos se vuelve cada vez más estricto y termina reteniendo diferencias irrelevantes: conviene actualizarlo periódicamente (por ejemplo, por IPC).

Cada documento sale aprobable o retenido, con sus motivos (captura al comienzo de este README).

<details>
<summary>Detalle de cada excepción, con archivo y fila de origen</summary>

![Excepciones del control de 3 vías](docs/img/tres-vias-excepciones.png)

</details>

## 4. Cómo correrlo

Requiere Python 3.12 o 3.13. Con doble clic: `instalar.bat`, `procesar-facturas.bat` y `conciliar.bat` (ver la [guía](docs/guia-paso-a-paso.md)). Con comandos, en Windows (PowerShell), desde la carpeta del repo:

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\cuentas-pagar procesar data/sample/dev
```

En Mac y Linux (con 3.12 o 3.13): `python3.12 -m venv .venv && .venv/bin/pip install -e . && .venv/bin/cuentas-pagar procesar data/sample/dev` (no probado en CI: el workflow corre en Windows).

**Activar el entorno (opcional).** Todos los comandos de este README usan el prefijo `.venv\Scripts\`, así que funcionan sin activar nada. Para escribir solo `cuentas-pagar`, activá el entorno:

```powershell
.venv\Scripts\Activate.ps1
```

Si PowerShell responde que *la ejecución de scripts está deshabilitada en este sistema*, es la política de ejecución de Windows. Habilitala solo para esa ventana y volvé a activar:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

Para no repetirlo en cada ventana: `Set-ExecutionPolicy -Scope CurrentUser -ExecutionPolicy RemoteSigned`. En Mac y Linux se activa con `source .venv/bin/activate`.

**Demo de punta a punta** (PDF → etapa A → etapa B):

```powershell
.venv\Scripts\cuentas-pagar procesar data/sample/tres_vias/dev/pdf --salida salida/demo
.venv\Scripts\cuentas-pagar conciliar data/sample/tres_vias/dev --facturas salida/demo/facturas.csv --salida salida/demo
```

Otros comandos:

```powershell
.venv\Scripts\cuentas-pagar generar --lote eval            # lote sintético de la etapa A (reproducible)
.venv\Scripts\cuentas-pagar generar-escenario --lote eval  # escenario de compras de la etapa B
.venv\Scripts\cuentas-pagar evaluar salida/facturas.csv data/sample/dev/esperado.csv
.venv\Scripts\cuentas-pagar evaluar-conciliacion salida/demo/documentos_tres_vias.csv data/sample/tres_vias/dev/esperado.csv
.venv\Scripts\cuentas-pagar plantillas-erp                 # regenera las plantillas de plantillas/
.venv\Scripts\pip install -e ".[dev]"; .venv\Scripts\pytest   # 154 tests
```

## 5. Usarlo con tus propios datos

> **Datos reales:** guardalos dentro de una carpeta llamada `privado`, por ejemplo `data/privado/`, que está excluida de git. Si la entrada de `procesar` o `conciliar` está ahí adentro, la consola muestra solo totales y el detalle se guarda en esa misma carpeta.

### 5.1 Etapa A: facturas en PDF

Copiá los PDF de proveedores a una carpeta (se recorren también las subcarpetas) y corré:

```powershell
.venv\Scripts\cuentas-pagar procesar data/privado/facturas --historico data/privado/2026-10/facturas.csv data/privado/2026-11/facturas.csv
```

`--historico` es opcional: recibe **uno o más** `facturas.csv` de corridas anteriores y marca `DUPLICADO_HISTORICO` cuando un comprobante ya figura en alguno de ellos en estado `ok`.

### 5.2 Etapa B: exportaciones del ERP

`conciliar` lee una carpeta con estos archivos, con estos nombres exactos, cada uno en **`.csv` o `.xlsx`** (si están los dos, la corrida se detiene). En [`plantillas/`](plantillas/) hay modelos vacíos de cada uno, en Excel (con una hoja de instrucciones) y en CSV.

| Archivo | ¿Obligatorio? | Columnas obligatorias | Opcionales | Clave única |
|---|---|---|---|---|
| `ordenes_compra.csv` | Sí | `nro_oc`, `linea_oc`, `cuit_proveedor`, `material`, `unidad`, `cantidad`, `precio_unitario`, `moneda`, `fecha` | `descripcion` | `nro_oc` + `linea_oc` |
| `recepciones.csv` | Sí | `nro_recepcion`, `fecha`, `nro_oc`, `linea_oc`, `cantidad` | — | `nro_recepcion` + `nro_oc` + `linea_oc` |
| `facturas_lineas.csv` | Sí | `nro_documento`, `linea`, `clave_comprobante`, `nro_oc`, `linea_oc`, `cantidad`, `precio_unitario`, `alicuota_iva` | `material` | `nro_documento` + `linea` |
| `facturas_tributos.csv` | No | `nro_documento`, `concepto`, `importe` | — | — |

Además necesita, con `--facturas`, el `facturas.csv` que generó `procesar`. Las columnas extra se ignoran. Si una clave única se repite, la corrida se detiene e informa las filas. Una fila con un campo obligatorio vacío o inválido se rechaza (`DATOS_INCOMPLETOS`) con su número de fila. Si es una línea de factura, su documento queda retenido. Si es una línea de OC, las facturas que la usan salen `OC_INEXISTENTE`.

Ejemplos (filas reales del escenario `data/sample/tres_vias/dev`):

`ordenes_compra.csv`
```csv
nro_oc,linea_oc,cuit_proveedor,material,descripcion,unidad,cantidad,precio_unitario,moneda,fecha
OC-00001,1,30006312876,MAT-1007,Disco de corte 115 mm,UN,59,1774.50,PES,2026-04-18
OC-00001,2,30006312876,MAT-1004,Aceite hidráulico ISO 68 (bidón 20 l),UN,14,73023.00,PES,2026-04-18
```

`recepciones.csv`
```csv
nro_recepcion,fecha,nro_oc,linea_oc,cantidad
REC-00001,2026-04-20,OC-00001,1,59
REC-00002,2026-04-27,OC-00001,2,14
```

`facturas_lineas.csv`
```csv
nro_documento,linea,clave_comprobante,nro_oc,linea_oc,material,cantidad,precio_unitario,alicuota_iva
DOC-00001,1,30006312876-001-00018-00001552,OC-00001,1,MAT-1007,59,1774.50,0.21
DOC-00001,2,30006312876-001-00018-00001552,OC-00001,2,MAT-1004,14,73023.00,0.21
```

`facturas_tributos.csv`
```csv
nro_documento,concepto,importe
DOC-00004,Percepción IIBB,52097.77
```

Qué va en cada campo:

- **`clave_comprobante`**: la misma clave que genera la etapa A, `CUIT emisor-tipo-punto de venta-número`, con 11, 3, 5 y 8 dígitos (`30006312876-001-00018-00001552` es la Factura A 0018-00001552). Con ella se une cada línea con su PDF.
- **`nro_documento`**: el número interno del ERP. Si el mismo comprobante se cargó dos veces, hay dos documentos con la misma clave, y el segundo sale `FACTURA_DUPLICADA`.
- **`precio_unitario`**: **neto de IVA**, en la moneda del documento, tanto en la OC como en la factura. En Factura C, el precio sin IVA.
- **`alicuota_iva`**: como fracción (`0.21`, `0.105`, `0`), no como porcentaje.
- **`moneda`**: códigos de ARCA (`PES`, `DOL`, `060` para euro), los mismos que usa `facturas.csv`.
- **`cuit_proveedor`**: 11 dígitos, con o sin guiones.

Detalle completo de reglas y convenciones: [docs/esquema-tres-vias.md](docs/esquema-tres-vias.md).

### 5.3 Formatos aceptados

| Comando | Separador | Importes | Fechas | Codificación |
|---|---|---|---|---|
| `conciliar` (CSV) | `,` o `;` (se detecta solo) | `1234.56` o `1.234,56` | `AAAA-MM-DD` o `dd/mm/aaaa` | UTF-8, con o sin BOM |
| `conciliar` (XLSX, primera hoja) | — | Celdas numéricas, o texto `1234.56` o `1.234,56` | Celdas de fecha, o texto `AAAA-MM-DD` o `dd/mm/aaaa` | — |
| `evaluar` y `plantilla` | `,` o `;` (CSV), o XLSX | `1234.56` o `1.234,56` | `AAAA-MM-DD` o `dd/mm/aaaa` | UTF-8, con o sin BOM |
| `procesar --historico` | — | — | — | Usar los `facturas.csv` de `procesar` sin modificarlos |

Los CSV que guarda Excel con configuración regional argentina (`;`, coma decimal, `dd/mm/aaaa`) y las planillas `.xlsx` se leen directamente. En Excel, una celda numérica o de fecha no tiene ambigüedad. Una regla para no equivocarse con el texto: **en un CSV con `;` o en una celda de texto de Excel, un número sin coma con forma de miles (`1.234`) es ambiguo y la fila se rechaza** (`DATOS_INCOMPLETOS`, con el número de fila). El sistema no adivina si es mil doscientos treinta y cuatro o uno con 234. Escribí `1234`, `1.234,00` o `1,234`, según corresponda.

### 5.4 Tolerancias

| Opción de `conciliar` | Por defecto | Qué controla |
|---|---|---|
| `--tol-precio-pct` | `2` | Suba de precio tolerada, en %. Se exigen **las dos** condiciones de precio |
| `--tol-precio-monto` | `1000` | Suba tolerada por línea: (precio factura − precio OC) × cantidad, en la moneda de la OC |
| `--tol-cantidad-pct` | `0` | Exceso admitido sobre lo pedido |
| `--tol-total` | `0.05` | Diferencia de redondeo admitida entre las líneas y el total del QR |

```powershell
.venv\Scripts\cuentas-pagar conciliar data/privado/erp --facturas data/privado/salida/facturas.csv --tol-precio-pct 3 --tol-precio-monto 50000
```

El monto está en pesos (o en la moneda de la OC). Con inflación conviene actualizarlo periódicamente, por ejemplo por IPC.

### 5.5 Flujo semanal sugerido

1. **Facturas:** mantené una carpeta con los PDF del período que cubre la exportación del ERP (por ejemplo, las facturas de las OC todavía abiertas). Cada semana sumá los nuevos y volvé a procesar la carpeta completa. Es idempotente (no genera duplicados) y tarda ≈ 0,3 s por PDF.
   ```powershell
   .venv\Scripts\cuentas-pagar procesar data/privado/facturas --historico (Get-ChildItem data/privado/cerrados -Recurse -Filter facturas.csv).FullName
   ```
   En `--historico` van los `facturas.csv` de períodos ya cerrados (uno o varios), para detectar una factura vieja que vuelve a entrar.
2. **ERP:** exportá las OC abiertas, sus recepciones y **todas** las líneas de factura cargadas contra esas OC, incluidas las ya aprobadas. Los acumulados (facturado contra recibido y contra pedido) se calculan solo con lo que esté en los archivos.
3. **Conciliar:**
   ```powershell
   .venv\Scripts\cuentas-pagar conciliar data/privado/erp --facturas data/privado/salida/facturas.csv
   ```
   Cada línea exportada tiene que tener su PDF en la carpeta del paso 1. Si no, el documento sale `FACTURA_NO_VALIDADA`.
4. **Revisar las retenidas:** en `tres_vias.xlsx`, la hoja *Documentos* dice qué factura se retuvo y por qué. La hoja *Excepciones* da el detalle con el archivo y la fila de origen. Las facturas a revisar de la etapa A están en `reporte.xlsx`.
5. **Resolver y volver a correr:** reclamo al proveedor, ajuste de la recepción o nota de crédito. El reporte no guarda decisiones: siempre refleja el estado de los datos.

### 5.6 Antes de confiar en el resultado

Corrélo **en paralelo con el proceso manual** durante algunas semanas, sin cambiar todavía cómo se aprueban los pagos.

- Compará cada factura retenida y cada aprobada con la decisión que tomó la persona.
- Anotá las diferencias y ajustá las tolerancias.
- Para la etapa A, medí la exactitud con `plantilla` y `evaluar` ([docs/medicion.md](docs/medicion.md)).

Recién cuando las diferencias estén explicadas, usalo como control previo al pago. Aun así, la herramienta señala y una persona decide.

## 6. Arquitectura

| Módulo | Responsabilidad |
|---|---|
| `pdf.py`, `qr.py`, `texto.py` | Lectura del QR por imagen (pypdfium2 + zxing-cpp), decodificación con control de dominio y versión, respaldo por texto (pdfplumber) |
| `modelos.py`, `validacion.py` | Forma según ARCA (Pydantic) y reglas de negocio como funciones puras |
| `pipeline.py`, `exportar.py`, `evaluar.py` | Orquestación de la etapa A, salidas CSV/XLSX y evaluación contra un esperado |
| `tres_vias/carga.py` | Etapa B: validación por fila y cardinalidad antes de cruzar |
| `tres_vias/cotejo.py` | Etapa B: acumulados por línea de OC y reglas |
| `tres_vias/sintetico.py` | Escenario de compras con los PDF de cada factura (demo de punta a punta) |
| `sintetico/` | Generador de facturas ficticias con QR válido y casos sembrados |

Decisiones que vale la pena explicar:

- **`Decimal` de punta a punta.** El JSON del QR se parsea con `json.loads(..., parse_float=Decimal)`. Ningún importe pasa por `float`. El IVA se redondea por alícuota, como en el comprobante.
- **Validar cardinalidad antes de cruzar.** Un `merge` con una clave repetida duplica filas sin avisar. Acá una clave repetida detiene la corrida con el número de fila.
- **El QR es la fuente fiscal; el ERP, la de las líneas.** El QR trae solo el total. Las líneas vienen de la exportación del ERP y se concilian contra ese total.
- **Salidas idempotentes.** Con las mismas entradas y la misma fecha de proceso, todos los CSV y XLSX salen idénticos byte a byte. Los tiempos van a archivos aparte. Hay tests que lo verifican.
- **Sin IA.** Las reglas resuelven el problema. Un LLM local (Ollama) entraría solo si la medición sobre facturas reales muestra que no alcanzan.

Contratos de datos: [docs/esquema-facturas.md](docs/esquema-facturas.md) (etapa A) y [docs/esquema-tres-vias.md](docs/esquema-tres-vias.md) (etapa B).

## 7. Datos

| Conjunto | Contenido | Origen y licencia |
|---|---|---|
| `data/sample/dev/`, `eval/` | 24 y 40 PDF con casos sembrados + `esperado.csv` (etapa A) | Generados por este repo (semillas 1 y 2). MIT |
| `data/sample/tres_vias/dev/`, `eval/` | Escenarios de compras: OC, recepciones, líneas de factura, tributos, 25 y 31 PDF, y `esperado.csv` por documento (27 y 33 documentos) | Generados por este repo (semillas 101 y 102). MIT |
| Especificación del QR | Campos, tipos y ejemplo oficial (usado como test) | [ARCA, QRespecificaciones.pdf](https://www.afip.gob.ar/fe/qr/documentos/QRespecificaciones.pdf), documentación pública |
| Tablas del sistema | Tipos de comprobante, monedas, tipos de documento | [ARCA, Tablas del sistema](https://www.afip.gob.ar/fe/ayuda/tablas.asp), documentación pública |

**Casos sembrados de la etapa A:**
- Comprobantes: Factura A, B y C, nota de crédito, factura de crédito MiPyME, multipágina con el QR en la página 2, dólares con cotización.
- Formato del PDF: escaneo con y sin QR, PDF sin QR.
- QR alterado: Base64 corrupto, dominio no oficial, versión desconocida.
- Datos: CUIT con dígito verificador inválido, importe del QR distinto del impreso.
- Duplicados: comprobante duplicado y archivo duplicado.

**Casos sembrados de la etapa B:**
- Situaciones que deben aprobarse: entregas parciales, percepción de IIBB, OC y factura en dólares, IVA del 10,5 %, precio dentro de la tolerancia.
- Diferencias de precio: precio fuera de tolerancia, precio menor (advertencia).
- Cantidades: recepción insuficiente, cantidad por encima de lo pedido.
- Referencias: OC inexistente, proveedor distinto, OC en dólares con factura en pesos.
- Duplicados: factura cargada dos veces, posible duplicado con otro número.
- Datos y total: fila incompleta, total que no concilia.
- Comprobante: factura sin PDF, nota de crédito.

<details>
<summary>Ejemplo de factura sintética (factura en dólares del lote dev)</summary>

![Factura sintética con QR](docs/img/factura-sintetica.png)

</details>

Los CUITs ficticios tienen dígito verificador válido y siguen el patrón `30-00xxxxxx-x` / `20-00xxxxxx-x` de los ejemplos de la propia especificación de ARCA (`30000000007`). No se verificó que ese rango esté libre en el padrón.

## 8. Resultados medidos

Equipo: Windows 11, Intel i7-13620H, 16 GB de RAM, sin GPU dedicada. Fecha: 17/12/2026. Todos los lotes de evaluación se generaron con otra semilla que los de desarrollo y no se usaron para ajustar reglas.

**Cómo leer estos números:** el generador y el lector se escribieron juntos. Un resultado perfecto prueba que el sistema hace lo que se diseñó (reglas, excepciones, duplicados), **no** que tenga esa precisión con documentos reales de distintos emisores y ERP.

### 8.1 Etapa A: lote de evaluación (40 PDF)

Detalle en [docs/resultados-eval.md](docs/resultados-eval.md).

| Métrica | Resultado (medido) |
|---|---|
| Facturas con todos los campos correctos | 39/39 |
| Resueltas por QR / por texto / a carga manual | 35 / 4 / 1 |
| **Falsos aceptados** (salen ok con un error o debían revisarse) | 0 |
| Falsos bloqueos (a revisión sin motivo) | 0/32 |
| Facturas a revisión detectadas | 8/8 |
| Segundos por archivo, mediana / P95 | ≈ 0,3 / 0,3–0,5 s (varía entre corridas) |

### 8.2 Carga manual vs. script (11 facturas)

| | Tiempo | Errores | Etiqueta |
|---|---|---|---|
| Carga manual | ≈ 23 min | errores de tipeo ocasionales | **Estimación del autor, no cronometrada** |
| Script | ≈ 2–4 s según la corrida | 0 campos incorrectos | **Medido** sobre `factura_001` a `factura_011` del lote eval |

### 8.3 Etapa B: escenario de evaluación (33 documentos)

Detalle y explicación en [docs/resultados-tres-vias-eval.md](docs/resultados-tres-vias-eval.md).

| Métrica (medido) | Corrida 1 | Corrida 2 |
|---|---|---|
| Estado correcto (aprobable / retenida) | 31/33 | 33/33 |
| Retenciones sembradas detectadas | 12/12 | 12/12 |
| **Falsos aprobados** (debían retenerse) | 0 | 0 |
| Falsos bloqueos | 2/21 | 0/21 |
| Tiempo de la conciliación (lote completo) | < 0,1 s | < 0,1 s |

La **corrida 1** encontró un defecto del generador sintético, no de las reglas. Un domicilio largo invadía la columna del CUIT en el PDF, y el respaldo por texto tomaba el CUIT del receptor. La etapa A detectó que el QR y el texto no coincidían y mandó 3 PDF a revisión: el sistema falló hacia el lado seguro (bloqueó, no aprobó). Se corrigió el generador, sin tocar las reglas, y la **corrida 2** se hizo sobre los datos regenerados.

## 9. Limitaciones

**Etapa A**
- El QR trae solo el **encabezado** (total, sin líneas de detalle).
- **No hay constatación online del CAE** (el servicio WSCDC de ARCA requiere certificado). Solo se valida su formato.
- El respaldo por texto cubre el diseño de "Comprobantes en línea". Otros diseños sin QR van a revisión.
- **No hay OCR:** un escaneo sin QR va a carga manual.
- Un QR adulterado se detecta solo si hay texto con el que cruzarlo (no en un escaneo).
- Un PDF con varios comprobantes no está soportado (`QR_MULTIPLES`).
- Las tablas de monedas y documentos de ARCA son de 2010: un código nuevo sale como advertencia.

**Etapa B**
- **Notas de crédito** fuera de alcance: se retienen (`NC_NO_SOPORTADA`) y no restan de lo facturado.
- **OC en dólares con factura en pesos** se retiene (`MONEDA_DISTINTA`). No se convierte por cotización.
- Una unidad por línea (sin conversión caja/unidad), sin devoluciones al proveedor y sin contabilización.
- Factura B: la convención del precio neto está documentada, pero el escenario no la incluye (un comprador Responsable Inscripto recibe A o C).
- En archivos separados por `;` (o celdas de texto de Excel), un número sin coma con forma de miles (`1.234`) se rechaza por ambiguo.

**Uso con doble clic**
- Solo Windows, con Python 3.12 o 3.13. La carpeta del programa no debe superar 120 caracteres de ruta (límite de 260 de Windows); el instalador lo verifica.
- Los archivos `.bat` no están firmados digitalmente: Windows puede mostrar un aviso la primera vez (la guía explica cómo seguir).

## 10. Próximos pasos

- **Cronometrar la carga manual** de las 11 facturas y contar los errores con `evaluar` (protocolo en [docs/medicion.md](docs/medicion.md)), para reemplazar la estimación de la sección 8.2.
- **Medir con facturas reales**, procesadas localmente desde `data/privado/` (excluida de git), publicando solo métricas agregadas.
- Etapa B: notas de crédito que restan de lo facturado; conversión por cotización entre monedas; conversión de unidades.
- Etapa A: segundo diseño de factura y escaneo rotado y con ruido en el lote sintético; OCR para escaneos sin QR si la medición real lo justifica.
- Respaldo con un LLM local (Ollama, salida validada con Pydantic) **solo si** las reglas fallan en facturas reales, comparado contra ellas sobre el mismo lote.
- Las OC y recepciones sintéticas pueden alimentar el proyecto F3 (OTIF de proveedores en Power BI).

## 11. Licencia y atribuciones

Código y datos sintéticos: [MIT](LICENSE).

Dependencias (se instalan aparte, no se redistribuyen): [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp) (Apache-2.0), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (Apache-2.0 / BSD-3-Clause; incluye PDFium), [pdfplumber](https://github.com/jsvine/pdfplumber) (MIT), [Pydantic](https://github.com/pydantic/pydantic) (MIT), [openpyxl](https://foss.heptapod.net/openpyxl/openpyxl) (MIT), [ReportLab](https://www.reportlab.com/) (BSD), [Faker](https://github.com/joke2k/faker) (MIT), [Pillow](https://github.com/python-pillow/Pillow) (MIT-CMU), [pytest](https://github.com/pytest-dev/pytest) (MIT).

El formato del QR y las tablas del sistema provienen de documentación pública de ARCA. Este proyecto no está asociado a ARCA.
