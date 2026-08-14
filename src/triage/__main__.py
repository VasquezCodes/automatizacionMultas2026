"""Uso: uv run python -m triage"""

import os
from pathlib import Path

import uvicorn

from triage.api import crear_app

app = crear_app(
    directorio_datos=Path(os.environ.get("TRIAGE_DATOS", "datos")),
    api_key=os.environ["PLATE_RECOGNIZER_TOKEN"],
)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
