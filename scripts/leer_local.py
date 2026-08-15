"""Lee el overlay de una rafaga guardada en disco y arma la tabla del escalon 1.

    uv run python scripts/leer_local.py img/fv/*000009*.jpg
    uv run python scripts/leer_local.py "img/fv" --evento 000009

Es el escalon 1 sin sitio ni extension: dice de cada frame si el semaforo ya
estaba en rojo y cuanto hacia, para elegir foto1 y foto2 sin poder equivocarse de
fase. La decision sigue siendo humana.

El orden de las columnas no es el de los archivos sino el temporal, que sale del
timestamp del overlay. Importa en el tramo amarillo, donde todos los frames valen
TIR 0.0 y el nombre del archivo no los distingue.
"""

import argparse
import glob
import re
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from triage.overlay.serie import (  # noqa: E402
    RafagaIlegible,
    leer_rafaga,
    ordenar_temporalmente,
)
from triage.veredicto import (  # noqa: E402
    _incoherencia,
    _orden_discrepante,
    _tir_imposible,
    fases_consensuadas,
)


def reunir(patrones: list[str], evento: str | None) -> list[Path]:
    rutas: list[Path] = []
    for patron in patrones:
        p = Path(patron)
        rutas.extend(sorted(p.glob("*.jpg")) if p.is_dir()
                     else [Path(r) for r in sorted(glob.glob(patron))])
    if evento:
        rutas = [r for r in rutas if f"-{evento}-" in r.name]
    return rutas


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("rutas", nargs="+", help="archivos, glob o carpeta")
    ap.add_argument("--evento", help="filtra por numero de evento, p.ej. 000009")
    args = ap.parse_args()

    rutas = reunir(args.rutas, args.evento)
    if not rutas:
        print("no se encontro ninguna imagen", file=sys.stderr)
        return 1

    imagenes, nombres = {}, {}
    for ruta in rutas:
        img = cv2.imread(str(ruta))
        if img is None:
            print(f"no se pudo leer {ruta}", file=sys.stderr)
            continue
        # El indice sale del `fNN` del nombre; en produccion viene en la URL.
        m = re.search(r"-f(\d+)-", ruta.name)
        indice = int(m.group(1)) if m else len(imagenes)
        imagenes[indice] = img
        nombres[indice] = ruta.name

    print(f"leyendo {len(imagenes)} frames...\n")
    try:
        lecturas = ordenar_temporalmente(leer_rafaga(imagenes))
    except RafagaIlegible as e:
        print(f"RAFAGA ILEGIBLE: {e}", file=sys.stderr)
        return 2

    fases = fases_consensuadas(imagenes)
    print(f"fases acordadas por la rafaga: {fases or 'ninguna'}\n")

    print(f"{'#':>4}  {'TIR':>6}  {'fase':9}  {'origen':11}  {'hora':>10}  archivo")
    for l in lecturas:
        hora = "-" if l.instante is None else (
            f"{int(l.instante // 3600):02d}:"
            f"{int(l.instante % 3600 // 60):02d}:{l.instante % 60:04.1f}"
        )
        origen = "despejado" if l.recuperado else "leido"
        fase = "ROJO" if l.tir > 0 else "amarillo"
        print(f"{l.indice:>4}  {l.tir:>6.1f}  {fase:9}  {origen:11}  {hora:>10}  "
              f"{nombres[l.indice][:44]}")

    sin_leer = sorted(set(imagenes) - {l.indice for l in lecturas})
    if sin_leer:
        print(f"\nsin determinar ({len(sin_leer)}): {sin_leer}")

    problemas = [p for p in (_incoherencia(lecturas), _orden_discrepante(lecturas),
                             _tir_imposible(lecturas, fases)) if p]
    print()
    for p in problemas:
        print(f"AVISO: {p}")
    if not problemas:
        print("las tres verificaciones del overlay pasaron")

    rojos = [l.indice for l in lecturas if l.tir > 0]
    print(f"\nprimer frame en rojo: {min(rojos) if rojos else 'ninguno'}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
