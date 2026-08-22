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


# --- "no vio chapa" no es lo mismo que "no llegamos a preguntarle" ------------
#
# De esta distincion cuelga cerrar un expediente. `_chapas_en` se tragaba TODO
# -error de red, 401, 429, JSON inesperado- y devolvia lista vacia, que aguas
# abajo se lee como "el detector miro y no hay chapa" y habilita anular. Con el
# token de Roboflow vencido eso no le pasa a un caso: le pasa a la cola entera.


class _RespuestaFalsa:
    def __init__(self, status_code, cuerpo=None):
        self.status_code = status_code
        self._cuerpo = cuerpo

    def json(self):
        return self._cuerpo


class _ClienteFalso:
    """Un cliente que contesta lo que se le diga, o revienta como se le diga."""

    def __init__(self, respuesta=None, explota=None):
        self.respuesta = respuesta
        self.explota = explota
        self.llamadas = 0

    def post(self, *a, **k):
        self.llamadas += 1
        if self.explota is not None:
            raise self.explota
        return self.respuesta


def _imagen(alto=400, ancho=600):
    import numpy as np

    return np.zeros((alto, ancho, 3), dtype=np.uint8)


def _respuesta_con(predicciones):
    return _RespuestaFalsa(
        200, {"outputs": [{"predictions": {"predictions": predicciones}}]}
    )


def test_el_detector_que_contesta_sin_chapas_devuelve_lista_vacia():
    """Miro y no hay nada. Eso SI es una afirmacion sobre la imagen."""
    from triage.chapa import _chapas_en, Detector

    cliente = _ClienteFalso(respuesta=_respuesta_con([]))
    assert _chapas_en(_imagen(), Detector("k", "w", "f"), cliente) == []


def test_una_caida_de_red_del_detector_no_es_lista_vacia_sino_None():
    """No llegamos a preguntar. Aguas abajo eso no puede cerrar un expediente."""
    import httpx

    from triage.chapa import _chapas_en, Detector

    cliente = _ClienteFalso(explota=httpx.ConnectError("sin red"))
    assert _chapas_en(_imagen(), Detector("k", "w", "f"), cliente) is None


def test_un_401_del_detector_tampoco_es_lista_vacia():
    """Token vencido o creditos agotados: la falla es nuestra, no de la imagen."""
    from triage.chapa import _chapas_en, Detector

    cliente = _ClienteFalso(respuesta=_RespuestaFalsa(401))
    assert _chapas_en(_imagen(), Detector("k", "w", "f"), cliente) is None


def test_el_frame_propaga_el_no_llegamos_a_preguntar():
    """`_chapas_del_frame` filtra por forma y posicion, y eso sobre None no aplica."""
    from triage.chapa import _chapas_del_frame, Detector

    cliente = _ClienteFalso(respuesta=_RespuestaFalsa(500))
    assert _chapas_del_frame(_imagen(), Detector("k", "w", "f"), cliente) is None


def _traza_entera():
    from triage.vehiculos import Deteccion, Traza

    return Traza(track_id=1, detecciones=[
        Deteccion(frame=0, track_id=1, x1=100, y1=80, x2=460, y2=300, confianza=0.9),
        Deteccion(frame=1, track_id=1, x1=150, y1=100, x2=400, y2=260, confianza=0.9),
    ])


def test_si_el_detector_contesta_y_no_ve_chapa_consta_que_miramos(monkeypatch):
    """El caso legitimo de anulacion: la API miro todos los frames y no hay chapa."""
    import triage.chapa as C

    monkeypatch.setattr(C, "_chapas_en", lambda *a, **k: [])
    b = C.buscar({0: _imagen(), 1: _imagen()}, _traza_entera(),
                 C.Detector("k", "w", "f"), client=None)
    assert b.ubicacion is None
    assert b.miramos is True


def test_si_una_sola_llamada_no_salio_no_consta_que_miramos(monkeypatch):
    """Basta una que no llego: pudo ser justo el frame donde se veia la chapa."""
    import triage.chapa as C

    respuestas = iter([None, []])
    monkeypatch.setattr(C, "_chapas_en", lambda *a, **k: next(respuestas))
    b = C.buscar({0: _imagen(), 1: _imagen()}, _traza_entera(),
                 C.Detector("k", "w", "f"), client=None)
    assert b.ubicacion is None
    assert b.miramos is False


def test_si_todas_las_cajas_tocan_el_borde_no_se_llamo_al_detector(monkeypatch):
    """Sin un frame entero que mandarle, no hubo request: no miramos nada."""
    import triage.chapa as C
    from triage.vehiculos import Deteccion, Traza

    llamadas = []
    monkeypatch.setattr(C, "_chapas_en",
                        lambda *a, **k: llamadas.append(1) or [])
    traza = Traza(track_id=1, detecciones=[
        Deteccion(frame=0, track_id=1, x1=0, y1=0, x2=600, y2=400, confianza=0.9),
    ])
    b = C.buscar({0: _imagen()}, traza, C.Detector("k", "w", "f"), client=None)
    assert b.ubicacion is None
    assert b.miramos is False
    assert llamadas == [], "se llamo al detector con una caja cortada por el cuadro"
