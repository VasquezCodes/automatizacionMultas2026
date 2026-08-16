"""Lector local de patentes: localizar la chapa, corregir por formato, votar.

Las tres piezas salen de una medicion sobre los 27 infractores del dataset del
14/08, pasando el OCR por el recorte del vehiculo entero:

  - El lector local leyo algo en 19, PlateRecognizer en 14, y coincidieron entre
    si en 5. Ninguno de los dos alcanza solo.
  - Buscando patentes con una ventana deslizante sobre todo el texto del vehiculo,
    la palabra `MINISTERIO` producia `TER100`, que le ganaba la votacion 6 a 3 a
    la patente real de la ambulancia. Es el tercer intento fallido de aplicar la
    tabla de confusiones a ciegas en este proyecto.
  - Los frames de caja mas grande son los PEORES para leer la patente: el vehiculo
    esta tan cerca que la camara lo mira desde arriba y el cuadro lo corta.

De ahi las tres reglas que se testean aca: el candidato es un token entero, la
caja tiene que tener forma de chapa, y hace falta que varios frames coincidan.
"""

from triage.patente import formato_valido
from triage.patente_local import (
    de_este_vehiculo,
    resolver,
    tiene_ambiguos,
    Ventana,
    candidato,
    es_chapa,
    forma_de_chapa,
    ventana_propagada,
    votar,
)


def test_corrige_por_posicion_lo_que_el_formato_permite_deducir():
    """`AG202F0` es la lectura real de la ambulancia: un cero donde va una O.

    El formato Mercosur fija que las dos ultimas posiciones son letras, asi que la
    correccion no inventa nada: deduce. Es lo contrario de aplicar la tabla de
    confusiones sobre texto libre, que es lo que fabricaba patentes.
    """
    assert candidato("AG202F0") == "AG202FO"


def test_no_toca_una_patente_que_ya_esta_bien():
    assert candidato("AA901PA") == "AA901PA"
    assert candidato("PBU789") == "PBU789"
    assert candidato("123ABC") == "123ABC"


def test_el_candidato_es_el_token_ENTERO_y_no_un_pedazo():
    """La regla que mata a `TER100`.

    `MINISTERIODESALUD` contiene la subcadena `TERIOD`, que corregida da `TER100`
    y parece una patente. Exigir que el token completo tenga el largo de un
    formato descarta la palabra entera sin analizar sus pedazos.
    """
    assert candidato("MINISTERIODESALUD") is None
    assert candidato("MINISTERIODE") is None


def test_rechaza_texto_que_no_puede_ser_patente():
    for basura in ("HOLA", "AMBULANCIA", "1139225609", "", "AB12"):
        assert candidato(basura) is None, basura


def test_todo_candidato_pasa_la_validacion_de_formato():
    """Las dos piezas conocen el formato: no pueden discrepar.

    `candidato` construye y `formato_valido` valida. Si alguien agrega un formato
    en un lado y se olvida del otro, esto lo detecta.
    """
    for texto in ("AG202F0", "AA901PA", "PBU789", "123ABC", "AB123CD"):
        salida = candidato(texto)
        assert salida is not None and formato_valido(salida), texto


def test_la_caja_de_una_patente_tiene_forma_de_chapa():
    """Una chapa argentina mide 40x13 cm: relacion de aspecto cercana a 3:1.

    Vista en angulo se comprime, asi que el rango es ancho. Lo que importa es que
    descarte lo que NO puede ser una chapa.
    """
    assert forma_de_chapa(ancho=300, alto=100) is True     # 3.0, de frente
    assert forma_de_chapa(ancho=200, alto=100) is True     # 2.0, en angulo


def test_descarta_las_cajas_que_no_pueden_ser_una_chapa():
    assert forma_de_chapa(ancho=900, alto=70) is False     # 12.8, una palabra larga
    assert forma_de_chapa(ancho=100, alto=95) is False     # 1.05, un logo
    assert forma_de_chapa(ancho=100, alto=0) is False      # degenerada


def test_hacen_falta_dos_frames_coincidiendo():
    """Con un solo apoyo la votacion no vota: elige.

    Caso real de la rafaga 000013: el local voto `NPT007` con un solo apoyo y su
    segundo candidato era `MPT047`, que es lo que PlateRecognizer devolvio con
    score 1.00. Un apoyo no distingue la lectura buena de la mala.
    """
    assert votar({8: "AG202FO", 9: "AG262FO", 10: "LUK108"}).texto is None

    leido = votar({8: "AG202FO", 9: "AG202FO", 10: "AG262FO"})
    assert leido.texto == "AG202FO"
    assert leido.apoyo == 2
    assert leido.frames == [8, 9]


