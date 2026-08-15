"""Selección de los cuatro frames de evidencia.

Función pura sobre enteros. Es la pieza legalmente crítica del sistema y por eso
está separada de toda la visión: se testea completa sin una sola imagen.

Regla (ver spec §6):

    veredicto:  C_inicio < R  →  NO_INFRACCION (cruzó en amarillo)
                C_inicio ≥ R  →  INFRACCION

    video_desde = R                     ← solo restricción de rojo
    foto1       = max(R, V_completo)    si existe y < C_fin
                = max(R, V_parcial)     si no
                = REVISION              si tampoco
    foto2       = C_fin + margen_acta
    video_hasta = foto2 + margen_video, acotado al último frame
"""

from dataclasses import dataclass

from triage.dominio import (
    CalidadFoto1,
    Cruce,
    Decision,
    Evidencia,
    Frame,
    Visibilidad,
)


@dataclass(frozen=True)
class ResultadoEvidencia:
    decision: Decision
    motivo: str
    evidencia: Evidencia | None = None


def _primer_frame_rojo(frames: list[Frame]) -> int | None:
    """R: el primer frame con la fase roja ya iniciada."""
    rojos = [f.indice for f in frames if f.tir > 0]
    return min(rojos) if rojos else None


def _piso_acta(
    r: int, visibilidad: Visibilidad, c_fin: int
) -> tuple[int, CalidadFoto1] | None:
    """El frame más atrás que sirve para el acta: rojo + vehículo utilizable.

    Prefiere el vehículo entero en cuadro; cae a parcial si el completo llega
    demasiado tarde. Devuelve None si ninguno de los dos sirve.
    """
    candidatos = [
        (visibilidad.v_completo, CalidadFoto1.COMPLETO),
        (visibilidad.v_parcial, CalidadFoto1.PARCIAL),
    ]
    for v, calidad in candidatos:
        if v is None:
            continue
        piso = max(r, v)
        if piso < c_fin:
            return piso, calidad
    return None


def seleccionar_evidencia(
    frames: list[Frame],
    cruce: Cruce | None,
    visibilidad: Visibilidad,
    margen_acta: int,
    margen_video: int,
    salida_confirmada: bool = True,
) -> ResultadoEvidencia:
    if not frames:
        return ResultadoEvidencia(Decision.REVISION, "ráfaga vacía")

    tir_por_indice = {f.indice: f.tir for f in frames}
    ultimo = max(tir_por_indice)

    r = _primer_frame_rojo(frames)
    if r is None:
        return ResultadoEvidencia(
            Decision.REVISION,
            "la ráfaga no contiene ningún frame con la fase roja iniciada",
        )

    if cruce is None:
        return ResultadoEvidencia(
            Decision.NO_INFRACCION, "el vehículo no cruza la línea de detención"
        )

    if cruce.c_inicio < r:
        return ResultadoEvidencia(
            Decision.NO_INFRACCION,
            f"cruzó en amarillo: el frente pasó la línea en el frame {cruce.c_inicio}, "
            f"antes de que arrancara el rojo (frame {r})",
        )

    # Después del amarillo a propósito: si cruzó antes del rojo no hay multa, y por
    # dónde salió de la bocacalle es irrelevante. Mandar eso a revisión sería
    # trabajo humano al pedo.
    if not salida_confirmada:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"cruzó la línea de detención en el frame {cruce.c_inicio} con el rojo "
            f"iniciado, pero se perdió el seguimiento en el frame {cruce.c_fin} sin "
            f"llegar a verlo despejar la bocacalle",
        )

    piso = _piso_acta(r, visibilidad, cruce.c_fin)
    if piso is None:
        return ResultadoEvidencia(
            Decision.REVISION,
            "no existe ningún frame con el rojo iniciado y el vehículo visible "
            "antes de que termine de cruzar",
        )
    foto1, calidad = piso

    # No todos los frames de la ráfaga tienen TIR determinado: quedan huecos. Los
    # márgenes se cuentan en frames, así que caen en un hueco a menudo, y un frame
    # sin TIR no sirve para el acta —no se puede afirmar que ahí el semáforo
    # estuviera en rojo—. Se elige el frame determinado más cercano en la dirección
    # que corresponda, en vez de rechazar el caso por un hueco.
    determinados = sorted(tir_por_indice)

    # `foto2` tiene que mostrar al vehículo ya despejado. El margen es una
    # PREFERENCIA, no un requisito: da una foto más holgada, pero si la ráfaga no
    # llega hasta ahí igual sirve el último frame que muestre al vehículo fuera de
    # la senda. Exigirlo mandaba a revisión casos perfectamente resueltos: un
    # vehículo que despejaba en el frame 22 de una ráfaga de 24 se rechazaba
    # porque el frame 24 no existe.
    holgados = [i for i in determinados if i >= cruce.c_fin + margen_acta]
    despejado = [i for i in determinados if i >= cruce.c_fin]
    if not despejado:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"la ráfaga termina antes de mostrar al vehículo habiendo despejado la "
            f"intersección (la despeja en el frame {cruce.c_fin})",
        )
    foto2 = holgados[0] if holgados else despejado[-1]

    video_desde = r
    # El video, al revés: se corta en el último frame determinado que no pase del
    # margen, porque estirarlo hasta un hueco no agrega nada verificable.
    video_hasta = max(i for i in determinados if i <= foto2 + margen_video)

    seleccionados = {
        "foto1": foto1,
        "foto2": foto2,
        "fotoVideoDesde": video_desde,
        "fotoVideoHasta": video_hasta,
    }
    sin_rojo = [
        f"{campo} (frame {idx}, TIR {tir_por_indice.get(idx)})"
        for campo, idx in seleccionados.items()
        if tir_por_indice.get(idx, 0.0) <= 0
    ]
    if sin_rojo:
        return ResultadoEvidencia(
            Decision.REVISION,
            "violación del invariante de rojo en: " + ", ".join(sin_rojo),
        )

    return ResultadoEvidencia(
        Decision.INFRACCION,
        f"cruzó con el rojo iniciado hace {tir_por_indice[cruce.c_inicio]:.1f}s",
        Evidencia(
            foto1=foto1,
            foto2=foto2,
            video_desde=video_desde,
            video_hasta=video_hasta,
            calidad_foto1=calidad,
        ),
    )
