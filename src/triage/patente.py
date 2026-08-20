"""Cliente de PlateRecognizer con filtro de formato argentino.

Portado de la extensión existente. La lectura de patente NO está sujeta al
invariante de rojo: identifica al vehículo, no prueba la infracción.

Que falle la patente nunca tumba el análisis del semáforo: devuelve vacío y el
caso va a REVISION.
"""

import re
from dataclasses import dataclass

import logging
import time

import httpx

log = logging.getLogger("triage")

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
    """El candidato de MAYOR SCORE. Si no tiene formato argentino, va a REVISION.

    ESTO ANTES BUSCABA FORMATO Y NO SCORE, y por eso multó a la persona
    equivocada. Recorría la lista y se quedaba con el primer candidato de forma
    argentina, mirara lo que mirara el score. Sumado a que a la API se le pide
    `regions: "ar"`, el sesgo se aplicaba dos veces: le pedíamos que buscara
    argentinas y después descartábamos lo que no lo fuera.

    El caso medido: chapa chilena `PX GC 75` (cuatro letras y dos dígitos) en
    `812/B` el 17/08. El candidato correcto no encaja en ningún formato nuestro,
    así que se lo salteaba y se cargaba `PXG255` con 0.708, que sí encaja. Se
    aprobó sola. La patente no era de nadie: se fabricó eligiendo, de una lista de
    lecturas alternativas, la que se parecía más a una argentina.

    Con esta regla el mejor candidato es el que decide, y si lo mejor que se leyó
    no tiene forma de patente argentina, la respuesta es que no la sabemos leer.
    Eso manda el caso a REVISION, que es donde tiene que ir: una lectura ausente
    cuesta una revisión manual, y una equivocada cuesta una multa a un inocente.

    Cuesta cobertura cuando la API pone arriba una versión mal leída de una chapa
    que sí es argentina. Es el precio, y es el lado correcto para errar.
    """
    if not resultados:
        return ResultadoPatente(texto=None, score=0.0, formato_valido=False)
    mejor = max(resultados, key=lambda c: float(c.get("score", 0.0)))
    leido = mejor.get("plate", "")
    return ResultadoPatente(
        texto=normalizar(leido),
        score=float(mejor.get("score", 0.0)),
        formato_valido=formato_valido(leido),
    )


# Cuantas veces se reintenta cuando la API contesta 429, y cuanto se espera.
#
# UN 429 NO ES "NO SE VE LA PATENTE". Es la API diciendo "vas muy rapido", una
# condicion transitoria de infraestructura que no dice nada de la imagen. Se
# trataba igual que "no se encontro ninguna patente", asi que el caso salia a
# revision con el motivo equivocado y nadie podia saber que en realidad no se
# habia llegado a mirar.
#
# Medido el 20/08 con el log encendido: de 60 llamadas, 24 volvieron 429 —el 40%—
# y 8 de 26 casos terminaron sin patente. La lectura se hace sobre hasta cinco
# frames seguidos del mismo caso, asi que las llamadas salen en rafaga y el limite
# por segundo se pasa aunque el promedio este holgado. Esperar y repetir alcanza.
REINTENTOS_POR_LIMITE = 3
ESPERA_INICIAL = 1.2


def leer_patente(
    imagen_bytes: bytes, api_key: str, client: httpx.Client
) -> ResultadoPatente:
    sin_leer = ResultadoPatente(texto=None, score=0.0, formato_valido=False)
    espera = ESPERA_INICIAL
    for intento in range(REINTENTOS_POR_LIMITE):
        try:
            respuesta = client.post(
                ENDPOINT,
                headers={"Authorization": f"Token {api_key}"},
                files={"upload": ("frame.jpg", imagen_bytes, "image/jpeg")},
                data={"regions": "ar"},
                timeout=30.0,
            )
        except (httpx.HTTPError, ValueError):
            return sin_leer
        if respuesta.status_code == 429:
            # El ultimo intento no espera: no hay nada despues por lo que esperar.
            if intento == REINTENTOS_POR_LIMITE - 1:
                log.warning(
                    "PlateRecognizer sigue limitando despues de %s intentos: este "
                    "caso queda sin patente por cuota, no por la imagen",
                    REINTENTOS_POR_LIMITE,
                )
                return sin_leer
            log.info("PlateRecognizer contesto 429; reintento en %.1fs", espera)
            time.sleep(espera)
            espera *= 2
            continue
        if respuesta.status_code not in (200, 201):
            return sin_leer
        try:
            return elegir_candidato(respuesta.json().get("results", []))
        except ValueError:
            return sin_leer
    return sin_leer
