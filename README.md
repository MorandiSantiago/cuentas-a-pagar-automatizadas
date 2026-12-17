# Cuentas a pagar automatizadas: del QR fiscal al control de 3 vías

Automatiza dos tareas de cuentas a pagar en empresas argentinas, con reglas determinísticas y sin IA:

| Etapa | Qué hace | Versión |
|---|---|---|
| **A. Lector de facturas** | Lee el **QR fiscal de ARCA** de cada PDF de proveedor, valida los datos y deja lo que se puede cargar y lo que necesita revisión | `v0.1.0` |
| **B. Control de 3 vías** | Coteja cada línea de factura contra la **orden de compra** y la **recepción**, y explica por qué una factura queda retenida | `v0.2.0` |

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

Cada documento sale aprobable o retenido, con sus motivos:

![Documentos del control de 3 vías: retenidas en rojo con su motivo](docs/img/tres-vias-documentos.png)

<details>
<summary>Detalle de cada excepción, con archivo y fila de origen</summary>

![Excepciones del control de 3 vías](docs/img/tres-vias-excepciones.png)

</details>

## 4. Arquitectura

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

## 5. Cómo correrlo (Windows, PowerShell, Python 3.12)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\cuentas-pagar procesar data/sample/dev
```

**Demo de punta a punta** (PDF → etapa A → etapa B):

```powershell
.venv\Scripts\cuentas-pagar procesar data/sample/tres_vias/dev/pdf --salida salida/demo
.venv\Scripts\cuentas-pagar conciliar data/sample/tres_vias/dev --facturas salida/demo/facturas.csv --salida salida/demo
```

Otros comandos:

```powershell
cuentas-pagar generar --lote eval                 # lote sintético de la etapa A (reproducible)
cuentas-pagar generar-escenario --lote eval       # escenario de compras de la etapa B
cuentas-pagar evaluar salida/facturas.csv data/sample/dev/esperado.csv
cuentas-pagar evaluar-conciliacion salida/demo/documentos_tres_vias.csv data/sample/tres_vias/dev/esperado.csv
cuentas-pagar conciliar <carpeta> --facturas <facturas.csv> --tol-precio-pct 2 --tol-precio-monto 1000
pip install -e .[dev]; pytest                     # 116 tests
```

## 6. Datos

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

## 7. Resultados medidos

Equipo: Windows 11, Intel i7-13620H, 16 GB de RAM, sin GPU dedicada. Fecha: 17/12/2026. Todos los lotes de evaluación se generaron con otra semilla que los de desarrollo y no se usaron para ajustar reglas.

**Cómo leer estos números:** el generador y el lector se escribieron juntos. Un resultado perfecto prueba que el sistema hace lo que se diseñó (reglas, excepciones, duplicados), **no** que tenga esa precisión con documentos reales de distintos emisores y ERP.

### 7.1 Etapa A: lote de evaluación (40 PDF)

Detalle en [docs/resultados-eval.md](docs/resultados-eval.md).

| Métrica | Resultado (medido) |
|---|---|
| Facturas con todos los campos correctos | 39/39 |
| Resueltas por QR / por texto / a carga manual | 35 / 4 / 1 |
| **Falsos aceptados** (salen ok con un error o debían revisarse) | 0 |
| Falsos bloqueos (a revisión sin motivo) | 0/32 |
| Facturas a revisión detectadas | 8/8 |
| Segundos por archivo, mediana / P95 | ≈ 0,3 / 0,3–0,5 s (varía entre corridas) |

### 7.2 Carga manual vs. script (11 facturas)

| | Tiempo | Errores | Etiqueta |
|---|---|---|---|
| Carga manual | ≈ 23 min | errores de tipeo ocasionales | **Estimación del autor, no cronometrada** |
| Script | ≈ 2–4 s según la corrida | 0 campos incorrectos | **Medido** sobre `factura_001` a `factura_011` del lote eval |

### 7.3 Etapa B: escenario de evaluación (33 documentos)

Detalle y explicación en [docs/resultados-tres-vias-eval.md](docs/resultados-tres-vias-eval.md).

| Métrica (medido) | Corrida 1 | Corrida 2 |
|---|---|---|
| Estado correcto (aprobable / retenida) | 31/33 | 33/33 |
| Retenciones sembradas detectadas | 12/12 | 12/12 |
| **Falsos aprobados** (debían retenerse) | 0 | 0 |
| Falsos bloqueos | 2/21 | 0/21 |
| Tiempo de la conciliación (lote completo) | < 0,1 s | < 0,1 s |

La **corrida 1** encontró un defecto del generador sintético, no de las reglas. Un domicilio largo invadía la columna del CUIT en el PDF, y el respaldo por texto tomaba el CUIT del receptor. La etapa A detectó que el QR y el texto no coincidían y mandó 3 PDF a revisión: el sistema falló hacia el lado seguro (bloqueó, no aprobó). Se corrigió el generador, sin tocar las reglas, y la **corrida 2** se hizo sobre los datos regenerados.

## 8. Limitaciones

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

## 9. Próximos pasos

- **Cronometrar la carga manual** de las 11 facturas y contar los errores con `evaluar` (protocolo en [docs/medicion.md](docs/medicion.md)), para reemplazar la estimación de la sección 7.2.
- **Medir con facturas reales**, procesadas localmente desde `data/privado/` (excluida de git), publicando solo métricas agregadas.
- Etapa B: notas de crédito que restan de lo facturado; conversión por cotización entre monedas; conversión de unidades.
- Etapa A: segundo diseño de factura y escaneo rotado y con ruido en el lote sintético; OCR para escaneos sin QR si la medición real lo justifica.
- Respaldo con un LLM local (Ollama, salida validada con Pydantic) **solo si** las reglas fallan en facturas reales, comparado contra ellas sobre el mismo lote.
- Las OC y recepciones sintéticas pueden alimentar el proyecto F3 (OTIF de proveedores en Power BI).

## 10. Licencia y atribuciones

Código y datos sintéticos: [MIT](LICENSE).

Dependencias (se instalan aparte, no se redistribuyen): [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp) (Apache-2.0), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (Apache-2.0 / BSD-3-Clause; incluye PDFium), [pdfplumber](https://github.com/jsvine/pdfplumber) (MIT), [Pydantic](https://github.com/pydantic/pydantic) (MIT), [openpyxl](https://foss.heptapod.net/openpyxl/openpyxl) (MIT), [ReportLab](https://www.reportlab.com/) (BSD), [Faker](https://github.com/joke2k/faker) (MIT), [Pillow](https://github.com/python-pillow/Pillow) (MIT-CMU), [pytest](https://github.com/pytest-dev/pytest) (MIT).

El formato del QR y las tablas del sistema provienen de documentación pública de ARCA. Este proyecto no está asociado a ARCA.
