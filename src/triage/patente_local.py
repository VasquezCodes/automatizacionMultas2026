"""Lector local de patentes: sin API, sin cuota y sin mandar imágenes a un tercero.

Lo último no es un detalle de costos. Las imágenes traen patentes y personas
identificables, y el proyecto tiene como restricción confirmar con el empleador
antes de mandarlas a terceros. Un lector local esquiva el problema en vez de
gestionarlo.

QUÉ SE MIDIÓ ANTES DE ESCRIBIR ESTO

Sobre los 27 infractores del dataset del 14/08, pasando el OCR por el recorte del
vehículo entero: el lector local leyó algo en 19, PlateRecognizer en 14, y
coincidieron entre sí en 5. Ninguno de los dos alcanza solo, y sin verdad de
referencia la coincidencia entre lectores independientes es la única validación
disponible.

De esa medición salieron los tres errores que este módulo evita:

1. BUSCAR LA PATENTE EN TODO EL TEXTO DEL VEHÍCULO. Con una ventana deslizante
   sobre lo que el OCR lee del vehículo, la palabra `MINISTERIO` producía
   `TER100` —la subcadena `TERIOD` corregida por posición— y le ganaba la
   votación 6 a 3 a la patente real de la ambulancia. El mismo `TER100` ganaba en
   otra cámara y otro vehículo. Es la tercera vez que este proyecto tropieza con
   aplicar la tabla de confusiones donde no corresponde.

   Acá el candidato tiene que ser el TOKEN ENTERO que devolvió el OCR, con el
   largo exacto de un formato de patente. `MINISTERIODE` tiene doce caracteres y
   no encaja en ninguno, así que desaparece sin analizar sus pedazos.

2. IGNORAR DÓNDE ESTABA EL TEXTO. El OCR devuelve las coordenadas de cada caja y
   se estaban tirando. Una chapa argentina mide 40x13 cm: su caja tiene forma
   reconocible, y eso descarta palabras largas y logos antes de mirar qué dicen.

3. ELEGIR EL FRAME POR TAMAÑO. Los frames de caja más grande son los PEORES: el
   vehículo está tan cerca que la cámara lo mira desde arriba, el ángulo contra la
   chapa es oblicuo y muchas veces el cuadro lo corta —se vio un recorte donde
   entraba el texto del overlay y no entraba la patente—. El mejor frame no se
   elige: se descubre. Se miran varios y se conservan aquellos donde la patente se
   localizó y coincide con las demás lecturas.

LA CORRECCIÓN POR POSICIÓN, QUE SÍ CORRESPONDE

El formato de patente fija qué lugares son letras y cuáles dígitos. Sobre un token
que ya tiene el largo exacto, convertir `AG202F0` en `AG202FO` no inventa: deduce,
porque en esa posición no puede haber un dígito. Es lo contrario de aplicar la
tabla sobre texto libre, donde cualquier palabra termina pareciendo una patente.
"""

import re
from dataclasses import dataclass, field

from triage.patente import formato_valido

# Plantillas de los formatos argentinos. L=letra, D=dígito. Tienen que describir
# lo mismo que `PATRONES_AR` de `patente.py`; hay un test que lo verifica.
FORMATOS = (
    "LLDDDLL",   # Mercosur: AA123BB
    "LLLDDD",    # Legacy: AAA123
    "DDDLLL",    # Moto y legacy viejo: 123AAA
)

# Confusiones del reconocedor, en las dos direcciones. Se aplican SOLO en la
# posición donde el formato exige lo contrario de lo que se leyó.
A_LETRA = {"0": "O", "1": "I", "2": "Z", "5": "S", "6": "G", "8": "B"}
A_DIGITO = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2",
            "S": "5", "G": "6", "B": "8"}

# GEOMETRÍA DE LA CAJA, medida sobre las 59 cajas con formato de patente de los 27
# infractores del dataset del 14/08. Todos los rangos van holgados sobre lo
# observado: perder una lectura cuesta una revisión manual, y la discriminación
# fuerte la hace el formato —de 236 cajas de texto, solo 59 tienen forma de
# patente, o sea que el formato ya descarta el 75%—.

# Relación de aspecto. Una chapa de 40x13 cm da 3.08 de frente y se comprime al
# mirarla en ángulo. Medido: de 1.64 en 1F2/B a 4.22 en 191/A. Las cámaras difieren
# —182/B da 3.5-3.9, 1F2/B da 1.6-2.9— pero un rango global las cubre a todas, así
# que esto no necesita calibrarse por cámara.
ASPECTO_MINIMO = 1.3
ASPECTO_MAXIMO = 5.0

