"""Orquestación: carpeta de PDFs -> facturas + excepciones + tiempos.

Por archivo:
  1. QR fiscal (fuente principal). Si es válido, se cruza contra el texto impreso.
  2. Si no hay un QR utilizable: respaldo por texto.
  3. Si tampoco hay texto: carga manual (SIN_DATOS).
Por lote: duplicados por archivo (SHA-256), por comprobante y contra el histórico.

La salida es determinística: los archivos se recorren en orden alfabético y
nada depende del reloj salvo la fecha de proceso (parámetro) y los tiempos,
que se informan aparte.
"""

from __future__ import annotations

import hashlib
import logging
import time
from collections import Counter
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal
from pathlib import Path

from . import texto as texto_mod
from .formatos import leer_csv
from .modelos import DatosQR, Excepcion, Factura, nueva_excepcion
from .pdf import PDFIlegible, leer_documento
from .qr import ErrorQR, decodificar
from .tablas import LETRA, TIPOS_COMPROBANTE, naturaleza
from .validacion import clave_comprobante, cruzar_qr_texto, validar_forma, validar_reglas

log = logging.getLogger(__name__)
CENTAVO = Decimal("0.01")


@dataclass
class Resultado:
    facturas: list[Factura] = field(default_factory=list)
    excepciones: list[Excepcion] = field(default_factory=list)
    tiempos: dict[str, float] = field(default_factory=dict)  # archivo -> segundos

    def resumen(self) -> dict:
        """Métricas agregadas, sin datos de ningún comprobante (apto para el modo privado)."""
        segundos = sorted(self.tiempos.values())
        return {
            "archivos": len(self.facturas),
            "estado": dict(sorted(Counter(f.estado for f in self.facturas).items())),
            "metodo": dict(sorted(Counter(f.metodo for f in self.facturas).items())),
            "excepciones": dict(sorted(Counter(e.codigo for e in self.excepciones).items())),
            "segundos_mediana": percentil(segundos, 50),
            "segundos_p95": percentil(segundos, 95),
            "segundos_total": round(sum(segundos), 2),
        }


UMBRAL_HISTORICO = 0.8  # proporción de facturas ya cargadas a partir de la cual se avisa


def aviso_historico(resultado: Resultado) -> str | None:
    """Aviso si todas o casi todas las facturas salen DUPLICADO_HISTORICO.

    El caso típico es haber puesto en el histórico el facturas.csv del período en curso.
    La proporción se mide sobre las facturas sin otros errores: las que tienen otro problema
    nunca llegan al histórico (que guarda solo las que estaban ok).
    Solo cuenta (no muestra archivos ni CUITs): sirve también en el modo privado.
    """
    repetidas = {e.archivo for e in resultado.excepciones if e.codigo == "DUPLICADO_HISTORICO"}
    otros_errores = {
        e.archivo for e in resultado.excepciones if e.severidad == "error" and e.codigo != "DUPLICADO_HISTORICO"
    }
    con_clave = {f.archivo for f in resultado.facturas if f.clave_comprobante}
    base = (con_clave - otros_errores) | repetidas
    if len(base) < 2 or len(repetidas) / len(base) < UMBRAL_HISTORICO:
        return None
    return (
        f"[AVISO] {len(repetidas)} de {len(base)} facturas sin otros problemas "
        f"({100 * len(repetidas) / len(base):.0f} %) ya figuran en el histórico.\n"
        "        ¿Se incluyó en el histórico (opción --historico o carpeta 'historico') el facturas.csv\n"
        "        del período en curso? Ahí van solo períodos ya cerrados. Si fue un error, sacalo y volvé a procesar."
    )


