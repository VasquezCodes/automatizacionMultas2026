"""Ubicacion de la chapa: que NO es una chapa aunque el detector diga que si.

El overlay esta quemado en el pixel y para un detector de patentes se parece
muchisimo a una: letras claras con contorno oscuro, dispuestas en un rectangulo
alargado. Cuando la caja del vehiculo llega al borde del cuadro se come ese texto,
y el detector lo devuelve con buena confianza.

No es una hipotesis: se vio en el panel de PlateRecognizer. Las imagenes que le
estabamos mandando decian `Varela`, `lorencio Varel` y `Florenc` — la linea de
direccion del overlay, recortada y enviada como si fuera la chapa.
"""

from triage.chapa import en_overlay


def test_la_linea_de_direccion_del_overlay_no_es_una_chapa():
    """`Florencio Varela` vive abajo a la izquierda, donde el bloque de fecha."""
    assert en_overlay(cx=300, cy=1367, ancho=2560, alto=1440) is True


def test_el_bloque_de_fases_tampoco():
    """`ROJO: 88 seg.` y el TIR, arriba a la izquierda."""
    assert en_overlay(cx=200, cy=100, ancho=2560, alto=1440) is True


def test_una_chapa_de_verdad_no_cae_en_el_overlay():
    """La de la ambulancia de la 000019, en coordenadas absolutas del frame."""
    assert en_overlay(cx=1734, cy=744, ancho=2560, alto=1440) is False


def test_una_chapa_baja_pero_a_la_derecha_no_cae_en_el_overlay():
    """El bloque de fecha llega hasta la mitad del ancho, no hasta el borde.

    Un vehiculo cercano abajo a la derecha tiene la chapa a la misma altura que el
    texto del overlay: si se excluyera la franja entera se perderia.
    """
    assert en_overlay(cx=1800, cy=1300, ancho=2560, alto=1440) is False


def test_se_lee_desde_un_frame_donde_la_chapa_SE_VIO_y_no_del_recorte_mas_grande():
    """La equivocacion que se repitio dos veces: confundir "mas grande" con "mejor".

    El recorte mas grande sale del frame donde el vehiculo esta mas cerca, y ahi la
    camara le mira el techo: la chapa puede no verse aunque haya muchos pixeles.
    Medido en la rafaga 000025, el detector vio la chapa en los frames 14 y 15 y se
    leia desde el 10 —el mas grande—, con lectura vacia. En la 000001, lo mismo.

    Los frames donde el detector SI la vio van primero, aunque su recorte sea mas
    chico. `preferido` (normalmente `foto1`) desempata entre ellos, no manda.
    """
    import numpy as np

    from triage.chapa import recortes
    from triage.patente_local import Ventana
    from triage.vehiculos import Deteccion, Traza

    alto, ancho = 400, 600
    imagenes = {i: np.zeros((alto, ancho, 3), dtype=np.uint8) for i in (0, 1, 2)}
    # El frame 0 tiene la caja MAS GRANDE; la chapa se vio en el 2.
    traza = Traza(track_id=1, detecciones=[
        Deteccion(frame=0, track_id=1, x1=50, y1=50, x2=550, y2=350, confianza=0.9),
        Deteccion(frame=1, track_id=1, x1=100, y1=80, x2=460, y2=300, confianza=0.9),
        Deteccion(frame=2, track_id=1, x1=150, y1=100, x2=400, y2=260, confianza=0.9),
    ])
    ventana = Ventana(x1=0.3, y1=0.7, x2=0.7, y2=0.9)

    orden = [f for f, _ in recortes(imagenes, traza, ventana, vistos=[2])]

    assert orden[0] == 2, "leyo desde el recorte mas grande en vez de donde se vio"


def test_una_linea_del_overlay_no_tiene_forma_de_chapa():
    """`Florencio Varela` en una direccion larga se sale de la zona medida.

    Se vio en el panel de PlateRecognizer: un recorte que decia `io_Varela` -el
    final de `Florencio Varela`- enviado como si fuera una patente. La direccion de
    esa camara es `Gral. Manuel Hornos 2020 (esq. Av. Belgrano), Florencio Varela`,
    tan larga que el nombre de la localidad cae pasada la mitad del ancho, fuera de
    la zona de exclusion.

    La forma la separa igual: una linea de texto es mucho mas larga y fina que una
    chapa. Ensanchar la zona en cambio arriesgaria una chapa legitima que caiga
    baja y al centro.
    """
    from triage.patente_local import forma_de_chapa

    assert forma_de_chapa(ancho=260, alto=22) is False, "una linea de texto"
    assert forma_de_chapa(ancho=62, alto=20) is True, "una chapa de verdad"
