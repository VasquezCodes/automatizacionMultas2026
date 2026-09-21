"""Que patente se carga en el acta, y cual necesita que la mire una persona.

Es la decision mas cara del pipeline. Un TIR mal leido manda un caso a revision
manual; una patente mal leida multa a otra persona.

El modo de falla que hay que evitar esta medido: mandando el recorte del VEHICULO
a leer, en una rafaga PlateRecognizer devolvio `KGY604` con 0.99 de confianza
mientras el lector local decia `GOS421`. No estaba leyendo mal una patente:
estaba leyendo la de otro auto, porque la caja de un vehiculo contiene pedazos de
sus vecinos. Por eso se ubica la chapa antes de leerla.

Lo que se testea aca es lo que queda despues de ubicarla: entre varias lecturas
de la MISMA chapa, en frames distintos, cual se carga.
"""

import pytest

from triage.lector_dominio import CAUSAS_QUE_ANULAN, Causa, decidir
from triage.patente import ResultadoPatente


def lectura(texto, score, valido=True):
    return ResultadoPatente(texto=texto, score=score, formato_valido=valido)


def test_una_lectura_limpia_y_segura_se_carga():
    """Formato argentino, score alto, sin letras que se puedan confundir."""
    d = decidir([(7, lectura("AB123CX", 0.97))])
    assert d.confiable is True
    assert d.texto == "AB123CX"
    assert d.frame == 7


def test_dos_frames_que_discrepan_en_una_letra_ambigua_cargan_la_de_mayor_score():
    """`D`, `O` y `Q` se confunden entre si y el formato no las desempata.

    Iba a revision con las dos a la vista. Desde el 16/09, por decision del
    operador, se carga la de mayor confianza.
    """
    d = decidir([(3, lectura("ADD123", 0.96)), (5, lectura("AOD123", 0.95))])
    assert d.confiable is True
    assert d.texto == "ADD123"
    assert d.frame == 3


def test_una_letra_ambigua_confirmada_desde_otro_frame_se_carga():
    """Dos lecturas independientes del mismo objeto que coinciden."""
    d = decidir([(3, lectura("ADD123", 0.94)), (5, lectura("ADD123", 0.91))])
    assert d.confiable is True
    assert d.texto == "ADD123"


def test_una_lectura_dudosa_no_se_carga_pero_el_texto_se_conserva():
    """Debajo del piso de confianza no se carga sola, pero se muestra marcada.

    `IE842NH` es un Mercosur de forma impecable leido con 0.845 sobre una chapa
    borrosa. Esa combinacion —forma correcta, lectura dudosa— es justo la que
    produce un acta contra otra persona, asi que la decide una persona. Igual se
    devuelve el texto: casi siempre esta bien y ahorra tipear, con la advertencia
    puesta.
    """
    d = decidir([(4, lectura("IE842NH", 0.62))])
    assert d.confiable is False
    assert d.texto == "IE842NH"
    assert d.score == pytest.approx(0.62)


def test_sin_ninguna_lectura_valida_no_hay_patente():
    d = decidir([(1, lectura(None, 0.0, valido=False))])
    assert d.confiable is False
    assert d.texto is None


def test_se_queda_con_la_mejor_lectura_valida_y_no_con_la_ultima():
    """Se prueban varios frames porque uno suelto sale movido o con un reflejo."""
    d = decidir([
        (1, lectura("XX999XX", 0.55)),
        (2, lectura("AB123CX", 0.98)),
        (3, lectura(None, 0.0, valido=False)),
    ])
    assert d.texto == "AB123CX"
    assert d.frame == 2


def test_la_basura_sin_formato_argentino_no_desmiente_a_una_lectura_buena():
    """Callarse no es contradecir.

    Una lectura sin formato valido no es evidencia contra la que si lo tiene: es
    ausencia de evidencia. Tratarla como desacuerdo tiraba lecturas correctas.
    """
    d = decidir([
        (2, lectura("ADD123", 0.97)),
        (3, lectura("FLORENC", 0.80, valido=False)),
    ])
    assert d.confiable is True
    assert d.texto == "ADD123"


# --- Tamano del recorte que se manda a leer ---------------------------------


