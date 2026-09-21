"""La regla del cruce, en los tres puntos que la definen.

1. El semáforo tiene que estar en rojo — eso lo resuelve `evidencia.py`.
2. Tiene que aparecer algún vehículo.
3. Es candidato el que cruza la línea de ENTRADA de la senda y la de SALIDA.
"""

from triage.camaras import LineaDetencion
from triage.cruce import analizar_cruces, contar_mano_contraria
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
    infractores = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)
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
    assert analizar_cruces([t], ENTRADA, [SALIDA], TAMANO) == []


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
    assert analizar_cruces([t], ENTRADA, [SALIDA], TAMANO) == []


def test_se_devuelven_todos_los_que_cruzan_no_solo_el_primero():
    """Si dos vehículos cruzan en rojo, se multa a los dos."""
    primero = traza_avanzando([
        (0, 900.0, 1000.0), (1, 700.0, 780.0), (2, 500.0, 600.0),
    ], track_id=7)
    segundo = traza_avanzando([
        (0, 1100.0, 1300.0), (1, 1000.0, 1100.0), (2, 800.0, 790.0),
        (3, 600.0, 640.0),
    ], track_id=9)
    infractores = analizar_cruces([primero, segundo], ENTRADA, [SALIDA], TAMANO)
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
    visibilidad = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0].visibilidad
    assert visibilidad.v_parcial == 0
    assert visibilidad.v_completo == 1


def test_sin_trazas_no_hay_infractores():
    assert analizar_cruces([], ENTRADA, [SALIDA], TAMANO) == []


def test_el_que_pierde_la_traza_antes_de_salir_no_se_descarta_en_silencio():
    """Cruzo la entrada y el seguimiento se corto a mitad de rafaga.

    No es lo mismo que no haber cruzado. Medido sobre la rafaga 000005: una
    camioneta cruzo la linea de detencion con 29s de rojo, doblo, y el tracker la
    solto a 22 px de la salida —el detector la seguia viendo con 0.91 de
    confianza—. El caso salia NO_INFRACCION, que es un falso negativo silencioso
    en el balde de descarte, justo lo que el modo sombra tiene que dar en cero.

    Se devuelve marcado para que el veredicto lo mande a REVISION en vez de
    tragarselo.
    """
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 700.0, 780.0),      # ruedas pasan la ENTRADA (800)
        (3, 640.0, 700.0),      # se corta acá, sin llegar a la SALIDA (650)
    ])
    infractores = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO, ultimo_frame=9)

    assert len(infractores) == 1
    assert infractores[0].salida_confirmada is False
    assert infractores[0].cruce.c_inicio == 2
    assert infractores[0].cruce.c_fin == 3, "c_fin es hasta donde se lo vio"


def test_el_detenido_sobre_la_senda_sigue_sin_ser_candidato_aunque_haya_marca():
    """La traza llega hasta el final de la rafaga: no se perdio, no despejo.

    Es la diferencia que separa una falla de seguimiento de un vehiculo que
    efectivamente se quedo sobre la senda. Sin distinguirlas, cada auto detenido
    sobre la senda se iria a revision.
    """
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 780.0, 790.0),      # entra a la senda
        (3, 775.0, 785.0),      # y ahi se queda
        (4, 774.0, 784.0),
    ])
    assert analizar_cruces([t], ENTRADA, [SALIDA], TAMANO, ultimo_frame=4) == []


