"""Arma un lote de facturas sintéticas con casos sembrados y su resultado esperado.

Todo depende de la semilla: la misma semilla produce los mismos PDFs, byte a byte.
Los nombres de archivo son neutros (factura_001.pdf): el caso sembrado solo figura
en esperado.csv, para que el lector no pueda "ver la respuesta".

CUITs: se generan con dígito verificador válido en los rangos 30-00xxxxxx-x y
20-00xxxxxx-x, que siguen el patrón de los ejemplos de la propia especificación
de ARCA (30000000007, 20000000001).
"""

from __future__ import annotations

import csv
import random
from dataclasses import dataclass, replace
from datetime import date, timedelta
from decimal import Decimal
from pathlib import Path

from faker import Faker

from .. import cuit as cuit_util
from ..qr import codificar
from .render import Comprobante, Item, Proveedor, rasterizar, render_pdf

RECEPTOR_CUIT = "30009999996"
RECEPTOR_NOMBRE = "EMPRESA DEMO COMPRADORA S.A."
FECHA_DESDE = date(2026, 1, 2)
FECHA_HASTA = date(2026, 11, 30)

SUFIJOS = ("S.A.", "S.R.L.", "S.A.S.", "Hnos. S.R.L.")
INSUMOS = (
    "Rodamiento rígido de bolas 6204",
    "Correa trapezoidal B-52",
    "Guante de nitrilo (caja x100)",
    "Tornillo hexagonal M8x30 (caja x50)",
    "Aceite hidráulico ISO 68 (bidón 20 l)",
    "Filtro de aire industrial",
    "Cinta de embalar 48 mm",
    "Pallet de madera 1,0 x 1,2 m",
    "Servicio de mantenimiento preventivo",
    "Flete corta distancia",
    "Electrodo 2,5 mm (kg)",
    "Disco de corte 115 mm",
    "Etiqueta térmica 100x150 (rollo)",
    "Caja de cartón corrugado 40x30x30",
)
TIPOS_NORMALES = (1, 1, 1, 1, 6, 6, 11, 11, 3, 8, 201)

# Casos sembrados: (nombre, metodo esperado, estado esperado, códigos esperados)
CASOS: dict[str, tuple[str, str, tuple[str, ...]]] = {
    "normal": ("qr", "ok", ()),
    "multipagina": ("qr", "ok", ()),
    "moneda_dol": ("qr", "ok", ()),
    "escaneo_con_qr": ("qr", "ok", ("SIN_TEXTO_PARA_CRUCE",)),
    "digital_sin_qr": ("texto", "ok", ("QR_NO_ENCONTRADO",)),
    "escaneo_sin_qr": ("ninguno", "revisar", ("QR_NO_ENCONTRADO", "SIN_DATOS")),
    "qr_base64_corrupto": ("texto", "revisar", ("QR_BASE64_INVALIDO",)),
    "qr_dominio_no_oficial": ("texto", "revisar", ("QR_URL_NO_OFICIAL",)),
    "qr_version_desconocida": ("texto", "revisar", ("QR_VERSION_DESCONOCIDA",)),
    "cuit_invalido": ("qr", "revisar", ("CUIT_EMISOR_INVALIDO",)),
    "importe_discrepante": ("qr", "revisar", ("QR_TEXTO_DISCREPANCIA",)),
    "duplicado_comprobante": ("qr", "revisar", ("DUPLICADO_COMPROBANTE",)),
    "duplicado_archivo": ("qr", "revisar", ("DUPLICADO_ARCHIVO",)),
}
# Orden de los especiales: los duplicados van al final para que el original
# quede antes en orden alfabético.
ESPECIALES = [c for c in CASOS if c != "normal"]

COLUMNAS_ESPERADO = [
    "archivo", "caso", "metodo", "estado", "codigos",
    "cuit_emisor", "tipo_cmp", "pto_vta", "nro_cmp", "fecha",
    "importe", "moneda", "ctz", "cod_aut",
]