def test_un_recorte_chico_se_amplia():
    """Una chapa de 60x22 es lo normal con el vehiculo a media cuadra.

    A ese tamano el detector de PlateRecognizer no encuentra nada y devuelve
    vacio: no se le manda un numero para reconocer, se le manda una imagen donde
    tiene que ubicar la chapa primero.
    """
    import numpy as np

    from triage.lector_dominio import ANCHO_MINIMO_ENVIADO, ampliar

    chico = np.zeros((22, 60, 3), np.uint8)
    grande = ampliar(chico)
    assert grande.shape[1] >= ANCHO_MINIMO_ENVIADO
    assert grande.shape[0] > chico.shape[0], "se amplia en los dos ejes"


def test_un_recorte_que_ya_es_grande_no_se_toca():
    import numpy as np

    from triage.lector_dominio import ampliar

    grande = np.zeros((120, 400, 3), np.uint8)
    assert ampliar(grande) is grande


def test_la_ampliacion_tiene_tope():
    """Mas alla del tope no queda una chapa mas legible: queda un borron grande."""
    import numpy as np

    from triage.lector_dominio import AMPLIACION_MAXIMA, ampliar

    diminuto = np.zeros((4, 10, 3), np.uint8)
    assert ampliar(diminuto).shape[1] <= 10 * AMPLIACION_MAXIMA


# --- las lecturas crudas, que viajan hasta el caso archivado ------------------

def test_las_lecturas_se_empaquetan_con_su_frame_y_en_orden():
    """Se guarda una lectura por frame leido, en el orden en que se leyeron.

    El frame importa: sin el no se puede volver a la imagen que produjo esa
    lectura, y volver a la imagen es para lo que se guarda.
    """
    from triage.patente import Candidato, Deteccion
    from triage.lector_dominio import lecturas_de

    det = Deteccion(texto="AB123CD", score=0.9, formato_valido=True, dscore=0.8,
                    region="ar", region_score=0.7,
                    candidatos=(Candidato("AB123CD", 0.9, True),))
    intentadas = [
        (4, ResultadoPatente("AB123CD", 0.9, True, (det,))),
        (7, ResultadoPatente(None, 0.0, False, ())),
    ]
    lecturas = lecturas_de(intentadas)
    assert [l.frame for l in lecturas] == [4, 7]
    assert lecturas[0].detecciones[0].candidatos[0].texto == "AB123CD"
    assert lecturas[1].elegido is None, "un frame sin lectura tambien se guarda"


def test_un_frame_que_no_leyo_nada_igual_queda_registrado():
    """Los casos que MAS importa poder revisar son los que no llegaron a cargarse.

    Guardar solo los frames que dieron algo dejaria sin rastro justo al caso que
    salio a revision por no haber podido leer la chapa.
    """
    from triage.lector_dominio import lecturas_de

    lecturas = lecturas_de([(3, ResultadoPatente(None, 0.0, False, ()))])
    assert len(lecturas) == 1
    assert lecturas[0].detecciones == ()


def test_las_lecturas_se_serializan_a_json_plano():
    """El veredicto se archiva con `json.dumps`: nada que no sea JSON puede viajar."""
    import json

    from triage.patente import Candidato, Deteccion
    from triage.lector_dominio import lecturas_a_json, lecturas_de

    det = Deteccion(texto="PXG275", score=0.765, formato_valido=True, dscore=0.595,
                    region="hk", region_score=0.125,
                    candidatos=(Candidato("PXG275", 0.765, True),
                                Candidato("PXG575", 0.737, True)))
    crudo = lecturas_a_json(lecturas_de([(4, ResultadoPatente("PXG275", 0.765, True, (det,)))]))
    json.dumps(crudo)  # tiene que poder escribirse tal cual
    assert crudo[0]["frame"] == 4
    assert crudo[0]["detecciones"][0]["region"] == "hk"
    assert [c["texto"] for c in crudo[0]["detecciones"][0]["candidatos"]] == [
        "PXG275", "PXG575",
    ]


# --- de la respuesta HTTP al Dominio, sin inyectar nada por el medio ----------
#
# LO QUE FALTABA. Todos los tests de arriba llaman a los empaquetadores sueltos o
# construyen el JSON a mano, asi que se podia vaciar `lecturas_de(intentadas)` a
# `()` y la suite entera seguia verde. Este test corre la cadena de verdad: cliente
# HTTP -> leer_patente -> detecciones_de -> leer_dominio -> Dominio.lecturas.

