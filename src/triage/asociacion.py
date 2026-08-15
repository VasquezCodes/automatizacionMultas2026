"""Quién es quién entre frames: de detecciones sueltas a trazas.

POR QUE NO SE USA EL TRACKER DE LA LIBRERIA

Los trackers de la familia SORT —ByteTrack, BoT-SORT, OC-SORT— asocian por solape
de cajas entre frames consecutivos. Esa premisa vale en video de 30 fps, donde un
vehículo se mueve una fracción de su largo entre frames. Estas ráfagas van a 1-5
fps y el vehículo que importa está cerca de la cámara: se mueve MÁS QUE SU PROPIO
LARGO por frame.

Medido sobre la ráfaga 000005, la camioneta que cruza avanza 245, 348 y 264 px en
pasos sucesivos, acelerando al doblar. El IoU entre frames consecutivos cae a
0.03. Ningún umbral separa eso del ruido: pedirle al matcher que acepte 0.03 es
pedirle que acepte cualquier par de cajas, y entonces fusiona vehículos distintos
—que es el error caro, porque le atribuye el cruce al vehículo equivocado—.

Se intentaron dos correcciones antes de llegar acá y las dos se quedaron cortas:
pasar a BoT-SORT por su compensación de movimiento global, y arreglar el umbral
fijo de la confirmación de trazas nuevas. Cada una recuperó vehículos y la
siguiente ráfaga mostró otro perdido por lo mismo. El problema no era el umbral:
era la premisa.

COMO SE ASOCIA ACA

Por posición predicha y tamaño, no por solape:

1. Se extrapola el movimiento de la traza: velocidad por frame entre sus dos
   últimas detecciones, proyectada tantos frames como haga falta. Un vehículo que
   viene avanzando 300 px por frame se espera 300 px más adelante, no encima.
2. El costo es la distancia entre esa predicción y el centro de la detección,
   NORMALIZADA por el tamaño de los dos. Así el mismo umbral vale para el auto
   grande y cercano que se mueve mucho y para el chico y lejano que se mueve
   poco, sin una tabla de umbrales por distancia.
3. Se exige además que los tamaños sean comparables. Un vehículo crece al
   acercarse, pero no al triple en un frame.

La asignación es codiciosa por costo creciente. Con pocas detecciones por frame
—estas ráfagas tienen entre 5 y 50 en total— da el mismo resultado que el óptimo
húngaro y no agrega una dependencia ni una fuente de no determinismo.

Se trabaja sobre las cajas CRUDAS del detector, no sobre un estado filtrado. Un
filtro de Kalman devuelve una posición suavizada que va atrás del vehículo real:
medido, 80 px en un frame de la 000005. Como de esa caja sale el frame en que se
declara el cruce, y de ese frame el TIR que sostiene el acta, el retraso corre la
decisión hacia el lado equivocado.
"""

from dataclasses import dataclass, field

# Costo máximo para aceptar una asociación, en "tamaños de vehículo": la
# detección puede caer hasta 1.5 veces el tamaño del vehículo lejos de donde se la
# predijo. Sobre las posiciones reales de la camioneta de la 000005 los costos son
# 0.72 en el primer paso —sin velocidad todavía— y 0.30 y 0.26 después, así que
# hay margen de sobra; el par más cercano entre dos vehículos distintos de esa
# misma ráfaga da 2.8.
UMBRAL_ASOCIACION = 1.5

# Frames que una traza sobrevive sin detección. El detector pierde frames sueltos
# por oclusión —un poste, otro vehículo— y sin tolerancia el cruce se parte en dos
# trazas, ninguna de las cuales cruza las dos líneas.
FRAMES_DE_GRACIA = 2

# Cuánto puede cambiar el tamaño aparente entre dos detecciones de la misma traza.
# Un vehículo que se acerca crece rápido, pero 2.5x en un frame ya es otro objeto.
RAZON_MAXIMA_DE_TAMANO = 2.5

# Un vehículo pegado al borde está cortado por el cuadro: no sirve para el acta.
MARGEN_BORDE_PX = 4

