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
