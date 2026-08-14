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
