import csv
import hashlib
from datetime import date
from decimal import Decimal

import pytest

from cuentas_pagar.pipeline import procesar_carpeta
from cuentas_pagar.exportar import escribir_salidas as escribir_salidas_a
from cuentas_pagar.tres_vias.carga import Entradas, ErrorCardinalidad, cargar_entradas
from cuentas_pagar.tres_vias.cotejo import conciliar, total_de_lineas
from cuentas_pagar.tres_vias.exportar import escribir_salidas
from cuentas_pagar.tres_vias.modelos import Encabezado, LineaFactura, LineaOC, Recepcion, Tolerancias, Tributo
from cuentas_pagar.tres_vias.sintetico import generar_escenario

CUIT = "30000000007"
OTRO = "30005090454"
CLAVE = f"{CUIT}-001-00001-00000001"
TOL = Tolerancias()


def _oc(cantidad="100", precio="1000.00", moneda="PES", proveedor=CUIT, linea=1):
    return LineaOC(fila=2, nro_oc="OC-1", linea_oc=linea, cuit_proveedor=proveedor, material="M", unidad="UN",
                   cantidad=Decimal(cantidad), precio_unitario=Decimal(precio), moneda=moneda, fecha=date(2026, 1, 1))


def _rec(cantidad="100", nro="R-1"):
    return Recepcion(fila=2, nro_recepcion=nro, fecha=date(2026, 1, 5), nro_oc="OC-1", linea_oc=1, cantidad=Decimal(cantidad))


def _lin(cantidad="100", precio="1000.00", doc="D-1", clave=CLAVE, oc="OC-1", alicuota="0.21", linea=1):
    return LineaFactura(fila=2, nro_documento=doc, linea=linea, clave_comprobante=clave, nro_oc=oc, linea_oc=1,
                        cantidad=Decimal(cantidad), precio_unitario=Decimal(precio), alicuota_iva=Decimal(alicuota))


def _enc(lineas, clave=CLAVE, moneda="PES", naturaleza="factura", estado="ok", fecha=date(2026, 1, 10), tributos=Decimal("0")):
    return Encabezado(clave=clave, cuit=clave[:11], fecha=fecha, importe=total_de_lineas(lineas, tributos),
                      moneda=moneda, naturaleza=naturaleza, estado=estado, archivo="x.pdf")


def _correr(ocs, recs, lineas, encabezados=None, tributos=(), tol=TOL):
    if encabezados is None:
        encabezados = {CLAVE: _enc([l for l in lineas if l.clave_comprobante == CLAVE])}
    e = Entradas(ocs=ocs, recepciones=recs, lineas=lineas, tributos=list(tributos), encabezados=encabezados)
    c = conciliar(e, tol)
    codigos: dict[str, set[str]] = {}
    for x in c.excepciones:
        codigos.setdefault(x.nro_documento, set()).add(x.codigo)
    return {d.nro_documento: (d.estado, codigos.get(d.nro_documento, set())) for d in c.documentos}, c


def test_coincide():
    res, _ = _correr([_oc()], [_rec()], [_lin()])
    assert res["D-1"] == ("aprobable", set())


@pytest.mark.parametrize(
    ("precio", "cantidad", "esperado"),
    [
        ("1015.00", "10", ("aprobable", set())),  # +1,5 % y 150 de exceso: dentro de ambas
        ("1030.00", "10", ("retenida", {"PRECIO_FUERA_TOLERANCIA"})),  # +3 %: supera el %
        ("1015.00", "100", ("retenida", {"PRECIO_FUERA_TOLERANCIA"})),  # +1,5 % pero 1.500 de exceso: supera el monto
        ("950.00", "10", ("aprobable", {"PRECIO_MENOR_OC"})),  # menor: solo advertencia
    ],
)
def test_tolerancia_de_precio_exige_ambas_condiciones(precio, cantidad, esperado):
    res, _ = _correr([_oc()], [_rec()], [_lin(cantidad=cantidad, precio=precio)])
    assert res["D-1"] == esperado


