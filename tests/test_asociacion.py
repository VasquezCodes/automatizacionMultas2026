"""Asociacion de detecciones entre frames de una rafaga.

Las rafagas van a 1-5 fps, no a 30. Un vehiculo cercano se desplaza MAS QUE SU
PROPIO LARGO entre frames consecutivos: medido sobre la rafaga 000005, la
camioneta avanza 69, 209 y 339 px en tres pasos, acelerando al doblar.

Asociar por solape de cajas no sirve ahi. Con esos numeros el IoU entre frames
consecutivos cae a 0.03, y no hay umbral que lo separe del ruido sin fusionar
vehiculos distintos: se midio, y el tracker perdia la traza justo en el frame
donde el vehiculo terminaba de cruzar.

Se asocia por POSICION PREDICHA: se extrapola el movimiento de la traza y se mide
la distancia al centro de cada deteccion, normalizada por el tamaño del vehiculo.
Un vehiculo grande y cercano puede moverse cientos de pixeles; uno chico y lejano,
no. La normalizacion hace que el mismo umbral valga para los dos.
"""

from triage.asociacion import asociar


def caja(cx: float, cy: float, ancho: float = 400, alto: float = 280,
         conf: float = 0.9):
    """Una deteccion por su centro, que es como se razona el movimiento."""
    return (cx - ancho / 2, cy - alto / 2, cx + ancho / 2, cy + alto / 2, conf)


# Posiciones y tamaños REALES de la camioneta de la rafaga 000005, frames 21 a 24,
# medidos con el detector. Es el caso que el tracker de la libreria no podia seguir.
CAMIONETA = {
    0: [caja(1572, 548, 369, 326)],
    1: [caja(1817, 496, 441, 277)],
    2: [caja(2165, 464, 458, 249)],
    3: [caja(2429, 453, 259, 236)],
}


def test_sigue_un_vehiculo_que_se_desplaza_mas_que_su_propio_largo():
    """El caso medido: 245, 348 y 264 px por frame, acelerando."""
    trazas = asociar(CAMIONETA)

    assert len(trazas) == 1, "partio la traza de un solo vehiculo"
    assert [d.frame for d in trazas[0].detecciones] == [0, 1, 2, 3]


def test_el_vehiculo_sale_en_el_frame_en_que_aparece():
    """Nada de esperar a la confirmacion: si se lo ve, se lo sigue.

    El tracker de la libreria no emite una traza en su frame de nacimiento, asi
    que el vehiculo aparece en escena y el pipeline lo ve un frame tarde. Sobre un
    cruce que dura cinco frames, ese frame es el 20% de la evidencia.
    """
    trazas = asociar({0: [], 1: [caja(1000, 900)], 2: [caja(1200, 800)]})

    assert len(trazas) == 1
    assert trazas[0].primer_frame == 1


def test_dos_vehiculos_no_intercambian_identidad():
    """El error caro: atribuirle el cruce al vehiculo equivocado.

    Dos vehiculos que se acercan entre si, cada uno con su movimiento propio. La
    prediccion de cada traza tiene que llevarla a SU deteccion.
    """
    trazas = asociar({
        0: [caja(400, 900), caja(2000, 900)],
        1: [caja(700, 850), caja(1700, 850)],
        2: [caja(1000, 800), caja(1400, 800)],
    })

    assert len(trazas) == 2
    por_inicio = sorted(trazas, key=lambda t: t.detecciones[0].x1)
    izquierda = [d.centro_inferior()[0] for d in por_inicio[0].detecciones]
    assert izquierda == sorted(izquierda), "la traza que venia de izquierda retrocedio"


def test_una_deteccion_perdida_no_parte_la_traza():
    """El detector pierde un frame suelto —una oclusion, un poste— y sigue.

    Sin tolerancia a huecos, un frame perdido en medio del cruce parte el vehiculo
    en dos trazas y ninguna de las dos cruza las dos lineas.
    """
    trazas = asociar({
        0: [caja(600, 900)],
        1: [caja(800, 850)],
        2: [],                      # el detector no lo ve
        3: [caja(1200, 750)],
    })

    assert len(trazas) == 1
    assert [d.frame for d in trazas[0].detecciones] == [0, 1, 3]


