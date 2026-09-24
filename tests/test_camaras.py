import json

import pytest

from triage.camaras import (
    CamaraNoCalibrada,
    ConfigCamara,
    LineaDetencion,
    RepositorioCamaras,
    clave_camara,
)


# URLs reales del portal. La carpeta del archivo es el evento; su padre es la
# camara. `FV5` y `182` son dos camaras distintas de la misma localidad.
BLOB = "https://gvialblob.blob.core.windows.net/gvialblobcontainer"
CAM_FV5 = f"{BLOB}/FOTOS/florencio_varela/3/FV5/FV520250326132601_T000"
CAM_182 = f"{BLOB}/FOTOS/florencio_varela/3/182/18220260814145251_T000"


def test_clave_sale_de_la_ruta_de_la_url():
    url = f"{CAM_182}/18220260814145251_T000_00B.jpg?sig=x"
    assert clave_camara(url) == "FOTOS/florencio_varela/3/182/B"


def test_camaras_distintas_no_comparten_clave():
    """Es el error caro: juntarlas aplicaria la linea de una esquina a la otra.

    Antes la clave salia de un patron `/DATA/loc/num/` que ninguna URL real tiene,
    asi que caia al respaldo —el host— y las 15 rafagas del dataset colapsaban en
    dos claves, que eran solo la letra del carril. Calibrar una esquina habria
    calibrado todas, sin ninguna senal de alarma.
    """
    a = clave_camara(f"{CAM_FV5}/FV520250326132601_T000_00B.jpg?sig=x")
    b = clave_camara(f"{CAM_182}/18220260814145251_T000_00B.jpg?sig=x")
    assert a != b


def test_los_dos_carriles_son_camaras_distintas():
    """Cada carril mira una calzada distinta y necesita su propia linea."""
    base = f"{CAM_182}/18220260814145251_T000_07"
    assert clave_camara(f"{base}A.jpg") != clave_camara(f"{base}B.jpg")


def test_clave_sin_carril_omite_la_letra():
    url = f"{CAM_182}/18220260814145251_T000_00.jpg"
    assert clave_camara(url) == "FOTOS/florencio_varela/3/182"


def test_lado_de_la_linea_cambia_de_signo():
    linea = LineaDetencion(x1=0, y1=100, x2=200, y2=100)
    assert linea.lado((50, 50)) < 0     # arriba
    assert linea.lado((50, 150)) > 0    # abajo


