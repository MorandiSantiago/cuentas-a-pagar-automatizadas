from datetime import date
from decimal import Decimal

import pytest

from cuentas_pagar.formatos import FormatoInvalido, detectar_separador, leer_csv, leer_decimal, leer_fecha


def test_detectar_separador():
    assert detectar_separador("a,b,c\n") == ","
    assert detectar_separador("a;b;c\n") == ";"
    assert detectar_separador("descripcion;importe\n") == ";"


@pytest.mark.parametrize(
    ("texto", "estilo", "esperado"),
    [
        ("1234.56", "auto", Decimal("1234.56")),
        ("1.234,56", "auto", Decimal("1234.56")),
        ("1234,5", "ar", Decimal("1234.5")),
        ("73.023,00", "ar", Decimal("73023.00")),
        ("0,105", "ar", Decimal("0.105")),
        ("0.21", "auto", Decimal("0.21")),
        ("59", "ar", Decimal("59")),
        ("1774.50", "ar", Decimal("1774.50")),  # punto decimal con 2 decimales: no es ambiguo
        ("$ 1234", "auto", Decimal("1234")),
        ("1.050,123456", "ar", Decimal("1050.123456")),
    ],
)
def test_leer_decimal(texto, estilo, esperado):
    assert leer_decimal(texto, estilo) == esperado


@pytest.mark.parametrize(
    ("texto", "estilo"),
    [
        ("1.234", "ar"),  # ¿mil doscientos treinta y cuatro o 1,234?
        ("0.105", "ar"),  # en un archivo con ";" también es ambiguo
        ("1,234.56", "auto"),
        ("", "auto"),
        ("abc", "auto"),
    ],
)
def test_leer_decimal_rechaza_ambiguos_e_invalidos(texto, estilo):
    with pytest.raises(FormatoInvalido):
        leer_decimal(texto, estilo)


def test_en_archivos_con_coma_el_punto_es_decimal():
    assert leer_decimal("1.234", "auto") == Decimal("1.234")


@pytest.mark.parametrize(("texto", "esperado"), [("2026-04-18", date(2026, 4, 18)), ("18/04/2026", date(2026, 4, 18)), ("8/4/2026", date(2026, 4, 8))])
def test_leer_fecha(texto, esperado):
    assert leer_fecha(texto) == esperado


@pytest.mark.parametrize("texto", ["31/02/2026", "2026/04/18", "18-04-2026", ""])
def test_leer_fecha_invalida(texto):
    with pytest.raises(FormatoInvalido):
        leer_fecha(texto)


def test_leer_csv_con_bom_y_punto_y_coma(tmp_path):
    ruta = tmp_path / "x.csv"
    ruta.write_text("\ufeffnro_oc;cantidad\nOC-1;1.234,5\n", encoding="utf-8")
    filas, separador = leer_csv(ruta)
    assert separador == ";"
    assert filas == [{"nro_oc": "OC-1", "cantidad": "1.234,5"}]
