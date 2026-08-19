"""Uso: uv run python -m triage"""

import os
from pathlib import Path

import uvicorn
from dotenv import load_dotenv

from triage.api import crear_app

# Los secretos viven en `.env`, que esta en .gitignore. `load_dotenv` lo busca en
# el directorio actual y sus padres, asi que el servicio arranca igual desde la
# raiz del repo o desde otro lado. No pisa lo que ya este en el entorno: una
# variable exportada a mano gana sobre el archivo, que es lo que se quiere en
# produccion.
load_dotenv()

app = crear_app(
    directorio_datos=Path(os.environ.get("TRIAGE_DATOS", "datos")),
    # Opcional a proposito: el escalon 1 —leer el overlay— no lee patentes, y
    # exigir el token para arrancar dejaria sin servicio a quien solo quiere eso.
    # Sin token, el veredicto completo va a REVISION con el motivo explicito.
    api_key=os.environ.get("PLATE_RECOGNIZER_TOKEN", ""),
)

# Nombre de la variable que distingue al proceso que SIRVE del que lo cuida.
HIJO = "TRIAGE_SERVIDOR_HIJO"


def _servir() -> None:
    uvicorn.run(app, host="127.0.0.1", port=8000)


def _supervisar() -> int:
    """Levanta el servidor en un proceso hijo y lo repone si se cae.

    POR QUE HACE FALTA

    El servicio se cayo dos veces con SIGSEGV, que no es un error de Python: es el
    proceso entero muriendo dentro de codigo nativo. Los modelos son sesiones de
    ONNX Runtime sobre DirectML y ahi abajo un fallo no se puede atrapar con
    `try`. No se pudo reproducir fuera del servicio -ocho analisis seguidos por el
    endpoint real, y tres mas con la cadena de patente completa, sin caerse-, asi
    que no hay todavia una causa que arreglar.

    Lo que si se puede es que deje de ser fatal. Sin esto, una caida deja al
    operador sin herramienta hasta que alguien mire la terminal; con esto vuelve
    sola en un segundo y el unico costo es el analisis que estaba en curso, que la
    extension ya sabe manejar: muestra el aviso de servicio caido y el operador
    sigue a mano, que es la regla del proyecto.

    Un `Ctrl+C` no reinicia nada: baja los dos procesos.
    """
    import subprocess
    import sys

    entorno = {**os.environ, HIJO: "1"}
    caidas = 0
    while True:
        proceso = subprocess.run(
            [sys.executable, "-m", "triage"], env=entorno, check=False
        )
        if proceso.returncode in (0, 130):    # salida limpia o Ctrl+C
            return proceso.returncode
        caidas += 1
        print(
            f"\n[supervisor] el servidor murio con codigo {proceso.returncode} "
            f"(caida {caidas}). Reiniciando.\n",
            flush=True,
        )


if __name__ == "__main__":
    if os.environ.get(HIJO):
        _servir()
    else:
        raise SystemExit(_supervisar())