def test_repositorio_devuelve_lo_guardado(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    config = ConfigCamara(
        clave="rawson/11/B",
        linea=LineaDetencion(0, 100, 200, 100),
        margen_acta=3,
        margen_video=5,
    )
    repo.guardar(config)
    assert RepositorioCamaras(tmp_path / "camaras.json").obtener("rawson/11/B") == config


def test_la_salida_es_una_polilinea_de_tramos_encadenados():
    """N puntos dan N-1 tramos, y cada uno arranca donde termino el anterior.

    Encadenados y no sueltos para que no quede una cuña entre dos tramos por
    donde un vehiculo salga de la bocacalle sin cruzar ninguno.
    """
    config = ConfigCamara(
        clave="fv/1F1/A",
        linea=LineaDetencion(0, 800, 2560, 800),
        salida=((547, 468), (1314, 460), (1500, 900)),
    )
    assert config.tramos_salida == [
        LineaDetencion(547, 468, 1314, 460),
        LineaDetencion(1314, 460, 1500, 900),
    ]


def test_una_camara_sin_salida_marcada_no_tiene_tramos():
    config = ConfigCamara(clave="fv/1F1/A", linea=LineaDetencion(0, 800, 2560, 800))
    assert config.tramos_salida == []


def test_repositorio_devuelve_la_polilinea_guardada(tmp_path):
    ruta = tmp_path / "camaras.json"
    config = ConfigCamara(
        clave="fv/1F1/A",
        linea=LineaDetencion(0, 800, 2560, 800),
        salida=((547, 468), (1314, 460), (1500, 900)),
        margen_acta=2,
        margen_video=5,
    )
    RepositorioCamaras(ruta).guardar(config)
    assert RepositorioCamaras(ruta).obtener("fv/1F1/A") == config


def test_una_calibracion_vieja_de_una_sola_hasta_se_sigue_leyendo(tmp_path):
    """Las camaras ya calibradas no se pierden: su `linea_hasta` es una polilinea
    de dos puntos, o sea un tramo, que es exactamente lo que valia antes."""
    ruta = tmp_path / "camaras.json"
    ruta.write_text(json.dumps({
        "fv/182/B": {
            "linea": {"x1": 345, "y1": 828, "x2": 1852, "y2": 736},
            "linea_hasta": {"x1": 329, "y1": 394, "x2": 739, "y2": 406},
            "margen_acta": 2,
            "margen_video": 5,
        }
    }), encoding="utf-8")
    config = RepositorioCamaras(ruta).obtener("fv/182/B")
    assert config.salida == ((329, 394), (739, 406))
    assert config.tramos_salida == [LineaDetencion(329, 394, 739, 406)]


def test_camara_desconocida_levanta_excepcion(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    with pytest.raises(CamaraNoCalibrada):
        repo.obtener("rawson/99/A")


def test_una_camara_sin_margen_escrito_usa_el_de_por_defecto(tmp_path):
    """`margen_lampara` esta en 0: apagado por decision del operador.

    Existia para cubrir el retardo de la lampara -hay frames con el TIR ya en rojo
    y el gabinete todavia en amarillo- pero como instrumento es romo: corta por TIR
    y se lleva puestas las actas buenas con TIR bajo. Medido sobre 149 actas, en
    0.6 rechazaba 33 y el invariante de rojo por si solo rechaza 11.
    """
    import json

    from triage.camaras import MARGEN_LAMPARA_SIN_ROI, RepositorioCamaras

    ruta = tmp_path / "camaras.json"
    ruta.write_text(json.dumps({
        "cam/x": {"linea": {"x1": 0, "y1": 1, "x2": 2, "y2": 3}, "salida": [],
                  "margen_acta": 0, "margen_video": 5},
    }), encoding="utf-8")
    config = RepositorioCamaras(ruta).obtener("cam/x")
    assert config.margen_lampara == MARGEN_LAMPARA_SIN_ROI
    assert MARGEN_LAMPARA_SIN_ROI == 0.2, (
        "cuatro camaras miradas a ojo, de dos municipios, dan las cuatro 0.2"
    )
    # Y prendido: con el margen global en 0.2, dejarlo apagado haria que las 61
    # camaras sin medir empiecen a RECHAZAR en masa. Correr `foto1` es la opcion
    # barata; rechazar manda a revision una infraccion que puede ser buena.
    assert config.correr_al_margen is True


def test_un_margen_escrito_a_mano_manda(tmp_path):
    """Se puede subir por camara si alguna lo necesita."""
    import json

    from triage.camaras import RepositorioCamaras

    ruta = tmp_path / "camaras.json"
    ruta.write_text(json.dumps({
        "cam/x": {"linea": {"x1": 0, "y1": 1, "x2": 2, "y2": 3}, "salida": [],
                  "margen_acta": 0, "margen_video": 5, "margen_lampara": 0.5},
    }), encoding="utf-8")
    assert RepositorioCamaras(ruta).obtener("cam/x").margen_lampara == 0.5


def test_las_claves_viejas_de_foto1_en_el_json_se_ignoran(tmp_path):
    """`margen_foto1` y `tope_foto1` dejaron de existir el 20/09.

    `foto1` es ahora el frame previo al cruce, sin margen ni tope. Un JSON que
    todavia los traiga tiene que cargar igual, y la config no los expone: si
    siguieran ahi, alguien los tocaria creyendo que hacen algo.
    """
    ruta = tmp_path / "camaras.json"
    ruta.write_text(json.dumps({
        "x/1/A": {
            "linea": {"x1": 0, "y1": 800, "x2": 2560, "y2": 800},
            "salida": [[0, 650], [2560, 650]],
            "margen_acta": 0, "margen_video": 5,
            "margen_foto1": 5, "tope_foto1": 15, "foto1_estricta": True,
        }
    }), encoding="utf-8")
    config = RepositorioCamaras(ruta).obtener("x/1/A")
    assert config.foto1_estricta is True
    assert not hasattr(config, "margen_foto1")
    assert not hasattr(config, "tope_foto1")


def test_distancia_al_tramo_usa_el_extremo_fuera_del_segmento():
    l = LineaDetencion(x1=0, y1=650, x2=1000, y2=650)
    assert l.distancia_al_tramo((500, 690)) == 40, "frente al tramo: la perpendicular"
    assert l.distancia_al_tramo((1300, 1050)) == 500, "pasado el extremo: hasta (1000, 650)"


def test_el_zoom_del_semaforo_se_guarda_y_se_lee(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    repo.guardar(ConfigCamara(clave="rawson/11/B", linea=LineaDetencion(0, 100, 200, 100),
                              zoom_semaforo=(1540, 10, 1620, 95)))
    config = RepositorioCamaras(tmp_path / "camaras.json").obtener("rawson/11/B")
    assert config.zoom_semaforo == (1540, 10, 1620, 95)


def test_una_camara_sin_semaforo_marcado_no_tiene_zoom(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    repo.guardar(ConfigCamara(clave="rawson/11/B", linea=LineaDetencion(0, 100, 200, 100)))
    assert repo.obtener("rawson/11/B").zoom_semaforo is None
