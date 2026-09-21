"""Audita las actas aprobadas de un día: amarillos, relojes corridos, duplicadas y oficiales.

    uv run python scripts/auditar_dia.py              # lo de hoy
    uv run python scripts/auditar_dia.py 2026-09-21   # un día puntual
    uv run python scripts/auditar_dia.py --sin-hojas  # sólo los números, rápido

Deja todo en `datos/auditoria/<día>/`:

- `informe.txt`: los números y la lista de lo que hay que mirar.
- `para_mirar_tir.jpg`: el overlay de los frames de cada acta marcada, para
  confirmar con los ojos. Los lectores que releen el TIR también se equivocan.
- `vehiculos_NN.jpg`: el vehículo multado de CADA acta del día, 24 por hoja. Un
  vehículo oficial se reconoce en un segundo mirando la hoja, y es la única
  forma de encontrar al que tiene la rotulación ilegible para el OCR.

No decide nada ni toca el registro: marca para mirar. Ver `triage.auditoria`.
"""

import argparse
import json
import re
import sys
import time
from pathlib import Path

import cv2
import numpy as np

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))

from triage.auditoria import duplicadas, tir_sospechoso  # noqa: E402
from triage.camaras import RepositorioCamaras  # noqa: E402
from triage.oficiales import NOMBRE_DEL_ARCHIVO, PadronOficiales  # noqa: E402
from triage.overlay.ocr import TIRIlegible  # noqa: E402
from triage.overlay.ocr import leer_tir as leer_tir_de_produccion  # noqa: E402
from triage.overlay.ocr import (  # noqa: E402
    leer_tir_por_etiqueta,
    leer_tir_ubicado_en_el_frame,
)
from triage.registro import APROBADO, APROBADO_BOT, APROBADO_PARCIAL_BOT  # noqa: E402

FRAME = re.compile(r"^(?:acta(\d+)_)?(foto1|foto2|video_desde|video_hasta)_(\d+)\.jpg$")
CAMARA = re.compile(r"FOTOS_([a-z_]+)_3_([A-Z0-9]+)_.*_00([AB])\.jpg$")
NOMBRE = {"foto1": "foto1", "foto2": "foto2", "video_desde": "fotoVideoDesde",
          "video_hasta": "fotoVideoHasta"}
APROBADAS = (APROBADO, APROBADO_BOT, APROBADO_PARCIAL_BOT)


def leer_tir(imagen) -> float | None:
    """Tres lectores en cadena. Aca conviene LEER MAS aunque se lea peor: una
    falsa alarma cuesta mirar una tira de fotos, y un frame sin leer esconde un
    error. Es lo contrario de lo que conviene cuando se decide una multa."""
    for lector in (leer_tir_por_etiqueta, leer_tir_ubicado_en_el_frame, _ventana_fija):
        valor = lector(imagen)
        if valor is not None:
            return valor
    return None


def _ventana_fija(imagen) -> float | None:
    try:
        return leer_tir_de_produccion(imagen)
    except TIRIlegible:
        return None


def casos_del_dia(casos: Path, dia: str) -> list[Path]:
    return [
        p for p in sorted(casos.iterdir())
        if p.is_dir() and (p / "veredicto.json").exists()
        and time.strftime("%Y-%m-%d", time.localtime((p / "veredicto.json").stat().st_mtime)) == dia
    ]


def actas_de(carpeta: Path, veredicto: dict) -> list[dict]:
    """Una entrada por acta: patente, TIR del cruce si se conoce, y sus frames."""
    frames: dict[int, dict[str, Path]] = {}
    for f in carpeta.iterdir():
        m = FRAME.match(f.name)
        if m:
            frames.setdefault(int(m.group(1) or 1), {})[NOMBRE[m.group(2)]] = f
    lista = veredicto.get("actas") or [{"patente": veredicto.get("patente")}]
    return [
        {"numero": k, "patente": acta.get("patente"), "frames": frames.get(k, {}),
         # El TIR del cruce sólo se archiva para la primera acta.
         "tir_cruce": veredicto.get("tir") if k == 1 else None}
        for k, acta in enumerate(lista, start=1)
    ]


