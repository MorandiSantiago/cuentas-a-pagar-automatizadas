"""Escenario sintético de compras para el control de 3 vías.

Genera órdenes de compra, recepciones, la exportación de líneas de factura de un ERP
ficticio y **los PDF de cada factura con su QR** (con el render de la etapa A), para
poder correr la demo de punta a punta: PDF -> procesar -> conciliar.

El comprador es Responsable Inscripto: recibe Factura A de proveedores inscriptos y
Factura C de monotributistas. Todo depende de la semilla.
"""

from __future__ import annotations

import csv
from dataclasses import dataclass, field
from datetime import date, timedelta
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path
from typing import Callable

from ..qr import codificar
from ..sintetico.lote import RECEPTOR_CUIT, RECEPTOR_NOMBRE, Generador, datos_qr
from ..sintetico.render import Comprobante, Item, Proveedor, render_pdf
from .carga import ARCHIVOS

CENTAVO = Decimal("0.01")
FECHA_DESDE = date(2026, 1, 5)

# (código, descripción, unidad, precio base en ARS, alícuota de IVA)
MATERIALES = (
    ("MAT-1001", "Rodamiento rígido de bolas 6204", "UN", Decimal("6740"), Decimal("0.21")),
    ("MAT-1002", "Correa trapezoidal B-52", "UN", Decimal("15890"), Decimal("0.21")),
    ("MAT-1003", "Guante de nitrilo (caja x100)", "CJ", Decimal("9850"), Decimal("0.21")),
    ("MAT-1004", "Aceite hidráulico ISO 68 (bidón 20 l)", "UN", Decimal("72300"), Decimal("0.21")),
    ("MAT-1005", "Filtro de aire industrial", "UN", Decimal("28400"), Decimal("0.21")),
    ("MAT-1006", "Electrodo 2,5 mm", "KG", Decimal("6100"), Decimal("0.21")),
    ("MAT-1007", "Disco de corte 115 mm", "UN", Decimal("1690"), Decimal("0.21")),
    ("MAT-1008", "Caja de cartón corrugado 40x30x30", "UN", Decimal("2080"), Decimal("0.21")),
    ("MAT-1009", "Balanza de plataforma 300 kg", "UN", Decimal("385000"), Decimal("0.105")),
    ("MAT-1010", "Etiqueta térmica 100x150 (rollo)", "UN", Decimal("4900"), Decimal("0.21")),
)

COLUMNAS = {
    "oc": ["nro_oc", "linea_oc", "cuit_proveedor", "material", "descripcion", "unidad", "cantidad", "precio_unitario", "moneda", "fecha"],
    "recepciones": ["nro_recepcion", "fecha", "nro_oc", "linea_oc", "cantidad"],
    "lineas": ["nro_documento", "linea", "clave_comprobante", "nro_oc", "linea_oc", "material", "cantidad", "precio_unitario", "alicuota_iva"],
    "tributos": ["nro_documento", "concepto", "importe"],
    "esperado": ["nro_documento", "caso", "estado", "codigos"],
}


def _q(valor: Decimal) -> Decimal:
    return valor.quantize(CENTAVO, ROUND_HALF_UP)


