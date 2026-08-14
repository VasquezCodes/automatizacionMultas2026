"""Endpoint local. No sabe nada del sitio web: recibe URLs, devuelve veredictos."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from triage.camaras import ConfigCamara, LineaDetencion, RepositorioCamaras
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
    clave: str
    x1: int
    y1: int
    x2: int
    y2: int
    tolerancia_px: int = 15
    margen_acta: int = 3
    margen_video: int = 5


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
        veredicto = analizar_rafaga(
            urls=pedido.urls,
            repo_camaras=repo,
            api_key=api_key,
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

    @app.post("/calibrar")
    def calibrar(pedido: PedidoCalibracion) -> dict:
        repo.guardar(
            ConfigCamara(
                clave=pedido.clave,
                linea=LineaDetencion(pedido.x1, pedido.y1, pedido.x2, pedido.y2),
                tolerancia_px=pedido.tolerancia_px,
                margen_acta=pedido.margen_acta,
                margen_video=pedido.margen_video,
            )
        )
        return {"estado": "ok", "clave": pedido.clave}

    @app.get("/metricas")
    def metricas() -> dict:
        return registro.metricas()

    return app
