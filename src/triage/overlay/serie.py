"""Lectura del TIR de una ráfaga completa, combinando ambos lectores del overlay.

Dentro de un evento vale `TIR = timestamp − constante`, donde la constante es el
instante en que arrancó el rojo. No depende del intervalo entre capturas, que
varía de cámara en cámara.

De ahí sale lo que hace este módulo: el lector de TIR y el de fecha no fallan en
los mismos frames, así que donde falla uno se puede despejar con el otro. La
recuperación es exacta, no estimada — la constante se calcula con los frames
donde ambos lectores coinciden.

Sirve además para ordenar el tramo en amarillo, donde todos los frames valen
TIR 0.0 y no se pueden distinguir entre sí. El timestamp los separa.
"""

from dataclasses import dataclass

import numpy as np

from triage.overlay.ocr import FechaIlegible, TIRIlegible, leer_fecha, leer_tir

# El overlay tiene resolución de décimas: una dispersión mayor entre las
# constantes calculadas no es redondeo, es una lectura equivocada.
TOLERANCIA = 0.05


class RafagaIlegible(Exception):
    """No se pudo determinar el TIR de ningún frame de la ráfaga."""


@dataclass(frozen=True)
class LecturaFrame:
    indice: int
    tir: float
    instante: float | None      # segundos del día, cuando la fecha se pudo leer
    recuperado: bool            # True si el TIR salió por resta y no de su propia banda


def _constante(directas: dict[int, tuple[float, float]]) -> float | None:
    """Instante en que arrancó el rojo, según los frames con ambas lecturas."""
    if not directas:
        return None
    valores = [instante - tir for tir, instante in directas.values()]
    if max(valores) - min(valores) > TOLERANCIA:
        return None
    return sum(valores) / len(valores)


def leer_rafaga(imagenes: dict[int, np.ndarray]) -> list[LecturaFrame]:
    """Devuelve el TIR de cada frame que se haya podido determinar, ordenado.

    Los frames cuyo TIR no se pudo leer ni recuperar quedan fuera: el llamador
    decide si eso alcanza para emitir un veredicto o si el caso va a REVISION.
    """
    tir_directo: dict[int, float] = {}
    instantes: dict[int, float] = {}

    for indice, imagen in sorted(imagenes.items()):
        try:
            tir_directo[indice] = leer_tir(imagen)
        except TIRIlegible:
            pass
        try:
            instantes[indice] = leer_fecha(imagen).segundos_del_dia()
        except FechaIlegible:
            pass

    ambas = {
        i: (tir_directo[i], instantes[i]) for i in tir_directo if i in instantes
    }
    constante = _constante(ambas)

    lecturas: list[LecturaFrame] = []
    for indice in sorted(imagenes):
        instante = instantes.get(indice)
        if indice in tir_directo:
            lecturas.append(
                LecturaFrame(indice, tir_directo[indice], instante, recuperado=False)
            )
        elif constante is not None and instante is not None:
            tir = round(instante - constante, 1)
            lecturas.append(LecturaFrame(indice, max(tir, 0.0), instante, recuperado=True))

    if not lecturas:
        raise RafagaIlegible(
            "no se pudo leer el TIR de ningún frame, ni directamente ni por timestamp"
        )
    return lecturas


def ordenar_temporalmente(lecturas: list[LecturaFrame]) -> list[LecturaFrame]:
    """Ordena por tiempo real, no por índice de archivo.

    Ordena por TIR y desempata por timestamp, en ese orden. El TIR es el reloj
    corrido desde que arrancó el rojo, así que crece con el tiempo y ordena solo
    todo el tramo rojo. Donde no alcanza es en el amarillo: ahí el contador está
    clavado en 0.0 y todos los frames empatan, justo donde `fotoVideoDesde` tiene
    que elegir el primero. El timestamp los separa.

    El orden inverso —timestamp primero— parece equivalente y no lo es: manda al
    final del listado los frames con TIR leído pero sin fecha, aunque su TIR los
    ubique claramente al principio. Usar el TIR como clave principal los coloca
    bien y deja el timestamp para lo único que él resuelve.
    """
    return sorted(
        lecturas,
        key=lambda l: (
            l.tir,
            l.instante if l.instante is not None else float("inf"),
            l.indice,
        ),
    )