def test_dos_vehiculos_distintos_no_se_fusionan_por_estar_cerca():
    """Un auto estacionado y otro que pasa al lado no son el mismo vehiculo."""
    trazas = asociar({
        0: [caja(500, 400, 120, 90), caja(1500, 1000, 500, 350)],
        1: [caja(505, 400, 120, 90), caja(1200, 950, 500, 350)],
        2: [caja(500, 402, 120, 90), caja(900, 900, 500, 350)],
    })

    assert len(trazas) == 2
    quieto = min(trazas, key=lambda t: t.detecciones[0].area())
    assert len(quieto.detecciones) == 3, "se perdio el estacionado"


def test_sin_detecciones_no_hay_trazas():
    assert asociar({0: [], 1: [], 2: []}) == []


# Posiciones y tamaños REALES de la moto de la rafaga 000001, frames 19 a 21. Los
# dos primeros intervalos de esa rafaga son de 0.2s y el ultimo de 1.0s, medido con
# el TIR del overlay.
MOTO = {
    19: [caja(1452, 610.5, 66, 117, 0.62)],
    20: [caja(1476.5, 607, 49, 82, 0.54)],
    21: [caja(1564.5, 541.5, 45, 65, 0.33)],
}
INSTANTES_MOTO = {19: 16.8, 20: 17.0, 21: 18.0}


def test_un_intervalo_mas_largo_no_hace_perder_al_vehiculo():
    """Los frames de una rafaga NO estan igualmente espaciados en el tiempo.

    Medido con el TIR en la rafaga 000001: veinte intervalos de 0.2s y el ultimo
    de 1.0s, cinco veces mas largo. La moto avanza 88 px en ese salto contra 24 en
    el anterior, y extrapolando por numero de frame la prediccion queda corta: el
    costo da 1.51 contra un umbral de 1.50 y la traza se parte justo en el frame
    en que la moto termina de cruzar.

    Con el instante real de cada frame la prediccion se escala por el tiempo
    transcurrido y el costo baja a 1.0.
    """
    trazas = asociar(MOTO, instantes=INSTANTES_MOTO)

    assert len(trazas) == 1, "partio la traza en el intervalo largo"
    assert [d.frame for d in trazas[0].detecciones] == [19, 20, 21]


def test_sin_instantes_se_asume_espaciado_regular():
    """El dato es opcional: sin TIR legible el pipeline tiene que seguir andando."""
    trazas = asociar({0: [caja(600, 900)], 1: [caja(800, 850)]})

    assert len(trazas) == 1


def test_dos_cajas_sobre_el_mismo_vehiculo_dan_una_sola_traza():
    """Un ID por vehiculo, que es lo que sostiene una patente y un acta.

    YOLO saca a veces el mismo vehiculo dos veces —la cabina como `car` y el
    conjunto como `truck`—, y como cada deteccion sin pareja abre una traza nueva,
    el vehiculo se llevaria dos identidades. Aguas abajo eso son dos actas para la
    misma camioneta, o una patente leida sobre la caja equivocada.
    """
    encerrada = caja(1010, 905, 320, 230)
    trazas = asociar({
        0: [caja(1000, 900, 400, 280), encerrada],
        1: [caja(1100, 850, 400, 280), caja(1110, 855, 320, 230)],
    })

    assert len(trazas) == 1
    assert len(trazas[0].detecciones) == 2


def test_dos_vehiculos_que_solo_se_rozan_siguen_siendo_dos():
    """El descarte de duplicados no puede comerse un vehiculo real.

    Dos autos en carriles contiguos comparten borde sin que uno este dentro del
    otro. Confundir eso con una deteccion duplicada perderia un vehiculo entero.
    """
    trazas = asociar({
        0: [caja(1000, 900, 400, 280), caja(1300, 900, 400, 280)],
        1: [caja(1000, 850, 400, 280), caja(1300, 850, 400, 280)],
    })

    assert len(trazas) == 2
