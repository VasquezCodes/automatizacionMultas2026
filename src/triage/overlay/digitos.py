"""Template matching de dígitos.

Fuente monoespaciada, tamaño fijo, alto contraste. Determinístico, que en
contexto legal vale más que un modelo probabilístico. Sin OCR genérico.
"""

from pathlib import Path

import cv2
import numpy as np

ALTO_NORMALIZADO = 32
CONFIANZA_MINIMA = 0.6


def cargar_plantillas(directorio: Path) -> dict[str, np.ndarray]:
    """Carga `0.png`..`9.png` y `punto.png` desde el directorio de plantillas."""
    plantillas: dict[str, np.ndarray] = {}
    for ruta in sorted(directorio.glob("*.png")):
        simbolo = "." if ruta.stem == "punto" else ruta.stem
        glifo = cv2.imread(str(ruta), cv2.IMREAD_GRAYSCALE)
        plantillas[simbolo] = _normalizar(glifo)
    return plantillas


def _normalizar(glifo: np.ndarray) -> np.ndarray:
    """Lleva el glifo a un lienzo cuadrado fijo conservando la proporción.

    El relleno importa: si se estirara cada glifo al ancho del otro antes de
    comparar, un `1` angosto y un `0` ancho terminarían con la misma silueta y
    el clasificador confundiría dígitos que a ojo no se parecen en nada.
    """
    alto, ancho = glifo.shape[:2]
    if alto == 0 or ancho == 0:
        return np.zeros((ALTO_NORMALIZADO, ALTO_NORMALIZADO), dtype=np.uint8)

    escala = ALTO_NORMALIZADO / alto
    nuevo_ancho = min(max(int(round(ancho * escala)), 1), ALTO_NORMALIZADO)
    escalado = cv2.resize(
        glifo, (nuevo_ancho, ALTO_NORMALIZADO), interpolation=cv2.INTER_AREA
    )

    lienzo = np.zeros((ALTO_NORMALIZADO, ALTO_NORMALIZADO), dtype=np.uint8)
    izq = (ALTO_NORMALIZADO - nuevo_ancho) // 2
    lienzo[:, izq : izq + nuevo_ancho] = escalado
    return lienzo


def segmentar_caracteres(binaria: np.ndarray) -> list[np.ndarray]:
    """Corta la franja en glifos usando las columnas sin tinta como separadores."""
    if binaria.size == 0:
        return []
    tinta_por_columna = (binaria == 255).sum(axis=0)
    glifos: list[np.ndarray] = []
    inicio: int | None = None
    for x, tinta in enumerate(tinta_por_columna):
        if tinta > 0 and inicio is None:
            inicio = x
        elif tinta == 0 and inicio is not None:
            glifos.append(binaria[:, inicio:x])
            inicio = None
    if inicio is not None:
        glifos.append(binaria[:, inicio:])
    return glifos


def clasificar(
    glifo: np.ndarray, plantillas: dict[str, np.ndarray]
) -> tuple[str, float]:
    """Devuelve el símbolo más parecido y su confianza."""
    candidato = _normalizar(glifo)
    mejor, mejor_score = "", 0.0
    for simbolo, plantilla in plantillas.items():
        score = float(cv2.matchTemplate(candidato, plantilla, cv2.TM_CCOEFF_NORMED).max())
        if score > mejor_score:
            mejor, mejor_score = simbolo, score
    return mejor, mejor_score
