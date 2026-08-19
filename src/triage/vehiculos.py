"""Detección de vehículos con YOLO11. La asociación entre frames vive en `asociacion`.

Geometría de vista trasera: el vehículo entra cerca de la cámara y se aleja al
cruzar. Por eso el FRENTE del vehículo es el borde SUPERIOR de la caja, no el
inferior. Usar el ancla por defecto de las librerías (centro-inferior) mediría la
cola y correría el veredicto sistemáticamente hacia "hay infracción".
"""

import os
import threading
from functools import cache

import numpy as np

from triage.inferencia import correr

# `Deteccion` y `Traza` viven con la asociacion, que es quien las construye. Se
# reexportan porque el resto del pipeline las importa desde aca.
from triage.asociacion import (  # noqa: F401
    MARGEN_BORDE_PX,
    Deteccion,
    Traza,
    asociar,
)

# COCO: 2=car, 3=motorcycle, 5=bus, 7=truck
CLASES_VEHICULO = (2, 3, 5, 7)
# Umbral de deteccion. Bajo a proposito: las motos se detectan con 0.3-0.5 —el
# conductor tapa la mayor parte y YOLO ve a la PERSONA con mas confianza que a la
# moto— y en la provincia son una parte grande del transito. Con 0.4 se perdian.
#
# Bajarlo es seguro porque el filtro fuerte esta despues: para ser candidato hay
# que cruzar las DOS lineas de la senda. Medido sobre tres rafagas, bajar de 0.40
# a 0.25 sumo trazas (17->19, 14->17, 21->24) y NO sumo ni un infractor falso.
CONFIANZA_MINIMA = 0.30

# Modelo de deteccion. `n` (nano) es el mas chico de la familia y NO alcanza:
# medido sobre un camion cruzando la linea, lo detectaba con 0.39-0.40 de
# confianza justo en los frames del cruce —por debajo de CONFIANZA_MINIMA— y
# ademas lo partia en dos objetos, la cabina como `car` y el conjunto como
# `truck`. El vehiculo entraba a la traza recien cuando ya habia cruzado.
#
#     modelo    camion al cruzar    moto cruzando      velocidad
#     yolo11n      0.39 - 0.40              -            52 ms/frame
#     yolo11s      0.78 - 0.84              -            88 ms/frame
#     yolo11m      0.87 - 0.91        0.34 - 0.60       214 ms/frame
#     yolo11l           -             0.47 - 0.66       271 ms/frame
#     yolo11x           -             0.41 - 0.68       511 ms/frame
#
# `l` es el punto justo: con `m` la moto caia por debajo del umbral en la mitad de
# los frames en que aparece, y `x` no mejora y cuesta el doble. Sobre una rafaga de
# 30 frames son 8 segundos, irrelevante al lado de una revision humana. Perder un
# vehiculo, en cambio, significa atribuirle la infraccion a otro.
MODELO = os.environ.get("TRIAGE_MODELO_YOLO", "yolo11l.pt")

# El mismo grafo, exportado a ONNX, corre en la GPU por DirectML. Medido sobre esta
# maquina (Ryzen 5 3600, GPU AMD): 678.7 ms por frame en CPU contra 29.4 ms en
# DirectML, veintitres veces mas rapido. Sobre una rafaga de 22 frames son 15
# segundos contra menos de uno, y la deteccion era el 70% del analisis.
#
# `torch` esta instalado en su version CPU —la aceleracion de torch es CUDA, o sea
# NVIDIA— asi que por el camino normal no hay GPU posible. ONNX Runtime si tiene
# DirectML, que corre sobre cualquier GPU DirectX 12, y es el mismo runtime que ya
# usa el OCR.
MODELO_ONNX = os.environ.get("TRIAGE_MODELO_YOLO_ONNX", "yolo11l.onnx")


def _hay_directml() -> bool:
    try:
        import onnxruntime

        return "DmlExecutionProvider" in onnxruntime.get_available_providers()
    except ImportError:
        return False


def _con_directml(crear_sesion, ruta_modelo: str):
    """Envuelve `InferenceSession` para que NUESTRO modelo use la GPU.

    Ultralytics elige el proveedor a mano y, sin CUDA ni MPS, deja
    `["CPUExecutionProvider"]` fijo: no mira si hay DirectML ni deja pasarle uno
    (`nn/backends/onnx.py`, seleccion de proveedores). No hay punto de extension,
    asi que se envuelve la creacion de la sesion.

    Se filtra por ARCHIVO y no se fuerza a todo el proceso: el OCR crea sus propias
    sesiones con su propia configuracion, y podria estar creandolas en este mismo
    momento porque la deteccion corre en un hilo aparte. Pisarle el proveedor a
    otro modelo desde aca seria un efecto a distancia imposible de rastrear.
    """
    esperado = os.path.basename(str(ruta_modelo))

    def crear(path, *args, **kwargs):
        if os.path.basename(str(path)) == esperado:
            kwargs["providers"] = ["DmlExecutionProvider", "CPUExecutionProvider"]
        return crear_sesion(path, *args, **kwargs)

    return crear


