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
    margen_foto1: int = 3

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
            margen_foto1=datos.get("margen_foto1", 3),
            margen_video=datos["margen_video"],
        )

    def guardar(self, config: ConfigCamara) -> None:
        todas = self._leer()
        entrada = asdict(config)
        entrada.pop("clave")
        todas[config.clave] = entrada
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(todas, indent=2), encoding="utf-8")
