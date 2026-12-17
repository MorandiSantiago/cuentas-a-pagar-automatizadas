"""Línea de comandos: cuentas-pagar generar | procesar | evaluar."""

from __future__ import annotations

import argparse
import sys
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

    return parser


def main(argv: list[str] | None = None) -> int:
    args = construir_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
