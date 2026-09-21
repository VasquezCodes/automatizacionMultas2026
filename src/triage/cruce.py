"""Quién cruzó la senda peatonal y cuándo.

La regla, en tres puntos:

1. El semáforo tiene que estar en rojo.
2. Tiene que aparecer algún vehículo.
3. Un vehículo es candidato si cruza la línea de entrada de la senda Y algún
   tramo de la polilínea de salida. Cruzar las dos cosas es lo que distingue un
   cruce real de un roce, de un vehículo que se detuvo sobre la senda, o de un
   error de calibración — sin necesidad de una tolerancia en píxeles.

   La salida es una polilínea y no un solo tramo porque de una bocacalle se sale
   por más de un lado: el que cruza en rojo y dobla no atraviesa el borde lejano.

4. Y tiene que cruzar EN EL SENTIDO DE CIRCULACIÓN. El que viene de mano
   contraria no comete la infracción, y pasaba los dos filtros anteriores por dos
   motivos que se suman: `_cruzo` compara contra el lado donde arrancó la traza,
   así que un cambio de lado cuenta igual venga del derecho o de frente; y la
   referencia de la SALIDA sale también de la primera detección, así que el que
   viene de frente ya nació del otro lado y en el mismo frame en que entra ya
   figura como que salió. La firma es `c_inicio == c_fin`.

   El sentido NO se calibra: la polilínea de salida está aguas abajo por
   definición, así que de qué lado cae dice para dónde se circula. En las 95
   cámaras ya marcadas la salida queda entera de un solo lado, o sea que el signo
   nunca es ambiguo y no hace falta un clic más.

   Visto el 22/08 en `iguazu/3/408/B`: la ráfaga salió con tres actas y dos eran
   de mano contraria —una camioneta de policía y un Gol, las dos leídas de la
   chapa DELANTERA—.

Las líneas son TRAMOS, no rectas infinitas: el cruce solo cuenta si ocurre entre
los dos puntos que se marcaron. Sin eso, un vehículo que anda a cien metros
avenida arriba cruza la prolongación de la línea y queda marcado como infractor.

La posición del vehículo se mide por sus RUEDAS: el punto inferior de la caja. Es
la única parte que está sobre el asfalto, igual que las líneas, así que la
comparación es geométricamente válida.

El borde SUPERIOR de la caja no sirve, aunque parezca el "frente" en vista
trasera. Es el techo proyectado en la imagen, y se adelanta tanto más cuanto más
grande y más cerca de la cámara esté el vehículo. Dos casos medidos: un auto
DETENIDO antes de la senda tenía ese borde 15 px pasado con las ruedas todavía a
400 px, y un camión aparecía en cuadro con el techo del acoplado ya pasado cuando
le faltaban metros.
"""

import math
from dataclasses import dataclass, field

from triage.camaras import LineaDetencion
from triage.dominio import Cruce, Visibilidad
from triage.vehiculos import Deteccion, Traza


@dataclass(frozen=True)
class SinSalida:
    """Por qué no se vio al vehículo cruzar la salida marcada.

    Son DOS cosas distintas y piden arreglos distintos. Medido el 20/09 sobre
    las 395 revisiones archivadas con "se perdió el seguimiento": en
    `pocito/812/B`, 129 de 141 trazas llegaban al ÚLTIMO frame de la ráfaga. El
    vehículo no se perdió: siguió andando y nunca cruzó la salida, marcada a
    432 px de la línea, donde ya mide 45 px. Eso es calibración. La traza que
    se corta con la ráfaga en curso es detección o seguimiento.

    `hasta_la_salida` es a cuántos px del tramo de salida más cercano quedaron
    las ruedas en la última detección. Positivo si todavía no llegó; negativo
    si ya pasó la recta pero por fuera del tramo marcado, que es la firma de
    un tramo corto. Es el dato con que se recalibra.
    """
    frame: int
    llego_al_final: bool
    hasta_la_salida: float

    def motivo(self) -> str:
        px = abs(self.hasta_la_salida)
        donde = (
            f"a {px:.0f} px de la salida marcada" if self.hasta_la_salida >= 0
            else f"ya {px:.0f} px más allá de la prolongación de la salida marcada, "
                 f"fuera del tramo"
        )
        if self.llego_al_final:
            return (
                f"la ráfaga terminó sin que cruzara la salida marcada: en el frame "
                f"{self.frame}, el último, todavía estaba {donde}"
            )
        return (
            f"el seguimiento se cortó en el frame {self.frame} con la ráfaga todavía "
            f"en curso, {donde}"
        )