# Altura del centro de la caja dentro del vehículo, 0 arriba y 1 abajo. Es el
# filtro independiente del ángulo: la chapa está abajo mire la cámara desde donde
# mire. De las 59 cajas medidas, ninguna apareció por encima de 0.58.
ALTO_MINIMO_REL = 0.50
ALTO_MAXIMO_REL = 0.95

# Posición horizontal del centro. Va ancha porque la caja del vehículo no está
# siempre centrada en el vehículo: si viene tapado o doblando, se recorta de un
# lado y la chapa queda descentrada — medido de 0.40 a 0.86 en chapas propias.
#
# Lo que descarta es el BORDE. En el frame 10 de la 000019, el recorte de la
# ambulancia contenía también la patente del Volkswagen Gol estacionado al lado, en
# x=0.08. Sin esta banda, el acta podría salir con la patente de otra persona.
ANCHO_MINIMO_REL = 0.20
ANCHO_MAXIMO_REL = 0.90

# Margen de la ventana propagada, en fracciones DEL TAMAÑO DE LA CHAPA y no del
# vehículo. Medirlo contra el vehículo fue un error caro: sobre una chapa que ocupa
# el 8% del ancho, un margen de 0.12 del vehículo la agranda tres veces y el
# recorte deja de ser una chapa.
#
# Asimétrico porque los dos ejes se comportan distinto: la altura de la chapa
# dentro del vehículo es estable entre frames —0.63, 0.66, 0.64 en la 000018— y la
# horizontal se corre, porque la caja del vehículo se recorta según qué lo tape.
MARGEN_HORIZONTAL = 0.50
MARGEN_VERTICAL = 0.25

# Frames que tienen que coincidir para dar la patente por leída. Con un solo apoyo
# la votación no vota: elige. Caso medido en la ráfaga 000013, donde el ganador con
# un apoyo era `NPT007` y el segundo candidato `MPT047`, que es lo que
# PlateRecognizer devolvió con score 1.00.
APOYO_MINIMO = 2

# Letras que la corrección por posición NO puede desempatar. El formato resuelve
# las confusiones letra-contra-dígito —`AG202F0` se arregla solo, porque en esa
# posición va una letra— pero cuando la duda es entre dos LETRAS se queda sin
# información. `D`, `O` y `Q` son las tres letras y se parecen entre sí.
#
# Medido: PlateRecognizer devolvió `AG202FD` sobre el recorte de la chapa y
# `AG202FO` sobre el vehículo entero. Un carácter, y es el que va al acta.
#
# Sobre una patente Mercosur, con cuatro letras, esto se dispara en el 39% de los
# casos. Agregar `I` y `L` lo llevaría al 57%: se dejaron afuera porque cada
# disparo cuesta una segunda lectura y esas dos se confunden menos entre sí.
CARACTERES_AMBIGUOS = frozenset("DOQ")

# La confianza de la API se usa en DOS niveles, porque cumple dos funciones.
#
# `SCORE_OBJETIVO` es lo que se busca: mientras la mejor lectura no llegue ahí, se
# siguen probando frames. Una chapa se lee distinto según el frame —movida, con un
# reflejo, con el ángulo abierto— y a menudo el siguiente resuelve lo que el
# anterior no.
#
# `SCORE_MINIMO` es el piso duro. Si después de agotar los intentos lo mejor que
# hay está entre los dos, se carga igual y se marca como baja confianza: perderla
# es peor. Medido: `AA297EN` salió con 0.83 y era correcta, y ninguno de los otros
# cuatro frames dio nada mejor.
#
# El formato es una condición aparte y no reemplaza a esto: `IE842NH` es un
# Mercosur válido leído con 0.845 sobre una chapa borrosa. Forma correcta y lectura
# dudosa es justo la combinación que produce un acta contra otra persona, y por eso
# lo que va por debajo del objetivo se muestra marcado y no como una lectura firme.
SCORE_OBJETIVO = 0.90
# Subido de 0.70 a 0.75 a pedido del operador: "cuando la patente arroje 74% o
# menos de seguridad, demos siguiente en lugar de aprobar".
#
# El 0.70 dejaba pasar una franja real. Las patentes SIN letras ambiguas no pasan
# por el objetivo de 0.90 -no hace falta una segunda lectura que las confirme- asi
# que su unica exigencia era este piso. Caso concreto: `PXG255` salio con 0.708 en
# `812/B` el 20/08 y se aprobo sola.
#
# No toca el caso medido que justifica que exista un piso: `AA297EN` salio con 0.83
# y era correcta, y sigue pasando.
SCORE_MINIMO = 0.75

