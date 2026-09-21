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

import os
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, replace
from enum import StrEnum

import cv2

from triage.chapa import Detector, buscar, recortes
from triage.patente import Deteccion, ResultadoPatente, leer_patente
from triage.patente_local import SCORE_OBJETIVO, resolver, tiene_ambiguos


class Causa(StrEnum):
    """Por que no se cargo la patente. Tipada, porque de esto cuelga una accion
    irreversible.

    `Dominio.motivo` es la prosa que lee el operador y sigue existiendo. Lo que no
    se puede es RAMIFICAR sobre prosa: anular un caso segun si una frase contiene
    tal palabra es fragil por construccion, y lo que esta del otro lado es cerrar
    un expediente sin vuelta.
    """

    OK = "OK"                        # se leyo y se puede cargar
    SIN_DETECTOR = "SIN_DETECTOR"    # faltan las variables ROBOFLOW_*
    SIN_TOKEN = "SIN_TOKEN"          # falta PLATE_RECOGNIZER_TOKEN
    SIN_RECORTE = "SIN_RECORTE"      # la ventana quedo vacia o no se pudo codificar
    SIN_CUOTA = "SIN_CUOTA"          # 429, 500 o error de red en alguna lectura
    SIN_DETECCION = "SIN_DETECCION"  # no llegamos a preguntarle al detector
    SIN_CHAPA = "SIN_CHAPA"          # el detector no la ubico en ningun frame
    SIN_LECTURA = "SIN_LECTURA"      # chapa ubicada, ninguna lectura con formato
    LECTURA_FLOJA = "LECTURA_FLOJA"  # formato valido, confianza insuficiente
    DISCREPANCIA = "DISCREPANCIA"    # dos textos empatados en apoyo
    REMOLQUE = "REMOLQUE"            # dos chapas en el mismo vehiculo: uno arriba de otro


# LAS UNICAS DOS CAUSAS QUE HABILITAN ANULAR LA RAFAGA.
#
# Se escribe como conjunto explicito y no como "todo lo que no sea OK" a proposito:
# con la forma negativa, una causa agregada manana empezaria a cerrar expedientes
# sin que nadie lo haya decidido. Las dos que estan son las unicas donde la API
# efectivamente MIRO la imagen y lo que hay para decir es que la chapa no se lee.
CAUSAS_QUE_ANULAN = frozenset({Causa.SIN_CHAPA, Causa.SIN_LECTURA})

# CUANTOS RECORTES SE LEEN. Era 5, y ademas se cortaba al primer acierto.
#
# Con 50.000 lecturas al mes ese ahorro no compra nada y cuesta la votacion: la
# confirmacion de una letra ambigua sale de cuantos frames coinciden, asi que
# cortar apenas una lectura alcanza es quedarse sin el dato con el que se decide.
#
# El techo existe solo para acotar una rafaga patologica, no como politica: a ~20
# recortes por vehiculo la cuota da para unos 2.500 vehiculos mensuales.
FRAMES_POR_DEFECTO = 24

# CUANTAS LECTURAS COINCIDENTES ALCANZAN PARA DEJAR DE LEER.
#
# Sacar el corte al primer acierto fue correcto: la confirmacion de una letra
# ambigua sale de cuantos frames coinciden, y cortando en la primera lectura no
# quedaba con que votar. Pero seguir leyendo DESPUES de que un texto junto el
# apoyo que se le va a exigir no agrega nada -el ganador ya esta y ninguna lectura
# posterior lo mueve-, y cada llamada de mas es cuota y es latencia.
#
# Medido sobre 56 vehiculos de las rafagas del 22 y 23/08: 710 llamadas para 133
# lecturas utiles. El 81% volvio vacio. Las buenas se concentran al principio del
# orden -que `recortes` ya ordena por calidad-: el primer acierto de cada vehiculo
# cae en la mediana del intento 1, y del intento 8 en adelante sale solo el 17%.
#
# DOS Y NO TRES. Estaba en tres con el argumento de que dos iguales es lo que
# exige `resolver` para confirmar una letra ambigua, y que cortar en dos dejaba a
# la confirmacion sin margen ante una tercera discrepante. Ese margen resulto no
# comprar nada y costar un cuarto de la cuota.
#
# Medido el 30/08 sobre 1645 vehiculos, apoyo 3 contra apoyo 2 con el mismo techo:
#
#     apoyo 3 -> 5.44 llamadas/vehiculo   85% con patente   54% con apoyo>=2
#     apoyo 2 -> 4.00 llamadas/vehiculo   85% con patente   54% con apoyo>=2
#
# Identico en los tres indicadores, 26% menos de llamadas. Tiene sentido: el
# sistema nunca necesita mas de DOS lecturas coincidentes, porque eso es
# exactamente lo que `resolver` pide.
APOYO_SUFICIENTE = 2

