"""Lectura de la línea `Fecha:` del overlay inferior.

Mismo mecanismo que el TIR: correlación normalizada con máscara, sin binarizar.

Sirve para dos cosas. Da el instante exacto de cada frame con resolución de
décimas, y permite un control cruzado gratis: dentro de un evento, la diferencia
entre el timestamp y el TIR tiene que ser constante, porque ambos miden el mismo
reloj desde orígenes distintos. Si deja de serlo, alguno de los dos se leyó mal.
"""

from dataclasses import dataclass

import numpy as np

from triage.overlay.digitos import preparar_para_correlacion
from triage.overlay.lector import _picos

# Medido sobre imágenes de 2560x1440; en fracciones para que escale.
BANDA_Y = (1330 / 1440, 1395 / 1440)
VENTANA_X = (160 / 2560, 1150 / 2560)   # después de "Fecha:", hasta el final de la línea
ALTO_DIGITO = 32 / 1440                 # más chico que el del TIR: la línea de abajo usa cuerpo menor


class FechaIlegible(Exception):
    """No se pudo leer la línea de fecha. El caso va a REVISION."""


@dataclass(frozen=True)
class Marca:
    """Un instante del overlay, con décimas."""
    anio: int
    mes: int
    dia: int
    hora: int
    minuto: int
    segundo: float

    def segundos_del_dia(self) -> float:
        return self.hora * 3600 + self.minuto * 60 + self.segundo


def _digitos(imagen: np.ndarray, plantillas: dict[str, np.ndarray]) -> str:
    alto, ancho = imagen.shape[:2]
    y0, y1 = int(alto * BANDA_Y[0]), int(alto * BANDA_Y[1])
    x0, x1 = int(ancho * VENTANA_X[0]), int(ancho * VENTANA_X[1])
    banda = imagen[y0:y1, x0:x1]
    if banda.ndim == 3:
        import cv2

        banda = cv2.cvtColor(banda, cv2.COLOR_BGR2GRAY)

    alto_digito = max(int(round(alto * ALTO_DIGITO)), 8)
    preparadas = preparar_para_correlacion(plantillas, alto_digito)
    return "".join(e[2] for e in _picos(banda, preparadas) if e[2].isdigit())


def leer_fecha(imagen: np.ndarray, plantillas: dict[str, np.ndarray]) -> Marca:
    """Parsea `AAAA/MM/DD HHh MMmin SS.Ss` a partir de la secuencia de dígitos.

    El formato es fijo, así que la posición de cada campo se deduce del largo:
    8 dígitos de fecha, 2 de hora, 2 de minuto, y el resto son los segundos, cuya
    última cifra es la décima.
    """
    if not plantillas:
        raise FechaIlegible("no hay plantillas de dígitos cargadas")

    d = _digitos(imagen, plantillas)
    if len(d) < 14 or len(d) > 15:
        raise FechaIlegible(
            f"se esperaban 14 o 15 dígitos en la línea de fecha, se leyeron {len(d)}: '{d}'"
        )

    cola = d[12:]                       # segundos: 2 o 3 dígitos, el último es la décima
    segundo = float(f"{cola[:-1]}.{cola[-1]}")
    return Marca(
        anio=int(d[0:4]),
        mes=int(d[4:6]),
        dia=int(d[6:8]),
        hora=int(d[8:10]),
        minuto=int(d[10:12]),
        segundo=segundo,
    )