def test_el_que_dobla_sale_por_otro_tramo_de_la_polilinea():
    """La salida de la bocacalle es una polilinea, no un solo tramo.

    Con un unico borde lejano, el que cruza la senda en rojo y dobla nunca lo
    atraviesa y queda como si no hubiera cruzado. Paso en la rafaga 000005 de
    Florencio Varela: una camioneta cruzo con 29s de rojo, doblo a la derecha y
    la ráfaga entera dio "ningun vehiculo atraveso la senda".

    Aca la polilinea baja por el cordon derecho, y el que dobla la cruza.
    """
    lejano = LineaDetencion(x1=0, y1=650, x2=1400, y2=650)
    cordon = LineaDetencion(x1=1400, y1=650, x2=1600, y2=1100)
    dobla = Traza(track_id=1, detecciones=[
        Deteccion(frame=f, track_id=1, x1=cx - 150, y1=y - 200, x2=cx + 150, y2=y,
                  confianza=0.9)
        for f, cx, y in ((0, 1150.0, 1200.0), (1, 1150.0, 1000.0),
                         (2, 1200.0, 850.0), (3, 1300.0, 780.0),
                         (4, 1500.0, 760.0))
    ])
    infractores = analizar_cruces([dobla], ENTRADA, [lejano, cordon], TAMANO)
    assert [(i.cruce.c_inicio, i.cruce.c_fin) for i in infractores] == [(3, 4)]

    # Sin el tramo del cordon el vehiculo no cruza ninguna salida. Antes eso lo
    # descartaba en silencio -el caso que se escapaba-. Ahora, como seguia
    # andando cuando se acabo la rafaga, se devuelve marcado para que lo mire una
    # persona: la calibracion esta incompleta y el caso tiene que verse.
    sin_cordon = analizar_cruces([dobla], ENTRADA, [lejano], TAMANO)
    assert len(sin_cordon) == 1
    assert sin_cordon[0].salida_confirmada is False


def test_la_salida_cuenta_desde_que_entro_a_la_senda():
    """Cruzar un tramo de salida ANTES de entrar no despeja nada.

    El tramo que baja por el cordon llega mas abajo que la senda, asi que un
    vehiculo que se corre de carril al acercarse lo cruza sin haber entrado
    todavia. Si esa cruzada contara, el cruce quedaria con la salida antes que la
    entrada y el caso se descartaria entero: una infraccion real perdida.
    """
    lejano = LineaDetencion(x1=0, y1=650, x2=1400, y2=650)
    cordon = LineaDetencion(x1=1400, y1=650, x2=1600, y2=1100)
    se_corre = Traza(track_id=1, detecciones=[
        Deteccion(frame=f, track_id=1, x1=cx - 150, y1=y - 200, x2=cx + 150, y2=y,
                  confianza=0.9)
        for f, cx, y in ((0, 1650.0, 1200.0), (1, 1500.0, 1000.0),
                         (2, 1200.0, 850.0), (3, 1150.0, 700.0),
                         (4, 1150.0, 600.0))
    ])
    infractores = analizar_cruces([se_corre], ENTRADA, [lejano, cordon], TAMANO)
    assert [(i.cruce.c_inicio, i.cruce.c_fin) for i in infractores] == [(3, 4)]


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
    assert analizar_cruces([lejos], entrada, [salida], TAMANO) == []

    # El mismo movimiento, pero dentro del tramo, si cuenta.
    enfrente = Traza(track_id=2, detecciones=[
        Deteccion(frame=f, track_id=2, x1=1050.0, y1=y - 100, x2=1250.0, y2=y,
                  confianza=0.9)
        for f, y in ((0, 900.0), (1, 700.0), (2, 500.0))
    ])
    assert len(analizar_cruces([enfrente], entrada, [salida], TAMANO)) == 1


