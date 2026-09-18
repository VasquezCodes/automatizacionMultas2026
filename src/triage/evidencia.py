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
    foto1       = último frame en rojo hasta `C_inicio − margen_foto1`, visible
                = REVISION si no hay ninguno en rojo anterior al cruce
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


def _frame_del_acta(
    indices: list[int], visibilidad: Visibilidad, c_inicio: int, r: int,
    margen: int = 3,
    tir_por_indice: dict[int, float] | None = None,
    piso_rojo: float = 0.0,
    estricta: bool = False,
    tope: int = 0,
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

    Cuando el margen no entra se usa el frame en rojo MÁS TEMPRANO de los que hay,
    que es el más lejos de la línea. Caer al más cercano sería quedarse justo con
    la foto que el margen viene a evitar.

    Prefiere el vehículo entero en cuadro; cae a parcial si el completo llega
    demasiado tarde. Devuelve None si ninguno de los dos sirve.
    """
    # Tres niveles, del mejor al peor: bien adentro del cuadro, entero pero
    # pegado al borde, y cortado por el borde. Con `estricta` el último no vale:
    # una foto donde se ve sólo el capó es la que el cliente rechaza.
    for v, calidad in (
        (visibilidad.v_holgado, CalidadFoto1.COMPLETO),
        (visibilidad.v_completo, CalidadFoto1.COMPLETO),
        (visibilidad.v_parcial, CalidadFoto1.PARCIAL),
    ):
        if v is None or (estricta and calidad is CalidadFoto1.PARCIAL):
            continue
        anteriores = [i for i in indices if v <= i < c_inicio]
        en_rojo = [i for i in anteriores if i >= r]
        if piso_rojo:
            # CORRER `foto1` EN VEZ DE RECHAZAR EL CASO.
            #
            # En las camaras con retardo de lampara, el primer frame "en rojo"
            # segun el contador todavia muestra amarillo. Elegir `foto1` ahi y
            # rechazar el caso despues tira infracciones legitimas: medido sobre
            # `pocito/812/B`, 9 de 120 actas caian asi, y en las 9 el vehiculo
            # habia cruzado con TIR entre 0.4 y 0.8 — o sea en rojo de verdad.
            #
            # Filtrar los candidatos ANTES de elegir corre `foto1` al primer frame
            # con la lampara encendida. Si no queda ninguno antes del cruce la
            # lista se vacia, `del_acta` sale None y el caso va a revision: "si no
            # hay lugar, rechazar" sale solo, sin una rama aparte.
            tirs = tir_por_indice or {}
            en_rojo = [i for i in en_rojo if tirs.get(i, 0.0) > piso_rojo]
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
            if holgados:
                # CON `tope`, LO MAS ATRAS POSIBLE. La patente no sale de esta
                # foto -se recorta del frame donde se leyo-, asi que lo unico que
                # importa aca es que el vehiculo se vea lejos de la senda. Se
                # toma el frame en rojo MAS VIEJO en que se lo ve, sin pasarse
                # del tope, para que no quede a media cuadra hecho un punto.
                if tope:
                    dentro = [i for i in holgados if i >= c_inicio - tope]
                    return (dentro[0] if dentro else holgados[-1]), calidad
                return holgados[-1], calidad
            # CON `estricta`, EL MARGEN DEJA DE SER UNA PREFERENCIA.
            #
            # El respaldo de abajo entrega el frame pegado a la linea, que es
            # justo la foto que el cliente rechaza: el vehiculo ya sobre la senda.
            # Estricta prefiere no tener acta antes que tener esa. Se sigue al
            # siguiente nivel de calidad —el parcial arranca antes y puede llegar
            # al margen— y si tampoco hay, el caso va a revision.
            if estricta:
                continue
            return en_rojo[0], calidad
        # Sin ningún frame en rojo antes del cruce no hay `foto1`: el caso va a
        # revisión. Acá estaba el respaldo al frame de la transición, y de ahí
        # salían las actas con la primera foto en amarillo.
    return None


def seleccionar_evidencia(
    frames: list[Frame],
    cruce: Cruce | None,
    visibilidad: Visibilidad,
    margen_acta: int,
    margen_video: int,
    salida_confirmada: bool = True,
    margen_foto1: int = 3,
    margen_lampara: float = 0.6,
    techo_tir: float | None = None,
    margen_fin_rojo: float = 2.0,
    correr_al_margen: bool = True,
    foto1_estricta: bool = False,
    tope_foto1: int = 0,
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
    del_acta = _frame_del_acta(determinados, visibilidad, cruce.c_inicio, r,
                               margen_foto1, tir_por_indice, piso_rojo,
                               foto1_estricta, tope_foto1)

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
                video_desde=_arranque_del_video(foto1, tir_por_indice, piso_rojo),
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
            (
                f"no hay ningún frame en rojo al menos {margen_foto1} frames antes "
                f"del cruce: la primera foto mostraría al vehículo ya sobre la senda, "
                f"así que el caso lo decide una persona"
            ) if foto1_estricta else (
                "no hay ningún frame anterior al cruce que muestre al vehículo: sin "
                "eso no se puede documentar de dónde venía"
            ),
        )
    foto1, calidad = del_acta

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
