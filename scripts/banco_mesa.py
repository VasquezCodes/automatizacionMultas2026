"""Arma el banco de pruebas de la mesa de revision con un caso archivado.

    uv run python scripts/banco_mesa.py <carpeta del caso> [--clave CLAVE]
        [--camaras datos/camaras.json] [--extra extra.json]

Deja en `extension/banco/datos/` -fuera de git: son fotos y patentes reales- las
imagenes del caso y `caso.js`, que `extension/banco/mesa.html` carga para montar
la mesa sin el portal.

El archivo guarda en tamano completo solo los frames del acta. Los demas salen de
la hoja de contacto (`rafaga.jpg`) a 320 de ancho: alcanzan para la tira y para
ver la escena, no para leer una chapa. Se asume que los frames van de 0 en
adelante, que es lo normal; la hoja no dice otra cosa.

`--extra` mezcla un JSON sobre el veredicto. Sirve para los casos archivados antes
de que el veredicto trajera `vehiculo` y `tir_por_frame`.
"""

import argparse
import json
import re
import shutil
from pathlib import Path

from PIL import Image

DESTINO = Path("extension/banco/datos")
# Asi arma la hoja `archivo.hoja_de_contacto`.
ANCHO_MINIATURA = 320
POR_FILA = 5
DEL_ACTA = re.compile(r"(?:acta\d+_)?(foto1|foto2|video_desde|video_hasta)_(\d+)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Banco de pruebas de la mesa de revision")
    ap.add_argument("caso", type=Path)
    ap.add_argument("--clave", help="la camara, p. ej. FOTOS/florencio_varela/3/186/B")
    ap.add_argument("--camaras", type=Path, default=Path("datos/camaras.json"))
    ap.add_argument("--extra", type=Path)
    args = ap.parse_args(argv)

    veredicto = json.loads((args.caso / "veredicto.json").read_text(encoding="utf-8"))
    if args.extra:
        veredicto.update(json.loads(args.extra.read_text(encoding="utf-8")))
    # Los campos de arriba del veredicto son los de la primera acta. Un caso
    # archivado antes de que cada acta trajera lo suyo los tiene solo arriba: se
    # le copian a la primera, que es lo que hace el servicio desde que las trae.
    if veredicto.get("actas"):
        for campo in ("vehiculo", "frame_cruce", "tir", "pasado_foto1"):
            veredicto["actas"][0].setdefault(campo, veredicto.get(campo))

    grandes = {}
    for foto in sorted(args.caso.glob("*.jpg")):
        m = DEL_ACTA.fullmatch(foto.stem)
        if m:
            grandes[int(m.group(2))] = foto
    if not grandes:
        raise SystemExit("el caso no tiene frames del acta: ¿es una infraccion?")
    ancho, alto = Image.open(next(iter(grandes.values()))).size

    if DESTINO.exists():
        shutil.rmtree(DESTINO)
    DESTINO.mkdir(parents=True)

    hoja = Image.open(args.caso / "rafaga.jpg")
    alto_mini = round(alto * ANCHO_MINIATURA / ancho)
    frames = []
    for pos in range(POR_FILA * (hoja.height // alto_mini)):
        fila, col = divmod(pos, POR_FILA)
        mini = hoja.crop((col * ANCHO_MINIATURA, fila * alto_mini,
                          (col + 1) * ANCHO_MINIATURA, (fila + 1) * alto_mini))
        if max(mini.convert("L").getextrema()) < 8:   # el relleno negro del final
            break
        nombre = f"f{pos:03d}.jpg"
        if pos in grandes:
            shutil.copy(grandes[pos], DESTINO / nombre)
        else:
            mini.save(DESTINO / nombre, quality=85)
        frames.append({"frame": pos, "url": f"datos/{nombre}"})

    camara = {"clave": args.clave or "", "linea": None, "salida": [], "zoom_semaforo": None}
    if args.clave and args.camaras.exists():
        datos = json.loads(args.camaras.read_text(encoding="utf-8")).get(args.clave)
        if datos:
            camara.update(linea=datos["linea"], salida=datos.get("salida", []),
                          zoom_semaforo=datos.get("zoom_semaforo"))

    caso = {"veredicto": veredicto, "natural": {"ancho": ancho, "alto": alto},
            "frames": frames, "camara": camara}
    (DESTINO / "caso.js").write_text(
        "// Generado por scripts/banco_mesa.py. Fotos y patentes reales: no va a git.\n"
        f"window.CASO_DEL_BANCO = {json.dumps(caso, ensure_ascii=False, indent=1)}\n",
        encoding="utf-8",
    )
    print(f"banco listo: {len(frames)} frames, {len(grandes)} en tamano completo -> {DESTINO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