def test_sin_lecturas_no_hay_patente():
    vacio = votar({})
    assert vacio.texto is None
    assert vacio.apoyo == 0


def test_acepta_las_chapas_reales_de_las_seis_camaras():
    """Valores medidos sobre los 27 infractores del dataset del 14/08.

    Los extremos de cada eje, para que el filtro no se vuelva mas exigente que la
    realidad sin que un test lo note: la vertical mas alta se vio en 191/A (0.58) y
    los aspectos van de 1.64 en 1F2/B a 4.22 en 191/A.
    """
    medidos = [
        (2.42, 0.73, 0.88),   # ambulancia, 1F2/A
        (1.64, 0.86, 0.66),   # 1F2/B, el aspecto mas comprimido
        (4.22, 0.60, 0.75),   # 191/A, el mas estirado
        (3.62, 0.57, 0.83),   # 1F1/A, la horizontal mas baja de una chapa propia
        (2.07, 0.65, 0.58),   # 191/A, la vertical mas alta
    ]
    for aspecto, cx, cy in medidos:
        assert es_chapa(ancho=100 * aspecto, alto=100, centro_x_rel=cx,
                        centro_y_rel=cy) is True, (aspecto, cx, cy)


def test_descarta_la_patente_del_vehiculo_de_al_lado():
    """El caso concreto: la ambulancia y el Gol blanco en el mismo recorte.

    En el frame 10 de la 000019 el OCR leyo DOS patentes: `AG202FO`, que es la
    ambulancia, en x=0.73, y `LUK108`, que es el Volkswagen Gol estacionado al
    lado, en x=0.08 —pegado al borde de la caja—. La del vehiculo que interesa
    esta cerca del centro; la del vecino, en el borde.

    Sin esto, el acta podria salir con la patente de otra persona.
    """
    assert es_chapa(ancho=244, alto=100, centro_x_rel=0.08, centro_y_rel=0.81) is False


def test_descarta_el_texto_de_la_parte_alta_del_vehiculo():
    """La chapa esta abajo, mire la camara desde donde mire.

    Es el filtro independiente del angulo: de 59 cajas con formato de patente,
    ninguna aparecio por encima del 58% de la altura del vehiculo.
    """
    assert es_chapa(ancho=250, alto=100, centro_x_rel=0.5, centro_y_rel=0.25) is False


def test_la_ventana_propagada_cubre_las_observadas_con_margen_lateral():
    """De un acierto salen recortes en los frames que no leyeron la chapa.

    La posicion vertical de la chapa dentro del vehiculo es estable —0.63, 0.66,
    0.64 en frames seguidos de la 000018— pero la horizontal se corre, porque la
    caja del vehiculo se recorta distinto segun que lo tape. Por eso la ventana
    lleva margen lateral generoso y banda vertical angosta.
    """
    observadas = [
        Ventana(x1=0.60, y1=0.80, x2=0.85, y2=0.90),
        Ventana(x1=0.55, y1=0.78, x2=0.80, y2=0.88),
    ]
    v = ventana_propagada(observadas)

    assert v.x1 < 0.55 and v.x2 > 0.85, "sin margen lateral corta la chapa"
    assert v.y1 <= 0.78 and v.y2 >= 0.90
    assert v.x2 - v.x1 > v.y2 - v.y1, "la ventana tiene que ser mas ancha que alta"
    assert 0.0 <= v.x1 and v.x2 <= 1.0 and 0.0 <= v.y1 and v.y2 <= 1.0


def test_sin_observaciones_no_hay_ventana_que_propagar():
    assert ventana_propagada([]) is None


def test_elige_la_chapa_del_vehiculo_y_no_la_del_vecino():
    """El caso medido en la 000019, con las dos chapas y sus posiciones reales.

    Roboflow devolvio dos chapas dentro del recorte de la ambulancia, AMBAS con
    0.91 de confianza: la propia en x=0.725 y la del Volkswagen Gol de al lado en
    x=0.074. La confianza no las separa; la posicion si.

    Sin este filtro las dos se unian en una franja de 664x107 px que cruzaba el
    auto entero, y sobre esa franja no leyo nada ni el reconocedor local ni
    PlateRecognizer, teniendo al lado la chapa de 60x22 que se leia con 0.95.
    """
    propia = Ventana(x1=0.685, y1=0.860, x2=0.765, y2=0.898)
    vecino = Ventana(x1=0.040, y1=0.793, x2=0.108, y2=0.840)

    assert de_este_vehiculo([(propia, 0.91), (vecino, 0.91)]) == propia
    assert de_este_vehiculo([(vecino, 0.91)]) is None
    assert de_este_vehiculo([]) is None


