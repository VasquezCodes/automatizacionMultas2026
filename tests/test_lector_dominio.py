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

from triage.lector_dominio import decidir
from triage.patente import ResultadoPatente


def lectura(texto, score, valido=True):
    return ResultadoPatente(texto=texto, score=score, formato_valido=valido)


def test_una_lectura_limpia_y_segura_se_carga():
    """Formato argentino, score alto, sin letras que se puedan confundir."""
    d = decidir([(7, lectura("AB123CX", 0.97))])
    assert d.confiable is True
    assert d.texto == "AB123CX"
    assert d.frame == 7


def test_dos_frames_que_discrepan_en_una_letra_ambigua_no_cargan_ninguna():
    """`D`, `O` y `Q` se confunden entre si y el formato no las desempata.

    Elegir la de mayor confianza seria inventar un criterio: las dos lecturas son
    del mismo objeto y una de las dos esta mal. Va a revision con las dos a la
    vista, para que la persona elija mirando la foto.
    """
    d = decidir([(3, lectura("ADD123", 0.96)), (5, lectura("AOD123", 0.95))])
    assert d.confiable is False
    assert d.texto is None
    assert "ADD123" in d.motivo and "AOD123" in d.motivo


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
