import base64
import json
from decimal import Decimal

import pytest

from cuentas_pagar.modelos import DatosQR
from cuentas_pagar.qr import ErrorQR, codificar, decodificar

# Ejemplo oficial: ARCA, QRespecificaciones.pdf, página 2 ("Texto codificado en el QR").
URL_OFICIAL = (
    "https://www.afip.gob.ar/fe/qr/?p="
    "eyJ2ZXIiOjEsImZlY2hhIjoiMjAyMC0xMC0xMyIsImN1"
    "aXQiOjMwMDAwMDAwMDA3LCJwdG9WdGEiOjEwLCJ0aXBvQ21wIjoxLCJucm9DbXAiO"
    "jk0LCJpbXBvcnRlIjoxMjEwMCwibW9uZWRhIjoiRE9MIiwiY3R6Ijo2NSwidGlwb0RvY1JlYyI"
    "6ODAsIm5yb0RvY1JlYyI6MjAwMDAwMDAwMDEsInRpcG9Db2RBdXQiOiJFIiwiY29kQXV"
    "0Ijo3MDQxNzA1NDM2NzQ3Nn0="
)
JSON_OFICIAL = {
    "ver": 1,
    "fecha": "2020-10-13",
    "cuit": 30000000007,
    "ptoVta": 10,
    "tipoCmp": 1,
    "nroCmp": 94,
    "importe": 12100,
    "moneda": "DOL",
    "ctz": 65,
    "tipoDocRec": 80,
    "nroDocRec": 20000000001,
    "tipoCodAut": "E",
    "codAut": 70417054367476,
}


def _url(payload: str, base: str = "https://www.arca.gob.ar/fe/qr/") -> str:
    return f"{base}?p={base64.b64encode(payload.encode()).decode()}"


def test_ejemplo_oficial_de_arca():
    assert decodificar(URL_OFICIAL) == JSON_OFICIAL


def test_ejemplo_oficial_valida_con_el_modelo():
    d = DatosQR.model_validate(decodificar(URL_OFICIAL))
    assert d.cuit == "30000000007"
    assert d.importe == Decimal("12100")
    assert d.cod_aut == "70417054367476"


@pytest.mark.parametrize(
    "base",
    [
        "https://www.arca.gob.ar/fe/qr/",
        "https://arca.gob.ar/fe/qr/",
        "https://www.afip.gob.ar/fe/qr/",
        "https://WWW.AFIP.GOB.AR/fe/qr",
    ],
)
def test_dominios_oficiales(base):
    assert decodificar(_url(json.dumps(JSON_OFICIAL), base))["nroCmp"] == 94


@pytest.mark.parametrize(
    "base",
    [
        "https://www.arca-gob.ar/fe/qr/",  # dominio parecido
        "https://www.arca.gob.ar.example.com/fe/qr/",
        "https://example.com/fe/qr/",
        "http://www.arca.gob.ar/fe/qr/",  # sin https
        "https://www.arca.gob.ar/otra/ruta/",
    ],
)
def test_dominios_no_oficiales(base):
    with pytest.raises(ErrorQR) as e:
        decodificar(_url(json.dumps(JSON_OFICIAL), base))
    assert e.value.codigo == "QR_URL_NO_OFICIAL"


def test_version_desconocida():
    with pytest.raises(ErrorQR) as e:
        decodificar(_url(json.dumps({**JSON_OFICIAL, "ver": 2})))
    assert e.value.codigo == "QR_VERSION_DESCONOCIDA"


def test_version_faltante():
    sin_ver = {k: v for k, v in JSON_OFICIAL.items() if k != "ver"}
    with pytest.raises(ErrorQR) as e:
        decodificar(_url(json.dumps(sin_ver)))
    assert e.value.codigo == "QR_VERSION_DESCONOCIDA"


def test_version_como_texto_se_acepta():
    assert decodificar(_url(json.dumps({**JSON_OFICIAL, "ver": "1"})))["ver"] == 1


def test_base64_corrupto():
    with pytest.raises(ErrorQR) as e:
        decodificar("https://www.arca.gob.ar/fe/qr/?p=%%%no-es-base64%%%")
    assert e.value.codigo == "QR_BASE64_INVALIDO"


def test_sin_parametro_p():
    with pytest.raises(ErrorQR) as e:
        decodificar("https://www.arca.gob.ar/fe/qr/?x=1")
    assert e.value.codigo == "QR_BASE64_INVALIDO"


def test_json_invalido():
    with pytest.raises(ErrorQR) as e:
        decodificar(_url("{esto no es json"))
    assert e.value.codigo == "QR_JSON_INVALIDO"


def test_json_que_no_es_objeto():
    with pytest.raises(ErrorQR) as e:
        decodificar(_url("[1, 2, 3]"))
    assert e.value.codigo == "QR_JSON_INVALIDO"


def test_tolera_relleno_faltante_y_urlsafe():
    p = base64.urlsafe_b64encode(json.dumps(JSON_OFICIAL).encode()).decode().rstrip("=")
    assert decodificar(f"https://www.arca.gob.ar/fe/qr/?p={p}")["cuit"] == 30000000007


def test_signo_mas_no_se_convierte_en_espacio():
    # Un JSON con "?>" produce "+" en Base64 estándar.
    payload = json.dumps({**JSON_OFICIAL, "x": "??>>"})
    url = _url(payload)
    assert "+" in url.split("p=")[1] or "/" in url.split("p=")[1]
    assert decodificar(url)["x"] == "??>>"


def test_decimales_sin_float():
    datos = decodificar(_url('{"ver":1,"importe":1234.10,"ctz":1050.123456}'))
    assert datos["importe"] == Decimal("1234.10")
    assert isinstance(datos["importe"], Decimal)
    assert datos["ctz"] == Decimal("1050.123456")


def test_codificar_ida_y_vuelta():
    datos = {**JSON_OFICIAL, "importe": Decimal("1234.50"), "ctz": Decimal("1050.25")}
    vuelta = decodificar(codificar(datos))
    assert vuelta["importe"] == Decimal("1234.5")
    assert vuelta["ctz"] == Decimal("1050.25")
    assert vuelta["cuit"] == 30000000007