# Qué fracción de una detección tiene que caer dentro de otra para considerarla la
# misma. YOLO saca a veces el mismo vehículo dos veces —la cabina como `car` y el
# conjunto como `truck`—, y sin descartarlas el vehículo se lleva dos identidades:
# dos actas para la misma camioneta, o una patente leída sobre la caja equivocada.
#
# Alto a propósito. Las cajas duplicadas de un mismo objeto se solapan casi del
# todo; una moto al lado de un auto queda contenida a la mitad, y bajarlo la
# borraría. Ante la duda se prefiere una traza de más, que el cruce de las dos
# líneas filtra después, a un vehículo perdido.
UMBRAL_CONTENCION = 0.9


@dataclass(frozen=True)
class Deteccion:
    frame: int
    track_id: int
    x1: float
    y1: float
    x2: float
    y2: float
    confianza: float

    def frente(self) -> tuple[float, float]:
        """Punto que cruza primero la línea, en vista trasera: borde superior."""
        return ((self.x1 + self.x2) / 2, self.y1)

    def centro_inferior(self) -> tuple[float, float]:
        """La cola del vehículo: el último punto en cruzar."""
        return ((self.x1 + self.x2) / 2, self.y2)

    def centro(self) -> tuple[float, float]:
        return ((self.x1 + self.x2) / 2, (self.y1 + self.y2) / 2)

    def toca_borde(self, ancho: int, alto: int) -> bool:
        return (
            self.x1 <= MARGEN_BORDE_PX
            or self.y1 <= MARGEN_BORDE_PX
            or self.x2 >= ancho - MARGEN_BORDE_PX
            or self.y2 >= alto - MARGEN_BORDE_PX
        )

    def area(self) -> float:
        return (self.x2 - self.x1) * (self.y2 - self.y1)

    def escala(self) -> float:
        """Tamaño característico en píxeles: la raíz del área.

        Sirve para normalizar distancias. Un vehículo de 400x280 tiene escala 335,
        y moverse 300 px es para él medio paso; para uno de 40x30 sería veinte.
        """
        return max(self.area(), 1.0) ** 0.5


@dataclass
class Traza:
    track_id: int
    detecciones: list[Deteccion] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.detecciones.sort(key=lambda d: d.frame)

    @property
    def primer_frame(self) -> int:
        return self.detecciones[0].frame

    @property
    def ultimo_frame(self) -> int:
        return self.detecciones[-1].frame

    def en_frame(self, indice: int) -> Deteccion | None:
        return next((d for d in self.detecciones if d.frame == indice), None)

    def prediccion(
        self, indice: int, instantes: dict[int, float] | None = None
    ) -> tuple[float, float]:
        """Dónde se espera el vehículo en `indice`, extrapolando su movimiento.

        Con una sola detección no hay velocidad y se espera quieto.

        El salto se escala por el TIEMPO transcurrido, no por la cantidad de
        frames. Los frames de una ráfaga no están igualmente espaciados: medido
        con el TIR en la ráfaga 000001, veinte intervalos de 0.2 s y el último de
        1.0 s. En ese salto la moto avanza 88 px contra 24 en el anterior, y
        extrapolar por número de frame deja la predicción corta justo en el frame
        en que termina de cruzar.
        """
        ultima = self.detecciones[-1]
        x, y = ultima.centro()
        if len(self.detecciones) < 2:
            return x, y

        previa = self.detecciones[-2]
        paso = _transcurrido(previa.frame, ultima.frame, instantes)
        if paso <= 0:
            return x, y
        px, py = previa.centro()
        vx, vy = (x - px) / paso, (y - py) / paso
        avance = _transcurrido(ultima.frame, indice, instantes)
        return x + vx * avance, y + vy * avance


def _transcurrido(
    desde: int, hasta: int, instantes: dict[int, float] | None
) -> float:
    """Tiempo entre dos frames, en segundos si se conoce y en frames si no.

    El dato es opcional a propósito: si el overlay no se pudo leer, el pipeline
    tiene que seguir andando con el supuesto de espaciado regular, que es lo que
    valía antes.
    """
    if instantes and desde in instantes and hasta in instantes:
        return instantes[hasta] - instantes[desde]
    return float(hasta - desde)


def _fraccion_contenida(caja: tuple[float, ...], otra: tuple[float, ...]) -> float:
    """Qué fracción del área de `caja` cae dentro de `otra`."""
    ancho = max(0.0, min(caja[2], otra[2]) - max(caja[0], otra[0]))
    alto = max(0.0, min(caja[3], otra[3]) - max(caja[1], otra[1]))
    area = (caja[2] - caja[0]) * (caja[3] - caja[1])
    return (ancho * alto) / area if area > 0 else 0.0