def recorte_del_vehiculo(imagen, linea):
    """El vehículo multado en `foto1`: el más cercano a la línea, todavía detrás."""
    from triage.vehiculos import detectar_cajas

    cajas = detectar_cajas({0: imagen})[0]
    if not cajas:
        return None
    elegida = None
    if linea is not None:
        abajo = linea.lado((imagen.shape[1] / 2, imagen.shape[0] - 1))
        detras = [c for c in cajas
                  if linea.lado(((c[0] + c[2]) / 2, c[3])) * abajo > 0
                  and linea.dentro_del_tramo(((c[0] + c[2]) / 2, c[3]))]
        if detras:
            elegida = min(detras, key=lambda c: abs(linea.distancia(((c[0] + c[2]) / 2, c[3]))))
    if elegida is None:
        elegida = max(cajas, key=lambda c: (c[2] - c[0]) * (c[3] - c[1]))
    x1, y1, x2, y2 = (int(v) for v in elegida[:4])
    mx, my = int(0.08 * (x2 - x1)), int(0.08 * (y2 - y1))
    return imagen[max(0, y1 - my):y2 + my, max(0, x1 - mx):x2 + mx]


def mosaico(recorte, etiqueta: str, lado: int = 320):
    escala = min(lado / recorte.shape[1], lado / recorte.shape[0])
    chico = cv2.resize(recorte, None, fx=escala, fy=escala)
    lienzo = np.zeros((lado + 28, lado, 3), np.uint8)
    lienzo[:chico.shape[0], :chico.shape[1]] = chico
    cv2.putText(lienzo, etiqueta, (4, lado + 20), cv2.FONT_HERSHEY_SIMPLEX, 0.55, (0, 255, 255), 2)
    return lienzo


