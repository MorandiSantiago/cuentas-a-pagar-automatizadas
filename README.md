# Cuentas a pagar automatizadas · Etapa A: lector de facturas por QR fiscal

Lee una carpeta de facturas PDF de proveedores argentinos, extrae los datos fiscales del **QR de ARCA**, los valida y deja en una planilla lo que se puede cargar y lo que necesita revisión, con el motivo.

> **Datos 100 % sintéticos.** Todas las facturas del repositorio son ficticias, generadas con Faker y marcadas "DOCUMENTO FICTICIO". No contienen CUITs, facturas ni datos personales reales.

## 1. Problema de negocio

En cuentas a pagar, cada factura de proveedor que llega por mail se carga a mano en el ERP o en una planilla: CUIT, tipo, punto de venta, número, fecha, importe, moneda y CAE. Es una tarea repetitiva con errores de tipeo, y una factura duplicada o adulterada puede terminar pagándose.

Desde la [RG 4892/2020](https://www.argentina.gob.ar/normativa/nacional/norma-345661/texto), toda factura electrónica argentina trae un QR que contiene justamente esos datos en un JSON. **Para leerlos no hace falta IA**: hace falta leer el QR y validar bien.

## 2. Proceso actual

```mermaid
flowchart LR
    A[Factura PDF por mail] --> B[Abrir el PDF]
    B --> C[Tipear 9 campos en el ERP o en Excel]
    C --> D{¿Se controla?}
    D -- a veces --> E[Verificar en la web de ARCA]
    D -- casi nunca --> F[Buscar duplicados a mano]
    E --> G[Aprobación y pago]
    F --> G
    D -- no --> G
```

## 3. Solución

```mermaid
flowchart LR
    P[Carpeta de PDFs] --> Q{QR fiscal}
    Q -- válido --> V[Validar forma y reglas]
    Q -- no hay / inválido --> T{Texto del PDF}
    T -- completo --> V
    T -- no hay --> M[Carga manual]
    V --> X[Cruce QR vs. texto]
    X --> D[Duplicados: archivo, comprobante, histórico]
    D --> S[facturas.csv + excepciones.csv + reporte.xlsx]
```

1. **QR primero.** Cada página se renderiza como imagen y se busca el QR (funciona igual en PDF digital o escaneado). Se acepta solo si apunta a `arca.gob.ar` o `afip.gob.ar` `/fe/qr/` y si la versión del formato es conocida.
2. **Validación determinística.** La forma de cada campo según la especificación de ARCA (Pydantic). Después las reglas de negocio: dígito verificador del CUIT, tablas oficiales de comprobantes, monedas y documentos, fecha no futura, cotización coherente e importe positivo.
3. **Cruce QR vs. texto.** Si el QR dice un importe y el PDF muestra otro, la factura va a revisión: es una posible adulteración.
4. **Respaldo por texto** (pdfplumber + expresiones regulares) cuando no hay QR utilizable. Si tampoco hay texto (un escaneo sin QR), la factura va a carga manual.
5. **Duplicados:** el mismo archivo dos veces (SHA-256), el mismo comprobante en otro archivo, o uno que ya figura en cargas previas (`--historico`).

Cada factura sale `ok` o `revisar`, y cada problema queda en `excepciones.csv` con su código, campo, página y detalle:

![Hoja de excepciones del reporte](docs/img/reporte-excepciones.png)

## 4. Arquitectura

| Módulo | Responsabilidad |
|---|---|
| `pdf.py` | Renderiza páginas (pypdfium2) y lee QR (zxing-cpp); extrae texto (pdfplumber) |
| `qr.py` | URL → Base64 → JSON, con control de dominio y versión |
| `modelos.py` | `DatosQR` (forma según ARCA), `Factura` (esquema publicado), catálogo de excepciones |
| `validacion.py` | Reglas de negocio y cruce QR vs. texto (funciones puras) |
| `texto.py` | Respaldo por texto: mismas claves que el JSON del QR |
| `pipeline.py` | Orquesta por archivo y por lote; duplicados |
| `exportar.py` | CSV exactos y XLSX para lectura humana |
| `evaluar.py` | Compara una salida contra un esperado etiquetado |
| `sintetico/` | Generador de facturas ficticias con QR válido y casos sembrados |

Decisiones que vale la pena explicar:

- **`Decimal` de punta a punta.** El JSON del QR se parsea con `json.loads(..., parse_float=Decimal)`: un importe nunca pasa por `float`.
- **Forma y negocio separados.** Pydantic informa todos los campos mal formados a la vez; las reglas de negocio son funciones puras, fáciles de testear.
- **Salida idempotente.** Con la misma carpeta y la misma fecha de proceso, `facturas.csv`, `excepciones.csv` y `reporte.xlsx` salen idénticos byte a byte. Los tiempos van aparte, a `tiempos.csv`. Hay un test que lo verifica.
- **Cardinalidad explícita:** una fila por PDF, siempre, aunque falle la lectura.
- **Sin IA en esta etapa.** El QR resuelve el caso principal. Un LLM local (Ollama) entraría solo si la medición sobre facturas reales muestra que las reglas no alcanzan.

El contrato de salida, que usará la etapa B (control de 3 vías), está en [docs/esquema-facturas.md](docs/esquema-facturas.md).

## 5. Cómo correrlo (Windows, PowerShell, Python 3.12)

```powershell
py -3.12 -m venv .venv
.venv\Scripts\pip install -e .
.venv\Scripts\cuentas-pagar procesar data/sample/dev
```

Las salidas quedan en `salida/`. Otros comandos:

```powershell
cuentas-pagar generar --lote eval                     # regenera un lote sintético (reproducible)
cuentas-pagar procesar <carpeta> --historico salida/facturas.csv
cuentas-pagar evaluar salida/facturas.csv data/sample/dev/esperado.csv
cuentas-pagar plantilla <carpeta>                     # planilla para cargar valores esperados a mano
pip install -e .[dev]; pytest                         # 97 tests
```

## 6. Datos

| Conjunto | Contenido | Origen y licencia |
|---|---|---|
| `data/sample/dev/` | 24 PDF (12 normales + 12 casos sembrados) + `esperado.csv` | Generados por este repo (semilla 1). MIT |
| `data/sample/eval/` | 40 PDF (28 normales + 12 casos sembrados) + `esperado.csv` | Generados por este repo (semilla 2). MIT |
| Especificación del QR | Campos, tipos y ejemplo oficial (usado como test) | [ARCA, QRespecificaciones.pdf](https://www.afip.gob.ar/fe/qr/documentos/QRespecificaciones.pdf), documentación pública |
| Tablas del sistema | Tipos de comprobante, monedas, tipos de documento | [ARCA, Tablas del sistema](https://www.afip.gob.ar/fe/ayuda/tablas.asp), documentación pública |

Casos sembrados: Factura A, B y C, nota de crédito, factura de crédito MiPyME, multipágina con el QR en la página 2, dólares con cotización, escaneo con y sin QR, PDF sin QR, QR con Base64 corrupto, QR con dominio no oficial, QR con versión desconocida, CUIT con dígito verificador inválido, importe del QR distinto del impreso, comprobante duplicado y archivo duplicado.

<details>
<summary>Ejemplo de factura sintética (factura en dólares del lote dev)</summary>

![Factura sintética con QR](docs/img/factura-sintetica.png)

</details>

Los CUITs ficticios tienen dígito verificador válido y siguen el patrón `30-00xxxxxx-x` / `20-00xxxxxx-x` de los ejemplos de la propia especificación de ARCA (`30000000007`). No se verificó que ese rango esté libre en el padrón.

## 7. Resultados medidos

Equipo: Windows 11, Intel i7-13620H, 16 GB de RAM, sin GPU dedicada. Fecha: 17/12/2026.

### 7.1 Lote sintético de evaluación (40 PDF)

Lote generado una vez con otra semilla y no usado para ajustar reglas (el ajuste se hizo con `dev`). Detalle completo en [docs/resultados-eval.md](docs/resultados-eval.md).

| Métrica | Resultado |
|---|---|
| Facturas con todos los campos correctos | 39/39 |
| Resueltas por QR / por texto / a carga manual | 35 / 4 / 1 |
| **Falsos aceptados** (salen ok con un error o debían revisarse) | 0 |
| Falsos bloqueos (a revisión sin motivo) | 0/32 |
| Facturas a revisión detectadas | 8/8 |
| Segundos por archivo, mediana / P95 | ≈ 0,35 / 0,5 s (varía entre corridas) |

**Cómo leer esto:** el generador y el lector se escribieron juntos y hay un solo diseño de factura. El resultado prueba que el pipeline hace lo que se diseñó (reglas, excepciones, duplicados), **no** que tenga esa precisión con facturas reales.

### 7.2 Carga manual vs. script (11 facturas)

| | Tiempo | Errores | Etiqueta |
|---|---|---|---|
| Carga manual | ≈ 23 min | errores de tipeo ocasionales | **Estimación del autor, no cronometrada** |
| Script | ≈ 2–4 s según la corrida | 0 campos incorrectos | **Medido** sobre `factura_001` a `factura_011` del lote eval |

La carga manual cronometrada y la medición con facturas reales están en [Próximos pasos](#9-próximos-pasos).

## 8. Limitaciones

- El QR trae solo el **encabezado** (total, sin líneas de detalle).
- **No hay constatación online del CAE** (el servicio WSCDC de ARCA requiere certificado). Solo se valida su formato.
- El respaldo por texto cubre el diseño de "Comprobantes en línea". Otros diseños sin QR van a revisión.
- **No hay OCR:** un escaneo sin QR va a carga manual.
- Un QR adulterado se detecta solo si hay texto con el que cruzarlo (no en un escaneo).
- Un PDF con varios comprobantes no está soportado (`QR_MULTIPLES`).
- Las tablas de monedas y documentos de ARCA son de 2010: un código nuevo sale como advertencia, no como error.

## 9. Próximos pasos

- **Cronometrar la carga manual** de las 11 facturas y contar los errores con `evaluar` (protocolo en [docs/medicion.md](docs/medicion.md)), para reemplazar la estimación de la sección 7.2.
- **Medir con facturas reales**, procesadas localmente desde `data/privado/` (excluida de git), publicando solo métricas agregadas.
- **Etapa B:** control de 3 vías (factura, orden de compra y recepción) a partir de `facturas.csv`.
- v0.2: segundo diseño de factura y escaneo rotado y con ruido en el lote sintético.
- OCR (OCRmyPDF + Tesseract) para escaneos sin QR, si la medición sobre facturas reales lo justifica.
- Respaldo con un LLM local (Ollama, salida validada con Pydantic) **solo si** las reglas fallan en facturas reales, comparado contra ellas sobre el mismo lote.

## 10. Licencia y atribuciones

Código y datos sintéticos: [MIT](LICENSE).

Dependencias (se instalan aparte, no se redistribuyen): [zxing-cpp](https://github.com/zxing-cpp/zxing-cpp) (Apache-2.0), [pypdfium2](https://github.com/pypdfium2-team/pypdfium2) (Apache-2.0 / BSD-3-Clause; incluye PDFium), [pdfplumber](https://github.com/jsvine/pdfplumber) (MIT), [Pydantic](https://github.com/pydantic/pydantic) (MIT), [openpyxl](https://foss.heptapod.net/openpyxl/openpyxl) (MIT), [ReportLab](https://www.reportlab.com/) (BSD), [Faker](https://github.com/joke2k/faker) (MIT), [Pillow](https://github.com/python-pillow/Pillow) (MIT-CMU), [pytest](https://github.com/pytest-dev/pytest) (MIT).

El formato del QR y las tablas del sistema provienen de documentación pública de ARCA. Este proyecto no está asociado a ARCA.