@dataclass(frozen=True)
class Infractor:
    """Un vehículo que cruzó la línea de detención, con su cruce y su visibilidad.

    `salida_confirmada` dice si además se lo vio despejar la bocacalle. Cuando es
    False, el vehículo cruzó la entrada y no se lo vio cruzar ningún tramo de
    salida; `sin_salida` dice por qué. El caso no se puede descartar ni multar
    solo, va a revisión humana.
    """

    traza: Traza
    cruce: Cruce
    visibilidad: Visibilidad
    salida_confirmada: bool = True
    sin_salida: SinSalida | None = None
    # Qué parte del vehículo se estima ya sobre la senda en cada frame en que se
    # lo detectó, de 0 a 1. Ver `fraccion_pasada`. Se archiva con el caso para
    # poder ajustar el umbral mirando actas reales.
    pasada: dict[int, float] = field(default_factory=dict)


def _cruzo(linea: LineaDetencion, punto: tuple[float, float], referencia: float) -> bool:
    """True si el punto está del lado opuesto a la referencia inicial."""
    return (linea.lado(punto) * referencia) < 0


def _primer_frame_cruzando(
    traza: Traza, linea: LineaDetencion, desde: int | None = None
) -> int | None:
    """Frame en que las ruedas del vehículo pasan al otro lado de la línea.

    `desde` acota que frames se pueden REPORTAR, no de dónde sale la referencia.
    La referencia sigue saliendo de la primera detección de la traza, que es de
    dónde venía el vehículo: tomarla en `desde` rompería el caso en que la línea
    de salida está tan cerca de la de entrada que el vehículo pasa las dos entre
    dos frames consecutivos, y ahí ya estaría del otro lado al llegar a `desde`.
    """
    frame, _previo = _cruce_acotado(traza, linea, desde)
    return frame


def _cruce_acotado(
    traza: Traza, linea: LineaDetencion, desde: int | None = None
) -> tuple[int | None, int | None]:
    """El frame del cruce y el último en que todavía estaba de este lado.

    Los dos juntos ACOTAN el cruce: ocurrió entre uno y otro. Con `c_inicio` solo
    no alcanza para afirmar cuándo fue, porque entre dos frames pasan décimas.

    El segundo es `None` cuando el vehículo aparece ya cruzando —ahí no hay nada
    que acote por abajo— y también cuando cruza en su primera detección.
    """
    detecciones = traza.detecciones
    if not detecciones:
        return None, None
    referencia = linea.lado(detecciones[0].centro_inferior())
    if referencia == 0:
        return detecciones[0].frame, None
    previo = None
    for d in detecciones:
        if desde is not None and d.frame < desde:
            continue
        punto = d.centro_inferior()
        if _cruzo(linea, punto, referencia) and linea.dentro_del_tramo(punto):
            return d.frame, previo
        previo = d.frame
    return None, None


# QUÉ PARTE DE LA CAJA ES LARGO SOBRE EL ASFALTO.
#
# La caja de un vehículo visto de atrás y desde arriba suma dos cosas: su largo
# proyectado sobre el asfalto y su altura, que en la imagen se proyecta HACIA
# ADELANTE. Para un auto (4,5 m de largo, 1,5 de alto) con la cámara mirando entre
# 15 y 30 grados hacia abajo, el largo es entre el 45% y el 63% de la caja; para un
# colectivo, parecido; para una moto, menos.
#
# Se toma el EXTREMO ALTO del rango, y no el medio, por dos motivos. Uno: el
# error tiene un lado barato y uno caro. Decir "más pasado" de lo real cuesta un
# frame más atrás en la foto; decir "menos pasado" saca un acta con el vehículo
# más adelantado de lo que el cliente acepta. Dos: medido el 20/09 sobre diez
# ráfagas de Florencio Varela mirando a ojo cinco frames elegidos, la fracción
# real quedaba entre 0,05 y 0,15 por encima de la estimada con la mitad de la
# caja: esas cámaras miran más empinado de lo que la mitad supone.
#
# Sigue siendo una aproximación con error del orden del 30% según la cámara, y
# alcanza para lo que decide: un vehículo 10% pasado se acepta, uno 90% pasado
# se retrocede un frame, y en el medio ni una persona distingue 45% de 55%. Se
# archiva la fracción por caso (`pasado_foto1`) para afinarlo con actas reales.
#
# Vale para VISTA TRASERA, que es la de las 159 cámaras calibradas al 20/09: en
# todas la salida queda arriba de la línea, o sea que el vehículo se aleja. En
# una cámara que lo viera de frente las ruedas serían el frente y esto diría
# "más pasado" de lo real, que es el lado seguro del error.
LARGO_SOBRE_LA_CAJA = 0.6

