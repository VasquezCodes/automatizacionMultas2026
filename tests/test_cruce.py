import pytest

from triage.camaras import LineaDetencion
from triage.cruce import CruceMarginal, analizar_cruce
from triage.vehiculos import Deteccion, Traza

LINEA = LineaDetencion(x1=0, y1=800, x2=2560, y2=800)
TAMANO = (2560, 1440)


def traza_avanzando(posiciones: list[tuple[int, float, float]], track_id=1) -> Traza:
    """posiciones: (frame, y1, y2). El vehículo se aleja: y decrece."""
    return Traza(
        track_id=track_id,
        detecciones=[
            Deteccion(frame=f, track_id=track_id, x1=1000.0, y1=y1, x2=1300.0, y2=y2, confianza=0.9)
            for f, y1, y2 in posiciones
        ],
    )


def test_detecta_los_dos_umbrales_del_cruce():
    # y1 es el frente. Cruza 800 en el frame 2; la cola (y2) cruza en el 4.
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1100.0),
        (2, 700.0, 900.0),
        (3, 600.0, 820.0),
        (4, 500.0, 700.0),
        (5, 400.0, 600.0),
    ])
    cruce, _ = analizar_cruce([t], LINEA, tolerancia_px=5, tamano=TAMANO)
    assert cruce.c_inicio == 2
    assert cruce.c_fin == 4


def test_visibilidad_distingue_completo_de_parcial():
    # En el frame 0 la caja toca el borde inferior (y2 = 1440).
    t = traza_avanzando([
        (0, 1200.0, 1440.0),
        (1, 900.0, 1100.0),
        (2, 700.0, 900.0),
        (3, 500.0, 700.0),
    ])
    _, visibilidad = analizar_cruce([t], LINEA, tolerancia_px=5, tamano=TAMANO)
    assert visibilidad.v_parcial == 0
    assert visibilidad.v_completo == 1


def test_vehiculo_que_nunca_cruza_devuelve_none():
    t = traza_avanzando([(0, 1000.0, 1200.0), (1, 950.0, 1150.0)])
    assert analizar_cruce([t], LINEA, tolerancia_px=5, tamano=TAMANO) is None


def test_cruce_dentro_de_la_tolerancia_es_marginal():
    """Si el frente queda pegado a la línea, la calibración no alcanza para decidir."""
    t = traza_avanzando([
        (0, 900.0, 1100.0),
        (1, 802.0, 1000.0),
        (2, 798.0, 950.0),
        (3, 700.0, 900.0),
    ])
    with pytest.raises(CruceMarginal):
        analizar_cruce([t], LINEA, tolerancia_px=50, tamano=TAMANO)


def test_elige_la_traza_que_efectivamente_cruza():
    quieta = traza_avanzando([(0, 1000.0, 1200.0), (1, 1000.0, 1200.0)], track_id=2)
    cruzando = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 700.0, 900.0),
        (2, 500.0, 700.0),
    ], track_id=1)
    cruce, _ = analizar_cruce([quieta, cruzando], LINEA, tolerancia_px=5, tamano=TAMANO)
    assert cruce.c_inicio == 1


def test_sin_trazas_devuelve_none():
    assert analizar_cruce([], LINEA, tolerancia_px=5, tamano=TAMANO) is None