# CON EL APOYO EMPATADO Y UNA LETRA AMBIGUA EN JUEGO, GANA LA DE MAYOR SCORE.
#
# Hasta el 16/09 desempataba solo una BRECHA de 0.05 o mas, y lo demas iba a
# revision con "discrepan en una letra que el formato no desempata". El operador
# pidio cargar la de mayor porcentaje. Lo que se acepta con eso, medido sobre los
# 53 vehiculos con apoyo empatado del 22-23/08: 21 tenian brecha < 0.05, como
# `AH008OQ` 0.969 contra `AH008OO` 0.964, donde `Q` contra `O` es medio punto.
# Volver a la regla vieja es poner MARGEN_QUE_DESEMPATA en 0.05.
#
# Un empate EXACTO de score sigue yendo a revision: ahi no hay mayor.
#
# El piso de 0.80 es aparte y se mantiene: dice que la mejor sea buena, no solo
# mejor. Y el desempate NO saltea `resolver`: entra como la confirmacion de la
# letra ambigua, asi que el formato y la confianza se siguen exigiendo igual.
MARGEN_QUE_DESEMPATA = 0.0
SCORE_PARA_DESEMPATAR = 0.80

# Cuantas lecturas pueden estar en vuelo a la vez. No acelera mas alla del limite
# de tasa -el limitador serializa a 8 por segundo igual-; lo que evita es abrir 24
# sockets para que 16 se queden esperando turno.
HILOS_MAXIMOS = 8

# En cuantos frames tienen que verse dos chapas en el mismo vehiculo para tratarlo
# como remolque. `buscar` se detiene a las OBSERVACIONES_SUFICIENTES (2) chapas
# vistas, asi que dos es tambien el maximo alcanzable en el caso normal.
FRAMES_PARA_REMOLQUE = 2


def frames_a_leer() -> int:
    # Un valor no positivo no se respeta: con `0` el corte deja la lista vacia y el
    # caso sale con "no se pudo codificar el recorte", que apunta al lugar
    # equivocado; con un negativo, `trozos[:-3]` DESCARTA los ultimos tres en vez de
    # capar. En los dos casos la config estaria decidiendo algo que no quiso decir.
    try:
        techo = int(os.environ.get("PLATE_RECOGNIZER_FRAMES", FRAMES_POR_DEFECTO))
    except ValueError:
        return FRAMES_POR_DEFECTO
    return techo if techo > 0 else FRAMES_POR_DEFECTO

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
    # Por que no se cargo, para que se pueda decidir sobre eso. Ver `Causa`.
    causa: Causa = Causa.OK


def _gana_por_margen(score_ganador: float, score_rival: float) -> bool:
    """Si la lectura ganadora le saca al rival una diferencia que decide sola.

    Estricto sobre el rival: con margen 0, un empate exacto no gana.
    """
    return (
        score_ganador >= SCORE_PARA_DESEMPATAR
        and score_ganador > score_rival
        and score_ganador - score_rival >= MARGEN_QUE_DESEMPATA
    )


