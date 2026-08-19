"""Orquestación: de una lista de URLs a un veredicto.

Regla global: TODO error termina en REVISION. Nunca en un veredicto por defecto.
"""

from collections import Counter, defaultdict

import cv2
import httpx
import numpy as np
from pydantic import BaseModel

from triage.camaras import CamaraNoCalibrada, RepositorioCamaras, clave_camara
from triage.cruce import analizar_cruces
from triage.descarga import FrameNoDisponible, SASVencido, descargar_rafaga
from triage.dominio import Decision, EstadoSemaforo, Frame, Visibilidad
from triage.emergencia import (
    cargar_vocabulario,
    detectar as detectar_emergencia,
    motivo as motivo_emergencia,
)
import logging
import threading
from triage.asociacion import asociar
from triage.chapa import detector_del_entorno, recuadro_en
from triage.evidencia import seleccionar_evidencia
from triage.overlay.ocr import leer_fases
from triage.overlay.serie import (
    LecturaFrame,
    RafagaIlegible,
    leer_rafaga,
    ordenar_temporalmente,
)
from triage.lector_dominio import leer_dominio
from triage.rafaga import es_multicarril, parsear_rafaga
from triage.vehiculos import detectar_cajas

# Tolerancia de la guarda de coherencia, en segundos. El overlay tiene resolución
# de décimas, así que una diferencia mayor no es redondeo: es una lectura mala.
TOLERANCIA_COHERENCIA = 0.05

# Cuanto tiene que juntar el valor ganador para que la duracion de una fase se
# de por buena, y sobre cuantos frames se vota. Ver `fases_consensuadas`.
UMBRAL_CONSENSO_FASES = 0.6

# Piso de plausibilidad para la duracion del rojo, en segundos. Las medidas
# reales van de 75 a 88; por debajo de esto es una lectura equivocada.
DURACION_MINIMA_DE_ROJO = 20
FRAMES_PARA_FASES = 6


class Formulario(BaseModel):
    dominio: str | None = None
    camara: str | None = None
    foto1: int | None = None
    foto2: int | None = None
    fotoVideoDesde: int | None = None
    fotoVideoHasta: int | None = None


class Veredicto(BaseModel):
    decision: Decision
    motivo: str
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
    # Donde cae la chapa y en que frame: `{"frame": 12, "caja": [x1,y1,x2,y2]}`,
    # en pixeles del cuadro original. El portal pide recortar la chapa a mano y
    # esta es la misma posicion con la que el motor la leyo.
    #
    # El frame es el de la LECTURA y no una foto del acta: la ventana es relativa
    # a la caja del vehiculo, y aplicarla en un frame lejano la corre de lugar
    # -medido, cayo sobre el costado del vehiculo en vez de la chapa-.
    recuadro_patente: dict = {}
    formulario: Formulario = Formulario()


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


def cruzo_en_rojo(indice_cruce: int, tir_por_indice: dict[int, float]) -> bool:
    """Si el vehiculo que cruzo en ese frame lo hizo con el rojo ya iniciado.

    TIR 0.0 es el contador clavado mientras no hay rojo: cruzo en amarillo y no
    corresponde multa. Un frame sin TIR determinado cuenta como candidato, porque
    callarse no es absolver: descartarlo dejaria pasar a otro vehiculo como unico
    infractor y se emitiria un acta sin que nadie mire la duda.
    """
    tir = tir_por_indice.get(indice_cruce)
    return tir is None or tir > 0


def _revision(motivo: str) -> Veredicto:
    return Veredicto(decision=Decision.REVISION, motivo=motivo)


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


_fases_por_camara: dict[str, dict[str, int]] = {}
_candado_fases = threading.Lock()


def olvidar_fases(camara: str) -> None:
    """Descarta las fases guardadas de una camara. Para tests y recalibraciones."""
    with _candado_fases:
        _fases_por_camara.pop(camara, None)


