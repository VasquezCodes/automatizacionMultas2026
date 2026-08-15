"""Compara trackers sobre las rafagas que haya en `img/`.

    uv run python scripts/comparar_trackers.py

Correr esto cada vez que se agreguen rafagas nuevas, ANTES de tocar la
configuracion del tracker. Con las rafagas de prueba actuales el resultado no
alcanza para decidir: les faltan frames (se ve como huecos en la progresion del
TIR), asi que los saltos son mayores que en produccion y todos los trackers
parecen peores de lo que son.

CUIDADO con la metrica: cuenta COBERTURA, no identidad. Un tracker que fusione
dos vehiculos en una sola traza puntua mejor aca siendo mucho peor en la
realidad, porque atribuiria el cruce al auto equivocado.

La metrica es la que importa para el veredicto: en cuantos frames de la rafaga
queda seguido el vehiculo QUE SE MUEVE. Los autos estacionados los sigue
cualquiera, y no sirven para decidir un cruce.
"""
import collections
import json
import re
import shutil
import sys
import warnings
from pathlib import Path

import cv2
import yaml

warnings.filterwarnings("ignore")
sys.path.insert(0, "src")

from triage.overlay.serie import leer_rafaga, ordenar_temporalmente  # noqa: E402

BASE = Path(__file__).parent.parent / "datos" / "trackers_comparados"
CFG = Path(".venv/Lib/site-packages/ultralytics/cfg/trackers")
CLASES = [2, 3, 5, 7]
MOVIMIENTO_MINIMO = 150   # px de recorrido para considerar que un vehiculo anda


def variantes() -> dict[str, Path]:
    """Arma los .yaml de cada variante a partir de los que trae ultralytics."""
    salida = BASE
    salida.mkdir(parents=True, exist_ok=True)
    v = {}
    for nombre in ("bytetrack", "botsort", "ocsort", "deepocsort"):
        origen = CFG / f"{nombre}.yaml"
        if origen.exists():
            destino = salida / f"{nombre}.yaml"
            shutil.copy(origen, destino)
            v[nombre] = destino

    # BoT-SORT con ReID: agrega apariencia a la asociacion, que es justo lo que
    # falta cuando el vehiculo salta mucho entre frames. `model: auto` reutiliza
    # las features del detector, sin modelo extra.
    # Aflojando la asociacion, con y sin apariencia. La celda que importa es
    # reid+suelto: apariencia para no confundir vehiculos, tolerancia para no
    # perderlos entre frames muy separados.
    for base_nombre in ("bytetrack", "botsort", "ocsort", "deepocsort"):
        for reid in (False, True):
            if reid and base_nombre in ("bytetrack", "ocsort"):
                continue    # no soportan ReID
            cfg = yaml.safe_load((CFG / f"{base_nombre}.yaml").read_text())
            cfg["match_thresh"] = 0.9
            etiqueta = f"{base_nombre} suelto"
            if reid:
                cfg["with_reid"] = True
                cfg["model"] = "auto"
                etiqueta += "+reid"
            p = salida / f"{etiqueta.replace(' ', '_').replace('+', '_')}.yaml"
            p.write_text(yaml.safe_dump(cfg))
            v[etiqueta] = p
    return v


def rafagas() -> dict[str, list[Path]]:
    ref = json.loads(Path("tests/datos/tir_referencia.json").read_text())
    ev = collections.defaultdict(list)
    for n in sorted(ref):
        ev[(n.split("/")[0], re.search(r"-(\d{6})-", n).group(1))].append(Path("img") / n)
    salida = {}
    for k, rutas in ev.items():
        if len(rutas) < 5 or k[0] != "fv":
            continue
        crudas = {i: cv2.imread(str(r)) for i, r in enumerate(rutas)}
        orden = [l.indice for l in ordenar_temporalmente(leer_rafaga(crudas))]
        salida[f"{k[0]} ev{k[1]}"] = [crudas[i] for i in orden]
    return salida


def seguir(modelo, imagenes, cfg: Path):
    modelo.predictor = None   # reinicia el estado del tracker entre rafagas
    por = collections.defaultdict(list)
    for img in imagenes:
        r = modelo.track(img, persist=True, tracker=str(cfg), classes=CLASES,
                         conf=0.4, verbose=False)[0]
        if r.boxes is None or r.boxes.id is None:
            continue
        for tid, xyxy in zip(r.boxes.id.tolist(), r.boxes.xyxy.tolist()):
            por[int(tid)].append(xyxy)
    return por


def recorrido(cajas):
    c = [((b[0] + b[2]) / 2, (b[1] + b[3]) / 2) for b in cajas]
    return sum(((c[i][0] - c[i - 1][0]) ** 2 + (c[i][1] - c[i - 1][1]) ** 2) ** 0.5
               for i in range(1, len(c)))


if __name__ == "__main__":
    from ultralytics import YOLO

    modelo = YOLO("yolo11n.pt")
    evs = rafagas()
    print("cobertura del vehiculo que SE MUEVE, en frames seguidos / frames de la rafaga\n")
    print(f"{'tracker':22s} " + "  ".join(f"{k[-10:]:>12s}" for k in evs))
    for nombre, cfg in variantes().items():
        fila = []
        for imagenes in evs.values():
            por = seguir(modelo, imagenes, cfg)
            moviles = [v for v in por.values() if recorrido(v) > MOVIMIENTO_MINIMO]
            mejor = max((len(v) for v in moviles), default=0)
            fila.append(f"{mejor:>5}/{len(imagenes):<6}")
        print(f"{nombre:22s} " + "  ".join(f"{f:>12s}" for f in fila), flush=True)
