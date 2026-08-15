from fastapi.testclient import TestClient

from triage.api import crear_app


def cliente(tmp_path) -> TestClient:
    return TestClient(crear_app(directorio_datos=tmp_path, api_key="x"))


def test_salud_responde(tmp_path):
    r = cliente(tmp_path).get("/salud")
    assert r.status_code == 200
    assert r.json()["estado"] == "ok"


def test_analizar_multicarril_devuelve_revision(tmp_path):
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    r = cliente(tmp_path).post(
        "/analizar",
        json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg", f"{base}_002B.jpg"]},
    )
    assert r.status_code == 200
    assert r.json()["veredicto"]["decision"] == "REVISION"
    assert "fila_id" in r.json()


def test_analizar_informa_si_el_evento_es_ciego(tmp_path):
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    r = cliente(tmp_path).post(
        "/analizar", json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg"]}
    )
    assert isinstance(r.json()["ciego"], bool)


def test_registrar_decision_humana(tmp_path):
    c = cliente(tmp_path)
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    fila = c.post(
        "/analizar", json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg"]}
    ).json()["fila_id"]
    r = c.post("/decision", json={"fila_id": fila, "decision_humana": "RECHAZADO"})
    assert r.status_code == 200


def test_calibrar_guarda_la_linea(tmp_path):
    c = cliente(tmp_path)
    r = c.post(
        "/calibrar",
        json={"clave": "rawson/11/A", "x1": 0, "y1": 800, "x2": 2560, "y2": 800},
    )
    assert r.status_code == 200
    assert (tmp_path / "camaras.json").exists()


def test_metricas_responde(tmp_path):
    r = cliente(tmp_path).get("/metricas")
    assert r.status_code == 200
    assert "tasa_abstencion" in r.json()


def test_rafaga_devuelve_la_tira(tmp_path):
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    r = cliente(tmp_path).post(
        "/rafaga",
        json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg", f"{base}_002B.jpg"]},
    )
    assert r.status_code == 200
    assert r.json()["multicarril"] is True


def test_el_servicio_arranca_sin_token_de_patentes(tmp_path, monkeypatch):
    """El escalon 1 no lee patentes, asi que el token no puede ser requisito.

    Exigirlo para arrancar dejaba sin servicio a quien solo quiere leer el
    overlay, que es el uso del dia a dia.
    """
    import importlib
    import sys

    monkeypatch.delenv("PLATE_RECOGNIZER_TOKEN", raising=False)
    monkeypatch.setenv("TRIAGE_DATOS", str(tmp_path))
    sys.modules.pop("triage.__main__", None)
    modulo = importlib.import_module("triage.__main__")

    cliente = TestClient(modulo.app)
    assert cliente.get("/salud").json()["estado"] == "ok"
