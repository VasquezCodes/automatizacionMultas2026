"""Selección de los cuatro frames de evidencia.

Función pura sobre enteros. Es la pieza legalmente crítica del sistema y por eso
está separada de toda la visión: se testea completa sin una sola imagen.

Regla (ver spec §6):

    veredicto:  C_inicio < R  →  NO_INFRACCION (cruzó en amarillo)
                C_inicio ≥ R  →  INFRACCION

    video_desde = foto1 − 1             ← siempre un frame antes del acta
    foto1       = último frame en rojo hasta `C_inicio − margen_foto1`, visible
                = R − 1 si no hay ninguno (cruce pegado al arranque del rojo)
                = REVISION si tampoco
    foto2       = C_fin + margen_acta
    video_hasta = foto2 + margen_video, acotado al último frame

`foto1` es el único de los cuatro que no está sujeto al invariante de rojo: no
prueba que el semáforo estuviera en rojo —eso lo prueba el TIR del frame del
cruce— sino de dónde venía el vehículo.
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


def _frame_del_acta(
    indices: list[int], visibilidad: Visibilidad, c_inicio: int, r: int,
    margen: int = 3,
) -> tuple[int, CalidadFoto1] | None:
    """El mejor frame ANTERIOR al cruce para documentar de dónde venía el vehículo.

    `foto1` cumple una función distinta de las otras tres: no prueba que el
    semáforo estuviera en rojo —eso lo prueba el TIR del frame del cruce— sino que
    el vehículo venía desde atrás y cruzó la línea. Para eso sirve el frame que lo
    muestra sobre la línea o justo antes, no el primero de la ráfaga, donde está
    lejos o entrando al cuadro. Por eso se toma el ÚLTIMO anterior al cruce.

    `margen` es cuántos frames antes del cruce se busca. Con 1 el vehículo queda
    casi encima de la línea y no se ve de dónde venía; medido en la ráfaga 000006,
    que cruza en el frame 14, el frame útil era el 12. Con 2 seguía quedando
    demasiado encima sobre las cámaras de Florencio Varela, así que el piso pasó a
    3. Si el margen no entra —porque el vehículo aparece en escena poco antes de
    cruzar— se usa el último disponible: una foto pegada a la línea es mejor que
    ninguna, y ese respaldo es el que hace que pasarse de lejos no cueste caro.

    Es un piso, no una regla fija: cada cámara puede subirlo con `margen_foto1` en
    su configuración. El paso entre frames no es el mismo en todas —hay ráfagas con
    0.2 s entre frames y otras con 1.0 s— así que dos frames significan distinta
    distancia recorrida según la esquina.

    Se prefiere siempre un frame con el rojo ya corriendo. Sólo cuando no existe
    ninguno se acepta `r - 1`, el frame inmediatamente anterior al arranque del
    contador.

    Ese caso es real y no es una excepción cómoda: en la ráfaga 000014 el rojo
    arrancó en el mismo frame en que el auto cruzó, así que el único frame en rojo
    anterior al cruce era el del cruce mismo, con el vehículo ya pasado la línea.
    Y el contador tiene resolución de décimas y está clavado en 0.0 durante todo el
    amarillo, así que un frame con TIR 0.0 pegado al arranque pudo tener la lámpara
    roja encendida: el TIR no lo distingue.

    El límite es `r - 1` y no cualquier frame en amarillo a propósito. A dos frames
    del arranque ya no hay ambigüedad posible: ahí el semáforo estaba en amarillo.

    Cuando el margen no entra se usa el frame en rojo MÁS TEMPRANO de los que hay,
    que es el más lejos de la línea. Caer al más cercano sería quedarse justo con
    la foto que el margen viene a evitar.

    Prefiere el vehículo entero en cuadro; cae a parcial si el completo llega
    demasiado tarde. Devuelve None si ninguno de los dos sirve.
    """
    for v, calidad in (
        (visibilidad.v_completo, CalidadFoto1.COMPLETO),
        (visibilidad.v_parcial, CalidadFoto1.PARCIAL),
    ):
        if v is None:
            continue
        anteriores = [i for i in indices if v <= i < c_inicio]
        en_rojo = [i for i in anteriores if i >= r]
        if en_rojo:
            # El margen es una preferencia y no un requisito, pero cuando no entra
            # el respaldo tiene que ser el frame MAS LEJOS de la linea, no el mas
            # cerca. Antes se caia a `en_rojo[-1]`, que es el pegado a la linea:
            # justo lo que el margen viene a evitar. El efecto era al reves de lo
            # que uno espera —subir el margen de 2 a 3 movia foto1 del frame 4 al
            # 5, o sea mas encima— porque al no entrar el margen se saltaba al peor
            # candidato disponible.
            #
            # Se elige el mas cercano al objetivo `c_inicio - margen`: el ultimo de
            # los que lo alcanzan, y si ninguno lo alcanza, el primero que hay.
            holgados = [i for i in en_rojo if i <= c_inicio - margen]
            return (holgados[-1] if holgados else en_rojo[0]), calidad
        # Sin ningún frame en rojo antes del cruce: se admite el de la transición.
        if r - 1 in anteriores:
            return r - 1, calidad
    return None


def seleccionar_evidencia(
    frames: list[Frame],
    cruce: Cruce | None,
    visibilidad: Visibilidad,
    margen_acta: int,
    margen_video: int,
    salida_confirmada: bool = True,
    margen_foto1: int = 3,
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
    # No todos los frames de la ráfaga tienen TIR determinado: quedan huecos. Los
    # márgenes se cuentan en frames, así que caen en un hueco a menudo, y un frame
    # sin TIR no sirve para el acta —no se puede afirmar que ahí el semáforo
    # estuviera en rojo—. Se elige el frame determinado más cercano en la dirección
    # que corresponda, en vez de rechazar el caso por un hueco.
    determinados = sorted(tir_por_indice)

    del_acta = _frame_del_acta(determinados, visibilidad, cruce.c_inicio, r,
                               margen_foto1)

    if not salida_confirmada:
        # Revisión, pero con lo que sí se sabe. Lo único que falta cuando no se vio
        # despejar son los dos campos que cuelgan de ese frame: `foto2` y el fin
        # del video. `foto1` y el inicio no dependen de la salida, así que
        # descartarlos era tirar trabajo hecho y obligar a tipear los cuatro.
        #
        # Lo que NO se hace es rellenar `foto2` con el último frame en que se lo
        # vio: ahí el vehículo estaba todavía sobre la senda, y esa foto
        # certificaría un despeje que nadie observó.
        parcial = None
        if del_acta is not None:
            foto1, calidad = del_acta
            parcial = Evidencia(
                foto1=foto1,
                foto2=None,
                video_desde=r,
                video_hasta=None,
                calidad_foto1=calidad,
            )
        return ResultadoEvidencia(
            Decision.REVISION,
            f"cruzó la línea de detención en el frame {cruce.c_inicio} con el rojo "
            f"iniciado, pero se perdió el seguimiento en el frame {cruce.c_fin} sin "
            f"llegar a verlo despejar la bocacalle: falta elegir a mano el frame "
            f"donde despeja y el fin del video",
            parcial,
        )

    if del_acta is None:
        return ResultadoEvidencia(
            Decision.REVISION,
            "no hay ningún frame anterior al cruce que muestre al vehículo: sin eso "
            "no se puede documentar de dónde venía",
        )
    foto1, calidad = del_acta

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

    # El video arranca UN FRAME ANTES de la foto del acta, siempre.
    #
    # Esta regla se movió dos veces y conviene dejar el recorrido escrito, porque
    # el criterio no es deducible del código. Arrancaba en `r`, el primer frame en
    # rojo, y quedaba a veces DESPUÉS de `foto1` —cuando el cruce cae pegado al
    # arranque del rojo, `foto1` es `r - 1`— con el clip empezando con el vehículo
    # ya sobre la línea. Se probó `max(r, foto1 - 1)`, que respeta el rojo pero en
    # ese caso borde deja el video arrancando junto con el acta. El operador
    # eligió la forma simple: siempre un frame antes.
    #
    # La consecuencia, que él conoce: en ese caso borde el arranque cae en
    # amarillo. Por eso `fotoVideoDesde` sale del invariante de rojo. En el resto
    # de los casos —la enorme mayoría— cae en rojo igual, porque `foto1` ya lo
    # está.
    video_desde = max(0, foto1 - 1)
    # El video, al revés: se corta en el último frame determinado que no pase del
    # margen, porque estirarlo hasta un hueco no agrega nada verificable.
    video_hasta = max(i for i in determinados if i <= foto2 + margen_video)

    # `foto1` y el arranque del video quedan AFUERA del invariante. Los dos
    # muestran de dónde venía el vehículo, no que el semáforo estuviera en rojo, y
    # los dos pueden caer en amarillo cuando el cruce está pegado al arranque del
    # rojo.
    #
    # `foto2` y el fin del video sí lo exigen: son los que sostienen la
    # infracción. Ahí no hay margen — si el vehículo despejó la bocacalle con el
    # semáforo ya en verde, no hay acta que emitir.
    seleccionados = {
        "foto2": foto2,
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
