from triage.vehiculos import Deteccion, Traza


def det(frame: int, y1: float, y2: float, x1=100.0, x2=200.0) -> Deteccion:
    return Deteccion(frame=frame, track_id=1, x1=x1, y1=y1, x2=x2, y2=y2, confianza=0.9)


def test_frente_es_el_borde_superior_en_vista_trasera():
    """El vehículo se aleja de la cámara: su frente es el borde lejano."""
    d = det(frame=0, y1=300.0, y2=500.0)
    assert d.frente() == (150.0, 300.0)


def test_centro_inferior_es_la_cola():
    d = det(frame=0, y1=300.0, y2=500.0)
    assert d.centro_inferior() == (150.0, 500.0)


def test_detecta_caja_tocando_el_borde():
    d = det(frame=0, y1=0.0, y2=200.0)
    assert d.toca_borde(ancho=2560, alto=1440) is True


def test_caja_interior_no_toca_el_borde():
    d = det(frame=0, y1=300.0, y2=500.0)
    assert d.toca_borde(ancho=2560, alto=1440) is False


def test_traza_ordena_las_detecciones_por_frame():
    t = Traza(track_id=1, detecciones=[det(5, 300, 500), det(2, 400, 600)])
    assert [d.frame for d in t.detecciones] == [2, 5]


def test_traza_expone_primer_y_ultimo_frame():
    t = Traza(track_id=1, detecciones=[det(2, 400, 600), det(5, 300, 500)])
    assert t.primer_frame == 2
    assert t.ultimo_frame == 5


def test_la_deteccion_incluye_las_motos():
    """En la provincia son una parte grande del transito y se pierden facil.

    YOLO ve a la PERSONA con mas confianza que a la moto, porque el conductor tapa
    la mayor parte del vehiculo, asi que la moto sale con 0.3-0.5. Con el umbral en
    0.4 se perdian. Bajarlo es seguro porque el filtro fuerte esta despues: para
    ser candidato hay que cruzar las dos lineas.
    """
    from triage.vehiculos import CLASES_VEHICULO, CONFIANZA_MINIMA

    assert 3 in CLASES_VEHICULO, "la clase 3 de COCO es `motorcycle`"
    assert CONFIANZA_MINIMA <= 0.3, "con 0.4 se perdian las motos al cruzar"


def test_las_constantes_de_asociacion_conservan_lo_medido():
    """Fija los valores que se eligieron midiendo sobre rafagas reales.

    No prueba que el seguimiento funcione —eso necesita rafagas completas—; evita
    que alguien los mueva creyendo que salieron de la nada. El umbral esta puesto
    contra dos numeros medidos en la rafaga 000005: el paso mas exigente de la
    camioneta que cruza cuesta 0.72, y el par mas cercano entre dos vehiculos
    DISTINTOS cuesta 2.8. Cualquier valor entre esos dos separa los dos casos.
    """
    from triage.asociacion import (
        FRAMES_DE_GRACIA,
        RAZON_MAXIMA_DE_TAMANO,
        UMBRAL_ASOCIACION,
    )

    assert 0.72 < UMBRAL_ASOCIACION < 2.8
    assert FRAMES_DE_GRACIA >= 1, "sin gracia, un frame ocluido parte el cruce en dos"
    assert RAZON_MAXIMA_DE_TAMANO >= 2.0, "un vehiculo que se acerca crece rapido"