def test_un_tramo_de_salida_rozado_antes_de_entrar_sigue_contando_al_salir():
    """El bug: un tramo cruzado antes de entrar quedaba quemado para siempre.

    La polilinea de salida encadena tramos, y el que baja por el cordon llega mas
    abajo que la senda. Un vehiculo que se corre de carril mientras se acerca lo
    cruza SIN haber entrado todavia.

    Se buscaba la PRIMERA cruzada de cada tramo y despues se descartaban las
    anteriores a la entrada. Con eso, la unica cruzada calculada para ese tramo era
    la temprana, se tiraba, y el tramo dejaba de aportar aunque el vehiculo lo
    cruzara de verdad al despejar la bocacalle. El caso terminaba en REVISION
    diciendo "sin llegar a verlo despejar" sobre un vehiculo que si despejo.

    Ahora la busqueda arranca en el frame de entrada, asi que ve la cruzada real.
    """
    # Tramo corto y bajo: el centro inferior del vehiculo cae dentro de sus
    # extremos en x, asi que lo cruza cada vez que su base pasa y=900.
    # La polilinea lleva TAMBIEN el borde lejano, como en toda camara real: se
    # comprobo sobre las 95 calibradas que la salida cae entera del lado de alla
    # de la entrada. Sin ese tramo la geometria diria que se sale aguas ARRIBA de
    # la senda, que es justo lo que el filtro de mano contraria toma por
    # circulacion invertida.
    cordon = LineaDetencion(x1=900, y1=900, x2=1400, y2=900)
    t = traza_avanzando([
        (0, 700.0, 880.0),      # arranca ARRIBA del tramo del cordon
        (1, 800.0, 950.0),      # lo cruza ANTES de entrar: la cruzada temprana
        (2, 700.0, 860.0),      # vuelve arriba
        (3, 620.0, 790.0),      # ruedas pasan la ENTRADA (800): entra aca
        (4, 600.0, 770.0),
        (5, 760.0, 930.0),      # vuelve a cruzar el cordon, ya despejando
    ])
    infractores = analizar_cruces([t], ENTRADA, [SALIDA, cordon], TAMANO, ultimo_frame=9)
    assert len(infractores) == 1
    assert infractores[0].salida_confirmada is True, (
        "cruzo el tramo de salida en el frame 5, despues de entrar en el 3"
    )
    assert infractores[0].cruce.c_fin == 5


# --- c_previo: lo que acota el cruce por abajo ------------------------------
#
# `c_inicio` dice cuando se lo vio del OTRO lado, no cuando cruzo: entre un frame
# y el siguiente pasan decimas. `c_previo` es el ultimo en que se lo vio TODAVIA
# DETRAS, y los dos juntos acotan el instante del cruce. Sin el, un vehiculo visto
# en amarillo detras de la linea y en rojo del otro lado salia con acta.


def test_c_previo_es_el_ultimo_frame_detras_de_la_linea():
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),     # todavia detras (ruedas en 1000 > 800)
        (2, 700.0, 780.0),      # ya cruzo la ENTRADA
        (3, 600.0, 700.0),
        (4, 500.0, 600.0),      # sale
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.cruce.c_inicio == 2
    assert i.cruce.c_previo == 1, "el ultimo frame en que estaba de este lado"


def test_c_previo_salta_los_frames_que_el_seguimiento_perdio():
    """Si el detector no lo vio en el frame 1, la cota es el 0.

    La cota se ensancha y la regla se vuelve MAS estricta, que es la direccion
    correcta: con menos evidencia se puede afirmar menos.
    """
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (2, 700.0, 780.0),      # aparece ya cruzando; el frame 1 no se vio
        (4, 500.0, 600.0),
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.cruce.c_inicio == 2
    assert i.cruce.c_previo == 0


def test_un_vehiculo_que_aparece_ya_pasado_no_es_candidato():
    """La referencia sale de la PRIMERA deteccion: si ya venia pasado, no cruzo.

    Es distinto de `c_previo is None`: aca directamente no hay infractor.
    """
    t = traza_avanzando([
        (0, 700.0, 780.0),      # primera deteccion YA del otro lado de ENTRADA
        (1, 600.0, 700.0),
        (2, 500.0, 600.0),
    ])
    assert analizar_cruces([t], ENTRADA, [SALIDA], TAMANO) == []


def test_c_previo_es_None_cuando_cruza_en_su_primera_deteccion():
    """Aparece justo sobre la linea: no hay ningun frame que acote por abajo."""
    t = traza_avanzando([
        (0, 720.0, 800.0),      # ruedas EXACTAMENTE sobre la linea
        (1, 600.0, 700.0),
        (2, 500.0, 600.0),
    ])
    infractores = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)
    assert len(infractores) == 1
    assert infractores[0].cruce.c_inicio == 0
    assert infractores[0].cruce.c_previo is None



# --- parado sobre la senda vs. se acabo la rafaga ---------------------------
#
# Las dos cosas terminan igual -cruzo la entrada y nunca la salida- y no son lo
# mismo. Descartar al que seguia andando tira una infraccion real al balde sin que
# nadie se entere, que es el error mas caro de este sistema. Medido el 20/08 sobre
# 205 analisis: 45 casos -el 22%- salian como "el vehiculo no cruza la linea".


