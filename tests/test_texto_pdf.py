from datetime import date
from decimal import Decimal

import pytest

from cuentas_pagar.pdf import PDFIlegible, leer_qrs, leer_texto
from cuentas_pagar.qr import codificar, decodificar
from cuentas_pagar.sintetico.lote import Generador, datos_qr
from cuentas_pagar.sintetico.render import rasterizar, render_pdf
from cuentas_pagar.texto import extraer

TEXTO_FACTURA = """\
A
Proveedor S.A. FACTURA
COD. 01
Punto de Venta: 00013 Comp. Nro: 00007093
Razón Social: Proveedor S.A. Fecha de Emisión: 24/07/2026
Domicilio Comercial: Calle 7 N° 850 CUIT: 30-00000000-7
CUIT: 30009999996 Apellido y Nombre / Razón Social: EMPRESA DEMO
Moneda: DOL Cotización: $ 1.158,218900
Importe Total: $ 105.275,45
CAE N°: 74884646873240
"""


def test_extrae_encabezado_completo():
    r = extraer(TEXTO_FACTURA)
    assert r.completo
    d = r.datos
    assert d["cuit"] == "30000000007"
    assert (d["tipoCmp"], d["ptoVta"], d["nroCmp"]) == (1, 13, 7093)
    assert d["fecha"] == "2026-07-24"
    assert d["importe"] == Decimal("105275.45")
    assert (d["moneda"], d["ctz"]) == ("DOL", Decimal("1158.218900"))
    assert (d["tipoCodAut"], d["codAut"]) == ("E", "74884646873240")
    assert (d["tipoDocRec"], d["nroDocRec"]) == (80, "30009999996")


def test_sin_moneda_asume_pesos():
    r = extraer(TEXTO_FACTURA.replace("Moneda: DOL Cotización: $ 1.158,218900\n", ""))
    assert (r.datos["moneda"], r.datos["ctz"]) == ("PES", 1)


def test_caea():
    r = extraer(TEXTO_FACTURA.replace("CAE N°:", "CAEA N°:"))
    assert r.datos["tipoCodAut"] == "A"


def test_faltantes():
    r = extraer("Factura sin datos útiles")
    assert not r.completo
    assert {"cuit", "importe", "codAut"} <= set(r.faltantes)


def test_importe_ambiguo_queda_como_faltante():
    r = extraer(TEXTO_FACTURA.replace("$ 105.275,45", "105,275.45"))
    assert "importe" in r.faltantes


@pytest.fixture(scope="module")
def comprobante():
    gen = Generador(semilla=99)
    return gen.comprobante(tipo_cmp=6)


def test_lee_qr_de_pdf_digital_y_escaneado(comprobante):
    texto_qr = codificar(datos_qr(comprobante))
    pdf = render_pdf(comprobante, texto_qr)
    for documento in (pdf, rasterizar(pdf)):
        paginas, qrs = leer_qrs(documento)
        assert paginas == 1
        assert [q.texto for q in qrs] == [texto_qr]
        assert decodificar(qrs[0].texto)["nroCmp"] == comprobante.nro_cmp


def test_pdf_sin_qr_y_escaneo_sin_texto(comprobante):
    pdf = render_pdf(comprobante, None)
    assert leer_qrs(pdf)[1] == []
    assert "Importe Total" in leer_texto(pdf)
    assert leer_texto(rasterizar(pdf)).strip() == ""


def test_texto_del_pdf_coincide_con_el_comprobante(comprobante):
    r = extraer(leer_texto(render_pdf(comprobante, None)))
    assert r.completo
    assert r.datos["importe"] == comprobante.total
    assert r.datos["fecha"] == comprobante.fecha.isoformat()
    assert isinstance(comprobante.fecha, date)


def test_pdf_corrupto():
    with pytest.raises(PDFIlegible):
        leer_qrs(b"esto no es un PDF")


def test_domicilio_largo_no_invade_el_cuit_del_emisor(comprobante):
    # Regresión: un domicilio largo se mezclaba con "CUIT:" y el texto tomaba el CUIT del receptor.
    from dataclasses import replace

    from cuentas_pagar.sintetico.render import Proveedor

    largo = "Av. Río Negro N° 236, San Salvador de Jujuy, Tierra del Fuego, Provincia de Buenos Aires"
    emisor = Proveedor(comprobante.emisor.razon_social, comprobante.emisor.cuit, largo, comprobante.emisor.condicion_iva)
    r = extraer(leer_texto(render_pdf(replace(comprobante, emisor=emisor), None)))
    assert r.datos["cuit"] == comprobante.emisor.cuit
