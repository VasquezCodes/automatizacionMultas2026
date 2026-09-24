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


def test_el_muestreo_ciego_viene_apagado(tmp_path):
    """Se apago cuando el asistente paso a saltear solo lo que no es infraccion.

    Con las dos cosas juntas el operador no interviene en ningun caso, y un caso
    ciego -que no le muestra nada- solo lo frenaria.

    Lo que se perdio conviene tenerlo escrito y no solo commiteado: era la unica
    medicion del acierto del motor no contaminada por haberle mostrado antes su
    opinion. Con el salteo automatico encima, no queda ningun mecanismo que pueda
    revelar un falso negativo. La red que queda es el archivo de casos, y es
    pasiva: solo sirve si alguien la mira.
    """
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    r = cliente(tmp_path).post(
        "/analizar", json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg"]}
    )
    assert r.json()["ciego"] is False


def test_el_muestreo_ciego_se_puede_volver_a_encender(tmp_path, monkeypatch):
    """Apagado por configuracion y no borrado: encenderlo es una variable."""
    import triage.api as api

    monkeypatch.setattr(api, "ciego_cada", 1)   # todos ciegos, para el test
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    r = cliente(tmp_path).post(
        "/analizar", json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg"]}
    )
    assert r.json()["ciego"] is True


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


def test_calibrar_guarda_la_polilinea_de_salida(tmp_path):
    """La extension manda DESDE con dos puntos y la salida como polilinea."""
    c = cliente(tmp_path)
    r = c.post(
        "/calibrar",
        json={"clave": "rawson/11/A", "x1": 0, "y1": 800, "x2": 2560, "y2": 800,
              "salida": [[0, 650], [1400, 650], [1600, 1100]]},
    )
    assert r.status_code == 200

    from triage.camaras import RepositorioCamaras

    config = RepositorioCamaras(tmp_path / "camaras.json").obtener("rawson/11/A")
    assert config.salida == ((0, 650), (1400, 650), (1600, 1100))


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


URL_FRAME = "https://s.example.net/media/DATA/rawson/11/202606/W15_001A.jpg?sig=x"


def test_camara_desconocida_se_reporta_sin_calibrar(tmp_path):
    r = cliente(tmp_path).get("/camara", params={"url": URL_FRAME}).json()
    assert r["calibrada"] is False
    assert r["clave"]


def test_calibrar_por_url_deriva_la_clave(tmp_path):
    """La extension manda la URL y el servicio deriva la clave.

    Asi las reglas de identidad de camara viven en un solo lugar: tenerlas
    tambien en JavaScript se desincronizaria en silencio, y el sintoma seria
    calibrar una camara y aplicarle la linea a otra.
    """
    c = cliente(tmp_path)
    r = c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20,
                                        "x2": 30, "y2": 40})
    assert r.status_code == 200
    clave = r.json()["clave"]
    r = c.get("/camara", params={"url": URL_FRAME}).json()
    assert (r["clave"], r["calibrada"]) == (clave, True)


def test_calibrar_sin_clave_ni_url_es_error(tmp_path):
    r = cliente(tmp_path).post("/calibrar", json={"x1": 1, "y1": 2, "x2": 3, "y2": 4})
    assert r.status_code == 422


def test_reabrir_el_mismo_caso_no_agrega_otra_fila(tmp_path):
    """Un F5 o una recarga tras calibrar no son casos nuevos."""
    c = cliente(tmp_path)
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    pedido = {"evento_id": "evt-1", "urls": [f"{base}_001A.jpg"]}
    primera = c.post("/analizar", json=pedido).json()
    segunda = c.post("/analizar", json=pedido).json()

    assert primera["fila_id"] == segunda["fila_id"]
    assert primera["ciego"] == segunda["ciego"], "el muestreo ciego es deterministico"
    assert c.get("/metricas").json()["total"] == 1


def test_analizar_deja_el_caso_archivado(tmp_path):
    """El archivado es la unica red que queda, asi que su cableado se prueba.

    Si fallara en silencio, el sistema se veria igual: analiza, saltea y sigue.
    Nadie se enteraria hasta querer revisar un caso viejo y encontrar la carpeta
    vacia, que es justo cuando ya no se puede recuperar -la rafaga vive en URLs
    con token que vencen en horas-.
    """
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    c = cliente(tmp_path)
    c.post("/analizar", json={"evento_id": "evt-archivado",
                              "urls": [f"{base}_001A.jpg"]})
    casos = list((tmp_path / "casos").glob("*"))
    assert casos, "no se archivo el caso"
    assert (casos[0] / "veredicto.json").exists()