def test_las_lecturas_llegan_desde_la_respuesta_HTTP_hasta_el_Dominio(monkeypatch):
    import json
    from pathlib import Path

    import httpx
    import numpy as np

    import triage.lector_dominio as LD
    from triage.chapa import Busqueda, Ubicacion

    respuesta = json.loads(
        (Path(__file__).parent / "datos" / "platerecognizer_812B_chapa_chilena.json")
        .read_text(encoding="utf-8")
    )
    # Dos frames: la chapa se lee en varios y cada lectura tiene que quedar.
    chapa = np.full((30, 90, 3), 200, np.uint8)
    monkeypatch.setattr(LD, "buscar", lambda *a, **k: Busqueda(
        ubicacion=Ubicacion(ventana="V", frames=[4, 7]), miramos=True))
    monkeypatch.setattr(LD, "recortes", lambda *a, **k: [(4, chapa), (7, chapa)])

    cliente = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=respuesta))
    )
    dominio = LD.leer_dominio(
        imagenes={}, traza=None, api_key="x", detector=object(), client=cliente
    )

    assert len(dominio.lecturas) == 2, "una lectura por frame leido"
    assert [l.frame for l in dominio.lecturas] == [4, 7]
    candidatos = dominio.lecturas[0].detecciones[0].candidatos
    assert [c.texto for c in candidatos] == ["PXG275", "PXG575", "PXO275", "PXO575"]
    assert dominio.lecturas[0].detecciones[0].region == "hk"


def test_las_lecturas_quedan_aunque_la_patente_no_se_pueda_cargar(monkeypatch):
    """El caso que MAS importa poder revisar es el que salio a revision.

    Si las lecturas solo sobrevivieran cuando la patente se carga, la muestra
    quedaria sesgada hacia los casos que salieron bien — que es la direccion en la
    que los numeros de este proyecto ya mintieron una vez.
    """
    import httpx
    import numpy as np

    import triage.lector_dominio as LD
    from triage.chapa import Busqueda, Ubicacion

    # Sin formato argentino: `decidir` no carga nada y el caso va a revision.
    sin_formato = {"results": [{"plate": "xxxx99", "score": 0.9,
                                "candidates": [{"plate": "xxxx99", "score": 0.9}]}]}
    monkeypatch.setattr(LD, "buscar", lambda *a, **k: Busqueda(
        ubicacion=Ubicacion(ventana="V", frames=[2]), miramos=True))
    monkeypatch.setattr(LD, "recortes",
                        lambda *a, **k: [(2, np.full((30, 90, 3), 200, np.uint8))])
    cliente = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=sin_formato))
    )
    dominio = LD.leer_dominio(
        imagenes={}, traza=None, api_key="x", detector=object(), client=cliente
    )

    assert dominio.confiable is False, "no se puede cargar"
    assert dominio.texto is None
    assert len(dominio.lecturas) == 1, "y sin embargo la respuesta quedo guardada"
    assert dominio.lecturas[0].detecciones[0].texto == "XXXX99"


def test_una_respuesta_hostil_no_tumba_el_analisis(monkeypatch):
    """La API es de un tercero. Una excepcion aca no se lleva puesta la patente:
    se lleva puesto el analisis del caso entero, semaforo incluido."""
    import httpx
    import numpy as np

    import triage.lector_dominio as LD
    from triage.chapa import Busqueda, Ubicacion

    monkeypatch.setattr(LD, "buscar", lambda *a, **k: Busqueda(
        ubicacion=Ubicacion(ventana="V", frames=[2]), miramos=True))
    monkeypatch.setattr(LD, "recortes",
                        lambda *a, **k: [(2, np.full((30, 90, 3), 200, np.uint8))])
    for cuerpo in ({"results": None}, {"results": [{"plate": None}]}, [], "texto"):
        cliente = httpx.Client(
            transport=httpx.MockTransport(lambda r, c=cuerpo: httpx.Response(200, json=c))
        )
        dominio = LD.leer_dominio(
            imagenes={}, traza=None, api_key="x", detector=object(), client=cliente
        )
        assert dominio.confiable is False, f"con {cuerpo!r}"


# --- votacion por apoyo entre frames -----------------------------------------
#
# Antes decidia el score de UNA lectura y la discrepancia era binaria: dos textos
# distintos mandaban el caso a revision sin mirar cuantos frames respaldaban a
# cada uno. Con el plan nuevo se leen todos los recortes, asi que hay con que
# votar: cinco frames que dicen lo mismo y uno que dice otra cosa no es un
# empate.


def test_gana_el_texto_con_mas_apoyo_aunque_otro_tenga_mejor_score():
    """LO QUE COMPRA LA CUOTA NUEVA.

    Cinco frames leyeron `ADD123` y uno `AOD123` con score mas alto. Antes esto
    era "discrepan en una letra ambigua" y el caso salia a revision. El apoyo
    desempata lo que el formato no puede.
    """
    intentadas = [(i, lectura("ADD123", 0.91)) for i in range(1, 6)]
    intentadas.append((9, lectura("AOD123", 0.99)))
    d = decidir(intentadas)
    assert d.texto == "ADD123"
    assert d.confiable is True


