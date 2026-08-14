import numpy as np
import pytest

from triage.overlay.digitos import segmentar_caracteres
from triage.overlay.lector import TIRIlegible, leer_tir


def franja(anchos_y_huecos: list[tuple[int, bool]], alto=20) -> np.ndarray:
    """Construye una binaria con columnas de tinta y de fondo."""
    columnas = []
    for ancho, es_tinta in anchos_y_huecos:
        columnas.append(np.full((alto, ancho), 255 if es_tinta else 0, dtype=np.uint8))
    return np.hstack(columnas)


def test_segmenta_por_columnas_vacias():
    img = franja([(2, False), (6, True), (3, False), (6, True), (2, False)])
    assert len(segmentar_caracteres(img)) == 2


def test_no_segmenta_una_franja_vacia():
    img = franja([(20, False)])
    assert segmentar_caracteres(img) == []


def test_tir_ilegible_si_no_hay_plantillas():
    img = np.zeros((40, 200, 3), dtype=np.uint8)
    with pytest.raises(TIRIlegible):
        leer_tir(img, plantillas={})


@pytest.mark.fixtures_reales
def test_lee_el_tir_de_todos_los_frames_reales(frames_reales, manifest_rafaga, plantillas):
    """El manifest lo llenó un humano en la Task 1. Es la verdad de referencia."""
    esperados = [e["tir"] for e in manifest_rafaga["frames"]]
    for imagen, esperado in zip(frames_reales, esperados, strict=True):
        assert leer_tir(imagen, plantillas) == pytest.approx(esperado, abs=0.05)
