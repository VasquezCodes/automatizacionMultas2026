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
    # video_desde = R = 4 (solo restricción de rojo)
    assert r.evidencia.video_desde == 4
    # foto1 = max(R=4, v_completo=0) = 4, y 4 < c_fin=7
    assert r.evidencia.foto1 == 4
    # foto2 = c_fin + margen_acta = 9
    assert r.evidencia.foto2 == 9
    # video_hasta = foto2 + margen_video = 11
    assert r.evidencia.video_hasta == 11
    assert r.evidencia.calidad_foto1 is CalidadFoto1.COMPLETO


def test_vehiculo_que_aparece_despues_del_rojo_corre_foto1():
    """V manda sobre R cuando el auto entra en escena con el rojo ya puesto."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=8),
        visibilidad=Visibilidad(v_completo=6, v_parcial=5),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.video_desde == 4   # el video sí puede arrancar en R
    assert r.evidencia.foto1 == 6         # el acta no: espera al vehículo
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


def test_sin_frame_valido_para_el_acta_va_a_revision():
    """Cruzó justo al arrancar el rojo: no hay frame con rojo y auto sin cruzar."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=4, c_fin=4),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION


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


def test_foto2_fuera_de_la_rafaga_va_a_revision():
    """La ráfaga termina antes de mostrar al vehículo despejando la intersección."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=10, c_fin=11),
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
