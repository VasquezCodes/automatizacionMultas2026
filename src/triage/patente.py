"""Cliente de PlateRecognizer con filtro de formato argentino.

Portado de la extensión existente. La lectura de patente NO está sujeta al
invariante de rojo: identifica al vehículo, no prueba la infracción.

Que falle la patente nunca tumba el análisis del semáforo: devuelve vacío y el
caso va a REVISION.
"""

import re
from dataclasses import dataclass

import httpx

ENDPOINT = "https://api.platerecognizer.com/v1/plate-reader/"

PATRONES_AR = (
    re.compile(r"^[A-Z]{2}\d{3}[A-Z]{2}$"),  # Mercosur: AA123BB
    re.compile(r"^[A-Z]{3}\d{3}$"),          # Legacy: AAA123
    re.compile(r"^\d{3}[A-Z]{3}$"),          # Moto/legacy: 123AAA
)


def normalizar(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", texto).upper()


def formato_valido(texto: str) -> bool:
    limpio = normalizar(texto)
    return any(p.match(limpio) for p in PATRONES_AR)


@dataclass(frozen=True)
class ResultadoPatente:
    texto: str | None
    score: float
    formato_valido: bool


def elegir_candidato(resultados: list[dict]) -> ResultadoPatente:
    """Prefiere el primer candidato con formato argentino válido.

    Si ninguno matchea, devuelve el de mayor score marcado como inválido: el
    caso va a REVISION en vez de cargarse una patente inventada.
    """
    if not resultados:
        return ResultadoPatente(texto=None, score=0.0, formato_valido=False)
    for candidato in resultados:
        if formato_valido(candidato.get("plate", "")):
            return ResultadoPatente(
                texto=normalizar(candidato["plate"]),
                score=float(candidato.get("score", 0.0)),
                formato_valido=True,
            )
    mejor = max(resultados, key=lambda c: c.get("score", 0.0))
    return ResultadoPatente(
        texto=normalizar(mejor.get("plate", "")),
        score=float(mejor.get("score", 0.0)),
        formato_valido=False,
    )


def leer_patente(
    imagen_bytes: bytes, api_key: str, client: httpx.Client
) -> ResultadoPatente:
    try:
        respuesta = client.post(
            ENDPOINT,
            headers={"Authorization": f"Token {api_key}"},
            files={"upload": ("frame.jpg", imagen_bytes, "image/jpeg")},
            data={"regions": "ar"},
            timeout=30.0,
        )
        if respuesta.status_code not in (200, 201):
            return ResultadoPatente(texto=None, score=0.0, formato_valido=False)
        return elegir_candidato(respuesta.json().get("results", []))
    except (httpx.HTTPError, ValueError):
        return ResultadoPatente(texto=None, score=0.0, formato_valido=False)
