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


def test_prefiere_el_candidato_con_formato_valido_sobre_el_de_mayor_score():
    resultados = [
        {"plate": "xx99yy9", "score": 0.95},
        {"plate": "ab123cd", "score": 0.71},
    ]
    elegido = elegir_candidato(resultados)
    assert elegido.texto == "AB123CD"
    assert elegido.formato_valido is True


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
