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
        cruce=Cruce(c_inicio=2, c_fin=3, c_previo=1),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
        margen_lampara=0,
    )
    assert r.decision is Decision.NO_INFRACCION
    assert "amarillo" in r.motivo.lower()
    assert r.evidencia is None


def test_caso_limpio_elige_los_cuatro_frames():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7, c_previo=5),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
        margen_lampara=0,
    )
    assert r.decision is Decision.INFRACCION
    # El video arranca un frame antes del acta SI ese frame esta en rojo. Aca
    # `foto1` es 4, que es el primer frame en rojo, asi que el 3 esta en amarillo:
    # el arranque cae en el mas proximo en rojo, que es `foto1` mismo.
    assert r.evidencia.video_desde == 4
    assert r.evidencia.video_desde == r.evidencia.foto1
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
        cruce=Cruce(c_inicio=8, c_fin=8, c_previo=7),
        visibilidad=Visibilidad(v_completo=6, v_parcial=5),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.INFRACCION
    # `foto1` es 6 y el frame 5 tiene TIR 0.4: esta en rojo, asi que el arranque
    # es un frame antes del acta, sin necesitar el respaldo.
    assert r.evidencia.video_desde == r.evidencia.foto1 - 1 == 5
    # El margen pediria el frame 6, pero `v_completo` tambien es 6 y el margen es
    # una preferencia: queda el ultimo disponible.
    assert r.evidencia.foto1 == 6
    assert r.evidencia.calidad_foto1 is CalidadFoto1.COMPLETO


def test_cae_a_parcial_cuando_el_completo_llega_tarde():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=6, c_previo=5),
        visibilidad=Visibilidad(v_completo=9, v_parcial=5),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 5
    assert r.evidencia.calidad_foto1 is CalidadFoto1.PARCIAL


def test_cruce_justo_al_arrancar_el_rojo_va_a_revision():
    """Sin ningun frame en rojo con el auto sin cruzar, no hay acta que emitir.

    Es el caso de la rafaga 000014: el rojo arranco en el mismo frame en que el
    auto cruzo. Se admitia `R-1` -amarillo- con el argumento de que el contador
    esta clavado en 0.0 durante todo el amarillo y tiene resolucion de decimas, asi
    que pegado al arranque la lampara pudo estar ya en rojo.

    "Pudo estar en rojo" no es lo que un acta puede afirmar. Va a revision.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=4, c_fin=4, c_previo=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.REVISION
    assert r.evidencia is None


def test_rafaga_sin_fase_roja_va_a_revision():
    r = seleccionar_evidencia(
        frames=rafaga([0.0, 0.0, 0.0]),
        cruce=Cruce(c_inicio=1, c_fin=2, c_previo=0),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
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
        margen_lampara=0,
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
        margen_lampara=0,
    )
    assert r.decision is Decision.REVISION


def test_video_hasta_se_acota_al_ultimo_frame():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7, c_previo=5),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=50,
        margen_lampara=0,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.video_hasta == 11  # último índice de la ráfaga


def test_invariante_de_rojo_se_verifica_en_los_cuatro():
    """Un TIR que vuelve a 0 en medio de la ráfaga invalida la evidencia."""
    frames = rafaga([0.0, 0.0, 0.5, 1.0, 0.0, 2.0, 2.5, 3.0])
    r = seleccionar_evidencia(
        frames=frames,
        cruce=Cruce(c_inicio=3, c_fin=3, c_previo=2),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.REVISION
    assert "rojo" in r.motivo.lower()


def test_sin_visibilidad_alguna_va_a_revision():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7, c_previo=5),
        visibilidad=Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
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
        cruce=Cruce(c_inicio=17, c_fin=22, c_previo=16),
        visibilidad=Visibilidad(v_completo=5, v_parcial=5),
        margen_acta=2,      # pediria el frame 24, que no existe
        margen_video=5,
        margen_lampara=0,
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
        cruce=Cruce(c_inicio=6, c_fin=8, c_previo=5),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
        margen_lampara=0,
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
        cruce=Cruce(c_inicio=2, c_fin=3, c_previo=1),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
        margen_lampara=0,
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
        cruce=Cruce(c_inicio=6, c_fin=8, c_previo=5),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=2,
        margen_lampara=0,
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
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=2, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=1,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 7, "el frame justo anterior al cruce"


def test_foto1_nunca_esta_en_amarillo():
    """No se negocia: los campos del acta van en rojo.

    Medido sobre las 146 actas archivadas, 6 salieron con `foto1` en amarillo por
    el respaldo al frame de la transicion. En una de ellas el amarillo era la señal
    visible de que el TIR del cruce estaba mal leido, y salio una multa que no
    correspondia.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,      # R = 4
        cruce=Cruce(c_inicio=4, c_fin=6, c_previo=3),
        visibilidad=Visibilidad(v_completo=1, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.REVISION
    assert r.evidencia is None


def test_foto1_no_toma_el_primer_frame_donde_aparece():
    """Antes de `v_completo` el vehiculo esta cortado por el borde del cuadro."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=9, c_fin=10, c_previo=8),
        visibilidad=Visibilidad(v_completo=6, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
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
        cruce=Cruce(c_inicio=4, c_fin=5, c_previo=3),   # `foto2` caeria en el frame 5, TIR 0.0
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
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
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=2, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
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
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=6, v_parcial=6),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=4,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 6, "el mas lejos de la linea entre los que hay"


# --- foto1 estricta: sin distancia no hay acta --------------------------------
#
# El cliente reclamo dos actas cuya primera foto muestra el vehiculo ya sobre la
# senda peatonal, y el operador decidio el 17/09 que en ese caso no se multa: el
# caso va a revision y lo mira una persona. Es a pedido y por camara, porque el
# costo es alto -el margen solo entra cuando hubo rojo corriendo antes del cruce,
# y el 53% de las actas cruzan con TIR <= 2.0 s-.


def test_foto1_estricta_manda_a_revision_cuando_el_margen_no_entra():
    """El respaldo al frame pegado a la linea es justo lo que se quiere evitar."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=6, v_parcial=6),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=4,                       # pide el frame 4; el mas viejo es el 6
        foto1_estricta=True,
    )
    assert r.decision is Decision.REVISION
    assert r.evidencia is None
    assert "senda" in r.motivo


