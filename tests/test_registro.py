import sqlite3

from triage.dominio import Decision
from triage.registro import ESQUEMA, Registro, es_ciego
from triage.veredicto import Formulario, Veredicto


def veredicto_ok() -> Veredicto:
    return Veredicto(
        decision=Decision.INFRACCION,
        motivo="cruzó con el rojo iniciado hace 1.4s",
        frame_cruce=12,
        tir=1.4,
        patente="AB123CD",
        patente_score=0.94,
        patente_valida=True,
        formulario=Formulario(dominio="AB123CD", foto1=4, foto2=9,
                              fotoVideoDesde=4, fotoVideoHasta=11),
    )


def test_guarda_y_recupera_un_veredicto(tmp_path):
    r = Registro(tmp_path / "registro.db")
    fila = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    guardado = r.obtener(fila)
    assert guardado["evento_id"] == "evt-1"
    assert guardado["decision"] == "INFRACCION"
    assert guardado["tir"] == 1.4


def test_registra_la_decision_humana(tmp_path):
    r = Registro(tmp_path / "registro.db")
    fila = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    r.registrar_decision(fila, "RECHAZADO")
    assert r.obtener(fila)["decision_humana"] == "RECHAZADO"


def test_metricas_cuentan_solo_los_ciegos(tmp_path):
    r = Registro(tmp_path / "registro.db")
    f1 = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    r.registrar_decision(f1, "APROBADO")
    f2 = r.registrar_veredicto("evt-2", veredicto_ok(), ciego=True)
    r.registrar_decision(f2, "RECHAZADO")
    f3 = r.registrar_veredicto("evt-3", veredicto_ok(), ciego=False)
    r.registrar_decision(f3, "RECHAZADO")

    m = r.metricas()
    assert m["ciegos"] == 2
    assert m["coincidencias"] == 1


def test_muestreo_ciego_es_estable_para_el_mismo_evento():
    assert es_ciego("evt-1") == es_ciego("evt-1")


def test_muestreo_ciego_toma_aproximadamente_uno_de_cada_diez():
    ciegos = sum(es_ciego(f"evt-{i}") for i in range(1000))
    assert 60 <= ciegos <= 140


def test_un_caso_salteado_no_cuenta_como_desacuerdo(tmp_path):
    """Saltear no es decidir, y contarlo como decision hunde la tasa de aciertos.

    `metricas` compara la decision del motor contra la humana. Si un salteo
    entrara en esa cuenta, el motor diria INFRACCION, el humano no diria APROBADO,
    y la metrica lo leeria como error del motor. Con suficientes salteos la
    decision de automatizar se tomaria sobre un numero falso.
    """
    r = Registro(tmp_path / "registro.db")
    f1 = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    r.registrar_decision(f1, "APROBADO")
    f2 = r.registrar_veredicto("evt-2", veredicto_ok(), ciego=True)
    r.registrar_decision(f2, "SALTEADO")

    m = r.metricas()
    assert m["ciegos"] == 1, "el salteado no entra en la comparacion"
    assert m["coincidencias"] == 1
    assert m["salteados"] == 1, "pero se cuenta aparte: el caso no era obvio"


def test_reanalizar_el_mismo_evento_no_agrega_otra_fila(tmp_path):
    """Una fila por caso, no por carga de pagina.

    Al volverse automatico el analisis, cada F5, cada vuelta atras y cada
    reapertura del mismo caso insertaba otra fila. `total` y `tasa_abstencion`
    pasaban a calcularse sobre visitas en vez de sobre casos. Y como despues de
    calibrar una camara la unica forma de re-analizar es recargar, el flujo de
    calibracion perezosa generaba duplicados por diseno.
    """
    r = Registro(tmp_path / "registro.db")
    primera = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    segunda = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)

    assert primera == segunda, "el mismo evento tiene que volver a la misma fila"
    assert r.metricas()["total"] == 1


