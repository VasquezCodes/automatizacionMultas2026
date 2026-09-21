"""Lectura del overlay con OCR de escena (PP-OCRv4 sobre ONNX Runtime).

Reemplaza al lector por correlacion de plantillas de `lector.py`. El cambio no fue
de ajuste sino de diagnostico: el overlay es texto blanco con contorno negro
compuesto sobre la escena, y detras del texto pasan postes, cables y follaje con
tanto contraste como las letras. Eso no es OCR de documento —fondo plano, texto
aislado— sino texto en escena, que es justo para lo que existen estos modelos y
justo lo que un correlador de plantillas maneja mal.

Medido sobre las 113 imagenes de `tests/datos/tir_referencia.json`:

                                  cobertura      correctas    erroneas
    correlacion de plantillas     33 (29%)          28            5
    easyocr, bloque de 4 lineas   50 (44%)          48            2
    rapidocr, sin filtro de x     81 (71%)          77            4
    rapidocr, con filtro de x     81 (71%)          81            0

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
from dataclasses import dataclass

import cv2
import numpy as np

from triage.inferencia import correr


class TIRIlegible(Exception):
    """No se pudo leer el TIR de este frame. El caso va a REVISION."""


class FechaIlegible(Exception):
    """No se pudo leer la linea de fecha. El caso va a REVISION."""


@dataclass(frozen=True)
class Ubicacion:
    """Donde vive el NUMERO del TIR en las imagenes de una camara, en pixeles."""

    y0: int
    y1: int
    x0: int
    x1: int


@dataclass(frozen=True)
class Marca:
    """Un instante del overlay, con decimas."""

    anio: int
    mes: int
    dia: int
    hora: int
    minuto: int
    segundo: float

    def segundos_del_dia(self) -> float:
        return self.hora * 3600 + self.minuto * 60 + self.segundo


# Bloque superior izquierdo: las cuatro lineas (ROJO / AMARILLO / VERDE / TIR).
# En fracciones, medido sobre imagenes de 2560x1440 de dos localidades.
BLOQUE_Y = (10 / 1440, 225 / 1440)
BLOQUE_X = (0 / 2560, 560 / 2560)
CENTRO_TIR_Y = 192.5 / 1440     # centro vertical del cuarto renglon
TOLERANCIA_Y = 24 / 1440        # media distancia entre renglones
INICIO_NUMERO_X = 90 / 2560     # a la izquierda de esto vive la etiqueta `TIR:`

# Ventana del NUMERO del TIR, sin la etiqueta ni el `seg.`. Se lee sin detector,
# ver `leer_tir`.
#
# El borde izquierdo esta medido, no estimado. En una camara pasa un POSTE de la
# escena entre `TIR:` y el numero, y su trazo vertical se lee como un `1`: con la
# ventana arrancando en x=90, `0.0` salia `10.0`. Ese es el peor error posible del
# sistema, porque convierte un cruce en amarillo en una infraccion.
#
# Medido sobre las dos poblaciones a la vez —113 imagenes de referencia y una
# rafaga con el poste—, con el borde derecho fijo en 240:
#
#     x=90    113: lee 108, 106 ok, 2 mal    poste: 3 de 8
#     x=105   113: lee 107, 106 ok, 1 mal    poste: 3 de 8
#     x=112   113: lee 109, 108 ok, 1 mal    poste: 8 de 8   <- este
#     x=118   113: lee 107, 106 ok, 1 mal    poste: 8 de 8
#     x=125   113: lee 104,  98 ok, 6 mal    poste: 6 de 8   (ya corta digitos)
BANDA_TIR_Y = (163 / 1440, 222 / 1440)
VENTANA_TIR_X = (112 / 2560, 240 / 2560)

# Zona donde buscar el renglon del TIR cuando hay que ubicarlo. Generosa a
# proposito: la posicion del bloque NO es la misma en todas las camaras.
BUSQUEDA_Y = (0 / 1440, 520 / 1440)
BUSQUEDA_X = (0 / 2560, 760 / 2560)
MARGEN_CARACTERES = 0.4   # margen lateral al recortar, en anchos de caracter
# Espacio extra a la derecha, en caracteres. El TIR crece durante la rafaga —
# empieza en `0.0` y puede llegar a `88.8`— asi que la ventana tiene que dar lugar
# a mas digitos de los que tenian los frames con los que se ubico.
DIGITOS_DE_MAS = 1.5
ESCALA = 2                      # el modelo pierde el punto decimal a tamano nativo

# Bloque inferior izquierdo: carril, direccion y fecha.
BLOQUE_FECHA_Y = (1240 / 1440, 1410 / 1440)
BLOQUE_FECHA_X = (0 / 2560, 1300 / 2560)
CENTRO_FECHA_Y = 1367 / 1440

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


# El motor es uno solo para todo el proceso y por dentro es codigo nativo. Dos
# inferencias a la vez sobre el mismo objeto tumban el proceso con SIGSEGV, y eso
# es alcanzable de sobra: uvicorn atiende cada request en su propio hilo, y el
# analisis corre la deteccion en un hilo aparte para solaparla con el OCR.
#
# `_candado` protege la CREACION; este protege el USO, que es lo que faltaba.
_en_uso = threading.Lock()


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


def _ocr_bloque(imagen: np.ndarray, bloque_y, bloque_x) -> list[dict]:
    """Corre el OCR una vez sobre un bloque y devuelve TODAS sus cajas.

    Separado del filtrado por renglon a proposito: el bloque superior tiene cuatro
    lineas y correr el modelo una vez por linea costaria cuatro veces lo mismo.
    """
    alto, ancho = imagen.shape[:2]
    y0, y1 = int(alto * bloque_y[0]), int(alto * bloque_y[1])
    x0, x1 = int(ancho * bloque_x[0]), int(ancho * bloque_x[1])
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

    entrada = cv2.cvtColor(ampliado, cv2.COLOR_GRAY2BGR)
    with _en_uso:
        resultado, _ = correr(lambda: motor()(entrada))
    return [
        {
            "x": min(p[0] for p in caja) / ESCALA + x0,
            "x1": max(p[0] for p in caja) / ESCALA + x0,
            "y": sum(p[1] for p in caja) / 4 / ESCALA + y0,
            "texto": texto,
            "conf": float(confianza),
        }
        for caja, texto, confianza in resultado or []
    ]


def _del_renglon(cajas: list[dict], alto: int, centro_y: float) -> list[dict]:
    """Las cajas que caen a la altura de un renglon, de izquierda a derecha."""
    centro, tolerancia = alto * centro_y, alto * TOLERANCIA_Y
    return sorted((c for c in cajas if abs(c["y"] - centro) < tolerancia),
                  key=lambda c: c["x"])


def _renglon(imagen: np.ndarray, bloque_y, bloque_x, centro_y) -> list[dict]:
    """Corre el OCR sobre un bloque y devuelve las cajas de uno de sus renglones."""
    return _del_renglon(_ocr_bloque(imagen, bloque_y, bloque_x),
                        imagen.shape[0], centro_y)


def _cajas_del_renglon(imagen: np.ndarray) -> list[dict]:
    """Cajas del cuarto renglon del bloque superior: el del TIR."""
    return _renglon(imagen, BLOQUE_Y, BLOQUE_X, CENTRO_TIR_Y)


def unir(cajas: list[dict]) -> str:
    """Concatena las cajas de un renglon descartando lo que se pisa.

    El detector devuelve cajas superpuestas que repiten caracteres en el borde:
    `'... 00min 3'` seguido de `'33.6s'` da `333.6`, un valor plausible y
    equivocado. Como la fuente del overlay es monoespaciada, el ancho de la caja
    dividido por su cantidad de caracteres da los pixeles por caracter, y con eso
    el solape en pixeles se traduce a cuantos caracteres sobran al final.

    Medido sobre la linea de fecha de las 113 imagenes: 43 lecturas concatenando
    a lo bruto, 67 descartando el solape.
    """
    partes = []
    for actual, siguiente in zip(cajas, list(cajas[1:]) + [None]):
        texto = actual["texto"]
        if siguiente is not None and texto:
            solape = actual["x1"] - siguiente["x"]
            ancho_caracter = (actual["x1"] - actual["x"]) / len(texto)
            if solape > 0 and ancho_caracter > 0:
                sobran = int(round(solape / ancho_caracter))
                if 0 < sobran < len(texto):
                    texto = texto[:-sobran]
        partes.append(texto)
    return "".join(partes)


def _numero(texto: str) -> float | None:
    m = PATRON.search(texto.translate(CONFUSIONES))
    return float(f"{m.group(1)}.{m.group(2)}") if m else None


def leer_tir(imagen: np.ndarray, ubicacion: Ubicacion | None = None) -> float:
    """Devuelve el TIR del frame, o levanta `TIRIlegible` si no puede leerlo.

    Se saltea el detector de texto y se le da directamente el recorte del número
    al reconocedor (`use_det=False`). RapidOCR son dos modelos: uno que ubica el
    texto y otro que lo lee, y el que fallaba era el primero — devolvía `'TIR: 0'`
    fusionando la etiqueta con el primer dígito y descartaba el resto del renglón,
    así que el reconocedor nunca llegaba a ver el número. Pero nosotros ya sabemos
    dónde está el texto: en una posición fija. El detector no aportaba nada y era
    el 85% del costo.

    Medido sobre las 113 imágenes de referencia, contra el enfoque con detector:

                              cobertura   correctas   erróneas   velocidad
        con detector           81 (72%)      81          0        0.27 s/img
        solo reconocedor      109 (96%)     108          1        0.04 s/img

    Sobre una cámara donde el detector se caía casi del todo, pasó de 2 a 18
    lecturas sobre 25. El recorte conviene ajustado: incluir el `seg.` baja la
    cobertura de 18 a 13, y el renglón entero a 8. Sin detección, todo lo que no
    sea el número es ruido.

    Las 2 lecturas erróneas son el precio de las 25 correctas que se ganan. No se
    quedan sueltas: `serie._constante` las detecta porque rompen la constante del
    evento y las reemplaza por el valor despejado.
    """
    alto, ancho = imagen.shape[:2]
    if ubicacion is None:
        # Sin ubicacion, la ventana por defecto: sirve para las camaras cuyo
        # overlay arranca arriba de todo, que son la mayoria.
        y0, y1 = int(alto * BANDA_TIR_Y[0]), int(alto * BANDA_TIR_Y[1])
        x0, x1 = int(ancho * VENTANA_TIR_X[0]), int(ancho * VENTANA_TIR_X[1])
    else:
        y0, y1, x0, x1 = ubicacion.y0, ubicacion.y1, ubicacion.x0, ubicacion.x1
    recorte = imagen[y0:y1, x0:x1]
    if recorte.size == 0:
        raise TIRIlegible("la ventana del TIR quedó vacía")

    gris = cv2.cvtColor(recorte, cv2.COLOR_BGR2GRAY) if recorte.ndim == 3 else recorte
    ampliado = cv2.resize(gris, None, fx=ESCALA, fy=ESCALA,
                          interpolation=cv2.INTER_CUBIC)
    entrada = cv2.cvtColor(ampliado, cv2.COLOR_GRAY2BGR)
    with _en_uso:
        resultado, _ = correr(
            lambda: motor()(entrada, use_det=False, use_cls=False, use_rec=True)
        )
    texto = "".join(r[0] for r in (resultado or []))

    valor = _numero(texto)
    if valor is None:
        raise TIRIlegible(f"no se reconoció un número con décima en el TIR: {texto!r}")
    return valor


# `2025/08/24 18h 00min 30.6s`. Los separadores (`/`, `h`, `min`, `s`) se leen mal
# a menudo, asi que se toleran algunos caracteres cualesquiera entre campos; lo que
# valida la lectura es el rango de calendario y reloj, no la puntuacion.
FECHA = re.compile(
    r"(\d{4})\s*/\s*(\d{1,2})\s*/\s*(\d{1,2})"      # 2025/08/24
    r"\D{0,3}(\d{1,2})\s*h"                          # 18h
    r"\D{0,4}(\d{1,2})\s*m"                          # 00min
    r"\D{0,4}(\d{1,2})\s*[.,]\s*(\d)"                # 30.6s
)


def leer_fecha(imagen: np.ndarray, ubicacion: Ubicacion | None = None) -> Marca:
    """Devuelve el instante del frame, con decimas, o levanta `FechaIlegible`.

    Es la otra mitad del despeje. Dentro de una rafaga, `timestamp - TIR` vale lo
    mismo en todos los frames, porque ambos miden el mismo reloj desde origenes
    distintos y el rojo arranco una sola vez. Eso permite recuperar el TIR de los
    frames donde no se leyo, y verifica de paso las dos lecturas sin necesidad de
    etiquetas: si la resta deja de dar constante, alguna esta mal.

    Medido sobre las 113 imagenes de referencia: 67 fechas leidas, y en 9 de 10
    eventos la constante resulto unica —hasta 11 frames dando el mismo valor.
    """
    if ubicacion is not None:
        # Con la linea ya ubicada se saltea el detector, que cuesta 400 ms por
        # frame contra 40 del reconocedor solo — el 90% del tiempo de lectura.
        recorte = imagen[ubicacion.y0:ubicacion.y1, ubicacion.x0:ubicacion.x1]
        if recorte.size == 0:
            raise FechaIlegible("la ventana de la fecha quedo vacia")
        gris = (cv2.cvtColor(recorte, cv2.COLOR_BGR2GRAY)
                if recorte.ndim == 3 else recorte)
        ampliado = cv2.resize(gris, None, fx=ESCALA, fy=ESCALA,
                              interpolation=cv2.INTER_CUBIC)
        entrada = cv2.cvtColor(ampliado, cv2.COLOR_GRAY2BGR)
        with _en_uso:
            resultado, _ = correr(
                lambda: motor()(entrada, use_det=False, use_cls=False, use_rec=True)
            )
        texto = "".join(r[0] for r in (resultado or []))
    else:
        cajas = _renglon(imagen, BLOQUE_FECHA_Y, BLOQUE_FECHA_X, CENTRO_FECHA_Y)
        if not cajas:
            raise FechaIlegible("el OCR no encontro texto en el renglon de la fecha")
        texto = unir(cajas)
    m = FECHA.search(texto.split(":", 1)[-1] if ":" in texto else texto)
    if m is None:
        raise FechaIlegible(f"la linea de fecha no tiene el formato esperado: {texto!r}")

    anio, mes, dia, hora, minuto, segundo, decima = (int(g) for g in m.groups())
    if not (2000 <= anio <= 2100 and 1 <= mes <= 12 and 1 <= dia <= 31
            and hora <= 23 and minuto <= 59 and segundo <= 59):
        raise FechaIlegible(f"la lectura cae fuera de rango de calendario: {texto!r}")

    return Marca(anio=anio, mes=mes, dia=dia, hora=hora, minuto=minuto,
                 segundo=segundo + decima / 10)


# Centros verticales de las tres primeras lineas del bloque superior.
# Ventana del bloque de fases. Mas alta que `BLOQUE_Y` porque el bloque NO esta
# a la misma altura en todas las camaras: en `florencio_varela/182/B` arranca
# 100 px mas abajo, con el renglon del rojo en y=135 y el del verde en y=241.
# Con la ventana vieja el verde quedaba afuera y el rojo se tomaba por verde.
BLOQUE_FASES_Y = (10 / 1440, 330 / 1440)

# Como se reconoce cada renglon: por su ETIQUETA, no por su altura. La `O` de
# `ROJO` sale como cero o como Q seguido, y la `J` como U: `ROUO` en 177/B y
# `ROJQ:` en 191/B, que sin esto no tenian rojo en ningun frame.
ETIQUETAS_FASE = {
    "rojo": re.compile(r"R\s*[O0Q]\s*[JU]\s*[O0Q]", re.IGNORECASE),
    "amarillo": re.compile(r"AMAR", re.IGNORECASE),
    "verde": re.compile(r"VERD", re.IGNORECASE),
}

# Que valores puede tener cada fase, en segundos. Un valor fuera de rango no se
# devuelve: devolver basura es peor que no devolver nada, porque el llamador vota
# sobre lo que recibe y una basura consistente gana votaciones. Medido sobre la
# referencia a ojo de 92 camaras (`tests/datos/fases_referencia.json`): rojo entre
# 21 y 110, amarillo 2 o 3, verde entre 10 y 80.
#
# El tope del rojo es 120 y no 180 a proposito. Los dos puntos, o un poste de la
# escena, se leen como un `1` pegado al numero: `ROJO150` por 50, `ROJ0:133`
# por 33. Con 180 esos valores pasaban y eran 6 de las 10 equivocaciones de rojo
# que quedaban sobre 904 frames; un rojo real de mas de 120 s no existe en la
# flota, y si apareciera, no leerlo manda el caso a revision, que es reversible.
# Al verde le pasa lo mismo (`VERDE:115` por 15, `132` por 32) y ninguno pasa de
# 80 s, asi que su tope es 100.
RANGO_FASE = {"rojo": (15, 120), "amarillo": (1, 9), "verde": (5, 100)}

# Confianza minima de una caja SUELTA para tomarle el numero. La caja de la
# etiqueta se acepta con lo que traiga -ya la valido la etiqueta-, pero una caja
# vecina sola puede ser cualquier cosa: `053` con 0.65 por `70` en FV6/B.
CONFIANZA_CAJA_SUELTA = 0.8

# Un entero de hasta tres cifras, no pegado a otra cifra. Se busca sobre el texto
# SIN traducir letras a digitos: en estas lineas la etiqueta es solo letras y el
# valor solo cifras, asi que cualquier traduccion solo puede inventar numeros.
ENTERO = re.compile(r"(?<!\d)(\d{1,3})(?!\d)")


def _entero(texto: str) -> int | None:
    m = ENTERO.search(texto)
    return int(m.group(1)) if m else None


def _fases_de_cajas(cajas: list[dict], alto: int = 1440) -> dict[str, int]:
    """Las duraciones de fase que hay en las cajas de un bloque, por etiqueta.

    Cada renglon se reconoce por su etiqueta (`ROJO`, `AMARILLO`, `VERDE`), y el
    numero se busca PRIMERO en la misma caja de la etiqueta, a continuacion de
    ella, y solo si ahi no hay ninguno en las cajas que siguen a la derecha en
    el mismo renglon, una por una y sin concatenarlas.

    Las dos decisiones vienen de fallas medidas el 20/09. Ubicar por altura fija
    perdia entero el bloque de `182/B`, que esta 100 px mas abajo, y devolvia
    `verde: 0` en sus 72 casos archivados. Concatenar las cajas del renglon antes
    de buscar el numero convertia `ROJO: 68` mas una caja superpuesta `69s` en
    `869`, en 44 de 52 frames de `FV9/A`; y `ROJ0.85-seg`, sin dos puntos, daba
    el 0 de la etiqueta.

    Si hay dos cajas con la misma etiqueta, manda la de mas confianza. Un valor
    fuera del rango de su fase no se devuelve (ver `RANGO_FASE`), y una caja
    vecina solo se consulta si el reconocedor confia en ella
    (`CONFIANZA_CAJA_SUELTA`).

    Medido sobre 904 frames archivados de 92 camaras contra la referencia a ojo,
    el 20/09:

                    lector por altura fija        este
        rojo        lee 762, mal 161              lee 782, mal 0
        amarillo    lee 527, mal  83              lee 702, mal 7
        verde       lee 786, mal 123              lee 820, mal 13

    Y las camaras sin rojo en ningun frame pasan de 7 a 2.
    """
    tolerancia = alto * TOLERANCIA_Y
    fases: dict[str, int] = {}
    for fase, etiqueta in ETIQUETAS_FASE.items():
        rotuladas = [c for c in cajas if etiqueta.search(c["texto"])]
        if not rotuladas:
            continue
        rotulo = max(rotuladas, key=lambda c: c["conf"])
        valor = _entero(rotulo["texto"][etiqueta.search(rotulo["texto"]).end():])
        if valor is None:
            a_la_derecha = sorted(
                (c for c in cajas
                 if c is not rotulo and abs(c["y"] - rotulo["y"]) < tolerancia
                 and c["x"] >= rotulo["x"] and c["conf"] >= CONFIANZA_CAJA_SUELTA),
                key=lambda c: c["x"],
            )
            valor = next((v for v in map(lambda c: _entero(c["texto"]), a_la_derecha)
                          if v is not None), None)
        minimo, maximo = RANGO_FASE[fase]
        if valor is not None and minimo <= valor <= maximo:
            fases[fase] = valor
    return fases


def leer_fases(imagen: np.ndarray) -> dict[str, int]:
    """Duraciones de rojo, amarillo y verde: las constantes de la esquina.

    Devuelve solo las que se pudieron leer, en segundos. No levanta: la ausencia de
    una fase es normal y el llamador decide.

    Sirven para autoconfigurar la camara y, sobre todo, como cota: el TIR no puede
    superar la duracion del rojo, y ningun frame del acta puede caer despues de
    que el rojo termino. Pero NO son confiables frame a frame —medido sobre las
    imagenes de referencia, `88` se lee `68` o `86` en la mitad de los frames de
    una camara—, asi que hay que votarlas sobre la rafaga y exigir acuerdo amplio.
    Ver `veredicto.fases_consensuadas`. La vara para medir cualquier cambio aca es
    `tests/datos/fases_referencia.json`: 92 camaras leidas a ojo.
    """
    return _fases_de_cajas(
        _ocr_bloque(imagen, BLOQUE_FASES_Y, BLOQUE_X), alto=imagen.shape[0]
    )


# El renglon del TIR, para ubicarlo entre los otros tres del bloque.
ETIQUETA_TIR = re.compile(r"T\s*[I1l|]\s*R", re.IGNORECASE)
# El renglon de la fecha, en el bloque inferior.
ETIQUETA_FECHA = re.compile(r"F\s*e\s*c\s*h", re.IGNORECASE)

# El TIR con su decima, hasta tres cifras enteras: hay rojos de 110 s.
TIR_CON_DECIMA = re.compile(r"(?<!\d)(\d{1,3})\s*[.,·]\s*(\d)")


def _tir_con_decima(texto: str) -> float | None:
    m = TIR_CON_DECIMA.search(texto.translate(CONFUSIONES))
    return float(f"{m.group(1)}.{m.group(2)}") if m else None


def _tir_de_cajas(cajas: list[dict], alto: int = 1440) -> float | None:
    """El TIR que hay en las cajas de un bloque, ubicado por su etiqueta `TIR:`.

    Misma idea que `_fases_de_cajas`: el numero se busca primero en la caja de la
    etiqueta, a continuacion de ella, y si ahi no hay uno CON DECIMA, en las cajas
    de la derecha del mismo renglon, una por una y solo si el reconocedor confia
    en ellas. Un numero sin decima no vale: `TIR: 2` seguido de `21.4seg` son dos
    cajas superpuestas, y el `2` suelto es el principio del otro.
    """
    rotuladas = [c for c in cajas if ETIQUETA_TIR.search(c["texto"])]
    if not rotuladas:
        return None
    rotulo = max(rotuladas, key=lambda c: c["conf"])
    valor = _tir_con_decima(rotulo["texto"][ETIQUETA_TIR.search(rotulo["texto"]).end():])
    if valor is not None:
        return valor
    tolerancia = alto * TOLERANCIA_Y
    a_la_derecha = sorted(
        (c for c in cajas
         if c is not rotulo and abs(c["y"] - rotulo["y"]) < tolerancia
         and c["x"] >= rotulo["x"] and c["conf"] >= CONFIANZA_CAJA_SUELTA),
        key=lambda c: c["x"],
    )
    return next(
        (v for v in (_tir_con_decima(c["texto"]) for c in a_la_derecha) if v is not None),
        None,
    )


def leer_tir_ubicado_en_el_frame(imagen: np.ndarray) -> float | None:
    """El TIR leido con la ventana ubicada EN ESTE FRAME, no en la rafaga.

    Segundo testigo. Es el mismo reconocedor que `leer_tir`, pero la ventana sale
    de este frame solo: si la de la rafaga quedo mal puesta, esta no la hereda.
    Medido sobre las 113 de referencia: lee 58 y se equivoca en 1 -`64.5` por
    `4.5`, el primer digito cortado-, asi que se usa para desempatar y no solo.
    """
    try:
        ubicacion = ubicar_tir([imagen])
        return None if ubicacion is None else leer_tir(imagen, ubicacion)
    except TIRIlegible:
        return None


def leer_tir_por_etiqueta(imagen: np.ndarray) -> float | None:
    """El TIR del frame leido por OTRO camino: detector de texto y etiqueta.

    ES EL TESTIGO DEL LECTOR DE PRODUCCION, no su reemplazo. `leer_tir` lee una
    ventana a la derecha de `TIR:`, ubicada una vez por rafaga; si esa ventana cae
    mal, toda la rafaga se lee corrida igual y las guardas no lo ven, porque
    comparan lecturas del mismo lector entre si. Este ubica el renglon en cada
    frame por su etiqueta y lee el renglon entero, con contexto. Es mas lento
    -corre el detector- y lee menos frames, asi que se usa solo para verificar
    los pocos frames que van al acta. Ver `veredicto._tir_del_acta_desmentido`.

    Devuelve `None` cuando no puede leerlo; no levanta.
    """
    return _tir_de_cajas(
        _ocr_bloque(imagen, BLOQUE_FASES_Y, BLOQUE_X), alto=imagen.shape[0]
    )


def ubicar_tir(imagenes: list[np.ndarray]) -> Ubicacion | None:
    """Encuentra donde esta el numero del TIR en las imagenes de esta camara.

    La posicion del overlay NO es la misma en todas las camaras: medido sobre
    imagenes reales, en una el bloque arranca en y=37 y en otra en y=137, cien
    pixeles mas abajo. Una ventana fija lee bien cinco camaras de seis y falla
    ENTERA en la sexta, que es peor que fallar un poco en todas.

    Aca se usa el detector de texto, que es justo lo que sabe hacer bien: ubicar.
    Leer el numero se le deja al reconocedor, que es lo que sabe hacer el. Se
    ubica UNA VEZ por rafaga, con varios frames para no depender de uno solo, asi
    que el costo del detector se reparte entre todos los frames.

    El borde del numero sale de la geometria del propio renglon: la fuente es
    monoespaciada, asi que el ancho de la caja dividido por su cantidad de
    caracteres da los pixeles por caracter, y con eso la posicion del primer y del
    ultimo digito dentro del texto se traduce a pixeles.
    """
    candidatas = []
    for imagen in imagenes:
        alto, ancho = imagen.shape[:2]
        y0, y1 = int(alto * BUSQUEDA_Y[0]), int(alto * BUSQUEDA_Y[1])
        x0, x1 = int(ancho * BUSQUEDA_X[0]), int(ancho * BUSQUEDA_X[1])
        for caja in _ocr_bloque(imagen, (y0 / alto, y1 / alto), (x0 / ancho, x1 / ancho)):
            texto = caja["texto"]
            if not ETIQUETA_TIR.search(texto):
                continue
            digitos = [i for i, c in enumerate(texto) if c.isdigit()]
            if not digitos:
                continue
            ancho_caracter = (caja["x1"] - caja["x"]) / len(texto)
            candidatas.append((
                caja["y"],
                caja["x"] + (digitos[0] - MARGEN_CARACTERES) * ancho_caracter,
                caja["x"] + (digitos[-1] + 1 + MARGEN_CARACTERES + DIGITOS_DE_MAS)
                * ancho_caracter,
                ancho_caracter,
            ))

    if not candidatas:
        return None

    # Mediana de cada borde: un frame con la lectura rara no corre la ventana.
    def mediana(i):
        v = sorted(c[i] for c in candidatas)
        return v[len(v) // 2]

    y, izq, der, ancho_caracter = (mediana(i) for i in range(4))
    # Alto del renglon: algo mas que la altura de los caracteres, para no cortarlos.
    medio = ancho_caracter * 1.1
    return Ubicacion(y0=int(y - medio), y1=int(y + medio),
                     x0=max(0, int(izq)), x1=int(der))


def _ubicar(imagenes, patron, busqueda_y, busqueda_x, digitos_de_mas):
    """Ubica un renglon del overlay buscando su etiqueta con el detector.

    El detector no siempre parte el renglon igual: en el del TIR devuelve etiqueta
    y numero fusionados (`'TIR: 0.0 seg'`), y en el de la fecha los separa
    (`'Fecha:'` por un lado y `'2025/03/26'` por otro). Se contemplan los dos: si
    la caja de la etiqueta trae digitos se usa su geometria de caracteres, y si no
    se toma la extension de las cajas que caen en el mismo renglon a su derecha.
    """
    candidatas = []
    for imagen in imagenes:
        cajas = _ocr_bloque(imagen, busqueda_y, busqueda_x)
        etiquetas = [c for c in cajas if patron.search(c["texto"])]
        for etiqueta in etiquetas:
            w = (etiqueta["x1"] - etiqueta["x"]) / max(len(etiqueta["texto"]), 1)
            digitos = [i for i, c in enumerate(etiqueta["texto"]) if c.isdigit()]
            if digitos:
                izq = etiqueta["x"] + (digitos[0] - MARGEN_CARACTERES) * w
                der = (etiqueta["x"]
                       + (digitos[-1] + 1 + MARGEN_CARACTERES + digitos_de_mas) * w)
            else:
                vecinas = [c for c in cajas
                           if abs(c["y"] - etiqueta["y"]) < w * 1.2
                           and c["x"] >= etiqueta["x1"] - w
                           and any(ch.isdigit() for ch in c["texto"])]
                if not vecinas:
                    continue
                izq = min(c["x"] for c in vecinas) - MARGEN_CARACTERES * w
                der = max(c["x1"] for c in vecinas) + MARGEN_CARACTERES * w
            candidatas.append((etiqueta["y"], izq, der, w))
    if not candidatas:
        return None

    def mediana(i):
        v = sorted(c[i] for c in candidatas)
        return v[len(v) // 2]

    y, izq, der, w = (mediana(i) for i in range(4))
    medio = w * 1.1
    return Ubicacion(y0=int(y - medio), y1=int(y + medio),
                     x0=max(0, int(izq)), x1=int(der))


def ubicar_fecha(imagenes: list[np.ndarray]) -> Ubicacion | None:
    """Donde vive la linea `Fecha:` en las imagenes de esta camara.

    Igual que `ubicar_tir` y por el mismo motivo: la posicion del overlay no es la
    misma en todas las camaras. Sin espacio extra a la derecha porque el largo de
    la linea no cambia dentro de una rafaga.
    """
    return _ubicar(imagenes, ETIQUETA_FECHA, BLOQUE_FECHA_Y, BLOQUE_FECHA_X, 0.0)
