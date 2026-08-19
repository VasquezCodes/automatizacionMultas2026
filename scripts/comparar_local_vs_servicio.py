"""Compara el veredicto del analisis local contra el del servicio, rafaga por rafaga.

POR QUE EXISTE

`scripts/analizar_local.py` y `triage.veredicto.analizar_rafaga` orquestan las
mismas piezas por separado: guardas del overlay, cruces, evidencia, emergencia,
patente. Esa duplicacion es el riesgo real de este proyecto — que el local ande
bien y el servicio, que es el que emite las actas, decida distinto sin que nadie
se entere.

Este script corre los DOS caminos sobre las mismas imagenes y compara. Si dan
distinto, dice en que.

QUE NO COMPARA

El local reporta TODOS los vehiculos que cruzaron; el servicio devuelve un
veredicto por rafaga. Asi que se compara el veredicto que el servicio emite contra
el que el local emitiria para el mismo vehiculo elegido, no la lista entera.

USO

    uv run python scripts/comparar_local_vs_servicio.py img/rafagas_completas/.../

Se le pasa la carpeta que CONTIENE las rafagas (cada subcarpeta con sus .jpg y su
metadata.json). No usa la red: las imagenes salen de disco y la patente no se lee,
para no gastar cuota de las APIs. Sin token, el servicio corta justo despues de
elegir la evidencia, asi que llegar a ese motivo significa que la evidencia se
completo — que es exactamente lo que se quiere comparar.
"""

import argparse
import glob
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "src"))

import cv2  # noqa: E402

import triage.veredicto as V  # noqa: E402
from triage.asociacion import asociar  # noqa: E402
from triage.camaras import RepositorioCamaras, clave_camara  # noqa: E402
from triage.cruce import analizar_cruces  # noqa: E402
from triage.dominio import Decision, Frame, Visibilidad  # noqa: E402
from triage.evidencia import seleccionar_evidencia  # noqa: E402
from triage.overlay.serie import leer_rafaga, ordenar_temporalmente  # noqa: E402
from triage.vehiculos import detectar_cajas  # noqa: E402

# Sin token de PlateRecognizer el servicio corta con este motivo, que significa
# "la evidencia esta completa y lo unico que falta es la patente".
SIN_TOKEN = "PlateRecognizer"


def veredicto_del_servicio(carpeta: Path, repo) -> tuple[str, str, dict]:
    """Lo que devolveria el endpoint /analizar para esta rafaga."""
    urls = json.loads((carpeta / "metadata.json").read_text(encoding="utf-8"))["urls"]
    rutas = sorted(glob.glob(str(carpeta / "*.jpg")))
    original = V.descargar_rafaga
    try:
        V.descargar_rafaga = lambda frames: {
            f.indice: Path(rutas[f.indice]).read_bytes() for f in frames
        }
        v = V.analizar_rafaga(urls=urls, repo_camaras=repo, api_key="")
    finally:
        V.descargar_rafaga = original
    decision = "INFRACCION" if SIN_TOKEN in (v.motivo or "") else v.decision.value
    campos = {
        "foto1": v.formulario.foto1,
        "foto2": v.formulario.foto2,
        "video_desde": v.formulario.fotoVideoDesde,
        "video_hasta": v.formulario.fotoVideoHasta,
    }
    return decision, (v.motivo or ""), campos


