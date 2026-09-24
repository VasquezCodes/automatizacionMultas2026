"""Config por cámara: la línea de detención y los márgenes.

Calibración perezosa: cuando aparece una cámara desconocida se levanta
CamaraNoCalibrada y la extensión pide los dos clics en el momento.
"""

import json
from dataclasses import asdict, dataclass
from pathlib import Path, PurePosixPath
from urllib.parse import unquote, urlparse

from triage.rafaga import parsear_frame



class CamaraNoCalibrada(Exception):
    """No hay línea de detención para esta cámara. Requiere dos clics del operador."""


# Cuánto TIR se le exige a los frames del acta en una cámara sin el retardo medido.
#
# ESTO ESTUVO EN CERO Y AHORA VALE 0.2. El comentario de antes explicaba por qué
# estaba apagado y su razonamiento sigue siendo válido —conviene leerlo antes de
# tocar este número— pero medía OTRA cosa:
#
#   «en 0.6 rechazaba 33 actas de 149 y el invariante de rojo por sí solo rechaza
#   11: el margen agregaba 22 rechazos, el 15% de todas las actas, y sobre `812/B`
#   no atrapaba ni una mala que el invariante no atrapara ya.»
#
# Dos diferencias, y las dos importan:
#
# - ERA 0.6, NO 0.2. El 0.6 salía de una medición por brillo sobre la lámpara que
#   resultó equivocada: la roja encendida se sobreexpone y se quema a blanco con
#   halo amarillento, que es el modo de falla que CLAUDE.md documenta y por el que
#   se descartó la ROI. Mirando el contador y la flecha —que son rojos aparte— el
#   retardo real de `812/B` es 0.2, no 0.6. Los 22 rechazos de más eran, en buena
#   parte, el costo de un número inflado.
#
# - RECHAZABA EN VEZ DE CORRER `foto1`. Ese era el "instrumento romo": cortaba por
#   TIR y tiraba el caso entero. Con `correr_al_margen` los frames del acta se
#   ELIGEN por encima del margen, así que en la mayoría de los casos no se pierde
#   nada: `foto1` se corre un frame y el acta sale igual. Sólo se rechaza cuando no
#   queda ningún frame con la lámpara encendida antes del cruce.
#
# QUÉ LO RESPALDA HOY: cuatro cámaras con el gabinete mirado a ojo, de dos
# municipios distintos —`pocito/812/B`, `florencio_varela/FV5/B`, `156/A` y
# `182/B`— y las cuatro dan exactamente 0.2. Ninguna dio otro valor. Eso sugiere
# que el retardo es de la familia de controladores y no de cada esquina.
#
# QUÉ NO LO RESPALDA: son 4 de 65. Aplicar 0.2 a las 61 restantes es una
# extrapolación, y está tomada a sabiendas. Se apoya en que el lado malo es barato:
# en una cámara sin retardo, exigir 0.2 sólo corre `foto1` un frame más tarde, que
# es una foto igual de buena. El lado caro sería lo contrario —dar por rojo un
# frame en amarillo— y eso es lo que este número evita.
#
# Si aparece una cámara donde 0.2 se queda corto o sobra, se le pone el suyo.
MARGEN_LAMPARA_SIN_ROI = 0.2

# Cuanto antes del final de la fase roja se dejan de tomar frames para el acta.
#
# Es el ESPEJO de `margen_lampara` y por el mismo motivo fisico —la lampara y el
# contador no cambian en el mismo instante— pero en la otra punta y con otra
# magnitud. Al arrancar el rojo el desfase eran decimas; al terminarlo la lampara
# ya muestra verde bastante antes de que el contador llegue al tope.
#
# Lo destapo `FV520260811122812_T027_00B`: rojo de 75 s, con `foto2` en TIR 74.0 y
# el fin del video en 75.0, y las dos fotos con la luz ya cambiada. Un acta con el
# video terminando en verde no se sostiene delante de nadie.
#
# Dos segundos es la primera estimacion y va por camara, como todo lo demas de
# este estilo: si en alguna esquina sigue apareciendo verde, se sube ahi. Cuesta
# poco porque la mediana del TIR de cruce esta entre 3 y 5 segundos, o sea que los
# frames del acta caen al PRINCIPIO del rojo en casi todos los casos; los unicos
# que toca son los cruces tardios, que son justo los riesgosos.
#
# Y EL DESFASE NO TIENE EL MISMO SIGNO EN TODAS LAS CAMARAS. Mirado a ojo el 20/09
# en dos rafagas locales de Florencio Varela: en `BA4/A`, con rojo de 37 s, la
# lampara sigue en rojo con TIR 37.0, muestra rojo y amarillo juntos con 38.0 y
# 39.0, y recien esta en verde con 40.0; en `BA3/A`, rojo de 34 s, sigue en rojo
# con 35.0. O sea que el contador sigue contando hasta 3 s DESPUES del rojo
# nominal, mientras que en FV5 la luz ya habia cambiado antes de llegar. Por eso
# ni este margen ni la guarda del cruce (`_tir_del_cruce_imposible`) pueden tener
# una tolerancia unica: un cruce con TIR entre el rojo y el rojo + 3 va a revision
# y lo decide una persona mirando la lampara.
MARGEN_FIN_ROJO = 2.0