def decidir(intentadas: list[tuple[int, ResultadoPatente]]) -> Dominio:
    """Que patente sale de varias lecturas de la misma chapa, en frames distintos.

    VOTA POR APOYO, no por score de una sola lectura. Cada frame es una imagen
    distinta del mismo objeto, asi que cuantos frames leyeron lo mismo es
    evidencia de otra clase que cuanta confianza declaro el lector en uno.

    Antes decidia el score y la discrepancia era binaria: dos textos distintos
    mandaban el caso a revision sin mirar el respaldo de cada uno. Con el plan
    nuevo se leen todos los recortes, asi que cinco frames que dicen `ADD123`
    contra uno que dice `AOD123` dejan de ser un empate.

    El score no desaparece: desempata entre textos con el mismo apoyo, y sigue
    siendo la condicion de confianza que aplica `patente_local.resolver`.

    Una lectura sin formato valido no cuenta como desacuerdo: es ausencia de
    evidencia, no evidencia en contra. Tratarla como contradiccion tiraba lecturas
    correctas.
    """
    validas = [(f, l) for f, l in intentadas if l.formato_valido and l.texto]
    if not validas:
        # SIN_CUOTA GANA. Basta una lectura que no llego a salir para que no conste
        # que la chapa no se lee: pudo ser justo el frame donde se veia, y de esta
        # causa cuelga cerrar el expediente o devolverlo a la cola.
        if any(l.sin_cuota for _f, l in intentadas):
            return Dominio(
                texto=None,
                motivo=(
                    "no se pudo leer la chapa: alguna de las llamadas a "
                    "PlateRecognizer no llego a salir (limite de tasa o red)"
                ),
                causa=Causa.SIN_CUOTA,
            )
        return Dominio(
            texto=None,
            motivo="no se leyo ninguna patente con formato argentino en la chapa",
            causa=Causa.SIN_LECTURA,
        )

    apoyos = Counter(l.texto for _f, l in validas)
    # El mejor frame de cada texto: el de mayor score. Es el que va al acta, porque
    # de ahi se recorta la chapa.
    mejor_de = {}
    for f, l in validas:
        if l.texto not in mejor_de or l.score > mejor_de[l.texto][1]:
            mejor_de[l.texto] = (f, l.score)

    # Desempata primero el apoyo y despues el score. Si dos textos empatan en los
    # dos, decide el orden de aparicion: `sorted` es estable y `Counter` conserva
    # el orden de primera aparicion, asi que gana el que se leyo antes. Es
    # redundante a proposito —dos corridas del mismo caso tienen que producir el
    # mismo registro— y ademas ese ganador no se carga solo: con apoyo empatado la
    # rama de abajo lo manda a DISCREPANCIA.
    orden = sorted(apoyos, key=lambda t: (apoyos[t], mejor_de[t][1]), reverse=True)
    ganador = orden[0]
    frame, score = mejor_de[ganador]

    # La segunda opinion sobre una letra ambigua sale del APOYO MEDIDO y no de
    # "otra lectura cualquiera": si dos frames leyeron lo mismo, eso ES la
    # confirmacion independiente que pide `resolver`.
    segunda = None
    if tiene_ambiguos(ganador):
        # UN EMPATE EN APOYO NO ES CONFIRMACION.
        #
        # `apoyos[ganador] >= 2` se leia como "otro frame lo confirma", y con cinco
        # lecturas y corte al primer acierto casi siempre lo era. Leyendo hasta 24
        # -y con 22 de esas saliendo de la ventana propagada y no de frames donde el
        # detector vio la chapa- un empate 2-2 o 3-3 es corriente, y ahi el ganador
        # salio del score de UNA lectura: justo el criterio que `resolver` se niega
        # a usar para desempatar una letra ambigua.
        hay_empate = len(orden) > 1 and apoyos[orden[1]] == apoyos[ganador]
        if apoyos[ganador] >= 2 and not hay_empate:
            segunda = ganador
        elif hay_empate and _gana_por_margen(score, mejor_de[orden[1]][1]):
            # El apoyo empata pero la confianza no: la brecha es la que confirma.
            segunda = ganador
        elif len(orden) > 1:
            segunda = orden[1]

    final = resolver(principal=ganador, segunda=segunda, score=score)

    if final.texto:
        return Dominio(
            texto=final.texto, score=score, confiable=True, frame=frame,
            causa=Causa.OK,
        )
    if segunda and segunda != ganador:
        # Los dos textos tienen el mismo apoyo y el score no los separa: empate
        # exacto, o la mejor por debajo del piso. Van las dos a la vista.
        return Dominio(
            texto=None,
            score=score,
            motivo=(
                f"un frame leyo {ganador} y otro {segunda}: discrepan en una "
                f"letra que el formato no desempata"
            ),
            frame=frame,
            causa=Causa.DISCREPANCIA,
        )
    return Dominio(
        texto=ganador,
        score=score,
        motivo=(
            f"la mejor lectura de la chapa fue {ganador} con "
            f"{score:.2f} de confianza, por debajo de lo que se exige "
            f"para cargarla sola ({SCORE_OBJETIVO:.2f})"
        ),
        frame=frame,
        causa=Causa.LECTURA_FLOJA,
    )


