from triage.camaras import ConfigCamara, LineaDetencion, RepositorioCamaras
from triage.dominio import Decision
from triage.veredicto import analizar_rafaga

BASE = "https://s.example.net/media/DATA/rawson/11/202606/W15"


def test_multicarril_va_a_revision_sin_descargar(tmp_path):
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg", f"{BASE}_002B.jpg"],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        plantillas={},
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    assert "carril" in v.motivo.lower()


def test_camara_sin_calibrar_va_a_revision(tmp_path):
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg", f"{BASE}_002A.jpg"],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        plantillas={},
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    assert "calibr" in v.motivo.lower()


def test_rafaga_vacia_va_a_revision(tmp_path):
    v = analizar_rafaga(
        urls=[],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        plantillas={},
        api_key="x",
    )
    assert v.decision is Decision.REVISION


def test_error_de_descarga_va_a_revision(tmp_path):
    repo = RepositorioCamaras(tmp_path / "c.json")
    repo.guardar(
        ConfigCamara(
            clave="rawson/11/A",
            linea=LineaDetencion(0, 800, 2560, 800),
            tolerancia_px=15,
            margen_acta=3,
            margen_video=5,
        )
    )
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg?se=2020-01-01T00%3A00%3A00Z"],
        repo_camaras=repo,
        plantillas={},
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    assert "sas" in v.motivo.lower() or "venc" in v.motivo.lower()


def test_incoherencia_entre_timestamp_y_tir_va_a_revision():
    """La diferencia timestamp - TIR es una constante del evento: si varía, hay error."""
    import numpy as np

    from triage.dominio import Frame
    from triage.veredicto import _incoherencia

    frames = [Frame(indice=0, tir=2.0), Frame(indice=1, tir=2.5)]
    imagenes = {0: np.zeros((4, 4), np.uint8), 1: np.zeros((4, 4), np.uint8)}

    class MarcaFalsa:
        def __init__(self, s):
            self.s = s

        def segundos_del_dia(self):
            return self.s

    import triage.veredicto as v

    original = v.leer_fecha
    # frame 0 -> 5.0 - 2.0 = 3.0 ; frame 1 -> 6.0 - 2.5 = 3.5  → incoherente
    valores = iter([MarcaFalsa(5.0), MarcaFalsa(6.0)])
    v.leer_fecha = lambda img, pl: next(valores)
    try:
        assert "desfasaje" in _incoherencia(frames, imagenes, {"0": None})
    finally:
        v.leer_fecha = original


def test_coherencia_correcta_no_bloquea():
    import numpy as np

    from triage.dominio import Frame
    import triage.veredicto as v

    frames = [Frame(indice=0, tir=2.0), Frame(indice=1, tir=2.5)]
    imagenes = {0: np.zeros((4, 4), np.uint8), 1: np.zeros((4, 4), np.uint8)}

    class MarcaFalsa:
        def __init__(self, s):
            self.s = s

        def segundos_del_dia(self):
            return self.s

    original = v.leer_fecha
    valores = iter([MarcaFalsa(5.0), MarcaFalsa(5.5)])   # diferencia constante 3.0
    v.leer_fecha = lambda img, pl: next(valores)
    try:
        assert v._incoherencia(frames, imagenes, {"0": None}) is None
    finally:
        v.leer_fecha = original


def test_sin_fechas_legibles_la_guarda_calla():
    import numpy as np

    from triage.dominio import Frame
    import triage.veredicto as v
    from triage.overlay.fecha import FechaIlegible

    frames = [Frame(indice=0, tir=2.0), Frame(indice=1, tir=2.5)]
    imagenes = {0: np.zeros((4, 4), np.uint8), 1: np.zeros((4, 4), np.uint8)}

    def falla(img, pl):
        raise FechaIlegible("ilegible")

    original = v.leer_fecha
    v.leer_fecha = falla
    try:
        assert v._incoherencia(frames, imagenes, {"0": None}) is None
    finally:
        v.leer_fecha = original