def test_foto1_estricta_no_cambia_nada_cuando_el_margen_entra():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=4,
        foto1_estricta=True,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 4, "el frame que pide el margen, en rojo"


def test_con_tope_se_elige_el_frame_en_rojo_mas_viejo_dentro_del_tope():
    """La patente no sale de foto1, asi que cuanto mas lejos de la senda, mejor."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,               # rojo desde el 4
        cruce=Cruce(c_inicio=10, c_fin=11, c_previo=9),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=2,                           # minimo: hasta el 8
        tope_foto1=4,                             # no mas atras que el 6
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 6, "el mas viejo en rojo sin pasarse del tope"
    assert r.evidencia.video_desde == 5


def test_sin_tope_se_sigue_eligiendo_el_mas_cercano_al_margen():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=10, c_fin=11, c_previo=9),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=2,
    )
    assert r.evidencia.foto1 == 8


def test_el_tope_no_va_mas_atras_que_el_primer_frame_en_rojo():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,               # rojo desde el 4
        cruce=Cruce(c_inicio=6, c_fin=7, c_previo=5),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=1,
        tope_foto1=15,
    )
    assert r.evidencia.foto1 == 4, "el 3 esta en amarillo: no se toma"


def test_el_tope_no_afloja_el_minimo_estricto():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=6, v_parcial=6),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=4,
        foto1_estricta=True,
        tope_foto1=15,
    )
    assert r.decision is Decision.REVISION


def test_se_prefiere_el_frame_con_el_vehiculo_bien_adentro_del_cuadro():
    """Entero a 4 px del borde es entero, pero no es la foto que se quiere."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,               # rojo desde el 4
        cruce=Cruce(c_inicio=10, c_fin=11, c_previo=9),
        visibilidad=Visibilidad(v_completo=4, v_parcial=4, v_holgado=6),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=2,
        tope_foto1=15,
    )
    assert r.evidencia.foto1 == 6, "el mas viejo con aire alrededor, no el 4"


def test_sin_frame_holgado_se_cae_al_entero_pegado_al_borde():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=10, c_fin=11, c_previo=9),
        visibilidad=Visibilidad(v_completo=4, v_parcial=4, v_holgado=None),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=2,
        tope_foto1=15,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 4


def test_foto1_estricta_no_acepta_al_vehiculo_cortado_por_el_borde():
    """Solo el capo entrando en cuadro: con estricta, revision."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=10, c_fin=11, c_previo=9),
        visibilidad=Visibilidad(v_completo=None, v_parcial=4, v_holgado=None),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=2,
        foto1_estricta=True,
    )
    assert r.decision is Decision.REVISION


def test_foto1_estricta_apagada_es_el_comportamiento_de_siempre():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=6, v_parcial=6),
        margen_acta=0,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=4,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 6


# --- el guard del arranque del video ----------------------------------------
#
# La regla: un frame antes de `foto1`, salvo que ese frame no este en rojo, y ahi
# el mas proximo que si lo este. "No estar en rojo" son DOS cosas distintas: estar
# en amarillo, y no tener TIR determinado -de un hueco no se puede afirmar nada-.


def test_arranque_del_video_cae_en_foto1_cuando_el_anterior_esta_en_amarillo():
    """El caso que motivo el guard, y el que describio el operador."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,          # R = 4
        cruce=Cruce(c_inicio=6, c_fin=7, c_previo=5),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
        margen_lampara=0,
        margen_foto1=2,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 4, "el primer frame en rojo"
    # El 3 esta en amarillo (TIR 0.0): no sirve. El mas proximo en rojo es el 4.
    assert r.evidencia.video_desde == 4


