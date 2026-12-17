"""Línea de comandos.

Etapa A: generar | procesar | evaluar | plantilla
Etapa B: generar-escenario | conciliar | evaluar-conciliacion | plantillas-erp
"""

from __future__ import annotations

import argparse
import logging
import sys
import time
from datetime import date
from decimal import Decimal
from pathlib import Path

# Lotes publicados en data/sample. El de evaluación usa otra semilla y no se
# mira mientras se ajustan las reglas.
LOTES = {
    "dev": {"semilla": 1, "normales": 12},
    "eval": {"semilla": 2, "normales": 28},
}
# Escenarios del control de 3 vías (etapa B)
ESCENARIOS = {
    "dev": {"semilla": 101, "normales": 6},
    "eval": {"semilla": 102, "normales": 12},
}


def _cmd_generar(args: argparse.Namespace) -> int:
    from .sintetico.lote import generar_lote

    if args.lote:
        params = LOTES[args.lote]
        destino = args.destino or Path("data/sample") / args.lote
    else:
        params = {"semilla": args.semilla, "normales": args.normales}
        destino = args.destino or Path("data/sample/custom")
    filas = generar_lote(destino, **params)
    print(f"{len(filas)} facturas sintéticas en {destino} (semilla {params['semilla']})")
    return 0


def carpeta_privada(entrada: Path) -> Path | None:
    """Si la entrada está dentro de una carpeta llamada 'privado', devuelve esa carpeta."""
    ruta = entrada.resolve()
    for candidata in (ruta, *ruta.parents):
        if candidata.name.lower() == "privado":
            return candidata
    return None


def _configurar_log(archivo: Path) -> None:
    # Solo a archivo: la consola muestra únicamente el resumen.
    raiz = logging.getLogger("cuentas_pagar")
    raiz.handlers.clear()
    manejador = logging.FileHandler(archivo, mode="w", encoding="utf-8")
    manejador.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(message)s"))
    raiz.addHandler(manejador)
    raiz.setLevel(logging.INFO)
    raiz.propagate = False


def _imprimir_resumen(resumen: dict) -> None:
    print(f"Archivos procesados: {resumen['archivos']}")
    print("Estado:  " + ", ".join(f"{k} {v}" for k, v in resumen["estado"].items()))
    print("Método:  " + ", ".join(f"{k} {v}" for k, v in resumen["metodo"].items()))
    if resumen["excepciones"]:
        print("Excepciones por código:")
        for codigo, n in resumen["excepciones"].items():
            print(f"  {codigo:<26} {n}")
    print(
        f"Segundos por archivo: mediana {resumen['segundos_mediana']}, "
        f"P95 {resumen['segundos_p95']} (total {resumen['segundos_total']})"
    )


def _cmd_procesar(args: argparse.Namespace) -> int:
    from .exportar import escribir_salidas
    from .pipeline import aviso_historico, leer_historico, procesar_carpeta

    if not args.entrada.is_dir():
        print(f"No existe la carpeta de entrada: {args.entrada}", file=sys.stderr)
        return 2
    fecha = date.fromisoformat(args.fecha_proceso) if args.fecha_proceso else date.today()
    privada = carpeta_privada(args.entrada)
    salida = privada / "salida" if privada else args.salida

    salida.mkdir(parents=True, exist_ok=True)
    _configurar_log(salida / "ejecucion.log")
    historico = leer_historico(args.historico) if args.historico else None
    resultado = procesar_carpeta(args.entrada, fecha, historico)
    escribir_salidas(salida, resultado, fecha)

    _imprimir_resumen(resultado.resumen())
    if historico is not None and (aviso := aviso_historico(resultado)):
        print()
        print(aviso)
        print()
    if privada:
        print("Modo privado: solo se muestran métricas agregadas. El detalle quedó en la carpeta 'salida' de la carpeta privada.")
        return 0
    revisar = [f for f in resultado.facturas if f.estado == "revisar"]
    if revisar:
        codigos: dict[str, list[str]] = {}
        for e in resultado.excepciones:
            if e.severidad == "error":
                codigos.setdefault(e.archivo, []).append(e.codigo)
        print("A revisar:")
        for f in revisar:
            print(f"  {f.archivo}: {', '.join(codigos.get(f.archivo, []))}")
    print(f"Salidas en {salida}")
    return 0


def _cmd_plantilla(args: argparse.Namespace) -> int:
    from .evaluar import escribir_plantilla
    from .pipeline import listar_pdfs

    archivos = [nombre for _, nombre in listar_pdfs(args.entrada)]
    if args.cantidad:
        archivos = archivos[: args.cantidad]
    privada = carpeta_privada(args.entrada)
    destino = args.destino or ((privada / "esperado.xlsx") if privada else Path("plantilla.xlsx"))
    if privada and carpeta_privada(destino.parent) is None:
        print("Modo privado: la plantilla debe quedar dentro de la carpeta privada.", file=sys.stderr)
        return 2
    escribir_plantilla(destino, archivos)
    print(f"Plantilla con {len(archivos)} filas en {destino}")
    return 0


