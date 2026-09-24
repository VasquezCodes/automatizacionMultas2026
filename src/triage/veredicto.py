"""Orquestación: de una lista de URLs a un veredicto.

Regla global: TODO error termina en REVISION. Nunca en un veredicto por defecto.
"""

from collections import Counter, defaultdict

import cv2
import httpx
import numpy as np
from pydantic import BaseModel

from triage.camaras import CamaraNoCalibrada, RepositorioCamaras, clave_camara
from triage.cruce import analizar_cruces, contar_mano_contraria
from triage.descarga import FrameNoDisponible, SASVencido, descargar_rafaga
from triage.dominio import Decision, EstadoSemaforo, Frame, Visibilidad
from triage.emergencia import (
    cargar_vocabulario,
    detectar as detectar_emergencia,
    motivo as motivo_emergencia,
)
import json
import logging
import os
import threading
from dataclasses import asdict
from pathlib import Path
from triage.asociacion import asociar
from triage.chapa import detector_del_entorno, recuadro_en
from triage.cuota import limitador_del_entorno
from triage.evidencia import seleccionar_evidencia
from triage.oficiales import NOMBRE_DEL_ARCHIVO as NOMBRE_DEL_PADRON
from triage.oficiales import PadronOficiales
from triage.overlay.ocr import (
    leer_fases,
    leer_tir_por_etiqueta,
    leer_tir_ubicado_en_el_frame,
)
from triage.overlay.serie import (
    LecturaFrame,
    RafagaIlegible,
    leer_rafaga,
    ordenar_temporalmente,
)
from triage.lector_dominio import (
    CAUSAS_QUE_ANULAN, Causa, leer_dominio, lecturas_a_json,
)
from triage.rafaga import es_multicarril, parsear_rafaga
from triage.vehiculos import detectar_cajas

# Tolerancia de la guarda de coherencia, en segundos. El overlay tiene resolución
# de décimas, así que una diferencia mayor no es redondeo: es una lectura mala.
TOLERANCIA_COHERENCIA = 0.05

# Cuanto tiene que juntar el valor ganador para que la duracion de una fase se
# de por buena, y sobre cuantos frames se vota. Ver `fases_consensuadas`.
UMBRAL_CONSENSO_FASES = 0.6

# Cuanto puede "bajar" el TIR entre dos frames sin que se lo tome por un error. El
# contador se lee con una decima, asi que cualquier retroceso real es de al menos
# 0.1: esto solo absorbe el redondeo del punto flotante.
TOLERANCIA_TIR = 0.01

# Piso de plausibilidad para la duracion del rojo, en segundos. Las medidas
# reales van de 75 a 88; por debajo de esto es una lectura equivocada.
DURACION_MINIMA_DE_ROJO = 20
# Y EL TECHO, QUE FALTABA. Una fase roja de 456 s no existe: es `45` leido con un
# caracter de mas. El piso ya descartaba los valores chicos; sin techo, uno
# disparatado pasaba el filtro y se convertia en un limite que ningun frame
# alcanza — el guardian quedaba puesto y era inerte, que es peor que no tenerlo
# porque no se ve que falta. Medido el 23/08 sobre las 120 camaras calibradas: 6
# tenian un rojo confirmado fuera de rango (456, 631, 686, 738 y dos de 4).
# Los 59 plausibles van de 21 a 110 s, asi que 180 es holgado.
DURACION_MAXIMA_DE_ROJO = 180
FRAMES_PARA_FASES = 6


class Formulario(BaseModel):
    dominio: str | None = None
    camara: str | None = None
    foto1: int | None = None
    foto2: int | None = None
    fotoVideoDesde: int | None = None
    fotoVideoHasta: int | None = None


class Acta(BaseModel):
    """Una multa: los seis campos del formulario y donde recortar la chapa.

    Existe porque una rafaga puede tener MAS DE UN infractor, y cada uno necesita
    su propia acta con sus propios cuatro frames: `foto1` y `foto2` salen del cruce
    de ESE vehiculo, no de la rafaga. Dos autos que cruzan con dos segundos de
    diferencia dan dos juegos de numeros distintos.

    En el portal se separan con el boton "Aprobar y Generar otra", que cierra la
    actual y deja el formulario limpio para la siguiente sobre la misma rafaga.
    """

    formulario: Formulario = Formulario()
    patente: str | None = None
    patente_score: float = 0.0
    recuadro_patente: dict = {}
    # Lo que contesto la API sobre la chapa de ESTE vehiculo. Ver `Veredicto`.
    lecturas_patente: list[dict] = []
    # La caja de ESTE vehiculo en cada frame, su cruce y cuanto estaba pasado en
    # `foto1`. Los campos de arriba del veredicto son los de la primera acta, y la
    # mesa de revision necesita los de cada una para recuadrar al infractor y
    # encabezar la segunda en adelante. Ver `Veredicto.vehiculo`.
    vehiculo: list[dict] = []
    frame_cruce: int | None = None
    tir: float | None = None
    pasado_foto1: float | None = None


class Veredicto(BaseModel):
    decision: Decision
    motivo: str
    # La clave del motivo de anulacion cuando `decision` es ANULAR. `None` en todo
    # otro caso. La extension la traduce al codigo del combo del portal.
    motivo_anulacion: str | None = None
    frame_cruce: int | None = None
    tir: float | None = None
    semaforo: EstadoSemaforo = EstadoSemaforo.ND
    coincide: bool | None = None
    patente: str | None = None
    patente_score: float = 0.0
    # No es solo "tiene formato argentino": es que la lectura pasó las tres
    # condiciones para cargarse sin que la mire una persona —formato, confianza y
    # ninguna letra ambigua sin confirmar—. Con `False` el `patente` que viaja
    # sirve para mostrarlo marcado, no para darlo por bueno.
    patente_valida: bool = False
    calidad_foto1: str | None = None
    # Que parte del vehiculo se estimo ya sobre la senda en `foto1`, de 0 a 1.
    # Ver `cruce.fraccion_pasada`. Se archiva para poder ajustar con actas reales
    # el umbral de "como mucho medio vehiculo" que pidio el cliente el 20/09.
    pasado_foto1: float | None = None
    # Por que no se vio al vehiculo cruzar la salida marcada, cuando no se lo
    # vio: `{"frame": 24, "llego_al_final": true, "hasta_la_salida": 35.0}`. Ver
    # `cruce.SinSalida`. Se archiva para poder recalibrar las salidas con datos:
    # si en una camara los vehiculos llegan al final de la rafaga a pocos px de
    # la salida, la salida esta lejos.
    sin_salida: dict | None = None
    # Donde cae la chapa y en que frame: `{"frame": 12, "caja": [x1,y1,x2,y2]}`,
    # en pixeles del cuadro original. El portal pide recortar la chapa a mano y
    # esta es la misma posicion con la que el motor la leyo.
    #
    # El frame es el de la LECTURA y no una foto del acta: la ventana es relativa
    # a la caja del vehiculo, y aplicarla en un frame lejano la corre de lugar
    # -medido, cayo sobre el costado del vehiculo en vez de la chapa-.
    recuadro_patente: dict = {}
    # Lo que contesto la API de patentes, frame por frame y sin filtrar: cada
    # chapa que dijo haber detectado, sus lecturas alternativas con sus scores, y
    # lo que cree sobre de que pais es. En el orden en que lo contesto.
    #
    # Se guarda para que la regla de que patente se carga sola sea MEDIBLE. Esa
    # regla cambio el 20/08 -antes mandaba el formato argentino, ahora manda el
    # score- y no habia con que evaluar el cambio: de toda la respuesta se
    # conservaba el ganador y su score. Con esto, cualquier caso archivado alcanza
    # para reconstruir que habria elegido cada regla.
    #
    # No lo lee nadie en caliente. Es para el analisis y para poder discutir un
    # caso viejo con lo que la API dijo de verdad.
    lecturas_patente: list[dict] = []
    formulario: Formulario = Formulario()
    # Una entrada por vehiculo a multar, en el orden en que hay que cargarlas.
    #
    # Vacia en el caso normal —un solo infractor—, donde los campos de arriba ya
    # dicen todo. Se llena solo cuando cruzaron varios en rojo: ahi los campos de
    # arriba son los de la PRIMERA acta, para que todo lo que ya lee un veredicto
    # (el panel, el archivo, el registro) siga funcionando igual, y esta lista
    # lleva las N completas.
    actas: list[Acta] = []
    # Cuántos vehículos QUEDARON SIN ACTA pudiendo haber sido infractores: los que
    # cruzaron en rojo pero no se les pudo armar el acta, y los que cruzaron con el
    # TIR sin determinar. Los que cruzaron en amarillo NO cuentan: no son
    # infractores, así que no dejaron nada pendiente.
    #
    # NO cambia cómo se cierra el caso: se emite lo que se pueda y se aprieta
    # `Aprobar` igual, por decisión del operador. Lo que cambia es cómo queda
    # anotado —`APROBADO_PARCIAL_BOT` en vez de `APROBADO_BOT`— porque estas son
    # multas que se dejan de emitir y el caso no vuelve a aparecer: sin contarlas
    # aparte, la pérdida es invisible.
    sin_acta: int = 0
    # Cuantos vehiculos se descartaron por venir en sentido contrario.
    #
    # Es la ALARMA de camara mal calibrada. El sentido de circulacion se deduce
    # de que lado de la linea de entrada cae la polilinea de salida; si esa
    # polilinea quedara marcada del lado equivocado, el filtro rechazaria a todos
    # los que circulan bien y las infracciones caerian al balde de descarte sin
    # que nadie se entere -el error mas caro de este sistema-. Una camara donde
    # este numero es alto en TODA rafaga esta mal marcada.
    #
    # Descubierto el 22/08 en `iguazu/3/408/B`: la rafaga salio con tres actas y
    # dos eran de mano contraria -una camioneta de policia y un Gol, las dos
    # leidas de la chapa DELANTERA-.
    mano_contraria: int = 0
    # La caja del infractor en cada frame donde lo vio el seguimiento:
    # `[{"frame": 17, "caja": [x1, y1, x2, y2]}, ...]`, en pixeles enteros del
    # cuadro original. NO DECIDE NADA: es para la mesa de revision, que recuadra
    # al vehiculo en cada foto. Hace falta porque la foto2 puede mostrar en primer
    # plano a otro vehiculo -una moto, un colectivo- y sin el recuadro no se sabe
    # de quien es el acta.
    vehiculo: list[dict] = []
    # El TIR de cada frame de la rafaga, los recuperados por aritmetica incluidos:
    # `[{"frame": 3, "tir": 0.0}, ...]`. Un frame que no esta es un frame sin TIR
    # determinado. Tampoco decide nada: la mesa pinta con esto la tira de la
    # rafaga y el TIR de cada foto.
    tir_por_frame: list[dict] = []


