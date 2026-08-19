"""Lectura del TIR de una ráfaga completa, combinando ambos lectores del overlay.

Dentro de un evento vale `TIR = timestamp − constante`, donde la constante es el
instante en que arrancó el rojo. No depende del intervalo entre capturas, que
varía de cámara en cámara.

De ahí sale lo que hace este módulo: el lector de TIR y el de fecha no fallan en
los mismos frames, así que donde falla uno se puede despejar con el otro. La
recuperación es exacta, no estimada — la constante se calcula con los frames
donde ambos lectores coinciden.

Sirve además para ordenar el tramo en amarillo, donde todos los frames valen
TIR 0.0 y no se pueden distinguir entre sí. El timestamp los separa.
"""

from dataclasses import dataclass

import threading

import numpy as np

from triage.overlay.ocr import (
    FechaIlegible,
    TIRIlegible,
    leer_fecha,
    leer_tir,
    ubicar_fecha,
    ubicar_tir,
)

# El overlay tiene resolución de décimas: una dispersión mayor entre las
# constantes calculadas no es redondeo, es una lectura equivocada.
TOLERANCIA = 0.05

# Cuantos frames se miran para ubicar el renglon del TIR de la camara.
MUESTRAS_PARA_UBICAR = 5

# Techo de plausibilidad para un TIR despejado por resta, en segundos.
#
# Las fases rojas medidas en este proyecto van de 75 a 88 segundos, asi que 200 da
# margen de sobra para una esquina mas lenta sin dejar pasar basura. Existe porque
# la constante T0 se apoya en la lectura de la FECHA, y en Berazategui ese renglon
# sale mal seguido: se leyo `18h 00min 30.6s` donde el overlay decia `18h 15min
# 13.8s`. Con la constante corrompida el despeje devolvia TIRs de cinco cifras
# —12523.6, 12525.0, 12290.0— y se aceptaban como validos, mientras frames de la
# misma rafaga leidos directo daban 56.4 y 57.6.
#
# La cota exacta por camara la aplica `_tir_imposible` mas arriba, con la duracion
# del rojo votada sobre la rafaga. Esta es la red gruesa, para que un valor absurdo
# no llegue nunca a competir con una lectura directa buena.
TIR_MAXIMO_PLAUSIBLE = 200.0


class RafagaIlegible(Exception):
    """No se pudo determinar el TIR de ningún frame de la ráfaga."""


@dataclass(frozen=True)
class LecturaFrame:
    indice: int
    tir: float
    instante: float | None      # segundos del día, cuando la fecha se pudo leer
    recuperado: bool            # True si el TIR salió por resta y no de su propia banda


