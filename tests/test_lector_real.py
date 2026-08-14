"""Regresión del lector de TIR contra imágenes reales con valores conocidos.

Los valores esperados se verificaron a mano y de forma independiente: para el
evento 000002, la diferencia entre el timestamp del overlay inferior y el TIR da
3.0 segundos constante en los ocho frames, así que la tabla es consistente con
el reloj de la propia cámara, no solo con lo que se ve a ojo.
"""

from pathlib import Path

import cv2
import pytest

from triage.overlay.digitos import cargar_plantillas
from triage.overlay.lector import leer_tir

RAIZ = Path(__file__).parent.parent
IMAGENES = RAIZ / "img" / "fv"
PLANTILLAS = RAIZ / "plantillas"

ESPERADO = {
    "000009-f02": 65.5,
    "000009-f10": 63.5,
    "000009-f14": 64.0,
    "000009-f15": 65.0,
    "000009-f18": 64.5,
    "000002-f00": 5.5,
    "000002-f01": 2.5,
    "000002-f02": 3.5,
    "000002-f03": 2.0,
    "000002-f04": 3.0,
    "000002-f06": 4.0,
    "000002-f07": 6.5,
    "000002-f13": 4.5,
    "000006-f03": 0.0,
}


@pytest.fixture(scope="module")
def plantillas():
    if not PLANTILLAS.exists() or not any(PLANTILLAS.glob("*.png")):
        pytest.skip("faltan las plantillas de dígitos")
    return cargar_plantillas(PLANTILLAS)


@pytest.mark.parametrize("patron,esperado", sorted(ESPERADO.items()))
def test_lee_el_tir_de_imagenes_reales(patron, esperado, plantillas):
    coincidencias = list(IMAGENES.glob(f"*{patron}-*.jpg"))
    if not coincidencias:
        pytest.skip(f"falta la imagen {patron}")
    imagen = cv2.imread(str(coincidencias[0]))
    assert leer_tir(imagen, plantillas) == pytest.approx(esperado, abs=0.001)