# Frames que se miran en la pasada de localización. No son los de caja más grande:
# esos son los PEORES para leer la chapa, porque el vehículo está tan cerca que la
# cámara lo mira desde arriba y el cuadro suele cortarlo. Se reparten a lo largo de
# la traza y el mejor frame sale como resultado, no como apuesta previa.
FRAMES_A_MIRAR = 8

# Ampliación para localizar: el detector de texto necesita píxeles por carácter.
ESCALA_LOCALIZAR = 2.0

# Ampliación para leer la chapa sola. Va mucho más alta porque el recorte es chico
# y ya no hay que pagar el detector: es el mismo truco que en `leer_tir`, donde
# saltear el detector subió la cobertura del 72% al 96% y bajó el costo a la
# séptima parte.
ESCALA_LEER = 6.0


@dataclass(frozen=True)
class LecturaPatente:
    """Qué se leyó, con cuánto respaldo y en qué frames."""

    texto: str | None
    apoyo: int = 0
    frames: list[int] = field(default_factory=list)

    def __bool__(self) -> bool:
        return self.texto is not None


def candidato(texto: str) -> str | None:
    """La patente que representa `texto`, o None si ese token no es una patente.

    El token tiene que encajar ENTERO en un formato. Sin eso, cualquier palabra
    larga produce una patente plausible.
    """
    limpio = re.sub(r"[^A-Za-z0-9]", "", texto).upper()
    for formato in FORMATOS:
        if len(limpio) != len(formato):
            continue
        corregido = ""
        for c, tipo in zip(limpio, formato, strict=True):
            if tipo == "L":
                corregido += A_LETRA.get(c, c) if c.isdigit() else c
            else:
                corregido += A_DIGITO.get(c, c) if c.isalpha() else c
        if all(
            (t == "L" and c.isalpha()) or (t == "D" and c.isdigit())
            for c, t in zip(corregido, formato, strict=True)
        ):
            return corregido
    return None


def forma_de_chapa(ancho: float, alto: float) -> bool:
    """Si una caja de texto puede ser la chapa patente por su forma."""
    if ancho <= 0 or alto <= 0:
        return False
    return ASPECTO_MINIMO <= ancho / alto <= ASPECTO_MAXIMO


def es_chapa(
    ancho: float, alto: float, centro_x_rel: float, centro_y_rel: float
) -> bool:
    """Si una caja de texto puede ser la chapa DE ESTE vehículo.

    Forma más posición. La posición es la que distingue la chapa propia de la del
    vehículo de al lado, que cae contra el borde de la caja.
    """
    return (
        forma_de_chapa(ancho, alto)
        and ALTO_MINIMO_REL <= centro_y_rel <= ALTO_MAXIMO_REL
        and ANCHO_MINIMO_REL <= centro_x_rel <= ANCHO_MAXIMO_REL
    )


@dataclass(frozen=True)
class Ventana:
    """Una región dentro de la caja del vehículo, en fracciones de su tamaño."""

    x1: float
    y1: float
    x2: float
    y2: float

    def recortar(self, imagen, caja: tuple[float, float, float, float]):
        """El pedazo de `imagen` que le corresponde, dado el vehículo en `caja`."""
        vx1, vy1, vx2, vy2 = caja
        ancho, alto = vx2 - vx1, vy2 - vy1
        alto_img, ancho_img = imagen.shape[:2]
        x1 = max(0, int(vx1 + self.x1 * ancho))
        y1 = max(0, int(vy1 + self.y1 * alto))
        x2 = min(ancho_img, int(vx1 + self.x2 * ancho))
        y2 = min(alto_img, int(vy1 + self.y2 * alto))
        if x2 <= x1 or y2 <= y1:
            return None
        return imagen[y1:y2, x1:x2]


def ventana_propagada(observadas: list[Ventana]) -> Ventana | None:
    """Dónde buscar la chapa en los frames donde no se la localizó.

    De un solo acierto salen recortes ajustados en todos los frames de la traza, y
    con ellos varias lecturas independientes para votar en vez de una. La chapa
    está en un lugar aproximadamente fijo respecto del vehículo, así que la
    posición relativa se puede reusar.

    Las ventanas que entran tienen que ser LA MISMA chapa vista en frames
    distintos. Unir dos chapas diferentes —la del vehículo y la del auto de al
    lado— produce una franja que cruza el auto entero: medido sobre la ráfaga
    000019, dio un recorte de 664x107 px donde ni el reconocedor local ni
    PlateRecognizer leyeron nada, teniendo la chapa de 60x22 al lado leyéndose con
    0.95 de score. Filtrar por posición ANTES de propagar es lo que lo evita.
    """
    if not observadas:
        return None
    x1 = min(v.x1 for v in observadas)
    y1 = min(v.y1 for v in observadas)
    x2 = max(v.x2 for v in observadas)
    y2 = max(v.y2 for v in observadas)
    margen_x = (x2 - x1) * MARGEN_HORIZONTAL
    margen_y = (y2 - y1) * MARGEN_VERTICAL
    return Ventana(
        x1=max(0.0, x1 - margen_x),
        y1=max(0.0, y1 - margen_y),
        x2=min(1.0, x2 + margen_x),
        y2=min(1.0, y2 + margen_y),
    )


