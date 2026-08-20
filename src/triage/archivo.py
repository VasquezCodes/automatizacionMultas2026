"""Guarda en disco lo que el motor vio y lo que decidió, caso por caso.

POR QUE

El registro guarda el veredicto y la decisión del operador, pero no las imágenes.
Con eso, un caso dudoso que aparece un mes después no se puede revisar: la ráfaga
vive en URLs con token que vencen en horas.

Y hace falta justamente para lo que no se ve. Cuando el motor descarta un caso
—NO_INFRACCION, o una revisión que nadie mira— no queda ningún rastro visual de
qué había ahí. Los errores caros de este sistema son de ese lado: una infracción
real que se fue al balde de descarte y de la que nadie se entera. Sin las
imágenes, la única forma de encontrarlos es que alguien recuerde el caso.

QUE SE GUARDA

De TODO caso:

- El veredicto entero, con su motivo, en JSON.
- El recorte de la chapa, cuando se la ubicó.
- Una hoja de contacto de la ráfaga entera, en baja y con los frames numerados. Es
  lo que se mira para juzgar un descarte: en una imagen se ve si había un vehículo
  cruzando o no.

Y sólo de las INFRACCIONES, los cuatro frames del acta tal cual llegaron, sin
recomprimir: son la evidencia. A 800 casos por día, guardarlos siempre son 3.4 GB
diarios contra 1.6, y en un descarte no agregan nada que la hoja no muestre.
"""

import json
import re
import shutil
import time
from pathlib import Path

import cv2
import numpy as np

from triage.dominio import Decision

# Ancho de cada frame en la hoja de contacto y cuántos entran por fila. Con 320 px
# se distingue un vehículo cruzando, que es para lo que se mira.
ANCHO_MINIATURA = 320
POR_FILA = 5

NO_VALE_EN_UN_NOMBRE = re.compile(r"[^A-Za-z0-9_.-]+")


def nombre_seguro(evento_id: str) -> str:
    """El evento_id como nombre de carpeta. Es una ruta de archivo con barras."""
    limpio = NO_VALE_EN_UN_NOMBRE.sub("_", evento_id).strip("_")
    return limpio[-120:] or "sin_nombre"


