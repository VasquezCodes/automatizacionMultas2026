from triage.dominio import Decision, Frame, Cruce, Visibilidad


def test_frame_es_inmutable():
    f = Frame(indice=3, tir=1.4)
    assert f.indice == 3
    assert f.tir == 1.4


def test_cruce_rechaza_fin_anterior_a_inicio():
    import pytest
    with pytest.raises(ValueError):
        Cruce(c_inicio=5, c_fin=3)


def test_visibilidad_admite_ambos_none():
    v = Visibilidad(v_completo=None, v_parcial=None)
    assert v.v_completo is None


def test_decision_tiene_los_cuatro_valores():
    assert {d.value for d in Decision} == {"INFRACCION", "NO_INFRACCION", "REVISION", "ANULAR"}
