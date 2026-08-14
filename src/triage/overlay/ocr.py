"""Lectura del overlay con OCR de escena (PP-OCRv4 sobre ONNX Runtime).

Reemplaza al lector por correlacion de plantillas de `lector.py`. El cambio no fue
de ajuste sino de diagnostico: el overlay es texto blanco con contorno negro
compuesto sobre la escena, y detras del texto pasan postes, cables y follaje con
tanto contraste como las letras. Eso no es OCR de documento —fondo plano, texto
aislado— sino texto en escena, que es justo para lo que existen estos modelos y
justo lo que un correlador de plantillas maneja mal.

Medido sobre las 113 imagenes de `tests/datos/tir_referencia.json`:

    correlacion de plantillas     lee 33 (29%)   81 correctas -> 28    5 erroneas
    easyocr, bloque               lee 50 (44%)                  48     2 erroneas
    rapidocr, sin filtro de x     lee 81 (71%)                  77     4 erroneas
    rapidocr, con filtro de x     lee 81 (71%)                  81     0 erroneas

Casi el triple de lecturas utiles que el correlador, ninguna equivocada, y 15 veces
mas rapido (0.26 s por imagen contra 4.0).

Dos decisiones no obvias, ambas medidas:

Se le pasa el BLOQUE de cuatro lineas, no el numero recortado. Un detector de texto
en escena necesita contexto para segmentar bien; con el numero solo, la cobertura
baja a menos de la mitad. Ademas asi se leen de paso `ROJO`, `AMARILLO` y `VERDE`,
que son la configuracion de la esquina.

No se combina con un segundo motor. Sumarle easyocr sube la cobertura a 76% pero
reintroduce 4 lecturas equivocadas. Una lectura ausente cuesta una revision manual;
una equivocada puede convertir un cruce en amarillo en una multa.
"""

import re
import threading

import cv2
import numpy as np

from triage.overlay.lector import TIRIlegible

# Bloque superior izquierdo: las cuatro lineas (ROJO / AMARILLO / VERDE / TIR).
# En fracciones, medido sobre imagenes de 2560x1440 de dos localidades.
BLOQUE_Y = (10 / 1440, 225 / 1440)
BLOQUE_X = (0 / 2560, 560 / 2560)
CENTRO_TIR_Y = 192.5 / 1440     # centro vertical del cuarto renglon
TOLERANCIA_Y = 24 / 1440        # media distancia entre renglones
INICIO_NUMERO_X = 90 / 2560     # a la izquierda de esto vive la etiqueta `TIR:`
ESCALA = 2                      # el modelo pierde el punto decimal a tamano nativo

# Simbolos que el modelo devuelve en lugar de una cifra. Solo se corrigen los que
# NO pueden aparecer en la banda del numero: si donde va un digito aparece una `Q`,
# es un cero mal leido, no una duda entre dos cifras.
CONFUSIONES = str.maketrans({"O": "0", "Q": "0", "@": "0", "D": "0", "o": "0",
                             "I": "1", "l": "1", "|": "1",
                             "S": "5", "G": "6", "B": "8", "Z": "2"})

# El TIR siempre tiene exactamente una decima. Se BUSCA el patron en vez de exigir
# que toda la cadena calce: asi el sufijo `seg.` no contamina el numero cuando su
# `g` se lee como `9`.
PATRON = re.compile(r"(\d{1,2})\s*[.,·]\s*(\d)")

_motor = None
_candado = threading.Lock()


def motor():
    """Devuelve el motor de OCR, construyendolo la primera vez.

    Cuesta unos segundos de arranque y varios cientos de MB, asi que se comparte.
    DirectML corre sobre cualquier GPU DirectX 12; si no hay, ONNX Runtime cae solo
    a CPU y el lector sigue funcionando, mas lento.
    """
    global _motor
    if _motor is None:
        with _candado:
            if _motor is None:
                from rapidocr_onnxruntime import RapidOCR

                _motor = RapidOCR(det_use_dml=True, cls_use_dml=True, rec_use_dml=True)
    return _motor


def _cajas_del_renglon(imagen: np.ndarray) -> list[dict]:
    """Corre el OCR sobre el bloque y devuelve las cajas del renglon del TIR."""
    alto, ancho = imagen.shape[:2]
    y0, y1 = int(alto * BLOQUE_Y[0]), int(alto * BLOQUE_Y[1])
    x0, x1 = int(ancho * BLOQUE_X[0]), int(ancho * BLOQUE_X[1])
    recorte = imagen[y0:y1, x0:x1]
    if recorte.size == 0:
        return []

    # A gris y de vuelta a tres canales. El overlay es acromatico —blanco con
    # contorno negro— y el submuestreo de croma 4:2:0 de los codecs degrada
    # justamente el canal de color, no el de luminancia. Ademas es la tuberia
    # sobre la que se midio 81 de 81 sin errores; en color el resultado cambia.
    gris = cv2.cvtColor(recorte, cv2.COLOR_BGR2GRAY) if recorte.ndim == 3 else recorte
    ampliado = cv2.resize(gris, None, fx=ESCALA, fy=ESCALA,
                          interpolation=cv2.INTER_CUBIC)

    resultado, _ = motor()(cv2.cvtColor(ampliado, cv2.COLOR_GRAY2BGR))
    centro, tolerancia = alto * CENTRO_TIR_Y, alto * TOLERANCIA_Y
    cajas = []
    for caja, texto, confianza in resultado or []:
        y = sum(p[1] for p in caja) / 4 / ESCALA + y0
        if abs(y - centro) < tolerancia:
            cajas.append({"x": min(p[0] for p in caja) / ESCALA + x0,
                          "texto": texto, "conf": float(confianza)})
    return sorted(cajas, key=lambda c: c["x"])


def _numero(texto: str) -> float | None:
    m = PATRON.search(texto.translate(CONFUSIONES))
    return float(f"{m.group(1)}.{m.group(2)}") if m else None


def leer_tir(imagen: np.ndarray) -> float:
    """Devuelve el TIR del frame, o levanta `TIRIlegible` si no puede leerlo.

    El detector entrega la etiqueta y el numero en cajas separadas, y la caja de la
    etiqueta a veces se lleva puesto el primer digito. Concatenarlas sin mirar la
    posicion lo duplica: `3.0` sale `33.0`, un valor plausible y equivocado. Por eso
    primero se leen solo las cajas que empiezan donde vive el numero. Ese filtro
    elimino los 4 unicos errores que quedaban en el conjunto de referencia.

    Cuando ninguna caja cae en esa ventana —porque el detector fusiono etiqueta y
    numero en una sola— se recorta por los dos puntos de `TIR:`, que es menos
    preciso pero recupera 39 lecturas que si no se perderian.
    """
    cajas = _cajas_del_renglon(imagen)
    if not cajas:
        raise TIRIlegible("el OCR no encontro texto en el renglon del TIR")

    valor = _numero("".join(c["texto"] for c in cajas
                           if c["x"] >= imagen.shape[1] * INICIO_NUMERO_X))
    if valor is None:
        entero = "".join(c["texto"] for c in cajas)
        # Se corta en el PRIMER separador, no en el ultimo: el modelo suele cerrar
        # la linea con otro `:` (`'TIt:57.6sec:'`), y cortar por el ultimo dejaria
        # la cadena vacia.
        valor = _numero(entero.split(":", 1)[-1] if ":" in entero else entero)
    if valor is None:
        raise TIRIlegible(
            f"no se reconocio un numero con decima en el renglon del TIR: "
            f"{[c['texto'] for c in cajas]}"
        )
    return valor
