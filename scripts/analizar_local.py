"""Corre la cadena completa sobre una rafaga guardada en disco.

    uv run python scripts/analizar_local.py img/rafagas_completas/000001

Overlay -> seguimiento -> cruce de la linea -> seleccion de evidencia -> veredicto,
con la camara que ya este calibrada en `datos/camaras.json`.

Es el equivalente local de `POST /analizar`. Existe para poder probar el pipeline
entero sin el portal: las rafagas guardadas traen sus URLs en `metadata.json`,
pero sus tokens de acceso vencen y las imagenes ya no se pueden bajar.

NO lee la patente. Eso consume cuota de la API de PlateRecognizer y no aporta a
verificar la parte que todavia no se probo nunca, que es la geometria del cruce.
"""

import argparse
import glob
import json
import sys
from pathlib import Path

import cv2

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from triage.camaras import (  # noqa: E402
    CamaraNoCalibrada,
    RepositorioCamaras,
    clave_camara,
)
from triage.cruce import CruceMarginal, analizar_cruce  # noqa: E402
from triage.dominio import Decision, Frame, Visibilidad  # noqa: E402
from triage.evidencia import seleccionar_evidencia  # noqa: E402
from triage.overlay.serie import (  # noqa: E402
    RafagaIlegible,
    leer_rafaga,
    ordenar_temporalmente,
)
from triage.vehiculos import detectar_trazas  # noqa: E402
from triage.veredicto import (  # noqa: E402
    _incoherencia,
    _orden_discrepante,
    _tir_imposible,
    fases_consensuadas,
)


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("rafaga")
    ap.add_argument("--datos", default="datos")
    ap.add_argument("--clave", help="por defecto sale de metadata.json")
    args = ap.parse_args()

    carpeta = Path(args.rafaga)
    rutas = sorted(glob.glob(str(carpeta / "*.jpg")))
    if not rutas:
        print(f"no hay .jpg en {carpeta}", file=sys.stderr)
        return 1

    clave = args.clave
    if not clave:
        meta = carpeta / "metadata.json"
        urls = (json.loads(meta.read_text(encoding="utf-8")).get("urls") or []
                if meta.exists() else [])
        clave = clave_camara(urls[0]) if urls else None
    if not clave:
        print("no pude deducir la clave de camara: pasala con --clave", file=sys.stderr)
        return 1

    try:
        config = RepositorioCamaras(Path(args.datos) / "camaras.json").obtener(clave)
    except CamaraNoCalibrada as e:
        print(f"{e}\n\nCalibrala con:\n"
              f"  uv run python scripts/calibrar_local.py {carpeta}", file=sys.stderr)
        return 2

    print(f"camara: {clave}")
    print(f"linea de detencion: ({config.linea.x1},{config.linea.y1}) -> "
          f"({config.linea.x2},{config.linea.y2})\n")

    imagenes = {i: cv2.imread(r) for i, r in enumerate(rutas)}
    print(f"leyendo el overlay de {len(imagenes)} frames...")
    try:
        lecturas = ordenar_temporalmente(leer_rafaga(imagenes))
    except RafagaIlegible as e:
        print(f"REVISION: {e}")
        return 0

    fases = fases_consensuadas(imagenes)
    for guarda in (_incoherencia(lecturas), _orden_discrepante(lecturas),
                   _tir_imposible(lecturas, fases)):
        if guarda:
            print(f"REVISION: {guarda}")
            return 0

    frames = [Frame(indice=l.indice, tir=l.tir) for l in lecturas]
    rojos = [f.indice for f in frames if f.tir > 0]
    print(f"  {len(frames)}/{len(imagenes)} frames con TIR determinado, "
          f"primero en rojo: {min(rojos) if rojos else 'ninguno'}\n")

    print("detectando vehiculos...")
    trazas = detectar_trazas(imagenes)
    print(f"  {len(trazas)} trazas")

    alto, ancho = next(iter(imagenes.values())).shape[:2]
    try:
        resultado = analizar_cruce(trazas=trazas, linea=config.linea,
                                   tolerancia_px=config.tolerancia_px,
                                   tamano=(ancho, alto))
    except CruceMarginal as e:
        print(f"\nREVISION: {e}")
        return 0

    if resultado is None:
        print("\nNO_INFRACCION: ningun vehiculo cruzo la linea de detencion")
        return 0

    cruce, visibilidad = resultado
    print(f"  cruce: el frente pasa la linea en el frame {cruce.c_inicio}, "
          f"termina de cruzar en el {cruce.c_fin}")
    print(f"  visibilidad: completo desde {visibilidad.v_completo}, "
          f"parcial desde {visibilidad.v_parcial}\n")

    ev = seleccionar_evidencia(
        frames=frames, cruce=cruce,
        visibilidad=visibilidad or Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=config.margen_acta, margen_video=config.margen_video,
    )
    print(f"{ev.decision.value}: {ev.motivo}")
    if ev.decision is Decision.INFRACCION and ev.evidencia is not None:
        tir = {f.indice: f.tir for f in frames}
        e = ev.evidencia
        print(f"\n  foto1           = frame {e.foto1:>3}  (TIR {tir.get(e.foto1)})")
        print(f"  foto2           = frame {e.foto2:>3}  (TIR {tir.get(e.foto2)})")
        print(f"  fotoVideoDesde  = frame {e.video_desde:>3}  (TIR {tir.get(e.video_desde)})")
        print(f"  fotoVideoHasta  = frame {e.video_hasta:>3}  (TIR {tir.get(e.video_hasta)})")
        print(f"  calidad de foto1: {e.calidad_foto1.value}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