def test_reanalizar_actualiza_el_veredicto_y_conserva_la_decision_humana(tmp_path):
    """Lo que el motor dice se pisa; lo que la persona decidio, nunca.

    La decision humana es el dato caro del modo sombra: se anota una sola vez y
    no se puede reconstruir. El veredicto, en cambio, se recalcula siempre.
    """
    r = Registro(tmp_path / "registro.db")
    fila = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    r.registrar_decision(fila, "APROBADO")

    otro = veredicto_ok().model_copy(
        update={"decision": Decision.NO_INFRACCION, "motivo": "cruzo en amarillo"}
    )
    r.registrar_veredicto("evt-1", otro, ciego=True)

    guardado = r.obtener(fila)
    assert guardado["decision_humana"] == "APROBADO"
    assert guardado["decision"] == "NO_INFRACCION"
    assert guardado["motivo"] == "cruzo en amarillo"


def test_eventos_distintos_siguen_siendo_filas_distintas(tmp_path):
    r = Registro(tmp_path / "registro.db")
    assert r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False) !=         r.registrar_veredicto("evt-2", veredicto_ok(), ciego=False)
    assert r.metricas()["total"] == 2


def _fila_cruda(con, evento_id, motivo, decision_humana=None):
    con.execute(
        "INSERT INTO eventos (evento_id, momento, version_codigo, ciego, "
        "decision, motivo, formulario_json, decision_humana) "
        "VALUES (?,?,?,?,?,?,?,?)",
        (evento_id, "2026-01-01T00:00:00+00:00", "0.0.1", 1, "INFRACCION",
         motivo, "{}", decision_humana),
    )


def test_un_registro_viejo_con_duplicados_se_colapsa_al_abrirlo(tmp_path):
    """La base que ya venia acumulando una fila por F5 tiene que poder abrirse.

    Sobrevive la mas reciente, que trae el veredicto del codigo actual, pero
    hereda la decision humana anotada sobre la fila que existia en el momento en
    que el operador decidio: perderla seria perder la medicion.
    """
    ruta = tmp_path / "registro.db"
    con = sqlite3.connect(ruta)
    con.executescript(ESQUEMA)
    _fila_cruda(con, "evt-1", "primera lectura", decision_humana="APROBADO")
    _fila_cruda(con, "evt-1", "segunda lectura")
    _fila_cruda(con, "evt-2", "otro caso")
    con.commit()
    con.close()

    r = Registro(ruta)

    assert r.metricas()["total"] == 2
    fila = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    guardado = r.obtener(fila)
    assert guardado["decision_humana"] == "APROBADO"
    assert r.metricas()["total"] == 2


def test_el_salteo_del_bot_se_cuenta_aparte_del_humano(tmp_path):
    """Son cosas distintas y juntarlas infla una cifra que se lee como criterio.

    Un salteo humano dice algo del caso: que no era obvio tampoco para la persona.
    Uno del bot no dice nada del caso, solo que el motor no lo llamo infraccion.
    """
    from triage.registro import SALTEADO, SALTEADO_BOT, Registro
    from triage.veredicto import Veredicto
    from triage.dominio import Decision

    r = Registro(tmp_path / "r.db")
    humano = r.registrar_veredicto(
        "evt-humano", Veredicto(decision=Decision.REVISION, motivo="x"), True)
    bot = r.registrar_veredicto(
        "evt-bot", Veredicto(decision=Decision.NO_INFRACCION, motivo="y"), True)
    r.registrar_decision(humano, SALTEADO)
    r.registrar_decision(bot, SALTEADO_BOT)

    m = r.metricas()
    assert m["salteados"] == 1
    assert m["salteados_bot"] == 1
    # Ninguno de los dos entra en la comparacion: en los dos casos nadie decidio.
    assert m["ciegos"] == 0


