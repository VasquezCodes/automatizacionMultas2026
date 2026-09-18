"""Reconocimiento de vehículos de emergencia por lo que llevan escrito.

Una ambulancia no se multa nunca, vaya o no a un llamado. El sistema no puede
saber lo segundo —eso lo decide una persona mirando el caso—, así que la regla que
implementa es la primera: si el vehículo dice que es una ambulancia, el caso no se
resuelve solo.

El resultado es REVISIÓN y no NO_INFRACCIÓN. Las dos evitan la multa, pero la
revisión además protege el error inverso: si el OCR lee "AMBULANCIA" donde no la
hay, un descarte automático tiraría una infracción válida al balde de descarte sin
que nadie se entere. Con revisión, el peor caso es un minuto de trabajo humano.

DE DÓNDE SALEN LOS NÚMEROS

Medido sobre la ráfaga 000019, donde el pipeline marcaba INFRACCIÓN a una
ambulancia del Ministerio de Salud de la Provincia. Pasando el OCR del overlay por
el recorte del vehículo, frame por frame:

    frame  8   BUENOS | AIRES | AMBULANCIA
    frame  9   AMBULANCIA | MINISTERIO DE | SALUD | AG202F0
    frame 11   AMBULANCIA | MINISTERIO DE | SALUD
    frame 12   AMBULANCIA | MINISTERIO DE | SALUD
    frame 13   AUBULANCIA | MINSTERIODE | SALUD

Cinco frames con la palabra exacta y los siguientes degradándose. Dos cosas salen
de ahí: que hace falta tolerar errores de lectura, y que los frames legibles son
los ANTERIORES al cruce, cuando el vehículo está más cerca y su caja es más
grande. Eso último viene bien: `foto1` se elige temprano, así que el frame del
acta cae justo donde el texto se lee.

POR QUÉ EL VOCABULARIO SON FRASES Y NO PALABRAS SUELTAS

En la misma foto que la ambulancia hay una camioneta de "Kundalini Servicios de
Salud", un traslado privado que NO está exento. Con `SALUD` suelta en el
vocabulario ese vehículo daría positivo y se estaría descartando una infracción
válida. El falso positivo estaba en la misma imagen que el verdadero.
"""

import json
import math
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path

from triage.patente import formato_valido

# Rotulaciones que mandan el caso a revisión. Vive acá como respaldo; el archivo
# `datos/vocabulario_emergencia.json` lo reemplaza si existe, para poder sumar una
# fuerza sin tocar código.
#
# `BUENOS AIRES` cubre a la policía bonaerense y a los vehículos del gobierno
# provincial, y tiene un costo conocido: también marca colectivos, que llevan el
# nombre de la provincia en el lateral. Se acepta porque van a REVISIÓN y no a
# descarte —no se pierde ninguna infracción— y porque el flag queda registrado, así
# que el modo sombra puede medir cuántas revisiones de más cuesta.
VOCABULARIO_POR_DEFECTO = (
    "AMBULANCIA",
    "POLICIA",
    "BOMBEROS",
    "DEFENSA CIVIL",
    "EMERGENCIA",
    "MINISTERIO",
    "BUENOS AIRES",
    "SAME",
    "911",
)

# Cuantos frames hacen falta para que la marca EXISTA.
#
# Era 2, con el argumento de que una lectura suelta puede ser un acierto casual
# sobre un frame borroso. El argumento es cierto pero el costo aparecio dos veces
# con la misma ambulancia: la UCEMED de patente AE363EG salio MULTADA el 26/08 en
# `san_francisco/F21` y otra vez el 30/08 en `F24`. En la segunda el OCR leyo
# `EMERGENCIAS` perfecto en el frame 22 y el minimo de dos lo descarto.
#
# Ahora la marca existe con UNA lectura y lo que se gradua es el DESENLACE: una
# sola manda el caso a una persona, dos cierran el expediente. Ver
# `FRAMES_PARA_ANULAR` en `veredicto.py`. Los dos errores no cuestan lo mismo,
# asi que no pueden compartir umbral.
#
# Medido antes de bajarlo, sobre 19 casos aprobados como infraccion: con minimo=1
# no se marca ninguno de mas. Cero falsos positivos en la muestra.
FRAMES_MINIMOS = 1

