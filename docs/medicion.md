# Cómo se mide

Regla del proyecto: **solo se publica lo que se midió**, con el tamaño de muestra y el método. Hay tres mediciones.

## 1. Lote sintético de evaluación (automática)

- `data/sample/eval/`: 40 PDF generados con la semilla 2, con 12 casos sembrados y su verdad de referencia en `esperado.csv`.
- Se generó una sola vez y no se usó para ajustar reglas: el ajuste se hizo con `data/sample/dev/` (semilla 1).

```powershell
cuentas-pagar procesar data/sample/eval --salida salida/eval --fecha-proceso 2026-12-17
cuentas-pagar evaluar salida/eval/facturas.csv data/sample/eval/esperado.csv --informe docs/resultados-eval.md
```

**Qué demuestra y qué no:** el generador y el lector se escribieron juntos y hay un único diseño de factura. Un resultado perfecto acá prueba que el pipeline hace lo que se diseñó (reglas, excepciones, duplicados, idempotencia). **No** mide la precisión sobre facturas reales: eso lo miden las secciones 2 y 3.

## 2. Línea base manual (la hace una persona, con cronómetro)

Compara la carga a mano con el script sobre **las mismas 11 facturas** (`factura_001` a `factura_011` del lote eval: 10 normales y 1 en dólares).

1. Generar la planilla:
   ```powershell
   cuentas-pagar plantilla data/sample/eval --cantidad 11 --destino salida/manual/carga_manual.xlsx
   ```
2. Abrir `carga_manual.xlsx` y los PDF. **Iniciar el cronómetro.**
3. Por cada factura, cargar `cuit_emisor`, `tipo_cmp`, `pto_vta`, `nro_cmp`, `fecha`, `importe`, `moneda`, `ctz` y `cod_aut`, como en una carga real (sin copiar y pegar desde el PDF si en tu flujo real se tipea).
4. **Detener el cronómetro** y anotar los minutos totales. Guardar el archivo.
5. Medir los errores de la carga manual:
   ```powershell
   cuentas-pagar evaluar salida/manual/carga_manual.xlsx data/sample/eval/esperado.csv --solo-presentes --titulo "Carga manual (11 facturas)"
   ```
6. El tiempo del script sobre esas mismas 11 facturas sale de `salida/eval/tiempos.csv` (suma de `factura_001` a `factura_011`).

Se reporta: minutos manuales vs. segundos del script, y campos con error en cada caso. Con 11 facturas y una sola persona, la muestra es chica: se publica como tal, sin extrapolar ahorros mensuales.

## 3. Facturas reales (privadas, nunca entran al repositorio)

`data/privado/` está excluida por `.gitignore`. Con una entrada dentro de esa carpeta, la consola muestra **solo métricas agregadas** y el detalle se guarda en `data/privado/salida/`.

1. Copiar los PDF a `data/privado/facturas/`.
2. Crear la planilla de valores esperados (queda dentro de la carpeta privada):
   ```powershell
   cuentas-pagar plantilla data/privado/facturas
   ```
3. Completar `data/privado/esperado.xlsx` mirando cada PDF (los valores verdaderos de cada factura).
4. Procesar y evaluar:
   ```powershell
   cuentas-pagar procesar data/privado/facturas
   cuentas-pagar evaluar data/privado/salida/facturas.csv data/privado/esperado.xlsx --titulo "Facturas reales"
   ```
5. Publicar en el README solo la tabla agregada (cantidad de facturas, % leídas por QR, % de campos correctos, falsos aceptados). Antes de cada commit: `git status` y `git check-ignore data/privado/<archivo>`.

## 4. Prueba de usabilidad (sin conocimientos de programación)

Objetivo: medir si alguien de administración puede instalarlo y usarlo **solo con la guía** ([docs/guia-paso-a-paso.md](guia-paso-a-paso.md)), y encontrar dónde se traba.

**Preparación**
- Una PC con Windows en la que el programa **no** esté instalado. Mejor si tampoco tiene Python: es el caso más exigente.
- Los datos de ejemplo, para no usar datos reales, en dos rondas:
  - **Ronda 1 (paso 1):** copiar a `mis-facturas` los PDF de `data/sample/dev/`. Tiene facturas con problemas sembrados.
  - **Ronda 2 (pasos 1 y 2):** vaciar `mis-facturas`, copiar ahí los PDF de `data/sample/tres_vias/dev/pdf/` y copiar a `mis-datos-erp` los CSV de `data/sample/tres_vias/dev/`.
- Una planilla de registro con estas columnas: `paso`, `inicio`, `fin`, `minutos`, `se trabó (sí/no)`, `qué pasó`, `cómo lo resolvió`, `cambio sugerido a la guía`.

**Ejecución**
1. Bajar el ZIP **desde GitHub**, no copiar la carpeta del repo, siguiendo la guía desde el punto 1. Cronometrar cada punto por separado:
   - instalar Python;
   - bajar y extraer;
   - `instalar.bat`;
   - ronda 1: paso 1 y lectura de su reporte;
   - ronda 2: paso 1 y paso 2, y lectura del reporte del paso 2.
2. No pedir ayuda ni buscar fuera de la guía. Si alguien observa, no interviene: anota.
3. Cada vez que haya una duda o un error, anotar el paso, el mensaje exacto (o una foto de la pantalla) y cuánto tiempo llevó resolverlo.
4. Al terminar, responder tres preguntas de comprensión con los reportes abiertos:
   - Ronda 1: ¿qué facturas no hay que cargar y por qué?
   - Ronda 2: ¿qué factura cobra más que la OC?
   - Ronda 2: ¿qué factura se facturó antes de recibirse completa?

**Qué se informa**
- Minutos por paso y totales, cronometrados.
- Cantidad de trabas y en qué paso ocurrieron, con una cita breve de qué pasó.
- Las respuestas a las tres preguntas (correctas o no).
- Los cambios que se hicieron a la guía o a los `.bat` por cada traba.

Con una sola persona, el resultado es cualitativo: sirve para mejorar la guía, no para afirmar que "cualquiera lo instala en X minutos". Para publicar un tiempo, repetir la prueba con varias personas y reportar el rango.
