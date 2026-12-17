import pytest

from cuentas_pagar import cuit


@pytest.mark.parametrize(
    "valor",
    [
        "30000000007",  # ejemplo oficial de ARCA (emisor)
        "20000000001",  # ejemplo oficial de ARCA (receptor)
        "30-00000000-7",
        30000000007,
    ],
)
def test_cuits_validos(valor):
    assert cuit.es_valido(valor)


@pytest.mark.parametrize(
    "valor",
    [
        "30000000008",  # verificador incorrecto
        "3000000000",  # 10 dígitos
        "300000000070",  # 12 dígitos
        "3000000000A",
        "",
    ],
)
def test_cuits_invalidos(valor):
    assert not cuit.es_valido(valor)


def test_verificador_caso_general():
    # Pesos 5,4,3,2,7,6,5,4,3,2: 2*5 + 5*2 = 20; 20 % 11 = 9; 11 - 9 = 2
    assert cuit.digito_verificador("2000000005") == 2


def test_verificador_11_da_0():
    # suma 0 -> 11 - 0 = 11 -> 0
    assert cuit.digito_verificador("0000000000") == 0


def test_verificador_10_no_existe():
    # 6*2 = 12; 12 % 11 = 1; 11 - 1 = 10 -> no hay verificador válido
    assert cuit.digito_verificador("0000000006") is None


def test_formatear_y_completar():
    assert cuit.formatear("30000000007") == "30-00000000-7"
    assert cuit.completar("3000000000") == "30000000007"
    assert cuit.completar("0000000006") is None