def test_la_aprobacion_del_bot_no_cuenta_como_coincidencia(tmp_path):
    """Si contara, la tasa daria perfecta para siempre.

    El motor estaria comparandose consigo mismo, y esa cifra es justo la que se
    lee para decidir si el sistema anda. Ademas se cuenta aparte porque dice
    cuanta exposicion tiene: cada aprobacion del bot es un acta contra una persona
    real que salio del motor y de nadie mas.
    """
    from triage.registro import APROBADO_BOT, Registro
    from triage.veredicto import Veredicto
    from triage.dominio import Decision

    r = Registro(tmp_path / "r.db")
    fila = r.registrar_veredicto(
        "evt-bot", Veredicto(decision=Decision.INFRACCION, motivo="x"), True)
    r.registrar_decision(fila, APROBADO_BOT)

    m = r.metricas()
    assert m["aprobados_bot"] == 1
    assert m["ciegos"] == 0, "no entra en la comparacion"
    assert m["coincidencias"] == 0


def test_la_aprobacion_parcial_se_cuenta_aparte(tmp_path):
    """Un caso que emitio 2 de 3 actas no es lo mismo que uno que emitio las 3.

    El parcial vuelve a la cola: una persona lo va a decidir de nuevo sobre una
    rafaga que YA tiene actas emitidas. Es la cifra que dice cuantas veces pasa.
    """
    from triage.registro import APROBADO_BOT, APROBADO_PARCIAL_BOT, Registro
    from triage.veredicto import Veredicto
    from triage.dominio import Decision

    r = Registro(tmp_path / "r.db")
    for i, desenlace in enumerate([APROBADO_BOT, APROBADO_PARCIAL_BOT,
                                   APROBADO_PARCIAL_BOT]):
        fila = r.registrar_veredicto(
            f"ev-{i}",
            Veredicto(decision=Decision.INFRACCION, motivo="cruzo en rojo"),
            True,
        )
        r.registrar_decision(fila, desenlace)

    m = r.metricas()
    assert m["aprobados_bot"] == 1
    assert m["aprobados_parciales"] == 2
    # Y ninguno de los dos contamina la coincidencia: el motor se compararia
    # consigo mismo.
    assert m["coincidencias"] == 0


def test_una_anulacion_que_el_operador_aprobo_es_un_falso_negativo(tmp_path):
    """LA METRICA CON LA QUE SE DECIDE EMPEZAR A SALTEAR CASOS.

    `ANULAR` es el otro camino por el que el motor dice "no se multa", y es el
    irreversible. En un caso ciego el bot no actua y decide el operador: si el
    motor iba a anular y la persona aprobo, el motor se estaba comiendo una multa.
    Contando solo NO_INFRACCION, ese caso no aparecia en el numero.
    """
    from triage.registro import APROBADO, Registro
    from triage.veredicto import Veredicto
    from triage.dominio import Decision

    r = Registro(tmp_path / "r.db")
    fila = r.registrar_veredicto(
        "evt-anular",
        Veredicto(decision=Decision.ANULAR, motivo="no se leyo la chapa"),
        True,
    )
    r.registrar_decision(fila, APROBADO)

    m = r.metricas()
    assert m["falsos_negativos"] == 1
    assert m["ciegos"] == 1, "la decidio una persona: entra en la comparacion"


def test_las_anulaciones_del_bot_se_cuentan(tmp_path):
    """CUANTOS EXPEDIENTES CERRO EL BOT SOLO.

    `RECHAZADO_BOT` esta excluido de la comparacion, asi que sin contador propio
    no habia ninguna cifra que dijera cuantos casos cerro el bot sin vuelta. Es el
    numero que hace visible una caida del detector -que anularia la cola entera-
    antes de que se coma el dia.
    """
    from triage.registro import RECHAZADO_BOT, Registro
    from triage.veredicto import Veredicto
    from triage.dominio import Decision

    r = Registro(tmp_path / "r.db")
    fila = r.registrar_veredicto(
        "evt-bot",
        Veredicto(decision=Decision.ANULAR, motivo="no se leyo la chapa"),
        True,
    )
    r.registrar_decision(fila, RECHAZADO_BOT)

    m = r.metricas()
    assert m["rechazados_bot"] == 1
    assert m["ciegos"] == 0, "no entra en la comparacion"
    assert m["coincidencias"] == 0