def clave_camara(url: str) -> str:
    """Identidad de la cámara, derivada de la ruta de la URL del frame.

    Las ráfagas vienen así::

        /<contenedor>/FOTOS/<localidad>/<n>/<cámara>/<evento>/<archivo>_NNL.jpg
                      └────────── identifica la cámara ──────┘

    El archivo vive en una carpeta por evento, así que la carpeta padre de esa es
    la cámara. Se descarta el primer segmento, que es el contenedor del storage, y
    se agrega la letra de carril, porque cada carril mira una calzada distinta y
    necesita su propia línea de detención.

    Ejemplos reales de la misma localidad y cámaras distintas::

        .../FOTOS/florencio_varela/3/FV5/FV520250326132601_T000/..._00B.jpg
        .../FOTOS/florencio_varela/3/182/18220260814145251_T000/..._00B.jpg

    Cuando la estructura no se reconoce se usa la ruta completa del directorio.
    Eso puede pedir calibrar de más si la misma cámara apareciera bajo dos rutas,
    que cuesta dos clics; el error inverso —juntar dos cámaras bajo una clave— es
    el que hay que evitar, porque aplicaría la línea de una esquina a otra y
    produciría veredictos seguros y equivocados sin ninguna señal de alarma.
    """
    partes = [p for p in PurePosixPath(unquote(urlparse(url).path)).parts if p != "/"]
    if len(partes) >= 4:
        base = "/".join(partes[1:-2])
    else:
        base = "/".join([urlparse(url).netloc, *partes[:-1]])
    frame = parsear_frame(url)
    return f"{base}/{frame.camara}" if frame and frame.camara else base


@dataclass(frozen=True)
class LineaDetencion:
    x1: int
    y1: int
    x2: int
    y2: int

    def dentro_del_tramo(self, punto: tuple[float, float]) -> bool:
        """True si el punto cae frente al TRAMO marcado, no a su prolongacion.

        `lado()` trabaja con la recta infinita, asi que sin esta comprobacion un
        vehiculo que anda a cien metros avenida arriba cruza la prolongacion de la
        linea y cuenta como si hubiera cruzado la senda. Paso en una rafaga real:
        una camioneta lejana quedaba marcada como infractora.

        Se proyecta el punto sobre el segmento; el parametro cae en [0, 1] si esta
        entre los dos extremos que se marcaron.
        """
        dx, dy = self.x2 - self.x1, self.y2 - self.y1
        largo2 = dx * dx + dy * dy
        if largo2 == 0:
            return False
        t = ((punto[0] - self.x1) * dx + (punto[1] - self.y1) * dy) / largo2
        return 0.0 <= t <= 1.0

    def lado(self, punto: tuple[float, float]) -> float:
        """Producto cruz: el signo dice de qué lado de la línea cae el punto.

        El valor absoluto crece con la distancia, así que sirve también para la
        franja de tolerancia.
        """
        x, y = punto
        return (self.x2 - self.x1) * (y - self.y1) - (self.y2 - self.y1) * (x - self.x1)

    def distancia(self, punto: tuple[float, float]) -> float:
        """Distancia a la recta en píxeles, con el mismo signo que `lado()`."""
        largo = ((self.x2 - self.x1) ** 2 + (self.y2 - self.y1) ** 2) ** 0.5
        return self.lado(punto) / largo if largo else 0.0

    def distancia_al_tramo(self, punto: tuple[float, float]) -> float:
        """Distancia al SEGMENTO, siempre positiva: al punto más cercano de él.

        Frente al tramo es la perpendicular; pasado un extremo, la distancia a
        ese extremo. Es la que dice si un vehículo pasó al costado del tramo.
        """
        dx, dy = self.x2 - self.x1, self.y2 - self.y1
        largo2 = dx * dx + dy * dy
        t = 0.0 if largo2 == 0 else max(0.0, min(1.0, (
            (punto[0] - self.x1) * dx + (punto[1] - self.y1) * dy) / largo2))
        cx, cy = self.x1 + t * dx, self.y1 + t * dy
        return ((punto[0] - cx) ** 2 + (punto[1] - cy) ** 2) ** 0.5