def test_un_empate_exacto_de_apoyo_y_de_score_sigue_yendo_a_revision():
    """Si ni el apoyo ni el score separan a las dos, no hay "mayor" que cargar."""
    d = decidir([(3, lectura("ADD123", 0.95)), (5, lectura("AOD123", 0.95))])
    assert d.confiable is False
    assert d.texto is None
    assert d.causa is Causa.DISCREPANCIA


def test_un_empate_2_a_2_en_letra_ambigua_carga_la_de_mayor_score():
    """UN EMPATE EN APOYO NO ES CONFIRMACION, pero desde el 16/09 decide el score.

    Se compara la MEJOR lectura de cada texto: 0.96 contra 0.93.
    """
    d = decidir([
        (1, lectura("ADD123", 0.96)),
        (2, lectura("ADD123", 0.94)),
        (3, lectura("AOD123", 0.93)),
        (4, lectura("AOD123", 0.92)),
    ])
    assert d.confiable is True
    assert d.texto == "ADD123"
    assert d.frame == 1


def test_un_empate_3_a_3_en_letra_ambigua_carga_la_de_mayor_score():
    d = decidir(
        [(i, lectura("ADD123", 0.96)) for i in range(1, 4)]
        + [(i, lectura("AOD123", 0.95)) for i in range(4, 7)]
    )
    assert d.confiable is True
    assert d.texto == "ADD123"


def test_un_ganador_claro_en_letra_ambigua_sigue_cargando():
    """Y LA GUARDA NO SE PASA DE CONSERVADORA.

    Cinco frames contra uno no es un empate: es exactamente el caso que la cuota
    nueva compra, y tiene que seguir cargandose solo.
    """
    intentadas = [(i, lectura("ADD123", 0.91)) for i in range(1, 6)]
    intentadas.append((9, lectura("AOD123", 0.99)))
    d = decidir(intentadas)
    assert d.confiable is True
    assert d.texto == "ADD123"
    assert d.causa is Causa.OK


def test_el_frame_que_se_reporta_es_el_de_mejor_score_del_texto_ganador():
    """El acta recorta la chapa de ese frame: tiene que ser el que mejor se leyo."""
    d = decidir([
        (2, lectura("AB123CX", 0.91)),
        (8, lectura("AB123CX", 0.99)),
        (4, lectura("AB123CX", 0.93)),
    ])
    assert d.frame == 8


# --- la causa, tipada, que es sobre la que se decide anular -------------------


def test_una_lectura_que_se_carga_deja_causa_OK():
    assert decidir([(7, lectura("AB123CX", 0.97))]).causa is Causa.OK


def test_ninguna_lectura_con_formato_valido_es_SIN_LECTURA():
    d = decidir([(1, lectura("FLORENC", 0.8, valido=False))])
    assert d.causa is Causa.SIN_LECTURA


def test_un_score_flojo_es_LECTURA_FLOJA_y_no_anula():
    d = decidir([(4, lectura("IE842NH", 0.62))])
    assert d.causa is Causa.LECTURA_FLOJA
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_si_alguna_lectura_se_quedo_sin_cuota_la_causa_es_SIN_CUOTA():
    """LA GUARDA QUE IMPIDE CERRAR UN CASO QUE NO MIRAMOS.

    Basta una lectura que no llego a salir para que no conste que la chapa no se
    lee: puede haber sido justo el frame donde se veia.
    """
    d = decidir([
        (1, ResultadoPatente(None, 0.0, False, (), True)),
        (2, lectura("FLORENC", 0.8, valido=False)),
    ])
    assert d.causa is Causa.SIN_CUOTA
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_solo_dos_causas_habilitan_anular():
    """EL TEST QUE PROTEGE LA ACCION IRREVERSIBLE.

    Anular no se puede deshacer. Si manana alguien agrega una causa y la mete sin
    querer en el conjunto, esto lo frena: la lista de las que anulan se escribe
    aca, a mano, y tiene que coincidir.
    """
    assert CAUSAS_QUE_ANULAN == frozenset({Causa.SIN_CHAPA, Causa.SIN_LECTURA})
    nuestras = {Causa.SIN_DETECTOR, Causa.SIN_TOKEN, Causa.SIN_RECORTE,
                Causa.SIN_CUOTA, Causa.SIN_DETECCION}
    assert not (nuestras & CAUSAS_QUE_ANULAN), "una falla nuestra nunca cierra un caso"


