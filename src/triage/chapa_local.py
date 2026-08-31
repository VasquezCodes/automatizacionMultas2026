"""Localización de la chapa con un modelo local, sin API y sin cuota.

POR QUÉ EXISTE

La localización se hacía con un workflow de Roboflow. El 31/08 dejó de contestar
con `402 credit_cap_exceeded` —15,09 créditos usados de un tope de 15— y ese día
154 casos salieron con `SIN_DETECCION`: sin ubicar la chapa no hay patente, y sin
patente no hay acta. Una dependencia con cuota externa en el camino crítico de
cada caso es un punto único de falla, y se cayó.

Además saca del circuito el envío de imágenes con patentes y personas
identificables a un tercero, que es una restricción escrita del proyecto.

QUÉ MODELO Y QUÉ SE MIDIÓ ANTES DE CONECTARLO

`morsetechlab/yolov11-license-plate-detection`, talla `m`, en ONNX. Es YOLOv11
afinado a una sola clase, así que entra por el mismo camino que el detector de
vehículos: ONNX Runtime con el proveedor de DirectML forzado.

Medido contra los recuadros archivados que Roboflow había acertado:

    encuentra chapa                38-39 de 40 frames
    encuentra la MISMA chapa       centros a 5-30 px
    lectura de punta a punta       16 de 20 coinciden con la patente archivada
    velocidad                      20 ms por frame en DirectML, 312 en CPU

La lectura de punta a punta se midió con UN disparo por vehículo contra una
patente que el pipeline saca votando entre varios frames, así que el 16 de 20
subestima al camino local: en producción vota igual.

LA CAJA SE ESCALA, Y NO ES CAPRICHO

Sobre 53 pares donde los dos detectores encontraron la misma chapa, la caja de
Roboflow resultó 2,10x más ancha y 1,94x más alta que la local. No es un error de
ninguno de los dos: es otra convención. Se escala porque aguas abajo hay cosas
calibradas contra la de Roboflow —`_chapas_del_frame` filtra por forma y
`regionDeRecorte` de la extensión mira el ancho cuando supera los ~183 px— y el
objetivo es que este cambio sea invisible para todo lo demás.
"""

import os
import threading

import cv2
import numpy as np

# El modelo vive al lado de los del detector de vehículos. Se puede cambiar por
# entorno para probar otra talla sin tocar código.
MODELO = os.environ.get(
    "TRIAGE_MODELO_CHAPA", os.path.join("modelos", "license-plate-finetune-v1m.onnx")
)

# Umbral de confianza. Más bajo que el de vehículos a propósito: una chapa de más
# la descarta después `_chapas_del_frame` por forma y posición, y una de menos
# deja al vehículo sin patente.
CONFIANZA_MINIMA = 0.25

# Lado de la entrada al modelo. Los ejes del ONNX son dinámicos, pero se fija:
# así la sesión no recompila kernels con cada tamaño y el costo es predecible.
#
# Medido el 31/08 sobre 40 frames con la chapa ya localizada por Roboflow:
#
#      640    32/40    IoU 0.65     39 ms
#      960    38/40    IoU 0.70     68 ms   <- elegido
#     1280    39/40    IoU 0.66    104 ms
#     1600    39/40    IoU 0.66    150 ms
#
# A 640 se pierden seis de cada cuarenta. De 960 para arriba la deteccion se
# aplana y el IoU EMPEORA un poco, asi que pagar 1280 compra un caso de cuarenta
# y cuesta un 50% mas. `ubicar` corre hasta ocho veces por vehiculo: a 960 son
# ~0.5 s de localizacion, contra los ~0.5 s que costaba UNA llamada a Roboflow.
LADO = 960

# Factores medidos el 31/08 sobre 53 pares con la misma chapa localizada por los
# dos detectores. Ver el docstring del módulo.
FACTOR_ANCHO = 2.10
FACTOR_ALTO = 1.94

_sesion = None
_candado = threading.Lock()


def hay_modelo() -> bool:
    """Si el archivo del modelo está en disco. Sin él se cae a Roboflow."""
    return os.path.exists(MODELO)


def _cargar():
    """La sesión de ONNX Runtime, creada una vez y compartida.

    Se pide DirectML explícitamente. Si no está disponible, ONNX Runtime cae solo
    a CPU: son 312 ms por frame en vez de 20, lento pero funcional.
    """
    global _sesion
    if _sesion is None:
        with _candado:
            if _sesion is None:
                import onnxruntime

                _sesion = onnxruntime.InferenceSession(
                    MODELO,
                    providers=["DmlExecutionProvider", "CPUExecutionProvider"],
                )
    return _sesion


