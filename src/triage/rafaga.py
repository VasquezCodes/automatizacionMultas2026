"""Parseo de las URLs de una ráfaga.

El índice de frame y la letra de carril vienen en el nombre del archivo
(`..._025B.jpg`). El descarte multi-carril sale de acá sin tocar una imagen.
"""

import re
from dataclasses import dataclass

PATRON_FRAME = re.compile(r"_(\d+)([A-Z])?\.jpg(?:\?|$)", re.IGNORECASE)


@dataclass(frozen=True)
class FrameURL:
    url: str
    indice: int
    camara: str | None


def parsear_frame(url: str) -> FrameURL | None:
    m = PATRON_FRAME.search(url)
    if m is None:
        return None
    camara = m.group(2).upper() if m.group(2) else None
    return FrameURL(url=url, indice=int(m.group(1)), camara=camara)


def parsear_rafaga(urls: list[str]) -> list[FrameURL]:
    frames = [f for f in (parsear_frame(u) for u in urls) if f is not None]
    return sorted(frames, key=lambda f: f.indice)


def es_multicarril(frames: list[FrameURL]) -> bool:
    """True si la ráfaga mezcla frames de más de un carril.

    Estos casos van directo a revisión manual: el spec los excluye del análisis.
    """
    camaras = {f.camara for f in frames if f.camara is not None}
    return len(camaras) > 1
