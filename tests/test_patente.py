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


# --- lo que contesto la API, guardado tal cual --------------------------------

import json
import pathlib

# Respuesta REAL de PlateRecognizer, grabada el 20/08 sobre el recorte de chapa
# del caso `pocito/3/812/...T003` — la chapa chilena que se cargo como `PXG255` y
# se aprobo sola. Es la unica forma de que estos tests midan contra lo que la API
# contesta de verdad y no contra lo que suponemos que contesta.
RESPUESTA_REAL = json.loads(
    (pathlib.Path(__file__).parent / "datos" / "platerecognizer_812B_chapa_chilena.json")
    .read_text(encoding="utf-8")
)


def test_guarda_los_candidatos_de_la_respuesta_real():
    """La API ofrece VARIAS lecturas de la misma chapa y antes se tiraban todas.

    De toda la respuesta se conservaba el texto ganador y su score. Con eso no hay
    con que medir si la regla de seleccion rechaza de mas o de menos.
    """
    from triage.patente import detecciones_de

    detecciones = detecciones_de(RESPUESTA_REAL["results"])
    assert len(detecciones) == 1
    d = detecciones[0]
    assert d.texto == "PXG275"
    assert d.score == 0.765
    assert d.dscore == 0.595
    assert d.region == "hk", "lo que la API cree del pais, que hoy se tira"
    assert d.region_score == 0.125
    assert [(c.texto, c.score) for c in d.candidatos] == [
        ("PXG275", 0.765),
        ("PXG575", 0.737),
        ("PXO275", 0.699),
        ("PXO575", 0.671),
    ]


def test_los_candidatos_apretados_son_la_señal_que_delata_la_chapa_extranjera():
    """Cuatro lecturas dentro de una decima, que difieren en los caracteres ambiguos.

    Eso es el lector diciendo que no puede resolverlos. Una lectura firme tiene el
    primer candidato bien despegado del segundo. Es la señal que habria atajado
    este caso, y hasta ahora no se guardaba: el score del ganador solo (0.765) no
    la muestra.
    """
    from triage.patente import detecciones_de

    candidatos = detecciones_de(RESPUESTA_REAL["results"])[0].candidatos
    assert candidatos[0].score - candidatos[1].score < 0.03
    assert all(c.formato_valido for c in candidatos), (
        "las cuatro tienen forma argentina: por eso el formato no la atajaba"
    )


def test_conserva_el_orden_en_que_contesto_la_api():
    """Sin el orden original no se puede reconstruir que habria elegido la regla vieja.

    La regla vieja se quedaba con el PRIMER resultado de formato argentino, no con
    el mejor. Reordenar al guardar haria irreproducible justo la comparacion para
    la que se guarda.
    """
    from triage.patente import detecciones_de

    crudo = [
        {"plate": "zz111zz", "score": 0.10},
        {"plate": "ab123cd", "score": 0.90},
        {"plate": "efg456", "score": 0.50},
    ]
    assert [d.texto for d in detecciones_de(crudo)] == ["ZZ111ZZ", "AB123CD", "EFG456"]


def test_una_respuesta_incompleta_no_rompe():
    """La API es de un tercero. Un campo que falta no puede tumbar el analisis."""
    from triage.patente import detecciones_de

    detecciones = detecciones_de(
        [{"plate": "ab123cd"}, {}, {"plate": "x", "score": "no es un numero",
                                    "region": "tampoco es un dict", "candidates": None}]
    )
    assert len(detecciones) == 3
    assert detecciones[0].score == 0.0
    assert detecciones[1].texto == ""
    assert detecciones[2].region is None
    assert detecciones[2].candidatos == ()


def test_elegir_candidato_deja_la_respuesta_entera_en_el_resultado():
    from triage.patente import elegir_candidato

    elegido = elegir_candidato(RESPUESTA_REAL["results"])
    assert elegido.texto == "PXG275"
    assert len(elegido.detecciones) == 1
    assert len(elegido.detecciones[0].candidatos) == 4


def test_leer_patente_devuelve_los_candidatos_de_punta_a_punta():
    """De la respuesta HTTP al resultado, sin que nadie los pierda por el camino."""
    cliente = httpx.Client(
        transport=httpx.MockTransport(lambda r: httpx.Response(200, json=RESPUESTA_REAL))
    )
    resultado = leer_patente(b"jpeg", api_key="x", client=cliente)
    assert resultado.texto == "PXG275"
    assert [c.texto for c in resultado.detecciones[0].candidatos] == [
        "PXG275", "PXG575", "PXO275", "PXO575",
    ]


def test_sin_respuesta_las_detecciones_quedan_vacias_y_no_none():
    """Vacio, no `None`: el que lo lea no tiene que preguntarse cual de los dos es."""
    cliente = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    assert leer_patente(b"jpeg", api_key="x", client=cliente).detecciones == ()


# --- la cuota: pedir turno, y no confundirla con "no se ve la patente" --------