# Los términos cortos no admiten error ni coincidencia parcial: `911` dentro de un
# número de teléfono no es el 911, y con una letra de tolerancia `SAME` matchearía
# media guía telefónica.
LARGO_MINIMO_PARA_DIFUSO = 5

# Una letra de tolerancia cada cinco, hasta tres. Con eso `AMBULANCIA` acepta dos
# errores —cubre `AUBULANCIA`, `ABULANCIA` y `AULANCIA`, todas lecturas reales— y
# sigue sin parecerse a ninguna otra palabra que aparezca sobre un vehículo.
LETRAS_POR_ERROR = 5
TOPE_TOLERANCIA = 3


# Cuántos frames de la traza se miran, elegidos por tamaño de caja. Los frames
# legibles son los ANTERIORES al cruce, cuando el vehículo está más cerca: sobre la
# 000019 el texto se leyó entre el frame 8 y el 13 y el cruce fue en el 15. Mirar
# los cinco más grandes cubre eso y evita pagar OCR sobre veinte recortes.
FRAMES_A_MIRAR = 5

# El texto del lateral es chico y el reconocedor necesita píxeles por carácter. Es
# el mismo hallazgo que con el overlay, donde pasarle el bloque entero en vez del
# número recortado duplicaba la cobertura.
ESCALA_RECORTE = 2.0

# EN CUÁNTAS BANDAS SE PARTE EL RECORTE, Y A QUÉ ALTURA SE LLEVA CADA UNA.
#
# El recorte entero no alcanza. La entrada del reconocedor se renormaliza por el
# lado corto, así que en una caja de vehículo completa las letras del rótulo
# quedan chicas por más que se agrande el recorte: subir la escala de 2x a 6x NO
# hace aparecer la marca, sólo la patente. Partirlo en bandas sí, porque cada
# banda entra con el lado corto ocupado por la letra.
#
# Medido sobre el patrullero de `iguazu/3/408/B` del 22/08, que salió con acta:
#
#     recorte entero, 2x .. 6x     ->  'AF9B9BV'    (sólo la patente)
#     banda, llevada a 736 px      ->  'POLICIA'    (exacto)
#
# ALTURA_DE_BANDA no es un número elegido a ojo: es la resolución de trabajo del
# motor, que renormaliza el lado corto a 736. Llevar la banda ahí con bicúbico da
# la MISMA imagen final que dejársela al motor, pero remuestreada mejor —él usa
# lineal—, y eso es la diferencia entre leer y no leer. Como la escala sale de
# dividir por el alto de la banda, se adapta sola al tamaño del vehículo: antes
# hacían falta dos escalas fijas para cubrir un vehículo lejano y uno cercano.
BANDAS = 3
ALTURA_DE_BANDA = 736

# LAS BANDAS SE MIRAN ESPEJADAS, Y SÓLO ESPEJADAS.
#
# Los vehículos de emergencia llevan el rótulo invertido en el capó justamente
# para que se lea derecho en el retrovisor del que va adelante. Sobre el
# patrullero, la lectura que da la marca es la espejada en los DOS frames; sin
# espejar, la mejor queda a 2 letras y no entra en la tolerancia.
#
# La banda en orientación normal se sacó por costo: son 3 llamadas de OCR por
# frame que en las dos marcas medidas -el patrullero y la ambulancia de la
# 000019- no aportaron NINGUNA lectura. La ambulancia se detecta por el recorte
# entero, que sigue estando y va en orientación normal.
#
# LO QUE ESTO DEJA AFUERA, dicho para que se pueda revisar: un rótulo escrito
# derecho, chico, que el recorte entero no alcance a resolver. No apareció en
# ninguno de los dos casos medidos, pero tampoco hay evidencia de que no exista.
# Si alguna vez un vehículo oficial se escapa con el rótulo derecho, ésta es la
# primera perilla a mover.
BANDAS_EN_ORIENTACION_NORMAL = False


