"""Uso: uv run python -m triage"""

import logging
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

# El log del motor, ENCENDIDO.
#
# `logging.getLogger("triage")` se usaba en `api.py` y en `veredicto.py` y nunca se
# configuraba, asi que el root quedaba en WARNING y TODO `log.info` iba a ningun
# lado. Se perdian las dos unicas ventanas a por que un caso salio como salio: el
# veredicto de cada caso con su tiempo, y `_log_seguimiento`, que es lo unico que
# distingue "el detector dejo de ver al vehiculo" de "la asociacion no se lo
# atribuyo a esa traza" —dos causas que piden arreglos opuestos—.
#
# Se descubrio el 20/08 tratando de explicar por que las mismas imagenes fallaban
# cinco veces mas que el dia anterior: no habia con que mirarlo. Las rafagas vienen
# con un token que vence en horas, asi que un caso que no se logueo cuando paso no
# se puede reproducir despues.
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)
# Una linea por request no aporta nada y tapa las del motor, que son las que
# sirven para entender un caso.
logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

app = crear_app(
    directorio_datos=Path(os.environ.get("TRIAGE_DATOS", "datos")),
    # Opcional a proposito: el escalon 1 —leer el overlay— no lee patentes, y
    # exigir el token para arrancar dejaria sin servicio a quien solo quiere eso.
    # Sin token, el veredicto completo va a REVISION con el motivo explicito.
    api_key=os.environ.get("PLATE_RECOGNIZER_TOKEN", ""),
    # `TRIAGE_ARCHIVAR=0` deja de escribir `datos/casos`. Encendido por defecto.
    archivar=os.environ.get("TRIAGE_ARCHIVAR", "1") != "0",
)

# Nombre de la variable que distingue al proceso que SIRVE del que lo cuida.
HIJO = "TRIAGE_SERVIDOR_HIJO"


def _servir() -> None:
    # `log_config=None` para que uvicorn NO toque el logging.
    #
    # Por defecto llama a `dictConfig` al arrancar, y eso desactiva los loggers ya
    # existentes: pisaba el `basicConfig` de arriba y el logger `triage` volvia a
    # quedar mudo. Es exactamente la trampa que hizo que el log estuviera apagado
    # sin que se notara, porque uvicorn SI escribia sus propias lineas y el log
    # parecia estar andando.
    uvicorn.run(app, host="127.0.0.1", port=8000, log_config=None)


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
