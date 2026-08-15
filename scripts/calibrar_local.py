"""Marca la linea de detencion de una camara sobre una rafaga guardada en disco.

    uv run python scripts/calibrar_local.py img/rafagas_completas/000001

Se abre una ventana con un frame de la rafaga. Dos clics marcan los extremos de la
linea de detencion; `g` guarda, `r` vuelve a empezar, `n`/`p` cambian de frame por
si en el que aparecio no se ve bien la linea, y `q` sale sin guardar.

Es el equivalente local del boton "Calibrar linea" de la extension, para poder
probar el pipeline completo sin el portal. Guarda en el mismo repositorio de
camaras, asi que lo que se calibra aca sirve despues en produccion.

Los clics se toman sobre una version reducida para que entre en pantalla, y se
convierten a pixeles de la imagen original antes de guardar: la linea vive en el
sistema de coordenadas de la imagen, no en el de la ventana.
"""

import argparse
import glob
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from triage.camaras import (  # noqa: E402
    ConfigCamara,
    LineaDetencion,
    RepositorioCamaras,
    clave_camara,
)

VENTANA = "calibrar - 2 clics, (g)uardar (r)einiciar (n/p) frame (q)salir"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("rafaga", help="carpeta con los frames de una rafaga")
    ap.add_argument("--clave", help="clave de camara; por defecto sale de metadata.json")
    ap.add_argument("--datos", default="datos", help="carpeta del repositorio de camaras")
    ap.add_argument("--tolerancia-px", type=int, default=15)
    ap.add_argument("--margen-acta", type=int, default=3)
    ap.add_argument("--margen-video", type=int, default=5)
    args = ap.parse_args()

    rutas = sorted(glob.glob(str(Path(args.rafaga) / "*.jpg")))
    if not rutas:
        print(f"no hay .jpg en {args.rafaga}", file=sys.stderr)
        return 1

    clave = args.clave
    if not clave:
        meta = Path(args.rafaga) / "metadata.json"
        if meta.exists():
            import json

            urls = json.loads(meta.read_text(encoding="utf-8")).get("urls") or []
            if urls:
                clave = clave_camara(urls[0])
        if not clave:
            print("no pude deducir la clave de camara: pasala con --clave",
                  file=sys.stderr)
            return 1
    print(f"camara: {clave}")

    estado = {"i": len(rutas) // 2, "puntos": []}

    def dibujar():
        img = cv2.imread(rutas[estado["i"]])
        alto, ancho = img.shape[:2]
        escala = min(1600 / ancho, 900 / alto, 1.0)
        vista = cv2.resize(img, None, fx=escala, fy=escala)
        for p in estado["puntos"]:
            cv2.circle(vista, p, 6, (255, 210, 0), -1)
        if len(estado["puntos"]) == 2:
            cv2.line(vista, estado["puntos"][0], estado["puntos"][1], (255, 210, 0), 2)
        ayuda = ["marca un extremo", "marca el otro extremo", "(g) guardar"][
            len(estado["puntos"])
        ]
        cv2.putText(vista, f"frame {estado['i'] + 1}/{len(rutas)} - {ayuda}",
                    (14, 34), cv2.FONT_HERSHEY_SIMPLEX, 0.9, (255, 255, 255), 2)
        cv2.imshow(VENTANA, vista)
        return escala

    def al_click(evento, x, y, _flags, _param):
        if evento == cv2.EVENT_LBUTTONDOWN:
            if len(estado["puntos"]) == 2:
                estado["puntos"].clear()
            estado["puntos"].append((x, y))
            dibujar()

    cv2.namedWindow(VENTANA, cv2.WINDOW_AUTOSIZE)
    cv2.setMouseCallback(VENTANA, al_click)
    escala = dibujar()

    while True:
        tecla = cv2.waitKey(50) & 0xFF
        if tecla == ord("q"):
            print("sin guardar")
            break
        if tecla == ord("r"):
            estado["puntos"].clear()
            escala = dibujar()
        elif tecla in (ord("n"), ord("p")):
            paso = 1 if tecla == ord("n") else -1
            estado["i"] = (estado["i"] + paso) % len(rutas)
            escala = dibujar()
        elif tecla == ord("g"):
            if len(estado["puntos"]) != 2:
                print("faltan los dos extremos")
                continue
            (x1, y1), (x2, y2) = estado["puntos"]
            repo = RepositorioCamaras(Path(args.datos) / "camaras.json")
            repo.guardar(
                ConfigCamara(
                    clave=clave,
                    # De coordenadas de ventana a pixeles de la imagen original.
                    linea=LineaDetencion(
                        round(x1 / escala), round(y1 / escala),
                        round(x2 / escala), round(y2 / escala),
                    ),
                    tolerancia_px=args.tolerancia_px,
                    margen_acta=args.margen_acta,
                    margen_video=args.margen_video,
                )
            )
            print(f"guardada la linea de {clave} en {args.datos}/camaras.json")
            break

    cv2.destroyAllWindows()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
