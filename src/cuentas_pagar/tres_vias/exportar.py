"""Salidas del control de 3 vías: CSV exactos y un XLSX para revisión humana."""

from __future__ import annotations

from collections import Counter
from dataclasses import asdict, fields
from datetime import date, datetime
from pathlib import Path

from openpyxl import Workbook

from ..exportar import agregar_hoja, escribir_csv, reempaquetar_determinista
from .cotejo import Conciliacion, ResultadoDocumento, ResultadoLinea, SaldoOC
from .modelos import ExcepcionTV

COL_DOCUMENTOS = [f.name for f in fields(ResultadoDocumento)]
COL_LINEAS = [f.name for f in fields(ResultadoLinea)]
COL_SALDOS = [f.name for f in fields(SaldoOC)]
COL_EXCEPCIONES = list(ExcepcionTV.model_fields)


def resumen(c: Conciliacion) -> dict:
    """Solo conteos: apto para mostrar en consola en modo privado."""
    return {
        "documentos": len(c.documentos),
        "estado": dict(sorted(Counter(d.estado for d in c.documentos).items())),
        "lineas": len(c.lineas),
        "excepciones": dict(sorted(Counter(e.codigo for e in c.excepciones).items())),
    }


def escribir_salidas(salida: Path, c: Conciliacion, fecha_proceso: date) -> dict[str, Path]:
    salida.mkdir(parents=True, exist_ok=True)
    rutas = {
        "documentos": salida / "documentos_tres_vias.csv",
        "lineas": salida / "lineas_tres_vias.csv",
        "saldos": salida / "saldos_oc.csv",
        "excepciones": salida / "excepciones_tres_vias.csv",
        "reporte": salida / "tres_vias.xlsx",
    }
    escribir_csv(rutas["documentos"], COL_DOCUMENTOS, [asdict(d) for d in c.documentos])
    escribir_csv(rutas["lineas"], COL_LINEAS, [asdict(l) for l in c.lineas])
    escribir_csv(rutas["saldos"], COL_SALDOS, [asdict(s) for s in c.saldos])
    escribir_csv(rutas["excepciones"], COL_EXCEPCIONES, [e.model_dump() for e in c.excepciones])

    wb = Workbook()
    wb.remove(wb.active)
    momento = datetime(fecha_proceso.year, fecha_proceso.month, fecha_proceso.day)
    wb.properties.created = wb.properties.modified = momento
    wb.properties.creator = "cuentas-pagar"

    r = resumen(c)
    filas = [["Fecha de proceso", fecha_proceso.isoformat()], ["Documentos", r["documentos"]], ["Líneas", r["lineas"]]]
    filas += [[f"Estado: {k}", v] for k, v in r["estado"].items()]
    filas += [[f"Motivo: {k}", v] for k, v in r["excepciones"].items()]
    agregar_hoja(wb, "Resumen", ["Indicador", "Valor"], filas)

    def tabla(titulo, columnas, filas_dict, rojo):
        filas_l = [[f.get(col) for col in columnas] for f in filas_dict]
        agregar_hoja(wb, titulo, columnas, filas_l, marcar_fila=lambda fila: rojo(dict(zip(columnas, fila))))

    tabla("Documentos", COL_DOCUMENTOS, [asdict(d) for d in c.documentos], lambda f: f["estado"] == "retenida")
    tabla("Líneas", COL_LINEAS, [asdict(l) for l in c.lineas], lambda f: f["estado"] == "retener")
    tabla("Saldos OC", COL_SALDOS, [asdict(s) for s in c.saldos], lambda f: f["pendiente_facturar"] < 0)
    tabla("Excepciones", COL_EXCEPCIONES, [e.model_dump() for e in c.excepciones], lambda f: f["severidad"] == "error")

    wb.save(rutas["reporte"])
    reempaquetar_determinista(rutas["reporte"], momento)
    return rutas
