"""Motor del control de 3 vías.

Relación entre tablas: una línea de OC tiene 0..n recepciones y 0..n líneas de factura.
No se cruzan filas contra filas (eso multiplicaría registros): se llevan **acumulados
por línea de OC** y las facturas se procesan en un orden reproducible
(fecha del comprobante, clave, documento, línea).

Qué suma al facturado acumulado: las líneas que identifican bien su OC (existe y es
del mismo proveedor) y que no son de un comprobante duplicado ni de una nota de
crédito. Una línea retenida por precio sí suma: sigue siendo un reclamo de pago
contra esa OC.
"""

from __future__ import annotations

from collections import defaultdict
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from .carga import Entradas
from .modelos import CATALOGO, Encabezado, ExcepcionTV, LineaFactura, LineaOC, Tolerancias, excepcion

CENTAVO = Decimal("0.01")
CIEN = Decimal("100")


@dataclass
class ResultadoLinea:
    nro_documento: str
    linea: int
    clave_comprobante: str
    nro_oc: str
    linea_oc: int
    cantidad: Decimal
    precio_factura: Decimal
    precio_oc: Decimal | None = None
    diferencia_precio_pct: Decimal | None = None
    pedido: Decimal | None = None
    recibido_acumulado: Decimal | None = None
    facturado_acumulado: Decimal | None = None
    estado: str = "coincide"  # coincide | retener
    motivos: str = ""
    fila_factura: int | None = None
    fila_oc: int | None = None
    filas_recepciones: str = ""


@dataclass
class ResultadoDocumento:
    nro_documento: str
    clave_comprobante: str
    cuit_emisor: str
    fecha: date | None
    moneda: str
    total_qr: Decimal | None
    total_lineas: Decimal | None
    otros_tributos: Decimal
    lineas: int
    estado: str = "aprobable"  # aprobable | retenida
    motivos: str = ""
    archivo_pdf: str = ""


@dataclass
class SaldoOC:
    nro_oc: str
    linea_oc: int
    cuit_proveedor: str
    material: str
    moneda: str
    precio_unitario: Decimal
    pedido: Decimal
    recibido: Decimal
    facturado: Decimal
    pendiente_recibir: Decimal
    pendiente_facturar: Decimal


@dataclass
class Conciliacion:
    documentos: list[ResultadoDocumento] = field(default_factory=list)
    lineas: list[ResultadoLinea] = field(default_factory=list)
    saldos: list[SaldoOC] = field(default_factory=list)
    excepciones: list[ExcepcionTV] = field(default_factory=list)


def _q(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, ROUND_HALF_UP)


def total_de_lineas(lineas: list[LineaFactura], tributos: Decimal) -> Decimal:
    """Neto + IVA redondeado por alícuota (como lo calcula el comprobante) + otros tributos."""
    netos: dict[Decimal, Decimal] = defaultdict(Decimal)
    for l in lineas:
        netos[l.alicuota_iva] += _q(l.cantidad * l.precio_unitario)
    neto = sum(netos.values(), Decimal("0"))
    iva = sum((_q(n * a) for a, n in netos.items()), Decimal("0"))
    return neto + iva + tributos


def _orden_documento(lineas: list[LineaFactura], enc: Encabezado | None) -> tuple:
    fecha = enc.fecha if enc and enc.fecha else date.max
    return (fecha, lineas[0].clave_comprobante, lineas[0].nro_documento)


