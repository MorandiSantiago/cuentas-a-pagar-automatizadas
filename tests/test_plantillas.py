import hashlib
from pathlib import Path

from openpyxl import load_workbook

from cuentas_pagar.tres_vias.carga import ARCHIVOS, cargar_entradas
from cuentas_pagar.tres_vias.plantillas import MODELOS, columnas, escribir_plantillas
from cuentas_pagar.tres_vias.sintetico import COLUMNAS

RAIZ = Path(__file__).resolve().parents[1]


def test_columnas_coinciden_con_los_modelos_y_los_datos_de_ejemplo():
    for clave, modelo in MODELOS.items():
        campos = [c for c in modelo.model_fields if c != "fila"]
        assert sorted(columnas(clave)) == sorted(campos), clave
        assert columnas(clave) == COLUMNAS[clave], clave


def test_plantillas_del_repo_estan_al_dia(tmp_path):
    escribir_plantillas(tmp_path)
    for archivo in sorted(tmp_path.iterdir()):
        publicado = RAIZ / "plantillas" / archivo.name
        assert publicado.exists(), f"falta plantillas/{archivo.name}: correr 'cuentas-pagar plantillas-erp'"
        assert hashlib.sha256(publicado.read_bytes()).digest() == hashlib.sha256(archivo.read_bytes()).digest(), (
            f"plantillas/{archivo.name} desactualizada: correr 'cuentas-pagar plantillas-erp'"
        )


def test_formatos_de_celda(tmp_path):
    escribir_plantillas(tmp_path)
    ws = load_workbook(tmp_path / "ordenes_compra.xlsx").worksheets[0]
    encabezado = [c.value for c in ws[1]]
    formato = {col: ws.cell(2, i + 1).number_format for i, col in enumerate(encabezado)}
    assert formato["cuit_proveedor"] == "@"  # texto: sin notación científica
    assert formato["nro_oc"] == "@"
    assert formato["fecha"] == "DD/MM/YYYY"
    assert formato["precio_unitario"].startswith("#,##0.00")


def test_plantillas_completadas_se_pueden_conciliar(tmp_path):
    """Una persona completa las plantillas en Excel (con números, fechas y texto) y concilia."""
    from datetime import date

    escribir_plantillas(tmp_path)
    cuit = "30000000007"
    clave = f"{cuit}-001-00018-00001552"
    filas = {
        "oc": ["OC-1", 1, cuit, "MAT-1", "Disco", "UN", 10, 1774.5, "PES", date(2026, 4, 18)],
        "recepciones": ["REC-1", date(2026, 4, 20), "OC-1", 1, 10],
        "lineas": ["DOC-1", 1, clave, "OC-1", 1, "MAT-1", 10, "1.774,50", "0,21"],
    }
    for k, fila in filas.items():
        ruta = tmp_path / f"{Path(ARCHIVOS[k]).stem}.xlsx"
        wb = load_workbook(ruta)
        wb.worksheets[0].append(fila)
        wb.save(ruta)
    (tmp_path / "facturas_tributos.xlsx").unlink()
    for k in ARCHIVOS:
        (tmp_path / ARCHIVOS[k]).unlink()  # quedan solo los .xlsx
    (tmp_path / "facturas.csv").write_text(
        f"clave_comprobante,cuit_emisor,fecha,importe,moneda,naturaleza,estado,archivo\n"
        f"{clave},{cuit},2026-04-21,21471.45,PES,factura,ok,f.pdf\n",
        encoding="utf-8",
    )
    from cuentas_pagar.tres_vias.cotejo import conciliar
    from cuentas_pagar.tres_vias.modelos import Tolerancias

    c = conciliar(cargar_entradas(tmp_path, tmp_path / "facturas.csv"), Tolerancias())
    assert [(d.estado, d.motivos) for d in c.documentos] == [("aprobable", "")]