def test_solo_cuentan_las_patentes_de_multas_EMITIDAS(tmp_path):
    """Un caso salteado no multo a nadie y no tiene por que bloquear al siguiente."""
    from triage.registro import (APROBADO_BOT, APROBADO_PARCIAL_BOT, Registro,
                                 SALTEADO_BOT)
    from triage.veredicto import Veredicto
    from triage.dominio import Decision

    r = Registro(tmp_path / "r.db")
    for patente, desenlace in [("AAA111", APROBADO_BOT),
                               ("BBB222", APROBADO_PARCIAL_BOT),
                               ("CCC333", SALTEADO_BOT),
                               ("DDD444", None)]:
        fila = r.registrar_veredicto(
            f"ev-{patente}",
            Veredicto(decision=Decision.INFRACCION, motivo="x", patente=patente),
            True,
        )
        if desenlace:
            r.registrar_decision(fila, desenlace)

    assert r.patentes_multadas(10) == {"AAA111", "BBB222"}
    assert r.patentes_multadas() == {"BBB222"}, "por defecto se mira solo la ultima"


def test_solo_se_miran_las_ultimas_N(tmp_path):
    """La ventana es finita a proposito: una segunda infraccion real del mismo
    vehiculo, horas despues, no tiene que caer adentro."""
    from triage.registro import APROBADO_BOT, Registro
    from triage.veredicto import Veredicto
    from triage.dominio import Decision

    r = Registro(tmp_path / "r.db")
    for i in range(6):
        fila = r.registrar_veredicto(
            f"ev-{i}",
            Veredicto(decision=Decision.INFRACCION, motivo="x", patente=f"P{i:05d}"),
            True,
        )
        r.registrar_decision(fila, APROBADO_BOT)

    assert r.patentes_multadas(3) == {"P00003", "P00004", "P00005"}
    assert "P00000" not in r.patentes_multadas(3), "la mas vieja ya salio de la ventana"



def test_por_defecto_la_ventana_es_UNA_sola_multa(tmp_path):
    """Un mismo vehiculo puede infringir varias veces.

    La ventana no esta para detectar reincidentes sino para atajar el duplicado
    inmediato: el mismo cruce visto por la otra camara de la esquina, servido a
    continuacion. Una ventana ancha se traga infracciones legitimas.
    """
    from triage.registro import APROBADO_BOT, Registro

    assert Registro.ULTIMAS_MULTAS == 1

    from triage.veredicto import Veredicto
    from triage.dominio import Decision

    r = Registro(tmp_path / "r.db")
    for i, patente in enumerate(("AAA111", "BBB222", "AAA111")):
        fila = r.registrar_veredicto(
            f"ev-{i}",
            Veredicto(decision=Decision.INFRACCION, motivo="x", patente=patente),
            True,
        )
        r.registrar_decision(fila, APROBADO_BOT)
    # El mismo vehiculo multado dos veces con otra en el medio: la primera ya salio
    # de la ventana, asi que la tercera no se frena por parecerse a ella.
    assert r.patentes_multadas() == {"AAA111"}


# --- las anulaciones del bot -------------------------------------------------


def test_anular_equivale_a_que_una_persona_rechace(tmp_path):
    """El equivalente humano de ANULAR es RECHAZADO, el mismo de NO_INFRACCION.

    Que dos decisiones del motor mapeen al mismo desenlace humano es correcto: las
    dos significan que no se emite multa, y el portal no distingue cual de las dos
    fue. Sin el mapa, toda anulacion del motor contaria como desacuerdo con el
    operador aunque los dos hayan hecho exactamente lo mismo.
    """
    from triage.dominio import Decision
    from triage.registro import Registro
    from triage.veredicto import Veredicto

    repo = Registro(tmp_path / "r.db")
    v = Veredicto(decision=Decision.ANULAR, motivo="sin dominio",
                  motivo_anulacion="SIN_DOMINIO")
    fila = repo.registrar_veredicto(evento_id="e1", veredicto=v, ciego=True)
    repo.registrar_decision(fila, "RECHAZADO")
    assert repo.metricas()["coincidencias"] == 1