def guardar_hojas(mosaicos: list, carpeta: Path, prefijo: str, por_hoja: int = 24) -> int:
    for h in range(0, len(mosaicos), por_hoja):
        grupo = list(mosaicos[h:h + por_hoja])
        while len(grupo) % 6:
            grupo.append(np.zeros_like(grupo[0]))
        filas = [cv2.hconcat(grupo[j:j + 6]) for j in range(0, len(grupo), 6)]
        cv2.imwrite(str(carpeta / f"{prefijo}_{h // por_hoja:02d}.jpg"), cv2.vconcat(filas),
                    [cv2.IMWRITE_JPEG_QUALITY, 88])
    return (len(mosaicos) + por_hoja - 1) // por_hoja


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("dia", nargs="?", default=time.strftime("%Y-%m-%d"))
    ap.add_argument("--datos", default="datos")
    ap.add_argument("--sin-hojas", action="store_true",
                    help="no arma las hojas de vehiculos (se saltea el detector)")
    args = ap.parse_args()

    datos = Path(args.datos)
    salida = datos / "auditoria" / args.dia
    salida.mkdir(parents=True, exist_ok=True)
    repo = RepositorioCamaras(datos / "camaras.json")
    padron = PadronOficiales(datos / NOMBRE_DEL_ARCHIVO)

    # Qué se aprobó, según el registro: el archivo guarda el veredicto, no el clic.
    import sqlite3
    con = sqlite3.connect(datos / "registro.db")
    decisiones = {
        fila[0].strip("/").replace("/", "_"): fila[1]
        for fila in con.execute("SELECT evento_id, decision_humana FROM eventos")
    }

    actas, tir_marcadas, en_padron, aprobadas_para_duplicadas = [], [], [], []
    mosaicos, mosaicos_tir = [], []
    for carpeta in casos_del_dia(datos / "casos", args.dia):
        veredicto = json.loads((carpeta / "veredicto.json").read_text(encoding="utf-8"))
        if veredicto.get("decision") != "INFRACCION":
            continue
        decision = decisiones.get(carpeta.name)
        if decision not in APROBADAS:
            continue
        m = CAMARA.search(carpeta.name)
        camara = f"{m.group(1)}/{m.group(2)}/{m.group(3)}" if m else "?"
        evento_id = "/" + carpeta.name.replace("gvialblobcontainer_FOTOS_", "gvialblobcontainer/FOTOS/")
        del_caso = actas_de(carpeta, veredicto)
        aprobadas_para_duplicadas.append((carpeta.name, [a["patente"] for a in del_caso]))
        for acta in del_caso:
            actas.append(acta)
            nombre = f"{camara} {acta['patente'] or '?'} ({carpeta.name[-46:-8]}, acta {acta['numero']})"
            imagenes = {campo: cv2.imread(str(f)) for campo, f in acta["frames"].items()}
            leidos = {campo: leer_tir(img) for campo, img in imagenes.items() if img is not None}
            avisos = tir_sospechoso(acta["tir_cruce"], leidos)
            if avisos:
                tir_marcadas.append((nombre, avisos, leidos))
                fila = [img[0:240, 0:520] for campo, img in sorted(imagenes.items()) if img is not None]
                if fila:
                    tira = cv2.hconcat(fila)
                    cab = np.zeros((28, tira.shape[1], 3), np.uint8)
                    cv2.putText(cab, f"{nombre} | motor: TIR {acta['tir_cruce']}", (5, 20),
                                cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 1)
                    mosaicos_tir.append(cv2.vconcat([cab, tira]))
            if acta["patente"] and padron.contiene(acta["patente"]):
                en_padron.append(nombre)
            if not args.sin_hojas and "foto1" in imagenes and imagenes["foto1"] is not None:
                try:
                    linea = repo.obtener(f"FOTOS/{m.group(1)}/3/{m.group(2)}/{m.group(3)}").linea
                except Exception:
                    linea = None
                recorte = recorte_del_vehiculo(imagenes["foto1"], linea)
                if recorte is not None and recorte.size:
                    mosaicos.append(mosaico(recorte, f"{len(actas):03d} {acta['patente'] or '?'} {camara[-6:]}"))

    # Las duplicadas se buscan contra TODO lo aprobado, no sólo lo de hoy: el
    # primer evento de la fase pudo aprobarse otro día.
    historico = []
    for evento_id, patente, patentes_json, decision in con.execute(
        "SELECT evento_id, patente, patentes_json, decision_humana FROM eventos"
    ):
        if decision in APROBADAS:
            todas = json.loads(patentes_json) if patentes_json else []
            historico.append((evento_id, todas or ([patente] if patente else [])))
    del_archivo = {}
    for carpeta in (datos / "casos").iterdir():
        if decisiones.get(carpeta.name) not in APROBADAS or not (carpeta / "veredicto.json").exists():
            continue
        try:
            v = json.loads((carpeta / "veredicto.json").read_text(encoding="utf-8"))
        except ValueError:
            continue
        if v.get("decision") == "INFRACCION":
            del_archivo[carpeta.name] = [a.get("patente") for a in (v.get("actas") or [])] or [v.get("patente")]
    historico = [
        (e, del_archivo.get(e.strip("/").replace("/", "_"), patentes)) for e, patentes in historico
    ]
    de_hoy = {nombre for nombre, _ in aprobadas_para_duplicadas}
    repetidas = {
        k: v for k, v in duplicadas(historico).items()
        if any(e.strip("/").replace("/", "_") in de_hoy for e in v)
    }

    if mosaicos_tir:
        ancho = max(t.shape[1] for t in mosaicos_tir)
        parejos = [cv2.copyMakeBorder(t, 0, 0, 0, ancho - t.shape[1], cv2.BORDER_CONSTANT)
                   for t in mosaicos_tir]
        cv2.imwrite(str(salida / "para_mirar_tir.jpg"), cv2.vconcat(parejos))
    hojas = 0 if args.sin_hojas else guardar_hojas(mosaicos, salida, "vehiculos")

    lineas = [
        f"AUDITORIA DEL {args.dia}",
        f"actas aprobadas: {len(actas)}",
        "",
        f"TIR para mirar (amarillo o reloj corrido): {len(tir_marcadas)}"
        + ("   -> para_mirar_tir.jpg" if tir_marcadas else ""),
        *[f"  - {n}: {'; '.join(a)}  [leido: {l}]" for n, a, l in tir_marcadas],
        "",
        f"patentes multadas mas de una vez en la misma fase roja: {len(repetidas)}",
        *[f"  - {pat} en {fase}: {[e.split('/')[-1] for e in evs]}" for (fase, pat), evs in repetidas.items()],
        "",
        f"aprobadas con la patente en el padron de oficiales: {len(en_padron)}",
        *[f"  - {n}" for n in en_padron],
        "",
        (f"vehiculos multados para mirar a ojo: {len(mosaicos)} en {hojas} hojas "
         f"(vehiculos_NN.jpg). Un oficial que veas: "
         f"uv run python -m triage.oficiales agregar PATENTE --nota \"que es\""
         if not args.sin_hojas else "hojas de vehiculos: salteadas (--sin-hojas)"),
    ]
    (salida / "informe.txt").write_text("\n".join(lineas) + "\n", encoding="utf-8")
    print("\n".join(lineas))
    print(f"\ntodo en {salida}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
