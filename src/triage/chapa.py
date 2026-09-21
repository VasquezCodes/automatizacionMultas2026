"""Ubicar la chapa patente del vehículo infractor y recortarla.

POR QUÉ HAY QUE UBICARLA ANTES DE LEERLA

Medido sobre los 27 infractores del dataset del 14/08, mandando el recorte del
VEHÍCULO a leer: el lector local acertó en 19, PlateRecognizer en 14, y
coincidieron entre sí en 5. Peor que la cobertura fue el modo de falla: en una
ráfaga PlateRecognizer devolvió `KGY604` con 0.99 de confianza mientras el otro
lector decía `GOS421`. No estaba leyendo mal una patente: estaba leyendo la de
otro auto. La caja de un vehículo contiene pedazos de sus vecinos.

Recortando la chapa antes, ese error no puede ocurrir por construcción.

CÓMO SE UBICA

Un detector de patentes —hoy el workflow de Roboflow— sobre el FRAME COMPLETO, y
después se reparten las chapas entre los vehículos por contención.

Es al revés de recortar el vehículo y buscar adentro, y es mejor por dos razones:
la chapa se asigna según a qué caja pertenece, no según dónde cae dentro de un
recorte —lo segundo obligaba a una banda horizontal que descartaba chapas
legítimas—, y una sola llamada devuelve las chapas de todos los vehículos.

Las cajas de vehículos se superponen, así que una chapa cae dentro de varias. La
desempata la altura: en el frame 13 de la ráfaga 000019, la chapa de la ambulancia
estaba al 89% de la altura de su caja y al 5% de la del auto de adelante. Una
chapa no está en el techo.

Hay que excluir el overlay, que para un detector de patentes ES una patente. No es
una hipótesis: en el panel de PlateRecognizer se vieron las imágenes que le
estábamos mandando, y decían `Varela` y `lorencio Varel`.

UNA SOLA UBICACIÓN SIRVE PARA TODA LA RÁFAGA

La chapa está en un lugar aproximadamente fijo respecto del vehículo, así que la
ventana relativa que sale de un acierto se recorta igual en los demás frames. Por
eso alcanza con localizar en unos pocos y no hay que pagar una llamada por frame.
"""

import base64
import os
from dataclasses import dataclass

import cv2
import httpx

from triage import chapa_local

from triage.patente_local import (
    ALTO_MAXIMO_REL,
    ALTO_MINIMO_REL,
    forma_de_chapa,
    Ventana,
    ventana_propagada,
)

# La búsqueda arranca por la caja más grande —más píxeles sobre la chapa— pero NO
# se rinde ahí. Los frames más cercanos son a menudo los peores: el vehículo está
# tan encima que la cámara le mira el techo y la chapa no se ve.
#
# Medido en la ráfaga 000001: en los tres frames de caja más grande el detector no
# encuentra ninguna chapa dentro del vehículo, y aparece recién en el cuarto, el
# quinto y el sexto, con 0.69, 0.55 y 0.58. Probar solo tres perdía el caso entero.
#
# Se corta al juntar dos observaciones, que es lo que la propagación necesita para
# promediar una ventana, o al agotar el tope.
OBSERVACIONES_SUFICIENTES = 2
FRAMES_A_PROBAR = 8

CLASE = "License_Plate"

# Zonas del cuadro donde vive el overlay quemado en el pixel, en fracciones de la
# imagen. Salen de las mismas constantes con que `overlay/ocr.py` lo lee: el
# bloque de fases arriba a la izquierda y el de direccion y fecha abajo.
#
# Hay que excluirlas porque para un detector de patentes ese texto ES una patente:
# letras claras con contorno oscuro en un rectangulo alargado. Cuando la caja del
# vehiculo llega al borde del cuadro se come el overlay y el detector lo devuelve
# con buena confianza. Se vio en el panel de PlateRecognizer: las imagenes que le
# estabamos mandando decian `Varela` y `lorencio Varel`.
#
# Son rectangulos y no franjas de altura completa a proposito: el bloque de fecha
# llega hasta la mitad del ancho, y un vehiculo cercano abajo a la derecha tiene la
# chapa a esa misma altura. Excluir la franja entera lo perderia.
ZONAS_OVERLAY = (
    ((0.0, 0.219), (0.0, 0.160)),      # fases y TIR, arriba a la izquierda
    ((0.0, 0.508), (0.855, 1.0)),      # carril, direccion y fecha, abajo
)