def _sin_duplicados(cajas: list[tuple[float, ...]]) -> list[tuple[float, ...]]:
    """Descarta las detecciones que son otra detección del mismo vehículo.

    Se conserva la más grande, que en el caso típico —cabina detectada aparte del
    conjunto— es la que cubre el vehículo entero.
    """
    conservadas: list[tuple[float, ...]] = []
    for caja in sorted(cajas, key=lambda c: -(c[2] - c[0]) * (c[3] - c[1])):
        if any(
            _fraccion_contenida(caja, otra) >= UMBRAL_CONTENCION
            for otra in conservadas
        ):
            continue
        conservadas.append(caja)
    return conservadas


def _costo(
    traza: Traza,
    indice: int,
    caja: tuple[float, ...],
    instantes: dict[int, float] | None = None,
) -> float | None:
    """Cuánto cuesta decir que `caja` es la continuación de `traza`, o None si no.

    None es un rechazo duro: o los tamaños no son comparables, o la detección cae
    demasiado lejos de donde se predijo el vehículo.
    """
    candidata = Deteccion(indice, 0, *caja[:4], caja[4])
    ultima = traza.detecciones[-1]

    escala_traza, escala_caja = ultima.escala(), candidata.escala()
    razon = max(escala_traza, escala_caja) / min(escala_traza, escala_caja)
    if razon > RAZON_MAXIMA_DE_TAMANO:
        return None

    px, py = traza.prediccion(indice, instantes)
    cx, cy = candidata.centro()
    distancia = ((cx - px) ** 2 + (cy - py) ** 2) ** 0.5
    costo = distancia / ((escala_traza + escala_caja) / 2)
    return costo if costo <= UMBRAL_ASOCIACION else None


def asociar(
    cajas_por_frame: dict[int, list[tuple[float, ...]]],
    instantes: dict[int, float] | None = None,
) -> list[Traza]:
    """Agrupa las detecciones de la ráfaga en trazas, una por vehículo.

    `cajas_por_frame` mapea índice de frame a una lista de `(x1, y1, x2, y2,
    confianza)`. Los índices son los de la ráfaga, que son temporales.

    `instantes` da el segundo de cada frame, leído del overlay. Es opcional pero
    conviene pasarlo: los frames NO están igualmente espaciados y sin él la
    extrapolación de movimiento asume que sí.

    Cada detección sale con identidad DESDE EL FRAME EN QUE APARECE: no hay
    período de confirmación. La confirmación existe en los trackers de video para
    filtrar detecciones espurias a 30 fps; acá cada frame es evidencia y perder el
    primero de un cruce que dura cinco es perder el 20%. El filtro fuerte de este
    pipeline está después: para ser candidato hay que cruzar las dos líneas.
    """
    trazas: list[Traza] = []
    siguiente_id = 1

    for indice in sorted(cajas_por_frame):
        cajas = _sin_duplicados(cajas_por_frame[indice])
        vivas = [
            t for t in trazas
            if 0 < indice - t.ultimo_frame <= FRAMES_DE_GRACIA + 1
        ]

        pares = [
            (costo, i, j)
            for i, traza in enumerate(vivas)
            for j, caja in enumerate(cajas)
            if (costo := _costo(traza, indice, caja, instantes)) is not None
        ]
        # Codicioso por costo creciente: la pareja más convincente se queda con su
        # detección y ninguna de las dos vuelve a estar disponible.
        pares.sort(key=lambda p: p[0])
        trazas_usadas: set[int] = set()
        cajas_usadas: set[int] = set()
        for _, i, j in pares:
            if i in trazas_usadas or j in cajas_usadas:
                continue
            trazas_usadas.add(i)
            cajas_usadas.add(j)
            vivas[i].detecciones.append(
                Deteccion(indice, vivas[i].track_id, *cajas[j][:4], cajas[j][4])
            )

        for j, caja in enumerate(cajas):
            if j in cajas_usadas:
                continue
            trazas.append(
                Traza(track_id=siguiente_id,
                      detecciones=[Deteccion(indice, siguiente_id, *caja[:4], caja[4])])
            )
            siguiente_id += 1

    return trazas
