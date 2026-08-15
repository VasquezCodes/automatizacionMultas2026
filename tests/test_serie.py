import numpy as np
import pytest

import triage.overlay.serie as serie
from triage.overlay.ocr import FechaIlegible, TIRIlegible
from triage.overlay.serie import RafagaIlegible, leer_rafaga, ordenar_temporalmente


class MarcaFalsa:
    def __init__(self, segundos):
        self.segundos = segundos

    def segundos_del_dia(self):
        return self.segundos


def montar(monkeypatch, tir: dict, fecha: dict):
    """Simula ambos lectores: None significa que ese frame es ilegible."""
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in set(tir) | set(fecha)}
    orden = {id(img): i for i, img in imagenes.items()}

    def falso_tir(img):
        v = tir.get(orden[id(img)])
        if v is None:
            raise TIRIlegible("simulado")
        return v

    def falsa_fecha(img):
        v = fecha.get(orden[id(img)])
        if v is None:
            raise FechaIlegible("simulado")
        return MarcaFalsa(v)

    monkeypatch.setattr(serie, "leer_tir", falso_tir)
    monkeypatch.setattr(serie, "leer_fecha", falsa_fecha)
    return imagenes


def test_recupera_el_tir_desde_el_timestamp(monkeypatch):
    """El frame 1 no se lee, pero su fecha sí: el TIR sale por resta."""
    imagenes = montar(monkeypatch,
                      tir={0: 2.0, 1: None, 2: 3.0},
                      fecha={0: 105.0, 1: 105.5, 2: 106.0})
    lecturas = leer_rafaga(imagenes)
    por_indice = {l.indice: l for l in lecturas}
    assert por_indice[1].tir == pytest.approx(2.5)
    assert por_indice[1].recuperado is True
    assert por_indice[0].recuperado is False


def test_la_union_cubre_mas_que_cualquiera_solo(monkeypatch):
    imagenes = montar(monkeypatch,
                      tir={0: 2.0, 1: None, 2: None},
                      fecha={0: 105.0, 1: 105.5, 2: None})
    lecturas = leer_rafaga(imagenes)
    assert [l.indice for l in lecturas] == [0, 1]


def test_sin_frames_con_ambas_lecturas_no_recupera(monkeypatch):
    """Sin al menos un frame completo no hay constante, así que no se inventa nada."""
    imagenes = montar(monkeypatch,
                      tir={0: 2.0, 1: None},
                      fecha={0: None, 1: 105.5})
    lecturas = leer_rafaga(imagenes)
    assert [l.indice for l in lecturas] == [0]


def test_constantes_discrepantes_bloquean_la_recuperacion(monkeypatch):
    """Si los frames completos no coinciden, alguna lectura está mal: no se recupera."""
    imagenes = montar(monkeypatch,
                      tir={0: 2.0, 1: 3.0, 2: None},
                      fecha={0: 105.0, 1: 107.0, 2: 108.0})
    lecturas = leer_rafaga(imagenes)
    assert [l.indice for l in lecturas] == [0, 1]


def test_rafaga_sin_ninguna_lectura_levanta(monkeypatch):
    imagenes = montar(monkeypatch, tir={0: None, 1: None}, fecha={0: None, 1: None})
    with pytest.raises(RafagaIlegible):
        leer_rafaga(imagenes)


def test_el_tir_recuperado_nunca_es_negativo(monkeypatch):
    """En amarillo el contador vale 0.0; la resta no debe dar valores negativos."""
    imagenes = montar(monkeypatch,
                      tir={0: 0.0, 1: 1.0, 2: None},
                      fecha={0: 100.0, 1: 101.0, 2: 99.0})
    lecturas = leer_rafaga(imagenes)
    assert {l.indice: l.tir for l in lecturas}[2] == 0.0


def test_ordena_por_tiempo_y_no_por_indice():
    """El nombre del archivo no marca el orden temporal: el timestamp sí."""
    from triage.overlay.serie import LecturaFrame

    lecturas = [
        LecturaFrame(indice=0, tir=5.5, instante=108.5, recuperado=False),
        LecturaFrame(indice=3, tir=2.0, instante=105.0, recuperado=False),
        LecturaFrame(indice=1, tir=2.5, instante=105.5, recuperado=False),
    ]
    assert [l.indice for l in ordenar_temporalmente(lecturas)] == [3, 1, 0]


def test_desempata_el_tramo_amarillo_por_timestamp():
    """Todos los frames en amarillo valen TIR 0.0: solo el timestamp los separa."""
    from triage.overlay.serie import LecturaFrame

    lecturas = [
        LecturaFrame(indice=2, tir=0.0, instante=102.0, recuperado=False),
        LecturaFrame(indice=5, tir=0.0, instante=100.0, recuperado=False),
        LecturaFrame(indice=9, tir=0.0, instante=101.0, recuperado=False),
    ]
    assert [l.indice for l in ordenar_temporalmente(lecturas)] == [5, 9, 2]


def test_un_frame_sin_fecha_se_ubica_por_su_tir():
    """Sin timestamp, el TIR alcanza para ubicarlo: tambien crece con el tiempo.

    Ordenar por timestamp primero mandaba estos frames al final del listado aunque
    su TIR los pusiera al principio.
    """
    from triage.overlay.serie import LecturaFrame

    lecturas = [
        LecturaFrame(indice=2, tir=65.5, instante=59.5, recuperado=False),
        LecturaFrame(indice=10, tir=63.5, instante=None, recuperado=False),
        LecturaFrame(indice=14, tir=64.0, instante=58.0, recuperado=False),
    ]
    assert [l.indice for l in ordenar_temporalmente(lecturas)] == [10, 14, 2]