def en_overlay(cx: float, cy: float, ancho: int, alto: int) -> bool:
    """Si un punto del frame cae sobre el texto quemado del overlay."""
    if ancho <= 0 or alto <= 0:
        return False
    x, y = cx / ancho, cy / alto
    return any(
        x0 <= x <= x1 and y0 <= y <= y1
        for (x0, x1), (y0, y1) in ZONAS_OVERLAY
    )


@dataclass(frozen=True)
class Ubicacion:
    """Donde esta la chapa y en que frames el detector la vio.

    Los frames importan tanto como la ventana: son donde conviene LEER, porque son
    los unicos donde se comprobo que la chapa se ve.
    """

    ventana: "Ventana"
    frames: list


@dataclass(frozen=True)
class Busqueda:
    """Lo que salió de buscar la chapa: dónde está, y si llegamos a mirar.

    Las dos cosas viajan juntas porque `ubicacion=None` sola es ambigua, y la
    ambigüedad se paga cerrando expedientes: "el detector miró todos los frames y
    no hay chapa" habilita anular con el motivo "sin dominio u obstruido", y "no
    llegamos a preguntarle" no puede habilitar nada.
    """

    ubicacion: Ubicacion | None
    miramos: bool
    # En cuantos frames el detector vio DOS chapas a la altura de chapa dentro de
    # la caja del vehiculo. Es la firma de un vehiculo remolcado o transportado:
    # la de la grua abajo y la del remolcado arriba. El remolcado no se multa.
    con_dos_chapas: int = 0
    # De esos, en cuantos la chapa elegida ademas cayo ALTA en la caja: por encima
    # de ALTURA_DE_CHAPA_REMOLCADA. Dos chapas y la mejor arriba es una grua con
    # el auto encima; una sola pista de las dos no alcanza.
    con_dos_chapas_y_alta: int = 0


@dataclass(frozen=True)
class Detector:
    """Config del detector de chapas. Sin `api_key` no se puede localizar."""

    api_key: str
    workspace: str
    workflow: str

    @property
    def url(self) -> str:
        return (f"https://serverless.roboflow.com/infer/workflows/"
                f"{self.workspace}/{self.workflow}")

    def __bool__(self) -> bool:
        return bool(self.api_key and self.workspace and self.workflow)


def detector_del_entorno() -> Detector:
    return Detector(
        api_key=os.environ.get("ROBOFLOW_API_KEY", ""),
        workspace=os.environ.get("ROBOFLOW_WORKSPACE", ""),
        workflow=os.environ.get("ROBOFLOW_WORKFLOW", ""),
    )


def _chapas_en(recorte, detector: Detector, client: httpx.Client):
    """Las chapas que el detector ve en `recorte`, en coordenadas relativas.

    Devuelve `[]` cuando el detector CONTESTÓ y no vio ninguna chapa, y `None`
    cuando no llegamos a preguntarle: error de red, 401, 429, 5xx o una respuesta
    con una forma que no entendemos.

    LA DISTINCIÓN NO ES COSMÉTICA. Aguas abajo, "el detector miró y no hay chapa"
    es `Causa.SIN_CHAPA`, que habilita cerrar el expediente con el motivo "sin
    dominio u obstruido". Devolver `[]` ante un token vencido escribía en el acta
    que no se veía la patente cuando lo que pasó es que no llegamos a mirarla — y
    como esa falla es global, le pasaría a todos los casos de la cola, uno tras
    otro.

    Lo que no cambia: nunca propaga la excepción. Que falle la localización no
    puede tumbar el análisis del semáforo, igual que con la lectura de patente.
    """
    # EL MODELO LOCAL PRIMERO. Roboflow queda de respaldo: es una dependencia con
    # cuota que el 31/08 se agoto -`402 credit_cap_exceeded`- y ese dia 154 casos
    # salieron sin poder localizar la chapa. El local no tiene cuota, corre en la
    # GPU y no manda las imagenes a un tercero.
    #
    # Solo se cae al respaldo cuando el local devuelve None, o sea cuando NO LLEGO
    # A MIRAR. Una lista vacia es una respuesta: miro y no hay chapa.
    locales = chapa_local.chapas_en(recorte)
    if locales is not None:
        return locales

    ok, buf = cv2.imencode(".jpg", recorte)
    if not ok:
        # No se pudo armar la request: tampoco llegamos a preguntar.
        return None
    cuerpo = {
        "api_key": detector.api_key,
        "inputs": {
            "image": {"type": "base64",
                      "value": base64.b64encode(buf.tobytes()).decode()},
            "classes": CLASE,
        },
        "use_cache": True,
    }
    try:
        r = client.post(detector.url, json=cuerpo, timeout=60.0)
        if r.status_code != 200:
            return None
        predicciones = r.json()["outputs"][0]["predictions"]["predictions"]
    except (httpx.HTTPError, ValueError, KeyError, IndexError):
        return None

    alto, ancho = recorte.shape[:2]
    if alto <= 0 or ancho <= 0:
        return None
    return [
        (Ventana(x1=(p["x"] - p["width"] / 2) / ancho,
                 y1=(p["y"] - p["height"] / 2) / alto,
                 x2=(p["x"] + p["width"] / 2) / ancho,
                 y2=(p["y"] + p["height"] / 2) / alto),
         float(p.get("confidence", 0.0)))
        for p in predicciones
    ]


