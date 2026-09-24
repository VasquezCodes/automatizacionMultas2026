"""Contar vehiculos que CRUZARON no es contar vehiculos que INFRINGIERON.

La rafaga arranca antes del rojo, capturando la aproximacion durante el
amarillo. Que un auto cruce legal en amarillo y otro cruce en rojo cinco
segundos despues es lo normal, no la excepcion.

Contandolos juntos, esa rafaga salia a revision manual diciendo "cada uno
necesita su propia acta" cuando hay una sola acta que emitir. Medido sobre las
20 rafagas del dataset del 14/08: 6 salian a revision por multiples vehiculos y
2 de ellas tenian una sola infraccion, con el otro vehiculo cruzando en
amarillo. Las 4 restantes tienen dos infractores de verdad.
"""

from triage.veredicto import (
    EN_AMARILLO,
    EN_ROJO,
    SIN_DETERMINAR,
    color_del_cruce,
)


def test_el_que_cruzo_con_el_rojo_iniciado_infringe():
    assert color_del_cruce(7, {5: 0.0, 6: 0.0, 7: 0.4}) == EN_ROJO


def test_el_que_cruzo_en_amarillo_no_infringe():
    """TIR 0.0 es el contador clavado mientras no hay rojo.

    No es infractor: no se lo multa, y tampoco cuenta como que quedo algo
    pendiente, porque no habia acta que hacerle.
    """
    assert color_del_cruce(5, {5: 0.0, 6: 0.0, 7: 0.4}) == EN_AMARILLO


def test_un_frame_sin_TIR_determinado_no_es_ni_rojo_ni_amarillo():
    """Callarse no es absolver, pero tampoco es condenar.

    Esto viajaba como ROJO cuando ser candidato solo significaba mandar el caso a
    revision: ahi "no se sabe" y "cruzo en rojo" llevaban al mismo lugar. Desde
    que las actas se emiten de a una, esa equivalencia significa multar sin saber.
    """
    assert color_del_cruce(9, {5: 0.0, 7: 0.4}) == SIN_DETERMINAR
    assert color_del_cruce(9, {5: 0.0, 7: 0.4}) != EN_ROJO


# --- una acta por vehiculo --------------------------------------------------
#
# Cuando cruzan varios en rojo, cada uno necesita SU acta con SUS cuatro frames:
# `foto1` y `foto2` salen del cruce de ese vehiculo, no de la rafaga. En el portal
# se separan con el boton "Aprobar y Generar otra".


class _Cruce:
    def __init__(self, c_inicio):
        self.c_inicio = c_inicio


class _Infractor:
    def __init__(self, c_inicio):
        self.cruce = _Cruce(c_inicio)


def _acta_lista(patente, foto1, foto2, desde, hasta):
    from triage.dominio import Decision
    from triage.veredicto import Formulario, Veredicto

    return Veredicto(
        decision=Decision.INFRACCION,
        motivo=f"cruzo con el rojo iniciado",
        patente=patente,
        patente_score=0.99,
        recuadro_patente={"frame": foto1, "caja": [1, 2, 3, 4]},
        formulario=Formulario(dominio=patente, camara="A", foto1=foto1, foto2=foto2,
                              fotoVideoDesde=desde, fotoVideoHasta=hasta),
    )


def _con_actas(monkeypatch, resultados, sin_juzgar=0):
    """Corre `_varias_actas` con `_acta_de` reemplazada por `resultados`."""
    import triage.veredicto as V

    pendientes = iter(resultados)
    monkeypatch.setattr(V, "_acta_de", lambda c, **kw: next(pendientes))
    culpables = [_Infractor(4), _Infractor(9), _Infractor(14)][: len(resultados)]
    return V._varias_actas(culpables, {}, sin_juzgar=sin_juzgar), culpables


