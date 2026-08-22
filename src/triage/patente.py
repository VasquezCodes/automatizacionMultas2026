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
class Candidato:
    """Una de las lecturas alternativas que la API ofrece para la MISMA chapa."""

    texto: str
    score: float
    formato_valido: bool


@dataclass(frozen=True)
class Deteccion:
    """Una chapa que la API dice haber encontrado en la imagen.

    `results` NO es una lista de lecturas alternativas: es una lista de CHAPAS
    DETECTADAS. Las lecturas alternativas de cada una viven adentro, en
    `candidates`. La distinción importa: dos entradas de `results` pueden ser dos
    autos distintos, y elegir entre ellas por formato fue justamente lo que hizo
    que se multara a la persona equivocada.

    Se guardan también `dscore` y `region` porque vienen gratis en la misma
    respuesta y son señales que hoy se tiran: `region` es lo que la API cree sobre
    de qué país es la chapa.
    """

    texto: str
    score: float
    formato_valido: bool
    dscore: float
    region: str | None
    region_score: float
    candidatos: tuple[Candidato, ...]


@dataclass(frozen=True)
class ResultadoPatente:
    texto: str | None
    score: float
    formato_valido: bool
    # TODO lo que contestó la API, EN EL ORDEN EN QUE LO CONTESTÓ.
    #
    # El orden no es decorativo: la regla vieja se quedaba con el PRIMER resultado
    # de formato argentino, así que sin el orden original no se puede reconstruir
    # qué habría elegido. Y reconstruirlo es todo el punto de guardar esto —
    # decidir entre la regla vieja y la nueva con una medición y no con una
    # opinión.
    detecciones: tuple[Deteccion, ...] = ()
    # NO LLEGAMOS A MIRAR, que no es lo mismo que "no se ve la patente".
    #
    # Los dos casos devolvian un resultado vacio identico. Desde que una ráfaga
    # sin patente se ANULA —accion irreversible— la diferencia decide si el caso
    # se cierra o vuelve a la cola: un 429, un 500 o un error de red cerrarian el
    # expediente con la razon "no se veia la chapa" sin haberla mirado nunca.
    sin_cuota: bool = False


def detecciones_de(resultados) -> tuple[Deteccion, ...]:
    """Traduce el `results` crudo de la API, sin descartar ni reordenar nada.

    NADA DE ACÁ ADENTRO PUEDE TIRAR. Esto parsea JSON de un tercero, y una
    excepción no se lleva puesta la lectura de la patente: se lleva puesto el
    análisis del caso entero, semáforo incluido. Medido: con `{"plate": null}` la
    versión anterior tiraba `TypeError` y el `except ValueError` de `leer_patente`
    no lo atrapaba.
    """
    if not isinstance(resultados, list):
        # `results: null` deja pasar el `.get(…, [])`, y un cuerpo que no sea el
        # esperado puede traer cualquier cosa acá.
        return ()
    salida = []
    for r in resultados:
        if not isinstance(r, dict):
            continue
        region = r.get("region")
        if not isinstance(region, dict):
            region = {}
        candidatos = tuple(
            Candidato(
                texto=normalizar(_texto(c.get("plate"))),
                score=_flotante(c.get("score")),
                formato_valido=formato_valido(_texto(c.get("plate"))),
            )
            for c in _lista(r.get("candidates"))
            if isinstance(c, dict)
        )
        chapa = _texto(r.get("plate"))
        salida.append(
            Deteccion(
                texto=normalizar(chapa),
                score=_flotante(r.get("score")),
                formato_valido=formato_valido(chapa),
                dscore=_flotante(r.get("dscore")),
                region=_texto(region.get("code")) or None,
                region_score=_flotante(region.get("score")),
                candidatos=candidatos,
            )
        )
    return tuple(salida)


def _texto(valor) -> str:
    """Un string de la respuesta, o vacío. Un `null` donde se esperaba texto no
    puede llegar a `re.sub`, que tira `TypeError` y tumba el caso."""
    return valor if isinstance(valor, str) else ""


def _lista(valor) -> list:
    """Una lista de la respuesta, o vacía."""
    return valor if isinstance(valor, list) else []