def _cmd_evaluar(args: argparse.Namespace) -> int:
    from .evaluar import ErrorCardinalidad, evaluar, informe_markdown

    privada = carpeta_privada(args.facturas.parent) or carpeta_privada(args.esperado.parent)
    try:
        ev = evaluar(args.facturas, args.esperado, solo_presentes=args.solo_presentes)
    except ErrorCardinalidad as e:
        print(f"No se puede evaluar: {e}", file=sys.stderr)
        return 2
    informe = informe_markdown(ev, args.titulo, mostrar_detalle=not privada)
    print(informe)
    if args.informe:
        args.informe.parent.mkdir(parents=True, exist_ok=True)
        args.informe.write_text(informe, encoding="utf-8")
    return 0


def _cmd_generar_escenario(args: argparse.Namespace) -> int:
    from .tres_vias.sintetico import generar_escenario

    params = ESCENARIOS[args.lote]
    destino = args.destino or Path("data/sample/tres_vias") / args.lote
    esc = generar_escenario(destino, **params)
    print(
        f"Escenario {args.lote} en {destino}: {len(esc.pdfs)} PDF, {len(esc.ocs)} líneas de OC, "
        f"{len(esc.recepciones)} recepciones, {len(esc.esperado)} documentos (semilla {params['semilla']})"
    )
    return 0


def _cmd_conciliar(args: argparse.Namespace) -> int:
    from .tres_vias.carga import ErrorCardinalidad, ErrorEntradas, cargar_entradas
    from .tres_vias.cotejo import conciliar
    from .tres_vias.exportar import escribir_salidas, resumen
    from .tres_vias.modelos import Tolerancias

    privada = carpeta_privada(args.datos) or carpeta_privada(args.facturas.parent)
    salida = privada / "salida_tres_vias" if privada else args.salida
    fecha = date.fromisoformat(args.fecha_proceso) if args.fecha_proceso else date.today()
    tol = Tolerancias(
        precio_pct=Decimal(args.tol_precio_pct), precio_monto=Decimal(args.tol_precio_monto),
        cantidad_pct=Decimal(args.tol_cantidad_pct), total_monto=Decimal(args.tol_total),
    )
    inicio = time.perf_counter()
    try:
        entradas = cargar_entradas(args.datos, args.facturas)
    except (ErrorCardinalidad, ErrorEntradas, FileNotFoundError) as e:
        print(f"No se puede conciliar: {e}", file=sys.stderr)
        return 2
    resultado = conciliar(entradas, tol)
    segundos = time.perf_counter() - inicio
    escribir_salidas(salida, resultado, fecha)
    (salida / "tiempos_tres_vias.csv").write_text(f"segundos\n{segundos:.3f}\n", encoding="utf-8")

    r = resumen(resultado)
    print(f"Documentos: {r['documentos']} ({', '.join(f'{k} {v}' for k, v in r['estado'].items())}); líneas: {r['lineas']}")
    if r["excepciones"]:
        print("Motivos:")
        for codigo, n in r["excepciones"].items():
            print(f"  {codigo:<26} {n}")
    print(f"Tiempo: {segundos:.2f} s")
    if privada:
        print("Modo privado: solo se muestran métricas agregadas. El detalle quedó en 'salida_tres_vias' de la carpeta privada.")
        return 0
    retenidas = [d for d in resultado.documentos if d.estado == "retenida"]
    if retenidas:
        print("Retenidas:")
        for d in retenidas:
            print(f"  {d.nro_documento} {d.clave_comprobante or '(sin clave)'}: {d.motivos}")
    print(f"Salidas en {salida}")
    return 0


def _cmd_plantillas_erp(args: argparse.Namespace) -> int:
    from .tres_vias.plantillas import escribir_plantillas

    rutas = escribir_plantillas(args.destino)
    print(f"{len(rutas)} plantillas en {args.destino}")
    return 0


def _cmd_evaluar_conciliacion(args: argparse.Namespace) -> int:
    from .evaluar import ErrorCardinalidad
    from .tres_vias.evaluar import evaluar, informe_markdown

    try:
        ev = evaluar(args.documentos, args.esperado)
    except ErrorCardinalidad as e:
        print(f"No se puede evaluar: {e}", file=sys.stderr)
        return 2
    ruta_t = args.documentos.with_name("tiempos_tres_vias.csv")
    segundos = float(ruta_t.read_text(encoding="utf-8").split()[1]) if ruta_t.exists() else None
    informe = informe_markdown(ev, args.titulo, segundos)
    print(informe)
    if args.informe:
        args.informe.parent.mkdir(parents=True, exist_ok=True)
        args.informe.write_text(informe, encoding="utf-8", newline="\n")
    return 0