def _exportar_onnx(destino: str) -> bool:
    """Exporta el .pt a ONNX. Se hace una vez y queda en disco."""
    from ultralytics import YOLO

    origen = MODELO if MODELO.endswith(".pt") else "yolo11l.pt"
    if not os.path.exists(origen):
        return False
    YOLO(origen).export(format="onnx", imgsz=640, simplify=True)
    return os.path.exists(destino)


# Igual que el motor de OCR: un solo modelo para todo el proceso, codigo nativo
# por dentro, y dos `predict` a la vez lo tumban con SIGSEGV. Se serializa la
# inferencia. No cuesta rendimiento real —dos analisis simultaneos se pelearian la
# misma CPU de todos modos— y evita que el servicio se caiga entero.
_en_uso = threading.Lock()


@cache
def _modelo():
    """El detector, en GPU si se puede y en CPU si no.

    Devuelve el modelo ya construido; el resto del codigo no sabe por cual de los
    dos caminos vino, y las cajas son las mismas — se verifico sobre las 20 rafagas
    del dataset que el veredicto no cambia.
    """
    from ultralytics import YOLO

    if not _hay_directml():
        return YOLO(MODELO)

    if not os.path.exists(MODELO_ONNX) and not _exportar_onnx(MODELO_ONNX):
        return YOLO(MODELO)

    import onnxruntime

    original = onnxruntime.InferenceSession
    try:
        onnxruntime.InferenceSession = _con_directml(original, MODELO_ONNX)
        modelo = YOLO(MODELO_ONNX)
        # `YOLO(...)` no crea la sesion: ultralytics arma el backend recien en la
        # primera inferencia. Se fuerza aca, con el parche puesto, para que la
        # ventana coincida con el momento real de creacion.
        modelo.predict(np.zeros((640, 640, 3), np.uint8), verbose=False)
        return modelo
    finally:
        onnxruntime.InferenceSession = original


def detectar_trazas(
    imagenes: dict[int, np.ndarray],
    instantes: dict[int, float] | None = None,
) -> list[Traza]:
    """Sigue a cada vehículo a lo largo de la ráfaga y agrupa sus detecciones.

    El orden importa: la asociación mira frames consecutivos, así que recibir la
    ráfaga desordenada le hace perder la traza. Las claves de `imagenes` son los
    índices de ráfaga de la URL, que son temporales.

    El detector es YOLO11 preentrenado en COCO, que ya trae `car`, `motorcycle`,
    `bus` y `truck`: no hay nada que entrenar y se descarga solo la primera vez.

    Se detecta y se asocia en dos pasos separados, en vez de usar `model.track()`.
    Los trackers de la librería asocian por solape de cajas, premisa que no vale a
    1-5 fps con el vehículo cerca de la cámara — ver `asociacion.py`, que explica
    la medición—. Además `track()` devuelve la caja filtrada por Kalman, que va
    atrás del vehículo real; acá se conservan las cajas crudas, que son las que
    corresponden para decidir en qué frame las ruedas cruzaron la línea.

    Sin estado entre llamadas: cada ráfaga se asocia sola, así que no hay nada que
    reiniciar ni forma de que las trazas de un evento se arrastren al siguiente.

    `instantes` da el segundo de cada frame según el overlay. Conviene pasarlo: los
    frames de una ráfaga no están igualmente espaciados —hay intervalos de 0.2 s y
    de 1.0 s en la misma ráfaga— y sin el dato la extrapolación asume que sí.
    """
    return asociar(detectar_cajas(imagenes), instantes)


def detectar_cajas(
    imagenes: dict[int, np.ndarray],
) -> dict[int, list[tuple[float, ...]]]:
    """Las cajas de vehículos de cada frame, sin asociarlas entre sí.

    Está separado de la asociación porque no depende del overlay: se puede correr
    mientras el OCR todavía está leyendo los TIR. El detector usa la CPU y el OCR
    la GPU por DirectML, así que solaparlos ahorró 7 s de 17 en una ráfaga de 22
    frames, sin cambiar una sola caja.

    Se detecta frame por frame y no en lote: medido, el lote es MÁS lento acá
    (x0.8 con lotes de 4, 8 y 16), porque el modelo corre en CPU y ahí no hay
    paralelismo de lote que ganar.
    """
    return correr(_detectar, imagenes)


def _detectar(imagenes: dict[int, np.ndarray]) -> dict[int, list[tuple[float, ...]]]:
    """El bucle de deteccion. Corre siempre en el hilo de inferencia.

    `_modelo()` queda adentro a proposito: la sesion tiene que CREARSE en el mismo
    hilo donde despues se usa, y construirla afuera seria justo el error que este
    rodeo evita.
    """
    modelo = _modelo()
    cajas_por_frame: dict[int, list[tuple[float, ...]]] = {}
    for indice in sorted(imagenes):
        with _en_uso:
            resultado = modelo.predict(
                imagenes[indice],
                classes=list(CLASES_VEHICULO),
                conf=CONFIANZA_MINIMA,
                verbose=False,
            )[0]
        cajas = resultado.boxes
        cajas_por_frame[indice] = [] if cajas is None else [
            (float(x1), float(y1), float(x2), float(y2), float(confianza))
            for (x1, y1, x2, y2), confianza in zip(
                cajas.xyxy.tolist(), cajas.conf.tolist(), strict=True
            )
        ]
    return cajas_por_frame