def test_el_que_seguia_andando_al_acabarse_la_rafaga_no_se_descarta():
    """Cruzo la entrada, iba en marcha, y la rafaga se corto antes de la salida.

    Pasa cuando la linea de salida quedo marcada lejos: en `pocito/813/B` hay 516
    px entre la linea de detencion y la salida.
    """
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 700.0, 780.0),      # cruza la ENTRADA (800)
        (3, 620.0, 700.0),      # sigue subiendo, sin llegar a la SALIDA (650)
    ])
    infractores = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO, ultimo_frame=3)
    assert len(infractores) == 1
    assert infractores[0].salida_confirmada is False, "va a revision, no a la nada"
    assert infractores[0].cruce.c_inicio == 2


def test_el_parado_sobre_la_senda_se_sigue_descartando():
    """La distincion es el MOVIMIENTO, no el frame en que termina la traza."""
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 780.0, 790.0),      # entra a la senda
        (3, 779.0, 789.0),      # y ahi se queda: 1.4 px entre frames
    ])
    assert analizar_cruces([t], ENTRADA, [SALIDA], TAMANO, ultimo_frame=3) == []


def test_el_umbral_de_movimiento_es_chico_a_proposito():
    """Equivocarse hacia "andaba" cuesta una revision; hacia "parado", una multa.

    Un vehiculo lejos de la camara se mueve poco en pixeles, asi que el umbral
    tiene que quedar apenas por encima del temblor de la caja del detector.
    """
    from triage.cruce import PIXELES_PARA_ESTAR_EN_MARCHA
    assert 3 <= PIXELES_PARA_ESTAR_EN_MARCHA <= 10


def test_el_que_viene_de_mano_contraria_no_es_candidato():
    """Un vehículo que circula de frente cruza la senda al revés y no se multa.

    Pasaba los dos filtros por dos motivos que se suman. `_cruzo` compara contra
    el lado donde arrancó la traza, así que un cambio de lado cuenta igual venga
    del derecho o de frente. Y la referencia de la SALIDA sale de la primera
    detección de la traza: el que viene de frente ya nació del otro lado de la
    salida, así que en el mismo frame en que entra ya figura como que salió.

    Medido en la ráfaga `iguazu/3/408/B` del 22/08: tres actas, y dos eran de
    mano contraria —una camioneta de policía y un Gol, las dos leídas de la chapa
    DELANTERA—. La firma es `c_inicio == c_fin`.
    """
    t = traza_avanzando([
        (0, 400.0, 500.0),      # arranca pasada la SALIDA (650): viene de frente
        (1, 500.0, 620.0),
        (2, 620.0, 780.0),
        (3, 750.0, 900.0),      # ruedas pasan la ENTRADA (800), pero hacia abajo
        (4, 900.0, 1100.0),
    ])
    assert analizar_cruces([t], ENTRADA, [SALIDA], TAMANO) == []


def test_se_cuenta_cuantos_se_descartaron_por_mano_contraria():
    """El contador es la alarma de cámara mal calibrada.

    Si la polilínea de salida quedara marcada del lado equivocado, el filtro
    rechazaría a TODOS los que circulan bien y las infracciones desaparecerían en
    el balde de descarte sin que nadie se entere —el error más caro de este
    sistema—. Con el número anotado por ráfaga, una cámara así se delata sola.
    """
    bien = traza_avanzando([
        (0, 900.0, 1000.0), (1, 700.0, 780.0), (2, 500.0, 600.0),
    ], track_id=7)
    contra = traza_avanzando([
        (0, 400.0, 500.0), (1, 620.0, 780.0), (2, 900.0, 1100.0),
    ], track_id=9)

    assert contar_mano_contraria([bien, contra], ENTRADA, [SALIDA]) == 1
    assert contar_mano_contraria([bien], ENTRADA, [SALIDA]) == 0


