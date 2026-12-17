import csv

import pytest

from cuentas_pagar.evaluar import ErrorCardinalidad, evaluar, informe_markdown

COLS_F = ["archivo", "metodo", "estado", "cuit_emisor", "importe", "ctz"]


def _csv(ruta, columnas, filas):
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columnas, lineterminator="\n")
        w.writeheader()
        w.writerows(filas)
    return ruta


def test_compara_decimales_por_valor_y_cuenta_falsos_aceptados(tmp_path):
    fact = _csv(tmp_path / "facturas.csv", COLS_F, [
        {"archivo": "a.pdf", "metodo": "qr", "estado": "ok", "cuit_emisor": "30000000007", "importe": "100.50", "ctz": "1158.2189"},
        {"archivo": "b.pdf", "metodo": "qr", "estado": "ok", "cuit_emisor": "30000000007", "importe": "99.00", "ctz": "1"},
    ])
    esp = _csv(tmp_path / "esperado.csv", ["archivo", "estado", "cuit_emisor", "importe", "ctz"], [
        {"archivo": "a.pdf", "estado": "ok", "cuit_emisor": "30000000007", "importe": "100.5", "ctz": "1158.218900"},
        {"archivo": "b.pdf", "estado": "ok", "cuit_emisor": "30000000007", "importe": "100.00", "ctz": "1"},
    ])
    ev = evaluar(fact, esp)
    assert ev.completos == [1, 2]
    assert ev.campos["importe"] == [1, 2]
    assert ev.campos["ctz"] == [2, 2]
    assert ev.falsos_aceptados == 1  # b.pdf sale ok con el importe mal
    assert "b.pdf" in informe_markdown(ev, "t")
    assert "b.pdf" not in informe_markdown(ev, "t", mostrar_detalle=False)


def test_esperado_minimo_solo_con_campos(tmp_path):
    fact = _csv(tmp_path / "facturas.csv", COLS_F, [
        {"archivo": "a.pdf", "metodo": "texto", "estado": "ok", "cuit_emisor": "30000000007", "importe": "1", "ctz": "1"},
    ])
    esp = _csv(tmp_path / "esperado.csv", ["archivo", "importe"], [{"archivo": "a.pdf", "importe": "1.00"}])
    ev = evaluar(fact, esp)
    assert ev.completos == [1, 1]
    assert ev.campos["cuit_emisor"] == [0, 0]  # no se evalúa lo que no está etiquetado


def test_archivo_repetido_es_error_de_cardinalidad(tmp_path):
    fila = {"archivo": "a.pdf", "metodo": "qr", "estado": "ok", "cuit_emisor": "", "importe": "", "ctz": ""}
    fact = _csv(tmp_path / "facturas.csv", COLS_F, [fila, fila])
    esp = _csv(tmp_path / "esperado.csv", ["archivo"], [{"archivo": "a.pdf"}])
    with pytest.raises(ErrorCardinalidad):
        evaluar(fact, esp)


def test_archivos_que_no_coinciden(tmp_path):
    fila = {"archivo": "a.pdf", "metodo": "qr", "estado": "ok", "cuit_emisor": "", "importe": "", "ctz": ""}
    fact = _csv(tmp_path / "facturas.csv", COLS_F, [fila])
    esp = _csv(tmp_path / "esperado.csv", ["archivo"], [{"archivo": "otro.pdf"}])
    with pytest.raises(ErrorCardinalidad):
        evaluar(fact, esp)


def test_planilla_manual_xlsx_con_formato_argentino(tmp_path):
    from openpyxl import load_workbook

    from cuentas_pagar.evaluar import escribir_plantilla

    esp = _csv(tmp_path / "esperado.csv", ["archivo", "cuit_emisor", "fecha", "importe", "ctz", "cod_aut"], [
        {"archivo": "a.pdf", "cuit_emisor": "30000000007", "fecha": "2026-10-13", "importe": "1234.56", "ctz": "1", "cod_aut": "70417054367476"},
        {"archivo": "b.pdf", "cuit_emisor": "30000000007", "fecha": "2026-10-14", "importe": "10.00", "ctz": "1", "cod_aut": "70417054367477"},
        {"archivo": "c.pdf", "cuit_emisor": "30000000007", "fecha": "2026-10-15", "importe": "5.00", "ctz": "1", "cod_aut": "70417054367478"},
    ])
    plantilla = tmp_path / "manual.xlsx"
    escribir_plantilla(plantilla, ["a.pdf", "b.pdf", "c.pdf"])
    wb = load_workbook(plantilla)
    ws = wb["esperado"]
    assert ws["J2"].number_format == "@"  # cod_aut como texto
    # a.pdf bien cargada en formato AR; b.pdf con un error de tipeo; c.pdf sin cargar
    ws["B2"], ws["F2"], ws["G2"], ws["I2"], ws["J2"] = "30-00000000-7", "13/10/2026", "1.234,56", "1", "70417054367476"
    ws["B3"], ws["F3"], ws["G3"], ws["I3"], ws["J3"] = "30000000007", "14/10/2026", "100,00", "1", "70417054367477"
    wb.save(plantilla)

    ev = evaluar(plantilla, esp, solo_presentes=True)
    assert ev.archivos == 2
    assert ev.completos == [1, 2]
    assert ev.falsos_aceptados == 1
    assert ev.metodo == {"manual": 2}


def test_csv_con_punto_y_coma_y_bom(tmp_path):
    ruta = tmp_path / "manual.csv"
    ruta.write_text("\ufeffarchivo;importe\na.pdf;1.234,56\n", encoding="utf-8")
    esp = _csv(tmp_path / "esperado.csv", ["archivo", "importe"], [{"archivo": "a.pdf", "importe": "1234.56"}])
    assert evaluar(ruta, esp).completos == [1, 1]
