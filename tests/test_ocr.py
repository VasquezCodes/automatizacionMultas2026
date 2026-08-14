"""Lector de TIR por OCR de escena, contra el conjunto de referencia completo.

La prueba que importa es la ultima: sobre las 113 imagenes con valor verificado a
mano, el lector no puede devolver NINGUN valor equivocado. Una lectura ausente
manda el caso a revision manual y cuesta un minuto; una lectura equivocada puede
convertir un cruce en amarillo en una multa.
"""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from triage.overlay import ocr
from triage.overlay.lector import TIRIlegible

RAIZ = Path(__file__).parent.parent
IMAGENES = RAIZ / "img"
REFERENCIA = Path(__file__).parent / "datos" / "tir_referencia.json"

# Medido el 2026-08-14: 81 de 113 leidas, 81 correctas, 0 erroneas. El margen
# cubre variaciones de version del modelo; el cero de erroneas no tiene margen.
MINIMO_CORRECTAS = 75


def _lienzo():
    """Una imagen del tamano real, para que el umbral de posicion se calcule bien."""
    return np.zeros((1440, 2560, 3), np.uint8)


def test_descarta_la_caja_de_la_etiqueta(monkeypatch):
    """`TIR: 3` + `3.0seg.` no es `33.0`: el primer digito viene duplicado.

    El detector devuelve la etiqueta y el numero por separado, y la caja de la
    etiqueta se lleva puesto el primer digito. Concatenarlas produce un numero
    plausible y equivocado, que es el peor modo de falla posible.
    """
    monkeypatch.setattr(ocr, "_cajas_del_renglon", lambda img: [
        {"x": 8, "texto": "TIR: 3", "conf": 0.99},
        {"x": 109, "texto": "3.0seg.", "conf": 0.97},
    ])
    assert ocr.leer_tir(_lienzo()) == pytest.approx(3.0)


def test_recurre_al_recorte_por_dos_puntos(monkeypatch):
    """Si el detector fusiono etiqueta y numero, se corta por los dos puntos."""
    monkeypatch.setattr(ocr, "_cajas_del_renglon", lambda img: [
        {"x": 0, "texto": "TIt:57.6sec:", "conf": 0.6},
    ])
    assert ocr.leer_tir(_lienzo()) == pytest.approx(57.6)


def test_el_sufijo_seg_no_contamina_el_numero(monkeypatch):
    """La `g` de `seg` se lee como `9`; buscar el patron evita que se cuele."""
    monkeypatch.setattr(ocr, "_cajas_del_renglon", lambda img: [
        {"x": 110, "texto": "3.Sse9_", "conf": 0.5},
    ])
    assert ocr.leer_tir(_lienzo()) == pytest.approx(3.5)


def test_sin_texto_es_ilegible(monkeypatch):
    monkeypatch.setattr(ocr, "_cajas_del_renglon", lambda img: [])
    with pytest.raises(TIRIlegible):
        ocr.leer_tir(_lienzo())


def test_numero_incompleto_es_ilegible(monkeypatch):
    """Sin decima no hay lectura: `68` puede ser `6.8` o un `68.x` truncado."""
    monkeypatch.setattr(ocr, "_cajas_del_renglon", lambda img: [
        {"x": 112, "texto": "68 &sec", "conf": 0.4},
    ])
    with pytest.raises(TIRIlegible):
        ocr.leer_tir(_lienzo())


@pytest.mark.lento
def test_ninguna_lectura_equivocada_en_el_conjunto_de_referencia():
    if not REFERENCIA.exists():
        pytest.skip("falta el conjunto de referencia")
    esperados = json.loads(REFERENCIA.read_text(encoding="utf-8"))
    if not IMAGENES.exists():
        pytest.skip("faltan las imagenes de referencia")

    correctas, equivocadas = 0, []
    for nombre, esperado in sorted(esperados.items()):
        ruta = IMAGENES / nombre
        if not ruta.exists():
            continue
        try:
            leido = ocr.leer_tir(cv2.imread(str(ruta)))
        except TIRIlegible:
            continue
        if abs(leido - esperado) < 0.05:
            correctas += 1
        else:
            equivocadas.append(f"{nombre}: esperado {esperado}, leyo {leido}")

    assert equivocadas == [], "el lector devolvio valores equivocados:\n" + "\n".join(
        equivocadas
    )
    assert correctas >= MINIMO_CORRECTAS, (
        f"solo {correctas} lecturas correctas, se esperaban al menos "
        f"{MINIMO_CORRECTAS}"
    )