@dataclass
class Generador:
    semilla: int

    def __post_init__(self) -> None:
        self.rnd = random.Random(self.semilla)
        self.fake = Faker("es_AR")
        self.fake.seed_instance(self.semilla)
        self._cuits_usados: set[str] = {RECEPTOR_CUIT}
        self._numeros_usados: set[tuple[str, int, int, int]] = set()
        self.proveedores = [self._proveedor(monotributo=i >= 6) for i in range(8)]

    # --- datos base -------------------------------------------------------
    def _cuit(self, prefijo: str) -> str:
        while True:
            base = f"{prefijo}00{self.rnd.randint(0, 999_999):06d}"
            completo = cuit_util.completar(base)
            if completo and completo not in self._cuits_usados:
                self._cuits_usados.add(completo)
                return completo

    def _proveedor(self, monotributo: bool) -> Proveedor:
        domicilio = f"{self.fake.street_address()}, {self.fake.city()}, {self.fake.province()}"
        if monotributo:
            return Proveedor(self.fake.name(), self._cuit("20"), domicilio, "Responsable Monotributo")
        nombre = f"{self.fake.last_name()} {self.rnd.choice(SUFIJOS)}"
        return Proveedor(nombre, self._cuit("30"), domicilio, "IVA Responsable Inscripto")

    def _fecha(self) -> date:
        dias = (FECHA_HASTA - FECHA_DESDE).days
        return FECHA_DESDE + timedelta(days=self.rnd.randint(0, dias))

    def _items(self, cantidad: int) -> list[Item]:
        items = []
        for _ in range(cantidad):
            precio = Decimal(self.rnd.randint(1_500, 450_000)) / 100
            unidades = Decimal(self.rnd.choice((1, 1, 2, 3, 5, 10, 12, 24)))
            items.append(Item(f"INS-{self.rnd.randint(100, 999)}", self.rnd.choice(INSUMOS), unidades, precio))
        return items

    def numero_libre(self, cuit: str, tipo: int) -> tuple[int, int]:
        """Punto de venta y número no usados para ese emisor y tipo."""
        while True:
            pto, nro = self.rnd.randint(1, 20), self.rnd.randint(1, 9_999)
            clave = (cuit, tipo, pto, nro)
            if clave not in self._numeros_usados:
                self._numeros_usados.add(clave)
                return pto, nro

    def cae(self) -> str:
        return f"7{self.rnd.randint(0, 10**13 - 1):013d}"

    def comprobante(self, tipo_cmp: int | None = None, n_items: int | None = None) -> Comprobante:
        tipo = tipo_cmp or self.rnd.choice(TIPOS_NORMALES)
        # Las facturas C las emiten monotributistas; A y B, responsables inscriptos.
        pool = self.proveedores[6:] if tipo in (11, 12, 13) else self.proveedores[:6]
        emisor = self.rnd.choice(pool)
        pto, nro = self.numero_libre(emisor.cuit, tipo)
        fecha = self._fecha()
        return Comprobante(
            emisor=emisor,
            receptor_cuit=RECEPTOR_CUIT,
            receptor_nombre=RECEPTOR_NOMBRE,
            tipo_cmp=tipo,
            pto_vta=pto,
            nro_cmp=nro,
            fecha=fecha,
            items=self._items(n_items or self.rnd.randint(1, 8)),
            cae=self.cae(),
            cae_vto=fecha + timedelta(days=10),
        )


def datos_qr(cmp: Comprobante, **cambios) -> dict:
    datos = {
        "ver": 1,
        "fecha": cmp.fecha.isoformat(),
        "cuit": int(cmp.emisor.cuit),
        "ptoVta": cmp.pto_vta,
        "tipoCmp": cmp.tipo_cmp,
        "nroCmp": cmp.nro_cmp,
        "importe": cmp.total,
        "moneda": cmp.moneda,
        "ctz": cmp.ctz,
        "tipoDocRec": 80,
        "nroDocRec": int(cmp.receptor_cuit),
        "tipoCodAut": "E",
        "codAut": int(cmp.cae),
    }
    datos.update(cambios)
    return datos


