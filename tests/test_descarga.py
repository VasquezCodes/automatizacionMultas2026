from datetime import UTC, datetime

import httpx
import pytest

from triage.descarga import (
    FrameNoDisponible,
    SASVencido,
    descargar,
    sas_vencido,
)

URL_VENCIDA = "https://s.example.net/x_001A.jpg?se=2020-01-01T00%3A00%3A00Z&sig=abc"
URL_VIGENTE = "https://s.example.net/x_001A.jpg?se=2030-01-01T00%3A00%3A00Z&sig=abc"


def test_detecta_sas_vencido():
    assert sas_vencido(URL_VENCIDA) is True


def test_detecta_sas_vigente():
    assert sas_vencido(URL_VIGENTE) is False


def test_url_sin_se_no_se_considera_vencida():
    assert sas_vencido("https://s.example.net/x_001A.jpg") is False


def test_descarga_falla_temprano_si_el_sas_vencio():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    with pytest.raises(SASVencido):
        descargar(URL_VENCIDA, client)


def test_descarga_devuelve_bytes():
    def handler(request):
        return httpx.Response(200, content=b"\xff\xd8\xff-jpeg")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert descargar(URL_VIGENTE, client) == b"\xff\xd8\xff-jpeg"


def test_404_con_sas_vigente_es_frame_no_disponible():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(FrameNoDisponible):
        descargar(URL_VIGENTE, client)


def test_la_rafaga_se_baja_en_paralelo():
    """22 round-trips en fila eran la mitad del tiempo de analisis.

    No se mide velocidad —eso depende de la maquina— sino concurrencia real:
    cada handler espera a que hayan llegado todos, asi que si las descargas
    fueran secuenciales la primera se quedaria esperando para siempre y el test
    daria timeout en vez de fallar.
    """
    import threading

    from triage.descarga import descargar_rafaga
    from triage.rafaga import FrameURL

    cuantos = 6
    juntos = threading.Barrier(cuantos, timeout=10)

    def handler(request):
        juntos.wait()
        return httpx.Response(200, content=request.url.path.encode())

    transporte = httpx.MockTransport(handler)
    frames = [
        FrameURL(indice=i, url=f"https://s.example.net/f_{i:03d}A.jpg", camara="A")
        for i in range(cuantos)
    ]
    original = httpx.Client
    try:
        httpx.Client = lambda *a, **k: original(transport=transporte)
        bajados = descargar_rafaga(frames)
    finally:
        httpx.Client = original

    assert sorted(bajados) == list(range(cuantos))
    assert bajados[3] == b"/f_003A.jpg"


def test_un_frame_caido_hace_fallar_la_rafaga_entera():
    """Analizar media rafaga daria un veredicto sobre evidencia incompleta."""
    from triage.descarga import descargar_rafaga
    from triage.rafaga import FrameURL

    def handler(request):
        codigo = 404 if request.url.path.endswith("_002A.jpg") else 200
        return httpx.Response(codigo, content=b"jpeg")

    transporte = httpx.MockTransport(handler)
    frames = [
        FrameURL(indice=i, url=f"https://s.example.net/f_{i:03d}A.jpg", camara="A")
        for i in range(4)
    ]
    original = httpx.Client
    try:
        httpx.Client = lambda *a, **k: original(transport=transporte)
        with pytest.raises(FrameNoDisponible):
            descargar_rafaga(frames)
    finally:
        httpx.Client = original
