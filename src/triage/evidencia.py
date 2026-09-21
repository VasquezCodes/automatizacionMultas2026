"""Selección de los cuatro frames de evidencia.

Función pura sobre enteros. Es la pieza legalmente crítica del sistema y por eso
está separada de toda la visión: se testea completa sin una sola imagen.

Regla (ver spec §6):

    Y ningún frame del acta puede pasar la duración del rojo de la esquina: ahí
    arriba, o el TIR está mal leído o ya no había rojo.

    veredicto:  C_inicio < R  →  NO_INFRACCION (cruzó en amarillo)
                C_previo < R  →  REVISION (el cruce no queda acotado en rojo)
                C_previo ≥ R  →  INFRACCION

    video_desde = foto1 − 1 si ese frame está en rojo
                = el frame en rojo más próximo si no lo está
    foto1       = el último frame con el vehículo ANTES de la línea (`C_antes`)
                  si sirve; si no, el previo al cruce (`C_previo`) sin pasar del
                  último con a lo sumo medio vehículo adelantado (`C_mitad`);
                  en rojo y con el vehículo a la vista, o el anterior que cumpla
                = REVISION si no hay ninguno
    foto2       = C_fin + margen_acta
    video_hasta = foto2 + margen_video, acotado al último frame

Los cuatro frames del acta están en rojo. `foto1` cumple una función distinta de
las otras tres —muestra de dónde venía el vehículo, no que el semáforo estuviera
en rojo— pero igual se le exige el rojo: un acta cuya primera foto muestra el
amarillo no se sostiene delante de nadie, por más que el TIR del cruce lo pruebe.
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


# CUANTOS SEGUNDOS DESPUES DEL CRUCE PUEDE ESTAR UN FRAME DEL ACTA.
#
# Un vehiculo despeja una bocacalle en segundos. Este tope es una red contra el
# absurdo, no un criterio fino: el que decide de verdad es el techo de fin de
# rojo, y este cubre el caso en que ese techo no existe porque la camara nunca
# llego a que se le leyera la duracion del rojo.
#
# Medido sobre 1272 actas archivadas, el salto entre el cruce y `foto2`:
#
#     mediana 7 frames    p90 10    p95 12    p99 23    max 74
#     solo 14 de 1272 superan los 20 frames; solo 7 superan los 30
#
# Se elige holgado a proposito. Va en SEGUNDOS y no en frames porque el paso
# entre frames no es el mismo en todas las camaras — en Florencio Varela es de
# 0.5 s y en `rawson/3/W11/B` de 1.0 s—, asi que un tope en frames significaria
# cosas distintas en cada esquina.
SEGUNDOS_MAXIMOS_TRAS_EL_CRUCE = 30.0


def _arranque_del_video(
    foto1: int, tir_por_indice: dict[int, float], piso_rojo: float = 0.0
) -> int:
    """Dónde arranca el clip: un frame antes del acta, pero con el rojo corriendo.

    La regla se movió tres veces y conviene dejar el recorrido, porque el criterio
    no se deduce del código. Arrancaba en `r`, el primer frame en rojo, y quedaba a
    veces DESPUÉS de `foto1`. Se pasó a `foto1 - 1` fijo, que ordena bien el clip
    pero puede arrancar en amarillo. Ahora las dos cosas: un frame antes, salvo que
    ese frame no esté en rojo, y ahí el más próximo que sí lo esté.

    Dos motivos para que `foto1 - 1` no sirva, y los dos importan:

    - **Está en amarillo.** Pasa cuando `foto1` es el primer frame en rojo: el
      anterior es la transición. El más próximo en rojo es `foto1` mismo.
    - **No tiene TIR.** La ráfaga tiene huecos, y de un frame sin TIR no se puede
      afirmar que ahí el semáforo estuviera en rojo. Vale lo mismo que si estuviera
      en amarillo: no sirve para el acta.

    El arranque NUNCA queda después de `foto1`. Hubo un sub-caso donde sí —cuando
    `foto1` era el frame de transición `r - 1`, amarillo, y el rojo más próximo
    caía en `r`— y desapareció al exigirle el rojo también a `foto1`: ahora
    `foto1` siempre está en rojo, así que el peor caso es que el arranque coincida
    con ella.

    El `else foto1` final no se alcanza desde `seleccionar_evidencia`, que ya
    rechazó la ráfaga sin ningún frame en rojo. Está para que la función sea total.
    """
    candidato = foto1 - 1
    if tir_por_indice.get(candidato, 0.0) > piso_rojo:
        return candidato
    en_rojo = [
        i for i in sorted(tir_por_indice)
        if i >= candidato and tir_por_indice[i] > piso_rojo
    ]
    return en_rojo[0] if en_rojo else foto1


@dataclass(frozen=True)
class Foto1:
    """La primera foto del acta, o por qué no la hay."""
    indice: int | None
    calidad: CalidadFoto1 | None = None
    motivo: str = ""


def _frame_del_acta(
    indices: list[int], visibilidad: Visibilidad, cruce: Cruce,
    tir_por_indice: dict[int, float],
    piso_rojo: float = 0.0,
    estricta: bool = False,
) -> Foto1:
    """El frame previo al cruce, para documentar de dónde venía el vehículo.

    `foto1` cumple una función distinta de las otras tres: no prueba que el
    semáforo estuviera en rojo —eso lo prueba el TIR del frame del cruce— sino que
    el vehículo venía desde atrás y cruzó la línea. El cliente pidió el 20/09 que
    sea EL FRAME ANTERIOR A CRUZAR LA SENDA, con el vehículo como mucho medio
    adelantado sobre ella y nunca entero. Son dos cotas, y las dos vienen del
    cruce:

    - `c_previo`: el último frame con las ruedas todavía antes de la línea.
    - `c_mitad`: el último en que el vehículo está a lo sumo medio pasado, medido
      con la caja del detector (ver `cruce.fraccion_pasada`). En vista trasera
      las ruedas son la cola, así que en `c_previo` el frente puede estar ya
      casi entero sobre la senda; ahí se retrocede un frame.

    Y una preferencia, desde el 21/09: `c_antes`, el último frame con el vehículo
    ANTES de la línea. Si está en rojo y sirve, va ése; si no, `c_mitad`.

    `foto1` es el último frame que no pasa de ninguna de las dos, en rojo, con
    TIR determinado y con el vehículo a la vista. Si ese no sirve se retrocede al
    anterior que sí; hacia adelante no hay a dónde ir, porque el siguiente es el
    del cruce y ahí el vehículo ya está entero del otro lado.

    Hasta el 20/09 se exigía un mínimo de frames antes del cruce (3, después 5) y
    se elegía el más viejo hasta 15 atrás. Eso dejaba la foto lejos de la senda y
    mandaba a revisión todo cruce sin cinco frames de rojo previo.

    EL FRAME TIENE QUE ESTAR EN ROJO. Sin excepción.

    Aceptaba `r - 1` —el frame inmediatamente anterior al arranque del contador—
    cuando no había ningún frame en rojo antes del cruce. El argumento era que el
    contador tiene resolución de décimas y está clavado en 0.0 durante todo el
    amarillo, así que un frame con TIR 0.0 pegado al arranque pudo tener la lámpara
    roja encendida y el TIR no lo distingue.

    El argumento es cierto y la conclusión no sirve: "pudo estar en rojo" no es lo
    que un acta puede afirmar. Medido sobre las 146 actas archivadas, 6 salieron
    con `foto1` en amarillo por este camino, y en una de ellas el amarillo era la
    señal visible de que el TIR del cruce estaba mal leído.

    Sin este respaldo el caso va a revisión, que es lo correcto: cruzar en el
    primerísimo frame del rojo es justo el caso que merece que lo mire una persona.

    Prefiere el vehículo entero en cuadro y cae a parcial si no hay otra cosa,
    salvo con `estricta`, donde una foto con solo el capó no vale. `piso_rojo` es
    el retardo de la lámpara de la cámara: por debajo el contador dice rojo y la
    foto muestra amarillo.

    Cuando no hay foto, el motivo dice exactamente qué faltó: es lo que lee la
    persona que después decide el caso.
    """
    previo = cruce.c_previo
    if cruce.c_mitad is None:
        return Foto1(None, motivo=(
            f"en el frame {previo}, el último antes del cruce, el vehículo ya tiene "
            f"más de la mitad sobre la senda, y no hay ningún frame anterior que lo "
            f"muestre más atrás"
        ))
    tope = min(previo, cruce.c_mitad)
    # PRIMERO EL VEHÍCULO ANTES DE LA LÍNEA, DESPUÉS HASTA MEDIO VEHÍCULO. Lo que
    # el cliente pidió es el vehículo antes de la zona peatonal; medio vehículo es
    # el límite que tolera. El segundo tope es la regla de siempre, así que
    # preferir el primero no le saca el acta a ningún caso que hoy la tiene.
    topes = [tope] if cruce.c_antes is None else [min(tope, cruce.c_antes), tope]

    niveles = [(visibilidad.v_completo, CalidadFoto1.COMPLETO)]
    if not estricta:
        niveles.append((visibilidad.v_parcial, CalidadFoto1.PARCIAL))
    a_la_vista = [(v, c) for v, c in niveles if v is not None and v <= tope]
    # La calidad manda sobre la posición: un vehículo entero a caballo de la línea
    # le gana a uno antes de ella pero cortado por el borde, que es la foto que el
    # cliente rechaza. En vista trasera los frames de más atrás son los cortados.
    for v, calidad in a_la_vista:
        for hasta in topes:
            en_rojo = [
                i for i in indices
                if v <= i <= hasta and tir_por_indice.get(i, 0.0) > piso_rojo
            ]
            if en_rojo:
                return Foto1(en_rojo[-1], calidad)

    if not a_la_vista:
        parcial = visibilidad.v_parcial
        return Foto1(None, motivo=(
            f"en los frames anteriores al cruce (hasta el {tope}) el vehículo está "
            f"cortado por el borde del cuadro, y esta cámara no admite esa foto"
            if parcial is not None and parcial <= tope
            else "el vehículo no se ve en ningún frame anterior al cruce"
        ))
    desde = min(v for v, _ in a_la_vista)
    con_tir = [i for i in indices if desde <= i <= tope]
    if not con_tir:
        return Foto1(None, motivo=(
            f"ningún frame anterior al cruce, hasta el {tope}, tiene TIR "
            f"determinado con el vehículo a la vista"
        ))
    ultimo = con_tir[-1]
    tir = tir_por_indice[ultimo]
    if tir > 0:
        return Foto1(None, motivo=(
            f"el último frame antes del cruce que sirve para la primera foto es el "
            f"frame {ultimo}, con TIR {tir}, y esta cámara necesita más de "
            f"{piso_rojo}s de rojo para que la lámpara esté encendida"
        ))
    return Foto1(None, motivo=(
        f"el último frame antes del cruce que sirve para la primera foto es el "
        f"frame {ultimo} y está en amarillo (TIR {tir})"
    ))


def seleccionar_evidencia(
    frames: list[Frame],
    cruce: Cruce | None,
    visibilidad: Visibilidad,
    margen_acta: int,
    margen_video: int,
    salida_confirmada: bool = True,
    sin_salida: str = "",
    margen_lampara: float = 0.6,
    techo_tir: float | None = None,
    margen_fin_rojo: float = 2.0,
    correr_al_margen: bool = True,
    foto1_estricta: bool = False,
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

    # EL CRUCE TIENE QUE ESTAR ACOTADO DENTRO DEL ROJO.
    #
    # `c_inicio` es el frame donde se lo vio del OTRO lado de la línea, no el
    # instante en que la cruzó: entre un frame y el siguiente pasan décimas, y el
    # cruce ocurrió en algún momento de ese intervalo. Para afirmar que fue en rojo
    # hace falta que el intervalo entero caiga adentro, y eso lo decide el último
    # frame en que se lo vio TODAVÍA DETRÁS: si ese ya estaba en rojo, no hay
    # ninguna duda posible.
    #
    # Sin esto, un vehículo visto detrás de la línea en amarillo y del otro lado
    # 0.2 s después salía con acta: el cruce cae en un intervalo que empieza en
    # amarillo y nadie puede decir de qué lado del arranque ocurrió. Es el caso que
    # el operador reportó dos veces —"otra vez problemas con el amarillo"— y en la
    # muestra archivada son los TIR de cruce más bajos: 5 casos con TIR ≤ 0.2 y 9
    # con TIR ≤ 0.4, sobre 149.
    #
    # `c_previo is None` es el otro lado del mismo problema: nunca se lo vio detrás
    # de la línea, así que el cruce no está acotado por abajo por nada.
    if cruce.c_previo is None:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"nunca se vio al vehículo detrás de la línea: aparece ya cruzando en el "
            f"frame {cruce.c_inicio}, y sin eso no se puede acotar cuándo cruzó",
        )
    if cruce.c_previo < r:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"el cruce no queda acotado dentro del rojo: se lo vio detrás de la línea "
            f"en el frame {cruce.c_previo}, con el semáforo todavía en amarillo, y ya "
            f"del otro lado en el {cruce.c_inicio}. Cruzó en algún momento entre los "
            f"dos y no se puede afirmar de qué lado del arranque del rojo (frame {r})",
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

    # Con `correr_al_margen` los frames del acta se ELIGEN por encima del retardo
    # de la lampara, en vez de elegirse por el contador y rechazarse despues. Es
    # por camara porque cambia a que se le llama "en rojo" para armar el acta, y
    # eso solo tiene sentido donde el retardo esta medido.
    piso_rojo = margen_lampara if correr_al_margen else 0.0
    primera = _frame_del_acta(determinados, visibilidad, cruce, tir_por_indice,
                              piso_rojo, foto1_estricta)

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
        if primera.indice is not None:
            parcial = Evidencia(
                foto1=primera.indice,
                foto2=None,
                video_desde=_arranque_del_video(primera.indice, tir_por_indice,
                                                piso_rojo),
                video_hasta=None,
                calidad_foto1=primera.calidad,
            )
        # El motivo dice POR QUÉ no se lo vio despejar, porque son dos cosas
        # distintas —la ráfaga terminó antes de la salida marcada, o la traza se
        # cortó— y la primera se arregla recalibrando. "Se perdió el seguimiento"
        # las tapaba a las dos; ver `cruce.SinSalida`.
        porque = sin_salida or (
            f"se perdió el seguimiento en el frame {cruce.c_fin} sin llegar a "
            f"verlo despejar la bocacalle"
        )
        return ResultadoEvidencia(
            Decision.REVISION,
            f"cruzó la línea de detención en el frame {cruce.c_inicio} con el rojo "
            f"iniciado, pero {porque}: falta elegir a mano el frame donde despeja y "
            f"el fin del video",
            parcial,
        )

    if primera.indice is None:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"no hay primera foto para el acta: {primera.motivo}; el caso lo decide "
            f"una persona",
        )
    foto1, calidad = primera.indice, primera.calidad

    # `foto2` tiene que mostrar al vehículo ya despejado. El margen es una
    # PREFERENCIA, no un requisito: da una foto más holgada, pero si la ráfaga no
    # llega hasta ahí igual sirve el último frame que muestre al vehículo fuera de
    # la senda. Exigirlo mandaba a revisión casos perfectamente resueltos: un
    # vehículo que despejaba en el frame 22 de una ráfaga de 24 se rechazaba
    # porque el frame 24 no existe.
    # EL TECHO NO RECHAZA EL CASO: ACOTA DE DÓNDE SE ELIGE.
    #
    # Un frame con el TIR por encima de lo que dura el rojo de la esquina no puede
    # ir en el acta —o la lectura está mal, o ahí ya no había rojo—. Pero que el
    # contador se pase DESPUÉS no dice nada del cruce, que ocurrió antes: la
    # infracción sigue siendo válida y lo único que hay que hacer es no tomar esos
    # frames.
    #
    # Rechazar el caso entero castigaba justo los cruces al final del rojo —el que
    # se adelanta al verde—, porque `foto2` y el fin del video van después del
    # cruce y el contador les sigue subiendo. Medido el 20/08 sobre `pocito/814/A`,
    # cuyo rojo dura 71 s: el TIR del CRUCE pasa de 71 en 2 de 33 casos, pero el
    # techo aplicado a los cuatro campos rechazaba el 37%.
    # El techo lleva SU PROPIO margen. Es el espejo del piso y por el mismo motivo
    # físico —la lámpara y el contador no cambian en el mismo instante— pero de
    # otra magnitud: al arrancar el rojo el desfase son décimas, al terminarlo la
    # lámpara muestra verde bastante antes de que el contador llegue al tope.
    #
    # Lo destapó `FV520260811122812_T027_00B`: rojo de 75 s, `fotoVideoHasta` en el
    # frame 64 con TIR **75.0**. La comparación era `> techo`, y 75.0 no es mayor
    # que 75, así que entraba justo el frame del último instante — con la luz ya
    # cambiada. Un acta con el video terminando en verde no se sostiene.
    tope = None if techo_tir is None else techo_tir - margen_fin_rojo
    # SEGUNDO TOPE, INDEPENDIENTE DEL PRIMERO: cuan lejos del cruce puede estar un
    # frame del acta. Existe para cuando el de arriba NO esta — hay camaras donde
    # el OCR nunca llega a leer la duracion del rojo (7 de 127 al 26/08) y ahi el
    # acta podia documentar el despeje con el semaforo ya en verde sin que nada lo
    # frenara. Visto en `rawson/3/W11/B`: cruce en TIR 14.0 y `foto2` en TIR 88.0.
    tir_del_cruce = tir_por_indice.get(cruce.c_inicio)
    lejos = (None if tir_del_cruce is None
             else tir_del_cruce + SEGUNDOS_MAXIMOS_TRAS_EL_CRUCE)
    elegibles = [
        i for i in determinados
        if (tope is None or tir_por_indice.get(i, 0.0) < tope)
        and (lejos is None or tir_por_indice.get(i, 0.0) <= lejos)
    ]
    holgados = [i for i in elegibles if i >= cruce.c_fin + margen_acta]
    despejado = [i for i in elegibles if i >= cruce.c_fin]
    if not despejado:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"la ráfaga termina antes de mostrar al vehículo habiendo despejado la "
            f"intersección (la despeja en el frame {cruce.c_fin})"
            + (f" sin que el TIR llegue a los {techo_tir}s que dura el rojo"
               if techo_tir else ""),
        )
    foto2 = holgados[0] if holgados else despejado[-1]

    video_desde = _arranque_del_video(foto1, tir_por_indice, piso_rojo)
    # El video, al revés: se corta en el último frame determinado que no pase del
    # margen, porque estirarlo hasta un hueco no agrega nada verificable.
    video_hasta = max(i for i in elegibles if i <= foto2 + margen_video)

    # LOS CUATRO CAMPOS DEL ACTA, EN ROJO. No se negocia.
    #
    # Cada uno llega acá en rojo por construcción —`_frame_del_acta` ya no acepta
    # el frame de la transición, `_arranque_del_video` busca el rojo más próximo, y
    # `foto2` y el fin del video van después del cruce—, y aun así se comprueban
    # los cuatro. No es redundante: convierte una garantía repartida en cuatro
    # lugares distintos en algo verificado en uno solo. Si mañana alguien afloja
    # cualquiera de esos tres caminos, el caso cae en REVISION en vez de salir con
    # un acta que muestra el amarillo.
    #
    # Y esto ya pasó: se emitió un acta cuya `foto1` estaba en amarillo, y el
    # amarillo era la señal visible de que el TIR del cruce estaba mal leído.
    seleccionados = {
        "foto1": foto1,
        "foto2": foto2,
        "fotoVideoDesde": video_desde,
        "fotoVideoHasta": video_hasta,
    }
    # Y no alcanza con TIR > 0: LA LÁMPARA LLEGA TARDE AL CONTADOR.
    #
    # CUIDADO: acá decía "el gabinete de `pocito/3/812/B` sigue mostrando amarillo
    # hasta TIR 0.4, y desde 0.6 el rojo está encendido en todos", y está mal.
    # Verificado a ojo el 20/08 sobre ocho frames de esa cámara: con TIR 0.2 la
    # lámpara de arriba está apagada y la del medio amarilla, con el contador y la
    # flecha apagados; con TIR 0.4 —cuatro muestras de días distintos— el contador
    # rojo y la flecha roja están encendidos, igual que con 0.6.
    #
    # El error probablemente venga de medir brillo sobre la lámpara: la roja
    # encendida se sobreexpone y se quema a blanco con halo amarillento, que es el
    # modo de falla que CLAUDE.md documenta y por el que se descartó el ROI. Las
    # señales que sí desempatan son el contador y la flecha, que son rojos aparte.
    #
    # Importa porque el número de más no es gratis: con 0.4 o 0.6 en esta cámara se
    # sacrifican actas buenas. El margen correcto acá es 0.2. Un acta armada con
    # frames por debajo tiene el TIR en rojo y la foto en amarillo.
    # El cruce puede ser una infracción legítima —el de la ráfaga que lo destapó
    # cruzó con TIR 0.8— y la primera foto del acta igual no se sostiene.
    #
    # Es un instrumento romo: corta por TIR, así que las actas buenas con TIR bajo
    # caen junto con las malas. Sobre esa cámara, cualquier margen desde 0.4 atrapa
    # las mismas 4 actas malas y lo único que agrega subirlo es sacrificar buenas.
    # Con el gabinete marcado esto se apaga solo y decide la medición.
    #
    # `margen_lampara` es ese retardo con holgura, y va por cámara porque es del
    # controlador de esa esquina.
    # Dos chequeos, y son distintos. El primero es el invariante de rojo y no se
    # negocia ni se configura: un frame con TIR 0.0 está en amarillo y punto.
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

    # El TECHO: ningún frame del acta puede pasar la duración del rojo de esa
    # esquina. Si lo pasa, o la lectura del TIR está mal o ahí ya no había rojo, y
    # las dos posibilidades descalifican al frame para el acta por igual.
    #
    # Es el mismo dato que usa `_tir_del_cruce_imposible` sobre el frame del cruce,
    # aplicado a los cuatro campos. `techo_tir` viene en None cuando la cámara no
    # tiene una duración de rojo confirmada, y ahí no se concluye nada: la cota
    # sale de leer el overlay y una lectura mala rechazaría actas buenas.
    # `foto1` NO necesita chequeo de techo, y conviene dejar escrito por qué para
    # que nadie lo agregue "por las dudas". Va siempre antes que el cruce, y el
    # cruce antes que `foto2`; como el TIR no retrocede —lo garantiza
    # `_tir_retrocede`— su TIR es el más chico de los cuatro. Si `foto2` entró en
    # el techo, `foto1` entró seguro. Se escribió ese chequeo y resultó inalcanzable.

    # El segundo es el retardo de la lámpara, que sí es de cada cámara. Con
    # `margen_lampara` en 0 este chequeo no hace nada y queda sólo el invariante.
    # `<=` y no `<`: "margen 0.2" tiene que significar "un frame de 0.2 o menos no
    # va al acta". Con `<` no rechazaba nada, porque el contador salta de 0.0 a 0.2
    # y 0.2 no es menor que 0.2 — el margen quedaba en un no-op sobre lo que el
    # invariante ya hace. Se descubrio al ponerle 0.2 a `florencio_varela/FV5`.
    sin_lampara = [
        f"{campo} (frame {idx}, TIR {tir_por_indice.get(idx)})"
        for campo, idx in seleccionados.items()
        if margen_lampara and tir_por_indice.get(idx, 0.0) <= margen_lampara
    ]
    if sin_lampara:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"los frames del acta no llegan a los {margen_lampara}s de rojo que esta "
            f"cámara necesita para que la lámpara esté encendida: "
            + ", ".join(sin_lampara),
        )

    del_acta = Evidencia(
        foto1=foto1,
        foto2=foto2,
        video_desde=video_desde,
        video_hasta=video_hasta,
        calidad_foto1=calidad,
    )

    # El TIR del frame del cruce es lo ÚNICO que sostiene "cruzó en rojo", y sin él
    # no hay veredicto que dar — ni siquiera se puede escribir el motivo.
    #
    # Esto reventaba con un `KeyError` en el f-string de abajo, y no era teórico:
    # tumbó 1 de 38 análisis con un 500, que en el navegador se ve como "se cayó el
    # servicio". Había una guarda para esto en `_acta_de`, pero corría DESPUÉS de
    # llamar a esta función, así que la excepción saltaba primero.
    #
    # Se devuelven igual los cuatro frames: ya están calculados y no dependen del
    # TIR del cruce, así que el operador elige a mano sólo lo que falta.
    if cruce.c_inicio not in tir_por_indice:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"no se pudo determinar el TIR del frame donde el vehículo cruzó la "
            f"línea (frame {cruce.c_inicio}): sin eso no hay con qué afirmar que "
            f"cruzó en rojo",
            del_acta,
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
