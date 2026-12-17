"""Evaluación del control de 3 vías contra un esperado.csv por documento.

La métrica principal es la de **falsos aprobados**: documentos que debían retenerse
y salen aprobables. Es el error que termina en un pago indebido.
"""

from __future__ import annotations

import csv
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from ..evaluar import ErrorCardinalidad


@dataclass
class EvaluacionTV:
    documentos: int = 0
    estado_correcto: int = 0
    codigos_exactos: int = 0
    retenidas_esperadas: int = 0
    retenidas_detectadas: int = 0
    aprobables_esperadas: int = 0
    falsos_aprobados: int = 0
    falsos_bloqueos: int = 0
    codigos_faltantes: int = 0
    codigos_extra: int = 0
    diferencias: list[str] = field(default_factory=list)


def _leer(ruta: Path) -> list[dict]:
    with ruta.open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f))


def evaluar(documentos_csv: Path, esperado_csv: Path) -> EvaluacionTV:
    obtenidos = _leer(documentos_csv)
    esperados = _leer(esperado_csv)
    for filas, nombre in ((obtenidos, documentos_csv.name), (esperados, esperado_csv.name)):
        repetidos = [d for d, n in Counter(f["nro_documento"] for f in filas).items() if n > 1]
        if repetidos:
            raise ErrorCardinalidad(f"{nombre}: nro_documento repetido ({', '.join(repetidos)})")
    obt = {f["nro_documento"]: f for f in obtenidos}
    esp = {f["nro_documento"]: f for f in esperados}
    if set(obt) != set(esp):
        raise ErrorCardinalidad(
            f"Los documentos no coinciden: {len(set(esp) - set(obt))} esperados sin resultado, "
            f"{len(set(obt) - set(esp))} resultados sin esperado"
        )

    codigos: dict[str, set[str]] = {}
    ruta_exc = documentos_csv.with_name("excepciones_tres_vias.csv")
    for x in _leer(ruta_exc):
        if x["nro_documento"]:
            codigos.setdefault(x["nro_documento"], set()).add(x["codigo"])

    ev = EvaluacionTV(documentos=len(esp))
    for doc, e in sorted(esp.items()):
        o = obt[doc]
        esperados_c = set(filter(None, e["codigos"].split(";")))
        obtenidos_c = codigos.get(doc, set())
        ev.estado_correcto += o["estado"] == e["estado"]
        ev.codigos_exactos += obtenidos_c == esperados_c
        ev.codigos_faltantes += len(esperados_c - obtenidos_c)
        ev.codigos_extra += len(obtenidos_c - esperados_c)
        if e["estado"] == "retenida":
            ev.retenidas_esperadas += 1
            ev.retenidas_detectadas += o["estado"] == "retenida"
            ev.falsos_aprobados += o["estado"] == "aprobable"
        else:
            ev.aprobables_esperadas += 1
            ev.falsos_bloqueos += o["estado"] == "retenida"
        if o["estado"] != e["estado"] or obtenidos_c != esperados_c:
            ev.diferencias.append(
                f"{doc} ({e.get('caso', '')}): esperado {e['estado']} {sorted(esperados_c)}, "
                f"obtenido {o['estado']} {sorted(obtenidos_c)}"
            )
    return ev


def _pct(a: int, b: int) -> str:
    return f"{a}/{b} ({100 * a / b:.1f} %)" if b else "—"


def informe_markdown(ev: EvaluacionTV, titulo: str, segundos: float | None = None) -> str:
    lineas = [
        f"## {titulo}", "", f"Documentos evaluados: {ev.documentos}", "",
        "| Métrica | Resultado |", "|---|---|",
        f"| Estado correcto (aprobable / retenida) | {_pct(ev.estado_correcto, ev.documentos)} |",
        f"| Motivos exactamente iguales a los esperados | {_pct(ev.codigos_exactos, ev.documentos)} |",
        f"| Retenciones sembradas detectadas | {_pct(ev.retenidas_detectadas, ev.retenidas_esperadas)} |",
        f"| **Falsos aprobados** (debían retenerse) | {ev.falsos_aprobados} |",
        f"| Falsos bloqueos (retenidas sin motivo) | {_pct(ev.falsos_bloqueos, ev.aprobables_esperadas)} |",
        f"| Motivos esperados no detectados / no esperados | {ev.codigos_faltantes} / {ev.codigos_extra} |",
    ]
    if segundos is not None:
        lineas.append(f"| Tiempo de la conciliación (lote completo) | {segundos:.2f} s |")
    if ev.diferencias:
        lineas += ["", "Diferencias:", ""] + [f"- {d}" for d in ev.diferencias]
    return "\n".join(lineas) + "\n"
