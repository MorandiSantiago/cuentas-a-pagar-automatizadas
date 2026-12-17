import csv
import hashlib

from cuentas_pagar import cuit
from cuentas_pagar.sintetico.lote import CASOS, generar_lote


def _hashes(carpeta):
    return {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in sorted(carpeta.iterdir())}


def test_misma_semilla_mismos_bytes(tmp_path):
    generar_lote(tmp_path / "a", semilla=7, normales=2)
    generar_lote(tmp_path / "b", semilla=7, normales=2)
    assert _hashes(tmp_path / "a") == _hashes(tmp_path / "b")


def test_lote_cubre_todos_los_casos_y_cuits_validos(tmp_path):
    filas = generar_lote(tmp_path, semilla=3, normales=2)
    assert {f["caso"] for f in filas} == set(CASOS)
    for f in filas:
        if f["caso"] == "cuit_invalido":
            assert not cuit.es_valido(f["cuit_emisor"])
        elif f["cuit_emisor"]:
            assert cuit.es_valido(f["cuit_emisor"])
    with (tmp_path / "esperado.csv").open(encoding="utf-8") as fh:
        assert len(list(csv.DictReader(fh))) == len(filas)


def test_duplicado_de_archivo_es_copia_exacta(tmp_path):
    filas = generar_lote(tmp_path, semilla=3, normales=2)
    hashes = _hashes(tmp_path)
    dup = next(f["archivo"] for f in filas if f["caso"] == "duplicado_archivo")
    assert list(hashes.values()).count(hashes[dup]) == 2