def _flotante(valor) -> float:
    """Un número de la respuesta, o 0.0. La API es de un tercero: puede faltar.

    `bool` se excluye a mano porque en Python es un `int`: `float(True)` da 1.0, y
    un `"score": true` se guardaría como una confianza del 100%.
    """
    if isinstance(valor, bool):
        return 0.0
    try:
        return float(valor)
    except (TypeError, ValueError):
        return 0.0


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
    detecciones = detecciones_de(resultados)  # tolera None y basura
    if not detecciones:
        return ResultadoPatente(
            texto=None, score=0.0, formato_valido=False, detecciones=detecciones
        )
    mejor = max(detecciones, key=lambda d: d.score)
    return ResultadoPatente(
        texto=mejor.texto,
        score=mejor.score,
        formato_valido=mejor.formato_valido,
        detecciones=detecciones,
    )


# Cuantas veces se reintenta cuando la API contesta 429, y cuanto se espera.
#
# UN 429 NO ES "NO SE VE LA PATENTE". Es la API diciendo "vas muy rapido", una
# condicion transitoria de infraestructura que no dice nada de la imagen.
#
# Medido el 20/08, con el plan viejo y sin limitador: de 60 llamadas, 24 volvieron
# 429 —el 40%— y 8 de 26 casos terminaron sin patente. Las llamadas salen en rafaga
# sobre los frames del mismo caso, asi que el limite por segundo se pasaba aunque el
# promedio estuviera holgado.
#
# Desde que hay limitador, el reintento deja de ser el mecanismo de control y pasa a
# ser la red por si el turno que calculamos no coincide con el reloj del servidor.
# Por eso tres alcanzan.
REINTENTOS_POR_LIMITE = 3
# Baja de 1.2 a 0.4 desde que hay limitador: un 429 ahora significa que nos
# pasamos por poco, no que vamos al doble de lo permitido.
ESPERA_INICIAL = 0.4


def leer_patente(
    imagen_bytes: bytes, api_key: str, client: httpx.Client, limitador=None
) -> ResultadoPatente:
    no_miramos = ResultadoPatente(
        texto=None, score=0.0, formato_valido=False, sin_cuota=True
    )
    espera = ESPERA_INICIAL
    for intento in range(REINTENTOS_POR_LIMITE):
        # El turno se pide en CADA intento, reintentos incluidos: el reintento es
        # justo cuando el limite esta mas cerca.
        if limitador is not None:
            limitador.esperar()
        try:
            respuesta = client.post(
                ENDPOINT,
                headers={"Authorization": f"Token {api_key}"},
                files={"upload": ("frame.jpg", imagen_bytes, "image/jpeg")},
                data={"regions": "ar"},
                timeout=30.0,
            )
        except (httpx.HTTPError, ValueError):
            return no_miramos
        if respuesta.status_code == 429:
            # El ultimo intento no espera: no hay nada despues por lo que esperar.
            if intento == REINTENTOS_POR_LIMITE - 1:
                log.warning(
                    "PlateRecognizer sigue limitando despues de %s intentos: este "
                    "caso queda sin patente por cuota, no por la imagen",
                    REINTENTOS_POR_LIMITE,
                )
                return no_miramos
            log.info("PlateRecognizer contesto 429; reintento en %.1fs", espera)
            time.sleep(espera)
            espera *= 2
            continue
        if respuesta.status_code not in (200, 201):
            return no_miramos
        try:
            cuerpo = respuesta.json()
        except ValueError:
            # Contesto 200 con algo que no es JSON. Miramos y no entendimos: no
            # alcanza para afirmar que la chapa no se ve.
            return no_miramos
        # El cuerpo tiene que ser un objeto con `results` en forma de lista. Si la
        # API contesta una lista, un string o `null` —pasa cuando hay un proxy o
        # una pagina de error de por medio— no estamos leyendo la respuesta de la
        # API: estamos leyendo otra cosa que contesto 200. Eso es no llegar a
        # mirar, no "no se ve la chapa".
        resultados = cuerpo.get("results") if isinstance(cuerpo, dict) else None
        if not isinstance(resultados, list):
            return no_miramos
        return elegir_candidato(resultados)
    return no_miramos
