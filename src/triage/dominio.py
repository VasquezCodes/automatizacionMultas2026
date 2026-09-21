from dataclasses import dataclass
from enum import StrEnum


class Decision(StrEnum):
    INFRACCION = "INFRACCION"
    NO_INFRACCION = "NO_INFRACCION"
    REVISION = "REVISION"
    # El unico desenlace que CIERRA un caso sin que lo mire una persona. Los otros
    # tres son reversibles: `Siguiente` devuelve el caso a la cola. Este aprieta
    # `Anular` en el portal, que no se deshace, asi que tiene valor propio en vez
    # de viajar escondido dentro de REVISION.
    ANULAR = "ANULAR"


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
    """Los umbrales del cruce, y el último frame en que todavía no había cruzado.

    c_inicio: el frente del vehículo pasa la línea. Instante de la infracción.
    c_fin: el vehículo terminó de pasar la línea.
    c_previo: el último frame en que se lo vio TODAVÍA DETRÁS de la línea.

    `c_previo` es lo que ACOTA el cruce. `c_inicio` sólo dice cuándo se lo vio del
    otro lado, y entre un frame y el siguiente pasan décimas: el cruce ocurrió en
    algún momento de ese intervalo, no en `c_inicio`. Para afirmar que fue en rojo
    hace falta que el intervalo ENTERO caiga dentro del rojo, y eso lo decide
    `c_previo`, no `c_inicio`.

    Es `None` cuando nunca se lo vio detrás de la línea —aparece ya cruzando—. Ahí
    el cruce no está acotado por ningún lado y no se puede afirmar cuándo ocurrió.

    c_mitad: el último frame, hasta `c_previo`, en que el vehículo tiene como mucho
    la MITAD sobre la senda. Es hasta dónde puede ir la primera foto del acta: en
    `c_previo` las ruedas todavía no pasaron la línea, pero en vista trasera el
    frente puede estar ya casi entero sobre la senda, y esa foto el cliente la
    rechaza. `None` cuando no hay ninguno: el vehículo aparece ya casi encima de
    la línea. Lo mide `cruce.analizar_cruces` con la caja del detector.

    c_antes: el último frame, hasta `c_previo`, con el vehículo ANTES de la línea
    —a lo sumo el paragolpes sobre ella—. Es el que se PREFIERE para la primera
    foto; `c_mitad` es el límite que el cliente acepta cuando ése no sirve. `None`
    cuando no lo hay, y ahí manda `c_mitad` solo.
    """
    c_inicio: int
    c_fin: int
    c_previo: int | None = None
    c_mitad: int | None = None
    c_antes: int | None = None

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
