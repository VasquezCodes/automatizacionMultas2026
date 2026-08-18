from dataclasses import dataclass
from enum import StrEnum


class Decision(StrEnum):
    INFRACCION = "INFRACCION"
    NO_INFRACCION = "NO_INFRACCION"
    REVISION = "REVISION"


class EstadoSemaforo(StrEnum):
    ROJO = "ROJO"
    AMARILLO = "AMARILLO"
    ND = "ND"


class CalidadFoto1(StrEnum):
    COMPLETO = "COMPLETO"
    PARCIAL = "PARCIAL"


@dataclass(frozen=True)
class Frame:
    """Un frame de la ráfaga con su TIR leído del overlay."""
    indice: int
    tir: float


@dataclass(frozen=True)
class Cruce:
    """Los dos umbrales del cruce.

    c_inicio: el frente del vehículo pasa la línea. Instante de la infracción.
    c_fin: el vehículo terminó de pasar la línea.
    """
    c_inicio: int
    c_fin: int

    def __post_init__(self) -> None:
        if self.c_fin < self.c_inicio:
            raise ValueError(
                f"c_fin ({self.c_fin}) no puede ser anterior a c_inicio ({self.c_inicio})"
            )


@dataclass(frozen=True)
class Visibilidad:
    """Primeros frames en que el vehículo infractor es utilizable."""
    v_completo: int | None
    v_parcial: int | None


@dataclass(frozen=True)
class Evidencia:
    """Los cuatro frames que van al formulario.

    `foto2` y `video_hasta` pueden faltar. Los dos cuelgan del frame en que el
    vehiculo despeja la bocacalle, y hay un caso donde ese frame no se conoce: se
    perdio el seguimiento antes de verlo salir. Ahi el caso va a REVISION, pero
    foto1 y el inicio del video si se pueden calcular y se entregan igual — tirar
    lo que se sabe obliga al operador a tipear cuatro campos en vez de dos.
    """
    foto1: int
    foto2: int | None
    video_desde: int
    video_hasta: int | None
    calidad_foto1: CalidadFoto1