def _cliente(respuestas):
    """Un cliente que contesta la lista `respuestas`, una por llamada."""
    pendientes = list(respuestas)

    def responder(_peticion):
        return pendientes.pop(0)

    return httpx.Client(transport=httpx.MockTransport(responder))


def test_se_pide_turno_antes_de_cada_POST():
    turnos = []

    class LimitadorFalso:
        def esperar(self):
            turnos.append(1)

    cuerpo = {"results": [{"plate": "ab123cd", "score": 0.95}]}
    leer_patente(
        b"jpg", api_key="x", client=_cliente([httpx.Response(200, json=cuerpo)]),
        limitador=LimitadorFalso(),
    )
    assert turnos == [1], "una llamada, un turno"


def test_cada_reintento_del_429_tambien_pide_turno(monkeypatch):
    """El reintento no puede saltearse el limite: es cuando mas cerca esta."""
    import triage.patente as P

    monkeypatch.setattr(P.time, "sleep", lambda _s: None)
    turnos = []

    class LimitadorFalso:
        def esperar(self):
            turnos.append(1)

    cuerpo = {"results": [{"plate": "ab123cd", "score": 0.95}]}
    leer_patente(
        b"jpg", api_key="x",
        client=_cliente([
            httpx.Response(429),
            httpx.Response(429),
            httpx.Response(200, json=cuerpo),
        ]),
        limitador=LimitadorFalso(),
    )
    assert turnos == [1, 1, 1], "un turno por intento, reintentos incluidos"


def test_sin_limitador_funciona_igual():
    """Los tests viejos y cualquier llamada suelta no tienen por que pasarlo."""
    cuerpo = {"results": [{"plate": "ab123cd", "score": 0.95}]}
    r = leer_patente(b"jpg", api_key="x",
                     client=_cliente([httpx.Response(200, json=cuerpo)]))
    assert r.texto == "AB123CD"
    assert r.sin_cuota is False


def test_el_429_agotado_se_marca_como_falta_de_cuota(monkeypatch):
    """LA DISTINCION QUE HABILITA ANULAR.

    Un 429 agotado devolvia exactamente lo mismo que "la API miro y no vio
    ninguna patente". Con la anulacion automatica encima, esa confusion cierra
    un caso escribiendo en el expediente que no se veia la chapa cuando lo que
    paso es que no llegamos a mirarla.
    """
    import triage.patente as P

    monkeypatch.setattr(P.time, "sleep", lambda _s: None)
    r = leer_patente(
        b"jpg", api_key="x",
        client=_cliente([httpx.Response(429)] * P.REINTENTOS_POR_LIMITE),
    )
    assert r.texto is None
    assert r.sin_cuota is True


def test_un_error_de_red_tambien_es_no_llegamos_a_mirar():
    """Mismo razonamiento que el 429: la API no dijo que no se ve la patente."""

    def explotar(_peticion):
        raise httpx.ConnectError("sin red")

    r = leer_patente(
        b"jpg", api_key="x",
        client=httpx.Client(transport=httpx.MockTransport(explotar)),
    )
    assert r.texto is None
    assert r.sin_cuota is True


def test_una_respuesta_vacia_de_verdad_no_se_marca_sin_cuota():
    """La API contesto 200 y no vio nada. Eso SI es una falla de la imagen."""
    r = leer_patente(b"jpg", api_key="x",
                     client=_cliente([httpx.Response(200, json={"results": []})]))
    assert r.texto is None
    assert r.sin_cuota is False


def test_un_error_del_servidor_tambien_es_no_llegamos_a_mirar():
    """Un 500 no es el limite de tasa, pero se marca igual.

    `sin_cuota` no significa "te quedaste sin cuota": significa NO LLEGAMOS A
    MIRAR, que es la unica pregunta que importa para decidir si se puede cerrar el
    caso. Con un 500 no llegamos.
    """
    r = leer_patente(b"jpg", api_key="x",
                     client=_cliente([httpx.Response(500)]))
    assert r.sin_cuota is True


def test_un_200_que_no_es_JSON_es_no_llegamos_a_mirar():
    """Contesto 200 con algo que no se puede parsear: miramos y no entendimos.

    No alcanza para afirmar que la chapa no se ve, que es lo unico que habilita
    cerrar el caso.
    """
    r = leer_patente(
        b"jpg", api_key="x",
        client=_cliente([httpx.Response(200, content=b"<html>error</html>")]),
    )
    assert r.texto is None
    assert r.sin_cuota is True


def test_un_200_con_cuerpo_deforme_no_es_una_chapa_ilegible():
    """Un proxy o una pagina de error contestan 200 con cualquier cosa.

    Tratarlo como "la API miro y no vio nada" cerraria el expediente por una falla
    nuestra. La asimetria manda: marcarlo de mas cuesta una revision manual,
    marcarlo de menos cierra un caso sin haberlo mirado.
    """
    for cuerpo in ([], "texto", {"detail": "not found"}, {"results": None}):
        r = leer_patente(b"jpg", api_key="x",
                         client=_cliente([httpx.Response(200, json=cuerpo)]))
        assert r.sin_cuota is True, cuerpo
        assert r.texto is None, cuerpo
