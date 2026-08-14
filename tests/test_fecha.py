from pathlib import Path

import cv2
import numpy as np
import pytest

from triage.overlay.digitos import cargar_plantillas
from triage.overlay.fecha import FechaIlegible, Marca, leer_fecha

RAIZ = Path(__file__).parent.parent
IMAGENES = RAIZ / "img" / "fv"
PLANTILLAS = RAIZ / "plantillas"


def test_marca_calcula_segundos_del_dia():
    m = Marca(anio=2024, mes=11, dia=18, hora=19, minuto=44, segundo=8.5)
    assert m.segundos_del_dia() == 19 * 3600 + 44 * 60 + 8.5


def test_sin_plantillas_es_ilegible():
    with pytest.raises(FechaIlegible):
        leer_fecha(np.zeros((1440, 2560, 3), dtype=np.uint8), plantillas={})


def test_imagen_sin_overlay_es_ilegible():
    if not PLANTILLAS.exists() or not any(PLANTILLAS.glob("*.png")):
        pytest.skip("faltan las plantillas de dígitos")
    negra = np.zeros((1440, 2560, 3), dtype=np.uint8)
    with pytest.raises(FechaIlegible):
        leer_fecha(negra, cargar_plantillas(PLANTILLAS))


def test_lee_la_fecha_de_una_imagen_real():
    """Verificado a ojo: 2024/11/18 19h 44min 8.5s."""
    if not PLANTILLAS.exists() or not any(PLANTILLAS.glob("*.png")):
        pytest.skip("faltan las plantillas de dígitos")
    coincidencias = list(IMAGENES.glob("*000002-f00-*.jpg"))
    if not coincidencias:
        pytest.skip("falta la imagen de referencia")

    m = leer_fecha(cv2.imread(str(coincidencias[0])), cargar_plantillas(PLANTILLAS))
    assert (m.anio, m.mes, m.dia) == (2024, 11, 18)
    assert (m.hora, m.minuto) == (19, 44)
    assert m.segundo == pytest.approx(8.5, abs=0.001)