def test_dos_infractores_dan_dos_actas_cada_una_con_sus_frames(monkeypatch):
    from triage.dominio import Decision

    v, _ = _con_actas(monkeypatch, [
        _acta_lista("AB123CD", 3, 8, 2, 10),
        _acta_lista("EF456GH", 7, 14, 6, 16),
    ])
    assert v.decision is Decision.INFRACCION
    assert len(v.actas) == 2

    # Cada acta con SUS cuatro numeros: es la razon de existir de esta rama.
    assert [a.formulario.foto1 for a in v.actas] == [3, 7]
    assert [a.formulario.foto2 for a in v.actas] == [8, 14]
    assert [a.formulario.fotoVideoDesde for a in v.actas] == [2, 6]
    assert [a.formulario.fotoVideoHasta for a in v.actas] == [10, 16]
    assert [a.patente for a in v.actas] == ["AB123CD", "EF456GH"]
    # Y cada una con su propio recorte de chapa: recortar la del otro vehiculo
    # pondria en el acta la patente equivocada.
    assert [a.recuadro_patente["frame"] for a in v.actas] == [3, 7]


def test_los_campos_de_arriba_son_los_de_la_primera_acta(monkeypatch):
    """Para que el panel, el archivo y el registro sigan leyendo lo mismo."""
    v, _ = _con_actas(monkeypatch, [
        _acta_lista("AB123CD", 3, 8, 2, 10),
        _acta_lista("EF456GH", 7, 14, 6, 16),
    ])
    assert v.patente == "AB123CD"
    assert v.formulario.foto1 == 3
    assert v.formulario == v.actas[0].formulario


def test_se_multa_al_que_se_puede_y_el_resto_queda_pendiente(monkeypatch):
    """Emision parcial, por decision del dueño del sistema.

    Antes era todo o nada: si a una acta le faltaba algo, no se emitia ninguna. Se
    emiten las que salen; las que no quedan contadas en `sin_acta`, y con eso el
    asistente cierra el caso con `Siguiente` en vez de `Aprobar`.
    """
    from triage.dominio import Decision
    from triage.veredicto import Veredicto

    fallida = Veredicto(decision=Decision.REVISION,
                        motivo="no se leyo ninguna patente con formato argentino")
    v, _ = _con_actas(monkeypatch, [_acta_lista("AB123CD", 3, 8, 2, 10), fallida])

    assert v.decision is Decision.INFRACCION
    assert len(v.actas) == 1, "sale la que se pudo armar"
    assert v.actas[0].patente == "AB123CD"
    assert v.sin_acta == 1, "y queda constancia de que uno se quedo sin acta"
    assert "frame 9" in v.motivo, "dice cual"
    assert "formato argentino" in v.motivo, "y por que"


def test_si_no_sale_ninguna_acta_el_caso_va_a_revision(monkeypatch):
    from triage.dominio import Decision
    from triage.veredicto import Veredicto

    fallida = lambda: Veredicto(decision=Decision.REVISION, motivo="patente ilegible")
    v, _ = _con_actas(monkeypatch, [fallida(), fallida()])
    assert v.decision is Decision.REVISION
    assert v.actas == []


def test_un_vehiculo_sin_TIR_determinado_cuenta_como_pendiente(monkeypatch):
    """No se lo multa -no consta que cruzara en rojo- pero no se lo da por cerrado.

    Es la diferencia entre "cruzo en amarillo" y "no se sabe": el primero no es
    infractor y no deja nada pendiente; el segundo si.
    """
    from triage.dominio import Decision

    v, _ = _con_actas(monkeypatch, [_acta_lista("AB123CD", 3, 8, 2, 10)], sin_juzgar=1)
    assert v.decision is Decision.INFRACCION
    assert len(v.actas) == 1
    assert v.sin_acta == 1
    assert "sin determinar" in v.motivo


def test_con_todas_las_actas_armadas_no_queda_nada_pendiente(monkeypatch):
    """El caso limpio: se cierra con Aprobar."""
    v, _ = _con_actas(monkeypatch, [
        _acta_lista("AB123CD", 3, 8, 2, 10),
        _acta_lista("EF456GH", 7, 14, 6, 16),
    ])
    assert v.sin_acta == 0
    assert len(v.actas) == 2


