import csv
import hashlib
import re
import shutil
from datetime import date

import pytest

from cuentas_pagar.cli import main
from cuentas_pagar.exportar import escribir_salidas
from cuentas_pagar.pipeline import procesar_carpeta
from cuentas_pagar.sintetico.lote import generar_lote

FECHA = date(2026, 12, 17)


@pytest.fixture(scope="module")
def lote(tmp_path_factory):
    carpeta = tmp_path_factory.mktemp("lote")
    filas = generar_lote(carpeta, semilla=11, normales=2)
    return carpeta, {f["archivo"]: f for f in filas}


def _sha(ruta):
    return hashlib.sha256(ruta.read_bytes()).hexdigest()


def test_cada_caso_sembrado_da_el_resultado_esperado(lote):
    carpeta, esperado = lote
    resultado = procesar_carpeta(carpeta, FECHA)
    assert len(resultado.facturas) == len(esperado)  # cardinalidad: 1 fila por PDF
    codigos: dict[str, set[str]] = {}
    for e in resultado.excepciones:
        codigos.setdefault(e.archivo, set()).add(e.codigo)
    for f in resultado.facturas:
        exp = esperado[f.archivo]
        assert (f.metodo, f.estado) == (exp["metodo"], exp["estado"]), exp["caso"]
        assert codigos.get(f.archivo, set()) == set(filter(None, exp["codigos"].split(";"))), exp["caso"]


def test_idempotencia(lote, tmp_path):
    carpeta, _ = lote
    for corrida in ("a", "b"):
        escribir_salidas(tmp_path / corrida, procesar_carpeta(carpeta, FECHA), FECHA)
    for nombre in ("facturas.csv", "excepciones.csv", "reporte.xlsx"):
        assert _sha(tmp_path / "a" / nombre) == _sha(tmp_path / "b" / nombre), nombre


def test_historico_marca_duplicados(lote, tmp_path):
    carpeta, _ = lote
    primera = procesar_carpeta(carpeta, FECHA)
    claves_ok = {f.clave_comprobante for f in primera.facturas if f.estado == "ok"}
    segunda = procesar_carpeta(carpeta, FECHA, historico=claves_ok)
    assert all(f.estado == "revisar" for f in segunda.facturas if f.clave_comprobante in claves_ok)
    assert "DUPLICADO_HISTORICO" in {e.codigo for e in segunda.excepciones}


def test_modo_privado_solo_muestra_agregados(lote, tmp_path, capsys, monkeypatch):
    carpeta, esperado = lote
    entrada = tmp_path / "data" / "privado" / "facturas"
    shutil.copytree(carpeta, entrada)
    monkeypatch.chdir(tmp_path)  # para que un --salida relativo no toque el repo

    assert main(["procesar", str(entrada), "--salida", "otra", "--fecha-proceso", "2026-12-17"]) == 0
    consola = capsys.readouterr().out

    assert "Modo privado" in consola
    assert not re.search(r"\d{11}", consola), "la consola muestra un CUIT"
    assert ".pdf" not in consola, "la consola muestra nombres de archivo"
    assert not re.search(r"\d+\.\d{3},\d{2}", consola), "la consola muestra importes"
    detalle = tmp_path / "data" / "privado" / "salida"
    assert (detalle / "facturas.csv").exists()
    assert not (tmp_path / "otra").exists()
    with (detalle / "facturas.csv").open(encoding="utf-8") as f:
        assert len(list(csv.DictReader(f))) == len(esperado)


def test_historico_acepta_varios_archivos(tmp_path):
    from cuentas_pagar.pipeline import leer_historico

    (tmp_path / "a.csv").write_text("clave_comprobante,estado\nA,ok\nB,revisar\n", encoding="utf-8")
    (tmp_path / "b.csv").write_text("clave_comprobante,estado\nC,ok\n", encoding="utf-8")
    assert leer_historico([tmp_path / "a.csv", tmp_path / "b.csv"]) == {"A", "C"}
    assert leer_historico(tmp_path / "a.csv") == {"A"}


def test_cli_historico_con_varios_archivos(lote, tmp_path, monkeypatch, capsys):
    carpeta, _ = lote
    monkeypatch.chdir(tmp_path)
    assert main(["procesar", str(carpeta), "--salida", "s1", "--fecha-proceso", "2026-12-17"]) == 0
    vacio = tmp_path / "vacio.csv"
    vacio.write_text("clave_comprobante,estado\n", encoding="utf-8")
    capsys.readouterr()
    assert main(["procesar", str(carpeta), "--salida", "s2", "--fecha-proceso", "2026-12-17",
                 "--historico", str(vacio), "s1/facturas.csv"]) == 0
    assert "DUPLICADO_HISTORICO" in capsys.readouterr().out


def test_aviso_si_casi_todas_estan_en_el_historico(lote):
    from cuentas_pagar.pipeline import aviso_historico

    carpeta, _ = lote
    primera = procesar_carpeta(carpeta, FECHA)
    assert aviso_historico(primera) is None  # sin histórico no hay aviso

    claves = {f.clave_comprobante for f in primera.facturas if f.estado == "ok"}
    todo = procesar_carpeta(carpeta, FECHA, historico=claves)
    aviso = aviso_historico(todo)
    assert aviso is not None and "período en curso" in aviso

    una = procesar_carpeta(carpeta, FECHA, historico=set(list(sorted(claves))[:1]))
    assert aviso_historico(una) is None  # una sola repetida: es un duplicado normal


def test_cli_muestra_el_aviso_de_historico(lote, tmp_path, monkeypatch, capsys):
    carpeta, _ = lote
    monkeypatch.chdir(tmp_path)
    assert main(["procesar", str(carpeta), "--salida", "s1", "--fecha-proceso", "2026-12-17"]) == 0
    assert "[AVISO]" not in capsys.readouterr().out
    assert main(["procesar", str(carpeta), "--salida", "s2", "--fecha-proceso", "2026-12-17", "--historico", "s1/facturas.csv"]) == 0
    salida = capsys.readouterr().out
    assert "[AVISO]" in salida and "ya figuran en el histórico" in salida