# --- se leen todos los recortes, no los primeros cinco -----------------------


def _chapa():
    import numpy as np

    return np.full((30, 90, 3), 200, np.uint8)


def _monta_cadena(monkeypatch, cuantos_frames):
    import triage.lector_dominio as LD
    from triage.chapa import Busqueda, Ubicacion

    frames = list(range(cuantos_frames))
    monkeypatch.setattr(LD, "buscar", lambda *a, **k: Busqueda(
        ubicacion=Ubicacion(ventana="V", frames=frames), miramos=True))
    monkeypatch.setattr(LD, "recortes",
                        lambda *a, **k: [(f, _chapa()) for f in frames])
    return LD


def test_no_se_corta_al_primer_acierto(monkeypatch):
    """CORTAR EN LA PRIMERA LECTURA TIRA LA VOTACION.

    La segunda opinion sobre una letra ambigua sale de cuantos frames coinciden,
    asi que parar apenas una lectura alcanza deja la decision sin el dato con el
    que se decide. Se sigue leyendo hasta juntar `APOYO_SUFICIENTE`.
    """
    import httpx

    LD = _monta_cadena(monkeypatch, 9)
    llamadas = []
    cuerpo = {"results": [{"plate": "ab123cx", "score": 0.99}]}

    def responder(_p):
        llamadas.append(1)
        return httpx.Response(200, json=cuerpo)

    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        d = LD.leer_dominio(
            imagenes={}, traza=None, api_key="x", detector=object(),
            client=cliente,
        )
    assert len(llamadas) > 1, "una sola lectura no es una votacion"
    assert len(llamadas) == LD.APOYO_SUFICIENTE
    assert len(d.lecturas) == LD.APOYO_SUFICIENTE
    assert d.texto == "AB123CX"


def test_sin_consenso_se_leen_todos_los_recortes(monkeypatch):
    """El corte por apoyo NO puede achicar el caso dificil.

    Si ninguna lectura junta apoyo, la evidencia que hay es toda la que se pueda
    juntar: ahi el techo vuelve a ser el unico limite. Sin esta garantia, el corte
    por tandas seria un techo bajo disfrazado.
    """
    import httpx

    # El techo se fija ACA y no se hereda. Algun test de la suite carga el `.env`,
    # asi que `PLATE_RECOGNIZER_FRAMES` queda puesta para toda la corrida: sin
    # esto, cuantos recortes se leen lo decidiria la config de la maquina y este
    # test empezaria a fallar segun quien lo corra.
    monkeypatch.setenv("PLATE_RECOGNIZER_FRAMES", "9")
    LD = _monta_cadena(monkeypatch, 9)
    llamadas = []

    def responder(_p):
        llamadas.append(1)
        # Una patente distinta por llamada: ningun texto junta apoyo.
        return httpx.Response(200, json={
            "results": [{"plate": f"ab12{len(llamadas)}cx", "score": 0.99}]
        })

    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        d = LD.leer_dominio(
            imagenes={}, traza=None, api_key="x", detector=object(),
            client=cliente,
        )
    assert len(llamadas) == 9, "sin consenso se lee todo lo que hay"
    assert len(d.lecturas) == 9


def test_hay_un_techo_configurable_para_una_rafaga_patologica(monkeypatch):
    import httpx

    monkeypatch.setenv("PLATE_RECOGNIZER_FRAMES", "4")
    LD = _monta_cadena(monkeypatch, 30)
    llamadas = []

    def responder(_p):
        llamadas.append(1)
        return httpx.Response(200, json={"results": []})

    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        LD.leer_dominio(
            imagenes={}, traza=None, api_key="x", detector=object(),
            client=cliente,
        )
    assert len(llamadas) == 4


def test_un_techo_no_positivo_cae_al_default(monkeypatch):
    """`0` deja el corte vacio -motivo equivocado- y un negativo DESCARTA en vez
    de capar (`trozos[:-3]` se queda sin los ultimos tres). Ninguno de los dos es
    lo que la config quiso decir, asi que caen al default."""
    from triage.lector_dominio import FRAMES_POR_DEFECTO, frames_a_leer

    for valor in ("0", "-3", "ocho"):
        monkeypatch.setenv("PLATE_RECOGNIZER_FRAMES", valor)
        assert frames_a_leer() == FRAMES_POR_DEFECTO, valor


