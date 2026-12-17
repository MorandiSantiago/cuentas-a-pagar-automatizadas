from datetime import date
from decimal import Decimal

import pytest

from cuentas_pagar.modelos import DatosQR
from cuentas_pagar.validacion import clave_comprobante, cruzar_qr_texto, validar_forma, validar_reglas

HOY = date(2026, 12, 17)
BASE = {
    "ver": 1, "fecha": "2026-10-13", "cuit": 30000000007, "ptoVta": 10, "tipoCmp": 1,
    "nroCmp": 94, "importe": Decimal("12100.00"), "moneda": "PES", "ctz": 1,
    "tipoDocRec": 80, "nroDocRec": 20000000001, "tipoCodAut": "E", "codAut": 70417054367476,
}


def _datos(**cambios) -> DatosQR:
    return DatosQR.model_validate({**BASE, **cambios})


def _codigos(excepciones) -> list[str]:
    return sorted(e.codigo for e in excepciones)


def test_comprobante_valido_sin_excepciones():
    assert validar_reglas(_datos(), "a.pdf", HOY) == []


@pytest.mark.parametrize(
    ("cambios", "codigo"),
    [
        ({"cuit": 30000000008}, "CUIT_EMISOR_INVALIDO"),
        ({"nroDocRec": 20000000002}, "CUIT_RECEPTOR_INVALIDO"),
        ({"tipoCmp": 14}, "TIPO_CMP_DESCONOCIDO"),  # el 14 no existe en la tabla
        ({"moneda": "XYZ"}, "MONEDA_DESCONOCIDA"),
        ({"tipoDocRec": 50}, "TIPO_DOC_DESCONOCIDO"),
        ({"fecha": "2026-12-18"}, "FECHA_FUTURA"),
        ({"ctz": Decimal("1050.5")}, "COTIZACION_INCONSISTENTE"),  # PES con ctz != 1
        ({"moneda": "DOL", "ctz": 0}, "COTIZACION_INCONSISTENTE"),
        ({"importe": 0}, "IMPORTE_NO_POSITIVO"),
    ],
)
def test_reglas_de_negocio(cambios, codigo):
    assert _codigos(validar_reglas(_datos(**cambios), "a.pdf", HOY)) == [codigo]


def test_receptor_dni_no_se_valida_como_cuit():
    assert validar_reglas(_datos(tipoDocRec=96, nroDocRec=12345678), "a.pdf", HOY) == []


def test_moneda_extranjera_con_cotizacion():
    assert validar_reglas(_datos(moneda="DOL", ctz=Decimal("1050.250000")), "a.pdf", HOY) == []


def test_errores_de_forma_se_informan_todos_juntos():
    d, exc = validar_forma({**BASE, "cuit": "123", "codAut": "1", "importe": Decimal("1.234")}, "a.pdf", "qr")
    assert d is None
    assert {e.campo for e in exc} == {"cuit_emisor", "cod_aut", "importe"}
    assert {e.codigo for e in exc} == {"QR_CAMPO_INVALIDO"}


def test_error_de_forma_desde_texto_usa_codigo_de_texto():
    _, exc = validar_forma({**BASE, "codAut": "123"}, "a.pdf", "texto")
    assert [e.codigo for e in exc] == ["TEXTO_INCOMPLETO"]


def test_cruce_sin_diferencias():
    texto = {"cuit": "30000000007", "ptoVta": 10, "nroCmp": 94, "importe": Decimal("12100"), "codAut": "70417054367476"}
    assert cruzar_qr_texto(_datos(), texto, "a.pdf") == []


def test_cruce_detecta_importe_y_cae_distintos():
    texto = {"cuit": "30000000007", "importe": Decimal("13100.00"), "codAut": "70417054367470"}
    exc = cruzar_qr_texto(_datos(), texto, "a.pdf")
    assert [(e.codigo, e.campo) for e in exc] == [
        ("QR_TEXTO_DISCREPANCIA", "importe"),
        ("QR_TEXTO_DISCREPANCIA", "cod_aut"),
    ]


def test_cruce_ignora_campos_ausentes_en_el_texto():
    assert cruzar_qr_texto(_datos(), {}, "a.pdf") == []


def test_clave_comprobante():
    assert clave_comprobante(_datos()) == "30000000007-001-00010-00000094"
