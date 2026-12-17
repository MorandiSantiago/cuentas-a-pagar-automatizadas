"""Reglas de validación determinísticas. Funciones puras: sin lectura de archivos."""

from __future__ import annotations

from datetime import date
from decimal import Decimal
from typing import Literal

from pydantic import ValidationError

from . import cuit as cuit_util
from .modelos import DatosQR, Excepcion, nueva_excepcion
from .tablas import DOC_CUIT, MONEDAS, TIPOS_COMPROBANTE, TIPOS_DOCUMENTO

Origen = Literal["qr", "texto"]

# Nombre de campo del JSON -> nombre en el esquema publicado
_CAMPOS = {
    "ver": "ver", "fecha": "fecha", "cuit": "cuit_emisor", "ptoVta": "pto_vta",
    "tipoCmp": "tipo_cmp", "nroCmp": "nro_cmp", "importe": "importe", "moneda": "moneda",
    "ctz": "ctz", "tipoDocRec": "tipo_doc_rec", "nroDocRec": "nro_doc_rec",
    "tipoCodAut": "tipo_cod_aut", "codAut": "cod_aut",
}


def validar_forma(
    datos: dict, archivo: str, origen: Origen, pagina: int | None = None
) -> tuple[DatosQR | None, list[Excepcion]]:
    """Valida tipos, longitudes y decimales. Informa todos los campos con problemas."""
    try:
        return DatosQR.model_validate(datos), []
    except ValidationError as exc:
        codigo = "QR_CAMPO_INVALIDO" if origen == "qr" else "TEXTO_INCOMPLETO"
        excepciones = []
        for error in exc.errors():
            clave = str(error["loc"][0]) if error["loc"] else ""
            campo = _CAMPOS.get(clave, clave)
            excepciones.append(
                nueva_excepcion(archivo, codigo, f"{campo}: {error['msg']}", pagina=pagina, campo=campo)
            )
        return None, excepciones


def validar_reglas(d: DatosQR, archivo: str, fecha_proceso: date, pagina: int | None = None) -> list[Excepcion]:
    """Reglas de negocio sobre datos que ya tienen la forma correcta."""
    exc: list[Excepcion] = []

    def agregar(codigo: str, campo: str, detalle: str) -> None:
        exc.append(nueva_excepcion(archivo, codigo, detalle, pagina=pagina, campo=campo))

    if not cuit_util.es_valido(d.cuit):
        agregar("CUIT_EMISOR_INVALIDO", "cuit_emisor", f"Dígito verificador inválido: {d.cuit}")
    if d.tipo_doc_rec == DOC_CUIT and d.nro_doc_rec and not cuit_util.es_valido(d.nro_doc_rec):
        agregar("CUIT_RECEPTOR_INVALIDO", "nro_doc_rec", f"Dígito verificador inválido: {d.nro_doc_rec}")
    if d.tipo_cmp not in TIPOS_COMPROBANTE:
        agregar("TIPO_CMP_DESCONOCIDO", "tipo_cmp", f"Código {d.tipo_cmp} fuera de la tabla de ARCA")
    if d.moneda not in MONEDAS:
        agregar("MONEDA_DESCONOCIDA", "moneda", f"Código {d.moneda} fuera de la tabla publicada")
    if d.tipo_doc_rec is not None and d.tipo_doc_rec not in TIPOS_DOCUMENTO:
        agregar("TIPO_DOC_DESCONOCIDO", "tipo_doc_rec", f"Código {d.tipo_doc_rec} fuera de la tabla de ARCA")
    if d.fecha > fecha_proceso:
        agregar("FECHA_FUTURA", "fecha", f"{d.fecha.isoformat()} es posterior a {fecha_proceso.isoformat()}")
    if d.ctz <= 0:
        agregar("COTIZACION_INCONSISTENTE", "ctz", f"Cotización no positiva: {d.ctz}")
    elif d.moneda == "PES" and d.ctz != 1:
        agregar("COTIZACION_INCONSISTENTE", "ctz", f"Moneda PES con cotización {d.ctz} (debe ser 1)")
    if d.importe <= 0:
        agregar("IMPORTE_NO_POSITIVO", "importe", f"Importe {d.importe}")
    return exc


def cruzar_qr_texto(qr: DatosQR, texto: dict, archivo: str, pagina: int | None = None) -> list[Excepcion]:
    """Compara el QR contra el texto impreso. Un campo ausente en el texto no se compara."""
    pares: list[tuple[str, object, object]] = [
        ("cuit_emisor", qr.cuit, texto.get("cuit")),
        ("pto_vta", qr.pto_vta, texto.get("ptoVta")),
        ("nro_cmp", qr.nro_cmp, texto.get("nroCmp")),
        ("importe", qr.importe, texto.get("importe")),
        ("cod_aut", qr.cod_aut, texto.get("codAut")),
    ]
    exc = []
    for campo, en_qr, en_texto in pares:
        if en_texto is None:
            continue
        iguales = Decimal(en_qr) == Decimal(en_texto) if campo == "importe" else str(en_qr) == str(en_texto)
        if not iguales:
            exc.append(
                nueva_excepcion(
                    archivo,
                    "QR_TEXTO_DISCREPANCIA",
                    f"{campo}: QR={en_qr} / texto={en_texto}",
                    pagina=pagina,
                    campo=campo,
                )
            )
    return exc


def clave_comprobante(d: DatosQR) -> str:
    return f"{d.cuit}-{d.tipo_cmp:03d}-{d.pto_vta:05d}-{d.nro_cmp:08d}"
