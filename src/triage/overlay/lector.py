"""API pública de lectura del overlay: imagen → TIR."""

import re

import numpy as np

from triage.overlay.digitos import (
    CONFIANZA_MINIMA,
    clasificar,
    segmentar_caracteres,
)
from triage.overlay.localizar import binarizar, localizar_region_tir

NUMERO = re.compile(r"\d+\.?\d*")


class TIRIlegible(Exception):
    """No se pudo leer el TIR de este frame. El caso va a REVISION."""


def leer_tir(imagen: np.ndarray, plantillas: dict[str, np.ndarray]) -> float:
    if not plantillas:
        raise TIRIlegible("no hay plantillas de dígitos cargadas")

    region = localizar_region_tir(imagen)
    if region is None:
        raise TIRIlegible("no se encontró el bloque de overlay")

    glifos = segmentar_caracteres(binarizar(region.recortar(imagen)))
    if not glifos:
        raise TIRIlegible("la región del TIR no contiene caracteres")

    simbolos: list[str] = []
    for glifo in glifos:
        simbolo, confianza = clasificar(glifo, plantillas)
        # Las letras de "TIR:" y "seg." no están en las plantillas y salen con
        # confianza baja: se descartan, y los dígitos quedan.
        simbolos.append(simbolo if confianza >= CONFIANZA_MINIMA else " ")

    m = NUMERO.search("".join(simbolos))
    if m is None:
        raise TIRIlegible(f"no se reconoció un número en '{''.join(simbolos)}'")
    return float(m.group())
