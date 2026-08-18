"""Endpoint local. No sabe nada del sitio web: recibe URLs, devuelve veredictos."""

import logging
import time
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from triage.camaras import (
    CamaraNoCalibrada,
    ConfigCamara,
    LineaDetencion,
    RepositorioCamaras,
    clave_camara,
)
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


log = logging.getLogger("triage")


def crear_app(directorio_datos: Path, api_key: str) -> FastAPI:
    app = FastAPI(title="Triage de multas — servicio local")

    # La extensión corre en el contexto del sitio, así que necesita CORS.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://sitve.com", "https://vial-argentina.com.ar"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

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
        ciego = es_ciego(pedido.evento_id)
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

    @app.get("/camara")
    def camara(url: str) -> dict:
        """Identidad de la cámara de esa URL y si ya tiene línea de detención.

        Es lo que habilita la calibración perezosa: la extensión pregunta antes de
        analizar y, si falta, pide los dos clics en el momento.
        """
        clave = clave_camara(url)
        try:
            repo.obtener(clave)
            return {"clave": clave, "calibrada": True}
        except CamaraNoCalibrada:
            return {"clave": clave, "calibrada": False}

    @app.post("/calibrar")
    def calibrar(pedido: PedidoCalibracion) -> dict:
        clave = pedido.clave or (clave_camara(pedido.url) if pedido.url else None)
        if not clave:
            raise HTTPException(422, "hay que indicar `clave` o `url` de la cámara")
        repo.guardar(
            ConfigCamara(
                clave=clave,
                linea=LineaDetencion(pedido.x1, pedido.y1, pedido.x2, pedido.y2),
                salida=tuple((int(x), int(y)) for x, y in pedido.salida),
                margen_acta=pedido.margen_acta,
                margen_video=pedido.margen_video,
            )
        )
        return {"estado": "ok", "clave": clave}

    @app.get("/metricas")
    def metricas() -> dict:
        return registro.metricas()

    return app