def test_el_margen_es_proporcional_a_la_chapa_y_no_al_vehiculo():
    """Una chapa chica no puede terminar en un recorte gigante.

    Medirlo contra el vehiculo daba, sobre una chapa del 8% del ancho, un recorte
    tres veces mas grande que la chapa.
    """
    chapa = Ventana(x1=0.685, y1=0.860, x2=0.765, y2=0.898)
    v = ventana_propagada([chapa])

    ancho_chapa = chapa.x2 - chapa.x1
    assert (v.x2 - v.x1) < 3 * ancho_chapa, "el recorte se comio medio vehiculo"
    assert v.x1 < chapa.x1 and v.x2 > chapa.x2, "tiene que dar algo de margen"


def test_las_letras_que_el_formato_no_puede_desempatar():
    """`D`, `O` y `Q` son las tres letras: el formato no distingue entre ellas.

    La correccion por posicion resuelve las confusiones letra-contra-digito
    —`AG202F0` se arregla solo porque ahi va una letra— pero se queda sin
    informacion cuando la duda es entre dos letras. Ahi hace falta una segunda
    lectura.

    Caso medido: PlateRecognizer devolvio `AG202FD` sobre el recorte de la chapa y
    `AG202FO` sobre el vehiculo entero. Un caracter, y es el que va al acta.
    """
    assert tiene_ambiguos("AG202FD") is True
    assert tiene_ambiguos("AG202FO") is True
    assert tiene_ambiguos("JCH588") is False
    assert tiene_ambiguos("PBU789") is False


def test_una_lectura_sin_ambiguedad_no_necesita_confirmacion():
    """Cuesta una llamada a la API por caso, no dos: se confirma solo lo dudoso."""
    r = resolver(principal="AA901PA", segunda=None, score=0.99)
    assert r.texto == "AA901PA"


def test_una_lectura_ambigua_confirmada_por_la_segunda_se_acepta():
    r = resolver(principal="AG202FO", segunda="AG202FO", score=0.99)
    assert r.texto == "AG202FO"
    assert r.apoyo == 2


def test_una_lectura_ambigua_que_discrepa_va_a_revision():
    """Dos lecturas distintas del mismo objeto: no hay con que elegir.

    Cargar la de mayor confianza seria inventar un criterio; la salida correcta es
    que lo mire una persona.
    """
    assert resolver(principal="AG202FD", segunda="AG202FO", score=0.99).texto is None


def test_sin_lectura_principal_no_hay_patente():
    assert resolver(principal=None, segunda="AG202FO", score=0.99).texto is None


def test_una_lectura_con_formato_invalido_se_descarta():
    """`DS42` es una lectura real de la API, con 0.69 de score y cuatro caracteres.

    El score no alcanza como filtro: lo que valida es el formato.
    """
    assert resolver(principal="DS42", segunda=None, score=0.99).texto is None


def test_una_lectura_apenas_por_debajo_del_objetivo_igual_se_carga():
    """Perder una patente correcta es peor que cargarla marcada.

    `AA297EN` salio con 0.83 y era correcta; los otros cuatro frames que se
    probaron no dieron nada. El objetivo de 0.90 sirve para seguir buscando, no
    para descartar lo unico que se consiguio.
    """
    assert resolver(principal="AA297EN", segunda=None, score=0.83).texto == "AA297EN"


def test_una_lectura_de_score_muy_bajo_no_se_carga():
    """Debajo del piso duro no hay lectura que valga, aunque el formato cierre."""
    assert resolver(principal="IE842NH", segunda=None, score=0.55).texto is None


def test_solo_el_desacuerdo_bloquea_una_lectura_ambigua():
    """Callarse no es contradecir.

    `NOZ276` salio con 0.966 y el OCR local no devolvio nada. Tratar ese silencio
    como un desacuerdo tiraba una lectura correcta y casi perfecta. Ahora, sin
    segunda opinion, decide el score.

    El desacuerdo real sigue bloqueando: `AG202FD` contra `AG202FO` difieren en la
    letra que el formato no puede desempatar, y ahi no hay score que valga porque
    no se puede saber cual de las dos es.
    """
    assert resolver(principal="NOZ276", segunda=None, score=0.966).texto == "NOZ276"
    assert resolver(principal="AG202FD", segunda="AG202FO", score=0.99).texto is None
    assert resolver(principal="AG202FD", segunda="AG202FD", score=0.99).texto == "AG202FD"


def test_una_lectura_ambigua_sin_confirmar_y_con_score_flojo_no_se_carga():
    """Sin segunda opinion, el score es lo unico que queda: se le exige el objetivo.

    Es mas estricto que para una lectura sin letras dudosas, donde alcanza el piso.
    """
    assert resolver(principal="NOZ276", segunda=None, score=0.83).texto is None
