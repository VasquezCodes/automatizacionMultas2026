from triage.dominio import Decision
from triage.registro import Registro, es_ciego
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