def test_dos_actas_con_la_misma_patente_no_se_emiten(monkeypatch):
    """El error mas caro de esta rama: dos multas a la misma persona.

    Si el seguimiento parte un vehiculo en dos trazas, se ve como dos infractores.
    Se descartan LAS DOS -no hay con que elegir cual es la real- y quedan como
    pendientes, asi que el caso vuelve a la cola.
    """
    from triage.dominio import Decision

    v, _ = _con_actas(monkeypatch, [
        _acta_lista("AB123CD", 3, 8, 2, 10),
        _acta_lista("AB123CD", 7, 14, 6, 16),
    ])
    assert v.decision is Decision.REVISION, "no queda ninguna que emitir"
    assert v.actas == []
    assert "AB123CD" in v.motivo
    assert "seguimiento" in v.motivo


def test_una_patente_repetida_no_arrastra_a_los_demas(monkeypatch):
    """Los otros vehiculos si se multan: la duda es sobre el par repetido.

    Descartar los tres seria castigar a la deteccion buena por el error de la otra.
    """
    from triage.dominio import Decision

    v, _ = _con_actas(monkeypatch, [
        _acta_lista("AB123CD", 3, 8, 2, 10),
        _acta_lista("AB123CD", 7, 14, 6, 16),
        _acta_lista("ZZ999XX", 11, 18, 10, 20),
    ])
    assert v.decision is Decision.INFRACCION
    assert [a.patente for a in v.actas] == ["ZZ999XX"]
    assert v.sin_acta == 2, "las dos repetidas quedan pendientes"


def test_el_que_no_se_pudo_acotar_no_impide_multar_al_de_atras(monkeypatch):
    """El caso que planteo el operador, en la rama que arma las actas.

    El de adelante cruza pegado al arranque del rojo y su cruce no queda acotado;
    el que viene atras cruza con el rojo corriendo. Sale UNA acta -la del de
    atras- y el de adelante queda contado como pendiente.
    """
    from triage.dominio import Decision
    from triage.veredicto import Veredicto

    sin_acotar = Veredicto(
        decision=Decision.REVISION,
        motivo="el cruce no queda acotado dentro del rojo: se lo vio detras de la "
               "linea en el frame 3, con el semaforo todavia en amarillo",
    )
    v, _ = _con_actas(monkeypatch, [sin_acotar, _acta_lista("EF456GH", 7, 14, 6, 16)])

    assert v.decision is Decision.INFRACCION
    assert [a.patente for a in v.actas] == ["EF456GH"], "se multa al de atras"
    assert v.sin_acta == 1, "y el de adelante queda contado"
    assert "acotado" in v.motivo


def test_cada_acta_se_lleva_las_lecturas_de_SU_chapa(monkeypatch):
    """Dos infractores son dos personas distintas y dos chapas distintas.

    `_varias_actas` copia campo por campo del veredicto de cada vehiculo al `Acta`,
    asi que un campo que no se copie se pierde en silencio: el caso archivado
    tendria las lecturas del primero y nada del segundo, y revisar por que se
    cargo la patente del segundo -que es otra multa contra otra persona- seria
    imposible.
    """
    primera = _acta_lista("AB123CD", 3, 8, 2, 10).model_copy(
        update={"lecturas_patente": [{"frame": 3, "elegido": "AB123CD"}]}
    )
    segunda = _acta_lista("EF456GH", 7, 14, 6, 16).model_copy(
        update={"lecturas_patente": [{"frame": 7, "elegido": "EF456GH"}]}
    )
    v, _ = _con_actas(monkeypatch, [primera, segunda])

    assert [a.lecturas_patente[0]["elegido"] for a in v.actas] == [
        "AB123CD", "EF456GH",
    ]
    assert [a.lecturas_patente[0]["frame"] for a in v.actas] == [3, 7]


def _acta_fallida(motivo, lecturas):
    from triage.dominio import Decision
    from triage.veredicto import Veredicto

    return Veredicto(decision=Decision.REVISION, motivo=motivo,
                     lecturas_patente=lecturas)