# Hasta qué fracción del vehículo puede estar sobre la senda en la primera foto
# del acta. Lo pidió el cliente: como mucho medio vehículo, nunca el vehículo
# entero.
MITAD_DEL_VEHICULO = 0.5

# Hasta qué fracción se considera que el vehículo está ANTES de la línea: a lo
# sumo el paragolpes sobre ella. Es lo que el cliente pidió de verdad —"que el
# vehículo esté antes de la zona peatonal"—, y medio vehículo es el límite que
# tolera. Con 0,1 las ruedas delanteras, que están a un 20% del frente, quedan
# atrás de la línea aun con el error de la estimación.
#
# Visto el 21/09 en `pocito/813/B`: foto1 salió en el frame 12 con 0,37 pasado y
# la rueda delantera sobre la línea, y el 11 lo mostraba entero antes, en rojo.
ANTES_DE_LA_LINEA = 0.1


def fraccion_pasada(
    deteccion: Deteccion, linea: LineaDetencion, referencia: float
) -> float:
    """Qué parte del vehículo se estima ya sobre la senda, de 0 a 1.

    Las ruedas —el punto inferior de la caja— son lo único que está sobre el
    asfalto, y en vista trasera son la COLA del vehículo: el frente está un largo
    más adelante. Con las ruedas a `d` de la línea y un largo `F`, sobre la senda
    hay `F − d`. Con las ruedas ya pasadas, está entero.

    `referencia` es el lado en que arrancó la traza —el signo de `lado()` en su
    primera detección—, y dice cuál de los dos lados es "atrás".
    """
    largo = (deteccion.y2 - deteccion.y1) * LARGO_SOBRE_LA_CAJA
    if largo <= 0:
        return 1.0
    atras = math.copysign(1.0, referencia) * linea.distancia(deteccion.centro_inferior())
    return min(1.0, max(0.0, 1.0 - atras / largo))


def _ultimo_hasta(
    pasada: dict[int, float], previo: int | None, fraccion: float
) -> int | None:
    """El último frame, hasta `previo`, con como mucho `fraccion` del vehículo pasada."""
    if previo is None:
        return None
    return max(
        (f for f, p in pasada.items() if f <= previo and p <= fraccion),
        default=None,
    )


def _hasta_la_salida(
    entrada: LineaDetencion, salidas: list[LineaDetencion], punto: tuple[float, float]
) -> float:
    """Px desde `punto` al tramo de salida más cercano; negativo si ya pasó su recta.

    "Antes" es el lado de la salida en que está la línea de entrada, que es de
    donde viene el vehículo.
    """
    centro_entrada = ((entrada.x1 + entrada.x2) / 2, (entrada.y1 + entrada.y2) / 2)
    mejor = None
    for salida in salidas:
        d = salida.distancia_al_tramo(punto)
        if salida.lado(punto) * salida.lado(centro_entrada) < 0:
            d = -d
        if mejor is None or abs(d) < abs(mejor):
            mejor = d
    return mejor if mejor is not None else 0.0


def _lado_de_la_salida(
    entrada: LineaDetencion, salidas: list[LineaDetencion]
) -> float:
    """De qué lado de la entrada queda la salida. Ese es el sentido de circulación.

    No hace falta calibrar nada nuevo: la polilínea de salida está aguas abajo por
    definición, así que el lado donde cae ES la dirección en la que se circula.
    Comprobado sobre las 95 cámaras ya calibradas: en todas la salida queda
    entera de un solo lado de la línea de entrada, o sea que el signo nunca es
    ambiguo.

    Devuelve 0.0 cuando no hay salida marcada, y ahí no se puede decidir el
    sentido: el filtro se desactiva en vez de rechazar a todos.
    """
    if not salidas:
        return 0.0
    # Los DOS extremos de cada tramo, no el encadenado. Da lo mismo en una
    # polilinea conectada -duplica los puntos interiores y el signo no cambia- y
    # es lo correcto cuando los tramos vienen sueltos.
    puntos = [(l.x1, l.y1) for l in salidas] + [(l.x2, l.y2) for l in salidas]
    return sum(entrada.lado(p) for p in puntos)