@dataclass(frozen=True)
class ConfigCamara:
    """Calibración de una cámara.

    Se marcan dos cosas: `linea` es el borde por donde el vehículo ENTRA a la
    senda —cruzarla en rojo es la infracción— y `salida` es por dónde termina de
    despejar la bocacalle.

    Dos marcas en vez de una porque de una caja 2D no se puede sacar dónde está el
    vehículo sobre el asfalto: su borde superior es el techo proyectado, y se
    adelanta tanto más cuanto más grande y más cerca de la cámara esté. Con dos
    marcas la pregunta deja de ser "¿dónde está el frente?" y pasa a ser "¿ya
    atravesó la franja?", que se responde con las ruedas, que sí están sobre el
    asfalto.

    La salida es una POLILÍNEA —una lista de puntos, N puntos dan N−1 tramos— y no
    un solo tramo, porque de una bocacalle se sale por más de un lado. Con un único
    borde lejano, el que cruza en rojo y dobla nunca lo atraviesa y queda como si
    no hubiera cruzado: pasó en la ráfaga 000005 de Florencio Varela, donde una
    camioneta cruzó con 29 s de rojo, dobló a la derecha y el caso entero se
    reportó como "ningún vehículo atravesó la senda".

    Los tramos van encadenados —cada uno arranca donde terminó el anterior— para
    que no quede una cuña entre dos por donde un vehículo salga sin cruzar ninguno.

    No hay tolerancia en pixeles: exigir que el vehiculo cruce la entrada Y algun
    tramo de salida ya distingue un cruce real de un roce, de uno que se detuvo
    sobre la senda o de un error de calibracion, sin un umbral elegido a ojo.
    """

    clave: str
    linea: LineaDetencion
    salida: tuple[tuple[int, int], ...] = ()
    margen_acta: int = 0
    margen_video: int = 5
    # Cuánto TIR se le exige a los cuatro frames del acta, en segundos.
    #
    # No es un margen de criterio sino de RETARDO FÍSICO: la lámpara llega tarde al
    # contador. Medido sobre 177 frames de la cámara `pocito/3/812/B`, el gabinete
    # sigue mostrando amarillo hasta TIR 0.4, y recién desde 0.6 el rojo está
    # encendido en todos. Un acta armada con frames de esa franja tiene el TIR en
    # rojo y la lámpara en amarillo: el cruce puede ser una infracción legítima y
    # la foto igual no se sostiene delante de nadie.
    #
    # Por cámara porque el retardo es del controlador de esa esquina y no hay
    # ninguna razón para que sea igual en todas. El valor por defecto es 2.5 veces
    # el retardo medido, que es lo único medido hasta ahora.
    # Lo pone `margen_por_defecto` según haya gabinete marcado o no. Se puede fijar
    # a mano y ahí manda lo que se fije.
    margen_lampara: float = MARGEN_LAMPARA_SIN_ROI
    # Que hacer cuando un frame del acta no llega al margen de la lampara.
    #
    # False rechaza el caso entero: va a revision y lo mira una persona. True
    # elige los frames del acta directamente por encima del margen y solo rechaza
    # si no queda ninguno.
    #
    # DESDE EL 20/09 ESTO YA NO MUEVE `foto1`. `foto1` es el frame previo al
    # cruce y adelante esta la linea: si ahi la lampara sigue en amarillo, el
    # caso va a revision con o sin esto. Lo que si corre es el arranque del
    # video: cuando `foto1 - 1` cae en la franja amarilla, el clip arranca en
    # `foto1`. Lo de abajo cuenta por que se prendio y sigue valiendo para eso.
    #
    # ARRANCA PRENDIDO. Estuvo apagado mientras `margen_lampara` valia 0 por
    # defecto: ahi el flag no hacia nada en casi ninguna camara y prenderlo era la
    # excepcion. Con el margen en 0.2 para todas, dejarlo apagado significaria que
    # 61 camaras sin medir empiecen a RECHAZAR casos en masa, que es exactamente
    # el "instrumento romo" que se rechazo una vez.
    #
    # Correr `foto1` es la opcion barata de las dos: en una camara sin retardo
    # mueve la foto un frame mas tarde y listo; rechazar manda a revision manual
    # una infraccion que puede ser buena. Medido sobre `pocito/3/812/B`: sin esto,
    # esa camara mandaba a revision 9 de cada 120 actas cuyo vehiculo habia
    # cruzado en rojo.
    #
    # En `False` vuelve al comportamiento viejo: el caso entero va a revision si
    # algun campo no llega al margen.
    correr_al_margen: bool = True
    margen_fin_rojo: float = MARGEN_FIN_ROJO
    # SI `foto1` ADMITE AL VEHICULO CORTADO POR EL BORDE DEL CUADRO.
    #
    # Con esto en True, una primera foto donde el vehiculo no entra entero -solo
    # el capo asomando por abajo- no vale, y el caso va a REVISION. Es lo unico
    # que decide hoy. Hasta el 20/09 tambien convertia en requisito un margen de
    # frames antes del cruce (`margen_foto1`, con su `tope_foto1`), y eso ya no
    # existe: `foto1` es el frame previo al cruce, con el vehiculo a lo sumo
    # medio adelantado sobre la senda (ver `evidencia._frame_del_acta`), sin
    # margen ni tope que configurar. Las claves viejas en el JSON se ignoran.
    #
    # Esta puesto en las 158 camaras calibradas al 20/09.
    foto1_estricta: bool = False
    # Donde esta el semaforo en el cuadro, para AMPLIARLO en la mesa de revision:
    # `(x1, y1, x2, y2)` en pixeles del cuadro original, o `None` si todavia nadie
    # lo marco. NO ES UNA ROI DE LECTURA: ningun codigo mira esos pixeles. La
    # lectura de la lampara se descarto (ver CLAUDE.md); esto solo le dice a la
    # mesa que parte de la foto mostrarle grande a una persona, que es la que mira.
    zoom_semaforo: tuple[int, int, int, int] | None = None

    @property
    def tramos_salida(self) -> list[LineaDetencion]:
        return [
            LineaDetencion(ax, ay, bx, by)
            for (ax, ay), (bx, by) in zip(self.salida, self.salida[1:], strict=False)
        ]