def test_las_lecturas_del_que_NO_llego_a_acta_tampoco_se_pierden(monkeypatch):
    """LA PERDIDA SESGADA.

    A cada vehiculo se le llamo a la API, conteste lo que conteste. Abajo solo
    sobreviven los que se multan, asi que sin arrastrarlas se pierde justo la
    respuesta de los que NO se pudieron cargar — que es la poblacion que hay que
    mirar para saber si el criterio rechaza de mas. Guardar solo el lado que salio
    bien es peor que no guardar nada: deja una muestra sesgada hacia el optimismo.
    """
    con_acta = _acta_lista("AF123CH", 3, 8, 2, 10).model_copy(
        update={"lecturas_patente": [{"frame": 3, "elegido": "AF123CH"}]}
    )
    sin_acta = _acta_fallida("no se leyo ninguna patente con formato argentino",
                             [{"frame": 7, "elegido": None}])
    v, _ = _con_actas(monkeypatch, [con_acta, sin_acta])

    # La que se multa viaja en su acta.
    assert [a.lecturas_patente[0]["frame"] for a in v.actas] == [3]
    # La que no llego a acta viaja arriba, etiquetada con SU vehiculo: el frame de
    # la lectura es el de la imagen leida y no alcanza para separar vehiculos.
    assert [l["frame"] for l in v.lecturas_patente] == [7]
    assert v.lecturas_patente[0]["vehiculo"] == 9, "el frame en que cruzo el segundo"


def test_arriba_no_se_repiten_las_lecturas_de_la_primera_acta(monkeypatch):
    """EL DOBLE CONTEO.

    Los campos de arriba son una copia de la primera acta para que todo lo que ya
    lee un veredicto siga funcionando. Copiar tambien las lecturas hacia que quien
    las junte sumara dos veces al primer vehiculo.
    """
    primera = _acta_lista("AF123CH", 3, 8, 2, 10).model_copy(
        update={"lecturas_patente": [{"frame": 3}]})
    segunda = _acta_lista("MNP347", 7, 14, 6, 16).model_copy(
        update={"lecturas_patente": [{"frame": 7}]})
    v, _ = _con_actas(monkeypatch, [primera, segunda])

    assert v.lecturas_patente == [], "arriba solo van las que no tienen acta"
    assert [a.lecturas_patente[0]["frame"] for a in v.actas] == [3, 7]


def test_sin_ninguna_acta_las_lecturas_de_todos_igual_quedan(monkeypatch):
    """El caso que MAS importa medir es justamente el que no deja acta."""
    v, _ = _con_actas(monkeypatch, [
        _acta_fallida("chapa ilegible", [{"frame": 2}]),
        _acta_fallida("chapa extranjera", [{"frame": 5}]),
    ])

    from triage.dominio import Decision

    assert v.decision is Decision.REVISION
    assert v.actas == []
    assert sorted(l["frame"] for l in v.lecturas_patente) == [2, 5]
    assert sorted(l["vehiculo"] for l in v.lecturas_patente) == [4, 9]


def test_las_lecturas_de_una_patente_repetida_tampoco_se_tiran(monkeypatch):
    """Descartar las actas repetidas es correcto; tirar su evidencia no.

    Es la rama que el propio docstring llama "el error mas caro que puede cometer
    esta rama", y era la que se quedaba sin ningun rastro de por que.
    """
    una = _acta_lista("AF123CH", 3, 8, 2, 10).model_copy(
        update={"lecturas_patente": [{"frame": 3}]})
    otra = _acta_lista("AF123CH", 7, 14, 6, 16).model_copy(
        update={"lecturas_patente": [{"frame": 7}]})
    v, _ = _con_actas(monkeypatch, [una, otra])

    from triage.dominio import Decision

    assert v.decision is Decision.REVISION, "las dos se descartan"
    assert sorted(l["frame"] for l in v.lecturas_patente) == [3, 7]