def _va_hacia_la_salida(
    entrada: LineaDetencion, lado_salida: float, traza: Traza
) -> bool:
    """True si el vehículo viene del lado de acá y cruza hacia el de allá.

    Es lo que separa una infracción de un vehículo de MANO CONTRARIA. Sin esto,
    `_cruzo` solo mira que el vehículo cambie de lado, y el que viene de frente
    también cambia de lado.
    """
    if not lado_salida or not traza.detecciones:
        return True     # sin salida marcada no hay sentido que comprobar
    # `<= 0` y no `< 0`: el que aparece con las ruedas EXACTAMENTE sobre la línea
    # da lado 0 y no viene de mano contraria, viene sobre la línea. Rechazarlo
    # tiraba una infracción real —`_cruce_acotado` ya lo trata como cruce en su
    # primer frame—. Al de mano contraria no lo salva, porque ése arranca del lado
    # de la salida con signo estricto.
    return entrada.lado(traza.detecciones[0].centro_inferior()) * lado_salida <= 0


def contar_mano_contraria(
    trazas: list[Traza], entrada: LineaDetencion, salidas: list[LineaDetencion]
) -> int:
    """Cuantos vehiculos se descartaron por circular en sentido contrario.

    Se archiva por rafaga porque es la ALARMA de cámara mal calibrada. El filtro
    de mano contraria deduce el sentido de la polilinea de salida; si esa
    polilinea quedara marcada del lado equivocado, rechazaria a todos los que
    circulan bien y las infracciones caerian al balde de descarte sin que nadie se
    entere. Una camara donde este numero es alto en toda rafaga esta mal marcada,
    no llena de infractores al reves.

    Cuesta un producto cruz por traza: se calcula sobre la primera deteccion de
    cada una y no toca las imagenes.
    """
    lado_salida = _lado_de_la_salida(entrada, salidas)
    if not lado_salida:
        return 0    # sin salida marcada no hay sentido que deducir
    return sum(
        1 for t in trazas if not _va_hacia_la_salida(entrada, lado_salida, t)
    )


def _primer_frame_saliendo(
    traza: Traza, salidas: list[LineaDetencion], entra: int
) -> int | None:
    """Frame en que el vehículo despeja la bocacalle por cualquiera de las salidas.

    Alcanza con cruzar UN tramo: de una bocacalle se sale de frente o doblando, y
    cada tramo de la polilínea es una de esas bocas.

    Solo cuentan las cruzadas ocurridas en o después de `entra`. El tramo que baja
    por el cordón llega más abajo que la senda, así que un vehículo que se corre de
    carril al acercarse lo cruza sin haber entrado todavía; tomar esa cruzada
    dejaría la salida antes que la entrada y descartaría una infracción real.

    La búsqueda ARRANCA en `entra` en vez de buscar la primera cruzada y descartar
    las tempranas después. La diferencia importa cuando el vehículo sale por el
    mismo tramo que rozó al acercarse: con el descarte a posteriori, la única
    cruzada que se calculaba de ese tramo era la temprana, se tiraba, y el tramo
    dejaba de aportar aunque el vehículo lo cruzara de verdad al despejar. El caso
    terminaba en REVISION diciendo "sin llegar a verlo despejar" sobre un vehículo
    que sí despejó.
    """
    frames = [
        f
        for salida in salidas
        if (f := _primer_frame_cruzando(traza, salida, desde=entra)) is not None
    ]
    return min(frames, default=None)


# Cuánto se tiene que haber movido un vehículo entre sus dos últimas detecciones
# para darlo por EN MARCHA, en píxeles del borde inferior de su caja.
#
# Separa dos cosas que el código confundía: el que se quedó parado sobre la senda
# —ése no atravesó y se descarta bien— del que seguía andando cuando se terminó la
# ráfaga. Un vehículo detenido no se mueve; uno andando recorre decenas de píxeles
# entre frames separados por décimas, incluso lejos de la cámara.
#
# Se elige chico a propósito. Equivocarse hacia "estaba andando" cuesta una
# revisión; equivocarse hacia "estaba parado" descarta la infracción en silencio,
# que es el error caro de este sistema.
PIXELES_PARA_ESTAR_EN_MARCHA = 6.0

