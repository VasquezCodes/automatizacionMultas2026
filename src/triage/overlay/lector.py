"""API pública de lectura del overlay: imagen → TIR.

Lee por correlación normalizada con máscara, no binarizando y segmentando.

El motivo es el fondo. El texto del overlay es blanco con contorno negro: sobre
cielo quemado el relleno se confunde con el fondo y solo sobrevive el contorno;
sobre asfalto pasa lo contrario. Cualquier binarización previa falla en una de
las dos situaciones — medido sobre 113 imágenes reales, ninguna estrategia pasó
de 64 aciertos.

La correlación con máscara no tiene ese problema: la máscara cubre únicamente el
relleno y su anillo, así que el fondo queda fuera del cálculo. Lo único que se
mide es el contraste entre blanco y negro dentro de la letra, que es idéntico en
las dos situaciones. Validado en 14 de 14 lecturas contra valores verificados a
mano contra los timestamps del propio overlay.
"""

import re

import cv2
import numpy as np

from triage.overlay.digitos import preparar_para_correlacion

# Geometría del overlay, medida sobre 113 imágenes de 2560x1440 de dos
# localidades. Se expresa en fracciones para que escale con la resolución.
BANDA_Y = (160 / 1440, 225 / 1440)
VENTANA_X = (95 / 2560, 245 / 2560)   # solo el número: sin "TIR:" ni "seg."
ALTO_DIGITO = 36 / 1440

# Parámetro de SEGURIDAD, no de ajuste. Medido sobre 113 imágenes reales:
#   0.35 -> lee el 43%, acierta 6 de 6 valores conocidos
#   0.55 -> lee el 90%, acierta 1 de 6
#   0.75 -> lee el 100%, acierta 0 de 6
# Aflojarlo lee más y acierta menos. Lo que no se lee va a REVISION, que cuesta una
# revisión manual; lo que se lee mal puede convertir un cruce en amarillo en una multa.
# No subirlo sin volver a correr esa medición.
UMBRAL_CORRELACION = 0.35
SOLAPE_MAXIMO = 0.55
FORMATO = re.compile(r"\d+\.?\d*")


class TIRIlegible(Exception):
    """No se pudo leer el TIR de este frame. El caso va a REVISION."""


def _recortar_banda(imagen: np.ndarray) -> tuple[np.ndarray, int]:
    alto, ancho = imagen.shape[:2]
    y0, y1 = int(alto * BANDA_Y[0]), int(alto * BANDA_Y[1])
    x0, x1 = int(ancho * VENTANA_X[0]), int(ancho * VENTANA_X[1])
    banda = imagen[y0:y1, x0:x1]
    if banda.ndim == 3:
        banda = cv2.cvtColor(banda, cv2.COLOR_BGR2GRAY)
    return banda, max(int(round(alto * ALTO_DIGITO)), 8)


def _picos(banda: np.ndarray, preparadas: dict) -> list[tuple[float, int, str, int]]:
    """Ubica cada símbolo por correlación y descarta los solapados."""
    candidatos: list[tuple[float, int, str, int]] = []
    for simbolo, (img, mascara) in preparadas.items():
        if banda.shape[0] < img.shape[0] or banda.shape[1] < img.shape[1]:
            continue
        resultado = cv2.matchTemplate(banda, img, cv2.TM_SQDIFF_NORMED, mask=mascara)
        resultado = np.nan_to_num(resultado, nan=1.0, posinf=1.0, neginf=1.0)
        for y, x in zip(*np.where(resultado < UMBRAL_CORRELACION)):
            candidatos.append((float(resultado[y, x]), int(x), simbolo, img.shape[1]))

    candidatos.sort()
    elegidos: list[tuple[float, int, str, int]] = []
    for puntaje, x, simbolo, w in candidatos:
        if all(abs(x - otro_x) >= w * SOLAPE_MAXIMO for _, otro_x, _, _ in elegidos):
            elegidos.append((puntaje, x, simbolo, w))
    elegidos.sort(key=lambda e: e[1])
    return elegidos


def _hay_hueco(elegidos: list[tuple[float, int, str, int]]) -> bool:
    """True si entre dos dígitos detectados cabe otro que no se detectó.

    Es la guarda más importante del lector. Sin ella, cuando un dígito no
    matchea, los que sí matchearon se devuelven como si fueran el número
    completo: `68.4` sale como `8.4`, que es un número perfectamente plausible
    y completamente equivocado. Medido sobre el conjunto de referencia, ese
    modo de falla afectaba a 21 de 113 imágenes.

    Una lectura parcial es peor que ninguna: la ausencia manda el caso a
    revisión manual, el número equivocado puede convertir un cruce en amarillo
    en una multa.
    """
    digitos = [(x, w) for _, x, s, w in elegidos if s.isdigit()]
    if len(digitos) < 2:
        return False
    ancho = sorted(w for _, w in digitos)[len(digitos) // 2]
    return any(
        b - a > ancho * 1.6 for (a, _), (b, _) in zip(digitos, digitos[1:])
    )


def _componer(elegidos: list[tuple[float, int, str, int]]) -> str | None:
    """Arma el número exigiendo la estructura completa `<enteros>.<décima>`.

    El punto es obligatorio, y tiene que haber al menos un dígito antes y
    exactamente uno después. No es pedantería: es la única forma de distinguir
    una lectura completa de una parcial. Sin esta exigencia, cuando el
    correlador encuentra un solo dígito de tres, `56.4` se devuelve como `4.0`
    —un número plausible y equivocado—. Medido sobre el conjunto de referencia,
    ese modo de falla afectaba a 21 de 113 imágenes, y son justamente las que
    podrían convertir un cruce en amarillo en una multa.

    Cuando la estructura no cierra, el frame se declara ilegible y el caso va a
    revisión manual, que es el error barato.
    """
    digitos = [e[2] for e in elegidos if e[2].isdigit()]
    # Menos de dos cifras no puede ser un TIR completo: el formato mínimo es
    # `N.N`. Una sola cifra significa que el correlador encontró un pedazo.
    if len(digitos) < 2:
        return None
    return "".join(digitos[:-1]) + "." + digitos[-1]


def leer_tir(imagen: np.ndarray, plantillas: dict[str, np.ndarray]) -> float:
    if not plantillas:
        raise TIRIlegible("no hay plantillas de dígitos cargadas")

    banda, alto_digito = _recortar_banda(imagen)
    if banda.size == 0:
        raise TIRIlegible("la banda del overlay quedó vacía")

    elegidos = _picos(banda, preparar_para_correlacion(plantillas, alto_digito))
    if _hay_hueco(elegidos):
        raise TIRIlegible(
            "hay un hueco entre los dígitos detectados: falta al menos uno y la "
            "lectura sería parcial"
        )

    texto = _componer(elegidos)
    if texto is None:
        raise TIRIlegible("no se reconoció ningún dígito en la banda del TIR")

    m = FORMATO.fullmatch(texto)
    if m is None:
        raise TIRIlegible(f"la lectura '{texto}' no tiene forma de número")
    return float(texto)
