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


def _agrupar(picos: list[tuple[float, int, str, int]]) -> list[str]:
    """Agrupa los dígitos en campos usando los huecos que dejan los separadores.

    El formato NO es de ancho fijo: la hora puede venir como `7h` o como `19h`, y
    los segundos como `8.5s` o `52.0s`. Cortar por posición fija falla en cuanto
    aparece una hora de un dígito. Los separadores `/`, `h`, `min` y `.` dejan
    huecos mayores que el espaciado entre dígitos de un mismo campo, así que el
    agrupamiento sale de la geometría y no de suponer largos.
    """
    digitos = [(x, s, w) for _, x, s, w in picos if s.isdigit()]
    if not digitos:
        return []

    ancho = sorted(w for _, _, w in digitos)[len(digitos) // 2]
    grupos: list[list[str]] = [[digitos[0][1]]]
    for (x_prev, _, _), (x, s, _) in zip(digitos, digitos[1:]):
        if x - x_prev > ancho * 1.35:
            grupos.append([s])
        else:
            grupos[-1].append(s)
    return ["".join(g) for g in grupos]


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
    return _agrupar(_picos(banda, preparadas))


def _valido(anio, mes, dia, hora, minuto, segundo) -> bool:
    return (
        2000 <= anio <= 2100
        and 1 <= mes <= 12
        and 1 <= dia <= 31
        and 0 <= hora <= 23
        and 0 <= minuto <= 59
        and 0 <= segundo < 60
    )


def leer_fecha(imagen: np.ndarray, plantillas: dict[str, np.ndarray]) -> Marca:
    """Parsea `AAAA/MM/DD Hh MMmin SS.Ss` agrupando por los huecos entre campos.

    El ancho de los campos varía: la hora puede tener uno o dos dígitos y los
    segundos dos o tres. Por eso los grupos salen de la geometría y no de cortar
    en posiciones fijas. Los rangos de calendario y reloj validan el resultado:
    una lectura con un dígito de más o de menos casi siempre cae fuera de rango,
    y entonces el frame se declara ilegible en vez de devolver una hora inventada.
    """
    if not plantillas:
        raise FechaIlegible("no hay plantillas de dígitos cargadas")

    grupos = _digitos(imagen, plantillas)
    # El punto decimal deja un hueco chico: a veces separa los segundos de su
    # décima en dos campos y a veces no. Las dos formas son válidas.
    if len(grupos) not in (6, 7):
        raise FechaIlegible(
            f"se esperaban 6 o 7 campos en la línea de fecha (año, mes, día, hora, "
            f"minuto, segundos), se detectaron {len(grupos)}: {grupos}"
        )

    try:
        anio, mes, dia, hora, minuto = (int(g) for g in grupos[:5])
        cola = grupos[5] if len(grupos) == 6 else grupos[5] + grupos[6]
        if len(cola) < 2:
            raise ValueError("segundos incompletos")
        segundo = int(cola[:-1]) + int(cola[-1]) / 10
    except ValueError as e:
        raise FechaIlegible(f"campos no interpretables en la fecha: {grupos}") from e
    if not _valido(anio, mes, dia, hora, minuto, segundo):
        raise FechaIlegible(f"la lectura cae fuera de rango de calendario: {grupos}")

    return Marca(anio=anio, mes=mes, dia=dia, hora=hora, minuto=minuto, segundo=segundo)