def chapa_del_vehiculo(caja, chapas) -> Ventana | None:
    """La chapa que pertenece al vehículo de `caja`, entre todas las del frame.

    `caja` es `(x1, y1, x2, y2)` del vehículo y `chapas` son `(centro, ventana,
    confianza)` en píxeles del frame entero.

    Una chapa es de este vehículo si cae dentro de su caja Y a la altura donde va
    una chapa. La segunda condición es la que decide, porque las cajas se
    superponen: en el frame 13 de la ráfaga 000019, la chapa de la ambulancia caía
    dentro de su propia caja Y dentro de la del auto de adelante. Relativa a la
    ambulancia estaba al 89% de la altura; relativa al otro, al 5%. Una chapa no
    está en el techo.

    Esto reemplaza a filtrar por posición dentro del recorte del vehículo, que
    exigía una banda horizontal y descartaba chapas legítimas: en la ráfaga 000004
    el detector encontró una con 0.90 de confianza al 14% del ancho y el umbral
    —puesto en 0.20 a partir de un solo caso— la tiraba.
    """
    propias = chapas_propias(caja, chapas)
    if not propias:
        return None
    return max(propias, key=lambda t: t[0])[1]


# A que altura relativa de la caja (0 techo, 1 piso) una chapa es sospechosamente
# alta. Medido el 17/09 sobre 346 actas archivadas: la chapa cae entre 0.50 y
# 0.93, mediana 0.78, y los dos casos de 0.50 eran un camion y un sedan normales.
# La de un auto sobre una grua de plataforma cae cerca de 0.55. Sola, esta senal
# mandaria a revision 8 de 346 actas normales (2.3%); combinada con "hay dos
# chapas en la caja" no describe a ningun vehiculo normal.
ALTURA_DE_CHAPA_REMOLCADA = 0.60


def chapas_propias(caja, chapas) -> list:
    """Chapas que caen en `caja` a la altura de una chapa: `(confianza, ventana, altura_rel)`.

    Lo normal es una. Dos son un vehículo arriba de otro: una grúa de plataforma
    con un auto encima, o un camión mosquito. Pasó el 10/09 en
    `florencio_varela/159`: una camioneta remolcada cruzó en rojo sobre una grúa y
    el acta salió contra la chapa de la camioneta, que no manejaba nadie.
    """
    x1, y1, x2, y2 = caja
    alto = y2 - y1
    if alto <= 0:
        return []
    return [
        (confianza, ventana, (cy - y1) / alto)
        for (cx, cy), ventana, confianza in chapas
        if x1 <= cx <= x2 and y1 <= cy <= y2
        and ALTO_MINIMO_REL <= (cy - y1) / alto <= ALTO_MAXIMO_REL
    ]


