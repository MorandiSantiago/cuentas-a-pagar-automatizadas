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