def test_sin_salida_marcada_no_se_cuenta_a_nadie_de_mano_contraria():
    """Sin polilínea no hay sentido que deducir, así que el filtro no opina.

    `_analizar` cae en `salidas=[config.linea]` cuando la cámara no tiene salida
    calibrada. Ahí la salida coincide con la entrada, el lado da 0, y contar
    a alguien de mano contraria sería inventar.
    """
    contra = traza_avanzando([
        (0, 400.0, 500.0), (1, 620.0, 780.0), (2, 900.0, 1100.0),
    ])
    assert contar_mano_contraria([contra], ENTRADA, [ENTRADA]) == 0


# --- c_mitad: hasta donde puede ir la primera foto del acta -------------------
#
# `c_previo` garantiza que las ruedas todavia no pasaron la linea, pero en vista
# trasera el frente puede estar ya sobre la senda. El cliente acepta como mucho
# medio vehiculo adelantado. La caja incluye la altura del vehiculo, que en vista
# trasera cae entera hacia adelante; el largo sobre el asfalto se estima en 0,6
# de la caja (ver `LARGO_SOBRE_LA_CAJA`), asi que "medio vehiculo atras" son las
# ruedas a 0,3 de la altura de la caja de la linea.


def test_c_mitad_es_el_previo_cuando_las_ruedas_quedan_lejos_de_la_linea():
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 700.0, 900.0),      # caja de 200, ruedas a 100 de la linea: >= 60
        (2, 600.0, 780.0),      # cruzo
        (3, 500.0, 600.0),
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.cruce.c_previo == 1
    assert i.cruce.c_mitad == 1


def test_c_mitad_retrocede_cuando_en_el_previo_ya_paso_mas_de_medio_vehiculo():
    t = traza_avanzando([
        (0, 1000.0, 1200.0),    # caja de 200, ruedas a 400: bien atras
        (1, 620.0, 820.0),      # caja de 200, ruedas a 20 de la linea: < 60
        (2, 600.0, 780.0),      # cruzo
        (3, 500.0, 600.0),
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.cruce.c_previo == 1
    assert i.cruce.c_mitad == 0


def test_c_mitad_es_None_cuando_aparece_ya_con_mas_de_medio_vehiculo_pasado():
    t = traza_avanzando([
        (0, 620.0, 820.0),      # primera deteccion: ruedas a 20 de la linea
        (1, 600.0, 780.0),      # cruzo
        (2, 500.0, 600.0),
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.cruce.c_previo == 0
    assert i.cruce.c_mitad is None


def test_la_fraccion_pasada_se_estima_por_frame():
    """Se archiva por caso para poder ajustar el umbral mirando actas reales."""
    t = traza_avanzando([
        (0, 1000.0, 1200.0),    # ruedas a 400 con caja de 200: nada pasado
        (1, 660.0, 860.0),      # ruedas a 60, largo estimado 120: la mitad
        (2, 600.0, 780.0),      # ruedas pasadas: todo el vehiculo
        (3, 500.0, 600.0),
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.pasada[0] == 0.0
    assert i.pasada[1] == 0.5
    assert i.pasada[2] == 1.0
    assert i.cruce.c_mitad == 1, "la mitad justa todavia vale"


# --- sin salida: por que no se lo vio despejar --------------------------------
#
# "Se perdio el seguimiento" tapaba dos cosas distintas. Medido el 20/09 sobre
# 395 revisiones con ese motivo: en `pocito/812/B`, 129 de 141 trazas llegaban al
# ULTIMO frame de la rafaga, o sea que el vehiculo no se perdio, siguio andando y
# nunca cruzo la salida marcada, que estaba a 432 px de la linea. La otra es la
# traza que se corta con la rafaga todavia en curso. Piden arreglos distintos:
# la primera es calibracion, la segunda es deteccion. Y para calibrar hace falta
# saber a cuantos px de la salida quedo el vehiculo.


def test_sin_salida_distingue_que_la_rafaga_termino_antes_de_la_salida():
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 700.0, 780.0),      # cruza la ENTRADA (800)
        (3, 650.0, 700.0),
        (4, 640.0, 690.0),      # sigue andando, a 40 px de la SALIDA (650)
    ])
    inf = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO, ultimo_frame=4)[0]
    assert not inf.salida_confirmada
    assert inf.sin_salida.llego_al_final is True
    assert inf.sin_salida.frame == 4
    assert inf.sin_salida.hasta_la_salida == 40
    motivo = inf.sin_salida.motivo()
    assert "terminó" in motivo and "frame 4" in motivo and "40 px" in motivo


def test_sin_salida_distingue_la_traza_que_se_corta_con_la_rafaga_en_curso():
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 700.0, 780.0),
        (3, 650.0, 700.0),
        (4, 640.0, 690.0),      # ultima deteccion; la rafaga sigue hasta el 9
    ])
    inf = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO, ultimo_frame=9)[0]
    assert not inf.salida_confirmada
    assert inf.sin_salida.llego_al_final is False
    motivo = inf.sin_salida.motivo()
    assert "se cortó" in motivo and "frame 4" in motivo and "40 px" in motivo