def _chapas_del_frame(imagen, detector: Detector, client: httpx.Client):
    """Todas las chapas del frame, en píxeles, sin lo que no puede ser una chapa.

    Devuelve `None` —y no una lista vacía— si no llegamos a preguntarle al
    detector. Ver `_chapas_en`.

    Se descarta por dos motivos, y hacen falta los dos:

    - POSICIÓN: cae sobre el texto quemado del overlay. Cubre las zonas medidas.
    - FORMA: no tiene la proporción de una chapa. Es lo que atrapa las líneas de
      overlay de las cámaras cuya dirección es larga y se sale de la zona medida —
      se vio en el panel de PlateRecognizer un recorte que decía `io_Varela`, el
      final de `Florencio Varela`, enviado como si fuera una patente. Una línea de
      texto es mucho más larga y fina que una chapa, así que la proporción la
      separa sin tener que ensanchar la zona y arriesgar una chapa legítima que
      caiga baja y al centro.
    """
    vistas = _chapas_en(imagen, detector, client)
    if vistas is None:
        # No llegamos a preguntar. Filtrar por forma y posición lo que no existe
        # daría una lista vacía indistinguible de "el detector no vio nada".
        return None
    alto, ancho = imagen.shape[:2]
    salida = []
    for ventana, confianza in vistas:
        ancho_caja = (ventana.x2 - ventana.x1) * ancho
        alto_caja = (ventana.y2 - ventana.y1) * alto
        if not forma_de_chapa(ancho_caja, alto_caja):
            continue
        cx = (ventana.x1 + ventana.x2) / 2 * ancho
        cy = (ventana.y1 + ventana.y2) / 2 * alto
        if en_overlay(cx=cx, cy=cy, ancho=ancho, alto=alto):
            continue
        salida.append(((cx, cy), ventana, confianza))
    return salida


def buscar(imagenes, traza, detector: Detector, client: httpx.Client) -> "Busqueda":
    """Dónde está la chapa del vehículo, y si el detector llegó a contestar.

    Se le pide al detector el frame COMPLETO y se reparten las chapas entre los
    vehículos. Es al revés de recortar el vehículo y buscar adentro, y es mejor por
    dos razones: la chapa se asigna por a qué caja pertenece en vez de por dónde
    cae dentro de un recorte, y una sola llamada devuelve las chapas de todos los
    vehículos del frame.

    Se prueban los frames de caja más grande que NO tocan el borde: ahí el
    vehículo está cortado por el cuadro y la chapa muchas veces quedó afuera.

    `miramos` sale en `False` en cuanto UNA llamada no llegó a salir, aunque las
    otras hayan contestado: la que falló pudo ser justo el frame donde la chapa se
    veía, así que no consta que no se vea. Es la misma guarda conservadora con la
    que `SIN_CUOTA` le gana a `SIN_LECTURA` del otro lado de la cadena.
    """
    # El modelo LOCAL alcanza solo. La guarda miraba unicamente las credenciales de
    # Roboflow, asi que sacarlas -que es lo que uno hace cuando el servicio se
    # muere- apagaba tambien el local, que es justo el que no depende de nadie.
    if not detector and not chapa_local.hay_modelo():
        return Busqueda(ubicacion=None, miramos=False)
    alto_img, ancho_img = next(iter(imagenes.values())).shape[:2]
    enteras = [d for d in traza.detecciones if not d.toca_borde(ancho_img, alto_img)]
    if not enteras:
        # Todas las cajas del vehículo tocan el borde del cuadro: NUNCA se llamó al
        # detector. Sin request no hay nada que afirmar sobre si la chapa se ve.
        return Busqueda(ubicacion=None, miramos=False)

    observadas, vistos = [], []
    miramos = True
    con_dos_chapas = con_dos_chapas_y_alta = 0
    for d in sorted(enteras, key=lambda d: -d.area())[:FRAMES_A_PROBAR]:
        if len(observadas) >= OBSERVACIONES_SUFICIENTES:
            break
        caja = (d.x1, d.y1, d.x2, d.y2)
        chapas = _chapas_del_frame(imagenes[d.frame], detector, client)
        if chapas is None:
            miramos = False
            continue
        propias = chapas_propias(caja, chapas)
        if not propias:
            continue
        mejor = max(propias, key=lambda t: t[0])
        if len(propias) >= 2:
            con_dos_chapas += 1
            if mejor[2] < ALTURA_DE_CHAPA_REMOLCADA:
                con_dos_chapas_y_alta += 1
        propia = mejor[1]
        # La ventana viene relativa al FRAME; el recorte la necesita relativa a la
        # caja del vehiculo, que es lo que se propaga a los demas frames.
        observadas.append(Ventana(
            x1=(propia.x1 * ancho_img - d.x1) / (d.x2 - d.x1),
            y1=(propia.y1 * alto_img - d.y1) / (d.y2 - d.y1),
            x2=(propia.x2 * ancho_img - d.x1) / (d.x2 - d.x1),
            y2=(propia.y2 * alto_img - d.y1) / (d.y2 - d.y1),
        ))
        vistos.append(d.frame)

    ventana = ventana_propagada(observadas)
    return Busqueda(
        ubicacion=(None if ventana is None
                   else Ubicacion(ventana=ventana, frames=vistos)),
        miramos=miramos,
        con_dos_chapas=con_dos_chapas,
        con_dos_chapas_y_alta=con_dos_chapas_y_alta,
    )