def fases_consensuadas(
    imagenes: dict[int, np.ndarray], camara: str | None = None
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
            guardadas = _fases_por_camara.get(camara)
        if guardadas:
            return guardadas

    votos: dict[str, Counter] = defaultdict(Counter)
    for indice in sorted(imagenes)[:FRAMES_PARA_FASES]:
        for fase, segundos in leer_fases(imagenes[indice]).items():
            votos[fase][segundos] += 1

    acordadas: dict[str, int] = {}
    for fase, cuenta in votos.items():
        valor, apoyo = cuenta.most_common(1)[0]
        if apoyo >= UMBRAL_CONSENSO_FASES * sum(cuenta.values()):
            acordadas[fase] = valor
    if camara is not None and acordadas:
        with _candado_fases:
            _fases_por_camara[camara] = acordadas
    return acordadas


def _tir_imposible(lecturas: list[LecturaFrame], fases: dict[str, int]) -> str | None:
    """El TIR no puede superar la duración de la fase roja de esa esquina.

    Tercera verificación independiente del overlay, después del invariante
    `timestamp − TIR` y del cruce de órdenes. Solo se aplica cuando la ráfaga
    acordó una duración de rojo; si no la acordó, no se concluye nada.
    """
    rojo = fases.get("rojo")
    # Una fase roja de pocos segundos no existe: las medidas van de 75 a 88. Un
    # valor asi es una lectura mala, y creerle haria que TODO frame la supere y
    # que la rafaga entera se vaya a revision.
    if rojo is None or rojo < DURACION_MINIMA_DE_ROJO:
        return None
    excedidos = [f"frame {l.indice} (TIR {l.tir})" for l in lecturas if l.tir > rojo]
    if not excedidos:
        return None
    return (
        f"el TIR supera la duración de la fase roja de esta esquina ({rojo}s) en: "
        + ", ".join(excedidos)
    )


def analizar_rafaga(
    urls: list[str],
    repo_camaras: RepositorioCamaras,
    api_key: str,
    archivador=None,
) -> Veredicto:
    """El veredicto de una ráfaga.

    `archivador` recibe `(crudos, imagenes, veredicto)` y deja el caso guardado.
    Se le llama SIEMPRE, también cuando la ráfaga ni se pudo bajar: ahí las
    imágenes van vacías pero el veredicto queda, y es lo único que después explica
    por qué ese caso no se resolvió. Es opcional y no puede cambiar el veredicto:
    guardar es una consecuencia del análisis, no parte de él.
    """
    vistas: dict = {}
    veredicto = _con_la_rafaga(urls, repo_camaras, api_key, vistas)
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
    return _analizar(imagenes, frames_url, config, repo_camaras, api_key, clave)


def _analizar(
    imagenes, frames_url, config, repo_camaras, api_key, clave=None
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

    fases = fases_consensuadas(imagenes, clave)
    for guarda in (
        _incoherencia(lecturas),
        _orden_discrepante(lecturas),
        _tir_imposible(lecturas, fases),
    ):
        if guarda is not None:
            return _revision(guarda)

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
    _log_seguimiento(imagenes, cajas, infractores)
    # Contar los que CRUZARON no es contar los que INFRINGIERON. La rafaga
    # arranca antes del rojo, asi que es normal que uno cruce legal en amarillo y
    # otro cruce en rojo despues. Medido sobre las 20 rafagas del dataset del
    # 14/08: contandolos juntos salian 6 a revision por multiples vehiculos; de
    # esas, 2 tenian una sola infraccion y la otra habia cruzado en amarillo.
    # Las 4 restantes tienen dos infractores de verdad y siguen yendo a revision.
    culpables = [i for i in infractores if cruzo_en_rojo(i.cruce.c_inicio, tir_por_indice)]
    if len(culpables) > 1:
        # Cada uno tendria su propia acta y su propia patente. El servicio todavia
        # devuelve un veredicto por rafaga, asi que emitir uno solo seria elegir a
        # cual de los dos multar. Va a revision hasta que la respuesta sea una lista.
        return _revision(
            f"cruzaron la senda en rojo {len(culpables)} vehiculos "
            f"(frames {[i.cruce.c_inicio for i in culpables]}): "
            f"cada uno necesita su propia acta"
        )

    # Sin ningun candidato en rojo el caso igual necesita un cruce del que hablar:
    # se toma el primero para que la evidencia concluya NO_INFRACCION con el frame
    # y el motivo a la vista, en vez de un veredicto mudo.
    elegido = (culpables or infractores or [None])[0]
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
    resultado = seleccionar_evidencia(
        frames=frames,
        cruce=cruce,
        visibilidad=visibilidad or Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=config.margen_acta,
        margen_video=config.margen_video,
        salida_confirmada=salida_confirmada,
        margen_foto1=config.margen_foto1,
    )

    veredicto = Veredicto(decision=resultado.decision, motivo=resultado.motivo)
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
        return con_formulario(_revision(motivo_emergencia(marca)), ev, camara)

    if not api_key:
        return con_formulario(
            _revision(
                "falta el token de PlateRecognizer (variable "
                "PLATE_RECOGNIZER_TOKEN): el overlay se leyó bien, pero no se "
                "puede reconocer la patente"
            ),
            ev, camara,
        )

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
        )
    if not dominio.confiable:
        veredicto = veredicto.model_copy(
            update={"decision": Decision.REVISION, "motivo": dominio.motivo}
        )

    return veredicto.model_copy(
        update={
            "frame_cruce": cruce.c_inicio,
            "tir": tir_por_indice[cruce.c_inicio],
            "patente": dominio.texto,
            "patente_score": dominio.score,
            "patente_valida": dominio.confiable,
            "calidad_foto1": ev.calidad_foto1.value,
            "recuadro_patente": _recuadro_de_chapa(
                dominio, traza_del_caso, ev, (ancho, alto)
            ),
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
