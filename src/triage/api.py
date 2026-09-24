"""Endpoint local. No sabe nada del sitio web: recibe URLs, devuelve veredictos."""

import logging
import os
import time
from dataclasses import asdict, replace
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from triage.archivo import guardar_caso, limpiar_viejos
from triage.camaras import (
    CamaraNoCalibrada,
    ConfigCamara,
    LineaDetencion,
    RepositorioCamaras,
    clave_camara,
)
from triage.oficiales import NOMBRE_DEL_ARCHIVO, PadronOficiales, normalizar
from triage.overlay_rafaga import leer_overlay_rafaga
from triage.registro import Registro, es_ciego
from triage.veredicto import analizar_rafaga


class PedidoAnalisis(BaseModel):
    evento_id: str
    urls: list[str]


class PedidoDecision(BaseModel):
    fila_id: int
    decision_humana: str


class PedidoCalibracion(BaseModel):
    """Los dos puntos de la línea de detención de una cámara.

    Se identifica la cámara por `clave` o por `url` de cualquiera de sus frames.
    La segunda existe para que la extensión no tenga que reimplementar en
    JavaScript las reglas de `clave_camara`: mantener la misma lógica en dos
    lenguajes es la clase de duplicación que se desincroniza en silencio, y acá el
    resultado sería calibrar una cámara y aplicarle la línea a otra.
    """

    clave: str | None = None
    url: str | None = None
    x1: int
    y1: int
    x2: int
    y2: int
    # Polilínea por donde el vehículo despeja la bocacalle: N puntos, N−1 tramos.
    # Opcional para que una calibración vieja, que solo mandaba la línea de
    # detención, siga siendo un pedido válido.
    salida: list[tuple[int, int]] = []
    margen_acta: int = 0
    margen_video: int = 5


class PedidoZoomSemaforo(BaseModel):
    """El rectangulo del semaforo de una camara, para ampliarlo en la mesa.

    Por `url` de cualquier frame, como `/calibrar`: la identidad de la camara se
    deriva en un solo lugar.
    """

    url: str
    x1: int
    y1: int
    x2: int
    y2: int


class Cambio(BaseModel):
    """Un campo que la persona cambio en la mesa: lo del bot y lo que quedo."""

    campo: str
    bot: Any = None
    final: Any = None


class PedidoCorreccion(BaseModel):
    fila_id: int
    acta: int = 0
    cambios: list[Cambio]


class PedidoOficial(BaseModel):
    dominio: str
    nota: str


log = logging.getLogger("triage")

# Cada cuantos casos se saltea uno "ciego" -analizado y registrado, pero sin
# mostrarle nada al operador-. 0 lo apaga, que es como esta hoy.
ciego_cada = int(os.environ.get("TRIAGE_CIEGO_CADA", "0"))