def ubicar(imagenes, traza, detector: Detector, client: httpx.Client) -> Ubicacion | None:
    """Sólo dónde está la chapa, sin el dato de si llegamos a preguntar.

    Es la forma vieja de `buscar`, y la que sigue usando `scripts/analizar_local.py`.
    El pipeline usa `buscar`: para decidir si un caso se cierra hace falta saber si
    el detector contestó, y eso no cabe en un `Ubicacion | None`.
    """
    return buscar(imagenes, traza, detector, client).ubicacion


def recuadro_en(traza, ventana: "Ventana", frame: int, tamano) -> tuple | None:
    """Donde cae la chapa en ESE frame, en pixeles del cuadro entero.

    Es el mismo dato con el que se recorta para leer, pero expresado donde el
    portal lo necesita: coordenadas del frame original, no relativas al vehiculo.
    Sirve para que la extension pueda proponer el recuadro de la chapa en el
    recorte que el operador hace a mano.

    Devuelve None si en ese frame no hay deteccion del vehiculo: la ventana es
    relativa a su caja, asi que sin caja no hay donde apoyarla.
    """
    deteccion = next((d for d in traza.detecciones if d.frame == frame), None)
    if deteccion is None:
        return None
    ancho_img, alto_img = tamano
    ancho = deteccion.x2 - deteccion.x1
    alto = deteccion.y2 - deteccion.y1
    x1 = max(0, int(deteccion.x1 + ventana.x1 * ancho))
    y1 = max(0, int(deteccion.y1 + ventana.y1 * alto))
    x2 = min(ancho_img, int(deteccion.x1 + ventana.x2 * ancho))
    y2 = min(alto_img, int(deteccion.y1 + ventana.y2 * alto))
    if x2 <= x1 or y2 <= y1:
        return None
    return (x1, y1, x2, y2)


def recortes(imagenes, traza, ventana: Ventana, vistos=(), preferido=None):
    """Los recortes de la chapa a lo largo de la ráfaga, mejor primero.

    "Mejor" NO es el más grande. El recorte más grande sale del frame donde el
    vehículo está más cerca, y ahí la cámara le mira el techo: la chapa puede no
    verse aunque el recorte tenga muchos píxeles. Medido en la ráfaga 000001, el
    recorte más grande daba lectura vacía mientras la chapa se veía tres frames
    después.

    El orden es: primero los frames donde el detector SÍ vio la chapa, entre ésos
    el más cercano a `preferido`, y al final el resto por tamaño.

    `preferido` es normalmente `foto1`, el frame del acta: el vehículo con el rojo
    iniciado y todavía sin terminar de cruzar, que es cuando la cámara enfrenta
    mejor la chapa. Pero desempata, no manda. Medido en la ráfaga 000025: el
    detector vio la chapa en los frames 14 y 15 y `foto1` era el 10; priorizando
    `foto1` se leía desde el 10 y el 11 —donde la chapa no se ve— y las dos
    lecturas salían vacías. Que el detector la haya visto en un frame es evidencia
    más fuerte que cualquier heurística sobre dónde debería verse.
    """
    alto_img, ancho_img = next(iter(imagenes.values())).shape[:2]
    salida = []
    for d in traza.detecciones:
        if d.toca_borde(ancho_img, alto_img):
            continue
        chapa = ventana.recortar(imagenes[d.frame], (d.x1, d.y1, d.x2, d.y2))
        if chapa is not None and chapa.size > 0:
            salida.append((d.frame, chapa))
    vistos = set(vistos)
    return sorted(salida, key=lambda par: (
        par[0] not in vistos,
        abs(par[0] - preferido) if preferido is not None else 0,
        -par[1].size,
    ))


