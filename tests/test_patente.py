import httpx

from triage.patente import elegir_candidato, formato_valido, leer_patente, normalizar


def test_acepta_formato_mercosur():
    assert formato_valido("AB123CD") is True


def test_acepta_formato_legacy():
    assert formato_valido("ABC123") is True


def test_acepta_formato_moto():
    assert formato_valido("123ABC") is True


def test_rechaza_basura():
    assert formato_valido("A1B2C3D4") is False


def test_normaliza_separadores_y_minusculas():
    assert normalizar("ab 123-cd") == "AB123CD"


def test_manda_el_score_aunque_mas_abajo_haya_uno_con_formato_argentino():
    """LA REGRESION QUE MULTO A LA PERSONA EQUIVOCADA.

    Antes esto recorria la lista buscando FORMATO y no SCORE, y se quedaba con el
    primer candidato de forma argentina mirara lo que mirara el score. Elegir de
    una lista de lecturas alternativas la que se parece mas a una argentina no es
    leer una patente: es fabricarla.
    """
    resultados = [
        {"plate": "xx99yy9", "score": 0.95},
        {"plate": "ab123cd", "score": 0.71},
    ]
    elegido = elegir_candidato(resultados)
    assert elegido.texto == "XX99YY9"
    assert elegido.formato_valido is False, "no puede cargarse sola"


def test_una_chapa_chilena_no_se_convierte_en_una_argentina():
    """Caso real: `PX GC 75` en `812/B` el 17/08, aprobada sola como `PXG255`.

    La chilena son cuatro letras y dos digitos, y comparte largo con el formato
    argentino viejo `LLLDDD`. Ese solape es justo lo que hacia pasar por buena a
    una lectura alternativa peor.
    """
    elegido = elegir_candidato(
        [{"plate": "pxgc75", "score": 0.87}, {"plate": "pxg255", "score": 0.708}]
    )
    assert elegido.texto == "PXGC75"
    assert elegido.formato_valido is False, "va a REVISION, no al formulario"


def test_sin_candidato_valido_marca_formato_invalido():
    elegido = elegir_candidato([{"plate": "xx99yy9", "score": 0.95}])
    assert elegido.formato_valido is False


def test_sin_resultados_devuelve_texto_none():
    elegido = elegir_candidato([])
    assert elegido.texto is None


def test_error_de_api_no_rompe_devuelve_vacio():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    resultado = leer_patente(b"jpeg", api_key="x", client=client)
    assert resultado.texto is None
    assert resultado.formato_valido is False
