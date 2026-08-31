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


def test_una_caida_de_red_del_detector_no_es_lista_vacia_sino_None(monkeypatch):
    """No llegamos a preguntar. Aguas abajo eso no puede cerrar un expediente.

    Con el modelo local apagado: la caida de red solo existe en el respaldo.
    """
    import httpx

    import triage.chapa as C
    from triage.chapa import _chapas_en, Detector

    monkeypatch.setattr(C.chapa_local, "chapas_en", lambda _r: None)
    cliente = _ClienteFalso(explota=httpx.ConnectError("sin red"))
    assert _chapas_en(_imagen(), Detector("k", "w", "f"), cliente) is None


def test_un_401_del_detector_tampoco_es_lista_vacia(monkeypatch):
    """Token vencido o creditos agotados: la falla es nuestra, no de la imagen.

    Se apaga el modelo local a proposito: este test es sobre el RESPALDO, que es
    el unico camino donde existe un 401.
    """
    import triage.chapa as C
    from triage.chapa import _chapas_en, Detector

    monkeypatch.setattr(C.chapa_local, "chapas_en", lambda _r: None)
    cliente = _ClienteFalso(respuesta=_RespuestaFalsa(401))
    assert _chapas_en(_imagen(), Detector("k", "w", "f"), cliente) is None


def test_el_frame_propaga_el_no_llegamos_a_preguntar(monkeypatch):
    """`_chapas_del_frame` filtra por forma y posicion, y eso sobre None no aplica.

    Con el modelo local apagado, para llegar al camino del respaldo.
    """
    import triage.chapa as C
    from triage.chapa import _chapas_del_frame, Detector

    monkeypatch.setattr(C.chapa_local, "chapas_en", lambda _r: None)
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


# --- detector local de chapas ----------------------------------------------
#
# Roboflow dejo de contestar el 31/08 con `402 credit_cap_exceeded` y ese dia 154
# casos salieron con `SIN_DETECCION`: sin localizar la chapa no hay patente, y sin
# patente no hay acta. El detector local saca la dependencia de una cuota externa
# y ademas deja de mandar imagenes con patentes y personas a un tercero, que es
# una restriccion escrita del proyecto.


def test_el_detector_local_respeta_el_contrato_de_chapas_en():
    """Mismo contrato que la version de Roboflow, porque aguas abajo se distingue.

    `[]` es "mire y no hay chapa" —habilita cerrar el expediente— y `None` es "no
    llegue a mirar". Confundirlos escribiria en el acta que no se veia la patente
    cuando lo que paso es que no la miramos.
    """
    import numpy as np

    from triage.chapa_local import chapas_en, hay_modelo

    if not hay_modelo():
        import pytest
        pytest.skip("falta modelos/license-plate-finetune-v1m.onnx")

    # Un recorte de ruido no tiene chapa: el detector MIRO y no vio nada.
    ruido = np.random.default_rng(0).integers(0, 255, (240, 320, 3), dtype=np.uint8)
    r = chapas_en(ruido)
    assert r is not None, "miro, asi que no es None"
    assert isinstance(r, list)

    # Un recorte vacio no se puede mirar.
    assert chapas_en(np.zeros((0, 0, 3), np.uint8)) is None


def test_la_caja_local_se_escala_a_la_convencion_de_roboflow():
    """Las cajas locales son mas chicas y aguas abajo hay cosas calibradas.

    Medido el 31/08 sobre 53 pares donde los dos detectores encontraron la MISMA
    chapa -centros a 5-30 px-: la caja de Roboflow es 2.10x mas ancha y 1.94x mas
    alta que la local. El recorte del acta usa sobre todo el CENTRO -es de tamano
    fijo, 220 px- pero `regionDeRecorte` mira el ancho cuando supera los ~183 px,
    y `_chapas_del_frame` filtra por forma. Se escala para que nada de eso cambie.
    """
    from triage.chapa import Ventana
    from triage.chapa_local import a_convencion_roboflow

    # Una caja centrada en (0.5, 0.5) de 0.10 x 0.05 relativos.
    v = a_convencion_roboflow(Ventana(x1=0.45, y1=0.475, x2=0.55, y2=0.525))
    assert abs(((v.x1 + v.x2) / 2) - 0.5) < 1e-6, "el centro no se mueve"
    assert abs(((v.y1 + v.y2) / 2) - 0.5) < 1e-6
    assert abs((v.x2 - v.x1) - 0.10 * 2.10) < 1e-6
    assert abs((v.y2 - v.y1) - 0.05 * 1.94) < 1e-6


def test_sin_modelo_local_se_cae_a_roboflow(monkeypatch):
    """El respaldo importa: el modelo local es un archivo que puede no estar.

    `_chapas_en` prueba primero el modelo local y, si no llego a mirar -no esta el
    archivo, no se pudo crear la sesion-, pregunta a Roboflow como siempre. Que
    devuelva `None` el local no puede significar "no hay chapa": eso escribiria en
    el acta que no se veia la patente cuando lo que paso es que no la miramos.
    """
    import numpy as np

    import triage.chapa as C

    monkeypatch.setattr(C.chapa_local, "chapas_en", lambda _r: None)
    llamadas = []

    import httpx

    class ClienteFalso:
        def post(self, url, **kw):
            llamadas.append(url)
            raise httpx.ConnectError("roboflow caido")

    recorte = np.zeros((60, 120, 3), np.uint8)
    det = C.Detector(api_key="k", workspace="w", workflow="f")
    assert C._chapas_en(recorte, det, ClienteFalso()) is None
    assert llamadas, "sin modelo local tiene que preguntarle a Roboflow"


def test_sin_credenciales_de_roboflow_el_modelo_local_igual_localiza(monkeypatch):
    """El respaldo no puede ser requisito del titular.

    `buscar` salia por `if not detector` antes de mirar nada, asi que sacar las
    credenciales de Roboflow -que es lo que uno hace cuando el servicio se muere-
    apagaba tambien el modelo local. Con `402 credit_cap_exceeded` en Roboflow,
    eso dejaria al pipeline sin ninguna forma de ubicar la chapa.
    """
    import numpy as np

    import triage.chapa as C
    from triage.patente_local import Ventana
    from triage.vehiculos import Deteccion, Traza

    # El local encuentra una chapa; Roboflow no tiene credenciales.
    monkeypatch.setattr(
        C.chapa_local, "chapas_en",
        lambda _r: [(Ventana(x1=0.40, y1=0.60, x2=0.52, y2=0.66), 0.9)],
    )
    imagenes = {0: np.zeros((400, 600, 3), np.uint8), 1: np.zeros((400, 600, 3), np.uint8)}
    traza = Traza(track_id=1, detecciones=[
        Deteccion(frame=0, track_id=1, x1=100, y1=80, x2=460, y2=300, confianza=0.9),
        Deteccion(frame=1, track_id=1, x1=110, y1=85, x2=470, y2=305, confianza=0.9),
    ])
    sin_credenciales = C.Detector(api_key="", workspace="", workflow="")
    r = C.buscar(imagenes, traza, sin_credenciales, client=None)
    assert r.ubicacion is not None, "el modelo local tiene que alcanzar solo"
    assert r.miramos is True
