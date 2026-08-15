"""La regla del cruce, en los tres puntos que la definen.

1. El semáforo tiene que estar en rojo — eso lo resuelve `evidencia.py`.
2. Tiene que aparecer algún vehículo.
3. Es candidato el que cruza la línea de ENTRADA de la senda y la de SALIDA.
"""

from triage.camaras import LineaDetencion
from triage.cruce import analizar_cruces
from triage.vehiculos import Deteccion, Traza

# El vehículo se aleja de la cámara, así que avanza hacia arriba: y decrece.
ENTRADA = LineaDetencion(x1=0, y1=800, x2=2560, y2=800)
SALIDA = LineaDetencion(x1=0, y1=650, x2=2560, y2=650)
TAMANO = (2560, 1440)


def traza_avanzando(posiciones: list[tuple[int, float, float]], track_id=1) -> Traza:
    """posiciones: (frame, y1, y2). `y2` es la base de la caja, o sea las ruedas."""
    return Traza(
        track_id=track_id,
        detecciones=[
            Deteccion(frame=f, track_id=track_id, x1=1000.0, y1=y1, x2=1300.0,
                      y2=y2, confianza=0.9)
            for f, y1, y2 in posiciones
        ],
    )


def test_atravesar_la_senda_entera_es_lo_que_cuenta():
    """Entra en el frame 2 y sale en el 4: ese es el cruce."""
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 700.0, 780.0),      # ruedas pasan la ENTRADA (800)
        (3, 600.0, 700.0),
        (4, 500.0, 600.0),      # ruedas pasan la SALIDA (650)
    ])
    infractores = analizar_cruces([t], ENTRADA, SALIDA, TAMANO)
    assert [(i.cruce.c_inicio, i.cruce.c_fin) for i in infractores] == [(2, 4)]


def test_el_que_se_detiene_sobre_la_senda_no_es_candidato():
    """Cruzó la entrada pero nunca la salida: no atravesó.

    Es lo que reemplaza a la vieja tolerancia en píxeles. Exigir las dos líneas
    distingue solo un cruce real de un roce, de uno que frena sobre la senda, y de
    un error de calibración — sin ningún umbral elegido a ojo.
    """
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 780.0, 790.0),      # entra a la senda
        (3, 775.0, 785.0),      # y ahí se queda
        (4, 774.0, 784.0),
    ])
    assert analizar_cruces([t], ENTRADA, SALIDA, TAMANO) == []


def test_el_que_no_llega_a_la_senda_no_es_candidato():
    """Un vehículo detenido antes, aunque su techo se proyecte más allá.

    Medido sobre un caso real: un auto parado antes de la senda tenía el borde
    superior de su caja 15 px pasada la línea mientras sus ruedas seguían a 400 px.
    Midiendo por las ruedas queda afuera, que es lo correcto: estaba detenido.
    """
    t = traza_avanzando([
        (0, 980.0, 1400.0),
        (1, 940.0, 1360.0),
        (2, 900.0, 1320.0),     # el borde superior ya pasó los 800; las ruedas no
    ])
    assert analizar_cruces([t], ENTRADA, SALIDA, TAMANO) == []


def test_se_devuelven_todos_los_que_cruzan_no_solo_el_primero():
    """Si dos vehículos cruzan en rojo, se multa a los dos."""
    primero = traza_avanzando([
        (0, 900.0, 1000.0), (1, 700.0, 780.0), (2, 500.0, 600.0),
    ], track_id=7)
    segundo = traza_avanzando([
        (0, 1100.0, 1300.0), (1, 1000.0, 1100.0), (2, 800.0, 790.0),
        (3, 600.0, 640.0),
    ], track_id=9)
    infractores = analizar_cruces([primero, segundo], ENTRADA, SALIDA, TAMANO)
    assert [i.traza.track_id for i in infractores] == [7, 9]
    assert [i.cruce.c_inicio for i in infractores] == [1, 2]


def test_visibilidad_distingue_completo_de_parcial():
    """`v_completo` es desde cuándo el vehículo entra ENTERO en el cuadro.

    Importa porque `foto1` prefiere el vehículo completo: un acta con el auto
    cortado por el borde es peor evidencia.
    """
    t = Traza(track_id=1, detecciones=[
        # Pegada al borde inferior: el vehículo está cortado.
        Deteccion(frame=0, track_id=1, x1=1000, y1=1000, x2=1300, y2=1439,
                  confianza=0.9),
        Deteccion(frame=1, track_id=1, x1=1000, y1=800, x2=1300, y2=1000,
                  confianza=0.9),
        Deteccion(frame=2, track_id=1, x1=1000, y1=600, x2=1300, y2=780,
                  confianza=0.9),
        Deteccion(frame=3, track_id=1, x1=1000, y1=400, x2=1300, y2=600,
                  confianza=0.9),
    ])
    visibilidad = analizar_cruces([t], ENTRADA, SALIDA, TAMANO)[0].visibilidad
    assert visibilidad.v_parcial == 0
    assert visibilidad.v_completo == 1


def test_sin_trazas_no_hay_infractores():
    assert analizar_cruces([], ENTRADA, SALIDA, TAMANO) == []


def test_lo_que_cruza_la_prolongacion_de_la_linea_no_cuenta():
    """Las lineas son TRAMOS, no rectas infinitas.

    Sin acotar al tramo marcado, un vehiculo que anda a cien metros avenida arriba
    cruza la prolongacion de la linea y queda marcado como infractor. Paso en una
    rafaga real con una camioneta lejana.
    """
    # Las lineas van de x=0 a x=2560 en el test, asi que se usan unas cortas.
    entrada = LineaDetencion(x1=900, y1=800, x2=1400, y2=800)
    salida = LineaDetencion(x1=900, y1=650, x2=1400, y2=650)
    lejos = Traza(track_id=1, detecciones=[
        Deteccion(frame=f, track_id=1, x1=100.0, y1=y - 100, x2=300.0, y2=y,
                  confianza=0.9)
        for f, y in ((0, 900.0), (1, 700.0), (2, 500.0))
    ])
    assert analizar_cruces([lejos], entrada, salida, TAMANO) == []

    # El mismo movimiento, pero dentro del tramo, si cuenta.
    enfrente = Traza(track_id=2, detecciones=[
        Deteccion(frame=f, track_id=2, x1=1050.0, y1=y - 100, x2=1250.0, y2=y,
                  confianza=0.9)
        for f, y in ((0, 900.0), (1, 700.0), (2, 500.0))
    ])
    assert len(analizar_cruces([enfrente], entrada, salida, TAMANO)) == 1
