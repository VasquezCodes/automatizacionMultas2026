"""Localización del bloque de overlay superior izquierdo.

No se asume que el ROI caiga siempre en los mismos píxeles: distintas cámaras
pueden tener distinta resolución. Se busca el texto dentro de una banda del
cuadrante superior izquierdo y se devuelve su caja.
"""

from dataclasses import dataclass

import cv2
import numpy as np

# El overlay vive en el cuadrante superior izquierdo. Se acota la búsqueda para
# no confundirlo con texto quemado en otras zonas de la imagen.
FRACCION_ANCHO = 0.45
FRACCION_ALTO = 0.35
UMBRAL_BLANCO = 200


def binarizar(imagen: np.ndarray) -> np.ndarray:
    """Deja en blanco solo los píxeles del texto del overlay.

    El overlay es blanco puro con contorno negro. Un umbral fijo alto lo separa
    del resto de la escena sin depender de la exposición.
    """
    gris = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
    _, binaria = cv2.threshold(gris, UMBRAL_BLANCO, 255, cv2.THRESH_BINARY)
    return binaria


@dataclass(frozen=True)
class RegionTIR:
    x: int
    y: int
    ancho: int
    alto: int

    def recortar(self, imagen: np.ndarray) -> np.ndarray:
        return imagen[self.y : self.y + self.alto, self.x : self.x + self.ancho]


def localizar_region_tir(imagen: np.ndarray) -> RegionTIR | None:
    """Devuelve la caja de la última línea de texto del bloque superior izquierdo.

    El bloque tiene cuatro líneas (ROJO, AMARILLO, VERDE, TIR) y la del TIR es la
    de más abajo. Se agrupan las componentes conexas por fila y se toma la última.
    """
    alto, ancho = imagen.shape[:2]
    banda = imagen[: int(alto * FRACCION_ALTO), : int(ancho * FRACCION_ANCHO)]
    binaria = binarizar(banda)

    # Dilatar horizontalmente une los caracteres de una misma línea.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(ancho // 60, 5), 3))
    unida = cv2.dilate(binaria, kernel, iterations=2)

    contornos, _ = cv2.findContours(unida, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cajas = [cv2.boundingRect(c) for c in contornos]
    lineas = [(x, y, w, h) for (x, y, w, h) in cajas if w > h and w > ancho * 0.03]
    if not lineas:
        return None

    x, y, w, h = max(lineas, key=lambda caja: caja[1])
    return RegionTIR(x=x, y=y, ancho=w, alto=h)