def test_lo_que_anulo_el_bot_no_cuenta_como_coincidencia(tmp_path):
    """MISMO MOTIVO QUE APROBADO_BOT: no es la opinion de una persona.

    Contar la decision que el propio bot ejecuto como si un operador la hubiera
    confirmado mide al motor contra si mismo, que es la direccion en la que los
    numeros de este proyecto ya mintieron una vez.
    """
    from triage.dominio import Decision
    from triage.registro import RECHAZADO_BOT, Registro
    from triage.veredicto import Veredicto

    repo = Registro(tmp_path / "r.db")
    v = Veredicto(decision=Decision.ANULAR, motivo="sin dominio",
                  motivo_anulacion="SIN_DOMINIO")
    fila = repo.registrar_veredicto(evento_id="e2", veredicto=v, ciego=True)
    repo.registrar_decision(fila, RECHAZADO_BOT)
    assert repo.metricas()["ciegos"] == 0, "no entra en la comparacion"


# --- el mismo cruce, multado una sola vez --------------------------------------
#
# El 21/09 salieron cuatro patentes multadas DOS veces por el mismo cruce. La
# camara dispara un evento por vehiculo (`_T001`, `_T003`...) dentro de la misma
# fase roja, y cada rafaga muestra a TODOS los que cruzaron: multando a todos en
# cada evento, el segundo evento repite al primero. El control viejo miraba solo
# la ultima multa y la buscaba por `id`, que no es el orden de aprobacion porque
# un evento reanalizado conserva su fila vieja.

EV_T001 = "/gvialblobcontainer/FOTOS/pocito/3/813/81320260917182538_T001/81320260917182538_T001_00B.jpg"
EV_T003 = "/gvialblobcontainer/FOTOS/pocito/3/813/81320260917182538_T003/81320260917182538_T003_00B.jpg"
EV_OTRA_FASE = "/gvialblobcontainer/FOTOS/pocito/3/813/81320260917183012_T001/81320260917183012_T001_00B.jpg"
EV_OTRA_ESQUINA = "/gvialblobcontainer/FOTOS/pocito/3/814/81420260917182538_T001/81420260917182538_T001_00B.jpg"


def _multa(r, evento, patentes, desenlace):
    from triage.dominio import Decision
    from triage.veredicto import Acta, Veredicto

    v = Veredicto(decision=Decision.INFRACCION, motivo="x", patente=patentes[0],
                  actas=[Acta(patente=p) for p in patentes] if len(patentes) > 1 else [])
    fila = r.registrar_veredicto(evento, v, False)
    if desenlace:
        r.registrar_decision(fila, desenlace)


def test_la_fase_sale_de_la_esquina_y_del_sello_del_evento():
    from triage.registro import fase_de

    assert fase_de(EV_T001) == fase_de(EV_T003) == "pocito/813/20260917182538"
    assert fase_de(EV_OTRA_FASE) != fase_de(EV_T001)
    assert fase_de(EV_OTRA_ESQUINA) != fase_de(EV_T001)
    assert fase_de("cualquier-cosa") is None


def test_las_patentes_ya_multadas_en_la_misma_fase(tmp_path):
    from triage.registro import APROBADO, APROBADO_PARCIAL_BOT, Registro, SALTEADO_BOT

    r = Registro(tmp_path / "r.db")
    _multa(r, EV_T001, ["AD424EV", "AB111CD"], APROBADO_PARCIAL_BOT)   # dos actas
    _multa(r, EV_OTRA_FASE, ["ZZ999ZZ"], APROBADO)                      # otra fase
    _multa(r, EV_OTRA_ESQUINA, ["YY888YY"], APROBADO)                   # otra esquina
    assert r.patentes_multadas_en_la_fase(EV_T003) == {"AD424EV", "AB111CD"}
    # Un evento salteado de la misma fase no multo a nadie.
    r2 = Registro(tmp_path / "r2.db")
    _multa(r2, EV_T001, ["AD424EV"], SALTEADO_BOT)
    assert r2.patentes_multadas_en_la_fase(EV_T003) == set()
    assert r2.patentes_multadas_en_la_fase("cualquier-cosa") == set()