def _log_seguimiento(imagenes, cajas, infractores) -> None:
    """Deja en el log por donde anduvo cada infractor y cuanto vio el detector.

    Es lo unico que distingue las dos causas de "se perdio el seguimiento", que
    piden arreglos opuestos:

    - el detector dejo de encontrar al vehiculo (oclusion, recorte por el borde,
      confianza baja): en los frames que faltan no hay ninguna caja, y lo que hay
      que tocar es la deteccion.
    - el detector lo seguia viendo pero la asociacion no se lo atribuyo a esa
      traza: hay cajas en esos frames y la traza igual se corta, y lo que hay que
      tocar son los umbrales de `asociacion.py`.

    Sin esto, un caso del portal no se puede diagnosticar: las URLs traen un token
    que vence en horas, asi que no se puede reproducir despues.
    """
    ultimo = max(imagenes) if imagenes else 0
    for i in infractores:
        frames = sorted(d.frame for d in i.traza.detecciones)
        if not frames:
            continue
        faltan = [f for f in range(frames[0], ultimo + 1) if f not in set(frames)]
        log.info(
            "seguimiento traza %s: entra %s, %s %s, vista en %s..%s de 0..%s; "
            "sin atribuir %s; cajas del detector en esos frames: %s",
            i.traza.track_id,
            i.cruce.c_inicio,
            "despeja en" if i.salida_confirmada else "SE PIERDE en",
            i.cruce.c_fin,
            frames[0], frames[-1], ultimo,
            faltan or "ninguno",
            {f: len(cajas.get(f, [])) for f in faltan} or "-",
        )


log = logging.getLogger("triage")


def _recuadro_de_chapa(dominio, traza, evidencia, tamano) -> dict:
    """En que frame esta la chapa y donde, en pixeles del cuadro.

    EN EL FRAME DONDE SE LA VIO, no en las fotos del acta. Se probaron las fotos
    del acta y sale mal: la ventana de la chapa es relativa a la caja del
    vehiculo, y aplicarla en un frame lejano al que la origino la corre de lugar.
    Medido en la rafaga 000008: el recuadro para `foto1` cayo sobre el costado de
    la camioneta -la puerta y la rueda- y no sobre la chapa. Entre un frame y otro
    el vehiculo no solo se mueve, tambien gira: lo que era la cola pasa a ser el
    perfil, y ahi la posicion relativa de la chapa deja de valer.

    El frame que se elige es aquel del que salio la lectura, que es ademas donde
    la chapa se ve mejor: por eso el lector lo prefirio.

    Se devuelve aunque la lectura haya fallado, siempre que la chapa se haya
    ubicado: que no se la pueda leer no significa que no se sepa donde esta, y el
    operador va a tener que recortarla igual.
    """
    if dominio.ventana is None:
        return {}
    indice = dominio.frame if dominio.frame is not None else evidencia.foto1
    if indice is None:
        return {}
    caja = recuadro_en(traza, dominio.ventana, indice, tamano)
    return {} if caja is None else {"frame": indice, "caja": list(caja)}


def _cajas_del_vehiculo(traza) -> list[dict]:
    """La caja del vehiculo en cada frame donde lo vio el seguimiento.

    Para la mesa de revision, que recuadra al infractor en cada foto. En enteros,
    porque son pixeles y es lo que se dibuja.
    """
    if traza is None:
        return []
    return [
        {"frame": d.frame, "caja": [round(d.x1), round(d.y1), round(d.x2), round(d.y2)]}
        for d in traza.detecciones
    ]


def _tir_por_frame(tir_por_indice: dict[int, float]) -> list[dict]:
    """El TIR de cada frame, en orden, a la decima que muestra el overlay."""
    return [{"frame": i, "tir": round(t, 1)} for i, t in sorted(tir_por_indice.items())]


# Cuanto tiene que solaparse la caja del vehiculo de la chapa con una caja
# posterior al cruce para decir que ES el mismo objeto, que no se movio.
SOLAPE_DE_VEHICULO_QUIETO = 0.8


def _iou(a, b) -> float:
    ax1, ay1, ax2, ay2 = a[:4]
    bx1, by1, bx2, by2 = b[:4]
    inter = max(0.0, min(ax2, bx2) - max(ax1, bx1)) * max(0.0, min(ay2, by2) - max(ay1, by1))
    union = (ax2 - ax1) * (ay2 - ay1) + (bx2 - bx1) * (by2 - by1) - inter
    return inter / union if union > 0 else 0.0


def vehiculo_de_la_chapa_sigue_ahi(traza, frame_chapa, cajas, c_fin) -> bool:
    """Si el vehiculo del que se leyo la chapa esta en el mismo lugar DESPUES del cruce.

    Un vehiculo que cruzo y despejo no puede seguir donde estaba cuando se le
    leyo la chapa. Si ahi hay una caja igual, la traza cosio dos vehiculos: uno
    parado, al que se le leyo la chapa, y otro que paso al lado y cruzo. Paso el
    17/09 en `florencio_varela/182/B`: chapa `AA057BE` leida en el frame 22 sobre
    una camioneta detenida junto a un colectivo, y el "cruce" en el frame 57 de
    otro vehiculo. El acta salio contra la camioneta, que no se movio en toda la
    rafaga.

    Se compara contra el frame en que se lo vio despejar, no contra el ultimo de
    la rafaga: en una cola, el lugar que deja un auto lo ocupa el siguiente, pero
    no en las decimas que van del cruce al despeje.
    """
    if traza is None or frame_chapa is None or not cajas or c_fin not in cajas:
        return False
    de_la_chapa = next((d for d in traza.detecciones if d.frame == frame_chapa), None)
    if de_la_chapa is None:
        return False
    caja = (de_la_chapa.x1, de_la_chapa.y1, de_la_chapa.x2, de_la_chapa.y2)
    return any(_iou(caja, otra) >= SOLAPE_DE_VEHICULO_QUIETO for otra in cajas[c_fin])


# Con qué luz cruzó un vehículo. Son TRES estados y no dos, y la diferencia entre
# el segundo y el tercero es la que decide si sale un acta contra alguien.
EN_ROJO = "ROJO"
EN_AMARILLO = "AMARILLO"
SIN_DETERMINAR = "SIN_DETERMINAR"


def color_del_cruce(indice_cruce: int, tir_por_indice: dict[int, float]) -> str:
    """Con qué luz cruzó el vehículo que pasó la línea en ese frame.

    - `EN_ROJO`: el contador marca más de 0.0. Es infractor.
    - `EN_AMARILLO`: el contador está clavado en 0.0, que es lo que hace mientras
      no hay rojo. **No es infractor**, y no se lo multa ni se lo cuenta.
    - `SIN_DETERMINAR`: ese frame no tiene TIR. No se sabe. No se puede multar
      —sería un acta contra alguien de quien no consta que cruzó en rojo— ni se
      puede ignorar, porque callarse no es absolver.

    ESTO ERA UN BOOLEANO Y EL TERCER ESTADO VIAJABA COMO ROJO. La razón era buena
    mientras la consecuencia de tener más de un candidato fuera mandar el caso
    entero a revisión: ahí "no se sabe" y "cruzó en rojo" llevaban al mismo lugar,
    que era que lo mirara una persona.

    Desde que se emiten las actas de a una, esa misma equivalencia significa multar
    sin saber. Un vehículo cuyo TIR no se pudo leer terminaría con acta emitida y
    nadie se enteraría de la duda.
    """
    tir = tir_por_indice.get(indice_cruce)
    if tir is None:
        return SIN_DETERMINAR
    return EN_ROJO if tir > 0 else EN_AMARILLO


# La clave del motivo con la que viaja la anulacion. Es una clave del MOTOR, no el
# codigo del portal: el codigo (`233`) es del portal y puede renumerarse, y quien
# lo traduce es la extension, que es la que tiene el combo a la vista.
MOTIVO_SIN_DOMINIO = "SIN_DOMINIO"
# El otro motivo del combo del portal que el motor sabe usar: `236 Vehiculos
# Oficiales`. La extension traduce esta clave al codigo.
MOTIVO_VEHICULO_OFICIAL = "VEHICULO_OFICIAL"

# Cuantos frames hacen falta para CERRAR el expediente de un vehiculo oficial.
#
# La marca existe con una sola lectura -no se multa a un oficial nunca, ni con
# evidencia debil- pero anular es irreversible y pide mas. Con una sola, el caso
# va a revision y lo mira una persona.
FRAMES_PARA_ANULAR = 2


def decision_por_causa(causa: Causa) -> Decision:
    """Que desenlace corresponde a cada causa de que la patente no se cargue.

    Solo las dos causas donde la API MIRO la imagen y no encontro chapa legible
    cierran el caso. Todo lo demas —sin token, sin detector, 429, error de red,
    recorte fallido, lectura floja, discrepancia— vuelve a la cola.

    Cerrar un caso por una falla nuestra escribiria en el expediente que no se veia
    la patente cuando lo que paso es que no llegamos a mirarla.
    """
    return Decision.ANULAR if causa in CAUSAS_QUE_ANULAN else Decision.REVISION


def _revision(motivo: str) -> Veredicto:
    return Veredicto(decision=Decision.REVISION, motivo=motivo)


