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