@dataclass(frozen=True)
class Emergencia:
    """Qué se reconoció y en qué frames. Vacío significa que no hay marca.

    Dos niveles, y no pesan lo mismo. `terminos` son coincidencias: con una el
    caso va a revisión, con dos frames se cierra. `parecidos` son términos de
    los que el OCR leyó solo el principio —`AMBULAN`, `GENDARM`—: alcanzan para
    que lo mire una persona y nunca para cerrar nada solos.
    """

    terminos: set[str]
    frames: list[int]
    parecidos: set[str] = field(default_factory=set)
    frames_parecidos: list[int] = field(default_factory=list)

    def __bool__(self) -> bool:
        return bool(self.terminos or self.parecidos)


def normalizar(texto: str) -> str:
    """Mayúsculas, sin acentos y sin nada que no sea letra o dígito.

    Se sacan los espacios porque el detector de texto corta por renglón: la misma
    frase aparece como `MINISTERIO DE SALUD` o como `MINISTERIODE` y `SALUD` en
    cajas separadas, y comparar sin espacios hace que las dos formas coincidan.
    """
    sin_acentos = "".join(
        c for c in unicodedata.normalize("NFD", texto)
        if unicodedata.category(c) != "Mn"
    )
    return "".join(c for c in sin_acentos.upper() if c.isalnum())


def _distancia(a: str, b: str) -> int:
    """Distancia de edición: cuántas letras hay que cambiar para pasar de una a otra."""
    if len(a) < len(b):
        a, b = b, a
    previa = list(range(len(b) + 1))
    for i, ca in enumerate(a, start=1):
        actual = [i]
        for j, cb in enumerate(b, start=1):
            actual.append(min(
                previa[j] + 1,              # borrar
                actual[j - 1] + 1,          # insertar
                previa[j - 1] + (ca != cb),  # sustituir
            ))
        previa = actual
    return previa[-1]


