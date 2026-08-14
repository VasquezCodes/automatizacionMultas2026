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
def frames_reales(manifest_rafaga):
    imagenes = []
    for entrada in manifest_rafaga["frames"]:
        ruta = FIXTURES / "rafaga-01" / entrada["archivo"]
        if not ruta.exists():
            pytest.skip(f"falta el frame {entrada['archivo']}")
        imagenes.append(cv2.imread(str(ruta)))
    return imagenes
