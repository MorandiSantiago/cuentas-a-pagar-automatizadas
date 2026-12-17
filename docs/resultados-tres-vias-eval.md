# Control de 3 vías: resultados del escenario eval (semilla 102)

Escenario: 33 documentos del ERP, 31 PDF, 17 casos sembrados y 12 facturas normales. Se generó con otra semilla que el de desarrollo (101) y no se usó para ajustar reglas. Fecha: 17/12/2026. Equipo: Windows 11, i7-13620H, 16 GB, sin GPU.

Se informan **dos corridas**, porque la primera encontró un defecto del generador sintético.

## Corrida 1: primera ejecución

Documentos evaluados: 33

| Métrica | Resultado |
|---|---|
| Estado correcto (aprobable / retenida) | 31/33 (93.9 %) |
| Motivos exactamente iguales a los esperados | 30/33 (90.9 %) |
| Retenciones sembradas detectadas | 12/12 (100.0 %) |
| **Falsos aprobados** (debían retenerse) | 0 |
| Falsos bloqueos (retenidas sin motivo) | 2/21 (9.5 %) |
| Motivos esperados no detectados / no esperados | 0 / 3 |
| Tiempo de la conciliación (lote completo) | 0.04 s |

Diferencias:

- DOC-00008 (nota_de_credito (factura)): esperado aprobable [], obtenido retenida ['FACTURA_NO_VALIDADA']
- DOC-00009 (nota_de_credito): esperado retenida ['NC_NO_SOPORTADA'], obtenido retenida ['FACTURA_NO_VALIDADA', 'NC_NO_SOPORTADA']
- DOC-00020 (normal): esperado aprobable [], obtenido retenida ['FACTURA_NO_VALIDADA']

**Causa de las diferencias de la corrida 1.** No fue un error de las reglas de cotejo. En el generador de PDF, el domicilio de un proveedor ficticio era tan largo que invadía la columna del CUIT. pdfplumber mezcló ambos textos ("Tierra del Fueg**CoUIT**") y el respaldo por texto tomó como emisor el CUIT del receptor. La etapa A cruzó el QR contra ese texto, detectó la diferencia y mandó los 3 PDF a revisión. Así, el control de 3 vías los marcó `FACTURA_NO_VALIDADA`: **2 bloqueos indebidos y ninguna aprobación indebida**. El sistema falló hacia el lado seguro.

**Corrección.** El generador ahora recorta el domicilio al ancho de su columna, como haría un sistema de facturación real. No se tocaron las reglas de lectura ni las de cotejo. Se regeneraron todos los lotes sintéticos. Los resultados de la etapa A no cambiaron (39/39 campos correctos, 0 falsos aceptados).

**Lección para facturas reales.** El respaldo por texto depende del diseño del PDF. Por eso el QR es la fuente principal y el texto solo se usa para cruzar o como respaldo.

## Corrida 2: después de corregir el generador

Documentos evaluados: 33

| Métrica | Resultado |
|---|---|
| Estado correcto (aprobable / retenida) | 33/33 (100.0 %) |
| Motivos exactamente iguales a los esperados | 33/33 (100.0 %) |
| Retenciones sembradas detectadas | 12/12 (100.0 %) |
| **Falsos aprobados** (debían retenerse) | 0 |
| Falsos bloqueos (retenidas sin motivo) | 0/21 (0.0 %) |
| Motivos esperados no detectados / no esperados | 0 / 0 |
| Tiempo de la conciliación (lote completo) | 0.01 s |