def test_las_lecturas_conservan_el_orden_de_los_frames(monkeypatch):
    """Se leen en paralelo, pero el registro se archiva en orden de frame.

    Sin esto, dos corridas del mismo caso archivan listas distintas y comparar
    casos archivados deja de ser posible.
    """
    import httpx

    # El techo se fija ACA y no se hereda del `.env`, que algun test de la suite
    # carga: sin esto, cuantos recortes se leen lo decide la config de la maquina.
    monkeypatch.setenv("PLATE_RECOGNIZER_FRAMES", "6")
    LD = _monta_cadena(monkeypatch, 6)
    with httpx.Client(
        transport=httpx.MockTransport(lambda _p: httpx.Response(200, json={"results": []}))
    ) as LD_client:
        d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(),
                            client=LD_client)
    assert [l.frame for l in d.lecturas] == [0, 1, 2, 3, 4, 5]


def test_se_pide_turno_una_vez_por_recorte(monkeypatch):
    import threading

    import httpx

    # El techo se fija ACA y no se hereda del `.env`, que algun test de la suite
    # carga. Si no, cuantos recortes se leen -y por lo tanto cuantos turnos se
    # piden- lo decide la config de la maquina y este test falla segun quien corra.
    monkeypatch.setenv("PLATE_RECOGNIZER_FRAMES", "7")
    LD = _monta_cadena(monkeypatch, 7)
    candado = threading.Lock()
    turnos = []

    class LimitadorFalso:
        def esperar(self):
            with candado:
                turnos.append(1)

    with httpx.Client(
        transport=httpx.MockTransport(lambda _p: httpx.Response(200, json={"results": []}))
    ) as cliente:
        LD.leer_dominio(
            imagenes={}, traza=None, api_key="x", detector=object(),
            client=cliente,
            limitador=LimitadorFalso(),
        )
    assert len(turnos) == 7


# --- las causas de las ramas tempranas ---------------------------------------


def leer_dominio_sin(api_key="x", detector=object()):
    """`leer_dominio` cortando antes de tocar la red, para las ramas tempranas."""
    from triage.lector_dominio import leer_dominio

    return leer_dominio(imagenes={}, traza=None, api_key=api_key,
                        detector=detector, client=None)


def test_sin_detector_la_causa_no_anula():
    from triage.chapa import Detector

    d = leer_dominio_sin(detector=Detector("", "", ""))
    assert d.causa is Causa.SIN_DETECTOR
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_sin_token_la_causa_no_anula():
    d = leer_dominio_sin(api_key="")
    assert d.causa is Causa.SIN_TOKEN
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_chapa_no_ubicada_es_SIN_CHAPA_y_si_anula(monkeypatch):
    """EL DETECTOR CONTESTO Y NO VIO CHAPA. Eso si habilita cerrar el caso.

    El comentario que estaba aca decia "la API ni llego a correr, pero el detector
    MIRO todos los frames", y esa segunda mitad no era cierta: `ubicar` devolvia
    `None` tanto cuando el detector contestaba sin ver nada como cuando la llamada
    no salia. Lo que hace que esta rama anule es `miramos=True`, y por eso va
    escrito en el test.
    """
    import triage.lector_dominio as LD
    from triage.chapa import Busqueda

    monkeypatch.setattr(LD, "buscar",
                        lambda *a, **k: Busqueda(ubicacion=None, miramos=True))
    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(),
                        client=None)
    assert d.causa is Causa.SIN_CHAPA
    assert d.causa in CAUSAS_QUE_ANULAN


