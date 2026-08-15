"""Marca la linea de detencion de una camara sobre una rafaga guardada en disco.

    uv run python scripts/calibrar_local.py img/rafagas_completas/000001

Abre el navegador, se marcan DOS CLICS en los extremos de la linea y se aprieta
Guardar. El script guarda en el mismo repositorio de camaras que usa el servicio
—asi que lo calibrado aca sirve en produccion— y termina solo.

Levanta un servidor propio en vez de escribir un HTML suelto por dos razones: una
pagina abierta con `file://` no puede mandar nada de vuelta, y embeber los frames
en base64 daba un archivo de 11 MB. Asi los frames se sirven a demanda.

Por que en el navegador y no en una ventana de OpenCV: el proyecto usa
`opencv-python-headless`, que no trae interfaz grafica, y cambiarla afectaria la
dependencia del servicio, que no la necesita. Ademas el navegador deja hacer zoom,
que ayuda a marcar con precision una linea pintada y gastada.

En produccion esto lo hace el boton "Calibrar linea" de la extension.
"""

import argparse
import glob
import json
import sys
import threading
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from triage.camaras import (  # noqa: E402
    ConfigCamara,
    LineaDetencion,
    RepositorioCamaras,
    clave_camara,
)

FRAMES_A_MOSTRAR = 6

PAGINA = """<!doctype html>
<meta charset="utf-8">
<title>Calibrar linea de detencion</title>
<style>
  body {{ margin: 0; background: #111827; color: #e5e7eb;
         font: 15px/1.5 system-ui, sans-serif; }}
  #barra {{ padding: 10px 14px; display: flex; gap: 10px; align-items: center;
            flex-wrap: wrap; border-bottom: 1px solid #374151; }}
  canvas {{ cursor: crosshair; max-width: 100%; display: block; }}
  button {{ padding: 7px 14px; border: 0; border-radius: 5px; background: #374151;
            color: #fff; font: 600 14px system-ui; cursor: pointer; }}
  #guardar {{ background: #0e7490; }}
  #guardar:disabled {{ background: #374151; color: #6b7280; cursor: default; }}
  .ayuda {{ color: #9ca3af; }}
  b {{ color: #fbbf24; }}
</style>
<div id="barra">
  <b>{clave}</b>
  <button onclick="cambiar(-1)">&lt; frame</button>
  <span id="cual" class="ayuda"></span>
  <button onclick="cambiar(1)">frame &gt;</button>
  <button onclick="puntos=[];pintar()">Volver a marcar</button>
  <button id="guardar" disabled onclick="guardar()">Guardar y salir</button>
  <span class="ayuda" id="estado">dos clics en los extremos de la linea</span>
</div>
<canvas id="lienzo"></canvas>
<script>
const TOTAL = {total};
let i = Math.floor(TOTAL / 2), puntos = [], img = new Image(), escala = 1;
const lienzo = document.getElementById("lienzo"), ctx = lienzo.getContext("2d");

function cargar() {{
  img = new Image();
  img.onload = () => {{
    // La imagen se reduce para entrar en pantalla; los clics quedan en pixeles de
    // pantalla y hay que devolverlos a pixeles de la imagen original antes de
    // guardar, porque la linea vive en las coordenadas de la imagen.
    escala = Math.min((window.innerWidth - 4) / img.naturalWidth, 1);
    lienzo.width = Math.round(img.naturalWidth * escala);
    lienzo.height = Math.round(img.naturalHeight * escala);
    pintar();
  }};
  img.src = "/frame/" + i;
  document.getElementById("cual").textContent = `frame ${{i + 1}} / ${{TOTAL}}`;
}}

function pintar() {{
  ctx.drawImage(img, 0, 0, lienzo.width, lienzo.height);
  ctx.lineWidth = 2; ctx.strokeStyle = "#22d3ee"; ctx.fillStyle = "#22d3ee";
  for (const p of puntos) {{ ctx.beginPath(); ctx.arc(p.x, p.y, 5, 0, 7); ctx.fill(); }}
  if (puntos.length === 2) {{
    ctx.beginPath(); ctx.moveTo(puntos[0].x, puntos[0].y);
    ctx.lineTo(puntos[1].x, puntos[1].y); ctx.stroke();
  }}
  document.getElementById("guardar").disabled = puntos.length !== 2;
  document.getElementById("estado").textContent = puntos.length === 2
    ? "listo para guardar" : `faltan ${{2 - puntos.length}} punto(s)`;
}}

lienzo.addEventListener("click", (ev) => {{
  const caja = lienzo.getBoundingClientRect();
  if (puntos.length === 2) puntos = [];
  // El canvas puede mostrarse a otro tamano que su resolucion interna
  // (max-width), asi que hay que corregir tambien por esa relacion.
  puntos.push({{
    x: (ev.clientX - caja.left) * (lienzo.width / caja.width),
    y: (ev.clientY - caja.top) * (lienzo.height / caja.height)
  }});
  pintar();
}});

function cambiar(d) {{ i = (i + d + TOTAL) % TOTAL; cargar(); }}

async function guardar() {{
  const orig = puntos.map(p => [Math.round(p.x / escala), Math.round(p.y / escala)]);
  const r = await fetch("/guardar", {{
    method: "POST", headers: {{"content-type": "application/json"}},
    body: JSON.stringify({{x1: orig[0][0], y1: orig[0][1],
                          x2: orig[1][0], y2: orig[1][1]}})
  }});
  const d = await r.json();
  document.body.innerHTML =
    `<div style="padding:40px;font:16px system-ui">${{d.mensaje}}<br><br>` +
    `<span class="ayuda">Ya podes cerrar esta pestana.</span></div>`;
}}
cargar();
</script>
"""


