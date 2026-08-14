"""Detección y seguimiento de vehículos con YOLO + ByteTrack.

Geometría de vista trasera: el vehículo entra cerca de la cámara y se aleja al
cruzar. Por eso el FRENTE del vehículo es el borde SUPERIOR de la caja, no el
inferior. Usar el ancla por defecto de supervision (centro-inferior) mediría la
cola y correría el veredicto sistemáticamente hacia "hay infracción".
"""

from dataclasses import dataclass, field
from functools import cache

import numpy as np

# COCO: 2=car, 3=motorcycle, 5=bus, 7=truck
CLASES_VEHICULO = (2, 3, 5, 7)
CONFIANZA_MINIMA = 0.4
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


@cache
def _modelo():
    from ultralytics import YOLO

    return YOLO("yolo11n.pt")


def detectar_trazas(imagenes: dict[int, np.ndarray]) -> list[Traza]:
    """Corre YOLO+ByteTrack sobre la ráfaga ordenada y agrupa por track_id."""
    import supervision as sv

    tracker = sv.ByteTrack()
    por_track: dict[int, list[Deteccion]] = {}

    for indice in sorted(imagenes):
        resultado = _modelo()(imagenes[indice], verbose=False)[0]
        detecciones = sv.Detections.from_ultralytics(resultado)
        detecciones = detecciones[
            np.isin(detecciones.class_id, CLASES_VEHICULO)
            & (detecciones.confidence > CONFIANZA_MINIMA)
        ]
        seguidas = tracker.update_with_detections(detecciones)
        for (x1, y1, x2, y2), track_id, confianza in zip(
            seguidas.xyxy, seguidas.tracker_id, seguidas.confidence, strict=True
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
