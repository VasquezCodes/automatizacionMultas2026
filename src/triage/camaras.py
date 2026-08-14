"""Config por cámara: la línea de detención y los márgenes.

Calibración perezosa: cuando aparece una cámara desconocida se levanta
CamaraNoCalibrada y la extensión pide los dos clics en el momento.
"""

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

from triage.rafaga import parsear_frame

RUTA_CAMARA = re.compile(r"/DATA/([^/]+)/([^/]+)/")


class CamaraNoCalibrada(Exception):
    """No hay línea de detención para esta cámara. Requiere dos clics del operador."""


def clave_camara(url: str) -> str:
    """Identidad de la cámara: localidad, número y carril.

    Sale de la ruta de la URL, que es exacto y gratis. Si la ruta no matchea,
    cae al host como último recurso.
    """
    m = RUTA_CAMARA.search(urlparse(url).path)
    base = f"{m.group(1)}/{m.group(2)}" if m else urlparse(url).netloc
    frame = parsear_frame(url)
    return f"{base}/{frame.camara}" if frame and frame.camara else base


@dataclass(frozen=True)
class LineaDetencion:
    x1: int
    y1: int
    x2: int
    y2: int

    def lado(self, punto: tuple[float, float]) -> float:
        """Producto cruz: el signo dice de qué lado de la línea cae el punto.

        El valor absoluto crece con la distancia, así que sirve también para la
        franja de tolerancia.
        """
        x, y = punto
        return (self.x2 - self.x1) * (y - self.y1) - (self.y2 - self.y1) * (x - self.x1)


@dataclass(frozen=True)
class ConfigCamara:
    clave: str
    linea: LineaDetencion
    tolerancia_px: int = 15
    margen_acta: int = 3
    margen_video: int = 5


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
            tolerancia_px=datos["tolerancia_px"],
            margen_acta=datos["margen_acta"],
            margen_video=datos["margen_video"],
        )

    def guardar(self, config: ConfigCamara) -> None:
        todas = self._leer()
        entrada = asdict(config)
        entrada.pop("clave")
        todas[config.clave] = entrada
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(todas, indent=2), encoding="utf-8")