def percentil(valores: list[float], p: int) -> float | None:
    """Percentil por el método del rango más cercano (sin interpolar)."""
    if not valores:
        return None
    k = max(0, -(-len(valores) * p // 100) - 1)  # ceil(n*p/100) - 1
    return round(valores[k], 3)


def _factura_desde(base: dict, d: DatosQR, metodo: str, pagina_qr: int | None) -> Factura:
    return Factura(
        **base,
        metodo=metodo,
        estado="ok",
        pagina_qr=pagina_qr,
        clave_comprobante=clave_comprobante(d),
        cuit_emisor=d.cuit,
        tipo_cmp=d.tipo_cmp,
        tipo_cmp_desc=TIPOS_COMPROBANTE.get(d.tipo_cmp),
        letra=LETRA.get(d.tipo_cmp),
        naturaleza=naturaleza(d.tipo_cmp),
        pto_vta=d.pto_vta,
        nro_cmp=d.nro_cmp,
        fecha=d.fecha,
        importe=d.importe,
        moneda=d.moneda,
        ctz=d.ctz,
        importe_ars=(d.importe * d.ctz).quantize(CENTAVO, ROUND_HALF_UP),
        tipo_doc_rec=d.tipo_doc_rec,
        nro_doc_rec=d.nro_doc_rec,
        tipo_cod_aut=d.tipo_cod_aut,
        cod_aut=d.cod_aut,
    )


def procesar_archivo(ruta: Path, nombre: str, fecha_proceso: date) -> tuple[Factura, list[Excepcion]]:
    """Procesa un PDF. `nombre` es la ruta relativa que identifica al archivo en las salidas."""
    datos = ruta.read_bytes()
    base = {"archivo": nombre, "sha256": hashlib.sha256(datos).hexdigest()}
    exc: list[Excepcion] = []

    try:
        doc = leer_documento(datos)
    except PDFIlegible as e:
        exc.append(nueva_excepcion(nombre, "ARCHIVO_ILEGIBLE", f"El PDF no se pudo abrir: {e}"))
        return Factura(**base, metodo="ninguno", estado="revisar"), exc

    datos_texto = texto_mod.extraer(doc.texto) if doc.tiene_texto else None

    # 1) QR fiscal
    qr_valido: DatosQR | None = None
    pagina_qr: int | None = None
    if not doc.qrs:
        exc.append(nueva_excepcion(nombre, "QR_NO_ENCONTRADO"))
    elif len(doc.qrs) > 1:
        paginas = ", ".join(str(q.pagina) for q in doc.qrs)
        exc.append(nueva_excepcion(nombre, "QR_MULTIPLES", f"{len(doc.qrs)} QR fiscales distintos (páginas {paginas})"))
    else:
        lectura = doc.qrs[0]
        pagina_qr = lectura.pagina
        try:
            crudo = decodificar(lectura.texto)
        except ErrorQR as e:
            exc.append(nueva_excepcion(nombre, e.codigo, e.detalle, pagina=lectura.pagina))
        else:
            qr_valido, errores_forma = validar_forma(crudo, nombre, "qr", pagina=lectura.pagina)
            exc.extend(errores_forma)

    if qr_valido is not None:
        exc.extend(validar_reglas(qr_valido, nombre, fecha_proceso, pagina=pagina_qr))
        if datos_texto is not None:
            exc.extend(cruzar_qr_texto(qr_valido, datos_texto.datos, nombre, pagina=pagina_qr))
        else:
            exc.append(nueva_excepcion(nombre, "SIN_TEXTO_PARA_CRUCE", pagina=pagina_qr))
        return _factura_desde(base, qr_valido, "qr", pagina_qr), exc

    # 2) Respaldo por texto
    if datos_texto is None:
        exc.append(nueva_excepcion(nombre, "SIN_DATOS"))
        return Factura(**base, metodo="ninguno", estado="revisar", pagina_qr=pagina_qr), exc
    if not datos_texto.completo:
        faltan = ", ".join(datos_texto.faltantes)
        exc.append(nueva_excepcion(nombre, "TEXTO_INCOMPLETO", f"Faltan o son ilegibles: {faltan}"))
        return Factura(**base, metodo="ninguno", estado="revisar", pagina_qr=pagina_qr), exc
    d_texto, errores_forma = validar_forma(datos_texto.datos, nombre, "texto")
    exc.extend(errores_forma)
    if d_texto is None:
        return Factura(**base, metodo="ninguno", estado="revisar", pagina_qr=pagina_qr), exc
    exc.extend(validar_reglas(d_texto, nombre, fecha_proceso))
    return _factura_desde(base, d_texto, "texto", pagina_qr), exc


def leer_historico(rutas: Path | list[Path]) -> set[str]:
    """Claves de comprobantes ya cargados: uno o varios facturas.csv previos (solo filas en estado ok)."""
    claves: set[str] = set()
    for ruta in [rutas] if isinstance(rutas, Path) else rutas:
        claves |= {
            fila["clave_comprobante"]
            for fila in leer_csv(ruta)[0]
            if fila.get("clave_comprobante") and fila.get("estado", "ok") == "ok"
        }
    return claves


def listar_pdfs(entrada: Path) -> list[tuple[Path, str]]:
    """(ruta, nombre relativo) de cada PDF, en orden alfabético estable."""
    rutas = [p for p in entrada.rglob("*") if p.is_file() and p.suffix.lower() == ".pdf"]
    pares = [(p, p.relative_to(entrada).as_posix()) for p in rutas]
    return sorted(pares, key=lambda par: par[1])


def procesar_carpeta(entrada: Path, fecha_proceso: date, historico: set[str] | None = None) -> Resultado:
    resultado = Resultado()
    historico = historico or set()
    vistos_sha: dict[str, str] = {}
    vistas_claves: dict[str, str] = {}

    for ruta, nombre in listar_pdfs(entrada):
        inicio = time.perf_counter()
        factura, exc = procesar_archivo(ruta, nombre, fecha_proceso)

        # Duplicados: el primero (en orden alfabético) queda como válido.
        if factura.sha256 in vistos_sha:
            exc.append(nueva_excepcion(nombre, "DUPLICADO_ARCHIVO", f"Idéntico a {vistos_sha[factura.sha256]}"))
        elif factura.clave_comprobante in vistas_claves:
            previo = vistas_claves[factura.clave_comprobante]
            exc.append(
                nueva_excepcion(nombre, "DUPLICADO_COMPROBANTE", f"{factura.clave_comprobante} ya está en {previo}")
            )
        elif factura.clave_comprobante in historico:
            exc.append(
                nueva_excepcion(nombre, "DUPLICADO_HISTORICO", f"{factura.clave_comprobante} ya figura en el histórico")
            )
        vistos_sha.setdefault(factura.sha256, nombre)
        if factura.clave_comprobante:
            vistas_claves.setdefault(factura.clave_comprobante, nombre)

        errores = sum(e.severidad == "error" for e in exc)
        factura = factura.model_copy(
            update={
                "errores": errores,
                "advertencias": len(exc) - errores,
                "estado": "revisar" if errores else "ok",
            }
        )
        resultado.facturas.append(factura)
        resultado.excepciones.extend(exc)
        resultado.tiempos[nombre] = time.perf_counter() - inicio
        log.info("%s | %s | %s | %s", nombre, factura.metodo, factura.estado, ",".join(e.codigo for e in exc) or "-")
    return resultado