def veredicto_local(carpeta: Path, repo) -> tuple[str, str, dict]:
    """Lo que reporta el analisis local, para el mismo vehiculo que elige el servicio.

    Replica el orden de `analizar_local.py`: mismas guardas, mismos cruces, misma
    seleccion de evidencia. Si esto y el servicio divergen, la divergencia esta en
    la orquestacion, que es justo lo que se quiere detectar.
    """
    rutas = sorted(glob.glob(str(carpeta / "*.jpg")))
    urls = json.loads((carpeta / "metadata.json").read_text(encoding="utf-8"))["urls"]
    imagenes = {i: cv2.imread(r) for i, r in enumerate(rutas)}
    config = repo.obtener(clave_camara(urls[0]))

    try:
        lecturas = ordenar_temporalmente(leer_rafaga(imagenes))
    except Exception as e:  # noqa: BLE001 - el local tambien aborta la rafaga
        return "REVISION", str(e), _campos(None)

    fases = V.fases_consensuadas(imagenes)
    for guarda in (
        V._incoherencia(lecturas),
        V._orden_discrepante(lecturas),
        V._tir_imposible(lecturas, fases),
    ):
        if guarda is not None:
            return "REVISION", guarda, _campos(None)

    frames = [Frame(indice=x.indice, tir=x.tir) for x in lecturas]
    tir = {f.indice: f.tir for f in frames}
    alto, ancho = next(iter(imagenes.values())).shape[:2]
    instantes = {x.indice: x.instante for x in lecturas if x.instante is not None}
    infractores = analizar_cruces(
        trazas=asociar(detectar_cajas(imagenes), instantes),
        entrada=config.linea,
        salidas=config.tramos_salida or [config.linea],
        tamano=(ancho, alto),
        ultimo_frame=max(imagenes),
    )
    culpables = [i for i in infractores if V.cruzo_en_rojo(i.cruce.c_inicio, tir)]
    if len(culpables) > 1:
        return "REVISION", f"{len(culpables)} culpables", _campos(None)

    # Sin infractor NO se corta aca: el servicio le pasa `cruce=None` a la
    # evidencia y ella decide -NO_INFRACCION, "el vehiculo no cruza la linea"-.
    # Cortar antes con un REVISION propio reportaba una divergencia que no existia,
    # y este script es la red que avisa cuando el servicio y el local se separan de
    # verdad: un falso positivo la desgasta.
    elegido = (culpables or infractores or [None])[0]

    ev = seleccionar_evidencia(
        frames=frames,
        cruce=elegido.cruce if elegido else None,
        visibilidad=(elegido.visibilidad if elegido else None)
        or Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=config.margen_acta,
        margen_video=config.margen_video,
        salida_confirmada=elegido.salida_confirmada if elegido else True,
        margen_foto1=config.margen_foto1,
    )
    if ev.decision is Decision.INFRACCION and ev.evidencia is not None:
        marca = V.detectar_emergencia(
            imagenes,
            elegido.traza,
            V.cargar_vocabulario(repo.ruta.parent / "vocabulario_emergencia.json"),
        )
        if marca:
            return "REVISION", V.motivo_emergencia(marca), _campos(ev.evidencia)
    return ev.decision.value, ev.motivo, _campos(ev.evidencia)


def _campos(evidencia) -> dict:
    # Sin evidencia los cuatro campos son None, igual que el Formulario vacio que
    # devuelve el servicio: normalizarlo evita reportar como divergencia lo que es
    # la misma respuesta escrita de dos formas.
    if evidencia is None:
        return {"foto1": None, "foto2": None, "video_desde": None,
                "video_hasta": None}
    return {
        "foto1": evidencia.foto1,
        "foto2": evidencia.foto2,
        "video_desde": evidencia.video_desde,
        "video_hasta": evidencia.video_hasta,
    }


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("carpeta", help="carpeta que CONTIENE las rafagas")
    ap.add_argument("--datos", default="datos")
    args = ap.parse_args()

    repo = RepositorioCamaras(Path(args.datos) / "camaras.json")
    rafagas = [
        Path(c)
        for c in sorted(glob.glob(str(Path(args.carpeta) / "*")))
        if (Path(c) / "metadata.json").exists()
    ]
    if not rafagas:
        print(f"no hay rafagas con metadata.json en {args.carpeta}", file=sys.stderr)
        return 1

    iguales, distintas = 0, []
    for carpeta in rafagas:
        d_srv, m_srv, c_srv = veredicto_del_servicio(carpeta, repo)
        d_loc, m_loc, c_loc = veredicto_local(carpeta, repo)
        coincide = d_srv == d_loc and c_srv == c_loc
        marca = "ok " if coincide else "DIF"
        print(f"{marca} {carpeta.name}  servicio={d_srv:14} local={d_loc:14} "
              f"{c_srv if coincide else f'{c_srv} vs {c_loc}'}", flush=True)
        if coincide:
            iguales += 1
        else:
            distintas.append((carpeta.name, d_srv, m_srv, c_srv, d_loc, m_loc, c_loc))

    print(f"\n{iguales}/{len(rafagas)} coinciden")
    for nombre, d_srv, m_srv, c_srv, d_loc, m_loc, c_loc in distintas:
        print(f"\n{nombre}")
        print(f"  servicio: {d_srv}  {m_srv[:100]}  {c_srv}")
        print(f"  local:    {d_loc}  {m_loc[:100]}  {c_loc}")
    return 0 if not distintas else 2


if __name__ == "__main__":
    raise SystemExit(main())