# --- anular la rafaga entera, y solo cuando corresponde ----------------------
#
# Anular es irreversible y es del CASO, no del vehiculo. Emitir una multa y anular
# el mismo caso son cosas incompatibles: si aunque sea un acta salio, el caso se
# cierra con `Siguiente` como hasta ahora.

from triage.dominio import Decision
from triage.veredicto import MOTIVO_SIN_DOMINIO, Veredicto, _varias_actas


def _acta_falsa(decision, motivo="", motivo_anulacion=None):
    return Veredicto(decision=decision, motivo=motivo,
                     motivo_anulacion=motivo_anulacion)


def _comunes_que_devuelven(veredictos, monkeypatch):
    """Monkeypatchea `_acta_de` para que devuelva `veredictos` en orden."""
    import triage.veredicto as V

    pendientes = list(veredictos)
    monkeypatch.setattr(V, "_acta_de", lambda _c, **k: pendientes.pop(0))


def test_ninguna_acta_y_todos_sin_chapa_anula_la_rafaga(monkeypatch):
    _comunes_que_devuelven([
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
    ], monkeypatch)
    v = _varias_actas([_Infractor(4), _Infractor(9)], comunes={})
    assert v.decision is Decision.ANULAR
    assert v.motivo_anulacion == MOTIVO_SIN_DOMINIO


def test_un_acta_emitida_impide_anular(monkeypatch):
    """EL BORDE QUE MAS CUESTA SI SALE MAL: anular tira una multa legitima."""
    _comunes_que_devuelven([
        _acta_falsa(Decision.INFRACCION, "cruzo en rojo"),
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
    ], monkeypatch)
    v = _varias_actas([_Infractor(4), _Infractor(9)], comunes={})
    assert v.decision is not Decision.ANULAR


def test_un_fallo_por_causa_nuestra_impide_anular(monkeypatch):
    """Basta un vehiculo que no llegamos a mirar para que el caso vuelva a la cola."""
    _comunes_que_devuelven([
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
        _acta_falsa(Decision.REVISION, "429 agotado"),
    ], monkeypatch)
    v = _varias_actas([_Infractor(4), _Infractor(9)], comunes={})
    assert v.decision is Decision.REVISION


def test_un_vehiculo_sin_TIR_impide_anular(monkeypatch):
    """No consta que cruzara en rojo, asi que no consta que no haya nada que multar."""
    _comunes_que_devuelven([
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
    ], monkeypatch)
    v = _varias_actas([_Infractor(4)], comunes={}, sin_juzgar=1)
    assert v.decision is not Decision.ANULAR


def test_la_rafaga_anulada_conserva_las_lecturas_de_TODOS(monkeypatch):
    """Y ACA PESA MAS QUE EN LA RAMA DE REVISION.

    La rama de anulacion retornaba antes de que se calculara `sobrantes`, asi que
    arriba viajaban solo las lecturas del PRIMER vehiculo. El caso queda cerrado
    -no vuelve a la cola- y esas lecturas son la unica evidencia de si la
    anulacion estuvo bien: quedarse con las del primero deja la muestra sesgada
    hacia los casos que salieron como se esperaba, que es la direccion en la que
    los numeros de este proyecto ya mintieron una vez.
    """
    _comunes_que_devuelven([
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO)
        .model_copy(update={"lecturas_patente": [{"frame": 2}]}),
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO)
        .model_copy(update={"lecturas_patente": [{"frame": 5}]}),
    ], monkeypatch)
    v = _varias_actas([_Infractor(4), _Infractor(9)], comunes={})

    assert v.decision is Decision.ANULAR
    assert sorted(l["frame"] for l in v.lecturas_patente) == [2, 5]
    assert sorted(l["vehiculo"] for l in v.lecturas_patente) == [4, 9], (
        "cada lectura tiene que poder volver a su vehiculo"
    )


# --- lo que ya se multo en esta misma fase no se vuelve a multar ----------------


def _con_actas_y_multadas(monkeypatch, resultados, ya_multadas):
    import triage.veredicto as V

    pendientes = iter(resultados)
    monkeypatch.setattr(V, "_acta_de", lambda c, **kw: next(pendientes))
    culpables = [_Infractor(4), _Infractor(9), _Infractor(14)][: len(resultados)]
    return V._varias_actas(culpables, {}, ya_multadas=frozenset(ya_multadas))