def test_sin_salida_es_None_cuando_se_lo_vio_despejar():
    t = traza_avanzando([
        (0, 1000.0, 1200.0), (1, 900.0, 1000.0), (2, 700.0, 780.0), (4, 500.0, 600.0),
    ])
    inf = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert inf.salida_confirmada and inf.sin_salida is None


def test_la_distancia_a_la_salida_es_al_tramo_y_no_a_su_prolongacion():
    """Un vehiculo que paso al costado del tramo marcado esta a la distancia del
    extremo del tramo, no a cero: es justo el dato que dice que el tramo es corto."""
    salida_corta = LineaDetencion(x1=0, y1=650, x2=1000, y2=650)   # termina en x=1000
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1000.0),
        (2, 700.0, 780.0),
        (3, 550.0, 600.0),      # ya arriba de y=650, pero en x=1150: fuera del tramo
    ])
    inf = analizar_cruces([t], ENTRADA, [salida_corta], TAMANO, ultimo_frame=3)[0]
    assert not inf.salida_confirmada
    # Distancia al extremo (1000, 650) desde las ruedas en (1150, 600), negativa
    # porque ya paso la recta: la salida quedo atras y al costado.
    assert round(inf.sin_salida.hasta_la_salida) == -158
    assert "más allá" in inf.sin_salida.motivo()


# --- c_antes: el frame que se PREFIERE para la primera foto --------------------
#
# "Hasta medio vehiculo" es el limite que acepta el cliente, no lo que prefiere:
# lo que pidio es el vehiculo antes de la zona peatonal. Visto el 21/09 en
# `pocito/813/B`: foto1 salio en el frame 12, con 0.37 pasado y la rueda delantera
# sobre la linea, cuando el 11 lo mostraba entero antes y tambien en rojo.


def test_c_antes_es_el_ultimo_frame_con_el_vehiculo_antes_de_la_linea():
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 760.0, 960.0),      # caja 200, ruedas a 160: nada pasado
        (2, 680.0, 880.0),      # ruedas a 80, largo 120: 0.33 pasado, a caballo
        (3, 600.0, 780.0),      # cruzo
        (4, 500.0, 600.0),
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.cruce.c_previo == 2 and i.cruce.c_mitad == 2
    assert i.cruce.c_antes == 1


def test_c_antes_tolera_el_paragolpes_sobre_la_linea():
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 710.0, 910.0),      # ruedas a 110, largo 120: 0.08 pasado
        (2, 600.0, 780.0),      # cruzo
        (3, 500.0, 600.0),
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.cruce.c_antes == 1 == i.cruce.c_mitad


def test_c_antes_es_None_si_nunca_se_lo_vio_antes_de_la_linea():
    t = traza_avanzando([
        (0, 680.0, 880.0),      # aparece ya a caballo: 0.33
        (1, 600.0, 780.0),      # cruzo
        (2, 500.0, 600.0),
    ])
    i = analizar_cruces([t], ENTRADA, [SALIDA], TAMANO)[0]
    assert i.cruce.c_mitad == 0
    assert i.cruce.c_antes is None
