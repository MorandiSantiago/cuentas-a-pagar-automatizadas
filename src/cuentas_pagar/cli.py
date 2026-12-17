"""Línea de comandos: cuentas-pagar generar | procesar | evaluar."""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date
from pathlib import Path

# Lotes publicados en data/sample. El de evaluación usa otra semilla y no se
# mira mientras se ajustan las reglas.
LOTES = {
    "dev": {"semilla": 1, "normales": 12},
    "eval": {"semilla": 2, "normales": 28},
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
    from .pipeline import leer_historico, procesar_carpeta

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
    proc.add_argument("--historico", type=Path, help="facturas.csv de cargas previas, para detectar duplicados.")
    proc.add_argument("--fecha-proceso", help="AAAA-MM-DD (por defecto: hoy). Se usa para detectar fechas futuras.")
    proc.set_defaults(func=_cmd_procesar)

    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