def clave_de(rafaga: Path, explicita: str | None) -> str | None:
    if explicita:
        return explicita
    meta = rafaga / "metadata.json"
    if meta.exists():
        urls = json.loads(meta.read_text(encoding="utf-8")).get("urls") or []
        if urls:
            return clave_camara(urls[0])
    return None


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("rafaga", help="carpeta con los frames de una rafaga")
    ap.add_argument("--puntos", nargs=4, type=int, metavar=("X1", "Y1", "X2", "Y2"),
                    help="guarda sin abrir el navegador")
    ap.add_argument("--clave", help="clave de camara; por defecto sale de metadata.json")
    ap.add_argument("--datos", default="datos")
    ap.add_argument("--tolerancia-px", type=int, default=15)
    ap.add_argument("--margen-acta", type=int, default=3)
    ap.add_argument("--margen-video", type=int, default=5)
    args = ap.parse_args()

    rafaga = Path(args.rafaga)
    rutas = sorted(glob.glob(str(rafaga / "*.jpg")))
    if not rutas:
        print(f"no hay .jpg en {rafaga}", file=sys.stderr)
        return 1

    clave = clave_de(rafaga, args.clave)
    if not clave:
        print("no pude deducir la clave de camara: pasala con --clave", file=sys.stderr)
        return 1
    print(f"camara: {clave}")

    def guardar(x1, y1, x2, y2) -> str:
        RepositorioCamaras(Path(args.datos) / "camaras.json").guardar(
            ConfigCamara(
                clave=clave,
                linea=LineaDetencion(x1, y1, x2, y2),
                tolerancia_px=args.tolerancia_px,
                margen_acta=args.margen_acta,
                margen_video=args.margen_video,
            )
        )
        return (f"Linea ({x1},{y1})-({x2},{y2}) guardada para {clave} "
                f"en {args.datos}/camaras.json")

    if args.puntos:
        print(guardar(*args.puntos))
        return 0

    paso = max(1, len(rutas) // FRAMES_A_MOSTRAR)
    elegidas = rutas[::paso][:FRAMES_A_MOSTRAR]
    listo = threading.Event()

    class Manejador(BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass    # sin ruido en la consola

        def _responder(self, tipo, cuerpo, codigo=200):
            self.send_response(codigo)
            self.send_header("content-type", tipo)
            self.send_header("content-length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)

        def do_GET(self):
            if self.path.startswith("/frame/"):
                i = min(max(int(self.path.rsplit("/", 1)[1]), 0), len(elegidas) - 1)
                self._responder("image/jpeg", Path(elegidas[i]).read_bytes())
            else:
                pagina = PAGINA.format(clave=clave, total=len(elegidas))
                self._responder("text/html; charset=utf-8", pagina.encode("utf-8"))

        def do_POST(self):
            largo = int(self.headers.get("content-length", 0))
            p = json.loads(self.rfile.read(largo))
            mensaje = guardar(p["x1"], p["y1"], p["x2"], p["y2"])
            self._responder("application/json",
                            json.dumps({"mensaje": mensaje}).encode("utf-8"))
            print(mensaje)
            listo.set()

    servidor = ThreadingHTTPServer(("127.0.0.1", 0), Manejador)
    url = f"http://127.0.0.1:{servidor.server_port}/"
    threading.Thread(target=servidor.serve_forever, daemon=True).start()
    print(f"abriendo {url}  ({len(elegidas)} frames)")
    print("marca los dos extremos y apreta Guardar; Ctrl+C para salir sin guardar")
    webbrowser.open(url)

    try:
        # Espera a que la pagina guarde. El timeout deja atender Ctrl+C en Windows,
        # donde un wait() sin plazo no se interrumpe.
        while not listo.wait(0.5):
            pass
    except KeyboardInterrupt:
        print("\nsin guardar")
    servidor.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
