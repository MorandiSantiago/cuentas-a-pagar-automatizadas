"""Decodificación del texto del QR fiscal de ARCA.

Especificación (ARCA, QRespecificaciones.pdf):
    {URL}?p={JSON del comprobante codificado en Base64}
    URL = https://www.arca.gob.ar/fe/qr/   (el ejemplo oficial usa www.afip.gob.ar)

Este módulo solo decodifica y controla el origen: dominio oficial, Base64,
JSON y versión. La validación de cada campo la hacen `modelos.DatosQR` y
`validacion.py`.
"""

from __future__ import annotations

import base64
import binascii
import json
from decimal import Decimal
from urllib.parse import unquote, urlsplit

HOSTS_OFICIALES = frozenset({"www.arca.gob.ar", "arca.gob.ar", "www.afip.gob.ar", "afip.gob.ar"})
RUTA_OFICIAL = "/fe/qr"
VERSIONES_SOPORTADAS = frozenset({1})


class ErrorQR(Exception):
    """Error de decodificación con un código del catálogo de excepciones."""

    def __init__(self, codigo: str, detalle: str):
        super().__init__(detalle)
        self.codigo = codigo
        self.detalle = detalle


def es_url_fiscal(texto: str) -> bool:
    """True si el texto *parece* un QR fiscal (para elegir entre varios QR de una página)."""
    return "/fe/qr" in texto.lower() and "p=" in texto


def _extraer_parametro_p(query: str) -> str | None:
    # No se usa parse_qs: convertiría los "+" del Base64 en espacios.
    for parte in query.split("&"):
        if parte.startswith("p="):
            return unquote(parte[2:]).replace(" ", "+")
    return None


def _decodificar_base64(dato: str) -> bytes:
    limpio = "".join(dato.split())
    limpio = limpio.replace("-", "+").replace("_", "/")  # tolera la variante url-safe
    limpio += "=" * (-len(limpio) % 4)  # tolera el relleno faltante
    try:
        return base64.b64decode(limpio, validate=True)
    except (binascii.Error, ValueError) as exc:
        raise ErrorQR("QR_BASE64_INVALIDO", "El parámetro p tiene caracteres que no son Base64") from exc


def decodificar(texto: str) -> dict:
    """Texto leído del QR -> dict con los campos del comprobante.

    Los números con decimales se convierten a Decimal (nunca a float).
    Lanza ErrorQR con el código de catálogo correspondiente.
    """
    url = texto.strip()
    partes = urlsplit(url)
    host = (partes.hostname or "").lower()
    if partes.scheme.lower() != "https" or host not in HOSTS_OFICIALES:
        raise ErrorQR("QR_URL_NO_OFICIAL", f"Origen no oficial: {partes.scheme}://{host}")
    if partes.path.rstrip("/").lower() != RUTA_OFICIAL:
        raise ErrorQR("QR_URL_NO_OFICIAL", f"Ruta no oficial: {partes.path}")

    p = _extraer_parametro_p(partes.query)
    if not p:
        raise ErrorQR("QR_BASE64_INVALIDO", "La URL no tiene el parámetro p")

    crudo = _decodificar_base64(p)
    try:
        datos = json.loads(crudo.decode("utf-8"), parse_float=Decimal)
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ErrorQR("QR_JSON_INVALIDO", f"JSON inválido: {exc}") from exc
    if not isinstance(datos, dict):
        raise ErrorQR("QR_JSON_INVALIDO", "El JSON no es un objeto")

    ver = datos.get("ver")
    try:
        ver_int = int(ver) if not isinstance(ver, bool) else None
    except (TypeError, ValueError):
        ver_int = None
    if ver_int not in VERSIONES_SOPORTADAS:
        raise ErrorQR("QR_VERSION_DESCONOCIDA", f"Versión del QR no soportada: {ver!r}")
    datos["ver"] = ver_int
    return datos


def codificar(datos: dict, url: str = "https://www.arca.gob.ar/fe/qr/") -> str:
    """Arma el texto del QR a partir del JSON. Se usa en el generador sintético.

    Los Decimal se escriben como literales JSON exactos, sin pasar por float.
    """
    partes = []
    for clave, valor in datos.items():
        if isinstance(valor, Decimal):
            literal = format(valor.normalize(), "f")
        else:
            literal = json.dumps(valor, ensure_ascii=False)
        partes.append(f"{json.dumps(clave)}:{literal}")
    texto_json = "{" + ",".join(partes) + "}"
    p = base64.b64encode(texto_json.encode("utf-8")).decode("ascii")
    return f"{url}?p={p}"
