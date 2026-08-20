"""El dominio del vehiculo infractor: ubicar la chapa, leerla, y decidir.

POR QUE ESTA CADENA Y NO UNA LLAMADA SUELTA

Mandar el frame entero —o el recorte del vehiculo— a leer no falla poco: falla
mal. Medido sobre los 27 infractores del dataset del 14/08, en una rafaga
PlateRecognizer devolvio `KGY604` con 0.99 de confianza mientras el lector local
decia `GOS421`. No estaba leyendo mal una patente: estaba leyendo la de otro auto.
La caja de un vehiculo contiene pedazos de sus vecinos, y el frame entero contiene
a todos.

Un score alto no protege de eso, porque la lectura ES buena: lo que esta mal es de
quien. Por eso se ubica la chapa primero (`chapa.ubicar`) y recien despues se lee
el recorte. Asi el error no puede ocurrir por construccion.

QUE SE CARGA Y QUE VA A REVISION

`decidir` es la parte cara y no toca la red. Entre varias lecturas de la MISMA
chapa en frames distintos, elige cual —si alguna— se puede cargar sola. Las tres
condiciones estan en `patente_local.resolver`: formato argentino, confianza
suficiente, y ninguna letra ambigua sin confirmar.

Lo que no pasa esas condiciones no se pierde: se devuelve igual, marcado como no
confiable, para que el panel lo muestre con la advertencia y el operador decida
mirando la foto. Ahorra tipear sin afirmar nada.
"""

from dataclasses import asdict, dataclass

import cv2

from triage.chapa import Detector, recortes, ubicar
from triage.patente import Deteccion, ResultadoPatente, leer_patente
from triage.patente_local import SCORE_OBJETIVO, resolver, tiene_ambiguos

# Cuantos frames se leen antes de rendirse. La chapa ya esta ubicada, asi que cada
# intento mas es una llamada barata sobre un recorte chico; lo que compra es que
# un frame movido, con un reflejo o con la chapa sucia no decida el caso solo.
INTENTOS = 5

# Ancho minimo, en pixeles, del recorte que se manda a leer.
#
# PlateRecognizer corre SU PROPIO detector sobre lo que recibe: no se le manda un
# numero para reconocer, se le manda una imagen donde tiene que encontrar la chapa
# primero. Con una chapa de 60x22 px -lo normal cuando el vehiculo esta a media
# cuadra- no encuentra nada y devuelve vacio.
#
# Visto en el panel de PlateRecognizer, sobre la misma patente en una sola rafaga:
# un recorte chico y borroso dio `HIV70` con 79.2% -mal leida, y encima sin
# formato argentino valido-, y uno grande y nitido dio `AC652CU` con 100%.
#
# Ampliar no agrega informacion, pero le da al detector de ellos un objeto del
# tamano que espera. Es la misma tecnica que ya usa el lector del overlay con su
# ESCALA, y por el mismo motivo.
ANCHO_MINIMO_ENVIADO = 320

# Tope de ampliacion. Mas alla de esto no queda una chapa mas legible: queda un
# borron grande, y ademas sube el peso de cada llamada a la API.
AMPLIACION_MAXIMA = 8.0


def ampliar(trozo):
    """Agranda el recorte de la chapa hasta un tamano que el lector remoto detecte.

    Devuelve el mismo recorte si ya es bastante grande. La interpolacion es cubica,
    igual que en el lector del overlay: sobre texto, la vecina mas cercana deja
    escalones que el reconocedor lee como trazos.
    """
    alto, ancho = trozo.shape[:2]
    if ancho <= 0 or alto <= 0 or ancho >= ANCHO_MINIMO_ENVIADO:
        return trozo
    escala = min(ANCHO_MINIMO_ENVIADO / ancho, AMPLIACION_MAXIMA)
    return cv2.resize(trozo, None, fx=escala, fy=escala,
                      interpolation=cv2.INTER_CUBIC)


@dataclass(frozen=True)
class LecturaDeChapa:
    """Lo que contesto la API sobre UN frame de la chapa, tal cual lo contesto.

    POR QUE SE GUARDA

    La regla de que patente se carga sola cambio el 20/08 —antes se recorria la
    lista buscando FORMATO argentino y ahora manda el SCORE— y no habia con que
    medir el cambio: de la respuesta de la API se guardaba el texto ganador y el
    score, y nada mas. Sin las lecturas alternativas, discutir si la regla nueva
    rechaza de mas o de menos es intercambiar opiniones.

    Con esto, cada caso archivado alcanza para reconstruir que habria elegido cada
    regla, y la discusion pasa a ser una cuenta.

    Y ADEMAS ES UNA SEÑAL, no solo un registro. Medido sobre la chapa chilena de
    `812/B`: la API contesto `pxg275 0.765`, `pxg575 0.737`, `pxo275 0.699`,
    `pxo575 0.671` — cuatro lecturas apretadas dentro de una decima, que difieren
    justo en los caracteres ambiguos. Eso es un lector diciendo que no puede
    resolverlos. Una lectura firme tiene un candidato bien despegado del segundo.
    """

    frame: int
    elegido: str | None
    score: float
    formato_valido: bool
    detecciones: tuple[Deteccion, ...]


@dataclass(frozen=True)
class Dominio:
    """La patente leida y si se puede cargar sin que la mire una persona.

    `texto` puede venir con `confiable=False`: es una lectura que no alcanza para
    cargarse sola pero sirve para mostrarla marcada. `motivo` dice por que no.
    """

    texto: str | None
    score: float = 0.0
    confiable: bool = False
    motivo: str | None = None
    frame: int | None = None
    # La ventana de la chapa, relativa a la caja del vehiculo. Se conserva aunque
    # la lectura falle: el operador igual va a tener que recortar la chapa a mano
    # en el portal, y saber donde esta le sirve lo mismo.
    ventana: object | None = None
    # Todas las lecturas crudas, una por frame leido. Se conservan pase lo que
    # pase con la decision: los casos que MAS importa poder revisar son justamente
    # los que no llegaron a cargarse.
    lecturas: tuple[LecturaDeChapa, ...] = ()