def test_recepcion_insuficiente_con_acumulado():
    lineas = [_lin(cantidad="60"), _lin(cantidad="50", doc="D-2", clave=f"{CUIT}-001-00001-00000002")]
    encs = {l.clave_comprobante: _enc([l], clave=l.clave_comprobante, fecha=date(2026, 1, 10 + i)) for i, l in enumerate(lineas)}
    res, _ = _correr([_oc()], [_rec("100")], lineas, encs)
    assert res["D-1"] == ("aprobable", set())
    assert res["D-2"] == ("retenida", {"RECEPCION_INSUFICIENTE", "CANTIDAD_EXCEDE_OC"})


def test_misma_linea_cantidad_y_precio_es_posible_duplicado():
    lineas = [_lin(cantidad="40"), _lin(cantidad="40", doc="D-2", clave=f"{CUIT}-001-00001-00000002")]
    encs = {l.clave_comprobante: _enc([l], clave=l.clave_comprobante, fecha=date(2026, 1, 10 + i)) for i, l in enumerate(lineas)}
    res, _ = _correr([_oc()], [_rec("100")], lineas, encs)
    assert res["D-2"] == ("aprobable", {"POSIBLE_DUPLICADO"})  # advertencia: cabe en lo recibido


def test_cantidad_excede_oc_con_tolerancia():
    lineas = [_lin(cantidad="105")]
    res, _ = _correr([_oc()], [_rec("105")], lineas)
    assert res["D-1"] == ("retenida", {"CANTIDAD_EXCEDE_OC"})
    res, _ = _correr([_oc()], [_rec("105")], lineas, tol=Tolerancias(cantidad_pct=Decimal("5")))
    assert res["D-1"] == ("aprobable", set())


def test_recepcion_excede_oc_aunque_la_factura_no():
    res, _ = _correr([_oc()], [_rec("60"), _rec("60", nro="R-2")], [_lin(cantidad="50")])
    assert res["D-1"] == ("retenida", {"CANTIDAD_EXCEDE_OC"})


def test_oc_inexistente_y_proveedor_distinto():
    res, _ = _correr([_oc()], [_rec()], [_lin(oc="OC-9")])
    assert res["D-1"] == ("retenida", {"OC_INEXISTENTE"})
    res, _ = _correr([_oc(proveedor=OTRO)], [_rec()], [_lin()])
    assert res["D-1"] == ("retenida", {"PROVEEDOR_DISTINTO"})


def test_moneda_distinta_no_compara_precio():
    lineas = [_lin(precio="1100000.00")]
    res, _ = _correr([_oc(precio="1000.00", moneda="DOL")], [_rec()], lineas)
    assert res["D-1"] == ("retenida", {"MONEDA_DISTINTA"})


def test_factura_duplicada_no_suma_al_acumulado():
    lineas = [_lin(cantidad="100"), _lin(cantidad="100", doc="D-2")]
    res, c = _correr([_oc()], [_rec("100")], lineas, {CLAVE: _enc(lineas[:1])})
    assert res["D-1"] == ("aprobable", set())
    assert res["D-2"] == ("retenida", {"FACTURA_DUPLICADA"})
    assert c.saldos[0].facturado == Decimal("100")


def test_nota_de_credito_fuera_de_alcance():
    lineas = [_lin(cantidad="5")]
    res, _ = _correr([_oc()], [_rec()], lineas, {CLAVE: _enc(lineas, naturaleza="nota_credito")})
    assert res["D-1"] == ("retenida", {"NC_NO_SOPORTADA"})


def test_factura_no_validada():
    lineas = [_lin()]
    res, _ = _correr([_oc()], [_rec()], lineas, {})
    assert res["D-1"] == ("retenida", {"FACTURA_NO_VALIDADA"})
    res, _ = _correr([_oc()], [_rec()], lineas, {CLAVE: _enc(lineas, estado="revisar")})
    assert res["D-1"] == ("retenida", {"FACTURA_NO_VALIDADA"})