def test_el_archivado_se_puede_apagar(tmp_path):
    """Apagado, el analisis y el registro siguen igual; solo no se escribe el caso."""
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    c = TestClient(crear_app(directorio_datos=tmp_path, api_key="x", archivar=False))
    r = c.post("/analizar", json={"evento_id": "evt-sin-archivo",
                                  "urls": [f"{base}_001A.jpg"]})
    assert r.json()["veredicto"]["decision"]
    assert c.get("/metricas").json()["total"] == 1
    assert not list((tmp_path / "casos").glob("*"))


def test_el_servicio_lee_triage_archivar_del_entorno(tmp_path, monkeypatch):
    """`TRIAGE_ARCHIVAR=0` en `.env` es el interruptor: sin tocar codigo."""
    import importlib
    import sys

    monkeypatch.setenv("TRIAGE_DATOS", str(tmp_path))
    monkeypatch.setenv("TRIAGE_ARCHIVAR", "0")
    sys.modules.pop("triage.__main__", None)
    modulo = importlib.import_module("triage.__main__")

    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    TestClient(modulo.app).post("/analizar", json={"evento_id": "evt-entorno",
                                                   "urls": [f"{base}_001A.jpg"]})
    assert not list((tmp_path / "casos").glob("*"))


def test_recalibrar_no_borra_los_margenes_medidos_de_la_camara(tmp_path):
    """Remarcar las lineas es remarcar LAS LINEAS, no reiniciar la camara.

    `guardar` escribe la entrada entera, y `/calibrar` solo arma `linea`, `salida`,
    `margen_acta` y `margen_video`: todo lo demas volvia a su default. Eso incluye
    `margen_lampara`, que NO es una preferencia sino una medicion — cuanto tarda la
    lampara de esa esquina en cambiar despues de que el contador del overlay
    arranca el rojo. Perderla al mover una linea hace que vuelvan a salir actas con
    el semaforo en amarillo, que es lo que el margen existe para evitar.

    Medido en `florencio_varela/3/FV4/A` el 22/08: a TIR 0.6 la lampara todavia
    esta amarilla y a 0.8 ya esta roja.
    """
    from triage.camaras import ConfigCamara, LineaDetencion, RepositorioCamaras

    repo = RepositorioCamaras(tmp_path / "camaras.json")
    repo.guardar(ConfigCamara(
        clave="rawson/11/A",
        linea=LineaDetencion(0, 800, 2560, 800),
        salida=((0, 650), (2560, 650)),
        margen_lampara=0.7,
        correr_al_margen=False,
        foto1_estricta=True,
    ))

    c = cliente(tmp_path)
    r = c.post(
        "/calibrar",
        json={"clave": "rawson/11/A", "x1": 10, "y1": 900, "x2": 2500, "y2": 910,
              "salida": [[0, 700], [2560, 700]]},
    )
    assert r.status_code == 200

    config = RepositorioCamaras(tmp_path / "camaras.json").obtener("rawson/11/A")
    assert config.linea.y1 == 900, "la linea nueva si tiene que entrar"
    assert config.salida == ((0, 700), (2560, 700)), "y la salida nueva tambien"
    assert config.margen_lampara == 0.7, "el retardo medido de la lampara se conserva"
    assert config.correr_al_margen is False
    assert config.foto1_estricta is True


def test_camara_calibrada_devuelve_sus_lineas_y_el_zoom_del_semaforo(tmp_path):
    """La mesa de revision dibuja la linea y la salida sobre cada foto."""
    c = cliente(tmp_path)
    c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20, "x2": 30, "y2": 40,
                              "salida": [[1, 2], [3, 4]]})
    r = c.get("/camara", params={"url": URL_FRAME}).json()
    assert r["calibrada"] is True
    assert r["linea"] == {"x1": 10, "y1": 20, "x2": 30, "y2": 40}
    assert r["salida"] == [[1, 2], [3, 4]]
    assert r["zoom_semaforo"] is None


