"""Lectura de importes escritos en formato argentino: punto de miles y coma decimal.

Siempre devuelve Decimal. Rechaza lo ambiguo en lugar de adivinar: "1.234" puede
ser mil doscientos treinta y cuatro (AR) o uno con 234 milésimos (EE. UU.).
"""

from __future__ import annotations

import re
from decimal import Decimal

_LIMPIAR = re.compile(r"^(?:ARS|\$|U\$S|USD)\s*", re.IGNORECASE)
_CON_MILES = re.compile(r"^\d{1,3}(?:\.\d{3})+,\d+$")
_SIN_MILES_CON_COMA = re.compile(r"^\d+,\d+$")
_ENTERO = re.compile(r"^\d+$")


class ImporteInvalido(ValueError):
    pass


def leer_importe_ar(texto: str, decimales_max: int = 2) -> Decimal:
    """'$ 1.234,56' -> Decimal('1234.56').

    Acepta: 1.234,56 · $ 1.234,56 · 1234,5 · -1.234,56 · 1234 (entero sin separadores).
    Rechaza: 1,234.56 · 1.234 (sin coma) · 1.23,45 · textos vacíos.
    """
    if texto is None:
        raise ImporteInvalido("importe vacío")
    s = " ".join(str(texto).replace("\u00a0", " ").split())
    negativo = False
    if s.startswith("-"):
        negativo, s = True, s[1:].strip()
    s = _LIMPIAR.sub("", s).strip()
    if s.startswith("-"):  # "$ -1.234,56"
        negativo, s = True, s[1:].strip()
    s = s.replace(" ", "")
    if not s:
        raise ImporteInvalido(f"importe vacío: {texto!r}")

    if _CON_MILES.match(s) or _SIN_MILES_CON_COMA.match(s):
        entero, decimal = s.split(",")
        if len(decimal) > decimales_max:
            raise ImporteInvalido(f"más de {decimales_max} decimales: {texto!r}")
        valor = Decimal(f"{entero.replace('.', '')}.{decimal}")
    elif _ENTERO.match(s):
        valor = Decimal(s)
    else:
        raise ImporteInvalido(f"formato no reconocido o ambiguo: {texto!r}")

    return -valor if negativo else valor
