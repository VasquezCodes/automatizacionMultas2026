"""Uso: uv run python -m triage"""

import os
from pathlib import Path

import uvicorn

from triage.api import crear_app

app = crear_app(
    directorio_datos=Path(os.environ.get("TRIAGE_DATOS", "datos")),
    # Opcional a proposito: el escalon 1 —leer el overlay— no lee patentes, y
    # exigir el token para arrancar dejaria sin servicio a quien solo quiere eso.
    # Sin token, el veredicto completo va a REVISION con el motivo explicito.
    api_key=os.environ.get("PLATE_RECOGNIZER_TOKEN", ""),
)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
