import pytest

from triage.camaras import (
    CamaraNoCalibrada,
    ConfigCamara,
    LineaDetencion,
    RepositorioCamaras,
    clave_camara,
)


def test_clave_sale_de_la_ruta_de_la_url():
    url = "https://s.example.net/media/DATA/rawson/11/202606/W15_025B.jpg?sig=x"
    assert clave_camara(url) == "rawson/11/B"


def test_clave_sin_carril_omite_la_letra():
    url = "https://s.example.net/media/DATA/rawson/11/202606/W15_025.jpg"
    assert clave_camara(url) == "rawson/11"


def test_lado_de_la_linea_cambia_de_signo():
    linea = LineaDetencion(x1=0, y1=100, x2=200, y2=100)
    assert linea.lado((50, 50)) < 0     # arriba
    assert linea.lado((50, 150)) > 0    # abajo


def test_repositorio_devuelve_lo_guardado(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    config = ConfigCamara(
        clave="rawson/11/B",
        linea=LineaDetencion(0, 100, 200, 100),
        tolerancia_px=15,
        margen_acta=3,
        margen_video=5,
    )
    repo.guardar(config)
    assert RepositorioCamaras(tmp_path / "camaras.json").obtener("rawson/11/B") == config


def test_camara_desconocida_levanta_excepcion(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    with pytest.raises(CamaraNoCalibrada):
        repo.obtener("rawson/99/A")
