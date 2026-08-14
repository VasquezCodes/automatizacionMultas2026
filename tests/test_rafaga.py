from triage.rafaga import es_multicarril, parsear_frame, parsear_rafaga

BASE = "https://storage.example.net/media/DATA/rawson/11/202606/W15"


def test_extrae_indice_y_camara():
    f = parsear_frame(f"{BASE}_025B.jpg?sig=abc&se=2026-01-01T00%3A00%3A00Z")
    assert f.indice == 25
    assert f.camara == "B"


def test_extrae_indice_sin_camara():
    f = parsear_frame(f"{BASE}_012.jpg")
    assert f.indice == 12
    assert f.camara is None


def test_url_sin_patron_devuelve_none():
    assert parsear_frame("https://storage.example.net/logo.png") is None


def test_rafaga_queda_ordenada_por_indice():
    urls = [f"{BASE}_003A.jpg", f"{BASE}_001A.jpg", f"{BASE}_002A.jpg"]
    assert [f.indice for f in parsear_rafaga(urls)] == [1, 2, 3]


def test_rafaga_descarta_urls_no_parseables():
    urls = [f"{BASE}_001A.jpg", "https://storage.example.net/logo.png"]
    assert len(parsear_rafaga(urls)) == 1


def test_detecta_multicarril():
    frames = parsear_rafaga([f"{BASE}_001A.jpg", f"{BASE}_002B.jpg"])
    assert es_multicarril(frames) is True


def test_un_solo_carril_no_es_multicarril():
    frames = parsear_rafaga([f"{BASE}_001A.jpg", f"{BASE}_002A.jpg"])
    assert es_multicarril(frames) is False


def test_sin_letra_de_camara_no_es_multicarril():
    frames = parsear_rafaga([f"{BASE}_001.jpg", f"{BASE}_002.jpg"])
    assert es_multicarril(frames) is False