def construir_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="cuentas-pagar",
        description="Lector de facturas de proveedores por QR fiscal de ARCA.",
    )
    sub = parser.add_subparsers(dest="comando", required=True)

    gen = sub.add_parser("generar", help="Genera un lote de facturas sintéticas con resultado esperado.")
    gen.add_argument("--lote", choices=sorted(LOTES), help="Lote predefinido (dev o eval).")
    gen.add_argument("--semilla", type=int, default=42)
    gen.add_argument("--normales", type=int, default=10, help="Cantidad de facturas sin casos sembrados.")
    gen.add_argument("--destino", type=Path)
    gen.set_defaults(func=_cmd_generar)

    proc = sub.add_parser("procesar", help="Lee los PDF de una carpeta y genera facturas, excepciones y reporte.")
    proc.add_argument("entrada", type=Path, help="Carpeta con PDFs (se recorre con subcarpetas).")
    proc.add_argument("--salida", type=Path, default=Path("salida"), help="Carpeta de salida (por defecto: salida/).")
    proc.add_argument(
        "--historico", type=Path, nargs="+", metavar="FACTURAS_CSV",
        help="Uno o más facturas.csv de cargas previas, para detectar duplicados.",
    )
    proc.add_argument("--fecha-proceso", help="AAAA-MM-DD (por defecto: hoy). Se usa para detectar fechas futuras.")
    proc.set_defaults(func=_cmd_procesar)

    ev = sub.add_parser("evaluar", help="Compara una salida contra un esperado etiquetado.")
    ev.add_argument("facturas", type=Path, help="facturas.csv de procesar, o una planilla de carga manual (CSV/XLSX).")
    ev.add_argument("esperado", type=Path, help="Verdad de referencia (CSV o XLSX).")
    ev.add_argument("--solo-presentes", action="store_true", help="Evalúa solo los archivos cargados en la salida.")
    ev.add_argument("--titulo", default="Evaluación")
    ev.add_argument("--informe", type=Path, help="Guarda el informe en Markdown.")
    ev.set_defaults(func=_cmd_evaluar)

    pl = sub.add_parser("plantilla", help="Crea una planilla XLSX para cargar valores esperados a mano.")
    pl.add_argument("entrada", type=Path, help="Carpeta con los PDF.")
    pl.add_argument("--destino", type=Path, help="Por defecto: plantilla.xlsx (o esperado.xlsx en la carpeta privada).")
    pl.add_argument("--cantidad", type=int, help="Solo las primeras N facturas.")
    pl.set_defaults(func=_cmd_plantilla)

    ge = sub.add_parser("generar-escenario", help="Genera un escenario sintético de compras (OC, recepciones, facturas y PDF).")
    ge.add_argument("--lote", choices=sorted(ESCENARIOS), default="dev")
    ge.add_argument("--destino", type=Path)
    ge.set_defaults(func=_cmd_generar_escenario)

    co = sub.add_parser("conciliar", help="Control de 3 vías: factura vs. orden de compra vs. recepción.")
    co.add_argument("datos", type=Path, help="Carpeta con ordenes_compra, recepciones, facturas_lineas [y facturas_tributos], en .csv o .xlsx.")
    co.add_argument("--facturas", type=Path, required=True, help="facturas.csv generado por 'procesar' (etapa A).")
    co.add_argument("--salida", type=Path, default=Path("salida/tres_vias"))
    co.add_argument("--fecha-proceso", help="AAAA-MM-DD (por defecto: hoy).")
    co.add_argument("--tol-precio-pct", default="2", help="Suba de precio tolerada, en %% (por defecto 2).")
    co.add_argument("--tol-precio-monto", default="1000", help="Suba tolerada en monto por línea (por defecto 1000).")
    co.add_argument("--tol-cantidad-pct", default="0", help="Exceso tolerado sobre lo pedido, en %% (por defecto 0).")
    co.add_argument("--tol-total", default="0.05", help="Diferencia de redondeo tolerada en el total (por defecto 0.05).")
    co.set_defaults(func=_cmd_conciliar)

    pe = sub.add_parser("plantillas-erp", help="Escribe plantillas vacías (XLSX y CSV) de las entradas de conciliar.")
    pe.add_argument("--destino", type=Path, default=Path("plantillas"))
    pe.set_defaults(func=_cmd_plantillas_erp)

    ec = sub.add_parser("evaluar-conciliacion", help="Compara documentos_tres_vias.csv contra un esperado.csv.")
    ec.add_argument("documentos", type=Path)
    ec.add_argument("esperado", type=Path)
    ec.add_argument("--titulo", default="Evaluación del control de 3 vías")
    ec.add_argument("--informe", type=Path)
    ec.set_defaults(func=_cmd_evaluar_conciliacion)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
