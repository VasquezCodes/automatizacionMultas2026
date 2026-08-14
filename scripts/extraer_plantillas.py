"""Recorta los glifos de dígitos de un frame real y los guarda como plantillas.

Uso: uv run python scripts/extraer_plantillas.py fixtures/rafaga-01/<archivo>.jpg

Después hay que renombrar a mano cada recorte con el dígito que representa
(`0.png`..`9.png`, y `punto.png` para el separador decimal) y moverlo a
`plantillas/`. Correr sobre varios frames hasta cubrir los diez dígitos.
"""

import sys
from pathlib import Path

import cv2

from triage.overlay.digitos import segmentar_caracteres
from triage.overlay.localizar import binarizar, localizar_region_tir


def main() -> int:
    if len(sys.argv) != 2:
        print(__doc__)
        return 2

    imagen = cv2.imread(sys.argv[1])
    if imagen is None:
        print(f"no se pudo leer la imagen: {sys.argv[1]}")
        return 1

    region = localizar_region_tir(imagen)
    if region is None:
        print("no se encontró el bloque de overlay en esta imagen")
        return 1

    glifos = segmentar_caracteres(binarizar(region.recortar(imagen)))
    if not glifos:
        print("la región del TIR no contiene caracteres segmentables")
        return 1

    salida = Path("plantillas/_sin_clasificar")
    salida.mkdir(parents=True, exist_ok=True)
    for i, glifo in enumerate(glifos):
        cv2.imwrite(str(salida / f"glifo_{i:02d}.png"), glifo)

    print(
        f"{len(glifos)} glifos en {salida}. "
        "Renombralos a 0.png, 1.png, ... y movelos a plantillas/"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