def test_el_vehiculo_ya_multado_en_esta_fase_no_recibe_otra_acta(monkeypatch):
    """El evento `_T003` muestra a los mismos que el `_T001`: se multa solo al nuevo."""
    from triage.dominio import Decision

    v = _con_actas_y_multadas(monkeypatch, [
        _acta_lista("AD424EV", 3, 8, 2, 10),
        _acta_lista("EF456GH", 7, 14, 6, 16),
    ], {"AD424EV"})
    assert v.decision is Decision.INFRACCION
    assert [a.patente for a in v.actas] == ["EF456GH"]
    assert v.patente == "EF456GH", "los campos de arriba son los de la primera acta que queda"
    # No queda pendiente: ya tiene su multa. El caso se cierra con Aprobar.
    assert v.sin_acta == 0
    assert "AD424EV" in v.motivo and "ya" in v.motivo


def test_si_todos_ya_estan_multados_en_esta_fase_no_sale_ningun_acta(monkeypatch):
    from triage.dominio import Decision

    v = _con_actas_y_multadas(monkeypatch, [
        _acta_lista("AD424EV", 3, 8, 2, 10),
        _acta_lista("EF456GH", 7, 14, 6, 16),
    ], {"AD424EV", "EF456GH"})
    assert v.decision is Decision.REVISION
    assert v.actas == []
    assert "ya tienen su multa" in v.motivo


def test_un_solo_infractor_ya_multado_en_esta_fase_va_a_revision():
    from triage.dominio import Decision
    from triage.veredicto import _sin_la_ya_multada

    acta = _acta_lista("AD424EV", 3, 8, 2, 10)
    v = _sin_la_ya_multada(acta, frozenset({"AD424EV"}))
    assert v.decision is Decision.REVISION
    assert "AD424EV" in v.motivo and "misma fase" in v.motivo
    # El que no esta multado sigue igual, y lo que no es infraccion ni se mira.
    assert _sin_la_ya_multada(acta, frozenset({"ZZ999ZZ"})) is acta
    assert _sin_la_ya_multada(acta, frozenset()) is acta


def test_si_falla_la_consulta_de_la_fase_el_analisis_sigue(monkeypatch):
    """Que falle el registro nunca puede tumbar un analisis."""
    from triage.veredicto import _multadas_de

    def revienta():
        raise RuntimeError("la base esta bloqueada")

    assert _multadas_de(revienta) == frozenset()
    assert _multadas_de(None) == frozenset()
    assert _multadas_de(lambda: {"AB123CD"}) == frozenset({"AB123CD"})


def test_cada_acta_lleva_la_caja_y_el_cruce_de_SU_vehiculo(monkeypatch):
    """La mesa recuadra y encabeza cada acta con lo de su vehiculo.

    Los campos de arriba del veredicto son los de la primera acta: sin llevarlos
    en cada una, la segunda se mostraria con el recuadro y el TIR de la primera.
    """
    v, _ = _con_actas(monkeypatch, [
        _acta_lista("AB123CD", 3, 8, 2, 10).model_copy(update={
            "vehiculo": [{"frame": 3, "caja": [1, 2, 3, 4]}],
            "frame_cruce": 4, "tir": 1.5, "pasado_foto1": 0.2}),
        _acta_lista("EF456GH", 7, 14, 6, 16).model_copy(update={
            "vehiculo": [{"frame": 7, "caja": [5, 6, 7, 8]}],
            "frame_cruce": 9, "tir": 3.0}),
    ])
    assert [a.vehiculo[0]["frame"] for a in v.actas] == [3, 7]
    assert [a.frame_cruce for a in v.actas] == [4, 9]
    assert [a.tir for a in v.actas] == [1.5, 3.0]
    assert v.actas[0].pasado_foto1 == 0.2
    assert v.actas[1].pasado_foto1 is None
