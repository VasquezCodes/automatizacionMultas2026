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


def test_las_dos_lineas_dan_entrada_y_salida_de_la_senda():
    """`linea` es donde entra a la senda y `linea_hasta` donde la despeja.

    Las dos se miden con las RUEDAS —el punto inferior de la caja—, que es la
    unica parte del vehiculo que esta sobre el asfalto, igual que las lineas.
    """
    from triage.cruce import analizar_cruces

    hasta = LineaDetencion(x1=0, y1=650, x2=2560, y2=650)
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1100.0),
        (2, 700.0, 900.0),
        (3, 600.0, 780.0),    # ruedas cruzan la DESDE (800)
        (4, 500.0, 700.0),
        (5, 400.0, 600.0),    # ruedas cruzan la HASTA (650)
    ])
    infractores, _ = analizar_cruces([t], LINEA, tolerancia_px=5, tamano=TAMANO,
                                     linea_hasta=hasta)
    assert [(i.cruce.c_inicio, i.cruce.c_fin) for i in infractores] == [(3, 5)]


def test_se_devuelven_todos_los_que_cruzan_no_solo_el_primero():
    """Si dos vehiculos cruzan en rojo, se multa a los dos."""
    from triage.cruce import analizar_cruces

    primero = traza_avanzando([(0, 900.0, 1000.0), (1, 700.0, 700.0)], track_id=1)
    segundo = traza_avanzando([(0, 1100.0, 1300.0), (1, 1000.0, 1200.0),
                               (2, 800.0, 900.0), (3, 600.0, 700.0)], track_id=2)
    infractores, _ = analizar_cruces([primero, segundo], LINEA, tolerancia_px=5,
                                     tamano=TAMANO)
    assert [i.traza.track_id for i in infractores] == [1, 2]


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
    """Si el frente queda pegado a la línea, la calibración no alcanza para decidir.

    El vehículo tiene que terminar de cruzar con las ruedas: sin eso no cuenta
    como cruce y no habría nada que declarar marginal.
    """
    t = traza_avanzando([
        (0, 900.0, 1100.0),
        (1, 802.0, 1000.0),
        (2, 798.0, 950.0),
        (3, 700.0, 900.0),
        (4, 600.0, 780.0),
    ])
    with pytest.raises(CruceMarginal):
        analizar_cruce([t], LINEA, tolerancia_px=50, tamano=TAMANO)


def test_ignora_al_que_no_cruza():
    """Un vehiculo quieto del lado de aca no es candidato, cruce quien cruce."""
    quieta = traza_avanzando([(0, 1000.0, 1200.0), (1, 1000.0, 1200.0)], track_id=2)
    cruzando = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 500.0, 700.0),    # las ruedas (y2) cruzan 800 aca
    ], track_id=1)
    cruce, _ = analizar_cruce([quieta, cruzando], LINEA, tolerancia_px=5, tamano=TAMANO)
    assert cruce.c_inicio == 2


def test_sin_trazas_devuelve_none():
    assert analizar_cruce([], LINEA, tolerancia_px=5, tamano=TAMANO) is None


def test_un_vehiculo_detenido_antes_de_la_linea_no_cuenta_como_cruce():
    """El borde superior de la caja es el TECHO, no el frente sobre el asfalto.

    Medido sobre un caso real: un auto detenido antes de la linea tenia el
    "frente" 15 px pasado mientras sus ruedas seguian a 400 px. Sin exigir que
    crucen las ruedas, ese auto contaba como que cruzo — y en una rafaga sin otro
    vehiculo por delante habria terminado en una multa a un auto detenido.
    """
    from triage.camaras import LineaDetencion
    from triage.cruce import analizar_cruce
    from triage.vehiculos import Deteccion, Traza

    linea = LineaDetencion(0, 900, 2000, 900)
    # Caja alta que se acerca a la linea sin que su base la pase nunca.
    detenido = Traza(track_id=1, detecciones=[
        Deteccion(frame=i, track_id=1, x1=600, y1=980 - i * 40,
                  x2=1400, y2=1400 - i * 40, confianza=0.9)
        for i in range(4)
    ])
    assert analizar_cruce(trazas=[detenido], linea=linea, tolerancia_px=0,
                          tamano=(2560, 1440)) is None
