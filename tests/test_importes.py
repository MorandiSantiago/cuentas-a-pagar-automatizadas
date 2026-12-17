from decimal import Decimal

import pytest

from cuentas_pagar.importes import ImporteInvalido, leer_importe_ar


@pytest.mark.parametrize(
    ("texto", "esperado"),
    [
        ("1.234,56", Decimal("1234.56")),
        ("$ 1.234,56", Decimal("1234.56")),
        ("$1.234,56", Decimal("1234.56")),
        ("1234,5", Decimal("1234.5")),
        ("-1.234,56", Decimal("-1234.56")),
        ("$ -1.234,56", Decimal("-1234.56")),
        ("1.234.567,89", Decimal("1234567.89")),
        ("0,01", Decimal("0.01")),
        ("12100,00", Decimal("12100.00")),
        ("1234", Decimal("1234")),
        ("  $\u00a01.234,56 ", Decimal("1234.56")),  # espacio duro, típico de PDFs
        ("ARS 10,00", Decimal("10.00")),
    ],
)
def test_formatos_aceptados(texto, esperado):
    valor = leer_importe_ar(texto)
    assert valor == esperado
    assert isinstance(valor, Decimal)


@pytest.mark.parametrize(
    "texto",
    [
        "1,234.56",  # formato EE. UU.
        "1.234",  # ambiguo: ¿mil o uno con decimales?
        "1.23,45",  # grupo de miles mal formado
        "12,345",  # más de 2 decimales
        "",
        "   ",
        "abc",
        "1.234,5.6",
    ],
)
def test_formatos_rechazados(texto):
    with pytest.raises(ImporteInvalido):
        leer_importe_ar(texto)


def test_cotizacion_con_6_decimales():
    assert leer_importe_ar("1.050,123456", decimales_max=6) == Decimal("1050.123456")


def test_nunca_pasa_por_float():
    # 0,1 + 0,2 en float da 0.30000000000000004
    assert leer_importe_ar("0,10") + leer_importe_ar("0,20") == Decimal("0.30")
