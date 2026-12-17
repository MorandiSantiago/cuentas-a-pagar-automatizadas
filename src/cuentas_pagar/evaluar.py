"""Evaluación: compara una salida (facturas.csv o una planilla manual) contra un esperado etiquetado.

Antes de cruzar se valida la cardinalidad: `archivo` debe ser único en ambos lados.
En el esperado solo `archivo` es obligatorio. Las columnas metodo, estado y
codigos son opcionales (en facturas reales suele conocerse solo el valor de cada
campo). Los campos vacíos no se evalúan.

Ambos lados pueden ser CSV (separador , o ;) o XLSX, y los valores cargados a
mano pueden venir en formato argentino (1.234,56 · 13/10/2026 · 30-00000000-7).

La métrica principal es la de *falsos aceptados*: facturas que salen "ok" pero
tienen un campo mal o debían ir a revisión. Es el error caro en cuentas a pagar.
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from openpyxl import load_workbook

from .cuit import normalizar
from .importes import ImporteInvalido, leer_importe_ar
from .pipeline import percentil

CAMPOS = ("cuit_emisor", "tipo_cmp", "pto_vta", "nro_cmp", "fecha", "importe", "moneda", "ctz", "cod_aut")
_NUMERICOS = {"tipo_cmp", "pto_vta", "nro_cmp", "importe", "ctz"}
_DECIMAL_PUNTO = re.compile(r"^-?\d+(\.\d+)?$")
_FECHA_AR = re.compile(r"^(\d{1,2})/(\d{1,2})/(\d{4})$")


class ErrorCardinalidad(ValueError):
    pass


@dataclass
class Evaluacion:
    archivos: int = 0
    campos: dict[str, list[int]] = field(default_factory=dict)  # campo -> [correctos, evaluados]
    completos: list[int] = field(default_factory=lambda: [0, 0])  # facturas con todos los campos bien
    metodo: Counter = field(default_factory=Counter)
    metodo_coincide: list[int] = field(default_factory=lambda: [0, 0])
    estado: Counter = field(default_factory=Counter)  # (esperado, obtenido) -> n
    falsos_aceptados: int = 0
    falsos_bloqueos: int = 0
    sembradas: list[int] = field(default_factory=lambda: [0, 0])  # [detectadas, total]
    codigos_extra: int = 0
    tiempos: list[float] = field(default_factory=list)
    diferencias: list[str] = field(default_factory=list)  # detalle por archivo (no se muestra en modo privado)


def _celda(valor: object) -> str:
    if valor is None:
        return ""
    if isinstance(valor, datetime):
        return valor.date().isoformat()
    if isinstance(valor, date):
        return valor.isoformat()
    if isinstance(valor, float):
        return format(Decimal(repr(valor)), "f")
    return str(valor).strip()


def leer_tabla(ruta: Path) -> list[dict]:
    """Lee CSV (UTF-8, con o sin BOM, separador , o ;) o la primera hoja de un XLSX."""
    if ruta.suffix.lower() == ".xlsx":
        wb = load_workbook(ruta, read_only=True, data_only=True)
        filas = list(wb.worksheets[0].iter_rows(values_only=True))
        wb.close()
        if not filas:
            return []
        encabezado = [_celda(c) for c in filas[0]]
        return [
            dict(zip(encabezado, (_celda(c) for c in fila)))
            for fila in filas[1:]
            if any(c is not None and str(c).strip() for c in fila)
        ]
    with ruta.open(encoding="utf-8-sig", newline="") as f:
        primera = f.readline()
        f.seek(0)
        separador = ";" if primera.count(";") > primera.count(",") else ","
        return list(csv.DictReader(f, delimiter=separador))


def _normalizar(campo: str, valor: str) -> str | None:
    """Lleva un valor cargado a mano a la forma canónica. None si no se puede leer."""
    valor = (valor or "").strip()
    if campo in _NUMERICOS:
        try:
            if _DECIMAL_PUNTO.match(valor):
                return str(Decimal(valor).normalize())
            return str(leer_importe_ar(valor, decimales_max=6).normalize())
        except (InvalidOperation, ImporteInvalido):
            return None
    if campo == "fecha" and (m := _FECHA_AR.match(valor)):
        dia, mes, anio = (int(x) for x in m.groups())
        try:
            return date(anio, mes, dia).isoformat()
        except ValueError:
            return None
    if campo in ("cuit_emisor", "cod_aut"):
        return normalizar(valor)
    return valor.upper() if campo == "moneda" else valor


def _indexar(filas: list[dict], origen: str) -> dict[str, dict]:
    conteo = Counter(f["archivo"] for f in filas)
    repetidos = [a for a, n in conteo.items() if n > 1]
    if repetidos:
        raise ErrorCardinalidad(f"{origen}: 'archivo' repetido en {len(repetidos)} filas")
    return {f["archivo"]: f for f in filas}


def _iguales(campo: str, obtenido: str, esperado: str) -> bool:
    a, b = _normalizar(campo, obtenido), _normalizar(campo, esperado)
    return a is not None and a == b  # 1158.218900 == 1158.2189 == 1.158,2189


def evaluar(obtenido: Path, esperado: Path, solo_presentes: bool = False) -> Evaluacion:
    """`solo_presentes`: evalúa solo los archivos que figuran en `obtenido` (p. ej. una carga manual parcial)."""
    obtenidas = _indexar(leer_tabla(obtenido), obtenido.name)
    # En una planilla manual, una fila sin ningún campo cargado es una factura que no se cargó.
    obtenidas = {a: o for a, o in obtenidas.items() if "metodo" in o or any(o.get(c) for c in CAMPOS)}
    esperadas = _indexar(leer_tabla(esperado), esperado.name)
    if solo_presentes:
        esperadas = {a: e for a, e in esperadas.items() if a in obtenidas}
    faltan = sorted(set(esperadas) - set(obtenidas))
    sobran = sorted(set(obtenidas) - set(esperadas))
    if faltan or sobran:
        raise ErrorCardinalidad(
            f"Los archivos no coinciden: {len(faltan)} esperados sin resultado, {len(sobran)} resultados sin esperado"
        )

    excepciones: dict[str, set[str]] = {}
    ruta_exc = obtenido.with_name("excepciones.csv")
    if obtenido.name == "facturas.csv" and ruta_exc.exists():
        for e in leer_tabla(ruta_exc):
            excepciones.setdefault(e["archivo"], set()).add(e["codigo"])

    ev = Evaluacion(archivos=len(esperadas), campos={c: [0, 0] for c in CAMPOS})
    for archivo, esp in sorted(esperadas.items()):
        obt = obtenidas[archivo]
        # Una planilla manual no tiene método ni estado: todo lo cargado se da por aceptado.
        obt.setdefault("metodo", "manual")
        obt["estado"] = obt.get("estado") or "ok"
        obt["metodo"] = obt["metodo"] or "manual"
        ev.metodo[obt["metodo"]] += 1

        mal: list[str] = []
        evaluados = 0
        for campo in CAMPOS:
            valor_esperado = (esp.get(campo) or "").strip()
            if not valor_esperado:
                continue
            evaluados += 1
            ev.campos[campo][1] += 1
            if _iguales(campo, obt.get(campo, ""), valor_esperado):
                ev.campos[campo][0] += 1
            else:
                mal.append(campo)
        if evaluados:
            ev.completos[1] += 1
            ev.completos[0] += not mal

        if esp.get("metodo"):
            ev.metodo_coincide[1] += 1
            ev.metodo_coincide[0] += esp["metodo"] == obt["metodo"]

        estado_esperado = esp.get("estado") or ""
        if estado_esperado:
            ev.estado[(estado_esperado, obt["estado"])] += 1
        if obt["estado"] == "ok" and (estado_esperado == "revisar" or mal):
            ev.falsos_aceptados += 1
        if obt["estado"] == "revisar" and estado_esperado == "ok":
            ev.falsos_bloqueos += 1

        codigos_esperados = set(filter(None, (esp.get("codigos") or "").split(";")))
        obtenidos = excepciones.get(archivo, set())
        if codigos_esperados:
            ev.sembradas[1] += 1
            ev.sembradas[0] += codigos_esperados <= obtenidos
        if "codigos" in esp:
            ev.codigos_extra += len(obtenidos - codigos_esperados)

        if mal or (estado_esperado and estado_esperado != obt["estado"]):
            ev.diferencias.append(f"{archivo}: estado {estado_esperado or '?'}->{obt['estado']}, campos mal: {', '.join(mal) or '-'}")

    ruta_t = obtenido.with_name("tiempos.csv")
    if obtenido.name == "facturas.csv" and ruta_t.exists():
        ev.tiempos = sorted(float(t["segundos"]) for t in leer_tabla(ruta_t) if t["archivo"] in esperadas)
    return ev


def _pct(a: int, b: int) -> str:
    return f"{a}/{b} ({100 * a / b:.1f} %)" if b else "—"


def _segundos(valores: list[float], p: int) -> str:
    v = percentil(valores, p)
    return "—" if v is None else f"{v:.2f} s"


def informe_markdown(ev: Evaluacion, titulo: str, mostrar_detalle: bool = True) -> str:
    lineas = [f"## {titulo}", "", f"Archivos evaluados: {ev.archivos}", ""]
    lineas += ["| Métrica | Resultado |", "|---|---|"]
    lineas.append(f"| Facturas con todos los campos correctos | {_pct(*ev.completos)} |")
    for campo, (bien, total) in ev.campos.items():
        if total:
            lineas.append(f"| Campo `{campo}` correcto | {_pct(bien, total)} |")
    total = sum(ev.metodo.values())
    for metodo, n in sorted(ev.metodo.items()):
        lineas.append(f"| Resueltas por `{metodo}` | {_pct(n, total)} |")
    if ev.metodo_coincide[1]:
        lineas.append(f"| Método igual al esperado | {_pct(*ev.metodo_coincide)} |")
    if ev.estado:
        esperadas_ok = sum(n for (e, _), n in ev.estado.items() if e == "ok")
        esperadas_rev = sum(n for (e, _), n in ev.estado.items() if e == "revisar")
        lineas.append(f"| **Falsos aceptados** (ok con un error o que debía revisarse) | {ev.falsos_aceptados} |")
        lineas.append(f"| Falsos bloqueos (a revisión sin motivo) | {_pct(ev.falsos_bloqueos, esperadas_ok)} |")
        lineas.append(f"| Facturas a revisión detectadas | {_pct(ev.estado.get(('revisar', 'revisar'), 0), esperadas_rev)} |")
    else:
        lineas.append(f"| **Falsos aceptados** (ok con algún campo mal) | {ev.falsos_aceptados} |")
    if ev.sembradas[1]:
        lineas.append(f"| Casos sembrados con sus excepciones detectadas | {_pct(*ev.sembradas)} |")
        lineas.append(f"| Excepciones no esperadas | {ev.codigos_extra} |")
    if ev.tiempos:
        lineas.append(f"| Segundos por archivo (mediana / P95) | {_segundos(ev.tiempos, 50)} / {_segundos(ev.tiempos, 95)} |")
        lineas.append(f"| Segundos en total | {sum(ev.tiempos):.1f} s |")
    if mostrar_detalle and ev.diferencias:
        lineas += ["", "Diferencias:", ""] + [f"- {d}" for d in ev.diferencias]
    return "\n".join(lineas) + "\n"


def escribir_plantilla(ruta: Path, archivos: list[str]) -> None:
    """Planilla para cargar a mano los valores esperados (o para cronometrar la carga manual).

    Todas las columnas tienen formato texto: así Excel no convierte el CAE de 14
    dígitos a notación científica ni reinterpreta fechas e importes.
    """
    from openpyxl import Workbook
    from openpyxl.styles import Font

    wb = Workbook()
    ws = wb.active
    ws.title = "esperado"
    columnas = ["archivo", *CAMPOS]
    ws.append(columnas)
    for celda in ws[1]:
        celda.font = Font(bold=True)
    for archivo in archivos:
        ws.append([archivo] + [None] * len(CAMPOS))
    for fila in ws.iter_rows(min_row=1, max_row=len(archivos) + 200, max_col=len(columnas)):
        for celda in fila:
            celda.number_format = "@"
    for i, ancho in enumerate([22, 14, 9, 8, 10, 12, 14, 8, 12, 17], start=1):
        ws.column_dimensions[ws.cell(1, i).column_letter].width = ancho
    ws.freeze_panes = "B2"
    ayuda = wb.create_sheet("instrucciones")
    for linea in (
        "Una fila por PDF. Dejá vacía la fila de una factura que no cargues.",
        "cuit_emisor: 11 dígitos (con o sin guiones). cod_aut: el CAE de 14 dígitos.",
        "tipo_cmp: código numérico (1 = Factura A, 6 = Factura B, 11 = Factura C, 3 = NC A...).",
        "fecha: dd/mm/aaaa. importe y ctz: como aparecen en la factura (1.234,56). moneda: PES, DOL, 060...",
        "Si la moneda es PES, ctz = 1.",
    ):
        ayuda.append([linea])
    ruta.parent.mkdir(parents=True, exist_ok=True)
    wb.save(ruta)
