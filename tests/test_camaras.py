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