def test_si_no_llegamos_a_preguntarle_al_detector_no_se_anula(monkeypatch):
    """EL INCIDENTE QUE ESTO IMPIDE.

    Token de Roboflow vencido, creditos agotados, 429, 5xx o red caida: el
    detector devolvia lista vacia en todos los frames y el caso salia SIN_CHAPA,
    o sea el bot apretando Anular con el motivo "sin dominio u obstruido". Y como
    la falla es global, le pasaba a la cola entera, un expediente tras otro.
    """
    import triage.lector_dominio as LD
    from triage.chapa import Busqueda

    monkeypatch.setattr(LD, "buscar",
                        lambda *a, **k: Busqueda(ubicacion=None, miramos=False))
    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(),
                        client=None)
    assert d.causa is Causa.SIN_DETECCION
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_sin_un_frame_entero_que_mandar_tampoco_se_anula():
    """Todas las cajas del vehiculo tocan el borde: no hubo ni una request.

    Va por `buscar` de verdad, sin monkeypatch, porque lo que se fija es que esa
    rama -que corta antes de llamar al detector- caiga del lado que NO cierra el
    expediente.
    """
    import numpy as np

    from triage.chapa import Detector
    from triage.lector_dominio import leer_dominio
    from triage.vehiculos import Deteccion, Traza

    imagen = np.zeros((400, 600, 3), dtype=np.uint8)
    traza = Traza(track_id=1, detecciones=[
        Deteccion(frame=0, track_id=1, x1=0, y1=0, x2=600, y2=400, confianza=0.9),
    ])
    d = leer_dominio(imagenes={0: imagen}, traza=traza, api_key="x",
                     detector=Detector("k", "w", "f"), client=None)
    assert d.causa is Causa.SIN_DETECCION
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_ventana_vacia_es_SIN_RECORTE_y_no_anula(monkeypatch):
    import triage.lector_dominio as LD
    from triage.chapa import Busqueda, Ubicacion

    monkeypatch.setattr(LD, "buscar", lambda *a, **k: Busqueda(
        ubicacion=Ubicacion(ventana="V", frames=[1]), miramos=True))
    monkeypatch.setattr(LD, "recortes", lambda *a, **k: [])
    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(),
                        client=None)
    assert d.causa is Causa.SIN_RECORTE
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_se_deja_de_leer_cuando_una_patente_ya_tiene_apoyo_suficiente(monkeypatch):
    """El que se resuelve al primer intento no tiene que gastar el techo entero.

    Medido sobre 56 vehiculos de las rafagas del 22 y 23/08: 710 llamadas para
    133 lecturas utiles. El 81% volvio vacio, y las buenas se concentran al
    principio del orden -que `recortes` ya ordena por calidad-: el primer acierto
    de cada vehiculo cae en la mediana del intento 1.
    """
    import httpx

    LD = _monta_cadena(monkeypatch, 10)
    llamadas = []
    cuerpo = {"results": [{"plate": "ab123cx", "score": 0.99}]}

    def responder(_p):
        llamadas.append(1)
        return httpx.Response(200, json=cuerpo)

    with httpx.Client(transport=httpx.MockTransport(responder)) as cliente:
        d = LD.leer_dominio(
            imagenes={}, traza=None, api_key="x", detector=object(),
            client=cliente,
        )

    assert d.texto == "AB123CX"
    assert len(llamadas) == LD.APOYO_SUFICIENTE, (
        f"con las tres primeras coincidiendo alcanza; se hicieron {len(llamadas)}"
    )
    esperados = list(range(LD.APOYO_SUFICIENTE))
    assert [l.frame for l in d.lecturas] == esperados, "se archiva lo leido, en orden"


# --- el score como desempate --------------------------------------------------
#
# Hasta el 16/09 solo desempataba una BRECHA de 0.05 o mas, y lo demas iba a
# revision. Medido sobre los 53 vehiculos con apoyo empatado del 22-23/08: 21
# tenian brecha menor a 0.05, como `AH008OQ` 0.969 contra `AH008OO` 0.964. Esos
# ahora se cargan con la de mayor score, a pedido del operador.


def test_una_lectura_que_gana_por_margen_amplio_desempata_la_letra_ambigua():
    """Caso real de `ONL116` contra `DML116`: 0.923 contra 0.704."""
    d = decidir([(3, lectura("ONL116", 0.923)), (8, lectura("DML116", 0.704))])
    assert d.texto == "ONL116"
    assert d.confiable is True
    assert d.causa is Causa.OK


def test_un_margen_ajustado_tambien_carga_la_de_mayor_score():
    """Caso real de `HOC237` contra `HOE237`: 0.930 contra 0.898.

    Brecha de 0.032. Iba a revision; desde el 16/09 se carga la de mayor score.
    """
    d = decidir([(3, lectura("HOC237", 0.930)), (8, lectura("HOE237", 0.898))])
    assert d.texto == "HOC237"
    assert d.confiable is True
    assert d.causa is Causa.OK


def test_el_caso_del_16_09_carga_AD146BC():
    """El que motivo el cambio: tres frames, tres textos, gana el 94.9%.

    Salia "un frame leyo AD146BC y otro AD146BE: discrepan en una letra que el
    formato no desempata". La `D` es la letra ambigua; lo que difiere es la
    ultima, y el operador pidio cargar la de mayor porcentaje.
    """
    d = decidir([
        (4, lectura("AD146GC", 0.833)),
        (7, lectura("AD146BC", 0.949)),
        (9, lectura("AD146BE", 0.906)),
    ])
    assert d.texto == "AD146BC"
    assert d.confiable is True
    assert d.frame == 7