def crear_app(directorio_datos: Path, api_key: str, archivar: bool = True) -> FastAPI:
    app = FastAPI(title="Triage de multas — servicio local")

    # La extensión corre en el contexto del sitio, así que necesita CORS.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://sitve.com", "https://vial-argentina.com.ar"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    # Una pasada al arrancar, no por caso: borrar es una recorrida del directorio
    # entero y no tiene por que costarle tiempo a un analisis.
    borrados = limpiar_viejos(Path(directorio_datos) / "casos")
    if borrados:
        log.info("archivo: %s casos de mas de 30 dias borrados", borrados)

    repo = RepositorioCamaras(Path(directorio_datos) / "camaras.json")
    registro = Registro(Path(directorio_datos) / "registro.db")
    @app.get("/salud")
    def salud() -> dict:
        """Estado del servicio, incluido el motor de ejecucion del OCR.

        Interesa saber si `DmlExecutionProvider` esta disponible: sin el, ONNX
        Runtime cae a CPU y la lectura del overlay pasa de 0.3 a 4 segundos por
        frame. Se consulta sin construir el motor, que tarda varios segundos.
        """
        import onnxruntime

        return {"estado": "ok", "proveedores_ocr": onnxruntime.get_available_providers()}

    @app.post("/analizar")
    def analizar(pedido: PedidoAnalisis) -> dict:
        """Analiza la ráfaga y deja el veredicto registrado.

        La fila es del EVENTO, no de esta llamada: como el análisis arranca solo,
        el mismo caso se analiza de nuevo con cada F5, cada vuelta atrás y cada
        recarga después de calibrar la cámara. Reanalizar devuelve el mismo
        `fila_id`, así que una decisión ya anotada sigue apuntando adonde
        apuntaba y las métricas se cuentan sobre casos, no sobre visitas.
        """
        arranque = time.perf_counter()
        veredicto = analizar_rafaga(
            urls=pedido.urls,
            repo_camaras=repo,
            api_key=api_key,
            # Se archiva TODO caso, tambien los que el motor descarta. Son
            # justamente esos los que despues no se pueden revisar: la rafaga vive
            # en URLs con token que vencen en horas, asi que si no se guarda
            # ahora, no queda nada.
            # Frena la multa cuya patente ya se emitio hace poco: el mismo cruce
            # visto por la otra camara de la esquina, o el mismo caso que volvio a
            # la cola. Va a revision, no se descarta.
            ya_multadas=registro.patentes_multadas,
            # Y el control exacto: lo que ya se multo en ESTA fase roja no se
            # vuelve a multar. La camara dispara un evento por vehiculo y cada
            # rafaga muestra a todos, asi que el segundo evento repite al primero:
            # el 21/09 salieron cuatro patentes multadas dos veces por eso.
            multadas_en_la_fase=(
                lambda: registro.patentes_multadas_en_la_fase(pedido.evento_id)
            ),
            # Apagable con `TRIAGE_ARCHIVAR=0`. Apagado, el veredicto y el registro
            # no cambian, pero se pierde lo de arriba: un descarte equivocado ya no
            # deja imagenes con que encontrarlo despues.
            archivador=(
                (lambda crudos, imagenes, v: guardar_caso(
                    directorio_datos / "casos", pedido.evento_id, crudos, imagenes, v
                ))
                if archivar else None
            ),
        )
        # El log es la unica ventana a por que un caso salio como salio: sin esto,
        # "me da puro revision" no se puede diagnosticar sin reproducir a mano.
        # Va con el tiempo porque es tambien la unica medicion de donde se va.
        log.info(
            "%s  %.1fs  %s  %s",
            pedido.evento_id[-28:],
            time.perf_counter() - arranque,
            veredicto.decision.value,
            veredicto.motivo,
        )
        # El muestreo ciego esta APAGADO por defecto. Se apago a pedido del
        # operador cuando el asistente paso a saltear solo los casos que no son
        # infraccion: con las dos cosas juntas el no interviene en ningun caso, y
        # un caso ciego -que no le muestra nada- solo lo frenaria.
        #
        # Lo que se pierde conviene tenerlo escrito. Era la unica medicion del
        # acierto del motor no contaminada por haberle mostrado antes su opinion,
        # y con el salteo automatico encima no queda NINGUN mecanismo que pueda
        # revelar un falso negativo: una infraccion real que el motor descarta se
        # va sin que nadie se entere. La red que queda es el archivo de casos, que
        # es pasiva: solo sirve si alguien la mira.
        #
        # Se enciende con `TRIAGE_CIEGO_CADA=10` y vuelve a ser 1 de cada 10.
        ciego = es_ciego(pedido.evento_id, ciego_cada) if ciego_cada else False
        fila_id = registro.registrar_veredicto(pedido.evento_id, veredicto, ciego)
        return {
            "fila_id": fila_id,
            "ciego": ciego,
            "veredicto": veredicto.model_dump(mode="json"),
        }

    @app.post("/rafaga")
    def rafaga(pedido: PedidoAnalisis) -> dict:
        """Escalón 1: tira de frames con TIR, sin detección de vehículos."""
        return leer_overlay_rafaga(pedido.urls).model_dump(mode="json")

    @app.post("/decision")
    def decision(pedido: PedidoDecision) -> dict:
        registro.registrar_decision(pedido.fila_id, pedido.decision_humana)
        return {"estado": "ok"}

    @app.post("/correccion")
    def correccion(pedido: PedidoCorreccion) -> dict:
        """Lo que una persona cambio en la mesa de revision antes de decidir."""
        registro.registrar_correcciones(
            pedido.fila_id, pedido.acta, [c.model_dump() for c in pedido.cambios]
        )
        return {"estado": "ok"}

    @app.post("/oficiales")
    def oficiales(pedido: PedidoOficial) -> dict:
        """Suma un dominio al padron de oficiales desde la mesa de revision.

        Respeta la regla del padron: no se alimenta de lecturas automaticas de
        rotulacion. Lo decide una persona mirando la foto, que ademas confirmo el
        dominio que entra.
        """
        padron = PadronOficiales(Path(directorio_datos) / NOMBRE_DEL_ARCHIVO)
        try:
            ficha = padron.agregar(pedido.dominio, nota=pedido.nota, fuente="revision")
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"estado": "ok", "dominio": normalizar(pedido.dominio), **ficha}

    @app.get("/camara")
    def camara(url: str) -> dict:
        """Identidad de la camara de esa URL, si ya tiene linea, y su geometria.

        Es lo que habilita la calibracion perezosa: la extension pregunta antes de
        analizar y, si falta, pide los clics en el momento. La geometria -linea,
        salida y semaforo- es para la mesa de revision, que la dibuja sobre las
        fotos.
        """
        clave = clave_camara(url)
        try:
            config = repo.obtener(clave)
        except CamaraNoCalibrada:
            return {"clave": clave, "calibrada": False}
        return {
            "clave": clave,
            "calibrada": True,
            "linea": asdict(config.linea),
            "salida": [list(p) for p in config.salida],
            "zoom_semaforo": list(config.zoom_semaforo) if config.zoom_semaforo else None,
        }

    @app.post("/camara/semaforo")
    def zoom_semaforo(pedido: PedidoZoomSemaforo) -> dict:
        """Guarda donde esta el semaforo de la camara, sin tocar nada mas.

        Mismo cuidado que `/calibrar`: se reemplaza UN campo sobre la config que ya
        estaba, porque `guardar` escribe la entrada entera y un default pisaria los
        margenes medidos.
        """
        clave = clave_camara(pedido.url)
        try:
            previa = repo.obtener(clave)
        except CamaraNoCalibrada:
            raise HTTPException(404, f"la camara '{clave}' no esta calibrada")
        x1, x2 = sorted((pedido.x1, pedido.x2))
        y1, y2 = sorted((pedido.y1, pedido.y2))
        if x2 - x1 < 4 or y2 - y1 < 4:
            raise HTTPException(422, "el rectangulo del semaforo esta vacio")
        repo.guardar(replace(previa, zoom_semaforo=(x1, y1, x2, y2)))
        return {"estado": "ok", "clave": clave}

    @app.post("/calibrar")
    def calibrar(pedido: PedidoCalibracion) -> dict:
        clave = pedido.clave or (clave_camara(pedido.url) if pedido.url else None)
        if not clave:
            raise HTTPException(422, "hay que indicar `clave` o `url` de la cámara")
        linea = LineaDetencion(pedido.x1, pedido.y1, pedido.x2, pedido.y2)
        salida = tuple((int(x), int(y)) for x, y in pedido.salida)

        # RECALIBRAR ES REMARCAR LAS LINEAS, NO REINICIAR LA CAMARA.
        #
        # `guardar` escribe la entrada entera y este endpoint solo arma cuatro
        # campos, asi que todo lo demas volvia a su default. Entre eso viaja
        # `margen_lampara`, que NO es una preferencia sino una MEDICION: cuanto
        # tarda la lampara de esa esquina en cambiar despues de que el contador del
        # overlay arranca el rojo. Perderla al mover una linea hace que vuelvan a
        # salir actas con el semaforo en amarillo, que es exactamente lo que el
        # margen existe para evitar — y sin que nadie se entere, porque la linea
        # nueva si quedo bien.
        #
        # Los margenes que el pedido trae EXPLICITAMENTE si mandan. Se mira
        # `model_fields_set` y no el valor, porque el default de pydantic es
        # indistinguible de un valor enviado a proposito.
        try:
            previa = repo.obtener(clave)
        except CamaraNoCalibrada:
            previa = None

        if previa is None:
            config = ConfigCamara(
                clave=clave, linea=linea, salida=salida,
                margen_acta=pedido.margen_acta,
                margen_video=pedido.margen_video,
            )
        else:
            cambios = {"linea": linea, "salida": salida}
            for campo in ("margen_acta", "margen_video"):
                if campo in pedido.model_fields_set:
                    cambios[campo] = getattr(pedido, campo)
            config = replace(previa, **cambios)

        repo.guardar(config)
        return {"estado": "ok", "clave": clave}

    @app.get("/metricas")
    def metricas() -> dict:
        return registro.metricas()

    return app
