"""Orquestación: de una lista de URLs a un veredicto.

Regla global: TODO error termina en REVISION. Nunca en un veredicto por defecto.
"""

import cv2
import httpx
import numpy as np
from pydantic import BaseModel

from triage.camaras import CamaraNoCalibrada, RepositorioCamaras, clave_camara
from triage.cruce import CruceMarginal, analizar_cruce
from triage.descarga import FrameNoDisponible, SASVencido, descargar_rafaga
from triage.dominio import Decision, EstadoSemaforo, Frame, Visibilidad
from triage.evidencia import seleccionar_evidencia
from triage.overlay.fecha import FechaIlegible, leer_fecha
from triage.overlay.lector import TIRIlegible, leer_tir

# Tolerancia de la guarda de coherencia, en segundos. El overlay tiene resolución
# de décimas, así que una diferencia mayor no es redondeo: es una lectura mala.
TOLERANCIA_COHERENCIA = 0.05
from triage.patente import leer_patente
from triage.rafaga import es_multicarril, parsear_rafaga
from triage.vehiculos import detectar_trazas


class Formulario(BaseModel):
    dominio: str | None = None
    camara: str | None = None
    foto1: int | None = None
    foto2: int | None = None
    fotoVideoDesde: int | None = None
    fotoVideoHasta: int | None = None


class Veredicto(BaseModel):
    decision: Decision
    motivo: str
    frame_cruce: int | None = None
    tir: float | None = None
    semaforo: EstadoSemaforo = EstadoSemaforo.ND
    coincide: bool | None = None
    patente: str | None = None
    patente_score: float = 0.0
    patente_valida: bool = False
    calidad_foto1: str | None = None
    formulario: Formulario = Formulario()


def _revision(motivo: str) -> Veredicto:
    return Veredicto(decision=Decision.REVISION, motivo=motivo)


def _incoherencia(
    frames: list[Frame],
    imagenes: dict[int, np.ndarray],
    plantillas: dict[str, np.ndarray],
) -> str | None:
    """Verifica que `timestamp - TIR` sea constante a lo largo de la ráfaga.

    Los dos valores miden el mismo reloj desde orígenes distintos, así que su
    diferencia es una constante del evento. Si varía, alguno de los dos lectores
    se equivocó y el caso no es confiable.

    Es una guarda, no un requisito: si la línea de fecha no se puede leer en al
    menos dos frames, no se concluye nada. Solo habla cuando tiene evidencia.
    """
    tir = {f.indice: f.tir for f in frames}
    diferencias: dict[int, float] = {}
    for indice, imagen in imagenes.items():
        try:
            marca = leer_fecha(imagen, plantillas)
        except FechaIlegible:
            continue
        diferencias[indice] = marca.segundos_del_dia() - tir[indice]

    if len(diferencias) < 2:
        return None

    spread = max(diferencias.values()) - min(diferencias.values())
    if spread <= TOLERANCIA_COHERENCIA:
        return None
    return (
        f"el desfasaje entre el timestamp y el TIR varía {spread:.1f}s a lo largo de "
        f"la ráfaga cuando debería ser constante: alguna lectura del overlay es incorrecta"
    )


def analizar_rafaga(
    urls: list[str],
    repo_camaras: RepositorioCamaras,
    plantillas: dict[str, np.ndarray],
    api_key: str,
) -> Veredicto:
    frames_url = parsear_rafaga(urls)
    if not frames_url:
        return _revision("la ráfaga no contiene frames reconocibles")

    if es_multicarril(frames_url):
        return _revision("la ráfaga mezcla frames de más de un carril")

    clave = clave_camara(frames_url[0].url)
    try:
        config = repo_camaras.obtener(clave)
    except CamaraNoCalibrada as e:
        return _revision(str(e))

    try:
        crudos = descargar_rafaga(frames_url)
    except SASVencido as e:
        return _revision(f"no se pudieron descargar los frames: {e}")
    except FrameNoDisponible as e:
        return _revision(f"no se pudieron descargar los frames: {e}")

    imagenes = {
        i: cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)
        for i, b in crudos.items()
    }
    if any(img is None for img in imagenes.values()):
        return _revision("algún frame no se pudo decodificar")

    try:
        frames = [
            Frame(indice=i, tir=leer_tir(imagenes[i], plantillas))
            for i in sorted(imagenes)
        ]
    except TIRIlegible as e:
        return _revision(f"TIR ilegible: {e}")

    problema = _incoherencia(frames, imagenes, plantillas)
    if problema is not None:
        return _revision(problema)

    alto, ancho = next(iter(imagenes.values())).shape[:2]
    try:
        resultado_cruce = analizar_cruce(
            trazas=detectar_trazas(imagenes),
            linea=config.linea,
            tolerancia_px=config.tolerancia_px,
            tamano=(ancho, alto),
        )
    except CruceMarginal as e:
        return _revision(str(e))

    cruce, visibilidad = resultado_cruce if resultado_cruce else (None, None)
    resultado = seleccionar_evidencia(
        frames=frames,
        cruce=cruce,
        visibilidad=visibilidad or Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=config.margen_acta,
        margen_video=config.margen_video,
    )

    veredicto = Veredicto(decision=resultado.decision, motivo=resultado.motivo)
    if resultado.decision is not Decision.INFRACCION or resultado.evidencia is None:
        return veredicto

    tir_por_indice = {f.indice: f.tir for f in frames}
    ev = resultado.evidencia

    with httpx.Client() as client:
        patente = leer_patente(crudos[ev.foto1], api_key=api_key, client=client)
    if not patente.formato_valido:
        veredicto = veredicto.model_copy(
            update={
                "decision": Decision.REVISION,
                "motivo": "no se reconoció una patente con formato argentino válido",
            }
        )

    return veredicto.model_copy(
        update={
            "frame_cruce": cruce.c_inicio,
            "tir": tir_por_indice[cruce.c_inicio],
            "patente": patente.texto,
            "patente_score": patente.score,
            "patente_valida": patente.formato_valido,
            "calidad_foto1": ev.calidad_foto1.value,
            "formulario": Formulario(
                dominio=patente.texto,
                camara=frames_url[0].camara,
                foto1=ev.foto1,
                foto2=ev.foto2,
                fotoVideoDesde=ev.video_desde,
                fotoVideoHasta=ev.video_hasta,
            ),
        }
    )
