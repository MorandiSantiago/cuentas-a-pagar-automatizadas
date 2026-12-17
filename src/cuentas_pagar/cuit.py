"""CUIT: normalización y dígito verificador (módulo 11).

Algoritmo: se multiplican los 10 primeros dígitos por 5,4,3,2,7,6,5,4,3,2 y se
suman. El verificador es 11 - (suma mod 11): si da 11 es 0, y si da 10 el
número no tiene un verificador válido (ARCA asigna otro prefijo en ese caso).
No se valida el prefijo (20, 27, 30, etc.): solo el verificador.
"""

from __future__ import annotations

import re

_PESOS = (5, 4, 3, 2, 7, 6, 5, 4, 3, 2)
_NO_DIGITOS = re.compile(r"[\s.\-/]")


def normalizar(cuit: str | int) -> str:
    """Quita guiones, puntos, barras y espacios. No valida."""
    return _NO_DIGITOS.sub("", str(cuit))


def digito_verificador(base: str) -> int | None:
    """Verificador para los 10 primeros dígitos, o None si no existe uno válido."""
    if len(base) != 10 or not base.isdigit():
        raise ValueError("la base del CUIT debe tener 10 dígitos")
    resto = sum(int(d) * p for d, p in zip(base, _PESOS)) % 11
    dv = 11 - resto
    if dv == 11:
        return 0
    if dv == 10:
        return None
    return dv


def es_valido(cuit: str | int) -> bool:
    texto = normalizar(cuit)
    if len(texto) != 11 or not texto.isdigit():
        return False
    return digito_verificador(texto[:10]) == int(texto[10])


def formatear(cuit: str | int) -> str:
    """'30000000007' -> '30-00000000-7'."""
    texto = normalizar(cuit)
    return f"{texto[:2]}-{texto[2:10]}-{texto[10:]}"


def completar(base: str) -> str | None:
    """Agrega el verificador a 10 dígitos. Útil para generar datos sintéticos."""
    dv = digito_verificador(base)
    return None if dv is None else f"{base}{dv}"
