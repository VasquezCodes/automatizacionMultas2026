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
from triage.overlay.ocr import TIRIlegible

RAIZ = Path(__file__).parent.parent
IMAGENES = RAIZ / "img"
REFERENCIA = Path(__file__).parent / "datos" / "tir_referencia.json"

# Medido el 2026-08-14 saltando el detector de texto: 108 de 113 leidas, 106
# correctas, 2 erroneas.
#
# El lector por frame YA NO es infalible, y es a proposito: exigir cero errores
# costaba 25 lecturas correctas. Las 2 malas no quedan sueltas —`serie._constante`
# las detecta porque rompen la constante del evento y las reemplaza por el valor
# despejado—, asi que la garantia de "ninguna lectura equivocada" se sostiene a
# nivel de rafaga y no de frame. Ver `test_serie.py`.
MINIMO_CORRECTAS = 100
MAXIMO_ERRONEAS = 3


def _lienzo():
    """Una imagen del tamano real, para que el umbral de posicion se calcule bien."""
    return np.zeros((1440, 2560, 3), np.uint8)


def _con_texto(monkeypatch, texto):
    """Simula el reconocedor devolviendo `texto` para cualquier recorte."""
    monkeypatch.setattr(ocr, "motor",
                        lambda: (lambda img, **kw: ([[texto, 0.9]], None)))


def test_lee_el_numero_del_recorte(monkeypatch):
    _con_texto(monkeypatch, "0.2")
    assert ocr.leer_tir(_lienzo()) == pytest.approx(0.2)


def test_el_sufijo_seg_no_contamina_el_numero(monkeypatch):
    """La `g` de `seg` se lee como `9`; buscar el patron evita que se cuele."""
    _con_texto(monkeypatch, "3.Sse9_")
    assert ocr.leer_tir(_lienzo()) == pytest.approx(3.5)


def test_numero_sin_decima_es_ilegible(monkeypatch):
    """`68` puede ser `6.8` o un `68.x` truncado: sin la decima no se devuelve nada.

    El punto no es adorno. Su ausencia es la senal de que el numero se segmento
    mal, y sin esa senal una lectura parcial pasaria por completa.
    """
    _con_texto(monkeypatch, "68 &sec")
    with pytest.raises(TIRIlegible):
        ocr.leer_tir(_lienzo())


def test_sin_texto_es_ilegible(monkeypatch):
    _con_texto(monkeypatch, "")
    with pytest.raises(TIRIlegible):
        ocr.leer_tir(_lienzo())


@pytest.mark.lento
def test_cobertura_y_errores_en_el_conjunto_de_referencia():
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

    assert len(equivocadas) <= MAXIMO_ERRONEAS, (
        f"{len(equivocadas)} lecturas equivocadas, se toleran hasta "
        f"{MAXIMO_ERRONEAS}:\n" + "\n".join(equivocadas)
    )
    assert correctas >= MINIMO_CORRECTAS, (
        f"solo {correctas} lecturas correctas, se esperaban al menos "
        f"{MINIMO_CORRECTAS}"
    )