def _tolerancia(termino: str) -> int:
    return min(TOPE_TOLERANCIA, len(termino) // LETRAS_POR_ERROR)


def _aparece(texto: str, termino: str) -> bool:
    """Si `termino` aparece en `texto`, admitiendo errores de lectura.

    Se recorre el texto con ventanas de largo parecido al del término. Los textos
    son de unas pocas decenas de caracteres, así que la fuerza bruta alcanza y
    evita una dependencia más.
    """
    if termino in texto:
        return True
    tolerancia = _tolerancia(termino)
    if tolerancia == 0:
        return False
    for largo in range(len(termino) - tolerancia, len(termino) + tolerancia + 1):
        if largo <= 0:
            continue
        for inicio in range(0, len(texto) - largo + 1):
            if _distancia(texto[inicio:inicio + largo], termino) <= tolerancia:
                return True
    return False


def _numero_corto_en(token: str, objetivo: str) -> bool:
    """Si un número corto como `911` está en el token, entero o pegado a letras.

    El OCR corta por renglón y a menudo devuelve dos renglones pegados:
    `Seguridad911`. Eso cuenta. Lo que NO cuenta es un dígito al lado —ahí el
    911 es parte de un teléfono, `4291-1234`— ni un token con forma de patente:
    `AB911CD` es una chapa, y una de cada mil las tiene.
    """
    if token == objetivo:
        return True
    if formato_valido(token):
        return False
    inicio = token.find(objetivo)
    while inicio != -1:
        antes = token[inicio - 1] if inicio > 0 else ""
        despues = token[inicio + len(objetivo):inicio + len(objetivo) + 1]
        if not antes.isdigit() and not despues.isdigit():
            return True
        inicio = token.find(objetivo, inicio + 1)
    return False


def cargar_vocabulario(ruta: Path | None = None) -> tuple[str, ...]:
    """El vocabulario del archivo de datos, o el de respaldo si no existe."""
    if ruta is None or not Path(ruta).exists():
        return VOCABULARIO_POR_DEFECTO
    datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    return tuple(datos.get("terminos") or VOCABULARIO_POR_DEFECTO)


def coincidencias(
    textos: list[str], vocabulario: tuple[str, ...] | None = None
) -> set[str]:
    """Qué términos del vocabulario aparecen en lo que el OCR leyó de un frame."""
    vocabulario = vocabulario or VOCABULARIO_POR_DEFECTO
    tokens = {normalizar(t) for t in textos}
    tokens.discard("")
    completo = "".join(normalizar(t) for t in textos)

    encontrados = set()
    for termino in vocabulario:
        objetivo = normalizar(termino)
        if not objetivo:
            continue
        if len(objetivo) < LARGO_MINIMO_PARA_DIFUSO:
            # Corto: sin tolerancia. Una sigla como `SAME` tiene que ser el token
            # entero; un número como `911` puede venir pegado a la palabra de al
            # lado, que es como el OCR devuelve dos renglones.
            if objetivo.isdigit():
                if any(_numero_corto_en(t, objetivo) for t in tokens):
                    encontrados.add(termino)
            elif objetivo in tokens:
                encontrados.add(termino)
        elif _aparece(completo, objetivo):
            encontrados.add(termino)
    return encontrados


# PALABRAS CORTADAS. Cuánto de un término tiene que haber leído el OCR para que
# cuente como "parecido": al menos 5 letras y el 60% del término.
#
# Es el modo de falla observado: el rótulo sale del recorte o lo corta el borde
# de una banda y queda `Urgencias9`, `AMBULAN`, `GENDARM`. Subir la tolerancia
# de letras no lo arregla y sale caro: con una letra más disparaban 16 de 59
# rótulos privados (`BOMBONES` como bombero, `FERRETERIA` como secretaría). La
# regla de cortada, medida sobre 68 privados, dispara en 3 —`URGENCIAS` de un
# plomero, `FISCAL` de un contador, `EMERGE` de una tienda— y pasa de 10 a 16
# las lecturas cortadas cubiertas sobre 18. Por eso un parecido sólo manda a
# revisión: esos tres van a costar una mirada, no un expediente cerrado.
LARGO_MINIMO_CORTADA = 5
FRACCION_MINIMA_CORTADA = 0.6


def parecidos(
    textos: list[str], vocabulario: tuple[str, ...] | None = None
) -> set[str]:
    """Términos de los que el OCR leyó sólo el principio, como token suelto.

    El token entero tiene que ser el comienzo del término, con la tolerancia
    normal sobre ese tramo. No se busca adentro de tokens más largos: `POLIC`
    suelto es una policía cortada; `POLICARBONATOS` es otra palabra.
    """
    vocabulario = vocabulario or VOCABULARIO_POR_DEFECTO
    tokens = {normalizar(t) for t in textos}
    tokens.discard("")
    encontrados = set()
    for termino in vocabulario:
        objetivo = normalizar(termino)
        if len(objetivo) <= LARGO_MINIMO_CORTADA:
            continue
        piso = max(LARGO_MINIMO_CORTADA,
                   math.ceil(FRACCION_MINIMA_CORTADA * len(objetivo)))
        for token in tokens:
            if not piso <= len(token) < len(objetivo):
                continue
            tramo = objetivo[:len(token)]
            if _distancia(token, tramo) <= _tolerancia(tramo):
                encontrados.add(termino)
                break
    return encontrados


def _votar(por_frame: dict[int, set[str]], minimo: int) -> tuple[set[str], list[int]]:
    cuenta: dict[str, list[int]] = {}
    for indice in sorted(por_frame):
        for termino in por_frame[indice]:
            cuenta.setdefault(termino, []).append(indice)
    confirmados = {t: fs for t, fs in cuenta.items() if len(fs) >= minimo}
    frames = sorted({f for fs in confirmados.values() for f in fs})
    return set(confirmados), frames


def hay_emergencia(
    textos_por_frame: dict[int, list[str]],
    vocabulario: tuple[str, ...] | None = None,
    minimo: int = FRAMES_MINIMOS,
) -> Emergencia:
    """Marca de emergencia sobre la ráfaga, votando entre frames."""
    por_frame = {
        indice: coincidencias(textos, vocabulario)
        for indice, textos in textos_por_frame.items()
    }
    # Un término que ya coincidió entero en ese frame no cuenta también como
    # parecido: sería contar dos veces la misma lectura.
    cortados_por_frame = {
        indice: parecidos(textos, vocabulario) - por_frame[indice]
        for indice, textos in textos_por_frame.items()
    }
    terminos, frames = _votar(por_frame, minimo)
    cortados, frames_cortados = _votar(cortados_por_frame, minimo)
    return Emergencia(
        terminos=terminos, frames=frames,
        parecidos=cortados - terminos, frames_parecidos=frames_cortados,
    )


def leer_rotulacion(imagenes, traza, frames_a_mirar: int = FRAMES_A_MIRAR) -> dict:
    """Pasa el OCR por el recorte del vehículo en sus frames de caja más grande."""
    import cv2

    from triage.overlay.ocr import motor

    ocr = motor()
    alto, ancho = next(iter(imagenes.values())).shape[:2]
    elegidas = sorted(traza.detecciones, key=lambda d: -d.area())[:frames_a_mirar]

    def leidos(imagen) -> list[str]:
        resultado, _ = ocr(imagen)
        return [t for _, t, _ in (resultado or [])]

    def vistas(recorte):
        """El recorte entero y sus bandas, a cada escala y en las dos manos."""
        # El entero a `ESCALA_RECORTE` va PRIMERO y sin tocar: es exactamente lo
        # que se miraba antes, asi que lo nuevo solo puede sumar lecturas. La
        # ambulancia de la 000019 se detecta por aca.
        yield cv2.resize(recorte, None, fx=ESCALA_RECORTE, fy=ESCALA_RECORTE,
                         interpolation=cv2.INTER_CUBIC)
        alto_rec = recorte.shape[0]
        for i in range(BANDAS):
            desde, hasta = alto_rec * i // BANDAS, alto_rec * (i + 1) // BANDAS
            banda = recorte[desde:hasta]
            if banda.size == 0:
                continue
            escala = ALTURA_DE_BANDA / banda.shape[0]
            grande = cv2.resize(banda, None, fx=escala, fy=escala,
                                interpolation=cv2.INTER_CUBIC)
            if BANDAS_EN_ORIENTACION_NORMAL:
                yield grande
            yield cv2.flip(grande, 1)

    textos: dict[int, list[str]] = {}
    for d in elegidas:
        x1, y1 = max(0, int(d.x1)), max(0, int(d.y1))
        x2, y2 = min(ancho, int(d.x2)), min(alto, int(d.y2))
        recorte = imagenes[d.frame][y1:y2, x1:x2]
        if recorte.size == 0:
            continue
        textos[d.frame] = [t for vista in vistas(recorte) for t in leidos(vista)]
    return textos


def detectar(imagenes, traza, vocabulario: tuple[str, ...] | None = None) -> Emergencia:
    """Lee la rotulación del vehículo y vota sobre los frames."""
    return hay_emergencia(leer_rotulacion(imagenes, traza), vocabulario)


def motivo(marca: Emergencia) -> str:
    cortadas = ", ".join(f'"{t}"' for t in sorted(marca.parecidos))
    if not marca.terminos:
        return (
            f"posible vehículo de emergencia: se leyó algo parecido a {cortadas} "
            f"—la palabra cortada— sobre el vehículo en los frames "
            f"{marca.frames_parecidos}. No alcanza para cerrar el caso: lo decide "
            f"una persona mirando la foto"
        )
    palabras = ", ".join(f'"{t}"' for t in sorted(marca.terminos))
    texto = (
        f"posible vehículo de emergencia: se leyó {palabras} sobre el vehículo en "
        f"los frames {marca.frames}. Una ambulancia no se multa, y si la lectura "
        f"fuera equivocada el caso igual necesita ojo humano"
    )
    if cortadas:
        texto += f". Además se leyó cortado {cortadas} en los frames {marca.frames_parecidos}"
    return texto
