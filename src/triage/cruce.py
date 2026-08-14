"""Determinación de C_inicio, C_fin y la visibilidad del vehículo infractor.

C_inicio usa el FRENTE del vehículo (borde superior de la caja en vista trasera).
Es el criterio legal y el que favorece al conductor en los casos marginales.

La franja de tolerancia convierte el error de calibración en abstención en vez de
en veredicto equivocado: si el cruce ocurre pegado a la línea, el caso va a
REVISION en lugar de resolverse mal.
"""

from triage.camaras import LineaDetencion
from triage.dominio import Cruce, Visibilidad
from triage.vehiculos import Traza


class CruceMarginal(Exception):
    """El cruce ocurrió dentro de la franja de tolerancia. Va a REVISION."""


def _cruzo(linea: LineaDetencion, punto: tuple[float, float], referencia: float) -> bool:
    """True si el punto está del lado opuesto a la referencia inicial."""
    return (linea.lado(punto) * referencia) < 0


def _primer_frame_cruzando(
    traza: Traza, linea: LineaDetencion, extremo: str
) -> int | None:
    detecciones = traza.detecciones
    if not detecciones:
        return None
    punto = getattr(detecciones[0], extremo)()
    referencia = linea.lado(punto)
    if referencia == 0:
        return detecciones[0].frame
    for d in detecciones:
        if _cruzo(linea, getattr(d, extremo)(), referencia):
            return d.frame
    return None


def _distancia_minima_al_cruzar(
    traza: Traza, linea: LineaDetencion, c_inicio: int
) -> float:
    """Cuán cerca de la línea pasó el frente en los frames alrededor del cruce."""
    cercanos = [d for d in traza.detecciones if abs(d.frame - c_inicio) <= 1]
    return min(abs(linea.lado(d.frente())) for d in cercanos)


def analizar_cruce(
    trazas: list[Traza],
    linea: LineaDetencion,
    tolerancia_px: int,
    tamano: tuple[int, int],
) -> tuple[Cruce, Visibilidad] | None:
    """Devuelve el cruce y la visibilidad del infractor, o None si nadie cruzó."""
    ancho, alto = tamano

    candidatas = [
        (t, c)
        for t in trazas
        if (c := _primer_frame_cruzando(t, linea, "frente")) is not None
    ]
    if not candidatas:
        return None

    # El infractor es el primero en cruzar.
    traza, c_inicio = min(candidatas, key=lambda par: par[1])

    # La longitud de la línea normaliza el producto cruz a píxeles.
    largo = ((linea.x2 - linea.x1) ** 2 + (linea.y2 - linea.y1) ** 2) ** 0.5 or 1.0
    if _distancia_minima_al_cruzar(traza, linea, c_inicio) / largo < tolerancia_px:
        raise CruceMarginal(
            f"el frente del vehículo pasó a menos de {tolerancia_px}px de la línea "
            f"en el frame {c_inicio}"
        )

    c_fin = _primer_frame_cruzando(traza, linea, "centro_inferior") or c_inicio

    visibles = [d for d in traza.detecciones if d.frame <= c_fin]
    completos = [d for d in visibles if not d.toca_borde(ancho, alto)]

    return (
        Cruce(c_inicio=c_inicio, c_fin=c_fin),
        Visibilidad(
            v_completo=min((d.frame for d in completos), default=None),
            v_parcial=min((d.frame for d in visibles), default=None),
        ),
    )
