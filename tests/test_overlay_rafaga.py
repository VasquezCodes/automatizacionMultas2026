from triage.overlay_rafaga import leer_overlay_rafaga

BASE = "https://s.example.net/media/DATA/rawson/11/202606/W15"


def test_multicarril_se_reporta_sin_descargar():
    r = leer_overlay_rafaga([f"{BASE}_001A.jpg", f"{BASE}_002B.jpg"])
    assert r.multicarril is True
    assert r.frames == []


def test_rafaga_vacia_reporta_error():
    r = leer_overlay_rafaga([])
    assert r.error is not None
    assert r.frames == []