def _salida_de(datos: dict) -> tuple[tuple[int, int], ...]:
    """La polilínea de salida, leyendo también las calibraciones viejas.

    Antes se guardaba un solo tramo bajo `linea_hasta`. Es exactamente una
    polilínea de dos puntos, así que las cámaras ya calibradas siguen valiendo sin
    tocarlas; ganan los tramos de más cuando alguien las vuelva a marcar.
    """
    puntos = datos.get("salida")
    if puntos is None:
        hasta = datos.get("linea_hasta")
        if not hasta:
            return ()
        puntos = [[hasta["x1"], hasta["y1"]], [hasta["x2"], hasta["y2"]]]
    return tuple((int(x), int(y)) for x, y in puntos)


def _zoom_de(datos: dict) -> tuple[int, int, int, int] | None:
    """El rectangulo del semaforo, o `None` si la camara no lo tiene marcado."""
    zoom = datos.get("zoom_semaforo")
    return tuple(int(v) for v in zoom) if zoom else None


class RepositorioCamaras:
    def __init__(self, ruta: Path) -> None:
        self.ruta = Path(ruta)

    def _leer(self) -> dict:
        if not self.ruta.exists():
            return {}
        return json.loads(self.ruta.read_text(encoding="utf-8"))

    def obtener(self, clave: str) -> ConfigCamara:
        datos = self._leer().get(clave)
        if datos is None:
            raise CamaraNoCalibrada(
                f"la cámara '{clave}' no está calibrada: falta la línea de detención"
            )
        return ConfigCamara(
            clave=clave,
            linea=LineaDetencion(**datos["linea"]),
            salida=_salida_de(datos),
            margen_acta=datos["margen_acta"],
            margen_video=datos["margen_video"],
            margen_lampara=datos.get("margen_lampara", MARGEN_LAMPARA_SIN_ROI),
            correr_al_margen=bool(datos.get("correr_al_margen", True)),
            foto1_estricta=bool(datos.get("foto1_estricta", False)),
            margen_fin_rojo=datos.get("margen_fin_rojo", MARGEN_FIN_ROJO),
            zoom_semaforo=_zoom_de(datos),
        )

    def guardar(self, config: ConfigCamara) -> None:
        todas = self._leer()
        entrada = asdict(config)
        entrada.pop("clave")
        todas[config.clave] = entrada
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(todas, indent=2), encoding="utf-8")