def anulacion_comun(motivos) -> str | None:
    """El motivo de anulacion si TODAS las actas coinciden, o None.

    El expediente se cierra con UN motivo y tiene que ser cierto para todos los
    vehiculos de la rafaga. La composicion copia los campos de la PRIMERA acta,
    asi que una mezcla —uno sin dominio legible y otro oficial— cerraba el caso
    con el motivo del primero y dejaba escrita una razon falsa para el otro.

    Sin coincidencia devuelve None y el caso va a revision: anular mal es peor que
    no anular.
    """
    unicos = set(motivos)
    if len(unicos) != 1:
        return None
    unico = unicos.pop()
    return unico or None


def veredicto_por_emergencia(marca) -> Veredicto:
    """Un vehiculo oficial no se multa: el caso se CIERRA, no se revisa.

    Iba a REVISION. El razonamiento de entonces esta en `emergencia.py` y sigue
    siendo cierto: si el OCR lee `AMBULANCIA` donde no la hay, cerrar automatico
    tira una infraccion valida sin que nadie se entere. Por decision del dueno del
    sistema se acepta ese intercambio a cambio de no revisar a mano los 55 casos
    medidos, y el portal tiene el motivo exacto —`236 Vehiculos Oficiales`—.

    EL COSTO ESTA MEDIDO Y ES DELIBERADO. De esos 55 casos, `BUENOS AIRES` disparo
    en 16 y el vocabulario documenta que ese termino tambien marca COLECTIVOS;
    `GUARDIA` y `COMUNAL` entran por camino difuso y pueden pescar un `COMUNA`.
    Todos esos ahora se cierran solos. Se decidio asi sabiendolo: si aparecen
    colectivos anulados, la perilla es sacar el termino de
    `datos/vocabulario_emergencia.json`, que es un archivo de datos y no requiere
    tocar codigo.
    """
    cierra = len(marca.frames) >= FRAMES_PARA_ANULAR
    return Veredicto(
        decision=Decision.ANULAR if cierra else Decision.REVISION,
        motivo=motivo_emergencia(marca),
        motivo_anulacion=MOTIVO_VEHICULO_OFICIAL if cierra else None,
    )


def con_formulario(
    veredicto: Veredicto,
    evidencia,
    camara: str | None,
    dominio: str | None = None,
) -> Veredicto:
    """Adjunta al veredicto los campos del formulario del portal.

    Se usa también en las salidas por REVISIÓN. Una revisión no significa que el
    motor no sepa nada: significa que no se anima a resolverla solo. Cuando sale
    por vehículo de emergencia, por patente no reconocida o por falta de token, el
    cruce ya se encontró y los cuatro frames ya se eligieron; descartarlos obliga
    al operador a tipear a mano algo que estaba calculado.
    """
    return veredicto.model_copy(
        update={
            "formulario": Formulario(
                dominio=dominio,
                camara=camara,
                foto1=evidencia.foto1,
                foto2=evidencia.foto2,
                fotoVideoDesde=evidencia.video_desde,
                fotoVideoHasta=evidencia.video_hasta,
            )
        }
    )


def _incoherencia(lecturas: list[LecturaFrame]) -> str | None:
    """Verifica que `timestamp - TIR` sea constante a lo largo de la ráfaga.

    Los dos valores miden el mismo reloj desde orígenes distintos y el rojo arrancó
    una sola vez, así que su diferencia es una constante del evento. Si varía,
    alguno de los dos lectores se equivocó y el caso no es confiable. Medido sobre
    las imágenes de referencia, 9 de 10 eventos dan una constante única, con hasta
    11 frames coincidiendo.

    Solo cuentan los frames con AMBAS lecturas propias: en los recuperados el TIR
    se despejó justamente de esta constante, así que la cumplirían por
    construcción y no aportan evidencia.

    Es una guarda, no un requisito: con menos de dos frames comparables no se
    concluye nada. Solo habla cuando tiene con qué.
    """
    diferencias = [
        l.instante - l.tir
        for l in lecturas
        # `tir > 0` excluye el tramo amarillo, donde el contador está clavado en
        # 0.0 y la resta devuelve el timestamp crudo en vez de la constante. Sin
        # esta condición la guarda se dispara en toda ráfaga que empiece en
        # amarillo, que son casi todas: sobre 15 ráfagas reales saltaba en 5.
        if l.instante is not None and not l.recuperado and l.tir > 0
    ]
    if len(diferencias) < 2:
        return None

    spread = max(diferencias) - min(diferencias)
    if spread <= TOLERANCIA_COHERENCIA:
        return None
    return (
        f"el desfasaje entre el timestamp y el TIR varía {spread:.1f}s a lo largo de "
        f"la ráfaga cuando debería ser constante: alguna lectura del overlay es incorrecta"
    )


# Cuanto puede mostrar 0.0 un frame despues del arranque del rojo. El contador
# tiene resolucion de decimas y la captura no esta sincronizada con el, asi que un
# frame pegado al arranque todavia puede decir 0.0. Medio segundo es holgado.
CERO_TOLERADO_TRAS_EL_ARRANQUE = 0.5


