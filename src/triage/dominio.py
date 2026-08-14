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
    """Los cuatro frames que van al formulario."""
    foto1: int
    foto2: int
    video_desde: int
    video_hasta: int
    calidad_foto1: CalidadFoto1
