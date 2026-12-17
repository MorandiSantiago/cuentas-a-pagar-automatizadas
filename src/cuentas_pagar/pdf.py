"""Lectura de un PDF: QR de cada página (pypdfium2 + zxing-cpp) y texto (pdfplumber).

El QR se busca en la página *renderizada como imagen*, así funciona igual en un
PDF digital que en un escaneo. Si a la escala normal no aparece ningún QR fiscal,
se reintenta a mayor resolución.
"""

from __future__ import annotations

import hashlib
import io
from dataclasses import dataclass, field
from pathlib import Path

import pdfplumber
import pypdfium2 as pdfium
import zxingcpp

from .qr import es_url_fiscal

ESCALAS = (2.0, 4.0)  # 144 y 288 dpi
_FORMATOS = zxingcpp.BarcodeFormat.QRCode


class PDFIlegible(Exception):
    pass


@dataclass(frozen=True)
class LecturaQR:
    pagina: int  # desde 1
    texto: str


@dataclass
class Documento:
    sha256: str
    paginas: int
    qrs: list[LecturaQR] = field(default_factory=list)  # solo QR con forma de URL fiscal, sin repetir
    texto: str = ""

    @property
    def tiene_texto(self) -> bool:
        return len(self.texto.strip()) >= 20


def _qrs_de_pagina(pagina: pdfium.PdfPage, escala: float) -> list[str]:
    imagen = pagina.render(scale=escala, grayscale=True).to_pil()
    resultados = zxingcpp.read_barcodes(imagen, formats=_FORMATOS, text_mode=zxingcpp.TextMode.Plain)
    return [r.text for r in resultados if r.valid]


def leer_qrs(datos: bytes) -> tuple[int, list[LecturaQR]]:
    try:
        doc = pdfium.PdfDocument(datos)
    except pdfium.PdfiumError as exc:
        raise PDFIlegible(str(exc)) from exc
    try:
        lecturas: list[LecturaQR] = []
        vistos: set[str] = set()
        for escala in ESCALAS:
            for n, pagina in enumerate(doc, start=1):
                for texto in _qrs_de_pagina(pagina, escala):
                    if es_url_fiscal(texto) and texto not in vistos:
                        vistos.add(texto)
                        lecturas.append(LecturaQR(n, texto))
            if lecturas:
                break
        return len(doc), lecturas
    finally:
        doc.close()


def leer_texto(datos: bytes) -> str:
    try:
        with pdfplumber.open(io.BytesIO(datos)) as pdf:
            return "\n".join(p.extract_text() or "" for p in pdf.pages)
    except Exception as exc:  # pdfplumber lanza distintos tipos según el daño
        raise PDFIlegible(str(exc)) from exc


def leer_documento(ruta: Path) -> Documento:
    datos = ruta.read_bytes()
    sha = hashlib.sha256(datos).hexdigest()
    paginas, qrs = leer_qrs(datos)
    return Documento(sha256=sha, paginas=paginas, qrs=qrs, texto=leer_texto(datos))