@dataclass
class Escenario:
    semilla: int
    ocs: list[dict] = field(default_factory=list)
    recepciones: list[dict] = field(default_factory=list)
    lineas: list[dict] = field(default_factory=list)
    tributos: list[dict] = field(default_factory=list)
    esperado: list[dict] = field(default_factory=list)
    pdfs: list[bytes] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.gen = Generador(self.semilla)
        self.rnd = self.gen.rnd
        self.inscriptos = self.gen.proveedores[:6]
        self.monotributistas = self.gen.proveedores[6:]
        self._n = {"oc": 0, "rec": 0, "doc": 0}

    # --- piezas -------------------------------------------------------------
    def _siguiente(self, tipo: str) -> int:
        self._n[tipo] += 1
        return self._n[tipo]

    def _dias(self, desde: date, minimo: int, maximo: int) -> date:
        return desde + timedelta(days=self.rnd.randint(minimo, maximo))

    def oc(self, proveedor: Proveedor, pedidos: list[tuple[int, int]], moneda: str = "PES") -> list[dict]:
        """pedidos: (índice de material, cantidad). Devuelve las líneas de la OC."""
        nro = f"OC-{self._siguiente('oc'):05d}"
        fecha = self._dias(FECHA_DESDE, 0, 180)
        filas = []
        for i, (idx, cantidad) in enumerate(pedidos, start=1):
            codigo, desc, unidad, base, alicuota = MATERIALES[idx]
            precio = _q(base * Decimal(self.rnd.randint(95, 105)) / 100)
            if moneda == "DOL":
                precio = _q(precio / 1000)
            filas.append({
                "nro_oc": nro, "linea_oc": i, "cuit_proveedor": proveedor.cuit, "material": codigo,
                "descripcion": desc, "unidad": unidad, "cantidad": Decimal(cantidad), "precio_unitario": precio,
                "moneda": moneda, "fecha": fecha, "_alicuota": alicuota,
            })
        self.ocs.extend(filas)
        return filas

    def recibir(self, linea_oc: dict, cantidad: int | Decimal, despues_de: date) -> date:
        fecha = self._dias(despues_de, 2, 12)
        self.recepciones.append({
            "nro_recepcion": f"REC-{self._siguiente('rec'):05d}", "fecha": fecha, "nro_oc": linea_oc["nro_oc"],
            "linea_oc": linea_oc["linea_oc"], "cantidad": Decimal(cantidad),
        })
        return fecha

    def facturar(
        self,
        proveedor: Proveedor,
        renglones: list[tuple[dict, Decimal, Decimal]],
        fecha: date,
        *,
        tipo: int | None = None,
        moneda: str = "PES",
        ctz: Decimal = Decimal("1"),
        tributo: Decimal = Decimal("0"),
        con_pdf: bool = True,
        cargas: int = 1,
        ajustar_erp: Callable[[list[dict]], list[dict]] | None = None,
    ) -> list[str]:
        """renglones: (línea de OC, cantidad, precio neto). Devuelve los documentos del ERP."""
        es_c = proveedor in self.monotributistas
        tipo = tipo or (11 if es_c else 1)
        items = [
            Item(oc["material"], oc["descripcion"], Decimal(cant), precio, Decimal("0") if es_c else oc["_alicuota"])
            for oc, cant, precio in renglones
        ]
        pto, nro = self.gen.numero_libre(proveedor.cuit, tipo)
        ordenes = sorted({oc["nro_oc"] for oc, _, _ in renglones})
        cmp = Comprobante(
            emisor=proveedor, receptor_cuit=RECEPTOR_CUIT, receptor_nombre=RECEPTOR_NOMBRE, tipo_cmp=tipo,
            pto_vta=pto, nro_cmp=nro, fecha=fecha, items=items, cae=self.gen.cae(), cae_vto=fecha + timedelta(days=10),
            moneda=moneda, ctz=ctz, otros_tributos=tributo, leyenda_extra=f"Orden de Compra: {', '.join(ordenes)}",
        )
        if con_pdf:
            self.pdfs.append(render_pdf(cmp, codificar(datos_qr(cmp))))
        clave = f"{proveedor.cuit}-{tipo:03d}-{pto:05d}-{nro:08d}"
        filas = [
            {
                "linea": i, "clave_comprobante": clave, "nro_oc": oc["nro_oc"], "linea_oc": oc["linea_oc"],
                "material": oc["material"], "cantidad": Decimal(cant), "precio_unitario": precio,
                "alicuota_iva": item.alicuota,
            }
            for i, ((oc, cant, precio), item) in enumerate(zip(renglones, items), start=1)
        ]
        if ajustar_erp:
            filas = ajustar_erp(filas)
        documentos = []
        for _ in range(cargas):
            nro_doc = f"DOC-{self._siguiente('doc'):05d}"
            documentos.append(nro_doc)
            self.lineas.extend({"nro_documento": nro_doc, **f} for f in filas)
            if tributo:
                self.tributos.append({"nro_documento": nro_doc, "concepto": "Percepción IIBB", "importe": tributo})
        return documentos

    def espera(self, documentos: list[str], caso: str, estado: str, codigos: tuple[str, ...] = ()) -> None:
        for d in documentos:
            self.esperado.append({"nro_documento": d, "caso": caso, "estado": estado, "codigos": ";".join(sorted(codigos))})

    # --- utilidades de los casos -------------------------------------------
    def _material(self, precio_max: Decimal | None = None) -> int:
        opciones = [i for i, m in enumerate(MATERIALES) if precio_max is None or m[3] <= precio_max]
        return self.rnd.choice(opciones)

    def _oc_recibida(self, proveedor: Proveedor, items: int = 1, cantidad: int | None = None, moneda: str = "PES"):
        indices = self.rnd.sample(range(len(MATERIALES)), items)
        pedidos = [(i, cantidad or self.rnd.randint(5, 120)) for i in indices]
        filas = self.oc(proveedor, pedidos, moneda)
        ultima = filas[0]["fecha"]
        for f in filas:
            ultima = max(ultima, self.recibir(f, f["cantidad"], f["fecha"]))
        return filas, self._dias(ultima, 1, 5)

    @staticmethod
    def _completo(filas: list[dict]) -> list[tuple[dict, Decimal, Decimal]]:
        return [(f, f["cantidad"], f["precio_unitario"]) for f in filas]

    def _proveedor(self) -> Proveedor:
        return self.rnd.choice(self.inscriptos * 3 + self.monotributistas)

    # --- casos --------------------------------------------------------------
    def normal(self) -> None:
        prov = self._proveedor()
        filas, fecha = self._oc_recibida(prov, items=self.rnd.randint(1, 3))
        self.espera(self.facturar(prov, self._completo(filas), fecha), "normal", "aprobable")

    def entregas_parciales(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        (oc,) = self.oc(prov, [(self._material(), 100)])
        f1 = self.recibir(oc, 40, oc["fecha"])
        d1 = self.facturar(prov, [(oc, Decimal(40), oc["precio_unitario"])], self._dias(f1, 1, 3))
        f2 = self.recibir(oc, 35, f1)
        f3 = self.recibir(oc, 25, f2)
        d2 = self.facturar(prov, [(oc, Decimal(60), oc["precio_unitario"])], self._dias(f3, 1, 3))
        self.espera(d1 + d2, "entregas_parciales", "aprobable")

    def otros_tributos(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        filas, fecha = self._oc_recibida(prov, items=2)
        neto = sum((_q(f["cantidad"] * f["precio_unitario"]) for f in filas), Decimal("0"))
        docs = self.facturar(prov, self._completo(filas), fecha, tributo=_q(neto * Decimal("0.03")))
        self.espera(docs, "otros_tributos", "aprobable")

    def moneda_dol(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        filas, fecha = self._oc_recibida(prov, moneda="DOL")
        ctz = Decimal(self.rnd.randint(1_000_000, 1_200_000)) / 1000
        docs = self.facturar(prov, self._completo(filas), fecha, moneda="DOL", ctz=ctz)
        self.espera(docs, "moneda_dol", "aprobable")

    def precio_dentro_tolerancia(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        (oc,) = self.oc(prov, [(self._material(Decimal("20000")), 4)])
        fecha = self._dias(self.recibir(oc, 4, oc["fecha"]), 1, 5)
        precio = _q(oc["precio_unitario"] * Decimal("1.01"))  # +1 %, exceso < 1.000
        self.espera(self.facturar(prov, [(oc, oc["cantidad"], precio)], fecha), "precio_dentro_tolerancia", "aprobable")

    def precio_fuera_tolerancia(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        filas, fecha = self._oc_recibida(prov)
        oc = filas[0]
        precio = _q(oc["precio_unitario"] * Decimal("1.08"))
        docs = self.facturar(prov, [(oc, oc["cantidad"], precio)], fecha)
        self.espera(docs, "precio_fuera_tolerancia", "retenida", ("PRECIO_FUERA_TOLERANCIA",))

    def precio_menor(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        filas, fecha = self._oc_recibida(prov)
        oc = filas[0]
        precio = _q(oc["precio_unitario"] * Decimal("0.95"))
        self.espera(self.facturar(prov, [(oc, oc["cantidad"], precio)], fecha), "precio_menor", "aprobable", ("PRECIO_MENOR_OC",))

    def recepcion_insuficiente(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        (oc,) = self.oc(prov, [(self._material(), 100)])
        fecha = self._dias(self.recibir(oc, 60, oc["fecha"]), 1, 5)
        docs = self.facturar(prov, [(oc, Decimal(80), oc["precio_unitario"])], fecha)
        self.espera(docs, "recepcion_insuficiente", "retenida", ("RECEPCION_INSUFICIENTE",))

    def cantidad_excede_oc(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        (oc,) = self.oc(prov, [(self._material(), 100)])
        f = self.recibir(oc, 50, self.recibir(oc, 60, oc["fecha"]))
        docs = self.facturar(prov, [(oc, Decimal(110), oc["precio_unitario"])], self._dias(f, 1, 5))
        self.espera(docs, "cantidad_excede_oc", "retenida", ("CANTIDAD_EXCEDE_OC",))

    def oc_inexistente(self) -> None:
        prov = self._proveedor()
        filas, fecha = self._oc_recibida(prov)
        falsa = {**filas[0], "nro_oc": "OC-99999", "linea_oc": 1}
        docs = self.facturar(prov, [(falsa, falsa["cantidad"], falsa["precio_unitario"])], fecha)
        self.espera(docs, "oc_inexistente", "retenida", ("OC_INEXISTENTE",))

    def proveedor_distinto(self) -> None:
        duenio, otro = self.rnd.sample(self.inscriptos, 2)
        filas, fecha = self._oc_recibida(duenio)
        docs = self.facturar(otro, self._completo(filas), fecha)
        self.espera(docs, "proveedor_distinto", "retenida", ("PROVEEDOR_DISTINTO",))

    def moneda_distinta(self) -> None:
        # OC en dólares, factura en pesos: limitación documentada (no se convierte por cotización)
        prov = self.rnd.choice(self.inscriptos)
        filas, fecha = self._oc_recibida(prov, moneda="DOL")
        ctz = Decimal(self.rnd.randint(1_000_000, 1_200_000)) / 1000
        renglones = [(f, f["cantidad"], _q(f["precio_unitario"] * ctz)) for f in filas]
        self.espera(self.facturar(prov, renglones, fecha), "moneda_distinta", "retenida", ("MONEDA_DISTINTA",))

    def factura_duplicada(self) -> None:
        prov = self._proveedor()
        filas, fecha = self._oc_recibida(prov)
        original, copia = self.facturar(prov, self._completo(filas), fecha, cargas=2)
        self.espera([original], "factura_duplicada (original)", "aprobable")
        self.espera([copia], "factura_duplicada", "retenida", ("FACTURA_DUPLICADA",))

    def posible_duplicado(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        filas, fecha = self._oc_recibida(prov, cantidad=50)
        d1 = self.facturar(prov, self._completo(filas), fecha)
        d2 = self.facturar(prov, self._completo(filas), self._dias(fecha, 2, 6))  # otro número, mismo contenido
        self.espera(d1, "posible_duplicado (primera)", "aprobable")
        self.espera(d2, "posible_duplicado", "retenida", ("CANTIDAD_EXCEDE_OC", "POSIBLE_DUPLICADO", "RECEPCION_INSUFICIENTE"))

    def datos_incompletos(self) -> None:
        prov = self._proveedor()
        filas, fecha = self._oc_recibida(prov, items=2)

        def sin_precio(erp: list[dict]) -> list[dict]:
            return [erp[0], {**erp[1], "precio_unitario": ""}]

        docs = self.facturar(prov, self._completo(filas), fecha, ajustar_erp=sin_precio)
        self.espera(docs, "datos_incompletos", "retenida", ("DATOS_INCOMPLETOS",))

    def total_no_concilia(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        filas, fecha = self._oc_recibida(prov, items=3)
        docs = self.facturar(prov, self._completo(filas), fecha, ajustar_erp=lambda erp: erp[:2])  # falta una línea
        self.espera(docs, "total_no_concilia", "retenida", ("TOTAL_NO_CONCILIA",))

    def factura_no_validada(self) -> None:
        prov = self._proveedor()
        filas, fecha = self._oc_recibida(prov)
        docs = self.facturar(prov, self._completo(filas), fecha, con_pdf=False)  # cargada sin el comprobante
        self.espera(docs, "factura_no_validada", "retenida", ("FACTURA_NO_VALIDADA",))

    def nota_de_credito(self) -> None:
        prov = self.rnd.choice(self.inscriptos)
        filas, fecha = self._oc_recibida(prov, cantidad=20)
        oc = filas[0]
        d1 = self.facturar(prov, self._completo(filas), fecha)
        nc = self.facturar(prov, [(oc, Decimal(5), oc["precio_unitario"])], self._dias(fecha, 3, 10), tipo=3)
        self.espera(d1, "nota_de_credito (factura)", "aprobable")
        self.espera(nc, "nota_de_credito", "retenida", ("NC_NO_SOPORTADA",))

    ESPECIALES = (
        "entregas_parciales", "otros_tributos", "moneda_dol", "precio_dentro_tolerancia", "precio_fuera_tolerancia",
        "precio_menor", "recepcion_insuficiente", "cantidad_excede_oc", "oc_inexistente", "proveedor_distinto",
        "moneda_distinta", "factura_duplicada", "posible_duplicado", "datos_incompletos", "total_no_concilia",
        "factura_no_validada", "nota_de_credito",
    )


def _celda(valor: object) -> str:
    if isinstance(valor, Decimal):
        return format(valor, "f")
    if isinstance(valor, date):
        return valor.isoformat()
    return str(valor)


def _escribir(ruta: Path, columnas: list[str], filas: list[dict]) -> None:
    with ruta.open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, lineterminator="\n")
        w.writerow(columnas)
        for fila in filas:
            w.writerow([_celda(fila.get(c, "")) for c in columnas])


def generar_escenario(destino: Path, semilla: int, normales: int) -> Escenario:
    esc = Escenario(semilla)
    casos = ["normal"] * normales + list(Escenario.ESPECIALES)
    esc.rnd.shuffle(casos)
    for caso in casos:
        getattr(esc, caso)()

    (destino / "pdf").mkdir(parents=True, exist_ok=True)
    for n, pdf in enumerate(esc.pdfs, start=1):
        (destino / "pdf" / f"comprobante_{n:03d}.pdf").write_bytes(pdf)
    _escribir(destino / ARCHIVOS["oc"], COLUMNAS["oc"], esc.ocs)
    _escribir(destino / ARCHIVOS["recepciones"], COLUMNAS["recepciones"], esc.recepciones)
    _escribir(destino / ARCHIVOS["lineas"], COLUMNAS["lineas"], esc.lineas)
    _escribir(destino / ARCHIVOS["tributos"], COLUMNAS["tributos"], esc.tributos)
    _escribir(destino / "esperado.csv", COLUMNAS["esperado"], sorted(esc.esperado, key=lambda f: f["nro_documento"]))
    return esc
