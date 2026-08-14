"""Lectura de overlay de una ráfaga completa, sin detección de vehículos.

Es lo que consume el escalón 1: la tira de frames con su TIR, para que el
operador elija foto1 y foto2 a mano sin poder equivocarse de fase.
"""

import cv2
import numpy as np
from pydantic import BaseModel

from triage.descarga import FrameNoDisponible, SASVencido, descargar_rafaga
from triage.overlay.lector import TIRIlegible, leer_tir
from triage.rafaga import es_multicarril, parsear_rafaga


class FrameOverlay(BaseModel):
    indice: int
    tir: float
    en_rojo: bool
    apto_para_acta: bool


class LecturaRafaga(BaseModel):
    multicarril: bool = False
    primer_frame_rojo: int | None = None
    frames: list[FrameOverlay] = []
    error: str | None = None


def leer_overlay_rafaga(
    urls: list[str], plantillas: dict[str, np.ndarray]
) -> LecturaRafaga:
    frames_url = parsear_rafaga(urls)
    if not frames_url:
        return LecturaRafaga(error="la ráfaga no contiene frames reconocibles")

    if es_multicarril(frames_url):
        return LecturaRafaga(multicarril=True)

    if not plantillas:
        return LecturaRafaga(error="no hay plantillas de dígitos cargadas")

    try:
        crudos = descargar_rafaga(frames_url)
    except (SASVencido, FrameNoDisponible) as e:
        return LecturaRafaga(error=f"no se pudieron descargar los frames: {e}")

    lecturas: list[FrameOverlay] = []
    for indice in sorted(crudos):
        imagen = cv2.imdecode(np.frombuffer(crudos[indice], np.uint8), cv2.IMREAD_COLOR)
        if imagen is None:
            return LecturaRafaga(error=f"el frame {indice} no se pudo decodificar")
        try:
            tir = leer_tir(imagen, plantillas)
        except TIRIlegible as e:
            return LecturaRafaga(error=f"TIR ilegible en el frame {indice}: {e}")
        lecturas.append(
            FrameOverlay(indice=indice, tir=tir, en_rojo=tir > 0, apto_para_acta=tir > 0)
        )

    rojos = [f.indice for f in lecturas if f.en_rojo]
    return LecturaRafaga(
        primer_frame_rojo=min(rojos) if rojos else None,
        frames=lecturas,
    )