def test_arranque_del_video_saltea_un_hueco_sin_tir():
    """Un frame sin TIR vale lo mismo que uno en amarillo: no se puede usar.

    De un frame sin TIR no se puede afirmar que ahi el semaforo estuviera en rojo,
    y el acta no se sostiene sobre algo que no se puede afirmar.
    """
    # R = 2. El frame 5 no existe (hueco), y `foto1` va a caer en el 6.
    con_hueco = [
        Frame(indice=0, tir=0.0),
        Frame(indice=1, tir=0.0),
        Frame(indice=2, tir=0.2),
        Frame(indice=3, tir=0.4),
        Frame(indice=4, tir=0.6),
        Frame(indice=6, tir=1.0),
        Frame(indice=7, tir=1.2),
        Frame(indice=8, tir=1.4),
        Frame(indice=9, tir=1.6),
        Frame(indice=10, tir=1.8),
    ]
    r = seleccionar_evidencia(
        frames=con_hueco,
        cruce=Cruce(c_inicio=7, c_fin=7, c_previo=6),
        visibilidad=Visibilidad(v_completo=6, v_parcial=6),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 6
    # `foto1 - 1` es el 5, que no existe. El mas proximo en rojo hacia adelante es
    # el 6, que es `foto1`.
    assert r.evidencia.video_desde == 6


def test_el_arranque_del_video_nunca_queda_despues_de_foto1():
    """El sub-caso raro desaparecio al exigirle el rojo a `foto1`.

    Cuando `foto1` podia ser el frame de transicion -amarillo-, el frame en rojo
    mas proximo caia en `r`, o sea DESPUES del acta. Ahora `foto1` siempre esta en
    rojo, asi que el peor caso es que el arranque coincida con ella.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,          # R = 4
        cruce=Cruce(c_inicio=4, c_fin=5, c_previo=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    # Sin ningun frame en rojo anterior al cruce, no hay acta.
    assert r.decision is Decision.REVISION


@pytest.mark.parametrize("c_inicio", [4, 5, 6, 7, 8, 9])
@pytest.mark.parametrize("margen_foto1", [1, 2, 3, 4])
def test_el_arranque_del_video_siempre_cae_en_rojo(c_inicio, margen_foto1):
    """La garantia, barrida sobre la grilla en vez de sobre un caso.

    Es la que justifica haber metido `fotoVideoDesde` en el invariante de rojo.
    """
    tirs = {f.indice: f.tir for f in AMARILLO_LUEGO_ROJO}
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=c_inicio, c_fin=c_inicio, c_previo=c_inicio - 1),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=margen_foto1,
    )
    if r.decision is not Decision.INFRACCION:
        pytest.skip(f"{r.decision.value}: {r.motivo}")
    assert tirs[r.evidencia.video_desde] > 0, (
        f"el video arranca en el frame {r.evidencia.video_desde}, "
        f"con TIR {tirs[r.evidencia.video_desde]}"
    )


@pytest.mark.parametrize("c_inicio", [4, 5, 6, 7, 8, 9, 10, 11])
@pytest.mark.parametrize("margen_foto1", [1, 2, 3, 4])
@pytest.mark.parametrize("margen_acta", [0, 1, 2])
def test_los_cuatro_campos_del_acta_estan_en_rojo(c_inicio, margen_foto1, margen_acta):
    """La regla que no se negocia, barrida sobre la grilla en vez de sobre un caso.

    Un acta que muestra el amarillo no se sostiene delante de nadie, por mas que el
    TIR del cruce pruebe la infraccion.
    """
    tirs = {f.indice: f.tir for f in AMARILLO_LUEGO_ROJO}
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=c_inicio, c_fin=c_inicio, c_previo=c_inicio - 1),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=margen_acta,
        margen_video=1,
        margen_lampara=0,
        margen_foto1=margen_foto1,
    )
    if r.decision is not Decision.INFRACCION:
        pytest.skip(f"{r.decision.value}")
    e = r.evidencia
    for campo, indice in (("foto1", e.foto1), ("foto2", e.foto2),
                          ("video_desde", e.video_desde), ("video_hasta", e.video_hasta)):
        assert tirs[indice] > 0, f"{campo} cayo en el frame {indice}, TIR {tirs[indice]}"


# --- el cruce tiene que quedar acotado dentro del rojo ----------------------
#
# `c_inicio` es el frame donde se lo vio del OTRO lado, no el instante en que
# cruzo: entre un frame y el siguiente pasan decimas. Lo que acota el cruce por
# abajo es `c_previo`, el ultimo frame en que se lo vio TODAVIA DETRAS.


def test_cruce_acotado_entero_dentro_del_rojo_es_infraccion():
    """Detras de la linea con el rojo YA iniciado, y del otro lado despues."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,          # R = 4
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),   # el 7 ya esta en rojo
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.INFRACCION


def test_cruce_que_arranca_en_amarillo_no_se_puede_afirmar():
    """El caso que el operador reporto dos veces.

    Se lo vio detras de la linea en amarillo y del otro lado 0.2 s despues. El
    cruce ocurrio en algun momento de ese intervalo y nadie puede decir de que
    lado del arranque del rojo. No es infraccion ni deja de serlo: no se sabe.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,          # R = 4
        cruce=Cruce(c_inicio=4, c_fin=6, c_previo=3),   # el 3 esta en amarillo
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.REVISION
    assert "acotado" in r.motivo
    assert "frame 3" in r.motivo and "frame 4" in r.motivo


def test_un_vehiculo_que_aparece_ya_cruzando_no_se_puede_acotar():
    """Sin ningun frame detras de la linea, el cruce no tiene cota por abajo."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=None),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.REVISION
    assert "nunca se vio" in r.motivo


