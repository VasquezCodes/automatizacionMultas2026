"""Marca la linea de detencion de una camara sobre una rafaga guardada en disco.

Paso 1 — abrir el marcador::

    uv run python scripts/calibrar_local.py img/rafagas_completas/000001

Genera una pagina y la abre en el navegador. Se elige un frame donde se vea la
marca en el asfalto, se hacen DOS CLICS en los extremos de la linea, y la pagina
muestra el comando ya armado.

Paso 2 — guardar::

    uv run python scripts/calibrar_local.py img/rafagas_completas/000001 --puntos X1 Y1 X2 Y2

Guarda en el mismo repositorio de camaras que usa el servicio, asi que lo
calibrado aca sirve despues en produccion.

Por que en el navegador y no en una ventana de OpenCV: el proyecto usa
`opencv-python-headless`, que no trae interfaz grafica —es la variante para
servidores— y cambiarla afectaria la dependencia del servicio, que no la
necesita. Ademas el navegador deja hacer zoom, que ayuda a marcar con precision
una linea pintada y gastada.

En produccion esto lo hace el boton "Calibrar linea" de la extension, que corre
sobre el portal. Este script es para probar el pipeline sin depender del sitio.
"""

import argparse
import base64
import glob
import json
import sys
import webbrowser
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
  header {{ padding: 12px 16px; border-bottom: 1px solid #374151; }}
  canvas {{ cursor: crosshair; max-width: 100%; }}
  #barra {{ padding: 10px 16px; display: flex; gap: 10px; align-items: center;
            flex-wrap: wrap; }}
  button {{ padding: 7px 14px; border: 0; border-radius: 5px; background: #0e7490;
            color: #fff; font: 600 14px system-ui; cursor: pointer; }}
  code {{ display: block; padding: 12px 16px; background: #0b1220; color: #7dd3fc;
          white-space: pre-wrap; word-break: break-all; }}
  .ayuda {{ color: #9ca3af; }}
</style>
<header>
  <b>{clave}</b>
  <span class="ayuda">— dos clics en los extremos de la linea de detencion</span>
</header>
<div id="barra">
  <button onclick="cambiar(-1)">&lt; frame</button>
  <span id="cual"></span>
  <button onclick="cambiar(1)">frame &gt;</button>
  <button onclick="puntos=[];pintar()">Volver a marcar</button>
  <span class="ayuda" id="estado"></span>
</div>
<canvas id="lienzo"></canvas>
<code id="comando">Marca los dos extremos.</code>
<script>
const FRAMES = {frames};
const RAFAGA = {rafaga};
let i = Math.floor(FRAMES.length / 2), puntos = [], img = new Image(), escala = 1;
const lienzo = document.getElementById("lienzo"), ctx = lienzo.getContext("2d");

function cargar() {{
  img = new Image();
  img.onload = () => {{
    // La imagen se reduce para entrar en pantalla; los clics quedan en pixeles de
    // pantalla y hay que devolverlos a pixeles de la imagen original antes de
    // guardar, porque la linea vive en las coordenadas de la imagen.
    escala = Math.min((window.innerWidth - 20) / img.naturalWidth, 1);
    lienzo.width = Math.round(img.naturalWidth * escala);
    lienzo.height = Math.round(img.naturalHeight * escala);
    pintar();
  }};
  img.src = FRAMES[i].datos;
  document.getElementById("cual").textContent = `frame ${{i + 1}} / ${{FRAMES.length}}`;
}}

function pintar() {{
  ctx.drawImage(img, 0, 0, lienzo.width, lienzo.height);
  ctx.lineWidth = 2; ctx.strokeStyle = "#22d3ee"; ctx.fillStyle = "#22d3ee";
  for (const p of puntos) {{
    ctx.beginPath(); ctx.arc(p.x, p.y, 5, 0, 7); ctx.fill();
  }}
  if (puntos.length === 2) {{
    ctx.beginPath(); ctx.moveTo(puntos[0].x, puntos[0].y);
    ctx.lineTo(puntos[1].x, puntos[1].y); ctx.stroke();
  }}
  const orig = puntos.map(p => [Math.round(p.x / escala), Math.round(p.y / escala)]);
  document.getElementById("estado").textContent =
    puntos.length < 2 ? `faltan ${{2 - puntos.length}} punto(s)` : "listo";
  document.getElementById("comando").textContent = puntos.length === 2
    ? `uv run python scripts/calibrar_local.py ${{RAFAGA}} --puntos ${{orig[0][0]}} ${{orig[0][1]}} ${{orig[1][0]}} ${{orig[1][1]}}`
    : "Marca los dos extremos.";
}}

lienzo.addEventListener("click", (ev) => {{
  const caja = lienzo.getBoundingClientRect();
  if (puntos.length === 2) puntos = [];
  // El canvas puede estar mostrado a otro tamano que su resolucion interna
  // (max-width), asi que hay que corregir por esa relacion tambien.
  puntos.push({{
    x: (ev.clientX - caja.left) * (lienzo.width / caja.width),
    y: (ev.clientY - caja.top) * (lienzo.height / caja.height)
  }});
  pintar();
}});

function cambiar(d) {{
  i = (i + d + FRAMES.length) % FRAMES.length;
  cargar();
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
    ap = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    ap.add_argument("rafaga", help="carpeta con los frames de una rafaga")
    ap.add_argument("--puntos", nargs=4, type=int, metavar=("X1", "Y1", "X2", "Y2"),
                    help="extremos de la linea, en pixeles de la imagen original")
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

    if args.puntos:
        x1, y1, x2, y2 = args.puntos
        repo = RepositorioCamaras(Path(args.datos) / "camaras.json")
        repo.guardar(
            ConfigCamara(
                clave=clave,
                linea=LineaDetencion(x1, y1, x2, y2),
                tolerancia_px=args.tolerancia_px,
                margen_acta=args.margen_acta,
                margen_video=args.margen_video,
            )
        )
        print(f"linea ({x1},{y1})-({x2},{y2}) guardada en {args.datos}/camaras.json")
        return 0

    paso = max(1, len(rutas) // FRAMES_A_MOSTRAR)
    elegidas = rutas[::paso][:FRAMES_A_MOSTRAR]
    frames = [
        {"datos": "data:image/jpeg;base64,"
                  + base64.b64encode(Path(r).read_bytes()).decode()}
        for r in elegidas
    ]

    salida = Path(args.datos)
    salida.mkdir(parents=True, exist_ok=True)
    pagina = salida / "calibrar.html"
    pagina.write_text(
        PAGINA.format(clave=clave, frames=json.dumps(frames),
                      rafaga=json.dumps(str(rafaga).replace("\\", "/"))),
        encoding="utf-8",
    )
    print(f"abriendo {pagina} ({len(elegidas)} frames)")
    webbrowser.open(pagina.resolve().as_uri())
    print("marca los dos extremos y corre el comando que muestra la pagina")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
