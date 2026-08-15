"""Quién cruzó la línea de detención, cuándo, y con cuánta certeza.

Una ráfaga puede tener VARIOS infractores: si dos vehículos cruzan en rojo, se
multa a los dos. Por eso acá se devuelven todos los que cruzaron, no el primero.

La posición del vehículo se mide por sus RUEDAS: el punto inferior de la caja.
Es la única medición que está sobre el asfalto, igual que la línea, así que la
comparación es geométricamente válida.

El borde SUPERIOR de la caja no sirve, aunque parezca el "frente" en vista
trasera. Es el techo proyectado en la imagen, y se adelanta tanto más cuanto más
grande y más cerca de la cámara esté el vehículo. Dos casos medidos:

- Un auto DETENIDO antes de la senda tenía el borde superior 15 px pasado
  mientras sus ruedas seguían a 400 px. Habría recibido una multa estando parado.
- Un camión de carga aparecía en cuadro con el borde superior —el techo del
  acoplado— ya pasada la línea, cuando todavía le faltaban varios metros.

El costo de medir por las ruedas es que llegan TARDE: son la parte trasera, así
que un vehículo que entró en amarillo puede terminar de cruzar ya en rojo. Por eso
`MARGEN_DUDA_SEG`: si las ruedas cruzan con el rojo recién arrancado, el caso va a
REVISION en vez de a multa. Todo lo que no se puede afirmar termina en REVISION,
nunca en un veredicto por defecto.
"""

from dataclasses import dataclass

from triage.camaras import LineaDetencion
from triage.dominio import Cruce, Visibilidad
from triage.vehiculos import Traza


# Segundos de rojo por debajo de los cuales no se afirma la infracción. Las ruedas
# son la parte trasera del vehículo, así que cruzan después que su frente: con el
# rojo recién arrancado, el frente pudo haber pasado todavía en amarillo. El valor
# cubre el tiempo que tarda un vehículo largo en pasar su propio largo por la
# línea a velocidad de calle.
MARGEN_DUDA_SEG = 1.0


class CruceMarginal(Exception):
    """El cruce ocurrió dentro de la franja de tolerancia. Va a REVISION."""


@dataclass(frozen=True)
class Infractor:
    """Un vehículo que cruzó la línea, con su cruce y su visibilidad."""

    traza: Traza
    cruce: Cruce
    visibilidad: Visibilidad


@dataclass(frozen=True)
class Dudoso:
    """Un vehículo que cruzó pero cuyo cruce no se puede afirmar. Va a REVISION."""

    traza: Traza
    motivo: str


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


def analizar_cruces(
    trazas: list[Traza],
    linea: LineaDetencion,
    tolerancia_px: int,
    tamano: tuple[int, int],
    linea_hasta: LineaDetencion | None = None,
) -> tuple[list[Infractor], list[Dudoso]]:
    """Todos los vehículos que cruzaron la senda, y los que no se pueden afirmar.

    Devuelve TODOS y no el primero: si dos cruzan en rojo, se multa a los dos.

    `linea` es el borde por donde el vehículo entra a la senda y `linea_hasta` el
    borde lejano. Sin la segunda se usa la primera para las dos cosas, que es lo
    que había antes y es menos preciso: no distingue "entró a la senda" de "la
    despejó", y esa distinción es la que separa `foto1` de `foto2`.
    """
    ancho, alto = tamano
    salida = linea_hasta or linea
    largo = ((linea.x2 - linea.x1) ** 2 + (linea.y2 - linea.y1) ** 2) ** 0.5 or 1.0

    infractores: list[Infractor] = []
    dudosos: list[Dudoso] = []
    for traza in trazas:
        entra = _primer_frame_cruzando(traza, linea, "centro_inferior")
        if entra is None:
            continue    # las ruedas nunca pasaron la línea: no cruzó

        # ¿Llegó claramente al otro lado, o apenas rozó la línea?
        #
        # No sirve mirar la distancia EN el frame del cruce: ahí el vehículo está
        # pegado a la línea por definición, y con ese criterio todo cruce resulta
        # marginal. Lo que distingue un cruce real de un roce es cuánto se aleja
        # después. La franja convierte el error de calibración en abstención en vez
        # de en un veredicto equivocado.
        despues = [d for d in traza.detecciones if d.frame >= entra]
        alejamiento = max(abs(linea.lado(d.centro_inferior())) for d in despues) / largo
        if alejamiento < tolerancia_px:
            dudosos.append(Dudoso(
                traza,
                f"el vehículo apenas rozó la línea en el frame {entra}, sin llegar a "
                f"{tolerancia_px}px del otro lado: la calibración no alcanza para decidir",
            ))
            continue

        sale = _primer_frame_cruzando(traza, salida, "centro_inferior") or entra
        visibles = [d for d in traza.detecciones if d.frame <= max(entra, sale)]
        completos = [d for d in visibles if not d.toca_borde(ancho, alto)]
        infractores.append(Infractor(
            traza=traza,
            cruce=Cruce(c_inicio=entra, c_fin=max(entra, sale)),
            visibilidad=Visibilidad(
                v_completo=min((d.frame for d in completos), default=None),
                v_parcial=min((d.frame for d in visibles), default=None),
            ),
        ))

    infractores.sort(key=lambda i: i.cruce.c_inicio)
    return infractores, dudosos


def analizar_cruce(
    trazas: list[Traza],
    linea: LineaDetencion,
    tolerancia_px: int,
    tamano: tuple[int, int],
) -> tuple[Cruce, Visibilidad] | None:
    """El primero en cruzar. Compatibilidad: preferir `analizar_cruces`."""
    infractores, dudosos = analizar_cruces(trazas, linea, tolerancia_px, tamano)
    if not infractores:
        if dudosos:
            raise CruceMarginal(dudosos[0].motivo)
        return None
    return infractores[0].cruce, infractores[0].visibilidad
