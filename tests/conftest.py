import json
from pathlib import Path

import cv2
import pytest

FIXTURES = Path(__file__).parent.parent / "fixtures"


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "fixtures_reales: requiere las fixtures de la Task 1"
    )


@pytest.fixture
def manifest_rafaga():
    ruta = FIXTURES / "rafaga-01" / "manifest.json"
    if not ruta.exists():
        pytest.skip("faltan las fixtures de la Task 1 (validación de TIR)")
    return json.loads(ruta.read_text(encoding="utf-8"))


@pytest.fixture
def plantillas():
    from triage.overlay.digitos import cargar_plantillas

    directorio = Path(__file__).parent.parent / "plantillas"
    if not directorio.exists() or not any(directorio.glob("*.png")):
        pytest.skip("faltan las plantillas de dígitos (Task 8, step 1)")
    return cargar_plantillas(directorio)


@pytest.fixture
def frames_reales(manifest_rafaga):
    imagenes = []
    for entrada in manifest_rafaga["frames"]:
        ruta = FIXTURES / "rafaga-01" / entrada["archivo"]
        if not ruta.exists():
            pytest.skip(f"falta el frame {entrada['archivo']}")
        imagenes.append(cv2.imread(str(ruta)))
    return imagenes
