import pytest

from triage.dominio import CalidadFoto1, Cruce, Decision, Frame, Visibilidad
from triage.evidencia import seleccionar_evidencia


def rafaga(tirs: list[float]) -> list[Frame]:
    """Construye una ráfaga a partir de la lista de TIR por índice."""
    return [Frame(indice=i, tir=t) for i, t in enumerate(tirs)]


# Ráfaga tipo: 4 frames en amarillo (TIR 0.0), después el rojo arranca.
AMARILLO_LUEGO_ROJO = rafaga([0.0, 0.0, 0.0, 0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6])
# R = 4


def test_cruce_en_amarillo_no_es_infraccion():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=2, c_fin=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
    )
    assert r.decision is Decision.NO_INFRACCION
    assert "amarillo" in r.motivo.lower()
    assert r.evidencia is None


def test_caso_limpio_elige_los_cuatro_frames():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
    )
    assert r.decision is Decision.INFRACCION
    # El video arranca siempre un frame antes de la foto del acta. Aca `foto1` cae
    # en el primer frame en rojo, asi que el arranque queda en amarillo: es el
    # caso borde conocido y aceptado, y por eso el arranque del video no esta en
    # el invariante de rojo.
    assert r.evidencia.video_desde == 3
    # foto1 = el ultimo frame en rojo hasta `c_inicio - margen_foto1` = 6-2 = 4.
    # Muestra al vehiculo acercandose, ni pegado a la linea ni al fondo de la cuadra.
    assert r.evidencia.foto1 == 4
    # foto2 = c_fin + margen_acta = 9
    assert r.evidencia.foto2 == 9
    # video_hasta = foto2 + margen_video = 11
    assert r.evidencia.video_hasta == 11
    assert r.evidencia.calidad_foto1 is CalidadFoto1.COMPLETO


def test_vehiculo_que_aparece_despues_del_rojo_corre_foto1():
    """V acota por abajo y el cruce por arriba: `foto1` cae entre los dos.

    El auto entra en escena con el rojo ya puesto, asi que antes de `v_completo` no
    hay nada utilizable; y despues de `c_inicio` ya cruzo la linea. El frame que
    sirve es el ultimo del medio.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=8),
        visibilidad=Visibilidad(v_completo=6, v_parcial=5),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.INFRACCION
    # Antes arrancaba en R y quedaba DESPUES de foto1 cuando el cruce cae pegado
    # al arranque del rojo. Ahora arranca un frame antes de la foto del acta.
    assert r.evidencia.video_desde == r.evidencia.foto1 - 1
    # El margen pediria el frame 6, pero `v_completo` tambien es 6 y el margen es
    # una preferencia: queda el ultimo disponible.
    assert r.evidencia.foto1 == 6
    assert r.evidencia.calidad_foto1 is CalidadFoto1.COMPLETO


def test_cae_a_parcial_cuando_el_completo_llega_tarde():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=6),
        visibilidad=Visibilidad(v_completo=9, v_parcial=5),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 5
    assert r.evidencia.calidad_foto1 is CalidadFoto1.PARCIAL


def test_cruce_justo_al_arrancar_el_rojo_usa_el_frame_de_la_transicion():
    """No hay ningun frame en rojo con el auto sin cruzar: se usa el anterior a R.

    Antes esto iba a REVISION. Es el caso de la rafaga 000014: el rojo arranco en
    el mismo frame en que el auto cruzo, asi que el unico frame en rojo anterior al
    cruce era el del cruce mismo, con el vehiculo ya pasado la linea.

    El frame `R-1` tiene TIR 0.0, pero el contador esta clavado en 0.0 durante todo
    el amarillo y tiene resolucion de decimas: pegado al arranque, la lampara pudo
    estar ya en rojo. Se admite solo ese, no cualquier frame en amarillo.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=4, c_fin=4),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 3, "el frame inmediatamente anterior al rojo"