def de_este_vehiculo(chapas: list[tuple[Ventana, float]]) -> Ventana | None:
    """La chapa que corresponde al vehículo, entre las que caen en su recorte.

    El recorte de un vehículo contiene chapas de los vecinos: en la ráfaga 000019,
    el de la ambulancia traía también la del Volkswagen Gol estacionado al lado,
    las dos con 0.91 de confianza. La confianza no las distingue; la posición sí,
    porque la del vecino cae contra el borde —x=0.07— y la propia cerca del
    centro.

    Entre las que quedan dentro de la banda, gana la más confiable.
    """
    propias = [
        (confianza, v) for v, confianza in chapas
        if ANCHO_MINIMO_REL <= (v.x1 + v.x2) / 2 <= ANCHO_MAXIMO_REL
        and ALTO_MINIMO_REL <= (v.y1 + v.y2) / 2 <= ALTO_MAXIMO_REL
    ]
    if not propias:
        return None
    return max(propias, key=lambda par: par[0])[1]


def votar(por_frame: dict[int, str], minimo: int = APOYO_MINIMO) -> LecturaPatente:
    """La patente sobre la que coinciden al menos `minimo` frames.

    Frames distintos son lecturas independientes del mismo objeto, así que su
    coincidencia es evidencia. Es la única validación disponible: no hay verdad de
    referencia contra la cual medir una patente.
    """
    cuenta: dict[str, list[int]] = {}
    for indice in sorted(por_frame):
        cuenta.setdefault(por_frame[indice], []).append(indice)

    if not cuenta:
        return LecturaPatente(texto=None)

    ganador, frames = max(cuenta.items(), key=lambda par: (len(par[1]), -par[1][0]))
    if len(frames) < minimo:
        return LecturaPatente(texto=None, apoyo=len(frames), frames=frames)
    return LecturaPatente(texto=ganador, apoyo=len(frames), frames=frames)


def tiene_ambiguos(texto: str) -> bool:
    """Si la lectura contiene alguna letra que el formato no puede desempatar."""
    return any(c in CARACTERES_AMBIGUOS for c in (texto or "").upper())


def resolver(
    principal: str | None, segunda: str | None, score: float
) -> LecturaPatente:
    """La patente que se carga, o ninguna si el caso necesita ojo humano.

    Tres condiciones, independientes entre sí y todas necesarias:

    1. FORMATO. Tiene que ser una patente argentina. Descarta la basura.
    2. CONFIANZA. El lector tiene que estar seguro de lo que leyó. Es una escala
       distinta del formato: `IE842NH` es un Mercosur válido leído con 0.845 sobre
       una chapa borrosa, y esa combinación —forma correcta, lectura dudosa— es
       justo la que produce un acta contra otra persona.
    3. AMBIGÜEDAD. Si aparece una letra que el formato no puede desempatar, se pide
       una segunda lectura independiente. Y ahí importa distinguir dos cosas que no
       son lo mismo:

       - CONTRADICE: las dos lecturas difieren en esa letra. No hay forma de saber
         cuál es, y elegir la de mayor confianza sería inventar un criterio. Va a
         revisión, sin importar el score.
       - SE CALLA: la segunda lectura no devuelve nada. Eso no es evidencia en
         contra, así que decide el score, al que se le exige el objetivo y no el
         piso. Tratarlo como un desacuerdo tiraba lecturas correctas: `NOZ276`
         salió con 0.966 y el OCR local no dijo nada.
    """
    if not principal or not formato_valido(principal):
        return LecturaPatente(texto=None)
    if score < SCORE_MINIMO:
        return LecturaPatente(texto=None, apoyo=1)
    if not tiene_ambiguos(principal):
        return LecturaPatente(texto=principal, apoyo=1)
    if segunda:
        if segunda != principal:
            return LecturaPatente(texto=None, apoyo=1)
        return LecturaPatente(texto=principal, apoyo=2)
    if score >= SCORE_OBJETIVO:
        return LecturaPatente(texto=principal, apoyo=1)
    return LecturaPatente(texto=None, apoyo=1)


