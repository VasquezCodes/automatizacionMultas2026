import cv2
import numpy as np
import pytest

from triage.overlay.localizar import binarizar, localizar_region_tir


def imagen_con_texto(texto: str, tamano=(1440, 2560)) -> np.ndarray:
    """Imagen sintética con overlay blanco sobre fondo oscuro."""
    img = np.full((*tamano, 3), 40, dtype=np.uint8)
    cv2.putText(img, texto, (60, 120), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (255, 255, 255), 4)
    return img


def test_binarizar_separa_el_texto_del_fondo():
    img = imagen_con_texto("TIR: 0.8 seg.")
    b = binarizar(img)
    assert b.dtype == np.uint8
    assert set(np.unique(b)) <= {0, 255}
    # el texto es una minoría de los píxeles
    assert 0 < (b == 255).mean() < 0.2


def test_localiza_la_region_del_tir():
    img = imagen_con_texto("TIR: 0.8 seg.")
    region = localizar_region_tir(img)
    assert region is not None
    # cae en el cuadrante superior izquierdo
    assert region.x < img.shape[1] // 2
    assert region.y < img.shape[0] // 2
    assert region.ancho > 0 and region.alto > 0


def test_devuelve_none_si_no_hay_overlay():
    img = np.full((1440, 2560, 3), 40, dtype=np.uint8)
    assert localizar_region_tir(img) is None


@pytest.mark.fixtures_reales
def test_localiza_sobre_frames_reales(frames_reales):
    """Requiere las fixtures de la Task 1."""
    for imagen in frames_reales:
        assert localizar_region_tir(imagen) is not None