def _seguia_andando(traza) -> bool:
    """Si el vehículo todavía se movía en sus últimas detecciones."""
    d = traza.detecciones
    if len(d) < 2:
        return False
    a, b = d[-2].centro_inferior(), d[-1].centro_inferior()
    return ((a[0] - b[0]) ** 2 + (a[1] - b[1]) ** 2) ** 0.5 >= PIXELES_PARA_ESTAR_EN_MARCHA


def analizar_cruces(
    trazas: list[Traza],
    entrada: LineaDetencion,
    salidas: list[LineaDetencion],
    tamano: tuple[int, int],
    ultimo_frame: int | None = None,
) -> list[Infractor]:
    """Los vehículos que cruzaron la línea de detención, en orden de llegada.

    Devuelve TODOS y no el primero: si dos cruzan en rojo, se multa a los dos.

    Devuelve también a los que cruzaron la entrada y cuya salida NO se pudo
    confirmar, marcados con `salida_confirmada=False`, siempre que la traza se
    haya cortado antes de que terminara la ráfaga. Una traza que se corta a mitad
    de camino es una falla de seguimiento, no un vehículo que no cruzó, y
    descartarla en silencio produce el peor error posible acá: una infracción real
    que cae en el balde de descarte sin que nadie se entere.

    `ultimo_frame` es el último frame de la ráfaga y es lo que separa los dos
    casos. Un vehículo cuya traza llega hasta el final SIN salir es un vehículo
    que se quedó sobre la senda: ese sí no atravesó, y sigue descartándose. Sin el
    dato no se pueden distinguir, así que se mantiene el comportamiento viejo.
    """
    ancho, alto = tamano
    lado_salida = _lado_de_la_salida(entrada, salidas)
    infractores = []
    for traza in trazas:
        if not _va_hacia_la_salida(entrada, lado_salida, traza):
            continue    # viene de mano contraria: no corresponde multa
        entra, previo = _cruce_acotado(traza, entrada)
        if entra is None:
            continue    # no llegó a entrar a la senda
        sale = _primer_frame_saliendo(traza, salidas, entra)
        confirmada = sale is not None
        sin_salida = None
        if not confirmada:
            llega_al_final = ultimo_frame is None or traza.ultimo_frame >= ultimo_frame
            # Llegar al final de la ráfaga sin cruzar la salida se descartaba
            # siempre, con el argumento de que era un vehículo que se quedó sobre
            # la senda. Vale sólo si estaba DETENIDO. Si seguía andando, lo único
            # que pasó es que se terminó la ráfaga antes de que llegara a la línea
            # de salida —pasa cuando esa línea quedó marcada lejos— y descartarlo
            # tira una infracción real al balde sin que nadie se entere, que es el
            # error más caro de este sistema.
            #
            # Medido el 20/08 sobre 205 análisis: 45 casos —el 22%— salían como "el
            # vehículo no cruza la línea de detención", y en `pocito/813/B` hay 516
            # px entre la línea y la salida.
            if llega_al_final and not _seguia_andando(traza):
                continue    # parado sobre la senda al terminar: ése no atravesó
            sale = traza.ultimo_frame   # hasta acá se lo vio
            sin_salida = SinSalida(
                frame=sale,
                llego_al_final=llega_al_final,
                hasta_la_salida=_hasta_la_salida(
                    entrada, salidas, traza.detecciones[-1].centro_inferior()
                ),
            )

        referencia = entrada.lado(traza.detecciones[0].centro_inferior())
        pasada = {
            d.frame: fraccion_pasada(d, entrada, referencia) for d in traza.detecciones
        }
        visibles = [d for d in traza.detecciones if d.frame <= sale]
        completos = [d for d in visibles if not d.toca_borde(ancho, alto)]
        infractores.append(Infractor(
            traza=traza,
            cruce=Cruce(c_inicio=entra, c_fin=sale, c_previo=previo,
                        c_mitad=_ultimo_hasta(pasada, previo, MITAD_DEL_VEHICULO),
                        c_antes=_ultimo_hasta(pasada, previo, ANTES_DE_LA_LINEA)),
            visibilidad=Visibilidad(
                v_completo=min((d.frame for d in completos), default=None),
                v_parcial=min((d.frame for d in visibles), default=None),
            ),
            salida_confirmada=confirmada,
            sin_salida=sin_salida,
            pasada=pasada,
        ))

    infractores.sort(key=lambda i: i.cruce.c_inicio)
    return infractores
