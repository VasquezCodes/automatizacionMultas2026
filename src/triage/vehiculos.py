"""Detección y seguimiento de vehículos con YOLO11 + DeepOCSORT.

Geometría de vista trasera: el vehículo entra cerca de la cámara y se aleja al
cruzar. Por eso el FRENTE del vehículo es el borde SUPERIOR de la caja, no el
inferior. Usar el ancla por defecto de las librerías (centro-inferior) mediría la
cola y correría el veredicto sistemáticamente hacia "hay infracción".
"""

import os
from dataclasses import dataclass, field
from functools import cache
from pathlib import Path

import numpy as np

# COCO: 2=car, 3=motorcycle, 5=bus, 7=truck
CLASES_VEHICULO = (2, 3, 5, 7)
# Umbral de deteccion. Bajo a proposito: las motos se detectan con 0.3-0.5 —el
# conductor tapa la mayor parte y YOLO ve a la PERSONA con mas confianza que a la
# moto— y en la provincia son una parte grande del transito. Con 0.4 se perdian.
#
# Bajarlo es seguro porque el filtro fuerte esta despues: para ser candidato hay
# que cruzar las DOS lineas de la senda. Medido sobre tres rafagas, bajar de 0.40
# a 0.25 sumo trazas (17->19, 14->17, 21->24) y NO sumo ni un infractor falso.
CONFIANZA_MINIMA = 0.30

# Configuracion del tracker. Los dos valores que importan y por que estan asi,
# medidos sobre rafagas reales, estan documentados dentro del archivo.
RUTA_TRACKER = Path(__file__).parent / "trackers" / "deepocsort.yaml"
MARGEN_BORDE_PX = 4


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

    def toca_borde(self, ancho: int, alto: int) -> bool:
        return (
            self.x1 <= MARGEN_BORDE_PX
            or self.y1 <= MARGEN_BORDE_PX
            or self.x2 >= ancho - MARGEN_BORDE_PX
            or self.y2 >= alto - MARGEN_BORDE_PX
        )

    def area(self) -> float:
        return (self.x2 - self.x1) * (self.y2 - self.y1)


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


# Modelo de deteccion. `n` (nano) es el mas chico de la familia y NO alcanza:
# medido sobre un camion cruzando la linea, lo detectaba con 0.39-0.40 de
# confianza justo en los frames del cruce —por debajo de CONFIANZA_MINIMA— y
# ademas lo partia en dos objetos, la cabina como `car` y el conjunto como
# `truck`. El vehiculo entraba a la traza recien cuando ya habia cruzado.
#
#     modelo    camion al cruzar    moto cruzando      velocidad
#     yolo11n      0.39 - 0.40              -            52 ms/frame
#     yolo11s      0.78 - 0.84              -            88 ms/frame
#     yolo11m      0.87 - 0.91        0.34 - 0.60       214 ms/frame
#     yolo11l           -             0.47 - 0.66       271 ms/frame
#     yolo11x           -             0.41 - 0.68       511 ms/frame
#
# `l` es el punto justo: con `m` la moto caia por debajo del umbral en la mitad de
# los frames en que aparece, y `x` no mejora y cuesta el doble. Sobre una rafaga de
# 30 frames son 8 segundos, irrelevante al lado de una revision humana. Perder un
# vehiculo, en cambio, significa atribuirle la infraccion a otro.
MODELO = os.environ.get("TRIAGE_MODELO_YOLO", "yolo11l.pt")


@cache
def _modelo():
    from ultralytics import YOLO

    return YOLO(MODELO)


def detectar_trazas(imagenes: dict[int, np.ndarray]) -> list[Traza]:
    """Sigue a cada vehículo a lo largo de la ráfaga y agrupa sus detecciones.

    El orden importa: la asociación mira frames consecutivos, así que recibir la
    ráfaga desordenada le hace perder la traza. Las claves de `imagenes` son los
    índices de ráfaga de la URL, que son temporales.

    El detector es YOLO11n preentrenado en COCO, que ya trae `car`, `motorcycle`,
    `bus` y `truck`: no hay nada que entrenar y se descarga solo la primera vez.
    El seguimiento usa DeepOCSORT con la configuración de `RUTA_TRACKER`, elegida
    midiendo sobre ráfagas reales — ver los comentarios de ese archivo.
    """
    modelo = _modelo()
    # Reinicia el estado del tracker. `persist=True` mantiene las trazas entre
    # llamadas, que es lo que se quiere DENTRO de una ráfaga; sin este reinicio,
    # las trazas de un evento se arrastrarían al siguiente y podrían atribuirle el
    # cruce a un vehículo de otro caso.
    modelo.predictor = None

    por_track: dict[int, list[Deteccion]] = {}
    for indice in sorted(imagenes):
        resultado = modelo.track(
            imagenes[indice],
            persist=True,
            tracker=str(RUTA_TRACKER),
            classes=list(CLASES_VEHICULO),
            conf=CONFIANZA_MINIMA,
            verbose=False,
        )[0]
        cajas = resultado.boxes
        if cajas is None or cajas.id is None:
            continue
        for track_id, (x1, y1, x2, y2), confianza in zip(
            cajas.id.tolist(), cajas.xyxy.tolist(), cajas.conf.tolist(), strict=True
        ):
            por_track.setdefault(int(track_id), []).append(
                Deteccion(
                    frame=indice,
                    track_id=int(track_id),
                    x1=float(x1),
                    y1=float(y1),
                    x2=float(x2),
                    y2=float(y2),
                    confianza=float(confianza),
                )
            )

    return [Traza(track_id=tid, detecciones=dets) for tid, dets in por_track.items()]
