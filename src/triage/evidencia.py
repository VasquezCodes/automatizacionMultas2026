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

    piso = _piso_acta(r, visibilidad, cruce.c_fin)
    if piso is None:
        return ResultadoEvidencia(
            Decision.REVISION,
            "no existe ningún frame con el rojo iniciado y el vehículo visible "
            "antes de que termine de cruzar",
        )
    foto1, calidad = piso

    foto2 = cruce.c_fin + margen_acta
    if foto2 > ultimo:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"la ráfaga termina en el frame {ultimo}, antes de mostrar al vehículo "
            f"habiendo despejado la intersección (haría falta el frame {foto2})",
        )

    video_desde = r
    video_hasta = min(foto2 + margen_video, ultimo)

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