def test_total_con_otros_tributos_y_alicuotas():
    lineas = [_lin(cantidad="10", precio="1000.00"), _lin(cantidad="1", precio="385000.00", alicuota="0.105", linea=2)]
    lineas[1] = lineas[1].model_copy(update={"linea_oc": 1})
    # neto 395.000; IVA 2.100 + 40.425; percepción 11.850
    assert total_de_lineas(lineas, Decimal("11850")) == Decimal("449375.00")
    tributo = Tributo(fila=2, nro_documento="D-1", concepto="Percepción IIBB", importe=Decimal("11850"))
    oc = _oc(cantidad="1000", precio="1000.00")
    encs = {CLAVE: _enc(lineas, tributos=Decimal("11850"))}
    res, _ = _correr([oc], [_rec("1000")], lineas, encs, tributos=[tributo])
    assert "TOTAL_NO_CONCILIA" not in res["D-1"][1]
    res, _ = _correr([oc], [_rec("1000")], lineas, encs)  # sin cargar la percepción
    assert "TOTAL_NO_CONCILIA" in res["D-1"][1]


def _csv(ruta, columnas, filas):
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(columnas)
        w.writerows(filas)


def test_cardinalidad_detiene_la_corrida(tmp_path):
    _csv(tmp_path / "ordenes_compra.csv",
         ["nro_oc", "linea_oc", "cuit_proveedor", "material", "unidad", "cantidad", "precio_unitario", "moneda", "fecha"],
         [["OC-1", 1, CUIT, "M", "UN", 10, 5, "PES", "2026-01-01"], ["OC-1", 1, CUIT, "M", "UN", 20, 5, "PES", "2026-01-01"]])
    _csv(tmp_path / "recepciones.csv", ["nro_recepcion", "fecha", "nro_oc", "linea_oc", "cantidad"], [])
    _csv(tmp_path / "facturas_lineas.csv",
         ["nro_documento", "linea", "clave_comprobante", "nro_oc", "linea_oc", "cantidad", "precio_unitario", "alicuota_iva"], [])
    _csv(tmp_path / "facturas.csv", ["clave_comprobante"], [])
    with pytest.raises(ErrorCardinalidad, match="filas 2, 3"):
        cargar_entradas(tmp_path, tmp_path / "facturas.csv")


@pytest.fixture(scope="module")
def demo(tmp_path_factory):
    base = tmp_path_factory.mktemp("demo")
    generar_escenario(base / "esc", semilla=7, normales=1)
    fecha = date(2026, 12, 17)
    escribir_salidas_a(base / "a", procesar_carpeta(base / "esc" / "pdf", fecha), fecha)
    return base, fecha


def test_demo_de_punta_a_punta(demo):
    base, _ = demo
    c = conciliar(cargar_entradas(base / "esc", base / "a" / "facturas.csv"), TOL)
    codigos: dict[str, set[str]] = {}
    for x in c.excepciones:
        codigos.setdefault(x.nro_documento, set()).add(x.codigo)
    with (base / "esc" / "esperado.csv").open(encoding="utf-8") as f:
        esperado = list(csv.DictReader(f))
    assert len(c.documentos) == len(esperado)
    obtenido = {d.nro_documento: d.estado for d in c.documentos}
    for e in esperado:
        assert obtenido[e["nro_documento"]] == e["estado"], e["caso"]
        assert codigos.get(e["nro_documento"], set()) == set(filter(None, e["codigos"].split(";"))), e["caso"]


def test_salidas_idempotentes(demo, tmp_path):
    base, fecha = demo
    for corrida in ("x", "y"):
        c = conciliar(cargar_entradas(base / "esc", base / "a" / "facturas.csv"), TOL)
        escribir_salidas(tmp_path / corrida, c, fecha)
    for nombre in ("documentos_tres_vias.csv", "lineas_tres_vias.csv", "saldos_oc.csv", "excepciones_tres_vias.csv", "tres_vias.xlsx"):
        a = hashlib.sha256((tmp_path / "x" / nombre).read_bytes()).hexdigest()
        b = hashlib.sha256((tmp_path / "y" / nombre).read_bytes()).hexdigest()
        assert a == b, nombre