def a_convencion_roboflow(v):
    """La caja local llevada al tamaño que devolvía Roboflow, sin mover el centro.

    Aguas abajo hay dos cosas calibradas contra la caja vieja —el filtro de forma
    de `_chapas_del_frame` y el ancho que mira `regionDeRecorte` en la extensión—
    así que se conserva la convención en vez de recalibrarlas.
    """
    from triage.chapa import Ventana

    cx, cy = (v.x1 + v.x2) / 2, (v.y1 + v.y2) / 2
    w = (v.x2 - v.x1) * FACTOR_ANCHO / 2
    h = (v.y2 - v.y1) * FACTOR_ALTO / 2
    return Ventana(x1=cx - w, y1=cy - h, x2=cx + w, y2=cy + h)


def _preparar(recorte):
    """Letterbox a `LADO`x`LADO`, normalizado y en NCHW.

    Devuelve también la escala y el desplazamiento, que hacen falta para llevar
    las cajas de vuelta a las coordenadas del recorte.
    """
    alto, ancho = recorte.shape[:2]
    escala = min(LADO / ancho, LADO / alto)
    nuevo = (max(1, int(round(ancho * escala))), max(1, int(round(alto * escala))))
    redim = cv2.resize(recorte, nuevo, interpolation=cv2.INTER_LINEAR)
    lienzo = np.full((LADO, LADO, 3), 114, dtype=np.uint8)
    dx, dy = (LADO - nuevo[0]) // 2, (LADO - nuevo[1]) // 2
    lienzo[dy:dy + nuevo[1], dx:dx + nuevo[0]] = redim
    x = cv2.cvtColor(lienzo, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
    return np.ascontiguousarray(x.transpose(2, 0, 1)[None]), escala, dx, dy


def _nms(cajas, puntajes, umbral=0.45):
    """Supresión de no-máximos. Devuelve los índices que sobreviven.

    Se escribe acá en vez de traer una dependencia: son pocas cajas por recorte
    -una chapa por vehículo, más algún falso- y el bucle no aparece en el perfil.
    """
    orden = sorted(range(len(cajas)), key=lambda i: puntajes[i], reverse=True)
    quedan = []
    while orden:
        i = orden.pop(0)
        quedan.append(i)
        restantes = []
        for j in orden:
            ax1, ay1, ax2, ay2 = cajas[i]
            bx1, by1, bx2, by2 = cajas[j]
            ix1, iy1 = max(ax1, bx1), max(ay1, by1)
            ix2, iy2 = min(ax2, bx2), min(ay2, by2)
            if ix2 <= ix1 or iy2 <= iy1:
                restantes.append(j)
                continue
            inter = (ix2 - ix1) * (iy2 - iy1)
            union = ((ax2-ax1)*(ay2-ay1)) + ((bx2-bx1)*(by2-by1)) - inter
            if union <= 0 or inter / union <= umbral:
                restantes.append(j)
        orden = restantes
    return quedan


def chapas_en(recorte):
    """Las chapas que el modelo local ve en `recorte`, en coordenadas relativas.

    MISMO CONTRATO QUE LA VERSIÓN DE ROBOFLOW, y la distinción no es cosmética:
    `[]` es "miré y no hay chapa" —aguas abajo habilita cerrar el expediente— y
    `None` es "no llegué a mirar". Confundirlos escribiría en el acta que no se
    veía la patente cuando lo que pasó es que no la miramos.

    Nunca propaga la excepción: que falle la localización no puede tumbar el
    análisis del semáforo.
    """
    if recorte is None or getattr(recorte, "size", 0) == 0:
        return None
    alto, ancho = recorte.shape[:2]
    if alto <= 0 or ancho <= 0:
        return None
    try:
        sesion = _cargar()
        entrada, escala, dx, dy = _preparar(recorte)
        salida = sesion.run(None, {sesion.get_inputs()[0].name: entrada})[0]
    except Exception:
        # Modelo ausente, sesión que no se pudo crear, forma inesperada: no
        # llegamos a mirar. El llamador cae a Roboflow.
        return None

    # YOLOv11 devuelve (1, 4 + clases, N) con la caja en xywh sobre la entrada.
    pred = np.squeeze(salida, 0)
    if pred.ndim != 2:
        return None
    if pred.shape[0] < pred.shape[1]:
        pred = pred.T
    if pred.shape[1] < 5:
        return None

    cajas, puntajes = [], []
    conf = pred[:, 4:].max(axis=1)
    for fila, c in zip(pred[conf >= CONFIANZA_MINIMA], conf[conf >= CONFIANZA_MINIMA]):
        cx, cy, w, h = fila[:4]
        cajas.append((cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2))
        puntajes.append(float(c))
    if not cajas:
        return []          # MIRO y no vio nada. No es lo mismo que None.

    from triage.chapa import Ventana

    salida_rel = []
    for i in _nms(cajas, puntajes):
        x1, y1, x2, y2 = cajas[i]
        v = Ventana(
            x1=((x1 - dx) / escala) / ancho,
            y1=((y1 - dy) / escala) / alto,
            x2=((x2 - dx) / escala) / ancho,
            y2=((y2 - dy) / escala) / alto,
        )
        salida_rel.append((a_convencion_roboflow(v), puntajes[i]))
    return salida_rel
