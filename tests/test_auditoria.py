"""La auditoria diaria: lo que se revisa DESPUES de aprobar, para que un error lo
encuentre el operador ese mismo dia y no el cliente una semana despues.

Nacio el 21/09, cuando revisar a mano 182 actas aprobadas encontro una foto1 en
amarillo, dos vehiculos oficiales y cuatro patentes multadas dos veces.
"""

from triage.auditoria import duplicadas, tir_sospechoso

EV = "/gvialblobcontainer/FOTOS/pocito/3/813/81320260917182538_T00{}/81320260917182538_T00{}_00B.jpg"


def test_foto1_en_amarillo_es_lo_primero_que_se_avisa():
    avisos = tir_sospechoso(10.4, {"fotoVideoDesde": 0.0, "foto1": 0.0, "foto2": 1.4, "fotoVideoHasta": 2.4})
    assert any("AMARILLO" in a and "foto1" in a for a in avisos)


def test_el_tir_del_cruce_tiene_que_caer_entre_foto1_y_foto2():
    """Si no cae, el reloj de la rafaga estaba corrido: 11.2 contra 1.0 y 2.4."""
    avisos = tir_sospechoso(11.2, {"fotoVideoDesde": 0.8, "foto1": 1.0, "foto2": 2.4, "fotoVideoHasta": 4.0})
    assert any("RELOJ" in a for a in avisos)
    avisos = tir_sospechoso(3.6, {"fotoVideoDesde": 13.0, "foto1": 13.2, "foto2": 29.0, "fotoVideoHasta": 32.0})
    assert any("RELOJ" in a for a in avisos)


def test_un_acta_sana_no_avisa_nada():
    assert tir_sospechoso(4.8, {"fotoVideoDesde": 4.0, "foto1": 4.2, "foto2": 9.0, "fotoVideoHasta": 11.0}) == []
    # Una decima de diferencia entre lectores no es un reloj corrido.
    assert tir_sospechoso(16.0, {"foto1": 15.9, "foto2": 16.1}) == []
    # Lo que no se pudo leer no avisa: no poder verificar no es un error.
    assert tir_sospechoso(4.8, {"foto1": None, "foto2": None}) == []
    assert tir_sospechoso(None, {"foto1": 1.0, "foto2": 2.0}) == []


def test_la_misma_patente_aprobada_dos_veces_en_la_misma_fase():
    aprobadas = [
        (EV.format(1, 1), ["AD424EV", "AB111CD"]),
        (EV.format(3, 3), ["AD424EV"]),
        (EV.format(3, 3).replace("182538", "190000"), ["AD424EV"]),   # otra fase: reincidente
    ]
    rep = duplicadas(aprobadas)
    assert list(rep) == [("pocito/813/20260917182538", "AD424EV")]
    assert len(rep[("pocito/813/20260917182538", "AD424EV")]) == 2


def test_sin_duplicadas_no_hay_nada():
    assert duplicadas([(EV.format(1, 1), ["AD424EV"]), (EV.format(3, 3), ["ZZ999ZZ"])]) == {}
    assert duplicadas([("sin-formato", ["AD424EV"]), ("sin-formato-2", ["AD424EV"])]) == {}


def test_el_caso_real_del_amarillo_se_ve_aunque_foto1_y_foto2_no_se_lean():
    """ANN293 en 817/A: los testigos no leen foto1 ni foto2 en esa camara, pero si
    el fin del video, que muestra 2.4 cuando el motor decia 10.4 en el cruce. El
    cruce es anterior al fin del video, asi que su TIR no puede ser mayor."""
    avisos = tir_sospechoso(10.4, {"foto1": None, "foto2": None, "fotoVideoHasta": 2.4})
    assert any("RELOJ" in a and "fotoVideoHasta" in a for a in avisos)
    # Y al reves: el cruce es posterior al inicio del video.
    avisos = tir_sospechoso(3.6, {"fotoVideoDesde": 13.0, "foto1": None, "foto2": None})
    assert any("RELOJ" in a and "fotoVideoDesde" in a for a in avisos)