def test_el_mismo_evento_que_vuelve_a_la_cola_ve_sus_propias_actas(tmp_path):
    """Una aprobacion parcial devuelve el caso a la cola con actas YA emitidas."""
    from triage.registro import APROBADO_PARCIAL_BOT, Registro

    r = Registro(tmp_path / "r.db")
    _multa(r, EV_T001, ["AD424EV"], APROBADO_PARCIAL_BOT)
    assert r.patentes_multadas_en_la_fase(EV_T001) == {"AD424EV"}


def test_una_base_vieja_sin_la_columna_de_patentes_sigue_andando(tmp_path):
    import sqlite3
    from triage.registro import APROBADO_BOT, Registro

    ruta = tmp_path / "vieja.db"
    Registro(ruta)
    con = sqlite3.connect(ruta)
    con.execute("ALTER TABLE eventos DROP COLUMN patentes_json")
    con.commit(); con.close()
    r = Registro(ruta)      # la vuelve a crear
    _multa(r, EV_T001, ["AD424EV"], APROBADO_BOT)
    assert r.patentes_multadas_en_la_fase(EV_T003) == {"AD424EV"}


# --- las correcciones de la mesa de revision --------------------------------


def test_las_correcciones_de_la_mesa_se_anotan_y_se_cuentan(tmp_path):
    """La primera medicion de cuantas veces el acta del bot necesitaba arreglo."""
    r = Registro(tmp_path / "registro.db")
    f1 = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    f2 = r.registrar_veredicto("evt-2", veredicto_ok(), ciego=False)
    f3 = r.registrar_veredicto("evt-3", veredicto_ok(), ciego=False)
    for f in (f1, f2, f3):
        r.registrar_decision(f, "APROBADO")
    r.registrar_correcciones(f1, 0, [
        {"campo": "foto1", "bot": 18, "final": 17},
        {"campo": "dominio", "bot": "MTJ110", "final": "MTJ118"},
    ])
    r.registrar_correcciones(f2, 0, [{"campo": "foto1", "bot": 5, "final": 4}])

    m = r.metricas()["revision_humana"]
    assert m["casos_aprobados"] == 3
    assert m["casos_con_cambios"] == 2
    assert m["cambios_por_campo"] == {"foto1": 2, "dominio": 1}
    assert m["anulaciones_por_motivo"] == {}


def test_las_anulaciones_de_la_mesa_se_cuentan_por_motivo(tmp_path):
    r = Registro(tmp_path / "registro.db")
    f = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    r.registrar_decision(f, "RECHAZADO")
    r.registrar_correcciones(f, 0, [
        {"campo": "anulacion", "bot": None, "final": "VEHICULO_OFICIAL"}])
    m = r.metricas()["revision_humana"]
    assert m["anulaciones_por_motivo"] == {"VEHICULO_OFICIAL": 1}
    assert m["casos_con_cambios"] == 0, "anular no es aprobar con cambios"


def test_el_valor_de_la_correccion_se_guarda_tal_cual(tmp_path):
    r = Registro(tmp_path / "registro.db")
    f = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    cambio = {"campo": "recorte", "bot": {"frame": 4, "caja": [1, 2, 3, 4]},
              "final": {"frame": 5, "caja": [5, 6, 7, 8]}}
    r.registrar_correcciones(f, 1, [cambio])
    assert r.correcciones_de(f) == [{"acta": 1, **cambio}]


def test_una_base_vieja_sin_la_tabla_de_correcciones_sigue_andando(tmp_path):
    ruta = tmp_path / "registro.db"
    with sqlite3.connect(ruta) as con:
        con.executescript(ESQUEMA)
    r = Registro(ruta)
    f = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    r.registrar_correcciones(f, 0, [{"campo": "foto2", "bot": 9, "final": 10}])
    assert r.metricas()["revision_humana"]["cambios_por_campo"] == {"foto2": 1}
