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


def test_el_tracker_sigue_al_vehiculo_entre_frames_muy_separados():
    """Con el default de supervision, el vehiculo que cruza desaparece del tracker.

    ByteTrack viene calibrado para video de 30 fps, donde entre frames el vehiculo
    casi no se mueve. Nuestras rafagas van a ~2 fps y el solapamiento entre
    detecciones consecutivas del auto que cruza baja a 0.20, con el default
    exigiendo justo eso. Sobre imagenes reales, NINGUNA traza seguia al vehiculo.

    Lo que se verifica es que el vehiculo tenga traza en TODOS los frames, no que
    haya una sola traza: con el default el tracker no crea trazas nuevas, devuelve
    vacio, asi que contar identificadores distintos daria uno y pareceria correcto.
    """
    import numpy as np
    import supervision as sv

    from triage.vehiculos import DISTANCIA_MAXIMA_ASOCIACION

    def seguir(umbral: float) -> list[int]:
        tracker = sv.ByteTrack(minimum_matching_threshold=umbral)
        seguidos = []
        # Cajas de 100x100 corridas 78 px por paso: IoU ~ 0.12, del orden del peor
        # caso medido sobre imagenes reales.
        for paso in range(4):
            x = 100 + paso * 78
            detecciones = sv.Detections(
                xyxy=np.array([[x, 100, x + 100, 200]], dtype=np.float32),
                confidence=np.array([0.9], dtype=np.float32),
                class_id=np.array([2]),
            )
            seguidos.append(len(tracker.update_with_detections(detecciones)))
        return seguidos

    assert seguir(DISTANCIA_MAXIMA_ASOCIACION) == [1, 1, 1, 1]
    # El default pierde el vehiculo desde el segundo frame. Si esto dejara de ser
    # cierto, el ajuste ya no hace falta y conviene volver al default.
    assert seguir(0.8) == [1, 0, 0, 0]
