"""Quién cruzó la senda peatonal y cuándo.

La regla, en tres puntos:

1. El semáforo tiene que estar en rojo.
2. Tiene que aparecer algún vehículo.
3. Un vehículo es candidato si cruza la línea de entrada de la senda Y la de
   salida. Cruzar las dos es lo que distingue un cruce real de un roce, de un
   vehículo que se detuvo sobre la senda, o de un error de calibración — sin
   necesidad de una tolerancia en píxeles.

Las líneas son TRAMOS, no rectas infinitas: el cruce solo cuenta si ocurre entre
los dos puntos que se marcaron. Sin eso, un vehículo que anda a cien metros
avenida arriba cruza la prolongación de la línea y queda marcado como infractor.

La posición del vehículo se mide por sus RUEDAS: el punto inferior de la caja. Es
la única parte que está sobre el asfalto, igual que las líneas, así que la
comparación es geométricamente válida.

El borde SUPERIOR de la caja no sirve, aunque parezca el "frente" en vista
trasera. Es el techo proyectado en la imagen, y se adelanta tanto más cuanto más
grande y más cerca de la cámara esté el vehículo. Dos casos medidos: un auto
DETENIDO antes de la senda tenía ese borde 15 px pasado con las ruedas todavía a
400 px, y un camión aparecía en cuadro con el techo del acoplado ya pasado cuando
le faltaban metros.
"""

from dataclasses import dataclass

from triage.camaras import LineaDetencion
from triage.dominio import Cruce, Visibilidad
from triage.vehiculos import Traza


@dataclass(frozen=True)
class Infractor:
    """Un vehículo que atravesó la senda, con su cruce y su visibilidad."""

    traza: Traza
    cruce: Cruce
    visibilidad: Visibilidad


def _cruzo(linea: LineaDetencion, punto: tuple[float, float], referencia: float) -> bool:
    """True si el punto está del lado opuesto a la referencia inicial."""
    return (linea.lado(punto) * referencia) < 0


def _primer_frame_cruzando(traza: Traza, linea: LineaDetencion) -> int | None:
    """Frame en que las ruedas del vehículo pasan al otro lado de la línea."""
    detecciones = traza.detecciones
    if not detecciones:
        return None
    referencia = linea.lado(detecciones[0].centro_inferior())
    if referencia == 0:
        return detecciones[0].frame
    for d in detecciones:
        punto = d.centro_inferior()
        if _cruzo(linea, punto, referencia) and linea.dentro_del_tramo(punto):
            return d.frame
    return None


def analizar_cruces(
    trazas: list[Traza],
    entrada: LineaDetencion,
    salida: LineaDetencion,
    tamano: tuple[int, int],
) -> list[Infractor]:
    """Los vehículos que atravesaron la senda, en orden de llegada.

    Devuelve TODOS y no el primero: si dos cruzan en rojo, se multa a los dos.
    """
    ancho, alto = tamano
    infractores = []
    for traza in trazas:
        entra = _primer_frame_cruzando(traza, entrada)
        sale = _primer_frame_cruzando(traza, salida)
        if entra is None or sale is None or sale < entra:
            continue    # no atravesó la senda

        visibles = [d for d in traza.detecciones if d.frame <= sale]
        completos = [d for d in visibles if not d.toca_borde(ancho, alto)]
        infractores.append(Infractor(
            traza=traza,
            cruce=Cruce(c_inicio=entra, c_fin=sale),
            visibilidad=Visibilidad(
                v_completo=min((d.frame for d in completos), default=None),
                v_parcial=min((d.frame for d in visibles), default=None),
            ),
        ))

    infractores.sort(key=lambda i: i.cruce.c_inicio)
    return infractores