def hoja_de_contacto(imagenes: dict[int, np.ndarray]) -> np.ndarray | None:
    """Todos los frames de la ráfaga en una sola imagen, numerados.

    Numerados a propósito: sin el índice a la vista, la hoja no sirve para
    discutir un veredicto, que siempre habla de frames concretos.
    """
    indices = sorted(imagenes)
    if not indices:
        return None
    alto, ancho = imagenes[indices[0]].shape[:2]
    escala = ANCHO_MINIATURA / ancho
    alto_mini = max(1, int(alto * escala))

    filas = []
    for inicio in range(0, len(indices), POR_FILA):
        trozos = []
        for i in indices[inicio:inicio + POR_FILA]:
            mini = cv2.resize(imagenes[i], (ANCHO_MINIATURA, alto_mini))
            cv2.putText(mini, str(i), (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (0, 0, 0), 4, cv2.LINE_AA)
            cv2.putText(mini, str(i), (8, 26), cv2.FONT_HERSHEY_SIMPLEX, 0.8,
                        (255, 255, 255), 2, cv2.LINE_AA)
            trozos.append(mini)
        while len(trozos) < POR_FILA:      # la última fila se completa en negro
            trozos.append(np.zeros_like(trozos[0]))
        filas.append(np.hstack(trozos))
    return np.vstack(filas)


def guardar_caso(
    directorio: Path,
    evento_id: str,
    crudos: dict[int, bytes],
    imagenes: dict[int, np.ndarray],
    veredicto,
) -> Path:
    """Deja el caso archivado y devuelve la carpeta.

    Los frames del acta se escriben con los bytes ORIGINALES, sin pasar por una
    recompresión: son la evidencia, y volver a comprimir un JPEG le mete artefactos
    justo donde después se discute si una patente decía B u 8.
    """
    carpeta = Path(directorio) / nombre_seguro(evento_id)
    carpeta.mkdir(parents=True, exist_ok=True)

    (carpeta / "veredicto.json").write_text(
        json.dumps(veredicto.model_dump(mode="json"), indent=2, ensure_ascii=False),
        encoding="utf-8",
    )

    # Los frames del acta en resolución completa SÓLO cuando hay multa. A 800 casos
    # por día, guardarlos siempre son 3.4 GB diarios contra 1.6. Y para un descarte
    # no hacen falta: lo que se mira ahí es si había un vehículo cruzando, y eso la
    # hoja de contacto lo muestra.
    if veredicto.decision is Decision.INFRACCION:
        # Una ráfaga puede emitir MÁS DE UN acta, una por vehículo que cruzó en
        # rojo. Se guardan los frames de todas: cada acta es una multa contra una
        # persona distinta, y la evidencia de la segunda vale lo mismo que la de la
        # primera. Con `actas` vacía —el caso normal— la lista tiene un solo
        # formulario, que es el de arriba.
        formularios = [a.formulario for a in veredicto.actas] or [veredicto.formulario]
        for n, formulario in enumerate(formularios, start=1):
            # El acta única conserva los nombres de siempre; a partir de la segunda
            # se prefijan, porque `foto1` de un vehículo y `foto1` de otro son
            # frames distintos y se pisarían.
            prefijo = "" if len(formularios) == 1 else f"acta{n}_"
            del_acta = (
                ("foto1", formulario.foto1),
                ("foto2", formulario.foto2),
                ("video_desde", formulario.fotoVideoDesde),
                ("video_hasta", formulario.fotoVideoHasta),
            )
            for nombre, indice in del_acta:
                if indice is None or indice not in crudos:
                    continue
                destino = carpeta / f"{prefijo}{nombre}_{indice:02d}.jpg"
                destino.write_bytes(crudos[indice])

    # Un recorte de chapa por acta, por el mismo motivo.
    recuadros = [a.recuadro_patente for a in veredicto.actas] or [
        veredicto.recuadro_patente
    ]
    for n, recuadro in enumerate(recuadros, start=1):
        recuadro = recuadro or {}
        caja, frame = recuadro.get("caja"), recuadro.get("frame")
        if not caja or frame not in imagenes:
            continue
        x1, y1, x2, y2 = caja
        trozo = imagenes[frame][max(0, y1 - 30):y2 + 30, max(0, x1 - 40):x2 + 40]
        if trozo.size:
            prefijo = "" if len(recuadros) == 1 else f"acta{n}_"
            cv2.imwrite(str(carpeta / f"{prefijo}patente_{frame:02d}.jpg"), trozo)

    hoja = hoja_de_contacto(imagenes)
    if hoja is not None:
        cv2.imwrite(str(carpeta / "rafaga.jpg"), hoja,
                    [cv2.IMWRITE_JPEG_QUALITY, 80])
    return carpeta


# Cuánto se conserva un caso archivado. Un mes: es lo que se acordó como ventana
# para poder mirar hacia atrás, y a 1.6 GB por día son unos 48 GB en disco.
DIAS_QUE_SE_CONSERVAN = 30


def limpiar_viejos(directorio: Path, dias: int = DIAS_QUE_SE_CONSERVAN) -> int:
    """Borra los casos archivados de hace más de `dias`. Devuelve cuántos borró.

    Se corre al arrancar el servicio y no por caso: es una pasada sobre el
    directorio entero y no tiene por qué costarle tiempo a un análisis.

    Un fallo al borrar no se propaga. Quedarse sin lugar es un problema; no poder
    dejar un veredicto por no haber podido borrar una carpeta vieja es peor.
    """
    raiz = Path(directorio)
    if not raiz.exists():
        return 0
    limite = time.time() - dias * 86400
    borrados = 0
    for carpeta in raiz.iterdir():
        if not carpeta.is_dir():
            continue
        try:
            if carpeta.stat().st_mtime < limite:
                shutil.rmtree(carpeta, ignore_errors=True)
                borrados += 1
        except OSError:
            continue
    return borrados