def _cero_desmentido(lecturas: list[LecturaFrame]) -> str | None:
    """Un frame que MUESTRA 0.0 no convive con un reloj que dice que ya era rojo.

    El arranque del rojo de la rafaga sale de `timestamp - TIR` sobre los frames
    en rojo. Si ese reloj queda corrido -el 21/09 quedo 10 s antes en tres actas-,
    los frames del amarillo, que se leen 0.0 de verdad, caen "diez segundos
    despues del arranque". Las otras tres guardas no lo ven: `_incoherencia`
    excluye justamente los ceros, y un corrimiento parejo no rompe ni el orden ni
    la monotonia.

    Solo cuentan lecturas propias, de los dos lados: en las recuperadas el TIR
    salio de la constante y la cumplen por construccion.
    """
    arranques = sorted(
        l.instante - l.tir for l in lecturas
        if l.instante is not None and not l.recuperado and l.tir > 0
    )
    if not arranques:
        return None
    arranque = arranques[len(arranques) // 2]
    for l in sorted(lecturas, key=lambda l: l.indice):
        if l.recuperado or l.instante is None or l.tir != 0:
            continue
        tarde = l.instante - arranque
        if tarde > CERO_TOLERADO_TRAS_EL_ARRANQUE:
            return (
                f"el frame {l.indice} muestra TIR 0.0 y, segun el reloj de la rafaga, "
                f"el rojo llevaba {tarde:.1f}s: el reloj esta corrido y ningun TIR de "
                f"esta rafaga es confiable"
            )
    return None


# Cuanto pueden diferir dos lecturas del mismo TIR sin que sea un reloj corrido.
# Un reloj corrido se va de a 10 s; medio segundo deja afuera lo que no es eso: en
# `BA1/A` el overlay dice 15.9 y el despeje por timestamp da 16.0.
TOLERANCIA_ENTRE_LECTORES = 0.5

# Los campos donde un 0.0 a la vista es el error que ve el cliente.
CAMPOS_QUE_NO_PUEDEN_VERSE_EN_AMARILLO = ("foto1", "fotoVideoDesde", "cruce")


def _tir_del_acta_desmentido(
    imagenes: dict,
    tir_por_indice: dict[int, float],
    campos: dict[str, int | None],
    leer_por_etiqueta=None,
    leer_por_ventana=None,
) -> str | None:
    """Relee con OTROS lectores el TIR de los frames del acta, y avisa si no da.

    POR QUE HACE FALTA, MEDIDO EL 21/09

    Salio un acta con `foto1` en AMARILLO -TIR 0.0 a la vista, la lampara del
    medio encendida- porque el motor creia que ese frame tenia TIR 10.0: el reloj
    de toda la rafaga quedo corrido 10 s. De las 182 actas de ese dia, otras dos
    tenian el reloj corrido (11.2 por 1.2 y 3.6 por 13.6) y salieron bien de
    casualidad, porque el cruce real tambien era en rojo.

    Ninguna guarda lo veia, y no es un descuido: todas comparan lecturas del
    MISMO lector entre si, y un error sistematico -la ventana del TIR mal puesta
    para toda la rafaga, que mete un `1` de mas o corta el primer digito- las
    cumple todas a la vez. Lo unico que lo ve es un testigo que lea por otro
    camino. Hay dos:

    - por ETIQUETA (`ocr.leer_tir_por_etiqueta`): ubica el renglon con el detector
      y lo lee entero. 57 lecturas sobre las 113 de referencia, ninguna mala.
    - por VENTANA DEL FRAME (`ocr.leer_tir_ubicado_en_el_frame`): la ventana sale
      de ese frame y no de la rafaga. 58 lecturas, una mala.

    LA REGLA, Y POR QUE ES ASI

    Un reloj corrido es de TODA la rafaga: corre todos los frames igual. Asi que
    se releen los cinco frames del acta y se mira el conjunto:

    - Si NINGUNO coincide con el motor y alguno lo desmiente, el reloj esta
      corrido y el acta no sale.
    - Si al menos uno coincide, el reloj esta bien, y un frame suelto que
      discrepa es un error del testigo y no del motor. Medido sobre 75 rafagas
      locales, las dos discrepancias grandes eran eso: `11.0` por `1.0` en
      `177/A`, con el borde de un edificio entre `TIR:` y el numero, y `12.0` por
      `17.0` en `FV6/B`. Frenar por un frame suelto costaba multas buenas.
    - Si ninguno se pudo leer, el acta sale: no poder verificar no es un
      desmentido. En 7 de esas 75 rafagas ningun testigo lee nada, y frenarlas
      era perder el 9% sin haber encontrado nada malo.
    - Aparte de todo eso, un 0.0 A LA VISTA en `foto1`, en el inicio del video o
      en el frame del cruce frena el acta siempre: es el error que ve el cliente.

    Para cada frame se le pregunta primero al testigo por etiqueta y, si no
    coincide con el motor, al de la ventana: alcanza con que uno le de la razon.

    Va a REVISION, que es reversible. Cuesta alrededor de un segundo por acta.
    """
    if leer_por_etiqueta is None:
        leer_por_etiqueta = leer_tir_por_etiqueta
    if leer_por_ventana is None:
        leer_por_ventana = leer_tir_ubicado_en_el_frame

    def coincide(leido, asignado) -> bool:
        return leido is not None and abs(leido - asignado) <= TOLERANCIA_ENTRE_LECTORES

    confirmados = 0
    desmentidos: list[tuple[str, int, float, float]] = []
    vistos: set[int] = set()
    for campo, indice in campos.items():
        if indice is None or indice in vistos:
            continue
        vistos.add(indice)
        imagen, asignado = imagenes.get(indice), tir_por_indice.get(indice)
        if imagen is None or asignado is None:
            continue
        primero = leer_por_etiqueta(imagen)
        if coincide(primero, asignado):
            confirmados += 1
            continue
        segundo = leer_por_ventana(imagen)
        if coincide(segundo, asignado):
            confirmados += 1
            continue
        leido = primero if primero is not None else segundo
        if leido is not None:
            desmentidos.append((campo, indice, asignado, leido))

    en_amarillo = [
        d for d in desmentidos
        if d[0] in CAMPOS_QUE_NO_PUEDEN_VERSE_EN_AMARILLO and d[3] == 0
    ]
    if en_amarillo:
        campo, indice, asignado, _leido = en_amarillo[0]
        return (
            f"la foto de {campo} (frame {indice}) muestra TIR 0.0, o sea el semaforo "
            f"en amarillo, y la rafaga le habia asignado {asignado}: esa foto no "
            f"puede ir en un acta"
        )
    if desmentidos and not confirmados:
        campo, indice, asignado, leido = desmentidos[0]
        return (
            f"el TIR de {campo} no coincide con lo que muestra la foto: la rafaga le "
            f"asigno {asignado} al frame {indice} y en la imagen se lee {leido}, y "
            f"ningun otro frame del acta confirma el reloj de la rafaga. Esta "
            f"corrido, asi que no se puede afirmar con que luz cruzo"
        )
    return None


def _tir_retrocede(lecturas: list[LecturaFrame]) -> str | None:
    """El TIR no puede BAJAR cuando el índice de ráfaga avanza.

    El rojo arrancó una sola vez y el contador sube desde ahí, clavado en 0.0
    mientras dura el amarillo. Y `_orden_discrepante` ya garantiza que avanzar un
    índice es avanzar en el tiempo. Así que la serie de TIR ordenada por índice
    tiene que ser no decreciente, siempre.

    ESTA GUARDA FALTABA Y COSTÓ UN ACTA. En la ráfaga `812…20260816153056` el
    frame 1 salió con TIR 9.2 mientras el frame 6 tenía 0.2 y el 0 tenía 0.0: nueve
    segundos de rojo entre dos frames separados por décimas. Ese único valor mal
    leído fue tomado como el arranque del rojo, el cruce del frame 1 pasó a contar
    como "en rojo" con el semáforo todavía en amarillo, y salió una multa que no
    correspondía.

    Ninguna de las otras dos guardas lo veía. `_incoherencia` compara
    `timestamp − TIR` y excluye los frames en amarillo —donde el contador está
    clavado en 0.0 y la resta no da la constante—, que son justamente los que este
    valor contradecía. `_orden_discrepante` compara órdenes por timestamp, no
    valores de TIR.

    Es la verificación más barata de las tres y la única que mira la FORMA de la
    serie en vez de un valor suelto.
    """
    por_indice = sorted(lecturas, key=lambda l: l.indice)
    for antes, despues in zip(por_indice, por_indice[1:]):
        if despues.tir < antes.tir - TOLERANCIA_TIR:
            return (
                f"el TIR retrocede a lo largo de la ráfaga: el frame {antes.indice} "
                f"marca {antes.tir} y el {despues.indice} marca {despues.tir}. El "
                f"contador del rojo sólo sube, así que alguna de las dos lecturas "
                f"del overlay es incorrecta"
            )
    return None


def _orden_discrepante(lecturas: list[LecturaFrame]) -> str | None:
    """El índice de la URL y el timestamp del overlay tienen que dar el mismo orden.

    El índice de ráfaga viene en la URL de descarga y es la autoridad sobre qué
    frames forman el evento. El timestamp es una segunda fuente independiente del
    mismo orden, así que compararlos sale gratis y detecta lo que ninguna de las
    dos detecta sola: una ráfaga que mezcla frames de eventos distintos.

    Importa porque toda la selección de evidencia razona sobre índices —`foto2` es
    `c_fin + margen`, `fotoVideoHasta` es `foto2 + margen`— y eso solo es correcto
    si avanzar un índice significa avanzar en el tiempo.

    Solo se comparan los frames con timestamp propio; los recuperados salieron de
    la constante y seguirían el orden por construcción.
    """
    fechados = [l for l in lecturas if l.instante is not None and not l.recuperado]
    if len(fechados) < 2:
        return None

    por_indice = [l.indice for l in sorted(fechados, key=lambda l: l.indice)]
    por_tiempo = [l.indice for l in sorted(fechados, key=lambda l: l.instante)]
    if por_indice == por_tiempo:
        return None
    return (
        f"el orden de los frames por índice de ráfaga ({por_indice}) no coincide con "
        f"el orden por timestamp del overlay ({por_tiempo}): la ráfaga podría mezclar "
        f"frames de eventos distintos"
    )


# Lo CONFIRMADO: valores que dos rafagas independientes leyeron igual.
_fases_por_camara: dict[str, dict[str, int]] = {}
# Lo que dijo la ULTIMA rafaga y todavia nadie corroboro. No se usa para nada
# salvo compararlo con la proxima.
_candidatas_por_camara: dict[str, dict[str, int]] = {}
_candado_fases = threading.Lock()
# De que archivo salio lo que hay en memoria, para no releerlo en cada rafaga.
_origen_de_las_fases: Path | None = None


def olvidar_fases(camara: str, ruta: Path | None = None) -> None:
    """Descarta las fases guardadas de una camara. Para tests y recalibraciones."""
    global _origen_de_las_fases
    with _candado_fases:
        _fases_por_camara.pop(camara, None)
        _candidatas_por_camara.pop(camara, None)
        if ruta is not None:
            _guardar_fases(ruta)
        _origen_de_las_fases = None


def ruta_de_fases(repo_camaras) -> Path | None:
    """Donde viven las fases aprendidas: al lado de la config de camaras.

    Mismo criterio que el vocabulario de emergencia. Devuelve None si no hay
    repositorio -pasa en los tests-, y ahi no se persiste nada.
    """
    ruta = getattr(repo_camaras, "ruta", None)
    return Path(ruta).parent / "fases_camaras.json" if ruta else None


def _cargar_fases(ruta: Path) -> None:
    """Trae lo aprendido en corridas anteriores. Se llama con el candado tomado."""
    global _origen_de_las_fases
    if _origen_de_las_fases == ruta:
        return
    try:
        datos = json.loads(Path(ruta).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        datos = {}
    if isinstance(datos, dict):
        for camara, guardado in datos.items():
            if not isinstance(guardado, dict):
                continue
            for clave, destino in (("confirmadas", _fases_por_camara),
                                   ("candidatas", _candidatas_por_camara)):
                valores = guardado.get(clave)
                if isinstance(valores, dict):
                    destino.setdefault(camara, {}).update(
                        {f: int(v) for f, v in valores.items()
                         if isinstance(v, int) and not isinstance(v, bool)}
                    )
    _origen_de_las_fases = ruta


def _guardar_fases(ruta: Path) -> None:
    """Deja lo aprendido en disco. Se llama con el candado tomado.

    Se escribe a un temporal y se reemplaza: el servicio analiza rafagas en
    paralelo y un archivo a medio escribir se leeria como vacio, que aca significa
    perder la calibracion de todas las camaras a la vez.

    Un fallo al escribir no se propaga: perder la persistencia degrada el techo a
    lo que era antes -se reaprende en la proxima rafaga-, y tumbar el analisis de
    un caso por no poder escribir un archivo auxiliar es mucho peor.
    """
    camaras = set(_fases_por_camara) | set(_candidatas_por_camara)
    datos = {
        c: {"confirmadas": _fases_por_camara.get(c, {}),
            "candidatas": _candidatas_por_camara.get(c, {})}
        for c in sorted(camaras)
    }
    try:
        ruta = Path(ruta)
        ruta.parent.mkdir(parents=True, exist_ok=True)
        tmp = ruta.with_suffix(ruta.suffix + ".tmp")
        tmp.write_text(
            json.dumps(datos, indent=2, ensure_ascii=False) + "\n", encoding="utf-8"
        )
        os.replace(tmp, ruta)
    except OSError:
        log.warning("no se pudo guardar %s: las fases se reaprenden", ruta)


def _frames_repartidos(indices: list[int], cuantos: int) -> list[int]:
    """`cuantos` indices repartidos a lo largo de la rafaga, no los primeros.

    Se votaba sobre los primeros seis. En una rafaga de 97 frames eso es una
    muestra del 6% tomada TODA del mismo arranque: una sola condicion de luz, un
    solo fondo detras del texto. Si ahi el numero sale mal un par de veces, la fase
    no llega al 60% y se abstiene — y como el rojo es el unico valor que se usa,
    esa camara se queda sin techo de fin de rojo para siempre.

    Medido el 26/08: 7 de 127 camaras no tenian rojo ni como candidata, y en
    `rawson/3/W11/B` eso produjo un acta con `foto2` en TIR 88.0 contra un rojo de
    82 s. En esa misma rafaga los cuatro frames archivados —repartidos— leen
    `82, 882, 82, 82`: tres de cuatro, que si pasa el umbral.

    Repartir no cuesta nada: son las mismas seis pasadas del detector de texto. Es
    el mismo argumento con el que se exigen DOS rafagas para confirmar un valor —
    dos escenas distintas valen mas que dos lecturas de la misma—.
    """
    if len(indices) <= cuantos:
        return indices
    paso = len(indices) / cuantos
    return [indices[int(i * paso)] for i in range(cuantos)]


def fases_consensuadas(
    imagenes: dict[int, np.ndarray],
    camara: str | None = None,
    ruta: Path | None = None,
) -> dict[str, int]:
    """Duraciones de fase sobre las que la ráfaga está ampliamente de acuerdo.

    Son constantes de la esquina, así que todos los frames deberían dar el mismo
    valor. No lo dan: medido sobre las imágenes de referencia, en una cámara el
    `88` del rojo se lee `68` o `86` en la mitad de los frames. Por eso se vota, y
    por eso el valor ganador tiene que juntar una mayoría amplia — con mayoría
    simple, esa cámara habría fijado `68` y toda lectura de TIR entre 68 y 88
    habría sido rechazada como imposible siendo válida.

    Con el umbral en 60%, sobre las imágenes de referencia las tres ráfagas
    ruidosas se abstienen y las que leen unánime fijan el valor correcto.

    Se muestrean unos pocos frames: es una constante de la esquina, no hace falta
    leerla en todos, y cada frame cuesta una pasada de OCR.

    Y como es constante de la esquina, con `camara` el resultado se guarda y no se
    vuelve a votar: son seis pasadas del DETECTOR de texto, 1.8s de los 9.1 que
    costaba leer una rafaga de 22 frames. Solo se guarda un resultado con algo
    adentro; una rafaga que se abstuvo no fija nada, para que la siguiente pueda
    intentarlo.
    """
    if camara is not None:
        with _candado_fases:
            if ruta is not None:
                _cargar_fases(ruta)
            confirmadas = _fases_por_camara.get(camara)
        # Se corta por `rojo` y no por "hay algo": es el unico valor que se usa, y
        # con "hay algo" una camara que confirmo `verde` primero no volveria a
        # intentar nunca con el rojo.
        #
        # Y se corta solo si el valor SIRVE. Un confirmado absurdo dejaba a la
        # camara sin salida: el techo no se podia usar y la candidata no se
        # refrescaba, asi que tampoco habia a que caer. Volviendo a votar la camara
        # se corrige sola en dos rafagas. Visto en `rawson/3/W21/B`, con `456`
        # confirmado mientras sus frames leian `45`.
        if confirmadas and _rojo_plausible(confirmadas.get("rojo")):
            return confirmadas

    votos: dict[str, Counter] = defaultdict(Counter)
    for indice in _frames_repartidos(sorted(imagenes), FRAMES_PARA_FASES):
        for fase, segundos in leer_fases(imagenes[indice]).items():
            votos[fase][segundos] += 1

    acordadas: dict[str, int] = {}
    for fase, cuenta in votos.items():
        valor, apoyo = cuenta.most_common(1)[0]
        if apoyo >= UMBRAL_CONSENSO_FASES * sum(cuenta.values()):
            acordadas[fase] = valor
    if camara is None:
        return acordadas

    # Un valor se usa recien cuando DOS rafagas distintas leyeron lo mismo.
    #
    # Antes bastaba una: la primera que juntara mayoria fijaba el valor para
    # siempre, y una sola lectura mala decidia todas las rafagas siguientes de esa
    # camara. Medido sobre los 382 casos archivados el 19/08: en `pocito/A`, cuyo
    # rojo real son 75 s -leido a ojo del overlay-, quedo fijado `71` y 19 rafagas
    # se rechazaron enteras contra ese numero. La linea del rojo de esa esquina se
    # lee `87, 8, 887, 72, 726, 75, 1` segun el frame; la mayoria del 72% cae en
    # `87`, que tampoco es el valor real. El umbral del 60% no alcanza porque el
    # error no es aleatorio dentro de una rafaga: el mismo frame borroso se lee mal
    # igual en todos los intentos.
    #
    # Dos rafagas son dos escenas distintas, con otra luz y otro fondo detras del
    # texto. Que coincidan significa algo que la mayoria dentro de una sola no.
    #
    # La primera rafaga de cada camara se abstiene, y esta bien: el guard es la
    # tercera verificacion del overlay, no la unica.
    with _candado_fases:
        if ruta is not None:
            _cargar_fases(ruta)
        candidatas = _candidatas_por_camara.get(camara, {})
        corroboradas = {f: v for f, v in acordadas.items() if candidatas.get(f) == v}
        _candidatas_por_camara[camara] = acordadas
        if corroboradas:
            _fases_por_camara[camara] = {
                **_fases_por_camara.get(camara, {}), **corroboradas
            }
        if ruta is not None:
            _guardar_fases(ruta)
        return dict(_fases_por_camara.get(camara, {}))


def _rojo_plausible(rojo) -> float | None:
    """La duracion solo cuenta si puede ser una fase roja de verdad."""
    if rojo and DURACION_MINIMA_DE_ROJO <= rojo <= DURACION_MAXIMA_DE_ROJO:
        return rojo
    return None


def fases_de_la_rafaga(camara: str | None) -> dict[str, int]:
    """Lo que leyo la ULTIMA rafaga de esa camara, corroborado o no.

    `fases_consensuadas` ya lo calcula y lo guarda como candidata; esto solo lo
    expone. Se lee despues de llamarla, en la misma rafaga.
    """
    if camara is None:
        return {}
    with _candado_fases:
        return dict(_candidatas_por_camara.get(camara, {}))


def techo_de_rojo(
    confirmadas: dict[str, int], de_la_rafaga: dict[str, int] | None = None
) -> float | None:
    """Hasta que TIR se pueden usar frames para el acta, o None si no se sabe.

    CAE A LA LECTURA DE LA PROPIA RAFAGA CUANDO NO HAY CONFIRMADO USABLE.

    Confirmar exige que DOS rafagas lean lo mismo, y mientras tanto el techo
    quedaba apagado: medido el 23/08, 61 de 120 camaras estaban asi —55 sin
    confirmar y 6 con un valor absurdo—. Sin techo, `foto2` y el fin del video
    pueden caer despues de que el rojo termino y el acta documenta el despeje con
    el semaforo en verde. Visto en `rawson/3/W22/A`: rojo 73 s, foto2 en TIR 75.

    ESTO NO RELAJA EL RECHAZO DEL CASO. `_tir_del_cruce_imposible` sigue
    exigiendo la confirmacion de dos rafagas, y con razon: ahi un valor bajo mata
    infracciones validas en silencio —la falla medida en `pocito`, donde quedo
    fijado 71 contra un rojo real de 75 y se rechazaron 19 rafagas—. Para ELEGIR
    LOS FRAMES DEL ACTA la direccion del error es la contraria: si el valor sale
    bajo, el caso va a revision, que es reversible.
    """
    return _rojo_plausible(confirmadas.get("rojo")) or _rojo_plausible(
        (de_la_rafaga or {}).get("rojo")
    )


def otro_lado(camara: str | None) -> str | None:
    """La clave del otro carril de la misma esquina: `.../177/B` de `.../177/A`."""
    if not camara or camara[-2:] not in ("/A", "/B"):
        return None
    return camara[:-1] + ("B" if camara.endswith("A") else "A")


def techo_del_otro_lado(camara: str | None) -> float | None:
    """El rojo confirmado del otro carril de la esquina, como techo de respaldo.

    SOLO PARA ELEGIR LOS FRAMES DEL ACTA, nunca para rechazar un cruce. Hay
    camaras cuyo bloque de fases el OCR no lee nunca —texto blanco sobre un
    edificio blanco en `florencio_varela/177/B`— y ahi no habia techo de ninguna
    clase: el 17/09 salio un acta con `foto2` y el fin del video en TIR 30 y 32
    con un rojo de 28 s, la luz en verde a la vista.

    Los dos lados NO siempre comparten el rojo —medido: 32 de 49 esquinas si—,
    pero para un techo eso no importa: si el del otro lado es mas corto, el acta
    se acota de mas y el caso va a revision, que es reversible; si es mas largo,
    no acota y se esta como hoy. Nunca deja pasar un frame que hoy se frenaria.
    """
    vecina = otro_lado(camara)
    if vecina is None:
        return None
    with _candado_fases:
        return _rojo_plausible(_fases_por_camara.get(vecina, {}).get("rojo"))


def _tir_del_cruce_imposible(tir: float, fases: dict[str, int]) -> str | None:
    """El TIR del frame del CRUCE no puede superar la duración del rojo.

    Tercera verificación independiente del overlay, después del invariante
    `timestamp − TIR` y del cruce de órdenes. Solo se aplica cuando la cámara tiene
    una duración de rojo confirmada; si no la tiene, no se concluye nada.

    MIRA UN SOLO FRAME, Y ES A PROPOSITO.

    Miraba todos los de la rafaga y abortaba el caso entero si cualquiera se
    pasaba: sin `frame_cruce`, sin formulario, sin nada. Eso resultó estar mal por
    dos motivos, los dos medidos sobre los 382 casos archivados el 19/08.

    El primero es que los frames posteriores al cruce no sostienen ninguna
    afirmación del acta. El TIR que decide la multa es el del cruce; que la ráfaga
    siga disparando después y el contador siga subiendo no dice nada del caso.

    El segundo es que el contador PASA de la duración nominal, así que el chequeo
    sobre toda la rafaga da falsos positivos por diseño. En `pocito/B` el rojo real
    son 72 s y hay una infracción aprobada con TIR de cruce 72.2. En `pocito/A`,
    con rojo real de 75 s, las rafagas rechazadas iban de TIR 71 a 79.

    Y el sesgo no era aleatorio: al descartar por los frames del final, se comía
    justo los cruces al final del rojo —el que se adelanta al verde—, que son
    infracciones tan válidas como las del principio.
    """
    # Solo un valor que pueda ser una fase roja de verdad. Fuera de rango es una
    # lectura mala: por abajo haria que TODO cruce la supere, por arriba no
    # rechaza nunca y disimula que no hay verificacion.
    rojo = _rojo_plausible(fases.get("rojo"))
    if rojo is None:
        return None
    if tir <= rojo:
        return None
    return (
        f"el TIR del cruce ({tir}s) supera la duración de la fase roja de esta "
        f"esquina ({rojo}s): alguna de las dos lecturas del overlay es incorrecta"
    )


def _multadas_de(consulta) -> frozenset:
    """Las patentes ya multadas en esta fase, o ninguna si no se pueden consultar."""
    if consulta is None:
        return frozenset()
    try:
        return frozenset(consulta())
    except Exception:
        # Que falle la consulta nunca puede tumbar un análisis.
        log.exception("no se pudieron leer las patentes ya multadas en esta fase")
        return frozenset()


def _sin_la_ya_multada(veredicto: Veredicto, ya_multadas: frozenset) -> Veredicto:
    """El caso de UN solo infractor cuya patente ya se multó en esta misma fase.

    Es la misma regla que aplica `_varias_actas` acta por acta. Va a REVISIÓN y no
    se anula sola: anular no se deshace, y la patente pudo leerse mal.
    """
    if veredicto.decision is not Decision.INFRACCION or veredicto.patente not in ya_multadas:
        return veredicto
    return veredicto.model_copy(
        update={
            "decision": Decision.REVISION,
            "motivo": (
                f"{veredicto.patente} ya tiene su multa emitida en otro evento de "
                f"esta misma fase roja: es el mismo cruce, no se emite otra"
            ),
        }
    )


def _repetida(veredicto: Veredicto, ya_multadas) -> Veredicto:
    """Baja a revisión el veredicto cuya patente ya se multó hace poco.

    Dos caminos llevan a multar dos veces por un mismo cruce, y ninguno es raro:
    las cámaras `A` y `B` de una esquina capturan al mismo vehículo en el mismo
    cruce —dos eventos, una infracción—, y la cola devuelve los casos salteados,
    así que un caso vuelve a aparecer.

    Va a REVISIÓN y no a NO_INFRACCIÓN porque puede ser legítima: el mismo vehículo
    cruzando en rojo otra vez, más tarde. Lo que no se puede es emitirla sola.

    Basta UNA patente repetida para frenar el caso entero, aunque las otras actas
    estén bien. Emitir las demás y callar la repetida dejaría el caso cerrado con
    una duda sin resolver, y una multa duplicada es de lo más caro que puede pasar
    acá: es cobrarle dos veces a una persona por una sola cosa.
    """
    if veredicto.decision is not Decision.INFRACCION or not ya_multadas:
        return veredicto
    try:
        recientes = ya_multadas()
    except Exception:
        # Que falle la consulta nunca puede tumbar un análisis.
        log.exception("no se pudieron leer las patentes ya multadas")
        return veredicto
    patentes = [a.patente for a in veredicto.actas] or [veredicto.patente]
    repes = sorted({p for p in patentes if p and p in recientes})
    if not repes:
        return veredicto
    return veredicto.model_copy(
        update={
            "decision": Decision.REVISION,
            "motivo": (
                f"{', '.join(repes)} ya tiene una multa emitida entre las últimas: "
                f"puede ser el mismo cruce visto por la otra cámara de la esquina, o "
                f"el mismo caso que volvió a la cola. Si es una infracción nueva, "
                f"cargala a mano"
            ),
        }
    )


def analizar_rafaga(
    urls: list[str],
    repo_camaras: RepositorioCamaras,
    api_key: str,
    archivador=None,
    ya_multadas=None,
    multadas_en_la_fase=None,
) -> Veredicto:
    """El veredicto de una ráfaga.

    `archivador` recibe `(crudos, imagenes, veredicto)` y deja el caso guardado.
    Se le llama SIEMPRE, también cuando la ráfaga ni se pudo bajar: ahí las
    imágenes van vacías pero el veredicto queda, y es lo único que después explica
    por qué ese caso no se resolvió. Es opcional y no puede cambiar el veredicto:
    guardar es una consecuencia del análisis, no parte de él.
    """
    vistas: dict = {}
    veredicto = _repetida(
        _con_la_rafaga(urls, repo_camaras, api_key, vistas,
                       _multadas_de(multadas_en_la_fase)),
        ya_multadas,
    )
    if archivador is not None:
        try:
            archivador(vistas.get("crudos", {}), vistas.get("imagenes", {}), veredicto)
        except Exception:
            # Que falle el archivado nunca puede tumbar un analisis: el operador
            # se quedaria sin veredicto por un problema de disco.
            log.exception("no se pudo archivar el caso")
    return veredicto


def _con_la_rafaga(
    urls: list[str],
    repo_camaras: RepositorioCamaras,
    api_key: str,
    vistas: dict,
    multadas_en_la_fase: frozenset = frozenset(),
) -> Veredicto:
    """El análisis. Deja en `vistas` los frames en cuanto los tiene."""
    frames_url = parsear_rafaga(urls)
    if not frames_url:
        return _revision("la ráfaga no contiene frames reconocibles")

    if es_multicarril(frames_url):
        return _revision("la ráfaga mezcla frames de más de un carril")

    clave = clave_camara(frames_url[0].url)
    try:
        config = repo_camaras.obtener(clave)
    except CamaraNoCalibrada as e:
        return _revision(str(e))

    try:
        crudos = descargar_rafaga(frames_url)
    except SASVencido as e:
        return _revision(f"no se pudieron descargar los frames: {e}")
    except FrameNoDisponible as e:
        return _revision(f"no se pudieron descargar los frames: {e}")

    imagenes = {
        i: cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)
        for i, b in crudos.items()
    }
    vistas["crudos"] = crudos
    vistas["imagenes"] = {i: img for i, img in imagenes.items() if img is not None}
    if any(img is None for img in imagenes.values()):
        return _revision("algún frame no se pudo decodificar")

    # Por ráfaga, no frame por frame. El lector determina el TIR del 71% de los
    # frames; exigir que se lean TODOS mandaría a revisión el 97% de las ráfagas de
    # diez frames. `leer_rafaga` despeja los que faltan desde su timestamp, y
    # `ordenar_temporalmente` los pone en orden real: en el tramo amarillo todos
    # valen TIR 0.0 y solo el timestamp los distingue.
    return _analizar(imagenes, frames_url, config, repo_camaras, api_key, clave,
                     ya_multadas=multadas_en_la_fase)


def _analizar(
    imagenes, frames_url, config, repo_camaras, api_key, clave=None,
    ya_multadas: frozenset = frozenset(),
) -> Veredicto:
    """El analisis, una vez bajada y decodificada la rafaga.

    La deteccion corria en un hilo aparte para solaparla con el OCR: valia 7 s de
    17 cuando el detector estaba en CPU. Con el detector en GPU cuesta poco mas de
    un segundo, asi que el solape ya no compra nada — y costaba caro: la sesion de
    DirectML quedaba creada en un hilo y usada desde otro, y el proceso se caia
    entero con SIGSEGV. Correr en orden es mas rapido de entender y no se cae.

    De paso, las salidas tempranas por overlay ilegible ya ni siquiera pagan la
    deteccion.
    """
    try:
        lecturas = ordenar_temporalmente(leer_rafaga(imagenes, clave))
    except RafagaIlegible as e:
        return _revision(str(e))

    fases = fases_consensuadas(imagenes, clave, ruta_de_fases(repo_camaras))
    for guarda in (
        _incoherencia(lecturas),
        _orden_discrepante(lecturas),
        _tir_retrocede(lecturas),
        _cero_desmentido(lecturas),
    ):
        if guarda is not None:
            return _revision(guarda)
    # El tercer guard NO va acá: necesita saber en qué frame cruzó, y eso todavía
    # no se sabe. Se aplica más abajo, cuando hay cruce.

    frames = [Frame(indice=l.indice, tir=l.tir) for l in lecturas]
    tir_por_indice = {f.indice: f.tir for f in frames}

    alto, ancho = next(iter(imagenes.values())).shape[:2]
    # Los instantes vienen del overlay: los frames no estan igualmente espaciados y
    # la asociacion entre frames extrapola por tiempo, no por indice de rafaga.
    instantes = {l.indice: l.instante for l in lecturas if l.instante is not None}
    cajas = detectar_cajas(imagenes)
    trazas = asociar(cajas, instantes)
    infractores = analizar_cruces(
        trazas=trazas,
        entrada=config.linea,
        salidas=config.tramos_salida or [config.linea],
        tamano=(ancho, alto),
        ultimo_frame=max(imagenes),
    )
    # Un producto cruz por traza, sobre su primera deteccion. No toca imagenes.
    contramano = contar_mano_contraria(
        trazas, config.linea, config.tramos_salida or [config.linea]
    )
    _log_seguimiento(imagenes, cajas, infractores)
    # Contar los que CRUZARON no es contar los que INFRINGIERON. La rafaga
    # arranca antes del rojo, asi que es normal que uno cruce legal en amarillo y
    # otro cruce en rojo despues. Medido sobre las 20 rafagas del dataset del
    # 14/08: contandolos juntos salian 6 a revision por multiples vehiculos; de
    # esas, 2 tenian una sola infraccion y la otra habia cruzado en amarillo.
    # Las 4 restantes tienen dos infractores de verdad y siguen yendo a revision.
    # Los tres grupos. Los del amarillo no son infractores: no se los multa, y
    # tampoco cuentan como "quedó uno sin acta" —no había acta que hacerles—.
    por_color: dict[str, list] = {EN_ROJO: [], EN_AMARILLO: [], SIN_DETERMINAR: []}
    for i in infractores:
        por_color[color_del_cruce(i.cruce.c_inicio, tir_por_indice)].append(i)
    culpables = por_color[EN_ROJO]
    sin_juzgar = por_color[SIN_DETERMINAR]
    comunes = dict(
        frames=frames,
        tir_por_indice=tir_por_indice,
        fases=fases,
        # SE CALCULA ACA, UNA VEZ, porque es donde se conoce la clave de la
        # camara. `_acta_de` corre una vez por infractor y no la recibe.
        # Y si esta camara no lee nunca su bloque de fases, el rojo del otro
        # carril de la misma esquina. Solo acota frames: nunca rechaza el cruce.
        techo_rojo=(techo_de_rojo(fases, fases_de_la_rafaga(clave))
                    or techo_del_otro_lado(clave)),
        config=config,
        imagenes=imagenes,
        # Para la guarda de "la chapa es de un vehiculo que sigue en su lugar".
        cajas=cajas,
        frames_url=frames_url,
        repo_camaras=repo_camaras,
        api_key=api_key,
        tamano=(ancho, alto),
        # UNO POR RAFAGA. `_acta_de` corre una vez por infractor, asi que crearlo
        # adentro dejaria pasar 8 llamadas por segundo POR VEHICULO: tres autos
        # harian 24 y el limite se pasaria justo cuando mas llamadas hay en vuelo.
        # Viaja por `comunes` porque es el unico camino que llega a los dos
        # llamadores de `_acta_de`: el de un infractor y el de varios.
        limitador=limitador_del_entorno(),
    )
    # Por el camino general cuando hay más de uno a multar, y también cuando hay
    # uno solo pero quedó algún vehículo sin poder juzgar: en los dos casos el
    # cierre en el portal es distinto.
    if len(culpables) > 1 or (culpables and sin_juzgar):
        return _varias_actas(
            culpables, comunes, sin_juzgar=len(sin_juzgar), ya_multadas=ya_multadas
        ).model_copy(update={"mano_contraria": contramano,
                             "tir_por_frame": _tir_por_frame(tir_por_indice)})

    # Sin ningun candidato en rojo el caso igual necesita un cruce del que hablar:
    # se toma el primero para que la evidencia concluya NO_INFRACCION con el frame
    # y el motivo a la vista, en vez de un veredicto mudo.
    # `sin_juzgar` antes que `infractores`: si hay uno del que no se pudo leer el
    # TIR, el veredicto tiene que hablar de ÉSE y no de otro que cruzó en amarillo.
    elegido = (culpables or sin_juzgar or infractores or [None])[0]
    return _sin_la_ya_multada(_acta_de(elegido, **comunes), ya_multadas).model_copy(
        update={"mano_contraria": contramano,
                "tir_por_frame": _tir_por_frame(tir_por_indice)}
    )



def lecturas_sin_acta(armadas, emitidas: set) -> list[dict]:
    """Las lecturas de la API de los vehiculos que NO llegaron a acta.

    A cada vehiculo se le llamo a la API de patentes, conteste lo que conteste, y
    esa respuesta es lo que despues permite revisar por que el caso salio como
    salio. Las actas emitidas se llevan las suyas adentro, asi que sin esto se
    pierde justo la respuesta de los vehiculos que NO se pudieron cargar — que es
    la poblacion que hay que mirar para saber si el criterio rechaza de mas.

    Perder ese lado es peor que no guardar nada: deja una muestra sesgada hacia
    los casos que salieron bien, que es la direccion en la que los numeros de
    este proyecto ya mintieron una vez.

    `emitidas` son los `id()` de las actas que si salieron. Se comparan por
    identidad y no por igualdad: dos actas distintas con los mismos campos son
    iguales para pydantic, y `in` descartaria una de verdad.

    Cada lectura se etiqueta con el frame en que SU vehiculo cruzo la linea. Sin
    eso, las lecturas de varios vehiculos quedan mezcladas en una sola lista y no
    hay forma de volver a separarlas: el `frame` que trae cada lectura es el de
    la imagen que se leyo, y dos vehiculos pueden haberse leido en el mismo.
    """
    return [
        {**lectura, "vehiculo": c.cruce.c_inicio}
        for c, a in armadas
        if id(a) not in emitidas
        for lectura in a.lecturas_patente
    ]


def _varias_actas(
    culpables, comunes: dict, sin_juzgar: int = 0, ya_multadas=frozenset()
) -> Veredicto:
    """Un acta por cada vehículo que se pueda multar, y ninguna por los demás.

    Cada infractor se analiza entero y por separado —sus cuatro frames, su
    patente, su recuadro— porque los cuatro números del acta salen del cruce de ESE
    vehículo. Dos autos que cruzan con dos segundos de diferencia dan dos juegos
    distintos, y cargar los de uno en el acta del otro documentaría mal las dos.

    SE MULTA A LOS QUE SE PUEDE Y NO SE ARRASTRA AL RESTO. Antes era todo o nada:
    si a una sola acta le faltaba algo, iba a revisión el caso completo y no se
    emitía ninguna. Por decisión del dueño del sistema se emiten las que salen, y
    las que no —patente ilegible, no se vio despejar la bocacalle— quedan contadas
    en `sin_acta`, que es lo que hace que el caso se cierre con `Siguiente` y
    vuelva a la cola en vez de darse por resuelto.

    `sin_juzgar` son los vehículos cuyo TIR no se pudo leer. No se multan —no
    consta que cruzaran en rojo— pero sí cuentan como pendientes, por lo mismo:
    callarse no es absolver.

    Y NO SE EMITEN DOS ACTAS CON LA MISMA PATENTE. Si el seguimiento parte un
    vehículo en dos trazas, esto se ve como dos infractores y serían dos multas a
    la misma persona por cruzar una vez. Es el error más caro que puede cometer
    esta rama. Las repetidas se descartan TODAS —no se elige una, porque no hay con
    qué elegir— y quedan como pendientes.
    """
    armadas = [(c, _acta_de(c, **comunes)) for c in culpables]

    fallidas = [
        f"el del frame {c.cruce.c_inicio} ({a.motivo})"
        for c, a in armadas
        if a.decision is not Decision.INFRACCION
    ]
    salieron = [(c, a) for c, a in armadas if a.decision is Decision.INFRACCION]

    # LAS LECTURAS DE LOS QUE NO LLEGARON A ACTA NO SE TIRAN. Ver
    # `lecturas_sin_acta`. Se calculan aca -y no despues de armar las actas-
    # porque la rama de anulacion retorna antes, y ahi importa mas que en
    # ninguna otra: el caso queda CERRADO y no vuelve a la cola, asi que estas
    # lecturas son la unica evidencia de si la anulacion estuvo bien.
    todas_las_lecturas = lecturas_sin_acta(armadas, emitidas=set())

    # LA ANULACION ES DE LA RAFAGA, NO DEL VEHICULO.
    #
    # Tres condiciones, y hacen falta las tres:
    #
    # - Ninguna acta salio. Emitir una multa y anular el mismo caso son cosas
    #   incompatibles: si aunque sea una salio, el caso se cierra con `Siguiente`
    #   y las que faltan quedan contadas en `sin_acta`, como hasta ahora.
    # - TODOS los que cruzaron en rojo fallaron con una causa que anula. Basta uno
    #   que fallo por algo nuestro -429, sin token- para que no conste que no habia
    #   nada que multar.
    # - Nadie quedo sin juzgar. Un vehiculo cuyo TIR no se pudo leer no consta que
    #   cruzara en rojo, asi que tampoco consta que el caso este cerrado.
    motivo_unico = (
        anulacion_comun([a.motivo_anulacion for _c, a in armadas])
        if armadas and all(a.decision is Decision.ANULAR for _c, a in armadas)
        else None
    )
    if not salieron and armadas and sin_juzgar == 0 and motivo_unico:
        return armadas[0][1].model_copy(
            update={
                "motivo": (
                    (f"ninguno de los {len(armadas)} vehiculos que cruzaron en "
                     f"rojo tiene la patente legible: "
                     if motivo_unico == MOTIVO_SIN_DOMINIO else
                     f"los {len(armadas)} vehiculos que cruzaron en rojo son "
                     f"oficiales: ")
                    + "; ".join(fallidas)
                ),
                "sin_acta": len(armadas),
                # Las de TODOS, no solo las del primer vehiculo: los campos de
                # arriba son una copia de la primera acta, y quedarse con sus
                # lecturas dejaba afuera las de los demas.
                "lecturas_patente": todas_las_lecturas,
            }
        )

    patentes = [a.patente for _c, a in salieron]
    repetidas = {p for p in patentes if p and patentes.count(p) > 1}
    if repetidas:
        fallidas += [
            f"el del frame {c.cruce.c_inicio} (la patente {a.patente} aparece en "
            f"más de un vehículo: probablemente el seguimiento partió uno en dos)"
            for c, a in salieron
            if a.patente in repetidas
        ]
        salieron = [(c, a) for c, a in salieron if a.patente not in repetidas]

    # LO QUE YA SE MULTÓ EN ESTA MISMA FASE NO SE VUELVE A MULTAR. La cámara
    # dispara un evento por vehículo y la ráfaga de cada uno muestra a todos, así
    # que el segundo evento de la fase trae a los que el primero ya multó. Se
    # sacan ésos y se multa al resto. NO quedan pendientes: ya tienen su acta.
    # Ver `Registro.patentes_multadas_en_la_fase`.
    ya_con_multa = sorted({a.patente for _c, a in salieron if a.patente in ya_multadas})
    salieron = [(c, a) for c, a in salieron if a.patente not in ya_multadas]

    pendientes = len(fallidas) + sin_juzgar
    cruzaron = len(culpables) + sin_juzgar
    if ya_con_multa and not salieron and not pendientes:
        return _revision(
            f"los {len(ya_con_multa)} vehiculos que cruzaron en rojo "
            f"({', '.join(ya_con_multa)}) ya tienen su multa emitida en otro evento "
            f"de esta misma fase roja: no se emite otra"
        ).model_copy(update={"lecturas_patente": todas_las_lecturas})

    emitidas = {id(a) for _c, a in salieron}
    sobrantes = lecturas_sin_acta(armadas, emitidas)

    if not salieron:
        return _revision(
            f"cruzaron la senda en rojo {cruzaron} vehiculos y no se pudo armar "
            f"ninguna acta: " + "; ".join(fallidas or ["ninguno tiene el TIR leído"])
        ).model_copy(update={"lecturas_patente": sobrantes})

    actas = [a for _c, a in salieron]
    aparte = (
        f". {', '.join(ya_con_multa)} ya tenia su multa en otro evento de esta "
        f"misma fase y no se repite"
        if ya_con_multa else ""
    )
    if pendientes:
        motivo = (
            f"{len(actas)} de {cruzaron} vehiculos con acta "
            f"(frames {[c.cruce.c_inicio for c, _a in salieron]}). "
            f"Quedaron {pendientes} sin acta: " + "; ".join(fallidas)
            + (f"; {sin_juzgar} con el TIR del cruce sin determinar" if sin_juzgar else "")
        )
    else:
        motivo = (
            f"cruzaron la senda en rojo {len(actas)} vehiculos "
            f"(frames {[c.cruce.c_inicio for c, _a in salieron]}): "
            f"{len(actas)} actas, una por cada uno"
        )

    return actas[0].model_copy(
        update={
            "motivo": motivo + aparte,
            "sin_acta": pendientes,
            # SOLO las sobrantes, no las de `actas[0]`. Los campos de arriba son
            # una copia de la primera acta —para que todo lo que ya lee un
            # veredicto siga funcionando— pero las lecturas no se pueden duplicar
            # asi: quien las junte sumaria dos veces el primer vehiculo y contaria
            # de mas. Cada acta lleva las suyas; arriba van las que no tienen acta
            # donde vivir.
            "lecturas_patente": sobrantes,
            "actas": [
                Acta(
                    formulario=a.formulario,
                    patente=a.patente,
                    patente_score=a.patente_score,
                    recuadro_patente=a.recuadro_patente,
                    lecturas_patente=a.lecturas_patente,
                    vehiculo=a.vehiculo,
                    frame_cruce=a.frame_cruce,
                    tir=a.tir,
                    pasado_foto1=a.pasado_foto1,
                )
                for a in actas
            ],
        }
    )


def _acta_de(
    elegido,
    *,
    frames,
    tir_por_indice,
    fases,
    techo_rojo=None,
    config,
    imagenes,
    frames_url,
    repo_camaras,
    api_key,
    tamano,
    limitador=None,
    cajas=None,
) -> Veredicto:
    """El veredicto de UN vehiculo: sus cuatro frames, su patente, su recuadro.

    Separada de `_analizar` para poder llamarla una vez por infractor. Cuando
    cruzan varios en rojo, cada uno necesita su propia acta con sus propios
    `foto1`, `foto2`, `fotoVideoDesde` y `fotoVideoHasta`: los frames salen del
    cruce de ESE vehiculo, no de la rafaga, asi que dos infractores de la misma
    rafaga dan cuatro numeros distintos cada uno.

    `elegido` puede ser None: una rafaga donde nadie cruzo igual necesita un
    veredicto con el motivo a la vista, no un veredicto mudo.
    """
    # UNA sola referencia al vehículo del caso, y de acá salen todas. Estuvieron
    # separadas —la patente se leía de `elegido` y el recuadro se calculaba sobre
    # `infractores[0]`— y con eso el recorte del acta apuntaba a OTRO vehículo
    # cada vez que alguien cruzaba antes en amarillo, porque `infractores` va
    # ordenado por frame de cruce y el primero no es el culpable.
    traza_del_caso = elegido.traza if elegido is not None else None
    cruce, visibilidad, salida_confirmada = (
        (elegido.cruce, elegido.visibilidad, elegido.salida_confirmada)
        if elegido is not None
        else (None, None, True)
    )
    sin_salida = getattr(elegido, "sin_salida", None) if elegido is not None else None

    # El tercer guard del overlay, acá y no arriba: recién ahora se sabe cuál es el
    # frame del cruce, que es el único TIR que sostiene la multa.
    if cruce is not None and cruce.c_inicio in tir_por_indice:
        guarda = _tir_del_cruce_imposible(tir_por_indice[cruce.c_inicio], fases)
        if guarda is not None:
            return _revision(guarda)

    resultado = seleccionar_evidencia(
        frames=frames,
        cruce=cruce,
        visibilidad=visibilidad or Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=config.margen_acta,
        margen_video=config.margen_video,
        salida_confirmada=salida_confirmada,
        sin_salida=sin_salida.motivo() if sin_salida is not None else "",
        margen_lampara=config.margen_lampara,
        margen_fin_rojo=config.margen_fin_rojo,
        correr_al_margen=config.correr_al_margen,
        foto1_estricta=config.foto1_estricta,
        # Ver `techo_de_rojo`: es el confirmado si es plausible, y si no lo que
        # leyo esta misma rafaga. NO es la misma cota que usa
        # `_tir_del_cruce_imposible`, que sigue exigiendo confirmacion.
        techo_tir=techo_rojo,
    )

    veredicto = Veredicto(
        decision=resultado.decision, motivo=resultado.motivo,
        sin_salida=None if sin_salida is None else asdict(sin_salida),
    )
    if resultado.evidencia is None:
        return veredicto

    ev = resultado.evidencia
    camara = frames_url[0].camara
    # Una revisión que ya trae evidencia calculada la entrega. Hoy la única que
    # llega acá es la de salida sin confirmar, que trae `foto1` y el inicio del
    # video: el operador elige los otros dos y no los cuatro.
    if resultado.decision is not Decision.INFRACCION:
        return con_formulario(veredicto, ev, camara)

    # El veredicto se apoya en el TIR del frame donde el frente cruzó la línea. Si
    # ese frame quedó sin TIR determinado, no hay con qué afirmar que cruzó en rojo.
    if cruce.c_inicio not in tir_por_indice:
        return con_formulario(
            _revision(
                f"no se pudo determinar el TIR del frame donde el vehículo cruzó "
                f"la línea (frame {cruce.c_inicio})"
            ),
            ev, camara,
        )

    # EL RELOJ DE LA RAFAGA, CONFIRMADO POR OTRO LECTOR sobre los frames que van
    # al acta. Antes de la patente, que gasta cuota. Ver `_tir_del_acta_desmentido`.
    desmentido = _tir_del_acta_desmentido(
        imagenes, tir_por_indice,
        {"fotoVideoDesde": ev.video_desde, "foto1": ev.foto1, "cruce": cruce.c_inicio,
         "foto2": ev.foto2, "fotoVideoHasta": ev.video_hasta},
    )
    if desmentido is not None:
        return con_formulario(_revision(desmentido), ev, camara)

    # Antes de la patente, que gasta cuota de PlateRecognizer: una ambulancia no se
    # multa nunca, vaya o no a un llamado, y leerle el dominio no aporta nada. El
    # vocabulario sale del directorio de datos para poder sumar una fuerza sin
    # tocar codigo.
    marca = detectar_emergencia(
        imagenes,
        traza_del_caso,
        cargar_vocabulario(repo_camaras.ruta.parent / "vocabulario_emergencia.json"),
    )
    if marca:
        return con_formulario(veredicto_por_emergencia(marca), ev, camara)

    # La chapa se ubica ANTES de leerla. Mandar el frame entero a leer no falla
    # poco, falla mal: en una ráfaga del dataset devolvió `KGY604` con 0.99 de
    # confianza mientras el otro lector decía `GOS421` — no era una patente mal
    # leída, era la de otro auto. Un score alto no protege de eso, porque la
    # lectura es buena y lo que está mal es de quién.
    with httpx.Client() as client:
        dominio = leer_dominio(
            imagenes,
            traza_del_caso,
            api_key=api_key,
            detector=detector_del_entorno(),
            client=client,
            preferido=ev.foto1,
            limitador=limitador,
        )
    # LA CHAPA TIENE QUE SER DEL QUE CRUZO. Si el vehiculo del que se leyo sigue
    # en el mismo lugar cuando el "infractor" ya despejo, la traza cosio dos
    # vehiculos y el acta iria contra el que estaba parado.
    if vehiculo_de_la_chapa_sigue_ahi(traza_del_caso, dominio.frame, cajas, cruce.c_fin):
        return con_formulario(
            _revision(
                f"la chapa {dominio.texto or ''} se leyo en el frame {dominio.frame} "
                f"sobre un vehiculo que sigue en el mismo lugar en el frame "
                f"{cruce.c_fin}, cuando el que cruzo ya despejo: el seguimiento "
                f"parece haber mezclado dos vehiculos"
            ),
            ev, camara,
        )
    # EL PADRÓN DE OFICIALES, con la patente ya leída y confiable. Cubre lo que el
    # lector de inscripciones no puede: la rotulación ilegible. Ver `oficiales.py`.
    ficha = (
        PadronOficiales(repo_camaras.ruta.parent / NOMBRE_DEL_PADRON).contiene(dominio.texto)
        if dominio.confiable else None
    )
    if ficha is not None:
        return con_formulario(
            Veredicto(
                decision=Decision.ANULAR,
                motivo=(
                    f"el dominio {dominio.texto} está en el padrón de vehículos "
                    f"oficiales ({ficha.get('nota', 'sin nota')}; desde "
                    f"{ficha.get('desde', '?')}): no se multa"
                ),
                motivo_anulacion=MOTIVO_VEHICULO_OFICIAL,
                patente=dominio.texto,
                patente_score=dominio.score,
            ),
            ev, camara,
        )
    if not dominio.confiable:
        decision = decision_por_causa(dominio.causa)
        veredicto = veredicto.model_copy(
            update={
                "decision": decision,
                "motivo": dominio.motivo,
                "motivo_anulacion": (
                    MOTIVO_SIN_DOMINIO if decision is Decision.ANULAR else None
                ),
            }
        )

    return veredicto.model_copy(
        update={
            "frame_cruce": cruce.c_inicio,
            "tir": tir_por_indice[cruce.c_inicio],
            "patente": dominio.texto,
            "patente_score": dominio.score,
            "patente_valida": dominio.confiable,
            "lecturas_patente": lecturas_a_json(dominio.lecturas),
            "calidad_foto1": ev.calidad_foto1.value,
            "pasado_foto1": (
                None if elegido is None or ev.foto1 not in elegido.pasada
                else round(elegido.pasada[ev.foto1], 2)
            ),
            "recuadro_patente": _recuadro_de_chapa(
                dominio, traza_del_caso, ev, tamano
            ),
            "vehiculo": _cajas_del_vehiculo(traza_del_caso),
            "formulario": Formulario(
                dominio=dominio.texto,
                camara=camara,
                foto1=ev.foto1,
                foto2=ev.foto2,
                fotoVideoDesde=ev.video_desde,
                fotoVideoHasta=ev.video_hasta,
            ),
        }
    )