def test_el_cruce_en_amarillo_sigue_siendo_NO_INFRACCION_y_no_revision():
    """Cuando `c_inicio` ya esta en amarillo no hay duda: no es infraccion.

    La distincion importa: NO_INFRACCION es un descarte y REVISION es trabajo
    humano. Confundirlos mandaria a revisar casos que estan resueltos.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,          # R = 4
        cruce=Cruce(c_inicio=2, c_fin=3, c_previo=1),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.NO_INFRACCION
    assert "amarillo" in r.motivo


@pytest.mark.parametrize("c_previo", [0, 1, 2, 3])
def test_ninguna_infraccion_sale_con_el_cruce_arrancando_en_amarillo(c_previo):
    """Barrido: con R=4, cualquier `c_previo` en amarillo impide la infraccion."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=5, c_fin=6, c_previo=c_previo),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is not Decision.INFRACCION


def test_el_de_adelante_sin_acotar_no_arrastra_al_de_atras():
    """Dos vehiculos de la MISMA rafaga se juzgan por separado.

    El de adelante cruza pegado al arranque del rojo y su cruce no queda acotado:
    ese no se multa. El que viene atras cruza con el rojo corriendo hace rato y su
    cruce esta acotado entero adentro: ese si.

    Que el primero no se pueda afirmar no dice NADA del segundo. Arrastrarlo seria
    perder una infraccion limpia por la duda sobre otra.
    """
    # R = 4. El de adelante: detras en el 3 (amarillo), pasado en el 4.
    adelante = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=4, c_fin=5, c_previo=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert adelante.decision is Decision.REVISION
    assert "acotado" in adelante.motivo

    # El de atras: detras en el 7 (TIR 0.6, en rojo), pasado en el 8.
    atras = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert atras.decision is Decision.INFRACCION
    assert atras.evidencia.foto1 is not None


# --- el retardo de la lampara -----------------------------------------------
#
# La lampara llega TARDE al contador. Medido sobre 177 frames de la camara
# `pocito/3/812/B`: el gabinete sigue mostrando amarillo hasta TIR 0.4, y desde 0.6
# el rojo esta encendido en todos. Un acta armada con frames de esa franja tiene el
# TIR en rojo y la foto en amarillo.


