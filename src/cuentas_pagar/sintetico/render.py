"""Dibuja una factura sintética en PDF, con un diseño inspirado en "Comprobantes en línea".

No usa logos ni marcas de ARCA. Cada página lleva la leyenda "DOCUMENTO FICTICIO".
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from functools import lru_cache

import pypdfium2 as pdfium
from PIL import Image, ImageDraw, ImageFont
from reportlab.graphics import renderPDF
from reportlab.graphics.barcode.qr import QrCodeWidget
from reportlab.graphics.shapes import Drawing
from reportlab.lib.pagesizes import A4
from reportlab.lib.utils import ImageReader
from reportlab.pdfbase.pdfmetrics import stringWidth
from reportlab.pdfgen import canvas

from ..tablas import LETRA, TIPOS_COMPROBANTE

CENTAVO = Decimal("0.01")
ANCHO, ALTO = A4
ITEMS_POR_PAGINA = 18


@dataclass(frozen=True)
class Proveedor:
    razon_social: str
    cuit: str
    domicilio: str
    condicion_iva: str


@dataclass(frozen=True)
class Item:
    codigo: str
    descripcion: str
    cantidad: Decimal
    precio: Decimal  # neto de IVA en Factura A; precio final en B y C
    alicuota: Decimal = Decimal("0.21")  # solo se usa en Factura A

    @property
    def subtotal(self) -> Decimal:
        return (self.cantidad * self.precio).quantize(CENTAVO, ROUND_HALF_UP)


@dataclass
class Comprobante:
    emisor: Proveedor
    receptor_cuit: str
    receptor_nombre: str
    tipo_cmp: int
    pto_vta: int
    nro_cmp: int
    fecha: date
    items: list[Item]
    cae: str
    cae_vto: date
    moneda: str = "PES"
    ctz: Decimal = Decimal("1")
    otros_tributos: Decimal = Decimal("0")  # percepciones, impuestos internos
    # Opciones de render para sembrar casos de prueba
    importe_texto: Decimal | None = None  # imprime otro total en el texto (discrepancia)
    leyenda_extra: str = ""

    @property
    def letra(self) -> str:
        return LETRA.get(self.tipo_cmp, "")

    @property
    def neto(self) -> Decimal:
        return sum((i.subtotal for i in self.items), Decimal("0"))

    @property
    def iva_por_alicuota(self) -> dict[Decimal, Decimal]:
        """IVA redondeado por alícuota (como en el comprobante). Solo Factura A discrimina IVA."""
        if self.letra != "A":
            return {}
        netos: dict[Decimal, Decimal] = {}
        for item in self.items:
            netos[item.alicuota] = netos.get(item.alicuota, Decimal("0")) + item.subtotal
        return {a: (n * a).quantize(CENTAVO, ROUND_HALF_UP) for a, n in sorted(netos.items(), reverse=True)}

    @property
    def iva(self) -> Decimal:
        return sum(self.iva_por_alicuota.values(), Decimal("0"))

    @property
    def total(self) -> Decimal:
        return self.neto + self.iva + self.otros_tributos


def fmt_ar(valor: Decimal, decimales: int = 2) -> str:
    """Decimal('12100.5') -> '12.100,50'."""
    texto = f"{valor:,.{decimales}f}"
    return texto.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_fecha(d: date) -> str:
    return d.strftime("%d/%m/%Y")


@lru_cache(maxsize=1)
def _marca_de_agua() -> ImageReader:
    """Leyenda diagonal como imagen: si fuera texto, pdfplumber la mezclaría con las líneas."""
    img = Image.new("LA", (1400, 260), (0, 0))
    dibujo = ImageDraw.Draw(img)
    fuente = ImageFont.load_default(size=110)
    dibujo.text((20, 60), "DOCUMENTO FICTICIO", fill=(150, 90), font=fuente)
    img = img.rotate(35, expand=True)
    buffer = io.BytesIO()
    img.save(buffer, format="PNG", optimize=False)
    buffer.seek(0)
    return ImageReader(buffer)


def _ajustar(texto: str, ancho: float, fuente: str = "Helvetica", tamanio: float = 8) -> str:
    """Recorta el texto para que no invada la columna de al lado (como haría un sistema de facturación)."""
    if stringWidth(texto, fuente, tamanio) <= ancho:
        return texto
    while texto and stringWidth(texto + "...", fuente, tamanio) > ancho:
        texto = texto[:-1]
    return texto.rstrip(" ,") + "..."


def _dibujar_qr(c: canvas.Canvas, texto: str, x: float, y: float, lado: float) -> None:
    widget = QrCodeWidget(texto, barLevel="M")
    widget.barWidth = lado
    widget.barHeight = lado
    dibujo = Drawing(lado, lado)
    dibujo.add(widget)
    renderPDF.draw(dibujo, c, x, y)


def _encabezado(c: canvas.Canvas, cmp: Comprobante, pagina: int, total_paginas: int) -> float:
    c.setFont("Helvetica", 7)
    c.drawString(30, ALTO - 20, "DOCUMENTO FICTICIO - DEMO - DATOS SINTÉTICOS GENERADOS CON FAKER")
    c.drawRightString(ANCHO - 30, ALTO - 20, f"Pág. {pagina}/{total_paginas}")

    top = ALTO - 40
    c.rect(30, top - 150, ANCHO - 60, 150)
    c.line(ANCHO / 2, top - 150, ANCHO / 2, top - 50)

    # Recuadro de la letra
    c.rect(ANCHO / 2 - 25, top - 50, 50, 50, fill=0)
    c.setFont("Helvetica-Bold", 28)
    c.drawCentredString(ANCHO / 2, top - 32, cmp.letra or "-")
    c.setFont("Helvetica", 7)
    c.drawCentredString(ANCHO / 2, top - 45, f"COD. {cmp.tipo_cmp:02d}")

    # Emisor (izquierda)
    c.setFont("Helvetica-Bold", 12)
    c.drawString(40, top - 25, cmp.emisor.razon_social)
    c.setFont("Helvetica", 8)
    c.drawString(40, top - 70, f"Razón Social: {cmp.emisor.razon_social}")
    c.drawString(40, top - 85, _ajustar(f"Domicilio Comercial: {cmp.emisor.domicilio}", ANCHO / 2 - 50))
    c.drawString(40, top - 100, f"Condición frente al IVA: {cmp.emisor.condicion_iva}")

    # Datos del comprobante (derecha)
    desc = TIPOS_COMPROBANTE.get(cmp.tipo_cmp, "COMPROBANTE")
    nombre = "NOTA DE CRÉDITO" if "NOTA DE CREDITO" in desc else "FACTURA"
    x = ANCHO / 2 + 35
    c.setFont("Helvetica-Bold", 14)
    c.drawString(x, top - 25, nombre)
    c.setFont("Helvetica", 8)
    c.drawString(x, top - 55, f"Punto de Venta: {cmp.pto_vta:05d}    Comp. Nro: {cmp.nro_cmp:08d}")
    c.drawString(x, top - 70, f"Fecha de Emisión: {fmt_fecha(cmp.fecha)}")
    c.drawString(x, top - 85, f"CUIT: {cmp.emisor.cuit}")
    c.drawString(x, top - 100, "Ingresos Brutos: Convenio Multilateral")
    c.drawString(x, top - 115, "Fecha de Inicio de Actividades: 01/03/2015")
    if cmp.leyenda_extra:
        c.drawString(x, top - 130, cmp.leyenda_extra)

    # Receptor
    y = top - 175
    c.rect(30, y - 30, ANCHO - 60, 45)
    c.drawString(40, y, f"CUIT: {cmp.receptor_cuit}")
    c.drawString(200, y, f"Apellido y Nombre / Razón Social: {cmp.receptor_nombre}")
    c.drawString(40, y - 18, "Condición frente al IVA: IVA Responsable Inscripto")
    c.drawString(300, y - 18, "Condición de venta: Cuenta Corriente")
    if cmp.moneda != "PES":
        y -= 40
        c.drawString(40, y, f"Moneda: {cmp.moneda}    Cotización: $ {fmt_ar(cmp.ctz, 6)}")
    return y - 50


def _items(c: canvas.Canvas, items: list[Item], y: float) -> None:
    c.setFont("Helvetica-Bold", 8)
    c.drawString(40, y, "Código")
    c.drawString(100, y, "Producto / Servicio")
    c.drawRightString(380, y, "Cantidad")
    c.drawRightString(470, y, "Precio Unit.")
    c.drawRightString(ANCHO - 40, y, "Subtotal")
    c.line(30, y - 4, ANCHO - 30, y - 4)
    c.setFont("Helvetica", 8)
    for item in items:
        y -= 16
        c.drawString(40, y, item.codigo)
        c.drawString(100, y, item.descripcion)
        c.drawRightString(380, y, fmt_ar(item.cantidad))
        c.drawRightString(470, y, fmt_ar(item.precio))
        c.drawRightString(ANCHO - 40, y, fmt_ar(item.subtotal))


def _pie(c: canvas.Canvas, cmp: Comprobante, qr_texto: str | None) -> None:
    total_impreso = cmp.importe_texto if cmp.importe_texto is not None else cmp.total
    x = ANCHO - 40
    c.setFont("Helvetica", 9)
    y = 230
    renglon = y
    if cmp.letra == "A":
        c.drawRightString(x, renglon, f"Importe Neto Gravado: $ {fmt_ar(cmp.neto)}")
        for alicuota, importe in cmp.iva_por_alicuota.items():
            renglon -= 15
            porcentaje = fmt_ar(alicuota * 100, 1).removesuffix(",0")
            c.drawRightString(x, renglon, f"IVA {porcentaje}%: $ {fmt_ar(importe)}")
    else:
        c.drawRightString(x, renglon, f"Subtotal: $ {fmt_ar(cmp.neto)}")
    if cmp.otros_tributos:
        renglon -= 15
        c.drawRightString(x, renglon, f"Importe Otros Tributos: $ {fmt_ar(cmp.otros_tributos)}")
    c.setFont("Helvetica-Bold", 10)
    c.drawRightString(x, min(y - 35, renglon - 20), f"Importe Total: $ {fmt_ar(total_impreso)}")

    c.line(30, 150, ANCHO - 30, 150)
    if qr_texto:
        _dibujar_qr(c, qr_texto, 35, 45, 95)
    c.setFont("Helvetica-Oblique", 8)
    c.drawString(145, 120, "Comprobante autorizado (simulado)")
    c.setFont("Helvetica-Bold", 9)
    c.drawRightString(x, 120, f"CAE N°: {cmp.cae}")
    c.drawRightString(x, 105, f"Fecha de Vto. de CAE: {fmt_fecha(cmp.cae_vto)}")


def render_pdf(cmp: Comprobante, qr_texto: str | None) -> bytes:
    """Devuelve los bytes del PDF. Determinístico: mismo comprobante -> mismos bytes."""
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    c.setTitle("Documento ficticio")
    c.setAuthor("Generador sintetico")
    paginas = [cmp.items[i : i + ITEMS_POR_PAGINA] for i in range(0, len(cmp.items), ITEMS_POR_PAGINA)]
    for n, items in enumerate(paginas, start=1):
        c.drawImage(_marca_de_agua(), 60, 250, width=480, height=330, mask="auto")
        y = _encabezado(c, cmp, n, len(paginas))
        _items(c, items, y)
        if n == len(paginas):
            _pie(c, cmp, qr_texto)
        c.showPage()
    c.save()
    return buffer.getvalue()


def rasterizar(pdf: bytes, dpi: int = 150) -> bytes:
    """Simula un escaneo: cada página pasa a ser una imagen JPEG, sin capa de texto."""
    doc = pdfium.PdfDocument(pdf)
    buffer = io.BytesIO()
    c = canvas.Canvas(buffer, pagesize=A4, invariant=1)
    for pagina in doc:
        img = pagina.render(scale=dpi / 72).to_pil().convert("L")
        jpg = io.BytesIO()
        img.save(jpg, format="JPEG", quality=85)
        jpg.seek(0)
        c.drawImage(ImageReader(jpg), 0, 0, width=ANCHO, height=ALTO)
        c.showPage()
    c.save()
    doc.close()
    return buffer.getvalue()