def test_marcar_el_semaforo_lo_guarda_sin_tocar_lo_demas(tmp_path):
    """Como recalibrar: remarcar una cosa no reinicia la camara.

    `margen_lampara` es una MEDICION del retardo de la lampara de esa esquina, y
    perderla al marcar el semaforo haria volver las actas en amarillo.
    """
    from dataclasses import replace

    from triage.camaras import RepositorioCamaras

    c = cliente(tmp_path)
    clave = c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20,
                                      "x2": 30, "y2": 40}).json()["clave"]
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    repo.guardar(replace(repo.obtener(clave), margen_lampara=0.7))

    r = c.post("/camara/semaforo", json={"url": URL_FRAME, "x1": 1620, "y1": 95,
                                         "x2": 1540, "y2": 10})
    assert r.status_code == 200

    config = RepositorioCamaras(tmp_path / "camaras.json").obtener(clave)
    assert config.zoom_semaforo == (1540, 10, 1620, 95), "se guarda ordenado"
    assert config.margen_lampara == 0.7
    assert config.linea.x1 == 10
    assert c.get("/camara", params={"url": URL_FRAME}).json()["zoom_semaforo"] == [
        1540, 10, 1620, 95]


def test_marcar_el_semaforo_de_una_camara_sin_calibrar_es_404(tmp_path):
    r = cliente(tmp_path).post("/camara/semaforo", json={"url": URL_FRAME, "x1": 1,
                                                         "y1": 2, "x2": 30, "y2": 40})
    assert r.status_code == 404
    # El 404 tiene que ser por la camara, no porque la ruta no exista.
    assert "calibrada" in r.json()["detail"]


def test_un_rectangulo_de_semaforo_vacio_no_se_guarda(tmp_path):
    c = cliente(tmp_path)
    c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20, "x2": 30, "y2": 40})
    r = c.post("/camara/semaforo", json={"url": URL_FRAME, "x1": 5, "y1": 5,
                                         "x2": 6, "y2": 90})
    assert r.status_code == 422


def test_recalibrar_conserva_el_zoom_del_semaforo(tmp_path):
    c = cliente(tmp_path)
    c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20, "x2": 30, "y2": 40})
    c.post("/camara/semaforo", json={"url": URL_FRAME, "x1": 1540, "y1": 10,
                                     "x2": 1620, "y2": 95})
    c.post("/calibrar", json={"url": URL_FRAME, "x1": 11, "y1": 21, "x2": 31, "y2": 41})
    assert c.get("/camara", params={"url": URL_FRAME}).json()["zoom_semaforo"] == [
        1540, 10, 1620, 95]


def test_la_correccion_se_anota_contra_su_caso(tmp_path):
    from triage.registro import Registro

    c = cliente(tmp_path)
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    fila = c.post("/analizar", json={"evento_id": "evt-1",
                                     "urls": [f"{base}_001A.jpg"]}).json()["fila_id"]
    r = c.post("/correccion", json={"fila_id": fila, "acta": 0, "cambios": [
        {"campo": "foto1", "bot": 18, "final": 17}]})
    assert r.status_code == 200
    assert Registro(tmp_path / "registro.db").correcciones_de(fila) == [
        {"acta": 0, "campo": "foto1", "bot": 18, "final": 17}]


def test_sumar_al_padron_desde_la_mesa(tmp_path):
    """Lo decide una persona mirando la foto: por eso si puede entrar solo."""
    from triage.oficiales import PadronOficiales

    r = cliente(tmp_path).post("/oficiales", json={
        "dominio": "ag 132-mi", "nota": "Policía; anulado desde la revisión"})
    assert r.status_code == 200
    ficha = PadronOficiales(tmp_path / "dominios_oficiales.json").contiene("AG132MI")
    assert ficha["fuente"] == "revision"
    assert "Policía" in ficha["nota"]


def test_un_dominio_vacio_no_entra_al_padron(tmp_path):
    r = cliente(tmp_path).post("/oficiales", json={"dominio": " - ", "nota": "x"})
    assert r.status_code == 422


def test_metricas_traen_la_revision_humana(tmp_path):
    assert "revision_humana" in cliente(tmp_path).get("/metricas").json()