def test_el_margen_no_salva_a_una_lectura_de_baja_confianza():
    """Ganar por lejos no alcanza si la ganadora tampoco esta segura.

    La brecha dice cual de las dos es mejor; no dice que la mejor sea buena.
    """
    d = decidir([(3, lectura("ONL116", 0.780)), (8, lectura("DML116", 0.500))])
    assert d.texto != "ONL116" or d.confiable is False
    assert d.causa is not Causa.OK


# --- vehiculo remolcado: dos chapas en la misma caja --------------------------
#
# `florencio_varela/159`, 10/09: una camioneta sobre una grua de plataforma cruzo
# en rojo y el acta salio contra la chapa de la camioneta, que no manejaba nadie.


def test_dos_chapas_a_la_altura_de_chapa_dentro_de_la_misma_caja_son_dos():
    from triage.chapa import chapas_propias, chapa_del_vehiculo

    caja = (500, 300, 900, 1100)                 # la grua con el auto encima
    chapas = [
        ((700, 1050), "grua", 0.80),             # abajo de todo: la de la grua
        ((700, 700), "remolcado", 0.95),         # a media altura: la del remolcado
        ((200, 900), "vecino", 0.90),            # afuera de la caja
    ]
    propias = chapas_propias(caja, chapas)
    assert {v for _, v, _rel in propias} == {"grua", "remolcado"}
    assert chapa_del_vehiculo(caja, chapas) == "remolcado", "sola, ganaria la del de arriba"


def test_dos_chapas_en_dos_frames_es_un_remolque_y_no_se_lee(monkeypatch):
    import triage.lector_dominio as LD
    from triage.chapa import Busqueda, Ubicacion
    from triage.lector_dominio import Causa
    from triage.veredicto import decision_por_causa
    from triage.dominio import Decision

    monkeypatch.setattr(LD, "buscar", lambda *a, **k: Busqueda(
        ubicacion=Ubicacion(ventana="V", frames=[4, 7]), miramos=True, con_dos_chapas=2))
    llamadas = []
    monkeypatch.setattr(LD, "recortes", lambda *a, **k: llamadas.append(1) or [])

    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(), client=None)
    assert d.causa is Causa.REMOLQUE
    assert d.texto is None
    assert "remolcado" in d.motivo
    assert llamadas == [], "no se gasta cuota en una chapa que no se va a usar"
    assert decision_por_causa(Causa.REMOLQUE) is Decision.REVISION, "nunca anula"


def test_dos_chapas_en_un_solo_frame_no_alcanza_para_remolque(monkeypatch):
    import triage.lector_dominio as LD
    from triage.chapa import Busqueda, Ubicacion
    from triage.lector_dominio import Causa

    monkeypatch.setattr(LD, "buscar", lambda *a, **k: Busqueda(
        ubicacion=Ubicacion(ventana="V", frames=[4]), miramos=True, con_dos_chapas=1))
    monkeypatch.setattr(LD, "recortes", lambda *a, **k: [])
    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(), client=None)
    assert d.causa is not Causa.REMOLQUE


def test_dos_chapas_en_un_frame_con_la_elegida_alta_si_es_remolque(monkeypatch):
    """Las dos pistas juntas: dos chapas y la mejor arriba de la caja."""
    import triage.lector_dominio as LD
    from triage.chapa import Busqueda, Ubicacion
    from triage.lector_dominio import Causa

    monkeypatch.setattr(LD, "buscar", lambda *a, **k: Busqueda(
        ubicacion=Ubicacion(ventana="V", frames=[4]), miramos=True,
        con_dos_chapas=1, con_dos_chapas_y_alta=1))
    monkeypatch.setattr(LD, "recortes", lambda *a, **k: [])
    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(), client=None)
    assert d.causa is Causa.REMOLQUE


def test_chapas_propias_informa_la_altura_relativa():
    from triage.chapa import ALTURA_DE_CHAPA_REMOLCADA, chapas_propias

    caja = (500, 300, 900, 1100)
    propias = chapas_propias(caja, [((700, 1050), "grua", 0.80), ((700, 700), "remolcado", 0.95)])
    alturas = {v: round(rel, 3) for _, v, rel in propias}
    assert alturas["grua"] > ALTURA_DE_CHAPA_REMOLCADA
    assert alturas["remolcado"] < ALTURA_DE_CHAPA_REMOLCADA