def test_el_acta_no_se_arma_con_frames_donde_la_lampara_sigue_en_amarillo():
    """El caso real: cruce en rojo legitimo, foto del acta con el amarillo puesto.

    En la rafaga `812...20260819120344` el cruce fue con TIR 0.8 -rojo de verdad-
    pero `foto1` cayo en TIR 0.4 y el video arrancaba en 0.2, y en las dos fotos la
    lampara encendida era la del medio.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,          # R = 4, pasos de 0.2
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=1.0,
        correr_al_margen=False,   # esta rama es la que rechaza; ver el test de abajo
    )
    # foto1 cae en TIR <= 0.8: no llega al margen.
    assert r.decision is Decision.REVISION
    assert "lámpara" in r.motivo
    assert "foto1" in r.motivo


def test_si_no_hay_ningun_frame_sobre_el_margen_correr_tampoco_salva_el_caso():
    """Con el default de hoy —correr en vez de rechazar— este caso igual cae.

    Es la misma rafaga del test de arriba: con margen 1.0, NINGUN frame anterior al
    cruce llega (el mas alto es 0.8). No hay `foto1` posible, asi que correr no
    tiene a donde correr y el caso va a revision igual. Lo que cambia es el motivo:
    ya no es "no llega al margen de lampara" sino que no hay frame para la foto.
    """
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=9, c_previo=7),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=1.0,
    )
    assert r.decision is Decision.REVISION
    assert r.evidencia is None


def test_con_el_rojo_corriendo_hace_rato_el_margen_no_molesta():
    """El caso normal no se toca: la mediana de los cruces medidos es TIR 3.0."""
    largo = rafaga([0.0] * 4 + [round(0.2 * i, 1) for i in range(1, 40)])
    r = seleccionar_evidencia(
        frames=largo,
        cruce=Cruce(c_inicio=20, c_fin=22, c_previo=19),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=1.0,
    )
    assert r.decision is Decision.INFRACCION


def test_el_invariante_de_rojo_no_depende_del_margen_de_lampara():
    """Son dos cosas distintas: una se configura por camara, la otra no.

    Con el margen en 0 -una camara sin retardo medido- un frame en amarillo tiene
    que seguir cayendo, porque TIR 0.0 es amarillo y punto.

    El frame 4 quedo con TIR 0.0 en medio del rojo -una lectura mala del overlay-.
    `_frame_del_acta` lo toma igual porque filtra por INDICE (`i >= r`), y el
    invariante es lo unico que lo detiene.
    """
    con_hueco = rafaga([0.0, 0.0, 0.2, 0.4, 0.0, 0.8, 1.0, 1.2, 1.4, 1.6])
    r = seleccionar_evidencia(
        frames=con_hueco,                     # R = 2
        cruce=Cruce(c_inicio=6, c_fin=6, c_previo=5),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_foto1=2,                       # apunta al frame 4
        margen_lampara=0,
    )
    assert r.decision is Decision.REVISION
    assert "invariante de rojo" in r.motivo
    assert "foto1" in r.motivo


# --- el techo: ningun frame del acta pasa la duracion del rojo ---------------
#
# Si el TIR de un frame supera lo que dura el rojo de esa esquina, o la lectura
# esta mal o ahi ya no habia rojo. Las dos posibilidades lo descalifican igual para
# el acta.


def test_los_frames_del_acta_se_eligen_dentro_del_techo():
    """El techo ACOTA de donde se elige; no rechaza el caso.

    Que el contador se pase DESPUES no dice nada del cruce, que ocurrio antes. Se
    toman `foto2` y el fin del video de entre los frames que todavia no se pasan.

    Rechazar el caso entero castigaba justo los cruces al final del rojo -el que se
    adelanta al verde-, porque esos dos campos van despues del cruce. Medido el
    20/08 sobre `pocito/814/A`, cuyo rojo dura 71 s: el TIR del CRUCE pasa de 71 en
    2 de 33 casos, y el techo sobre los cuatro campos rechazaba el 37%.
    """
    largo = rafaga([0.0] * 3 + [round(0.5 * i, 1) for i in range(1, 30)])
    tirs = {f.indice: f.tir for f in largo}
    r = seleccionar_evidencia(
        frames=largo,                      # llega hasta TIR 14.5
        cruce=Cruce(c_inicio=10, c_fin=12, c_previo=9),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=5,
        margen_lampara=0,
        margen_fin_rojo=0,                 # se prueba el techo, no el margen
        techo_tir=7.0,                     # el rojo de esta esquina dura 7s
    )
    assert r.decision is Decision.INFRACCION, "el cruce fue a los 4.0s: vale"
    e = r.evidencia
    for campo, i in (("foto1", e.foto1), ("foto2", e.foto2),
                     ("video_desde", e.video_desde), ("video_hasta", e.video_hasta)):
        assert tirs[i] <= 7.0, f"{campo} quedo en el frame {i}, TIR {tirs[i]}"


def test_sin_techo_confirmado_no_se_concluye_nada():
    """La cota sale de leer el overlay: sin lectura firme no se rechaza nada.

    Una duracion mal leida rechazaria actas buenas, que es peor que no tener cota.
    """
    largo = rafaga([0.0] * 3 + [round(0.5 * i, 1) for i in range(1, 30)])
    r = seleccionar_evidencia(
        frames=largo,
        cruce=Cruce(c_inicio=10, c_fin=12, c_previo=9),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=5,
        margen_lampara=0,
        techo_tir=None,
    )
    assert r.decision is Decision.INFRACCION


def test_con_el_techo_holgado_el_acta_sale_igual():
    largo = rafaga([0.0] * 3 + [round(0.5 * i, 1) for i in range(1, 30)])
    r = seleccionar_evidencia(
        frames=largo,
        cruce=Cruce(c_inicio=10, c_fin=12, c_previo=9),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=5,
        margen_lampara=0,
        techo_tir=75.0,                    # una duracion real de esquina
    )
    assert r.decision is Decision.INFRACCION
    e = r.evidencia
    assert max(e.foto1, e.foto2, e.video_desde, e.video_hasta) is not None



def test_foto1_nunca_puede_pasarse_del_techo():
    """No hace falta chequearla, y conviene que quede fijado por que.

    `foto1` va antes del cruce y el cruce antes de `foto2`; como el TIR no
    retrocede, su TIR es el mas chico de los cuatro. Si `foto2` entro en el techo,
    `foto1` entro seguro. Se escribio ese chequeo y resulto inalcanzable.
    """
    largo = rafaga([0.0] * 3 + [round(0.5 * i, 1) for i in range(1, 30)])
    tirs = {f.indice: f.tir for f in largo}
    for techo in (5.0, 7.0, 9.0, 12.0):
        r = seleccionar_evidencia(
            frames=largo,
            cruce=Cruce(c_inicio=10, c_fin=12, c_previo=9),
            visibilidad=Visibilidad(v_completo=0, v_parcial=0),
            margen_acta=1,
            margen_video=5,
            margen_lampara=0,
            techo_tir=techo,
        )
        if r.decision is not Decision.INFRACCION:
            continue
        assert tirs[r.evidencia.foto1] <= tirs[r.evidencia.foto2] <= techo


def test_sin_ningun_frame_despejado_dentro_del_techo_va_a_revision():
    """No se puede documentar el despeje con un frame cuyo contador ya se paso."""
    largo = rafaga([0.0, 0.0] + [round(1.0 * i, 1) for i in range(1, 20)])
    r = seleccionar_evidencia(
        frames=largo,
        cruce=Cruce(c_inicio=4, c_fin=12, c_previo=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=2,
        margen_lampara=0,
        techo_tir=6.0,                     # el despeje cae en TIR 11: fuera
    )
    assert r.decision is Decision.REVISION
    assert "despejado" in r.motivo


def test_el_margen_de_lampara_rechaza_el_frame_que_lo_iguala():
    """`margen 0.2` significa "un frame de 0.2 o menos no va al acta".

    Con `<` no rechazaba nada: el contador salta de 0.0 a 0.2 y 0.2 no es menor
    que 0.2, asi que el margen quedaba en un no-op sobre lo que el invariante ya
    hace. Se descubrio al ponerle 0.2 a `florencio_varela/FV5/B`, donde el caso
    `FV520260808145022_T002_00B` tenia `foto1` y el inicio del video en TIR 0.2 y
    las dos fotos mostraban el amarillo.
    """
    fv5 = rafaga([0.0, 0.2, 0.4, 0.8, 1.2, 1.6, 2.0, 2.6, 3.0, 3.4])
    r = seleccionar_evidencia(
        frames=fv5,                        # R = 1
        cruce=Cruce(c_inicio=3, c_fin=4, c_previo=2),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=2,
        margen_foto1=2,                    # apunta a foto1 = frame 1, TIR 0.2
        margen_lampara=0.2,
        correr_al_margen=False,   # esta rama es la que rechaza; ver el test de abajo
    )
    assert r.decision is Decision.REVISION
    assert "lámpara" in r.motivo


def test_la_misma_rafaga_de_FV5_hoy_sale_con_acta_en_vez_de_rechazarse():
    """El default cambio: se corre `foto1` en vez de tirar el caso.

    Misma rafaga y mismo cruce que el test de arriba. `foto1` apuntaba al frame 1
    (TIR 0.2, amarillo) y ahora se corre al 2 (TIR 0.4), que es el primero con la
    lampara encendida y sigue estando antes del cruce. El arranque del video lo
    acompaña: `foto1 - 1` vuelve a caer en 0.2, asi que sube al 2 tambien.

    Es una infraccion legitima —el vehiculo cruzo en el frame 3, TIR 0.8— que
    antes se iba a revision manual solo porque la primera foto caia un frame
    antes de tiempo.
    """
    fv5 = rafaga([0.0, 0.2, 0.4, 0.8, 1.2, 1.6, 2.0, 2.6, 3.0, 3.4])
    r = seleccionar_evidencia(
        frames=fv5,
        cruce=Cruce(c_inicio=3, c_fin=4, c_previo=2),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=2,
        margen_foto1=2,
        margen_lampara=0.2,
    )
    assert r.decision is Decision.INFRACCION, r.motivo
    assert r.evidencia.foto1 == 2, "corrido del 1 al 2"
    assert r.evidencia.video_desde == 2, "el arranque tampoco puede bajar del margen"


def test_con_el_margen_en_cero_no_rechaza_nada_de_mas():
    """El default global esta en 0: solo manda el invariante de rojo."""
    fv5 = rafaga([0.0, 0.2, 0.4, 0.8, 1.2, 1.6, 2.0, 2.6, 3.0, 3.4])
    r = seleccionar_evidencia(
        frames=fv5,
        cruce=Cruce(c_inicio=3, c_fin=4, c_previo=2),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=2,
        margen_foto1=2,
        margen_lampara=0,
    )
    assert r.decision is Decision.INFRACCION



def test_no_se_toman_frames_pegados_al_final_del_rojo():
    """El espejo del amarillo: al terminar el rojo la lampara ya muestra verde.

    Lo destapo `FV520260811122812_T027_00B`: rojo de 75 s, `foto2` en TIR 74.0 y el
    fin del video en 75.0. La comparacion era `> techo` y 75.0 no es mayor que 75,
    asi que entraba justo el frame del ultimo instante, con la luz ya cambiada.
    """
    largo = rafaga([0.0] + [round(1.0 * i, 1) for i in range(1, 80)])
    tirs = {f.indice: f.tir for f in largo}
    r = seleccionar_evidencia(
        frames=largo,
        cruce=Cruce(c_inicio=56, c_fin=62, c_previo=55),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=5,
        margen_lampara=0,
        techo_tir=75.0,
        margen_fin_rojo=2.0,
    )
    assert r.decision is Decision.INFRACCION
    e = r.evidencia
    for campo, i in (("foto2", e.foto2), ("video_hasta", e.video_hasta)):
        assert tirs[i] < 73.0, f"{campo} quedo en TIR {tirs[i]}, pegado al final"


def test_el_margen_del_final_es_distinto_del_del_principio():
    """Son dos fenomenos de magnitudes distintas y no pueden compartir un numero.

    Al principio el desfase son decimas -0.2 alcanza-; al final son segundos. Un
    solo numero grande tiraria todas las actas de cruces tempranos, que son la
    mayoria.
    """
    from triage.camaras import MARGEN_FIN_ROJO, MARGEN_LAMPARA_SIN_ROI

    assert MARGEN_FIN_ROJO > MARGEN_LAMPARA_SIN_ROI
    assert MARGEN_FIN_ROJO >= 1.0


def test_sin_TIR_en_el_frame_del_cruce_no_revienta():
    """Reventaba con KeyError y tumbaba el analisis con un 500.

    En el navegador eso se ve como "se cayo el servicio". Habia una guarda en
    `_acta_de`, pero corria DESPUES de llamar a esta funcion.
    """
    # El frame 6 no tiene TIR: no esta en la rafaga.
    con_hueco = [Frame(indice=i, tir=t) for i, t in
                 ((0, 0.0), (1, 0.0), (2, 0.2), (3, 0.4), (4, 0.6), (5, 0.8),
                  (7, 1.2), (8, 1.4), (9, 1.6), (10, 1.8))]
    r = seleccionar_evidencia(
        frames=con_hueco,
        cruce=Cruce(c_inicio=6, c_fin=7, c_previo=5),   # el 6 no tiene TIR
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
        margen_lampara=0,
    )
    assert r.decision is Decision.REVISION
    assert "frame 6" in r.motivo
    # La evidencia ya calculada se devuelve: no depende del TIR del cruce.
    assert r.evidencia is not None
    assert r.evidencia.foto1 is not None


# --- correr foto1 por encima del retardo de la lampara -------------------------
#
# En las camaras con retardo, el primer frame "en rojo" segun el contador todavia
# muestra amarillo. Verificado a ojo sobre `pocito/3/812/B` el 20/08: con TIR 0.2
# la lampara de arriba esta apagada y la del medio amarilla; con TIR 0.4 el
# contador rojo y la flecha roja ya estan encendidos.
#
# Elegir `foto1` en la franja de abajo y rechazar el caso despues tira infracciones
# legitimas: medido sobre esa camara, 9 de 120 actas caian asi, y en las 9 el
# vehiculo habia cruzado con TIR entre 0.4 y 0.8, o sea en rojo de verdad.

# Cruce en el frame 7 (TIR 0.8), con frames de sobra entre el arranque y el cruce.
CON_RETARDO = rafaga([0.0, 0.0, 0.0, 0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6])


def _con_retardo(correr, margen_foto1=3, cruce=Cruce(c_inicio=7, c_fin=8, c_previo=6)):
    return seleccionar_evidencia(
        frames=CON_RETARDO,
        cruce=cruce,
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
        margen_foto1=margen_foto1,
        margen_lampara=0.2,
        correr_al_margen=correr,
    )


def test_sin_correr_al_margen_el_caso_se_rechaza_como_hasta_ahora():
    """Es lo que hace `florencio_varela/FV5/B`, y no se toca sin medirlo ahi."""
    r = _con_retardo(correr=False)
    assert r.decision is Decision.REVISION
    assert "lámpara" in r.motivo
    assert r.evidencia is None


def test_correr_al_margen_mueve_foto1_al_primer_frame_con_la_lampara_encendida():
    """El frame 4 tiene TIR 0.2 y la lampara en amarillo: `foto1` pasa al 5."""
    r = _con_retardo(correr=True)
    assert r.decision is Decision.INFRACCION, r.motivo
    assert r.evidencia.foto1 == 5, "el primero con TIR > 0.2"


def test_el_arranque_del_video_tampoco_baja_del_margen():
    """`foto1 - 1` cae justo en la franja amarilla, y ahi arrancaba el clip.

    Sin esto el acta se armaba con `foto1` corrido pero `fotoVideoDesde` en
    amarillo, y el caso volvia a caer en revision por el otro campo.
    """
    r = _con_retardo(correr=True)
    assert r.evidencia.video_desde == 5, "no puede ser el frame 4, que esta en 0.2"


def test_si_no_queda_ningun_frame_sobre_el_margen_se_rechaza(monkeypatch):
    """"Si no hay lugar, rechazar": el cruce ocurre antes de que la lampara encienda.

    Cruce en el frame 5 (TIR 0.4): el unico frame en rojo anterior es el 4, con
    TIR 0.2, que no pasa el margen. No hay `foto1` posible y el caso va a revision
    en vez de salir con la primera foto en amarillo.
    """
    r = _con_retardo(correr=True, cruce=Cruce(c_inicio=5, c_fin=6, c_previo=4))
    assert r.decision is Decision.REVISION
    assert r.evidencia is None


def test_correr_al_margen_sin_margen_no_cambia_nada():
    """Las 61 camaras con margen 0 tienen que comportarse exactamente igual."""
    comun = dict(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=7, c_fin=8, c_previo=6),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2, margen_video=2, margen_lampara=0,
    )
    apagado = seleccionar_evidencia(**comun, correr_al_margen=False)
    prendido = seleccionar_evidencia(**comun, correr_al_margen=True)
    assert apagado.decision is prendido.decision
    assert apagado.evidencia == prendido.evidencia


def test_correr_al_margen_respeta_el_margen_de_foto1():
    """Correr `foto1` no puede pisar la preferencia de cuantos frames antes va.

    Con margen 1 el objetivo es el frame 6; con 3, el 4 — que no pasa la lampara,
    asi que cae al mas temprano que si pasa, el 5.
    """
    assert _con_retardo(correr=True, margen_foto1=1).evidencia.foto1 == 6
    assert _con_retardo(correr=True, margen_foto1=3).evidencia.foto1 == 5


def test_NINGUN_campo_del_acta_queda_por_debajo_del_margen(subtests=None):
    """EL INVARIANTE, sobre los cuatro campos y no sobre los dos que se tocaron.

    "Ningun campo del formulario debe estar en amarillo" no es una propiedad de
    `foto1`: es de las cuatro. `foto1` y el arranque del video se eligen ahora por
    encima del margen; `foto2` y el fin del video caen despues del cruce y por eso
    normalmente lo pasan solos, pero "normalmente" no es una garantia — con un
    margen mas grande que el TIR del cruce podrian no pasarlo.

    Esto barre combinaciones de rafaga, cruce, margen y modo, y exige que CADA vez
    que sale una infraccion los cuatro campos esten por encima del margen. Si
    alguno no llega, el unico desenlace aceptable es REVISION.
    """
    rafagas = [
        [0.0, 0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6, 1.8, 2.0],
        [0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4],
        [0.0, 0.0, 0.0, 0.5, 1.0, 1.5, 2.0, 2.5, 3.0, 3.5],
    ]
    revisiones = infracciones = 0
    for tirs in rafagas:
        frames = rafaga(tirs)
        for c_inicio in range(1, len(tirs) - 2):
            for margen_lampara in (0.0, 0.2, 0.4, 0.6, 1.0):
                for correr in (False, True):
                    r = seleccionar_evidencia(
                        frames=frames,
                        cruce=Cruce(c_inicio=c_inicio, c_fin=c_inicio + 1,
                                    c_previo=c_inicio - 1),
                        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
                        margen_acta=2, margen_video=2, margen_foto1=3,
                        margen_lampara=margen_lampara, correr_al_margen=correr,
                    )
                    if r.decision is not Decision.INFRACCION:
                        revisiones += 1
                        continue
                    infracciones += 1
                    ev = r.evidencia
                    campos = {
                        "foto1": ev.foto1, "foto2": ev.foto2,
                        "video_desde": ev.video_desde, "video_hasta": ev.video_hasta,
                    }
                    for nombre, idx in campos.items():
                        if idx is None:
                            continue
                        tir = tirs[idx]
                        assert tir > 0, (
                            f"{nombre} en amarillo (frame {idx}, TIR {tir}) "
                            f"cruce={c_inicio} margen={margen_lampara} correr={correr}"
                        )
                        assert tir > margen_lampara, (
                            f"{nombre} por debajo del margen (frame {idx}, TIR {tir} "
                            f"<= {margen_lampara}) cruce={c_inicio} correr={correr}"
                        )
    # Que el barrido haya ejercitado las dos ramas y no solo la de rechazo.
    assert infracciones > 50, f"solo {infracciones} infracciones, el barrido no prueba nada"
    assert revisiones > 0


def test_los_frames_del_acta_no_pueden_estar_a_un_minuto_del_cruce():
    """Un vehiculo despeja una bocacalle en segundos, no en un minuto.

    Este tope es INDEPENDIENTE del techo de fin de rojo, y existe para cuando ese
    techo no esta: hay camaras donde el OCR nunca llega a leer la duracion del
    rojo -7 de 127 al 26/08- y ahi el acta podia documentar el despeje con el
    semaforo ya en verde sin que nada lo frenara.

    Visto en `rawson/3/W11/B`: cruce en TIR 14.0 y `foto2` en TIR 88.0, con un
    rojo de 82 s. Setenta y cuatro segundos despues del cruce.

    El numero sale de medir 1272 actas archivadas: la mediana del salto entre el
    cruce y `foto2` es de 7 frames, el p99 de 23, y solo 7 superan los 30. El tope
    se pone holgado a proposito — es una red contra el absurdo, no un criterio
    fino, y el que decide de verdad es el techo de fin de rojo.
    """
    from triage.evidencia import SEGUNDOS_MAXIMOS_TRAS_EL_CRUCE

    # Rojo largo y sin techo conocido: sin el tope, `foto2` se iria al final.
    tirs = [0.0, 0.0] + [round(0.5 * i, 1) for i in range(1, 200)]
    r = seleccionar_evidencia(
        frames=rafaga(tirs),
        cruce=Cruce(c_inicio=30, c_fin=32, c_previo=29),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=0,
        margen_video=5,
        margen_lampara=0,
        techo_tir=None,          # la camara no tiene el rojo leido
    )
    assert r.evidencia is not None, "el caso sigue siendo una infraccion"
    tir_cruce = tirs[30]
    for campo in ("foto1", "foto2", "video_desde", "video_hasta"):
        i = getattr(r.evidencia, campo)
        assert tirs[i] - tir_cruce <= SEGUNDOS_MAXIMOS_TRAS_EL_CRUCE, (
            f"{campo} quedo a {tirs[i] - tir_cruce}s del cruce"
        )