def conciliar(e: Entradas, tol: Tolerancias) -> Conciliacion:
    res = Conciliacion(excepciones=list(e.rechazos))
    ocs: dict[tuple[str, int], LineaOC] = {oc.clave: oc for oc in e.ocs}

    recibido: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    filas_rec: dict[tuple[str, int], list[int]] = defaultdict(list)
    for r in e.recepciones:
        recibido[r.clave_oc] += r.cantidad
        filas_rec[r.clave_oc].append(r.fila)

    tributos: dict[str, Decimal] = defaultdict(Decimal)
    for t in e.tributos:
        tributos[t.nro_documento] += t.importe

    por_doc: dict[str, list[LineaFactura]] = defaultdict(list)
    for l in e.lineas:
        por_doc[l.nro_documento].append(l)
    archivo_lineas = e.archivos.get("lineas", "facturas_lineas.csv")
    docs_con_rechazos = {x.nro_documento for x in e.rechazos if x.nro_documento and x.archivo_origen == archivo_lineas}

    facturado: dict[tuple[str, int], Decimal] = defaultdict(Decimal)
    claves_vistas: dict[str, str] = {}
    lineas_vistas: dict[tuple, str] = {}  # (cuit, oc, linea_oc, cantidad, precio) -> clave

    orden = sorted(
        por_doc.items(),
        key=lambda par: _orden_documento(par[1], e.encabezados.get(par[1][0].clave_comprobante)),
    )
    for nro_doc, lineas in orden:
        lineas = sorted(lineas, key=lambda l: l.linea)
        clave = lineas[0].clave_comprobante
        enc = e.encabezados.get(clave)
        exc_doc: list[ExcepcionTV] = []
        resultados: list[ResultadoLinea] = []

        def exc(codigo: str, detalle: str | None = None, linea: LineaFactura | None = None, **extra) -> None:
            exc_doc.append(
                excepcion(
                    codigo,
                    detalle,
                    nro_documento=nro_doc,
                    linea=linea.linea if linea else None,
                    archivo_origen=extra.get("archivo", archivo_lineas),
                    fila_origen=extra.get("fila", linea.fila if linea else lineas[0].fila),
                )
            )

        # --- Controles de documento ---------------------------------------------
        if enc is None:
            exc("FACTURA_NO_VALIDADA", f"{clave}: no figura en la salida de la etapa A (¿falta el PDF?)")
        elif enc.estado != "ok":
            exc("FACTURA_NO_VALIDADA", f"{clave}: quedó 'revisar' en la etapa A ({enc.archivo})")

        cortar = False
        if enc is not None and enc.naturaleza == "nota_credito":
            exc("NC_NO_SOPORTADA", f"{clave} es una nota de crédito")
            cortar = True
        elif clave in claves_vistas:
            exc("FACTURA_DUPLICADA", f"{clave} ya se cargó en el documento {claves_vistas[clave]}")
            cortar = True
        else:
            claves_vistas[clave] = nro_doc
        moneda_doc = enc.moneda if enc and enc.moneda else None

        # --- Controles por línea ------------------------------------------------
        for l in lineas:
            r = ResultadoLinea(
                nro_documento=nro_doc, linea=l.linea, clave_comprobante=clave, nro_oc=l.nro_oc,
                linea_oc=l.linea_oc, cantidad=l.cantidad, precio_factura=l.precio_unitario, fila_factura=l.fila,
            )
            resultados.append(r)
            if cortar:
                continue
            oc = ocs.get(l.clave_oc)
            if oc is None:
                exc("OC_INEXISTENTE", f"{l.nro_oc} línea {l.linea_oc} no existe", l)
                continue
            r.precio_oc, r.pedido, r.fila_oc = oc.precio_unitario, oc.cantidad, oc.fila
            r.filas_recepciones = ",".join(str(f) for f in filas_rec[oc.clave])
            if l.cuit_emisor != oc.cuit_proveedor:
                exc("PROVEEDOR_DISTINTO", f"Emisor {l.cuit_emisor}, proveedor de la OC {oc.cuit_proveedor}", l)
                continue

            moneda = moneda_doc or oc.moneda  # sin encabezado fiscal se asume la moneda de la OC
            if moneda != oc.moneda:
                exc("MONEDA_DISTINTA", f"Factura en {moneda}, OC en {oc.moneda}: no se compara el precio", l)
            else:
                diferencia = l.precio_unitario - oc.precio_unitario
                r.diferencia_precio_pct = (diferencia / oc.precio_unitario * CIEN).quantize(CENTAVO, ROUND_HALF_UP)
                if diferencia > 0:
                    exceso = _q(diferencia * l.cantidad)
                    if r.diferencia_precio_pct > tol.precio_pct or exceso > tol.precio_monto:
                        exc(
                            "PRECIO_FUERA_TOLERANCIA",
                            f"{l.precio_unitario} vs OC {oc.precio_unitario} (+{r.diferencia_precio_pct} %, "
                            f"{exceso} {oc.moneda} en la línea; tolerancia {tol.precio_pct} % y {tol.precio_monto})",
                            l,
                        )
                elif diferencia < 0:
                    exc("PRECIO_MENOR_OC", f"{l.precio_unitario} vs OC {oc.precio_unitario} ({r.diferencia_precio_pct} %)", l)

            firma = (l.cuit_emisor, l.nro_oc, l.linea_oc, l.cantidad, l.precio_unitario)
            if firma in lineas_vistas and lineas_vistas[firma] != clave:
                exc("POSIBLE_DUPLICADO", f"Igual a una línea de {lineas_vistas[firma]}", l)
            lineas_vistas.setdefault(firma, clave)

            facturado[oc.clave] += l.cantidad
            r.facturado_acumulado, r.recibido_acumulado = facturado[oc.clave], recibido[oc.clave]
            if facturado[oc.clave] > recibido[oc.clave]:
                exc(
                    "RECEPCION_INSUFICIENTE",
                    f"Facturado acumulado {facturado[oc.clave]} > recibido {recibido[oc.clave]} {oc.unidad}",
                    l,
                )
            limite = oc.cantidad * (1 + tol.cantidad_pct / CIEN)
            if facturado[oc.clave] > limite or recibido[oc.clave] > limite:
                exc(
                    "CANTIDAD_EXCEDE_OC",
                    f"Pedido {oc.cantidad}, recibido {recibido[oc.clave]}, facturado acumulado {facturado[oc.clave]} "
                    f"{oc.unidad} (tolerancia {tol.cantidad_pct} %)",
                    l,
                )

        # --- Total del comprobante ----------------------------------------------
        otros = tributos.get(nro_doc, Decimal("0"))
        total_lineas = total_de_lineas(lineas, otros)
        if enc is not None and enc.importe is not None and not cortar and nro_doc not in docs_con_rechazos:
            if abs(total_lineas - enc.importe) > tol.total_monto:
                exc(
                    "TOTAL_NO_CONCILIA",
                    f"Líneas + IVA + tributos = {total_lineas}; total del QR = {enc.importe}",
                    archivo="facturas.csv (etapa A)",
                    fila=None,
                )

        # --- Estado -------------------------------------------------------------
        rechazos_doc = [x for x in e.rechazos if x.nro_documento == nro_doc]
        errores_doc = [x for x in exc_doc + rechazos_doc if x.severidad == "error"]
        por_linea: dict[int | None, list[str]] = defaultdict(list)
        for x in exc_doc:
            por_linea[x.linea].append(x.codigo)
        motivos_doc = sorted({x.codigo for x in exc_doc + rechazos_doc})
        for r in resultados:
            codigos = sorted(set(por_linea.get(r.linea, []) + por_linea.get(None, [])))
            r.motivos = ";".join(codigos)
            r.estado = "retener" if any(CATALOGO[c][0] == "error" for c in codigos) else "coincide"
        res.lineas.extend(resultados)
        res.excepciones.extend(exc_doc)
        res.documentos.append(
            ResultadoDocumento(
                nro_documento=nro_doc,
                clave_comprobante=clave,
                cuit_emisor=lineas[0].cuit_emisor,
                fecha=enc.fecha if enc else None,
                moneda=moneda_doc or "",
                total_qr=enc.importe if enc else None,
                total_lineas=total_lineas,
                otros_tributos=otros,
                lineas=len(lineas),
                estado="retenida" if errores_doc else "aprobable",
                motivos=";".join(motivos_doc),
                archivo_pdf=enc.archivo if enc else "",
            )
        )

    # Documentos cuyas líneas fueron todas rechazadas en la carga
    for nro_doc in sorted(docs_con_rechazos - set(por_doc)):
        res.documentos.append(
            ResultadoDocumento(
                nro_documento=nro_doc, clave_comprobante="", cuit_emisor="", fecha=None, moneda="",
                total_qr=None, total_lineas=None, otros_tributos=Decimal("0"), lineas=0,
                estado="retenida", motivos="DATOS_INCOMPLETOS",
            )
        )

    for oc in e.ocs:
        rec, fac = recibido[oc.clave], facturado[oc.clave]
        res.saldos.append(
            SaldoOC(
                nro_oc=oc.nro_oc, linea_oc=oc.linea_oc, cuit_proveedor=oc.cuit_proveedor, material=oc.material,
                moneda=oc.moneda, precio_unitario=oc.precio_unitario, pedido=oc.cantidad, recibido=rec,
                facturado=fac, pendiente_recibir=max(oc.cantidad - rec, Decimal("0")), pendiente_facturar=rec - fac,
            )
        )
    return res