def test_rafaga_sin_fase_roja_va_a_revision():
    r = seleccionar_evidencia(
        frames=rafaga([0.0, 0.0, 0.0]),
        cruce=Cruce(c_inicio=1, c_fin=2),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION
    assert "roj" in r.motivo.lower()


def test_vehiculo_que_no_cruza_no_es_infraccion():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=None,
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.NO_INFRACCION


def test_si_la_rafaga_termina_antes_de_que_despeje_va_a_revision():
    """Sin un frame que lo muestre fuera de la senda no hay acta posible.

    Distinto del margen: el margen es una preferencia y se puede recortar, pero
    que el vehiculo aparezca ya despejado es un requisito del acta.
    """
    ultimo = max(f.indice for f in AMARILLO_LUEGO_ROJO)
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=10, c_fin=ultimo + 3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=3,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION


def test_video_hasta_se_acota_al_ultimo_frame():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=50,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.video_hasta == 11  # último índice de la ráfaga


def test_invariante_de_rojo_se_verifica_en_los_cuatro():
    """Un TIR que vuelve a 0 en medio de la ráfaga invalida la evidencia."""
    frames = rafaga([0.0, 0.0, 0.5, 1.0, 0.0, 2.0, 2.5, 3.0])
    r = seleccionar_evidencia(
        frames=frames,
        cruce=Cruce(c_inicio=3, c_fin=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION
    assert "rojo" in r.motivo.lower()


def test_sin_visibilidad_alguna_va_a_revision():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7),
        visibilidad=Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION


def test_el_margen_del_acta_no_puede_rechazar_un_caso_resuelto():
    """Si la rafaga no llega hasta `c_fin + margen`, sirve el ultimo frame util.

    El margen da una foto mas holgada, pero exigirlo mandaba a revision casos
    perfectamente resueltos: un vehiculo que despejaba la senda en el frame 22 de
    una rafaga de 24 se rechazaba porque el frame 24 no existe.
    """
    frames = [Frame(indice=i, tir=0.2 * i) for i in range(1, 24)]
    r = seleccionar_evidencia(
        frames=frames,
        cruce=Cruce(c_inicio=17, c_fin=22),
        visibilidad=Visibilidad(v_completo=5, v_parcial=5),
        margen_acta=2,      # pediria el frame 24, que no existe
        margen_video=5,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto2 == 23


def test_salida_sin_confirmar_con_el_rojo_puesto_va_a_revision():
    """Cruzo en rojo y se perdio la traza antes de verlo despejar: lo mira alguien.

    El modo de falla que reemplaza es el peor de todos: el caso salia
    NO_INFRACCION, o sea un falso negativo silencioso en el balde de descarte.
    Una revision de mas cuesta un minuto; una infraccion tragada no se entera
    nadie.

    Va a revision PERO con lo que se sabe. Lo unico que falta cuando no se vio
    despejar son los dos campos que cuelgan de ese frame: foto2 y el fin del
    video. foto1 y el inicio no dependen de la salida, y descartarlos obligaba a
    tipear los cuatro campos en vez de dos.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=8),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
        salida_confirmada=False,
    )
    assert r.decision is Decision.REVISION
    assert "seguimiento" in r.motivo.lower()
    assert r.evidencia is not None, "foto1 y el inicio del video si se conocen"
    assert r.evidencia.foto1 is not None
    assert r.evidencia.video_desde is not None
    # Rellenar foto2 con el ultimo frame en que se lo vio certificaria un despeje
    # que nadie observo: ahi el vehiculo estaba todavia sobre la senda.
    assert r.evidencia.foto2 is None
    assert r.evidencia.video_hasta is None


def test_salida_sin_confirmar_en_amarillo_sigue_sin_ser_infraccion():
    """Si cruzo en amarillo no hay multa, se haya confirmado la salida o no.

    Por donde salio de la bocacalle es irrelevante cuando la linea se cruzo antes
    de que arrancara el rojo. Mandarlo a revision seria trabajo humano al pedo.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=2, c_fin=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
        salida_confirmada=False,
    )
    assert r.decision is Decision.NO_INFRACCION
    assert "amarillo" in r.motivo.lower()


def test_con_margen_cero_foto2_es_el_frame_en_que_despeja():
    """`foto2` prueba que despejo la bocacalle, y eso ya esta probado en `c_fin`.

    Con margen 2 la foto salia dos frames despues, con el vehiculo mucho mas lejos
    y mas chico sin agregar nada: en la rafaga 000013 elegia el frame 23 cuando el
    vehiculo terminaba de cruzar en el 21. A 0.2s por frame y con el auto
    alejandose, cada frame de mas cuesta tamaño y no suma evidencia.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=8),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=2,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto2 == 8


def test_foto1_es_el_ultimo_frame_antes_de_cruzar():
    """`foto1` muestra de donde venia el vehiculo, no que el semaforo estaba rojo.

    Eso lo prueba el TIR del frame del CRUCE. La primera foto cumple otra funcion:
    mostrar al vehiculo sobre la linea o antes, para que se vea que venia desde
    atras. El frame mas util para eso es el ultimo anterior al cruce, no el
    primero: en el primero el auto esta lejos o entrando al cuadro.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9),
        visibilidad=Visibilidad(v_completo=2, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_foto1=1,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 7, "el frame justo anterior al cruce"


def test_foto1_puede_estar_en_amarillo():
    """El vehiculo cruzo en rojo; de donde venia se ve mejor un frame antes.

    En la rafaga 000014 el rojo arranco en el mismo frame en que el auto cruzo, asi
    que exigir rojo dejaba una sola opcion: el frame del cruce, con el auto ya
    pasado la linea. Permitiendo el amarillo se puede mostrar el frame anterior,
    que es el que sirve.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,      # R = 4
        cruce=Cruce(c_inicio=4, c_fin=6),
        visibilidad=Visibilidad(v_completo=1, v_parcial=0),
        margen_acta=0,
        margen_video=1,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 3, "un frame en amarillo, anterior al cruce"


def test_foto1_no_toma_el_primer_frame_donde_aparece():
    """Antes de `v_completo` el vehiculo esta cortado por el borde del cuadro."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=9, c_fin=10),
        visibilidad=Visibilidad(v_completo=6, v_parcial=0),
        margen_acta=0,
        margen_video=1,
    )
    # Cruza en el 9 y el margen por defecto son 3 frames: 6 es el mas cercano al
    # objetivo entre los que muestran el vehiculo entero.
    assert r.evidencia.foto1 == 6
    assert r.evidencia.calidad_foto1 is CalidadFoto1.COMPLETO


def test_los_otros_tres_frames_siguen_exigiendo_rojo():
    """Se relaja `foto1`, no el invariante: `foto2` y el video siguen en rojo.

    Un TIR que vuelve a 0 despues del cruce sigue invalidando la evidencia.
    """
    frames = rafaga([0.0, 0.0, 0.5, 1.0, 1.5, 0.0, 2.5, 3.0])
    r = seleccionar_evidencia(
        frames=frames,
        cruce=Cruce(c_inicio=4, c_fin=5),   # `foto2` caeria en el frame 5, TIR 0.0
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION
    assert "rojo" in r.motivo.lower()


def test_el_margen_de_foto1_corre_la_foto_hacia_atras():
    """Un frame antes del cruce deja al vehiculo casi encima de la linea.

    Con dos, se ve venir desde atras, que es lo que la foto tiene que mostrar.
    Medido en la rafaga 000006: cruza en el frame 14, con margen 1 la foto salia
    del 13 —pegada a la linea— y el frame util era el 12.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9),
        visibilidad=Visibilidad(v_completo=2, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_foto1=2,
    )
    assert r.evidencia.foto1 == 6


def test_cuando_el_margen_no_entra_se_toma_el_frame_mas_LEJOS_de_la_linea():
    """Este test afirmaba lo contrario y el comportamiento estaba mal.

    El vehiculo aparece en escena dos frames antes de cruzar, asi que un margen de
    cuatro no tiene donde caer. Se caia entonces al ultimo frame antes del cruce
    —el pegado a la linea—, que es justo la foto que el margen viene a evitar.

    El efecto se veia al reves de lo que uno espera: subir el margen de 2 a 3
    movia foto1 del frame 4 al 5, o sea MAS encima de la linea, porque al dejar de
    entrar el margen se saltaba al peor candidato disponible.

    Ahora se toma el mas cercano al objetivo: el ultimo de los que lo alcanzan, y
    si ninguno lo alcanza, el primero que hay.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9),
        visibilidad=Visibilidad(v_completo=6, v_parcial=6),
        margen_acta=0,
        margen_video=1,
        margen_foto1=4,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 6, "el mas lejos de la linea entre los que hay"