def _hay_apoyo_suficiente(intentadas: list[tuple[int, "ResultadoPatente"]]) -> bool:
    """Si algun texto ya junto `APOYO_SUFICIENTE` lecturas coincidentes.

    Se cuenta sobre las MISMAS lecturas que va a contar `decidir` -formato valido
    y texto no vacio-, para que el corte no pueda dejar afuera evidencia que la
    decision si iba a usar.
    """
    validas = Counter(
        l.texto for _f, l in intentadas if l.formato_valido and l.texto
    )
    return bool(validas) and max(validas.values()) >= APOYO_SUFICIENTE


def leer_dominio(
    imagenes, traza, api_key: str, detector: Detector, client,
    preferido=None, limitador=None,
) -> Dominio:
    """Ubica la chapa del infractor, la lee en todos sus frames, hasta el techo de
    `frames_a_leer()`, y decide.

    `preferido` es normalmente `foto1`, el frame del acta. Desempata entre los
    frames donde el detector vio la chapa; no manda sobre ellos.

    Las lecturas salen en paralelo porque el plan permite 8 por segundo y son
    independientes entre si: cada una es una imagen distinta de la misma chapa. El
    limitador es el que las espacia; el pool solo evita que se hagan de a una.

    Que falle la lectura nunca tumba el analisis del semaforo: el caso sale a
    revision —o se anula, segun la causa— y el operador ve el motivo.
    """
    if not detector:
        return Dominio(
            texto=None,
            motivo=(
                "falta configurar el detector de chapas (variables ROBOFLOW_*): sin "
                "el, la patente saldria de leer el frame entero y puede ser la del "
                "vehiculo de al lado"
            ),
            causa=Causa.SIN_DETECTOR,
        )
    if not api_key:
        # El chequeo vivia en `veredicto.py`. Se muda aca porque es la misma
        # condicion que la del detector —falta una credencial nuestra— y tenerlas
        # juntas es lo que hace que las dos produzcan una causa que no anula.
        return Dominio(
            texto=None,
            motivo=(
                "falta el token de PlateRecognizer (variable "
                "PLATE_RECOGNIZER_TOKEN): el overlay se leyó bien, pero no se "
                "puede reconocer la patente"
            ),
            causa=Causa.SIN_TOKEN,
        )

    busqueda = buscar(imagenes, traza, detector, client)
    # UN VEHICULO REMOLCADO NO SE MULTA. Dos chapas dentro de la misma caja, en
    # mas de un frame, es una grua con un auto encima o un camion mosquito: la
    # chapa que mejor se lee es casi siempre la del que va arriba, y ese no
    # maneja nadie. Se pide en dos frames para que una deteccion espuria de un
    # frame no mande el caso a revision. Antes de leer, porque leer gasta cuota
    # y lo que salga no se va a usar.
    # O UNA SOLA VEZ, si ademas la chapa elegida cayo alta en la caja: las dos
    # pistas juntas no describen a ningun vehiculo normal (ver chapa.py).
    if (busqueda.con_dos_chapas >= FRAMES_PARA_REMOLQUE
            or busqueda.con_dos_chapas_y_alta >= 1):
        return Dominio(
            texto=None,
            motivo=(
                f"el detector vio dos chapas dentro del mismo vehiculo en "
                f"{busqueda.con_dos_chapas} frames: parece un vehiculo remolcado "
                f"o transportado, y al remolcado no se lo multa"
            ),
            ventana=busqueda.ubicacion.ventana if busqueda.ubicacion else None,
            causa=Causa.REMOLQUE,
        )
    if busqueda.ubicacion is None:
        if not busqueda.miramos:
            # CAUSA PROPIA Y NO SIN_CUOTA, aunque las dos signifiquen "no llegamos
            # a mirar" y ninguna de las dos anule. Son dos APIs distintas: la
            # cuota es de PlateRecognizer y esto es el detector de Roboflow, asi
            # que reusar SIN_CUOTA le mostraria al operador -y le dejaria escrito
            # al caso archivado- un motivo que apunta al servicio equivocado.
            # Cuando el token de Roboflow venza, lo que hace falta es que el
            # registro diga eso y no "limite de tasa".
            return Dominio(
                texto=None,
                motivo=(
                    "no se pudo consultar al detector de chapas: alguna de las "
                    "llamadas no llego a salir, o el vehiculo nunca aparecio "
                    "entero en el cuadro"
                ),
                causa=Causa.SIN_DETECCION,
            )
        return Dominio(
            texto=None,
            motivo="el detector no ubico la chapa en ningun frame del vehiculo",
            causa=Causa.SIN_CHAPA,
        )
    ubicacion = busqueda.ubicacion

    trozos = recortes(
        imagenes, traza, ubicacion.ventana, ubicacion.frames, preferido
    )
    if not trozos:
        return Dominio(texto=None, motivo="la ventana de la chapa quedo vacia",
                       causa=Causa.SIN_RECORTE)

    elegidos = []
    for frame, trozo in trozos[: frames_a_leer()]:
        ok, buf = cv2.imencode(".jpg", ampliar(trozo))
        if ok:
            elegidos.append((frame, buf.tobytes()))

    if not elegidos:
        return Dominio(
            texto=None,
            motivo="no se pudo codificar el recorte de la chapa",
            ventana=ubicacion.ventana,
            causa=Causa.SIN_RECORTE,
        )

    def leer(par):
        frame, jpg = par
        return frame, leer_patente(
            jpg, api_key=api_key, client=client, limitador=limitador
        )

    # SE LEE POR TANDAS Y SE CORTA CUANDO YA HAY APOYO.
    #
    # De una sola tanda con todo, el vehiculo cuya chapa se lee al primer intento
    # gastaba el techo entero igual. Con tandas, el caso facil sale en una y el
    # dificil sigue leyendo como antes.
    #
    # La tanda mide `APOYO_SUFICIENTE` porque es el minimo con el que se puede
    # terminar: pedir menos garantiza una segunda vuelta y pedir mas gasta de mas
    # en el caso facil, que es el comun.
    #
    # `map` conserva el orden de entrada y las tandas van en orden, asi que las
    # lecturas se archivan en orden de frame aunque terminen desordenadas. Dos
    # corridas del mismo caso tienen que producir el mismo registro.
    #
    # El pool se capa en HILOS_MAXIMOS: el limitador ya serializa a 8 por segundo,
    # asi que mas hilos que eso no acelera nada y abre sockets de mas.
    intentadas: list[tuple[int, ResultadoPatente]] = []
    for desde in range(0, len(elegidos), APOYO_SUFICIENTE):
        tanda = elegidos[desde : desde + APOYO_SUFICIENTE]
        hilos = min(len(tanda), HILOS_MAXIMOS)
        with ThreadPoolExecutor(max_workers=hilos) as pool:
            intentadas += list(pool.map(leer, tanda))
        if _hay_apoyo_suficiente(intentadas):
            break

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