def decidir(intentadas: list[tuple[int, ResultadoPatente]]) -> Dominio:
    """Que patente sale de varias lecturas de la misma chapa, en frames distintos.

    Se elige la de mayor confianza entre las que tienen formato argentino, y la
    segunda opinion sale de OTRO frame leido por la misma API. Son dos lecturas
    independientes del mismo objeto —imagenes distintas—, que es lo que hace que
    coincidir signifique algo.

    Una lectura sin formato valido no cuenta como desacuerdo: es ausencia de
    evidencia, no evidencia en contra. Tratarla como contradiccion tiraba lecturas
    correctas.
    """
    validas = [(f, l) for f, l in intentadas if l.formato_valido and l.texto]
    if not validas:
        return Dominio(
            texto=None,
            motivo="no se leyo ninguna patente con formato argentino en la chapa",
        )

    frame, lectura = max(validas, key=lambda par: par[1].score)
    otras = [l.texto for f, l in validas if f != frame]
    segunda = otras[0] if otras and tiene_ambiguos(lectura.texto) else None
    final = resolver(
        principal=lectura.texto, segunda=segunda, score=lectura.score
    )

    if final.texto:
        return Dominio(
            texto=final.texto,
            score=lectura.score,
            confiable=True,
            frame=frame,
        )
    if segunda and segunda != lectura.texto:
        # Las dos lecturas son del mismo objeto y una esta mal. Elegir la de mayor
        # score seria inventar un criterio, asi que van las dos a la vista.
        return Dominio(
            texto=None,
            score=lectura.score,
            motivo=(
                f"un frame leyo {lectura.texto} y otro {segunda}: discrepan en una "
                f"letra que el formato no desempata"
            ),
            frame=frame,
        )
    return Dominio(
        texto=lectura.texto,
        score=lectura.score,
        motivo=(
            f"la mejor lectura de la chapa fue {lectura.texto} con "
            f"{lectura.score:.2f} de confianza, por debajo de lo que se exige "
            f"para cargarla sola ({SCORE_OBJETIVO:.2f})"
        ),
        frame=frame,
    )


def leer_dominio(
    imagenes, traza, api_key: str, detector: Detector, client, preferido=None
) -> Dominio:
    """Ubica la chapa del infractor, la lee en varios frames y decide.

    `preferido` es normalmente `foto1`, el frame del acta. Desempata entre los
    frames donde el detector vio la chapa; no manda sobre ellos.

    Que falle la lectura nunca tumba el analisis del semaforo: el caso sale a
    revision con el motivo y el operador tipea el dominio como hoy.
    """
    if not detector:
        return Dominio(
            texto=None,
            motivo=(
                "falta configurar el detector de chapas (variables ROBOFLOW_*): sin "
                "el, la patente saldria de leer el frame entero y puede ser la del "
                "vehiculo de al lado"
            ),
        )

    ubicacion = ubicar(imagenes, traza, detector, client)
    if ubicacion is None:
        return Dominio(
            texto=None,
            motivo="el detector no ubico la chapa en ningun frame del vehiculo",
        )

    trozos = recortes(
        imagenes, traza, ubicacion.ventana, ubicacion.frames, preferido
    )
    if not trozos:
        return Dominio(texto=None, motivo="la ventana de la chapa quedo vacia")

    intentadas: list[tuple[int, ResultadoPatente]] = []
    for frame, trozo in trozos[:INTENTOS]:
        ok, buf = cv2.imencode(".jpg", ampliar(trozo))
        if not ok:
            continue
        lectura = leer_patente(buf.tobytes(), api_key=api_key, client=client)
        intentadas.append((frame, lectura))
        # Se corta al conseguir una lectura que ya alcanza para cargarse. Si trae
        # una letra ambigua no alcanza con una: hace falta otra, de OTRO frame.
        if lectura.formato_valido and lectura.score >= SCORE_OBJETIVO:
            if not tiene_ambiguos(lectura.texto):
                break
            if sum(1 for _f, l in intentadas if l.formato_valido) >= 2:
                break

    if not intentadas:
        return Dominio(
            texto=None,
            motivo="no se pudo codificar el recorte de la chapa",
            ventana=ubicacion.ventana,
        )
    from dataclasses import replace

    return replace(
        decidir(intentadas),
        ventana=ubicacion.ventana,
        lecturas=lecturas_de(intentadas),
    )


def lecturas_a_json(lecturas: tuple[LecturaDeChapa, ...]) -> list[dict]:
    """Las lecturas como JSON plano, para que viajen adentro del veredicto.

    Un solo lugar donde se define la forma en disco: el que la lea despues —el
    script de medicion, o alguien mirando un caso archivado— tiene una sola
    definicion contra la cual leerla.
    """
    return [asdict(l) for l in lecturas]


def lecturas_de(intentadas: list[tuple[int, ResultadoPatente]]) -> tuple[LecturaDeChapa, ...]:
    """Empaqueta lo que contesto la API en cada frame, en el orden en que se leyo."""
    return tuple(
        LecturaDeChapa(
            frame=frame,
            elegido=lectura.texto,
            score=lectura.score,
            formato_valido=lectura.formato_valido,
            detecciones=lectura.detecciones,
        )
        for frame, lectura in intentadas
    )
