"""Descarga de frames desde Azure Blob Storage.

Los SAS tokens vencen en horas. Un 404 puede significar "el token venció" o
"la imagen no existe" —cosas opuestas— y se distinguen mirando el parámetro
`se=` de la query string ANTES de pedir.
"""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import httpx

from triage.rafaga import FrameURL


class SASVencido(Exception):
    """El token de acceso expiró. La URL hay que volver a pedirla al sitio."""


class FrameNoDisponible(Exception):
    """El servidor no devolvió la imagen y el token estaba vigente."""


def sas_vencido(url: str, ahora: datetime | None = None) -> bool:
    valores = parse_qs(urlparse(url).query).get("se")
    if not valores:
        return False
    try:
        expira = datetime.fromisoformat(valores[0].replace("Z", "+00:00"))
    except ValueError:
        return False
    return expira <= (ahora or datetime.now(UTC))


def descargar(url: str, client: httpx.Client) -> bytes:
    if sas_vencido(url):
        raise SASVencido(f"el SAS token venció: {urlparse(url).path}")
    try:
        respuesta = client.get(url, timeout=30.0)
    except httpx.HTTPError as e:
        raise FrameNoDisponible(f"error de red bajando {urlparse(url).path}") from e
    if respuesta.status_code != 200:
        raise FrameNoDisponible(
            f"HTTP {respuesta.status_code} bajando {urlparse(url).path}"
        )
    return respuesta.content


# Una ráfaga son 10-25 imágenes de varios MB contra Azure. En fila eran otros
# tantos round-trips completos, y medía casi tanto como el OCR y el detector
# juntos. No es cómputo: es latencia, y la latencia se solapa.
DESCARGAS_EN_PARALELO = 8


def descargar_rafaga(frames: list[FrameURL]) -> dict[int, bytes]:
    """Descarga toda la ráfaga de una. No se encolan URLs para después.

    Si un frame falla, falla la ráfaga entera: analizar media ráfaga daría un
    veredicto sobre evidencia incompleta, que es peor que no dar ninguno.
    """
    if not frames:
        return {}
    with httpx.Client() as client, ThreadPoolExecutor(
        max_workers=min(DESCARGAS_EN_PARALELO, len(frames))
    ) as pool:
        pedidos = {f.indice: pool.submit(descargar, f.url, client) for f in frames}
        return {indice: futuro.result() for indice, futuro in pedidos.items()}
