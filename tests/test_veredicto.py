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