def _constante(directas: dict[int, tuple[float, float]]) -> float | None:
    """Instante en que arrancó el rojo, según los frames con ambas lecturas.

    Solo cuentan los frames con TIR > 0. En amarillo el contador está clavado en
    0.0, así que `timestamp − 0` devuelve el timestamp crudo en vez de la
    constante, y como esos timestamps avanzan, incluirlos dispersa el resultado.
    Medido sobre una ráfaga real: los 40 frames en rojo daban 64526.0 exacto y los
    6 en amarillo daban 64525.0, .2, .4, .6, .8 y 64526.0.

    Se toma la MEDIANA, no el promedio, y no se exige que todos coincidan. El
    lector acierta 106 de 108 lecturas, así que de vez en cuando hay una mala;
    exigir unanimidad dejaba a la ráfaga entera sin despeje por una sola lectura
    equivocada. Con la mediana, la lectura mala queda en minoría y después se la
    reemplaza por el valor despejado.
    """
    valores = sorted(instante - tir for tir, instante in directas.values() if tir > 0)
    if not valores:
        return None
    mediana = valores[len(valores) // 2]
    # Con una sola lectura no hay consenso que valga: no hay con qué distinguir
    # una lectura buena de una mala, así que se acepta pero sin poder verificarla.
    de_acuerdo = [v for v in valores if abs(v - mediana) <= TOLERANCIA]
    if len(valores) >= 3 and len(de_acuerdo) * 2 <= len(valores):
        return None    # ni la mitad coincide: la ráfaga no es confiable
    return sum(de_acuerdo) / len(de_acuerdo)


def _ventana(instantes, constante: float | None) -> float:
    """Cuanto abarca la rafaga, en segundos, segun los timestamps creibles.

    Es la cota de cuanto puede preceder un frame al arranque del rojo: mas que eso
    y el timestamp no es de esta rafaga.

    Se mide SOLO sobre los timestamps que caen cerca de la constante. Tomando
    todos, un timestamp corrompido inflaba la ventana que justamente tenia que
    atraparlo: un error de novecientos segundos daba una ventana de mil, y despues
    cualquier disparate entraba comodo.
    """
    if constante is None:
        return 0.0
    creibles = [
        t for t in instantes
        if -TIR_MAXIMO_PLAUSIBLE <= t - constante <= TIR_MAXIMO_PLAUSIBLE
    ]
    return max(creibles) - min(creibles) if creibles else 0.0


def despejar(instante: float, constante: float, ventana: float) -> float | None:
    """El TIR de un frame a partir de su timestamp, o None si no es plausible.

    Una resta NEGATIVA tiene dos significados opuestos y hay que separarlos:

    - Chica: el frame es anterior al rojo. La rafaga empieza antes, capturando la
      aproximacion durante el amarillo, y ahi el contador esta clavado en 0.0. Ese
      0.0 es el valor correcto, no una correccion de conveniencia.
    - Enorme: el timestamp se leyo mal. Pasa en Berazategui, donde el renglon de la
      fecha sale como las 18h 00min 30.6s en vez de las 18h 15min 13.8s:
      novecientos segundos de error.

    Los separa `ventana`, que es cuanto dura la propia rafaga. Un frame no puede
    preceder al arranque del rojo por mas tiempo del que abarca la rafaga entera,
    porque entonces no seria de esta rafaga. La cota sale del dato y no de una
    constante elegida a dedo.

    Devolver 0.0 en el segundo caso seria lo peor que puede hacer este sistema:
    0.0 significa que cruzo en amarillo, o sea que NO corresponde multa, y un
    timestamp mal leido terminaria absolviendo una infraccion en silencio.
    """
    tir = round(instante - constante, 1)
    if tir > TIR_MAXIMO_PLAUSIBLE:
        return None
    if tir < 0:
        return 0.0 if -tir <= ventana + TOLERANCIA else None
    return tir


_ubicaciones: dict[str, tuple] = {}
_candado_ubicaciones = threading.Lock()


def olvidar_ubicacion(camara: str) -> None:
    """Descarta la ubicacion guardada de una camara. Para tests y reencuadres."""
    with _candado_ubicaciones:
        _ubicaciones.pop(camara, None)


def _ubicaciones_de(camara: str | None, muestra: list) -> tuple:
    """Donde caen el renglon del TIR y el de la fecha en esta camara.

    Ubicar cuesta el 70% del OCR de la rafaga —usa el DETECTOR de texto, que sale
    diez veces mas caro que el reconocedor— y da lo mismo en todas las rafagas de
    la misma camara, porque el overlay esta quemado en una posicion fija. Se
    calcula una vez por camara y se reusa.

    Sin `camara` no se cachea: es el caso de los scripts y los tests, que pasan
    imagenes sueltas sin identidad.
    """
    if camara is None:
        return ubicar_tir(muestra), ubicar_fecha(muestra)
    with _candado_ubicaciones:
        if camara not in _ubicaciones:
            _ubicaciones[camara] = (ubicar_tir(muestra), ubicar_fecha(muestra))
        return _ubicaciones[camara]


def _leer_bandas(imagenes, ubicacion, ubicacion_fecha) -> tuple[dict, dict]:
    """El TIR y el instante de cada frame, salteando los que no se dejan leer."""
    tir_directo: dict[int, float] = {}
    instantes: dict[int, float] = {}
    for indice, imagen in sorted(imagenes.items()):
        try:
            tir_directo[indice] = leer_tir(imagen, ubicacion)
        except TIRIlegible:
            pass
        try:
            instantes[indice] = leer_fecha(imagen, ubicacion_fecha).segundos_del_dia()
        except FechaIlegible:
            pass
    return tir_directo, instantes


def leer_rafaga(
    imagenes: dict[int, np.ndarray], camara: str | None = None
) -> list[LecturaFrame]:
    """Devuelve el TIR de cada frame que se haya podido determinar, ordenado.

    Los frames cuyo TIR no se pudo leer ni recuperar quedan fuera: el llamador
    decide si eso alcanza para emitir un veredicto o si el caso va a REVISION.

    `camara` habilita el cacheo de la ubicacion del overlay, que es lo mas caro de
    la lectura y no cambia entre rafagas de la misma esquina.
    """
    # Se ubica el renglon del TIR una vez para toda la rafaga. La posicion del
    # overlay cambia de camara en camara —hay cien pixeles de diferencia entre
    # dos camaras medidas— y con ventana fija una de cada seis fallaba entera.
    # Se muestrea a lo largo de la rafaga, no del principio: el TIR crece, y con
    # frames del comienzo la ventana quedaria angosta para los valores del final.
    orden = sorted(imagenes)
    paso = max(1, len(orden) // MUESTRAS_PARA_UBICAR)
    muestra = [imagenes[i] for i in orden[::paso]]
    ubicacion, ubicacion_fecha = _ubicaciones_de(camara, muestra)
    tir_directo, instantes = _leer_bandas(imagenes, ubicacion, ubicacion_fecha)

    # La ubicacion guardada dejo de servir: la camara se reencuadro, o se movio.
    # Sin este reintento, una camara tocada quedaria ilegible hasta que alguien
    # reiniciara el servicio, y el sintoma seria "todas las rafagas de esta esquina
    # van a revision" sin ninguna pista de por que.
    if not tir_directo and not instantes and camara is not None:
        olvidar_ubicacion(camara)
        ubicacion, ubicacion_fecha = _ubicaciones_de(camara, muestra)
        tir_directo, instantes = _leer_bandas(imagenes, ubicacion, ubicacion_fecha)

    ambas = {
        i: (tir_directo[i], instantes[i]) for i in tir_directo if i in instantes
    }
    constante = _constante(ambas)
    ventana = _ventana(instantes.values(), constante)

    lecturas: list[LecturaFrame] = []
    for indice in sorted(imagenes):
        instante = instantes.get(indice)
        directo = tir_directo.get(indice)
        # Una lectura directa que contradice la constante del evento es una lectura
        # mala: la constante la sostienen muchos frames y ella uno solo. Se
        # descarta y se deja que el despeje la reponga.
        despejado = (
            despejar(instante, constante, ventana)
            if constante is not None and instante is not None
            else None
        )
        # Una lectura directa que contradice la constante del evento es una lectura
        # mala: la constante la sostienen muchos frames y ella uno solo. Se
        # descarta y se deja que el despeje la reponga. Si el despeje tampoco da
        # algo plausible, el frame queda sin determinar, que es la respuesta
        # honesta: nunca se conserva un valor que ya se sabe equivocado.
        if (
            directo is not None
            and constante is not None
            and instante is not None
            and directo > 0
            and abs(instante - directo - constante) > TOLERANCIA
        ):
            directo = None
        if directo is not None:
            lecturas.append(LecturaFrame(indice, directo, instante, recuperado=False))
        elif despejado is not None:
            lecturas.append(LecturaFrame(indice, despejado, instante, recuperado=True))

    if not lecturas:
        raise RafagaIlegible(
            "no se pudo leer el TIR de ningún frame, ni directamente ni por timestamp"
        )
    return lecturas


def ordenar_temporalmente(lecturas: list[LecturaFrame]) -> list[LecturaFrame]:
    """Ordena por tiempo real, no por índice de archivo.

    Ordena por TIR y desempata por timestamp, en ese orden. El TIR es el reloj
    corrido desde que arrancó el rojo, así que crece con el tiempo y ordena solo
    todo el tramo rojo. Donde no alcanza es en el amarillo: ahí el contador está
    clavado en 0.0 y todos los frames empatan, justo donde `fotoVideoDesde` tiene
    que elegir el primero. El timestamp los separa.

    El orden inverso —timestamp primero— parece equivalente y no lo es: manda al
    final del listado los frames con TIR leído pero sin fecha, aunque su TIR los
    ubique claramente al principio. Usar el TIR como clave principal los coloca
    bien y deja el timestamp para lo único que él resuelve.
    """
    return sorted(
        lecturas,
        key=lambda l: (
            l.tir,
            l.instante if l.instante is not None else float("inf"),
            l.indice,
        ),
    )