def leer(imagenes, traza, frames_a_mirar: int = FRAMES_A_MIRAR) -> LecturaPatente:
    """La patente del vehículo de `traza`, leída localmente sobre sus frames.

    En dos pasadas, que es la escalera que hizo funcionar la lectura del overlay:

    1. LOCALIZAR. Se corre el OCR completo sobre el recorte del vehículo en unos
       pocos frames. De cada caja de texto se mira si su contenido tiene formato de
       patente y si su forma y posición pueden ser las de una chapa. Las que pasan
       las dos cosas traen, además del texto, DÓNDE está la chapa.

    2. LEER. Con esa posición se recorta la chapa sola de la imagen original a
       resolución completa, se amplía fuerte y se le pasa directo al reconocedor,
       salteando el detector de texto. Y se hace en TODOS los frames, no solo en
       los que la localizaron: la chapa está en un lugar fijo respecto del
       vehículo, así que un acierto habilita recortes en toda la traza. De una
       lectura salen seis, y seis lecturas independientes se pueden votar.

    Se ignoran los frames donde la caja toca el borde: ahí el vehículo está
    cortado por el cuadro y la chapa muchas veces quedó afuera. Sobre el dataset
    del 14/08 eran 25 detecciones.
    """
    import cv2

    from triage.overlay.ocr import motor

    alto_img, ancho_img = next(iter(imagenes.values())).shape[:2]
    enteras = [d for d in traza.detecciones if not d.toca_borde(ancho_img, alto_img)]
    if not enteras:
        return LecturaPatente(texto=None)

    ocr = motor()
    paso = max(1, len(enteras) // frames_a_mirar)
    observadas: list[Ventana] = []

    for d in enteras[::paso][:frames_a_mirar]:
        caja = (d.x1, d.y1, d.x2, d.y2)
        vehiculo = Ventana(0.0, 0.0, 1.0, 1.0).recortar(imagenes[d.frame], caja)
        if vehiculo is None:
            continue
        ancho_v, alto_v = d.x2 - d.x1, d.y2 - d.y1
        grande = cv2.resize(vehiculo, None, fx=ESCALA_LOCALIZAR, fy=ESCALA_LOCALIZAR,
                            interpolation=cv2.INTER_CUBIC)
        resultado, _ = ocr(grande)
        for poligono, texto, _score in (resultado or []):
            if candidato(texto) is None:
                continue
            xs = [p[0] / ESCALA_LOCALIZAR for p in poligono]
            ys = [p[1] / ESCALA_LOCALIZAR for p in poligono]
            ancho_c, alto_c = max(xs) - min(xs), max(ys) - min(ys)
            if alto_c <= 0:
                continue
            if not es_chapa(ancho_c, alto_c,
                            centro_x_rel=(min(xs) + max(xs)) / 2 / ancho_v,
                            centro_y_rel=(min(ys) + max(ys)) / 2 / alto_v):
                continue
            observadas.append(Ventana(
                x1=min(xs) / ancho_v, y1=min(ys) / alto_v,
                x2=max(xs) / ancho_v, y2=max(ys) / alto_v,
            ))

    ventana = ventana_propagada(observadas)
    if ventana is None:
        return LecturaPatente(texto=None)

    por_frame: dict[int, str] = {}
    for d in enteras:
        chapa = ventana.recortar(imagenes[d.frame], (d.x1, d.y1, d.x2, d.y2))
        if chapa is None or chapa.size == 0:
            continue
        gris = cv2.cvtColor(chapa, cv2.COLOR_BGR2GRAY) if chapa.ndim == 3 else chapa
        ampliada = cv2.resize(gris, None, fx=ESCALA_LEER, fy=ESCALA_LEER,
                              interpolation=cv2.INTER_CUBIC)
        resultado, _ = ocr(
            cv2.cvtColor(ampliada, cv2.COLOR_GRAY2BGR),
            use_det=False, use_cls=False, use_rec=True,
        )
        texto = "".join(r[0] for r in (resultado or []))
        if (patente := candidato(texto)) is not None:
            por_frame[d.frame] = patente

    return votar(por_frame)


def _assert_formatos_coherentes() -> None:
    """Los formatos de acá y los patrones de `patente.py` describen lo mismo."""
    ejemplos = {"LLDDDLL": "AB123CD", "LLLDDD": "ABC123", "DDDLLL": "123ABC"}
    for formato in FORMATOS:
        if not formato_valido(ejemplos[formato]):
            raise AssertionError(f"`patente.py` no reconoce el formato {formato}")