def _fila_esperada(archivo: str, caso: str, cmp: Comprobante | None, importe: Decimal | None = None) -> dict:
    metodo, estado, codigos = CASOS[caso]
    fila = {"archivo": archivo, "caso": caso, "metodo": metodo, "estado": estado, "codigos": ";".join(sorted(codigos))}
    if cmp is None or metodo == "ninguno":
        return {**fila, **{c: "" for c in COLUMNAS_ESPERADO if c not in fila}}
    return {
        **fila,
        "cuit_emisor": cmp.emisor.cuit,
        "tipo_cmp": cmp.tipo_cmp,
        "pto_vta": cmp.pto_vta,
        "nro_cmp": cmp.nro_cmp,
        "fecha": cmp.fecha.isoformat(),
        "importe": str(importe if importe is not None else cmp.total),
        "moneda": cmp.moneda,
        "ctz": str(cmp.ctz),
        "cod_aut": cmp.cae,
    }


def generar_lote(destino: Path, semilla: int, normales: int) -> list[dict]:
    """Escribe los PDFs y esperado.csv en `destino`. Devuelve las filas esperadas."""
    if normales < 2:
        raise ValueError("se necesitan al menos 2 facturas normales (base de los duplicados)")
    destino.mkdir(parents=True, exist_ok=True)
    gen = Generador(semilla)

    casos = ["normal"] * normales + ESPECIALES
    # Mezcla los casos que no son duplicados; los duplicados quedan al final.
    mezclables = [c for c in casos if not c.startswith("duplicado_")]
    gen.rnd.shuffle(mezclables)
    casos = mezclables + [c for c in casos if c.startswith("duplicado_")]

    filas: list[dict] = []
    pdfs: dict[str, bytes] = {}
    originales: dict[str, tuple[str, Comprobante]] = {}

    for n, caso in enumerate(casos, start=1):
        archivo = f"factura_{n:03d}.pdf"
        importe_esperado = None

        if caso == "duplicado_archivo":
            fuente, cmp = originales["normal"]
            pdf = pdfs[fuente]  # copia exacta: mismo SHA-256
        elif caso == "duplicado_comprobante":
            fuente, original = originales["normal_2"]
            cmp = replace(original, leyenda_extra="Reimpresión")  # mismo comprobante, otro archivo
            pdf = render_pdf(cmp, codificar(datos_qr(cmp)))
        else:
            if caso == "multipagina":
                cmp = gen.comprobante(tipo_cmp=1, n_items=30)
            elif caso == "moneda_dol":
                cmp = gen.comprobante(tipo_cmp=1)
                cmp.moneda, cmp.ctz = "DOL", Decimal(gen.rnd.randint(9_500_000, 14_500_000)) / 10_000
            else:
                cmp = gen.comprobante()

            qr_texto: str | None = codificar(datos_qr(cmp))
            if caso in ("digital_sin_qr", "escaneo_sin_qr"):
                qr_texto = None
            elif caso == "qr_base64_corrupto":
                qr_texto = "https://www.arca.gob.ar/fe/qr/?p=eyJ2ZXIiOjEs@@corrupto@@"
            elif caso == "qr_dominio_no_oficial":
                qr_texto = codificar(datos_qr(cmp), url="https://www.arca-gob-ar.example.com/fe/qr/")
            elif caso == "qr_version_desconocida":
                qr_texto = codificar(datos_qr(cmp, ver=2))
            elif caso == "cuit_invalido":
                base = cmp.emisor.cuit[:10]
                malo = f"{base}{(int(cmp.emisor.cuit[10]) + 1) % 10}"
                cmp.emisor = Proveedor(cmp.emisor.razon_social, malo, cmp.emisor.domicilio, cmp.emisor.condicion_iva)
                qr_texto = codificar(datos_qr(cmp))
            elif caso == "importe_discrepante":
                # El texto muestra un total distinto del que declara el QR.
                cmp.importe_texto = cmp.total + Decimal("1000.00")
                importe_esperado = cmp.total

            pdf = render_pdf(cmp, qr_texto)
            if caso.startswith("escaneo_"):
                pdf = rasterizar(pdf)
            if caso == "normal":
                clave = "normal" if "normal" not in originales else "normal_2"
                originales.setdefault(clave, (archivo, cmp))

        pdfs[archivo] = pdf
        (destino / archivo).write_bytes(pdf)
        filas.append(_fila_esperada(archivo, caso, cmp, importe_esperado))

    with (destino / "esperado.csv").open("w", newline="", encoding="utf-8") as f:
        escritor = csv.DictWriter(f, fieldnames=COLUMNAS_ESPERADO, lineterminator="\n")
        escritor.writeheader()
        escritor.writerows(filas)
    return filas
