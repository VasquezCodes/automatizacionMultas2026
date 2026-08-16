"""Corre la cadena completa sobre una rafaga guardada en disco.

    uv run python scripts/analizar_local.py img/rafagas_completas/000001

Overlay -> seguimiento -> cruce de la linea -> seleccion de evidencia -> veredicto,
con la camara que ya este calibrada en `datos/camaras.json`.

Es el equivalente local de `POST /analizar`. Existe para poder probar el pipeline
entero sin el portal: las rafagas guardadas traen sus URLs en `metadata.json`,
pero sus tokens de acceso vencen y las imagenes ya no se pueden bajar.

Con `--salida CARPETA` guarda cada frame anotado: las dos lineas de la senda,
todas las trazas con su identificador, el vehiculo infractor resaltado y el TIR
del frame. Sirve para auditar una decision mirandola, que es la unica forma de
saber si el sistema entendio la escena o acerto de casualidad.

Con `--patente` lee ademas el dominio del vehiculo infractor: ubica la chapa con
el detector, la recorta, la lee con PlateRecognizer y, si la lectura trae alguna
letra que el formato no puede desempatar (D, O, Q), exige que otro frame de la
misma rafaga la lea igual. Va apagado por defecto porque gasta cuota y las claves
salen del `.env`.
"""

import argparse
import glob
import json
import sys
from pathlib import Path

import cv2
from dotenv import load_dotenv

sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
load_dotenv()

from triage.camaras import (  # noqa: E402
    CamaraNoCalibrada,
    RepositorioCamaras,
    clave_camara,
)
from triage.chapa import (  # noqa: E402
    detector_del_entorno,
    recortes,
    ubicar,
)
from triage.cruce import analizar_cruces  # noqa: E402
from triage.dominio import Decision, Frame, Visibilidad  # noqa: E402
from triage.patente import leer_patente  # noqa: E402
from triage.patente_local import (  # noqa: E402
    SCORE_OBJETIVO,
    resolver,
    tiene_ambiguos,
)
from triage.emergencia import (  # noqa: E402
    cargar_vocabulario,
    detectar as detectar_emergencia,
    motivo as motivo_emergencia,
)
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
    ap.add_argument("--salida", help="carpeta donde guardar los frames anotados")
    ap.add_argument("--patente", action="store_true",
                    help="lee el dominio del infractor (gasta cuota de la API)")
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
          f"({config.linea.x2},{config.linea.y2})")
    print(f"salida: {len(config.tramos_salida)} tramo(s) "
          f"{[list(p) for p in config.salida]}\n")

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
    # Los instantes vienen del overlay y hacen falta porque los frames no estan
    # igualmente espaciados: la asociacion extrapola por tiempo, no por indice.
    instantes = {l.indice: l.instante for l in lecturas if l.instante is not None}
    trazas = detectar_trazas(imagenes, instantes)
    print(f"  {len(trazas)} trazas")

    alto, ancho = next(iter(imagenes.values())).shape[:2]
    infractores = analizar_cruces(
        trazas=trazas, entrada=config.linea,
        salidas=config.tramos_salida or [config.linea], tamano=(ancho, alto),
        ultimo_frame=max(imagenes),
    )
    tir = {f.indice: f.tir for f in frames}
    resumen: dict[int, str] = {}
    patentes: dict[int, str] = {}

    def guardar_frames():
        # Se dibuja SIEMPRE, tambien cuando no se detecto nada: esos son
        # justamente los casos que hay que mirar para entender por que el sistema
        # no vio lo que la camara si vio.
        if not args.salida:
            return
        n = dibujar(Path(args.salida), imagenes, trazas, config, tir,
                    {i.traza.track_id: i for i in infractores}, resumen, patentes)
        print(f"{n} frames anotados en {args.salida}")

    def leer_dominio(traza, preferido=None) -> str:
        """Ubica la chapa, la lee, y solo la da por buena si no queda duda.

        Prueba hasta INTENTOS frames distintos: la chapa se lee bien cuando el
        vehiculo esta sobre la linea o justo antes, y un frame suelto puede salir
        movido o con un reflejo. Se arranca por `preferido` —normalmente `foto1`— y
        se sigue por cercania a el.

        Devuelve el texto para el canvas: la patente, o el motivo por el que no se
        pudo cargar. Que falle nunca tumba el analisis del semaforo.
        """
        import os

        import httpx

        # Se prueban varios frames hasta conseguir una lectura confiable. Un frame
        # suelto puede salir movido, con un reflejo o con la chapa sucia, y el
        # siguiente resolverlo: como la chapa ya esta ubicada, cada intento mas es
        # una llamada barata sobre un recorte chico.
        INTENTOS = 5
        ubic = ubicar(imagenes, traza, detector_del_entorno(), httpx.Client())
        if ubic is None:
            print("    patente SIN CARGAR: el detector no ubico la chapa en "
                  "ningun frame del vehiculo")
            return "sin ubicar la chapa"
        trozos = recortes(imagenes, traza, ubic.ventana, ubic.frames, preferido)
        if not trozos:
            print("    patente SIN CARGAR: la ventana de la chapa quedo vacia")
            return "sin recorte de chapa"

        print(f"    chapa ubicada en los frames {ubic.frames}; se lee desde el "
              f"{trozos[0][0]}" + (f" (foto1={preferido})" if preferido is not None
                                   else ""))
        intentadas = []
        with httpx.Client() as cliente:
            for frame, trozo in trozos[:INTENTOS]:
                lectura = leer_patente(
                    cv2.imencode(".jpg", trozo)[1].tobytes(),
                    api_key=os.environ.get("PLATE_RECOGNIZER_TOKEN", ""),
                    client=cliente,
                )
                intentadas.append((frame, trozo, lectura))
                # Se corta al conseguir una lectura que ya alcanza para cargarse.
                # Si trae una letra ambigua no alcanza con una: hace falta otra
                # lectura, de OTRO frame, que diga lo mismo.
                if lectura.formato_valido and lectura.score >= SCORE_OBJETIVO:
                    if not tiene_ambiguos(lectura.texto):
                        break
                    if sum(1 for _f, _t, l in intentadas if l.formato_valido) >= 2:
                        break

        # De lo intentado, la de mayor score entre las de formato valido.
        validas = [t for t in intentadas if t[2].formato_valido]
        frame, trozo, lectura = (max(validas, key=lambda t: t[2].score)
                                 if validas else intentadas[-1])
        # La segunda opinion sale de OTRO frame leido por la misma API. Son dos
        # lecturas independientes del mismo objeto —imagenes distintas—, que es lo
        # que hace que coincidir signifique algo. El OCR local ocupaba este lugar y
        # se saco: sobre 30 rafagas opino 2 veces, el resto se callo.
        otras = [l.texto for f, _t, l in intentadas
                 if f != frame and l.formato_valido and l.texto]
        segunda = otras[0] if otras and tiene_ambiguos(lectura.texto or "") else None
        final = resolver(principal=lectura.texto, segunda=segunda,
                         score=lectura.score)
        probados = ", ".join(f"frame {f}: {l.texto or 'vacia'} ({l.score:.2f})"
                             for f, _t, l in intentadas)
        if final:
            floja = "  BAJA CONFIANZA" if lectura.score < SCORE_OBJETIVO else ""
            print(f"    patente: {final.texto}  (frame {frame}, score "
                  f"{lectura.score:.2f}"
                  + (", confirmada en otro frame" if final.apoyo > 1 else "")
                  + f"){floja}   [{probados}]")
            # El canvas marca la baja confianza para que el revisor la mire.
            return final.texto + (" (?)" if lectura.score < SCORE_OBJETIVO else "")
        if lectura.texto and segunda and lectura.texto != segunda:
            print(f"    patente SIN CARGAR: un frame leyo {lectura.texto} y otro "
                  f"{segunda}; discrepan en una letra que el formato no desempata"
                  f"   [{probados}]")
            return f"? {lectura.texto} / {segunda}"
        print(f"    patente SIN CARGAR: [{probados}]")
        return "patente sin leer"

    if not infractores:
        print("\nNO_INFRACCION: ningun vehiculo atraveso la senda")
        guardar_frames()
        return 0

    vocabulario = cargar_vocabulario(
        Path(args.datos) / "vocabulario_emergencia.json"
    )
    print(f"\n{len(infractores)} vehiculo(s) cruzaron la linea de detencion:\n")
    for inf in infractores:
        c = inf.cruce
        desenlace = (f"la despeja en el {c.c_fin}" if inf.salida_confirmada
                     else f"se pierde la traza en el {c.c_fin} sin verlo despejar")
        print(f"vehiculo #{inf.traza.track_id}: entra a la senda en el frame "
              f"{c.c_inicio} (TIR {tir.get(c.c_inicio)}), {desenlace}")
        ev = seleccionar_evidencia(
            frames=frames, cruce=c,
            visibilidad=inf.visibilidad
            or Visibilidad(v_completo=None, v_parcial=None),
            margen_acta=config.margen_acta, margen_video=config.margen_video,
            salida_confirmada=inf.salida_confirmada,
            margen_foto1=config.margen_foto1,
        )
        marca = (detectar_emergencia(imagenes, inf.traza, vocabulario)
                 if ev.decision is Decision.INFRACCION else None)
        if marca:
            print(f"  REVISION: {motivo_emergencia(marca)}")
            resumen[inf.traza.track_id] = "REVISION"
            print()
            continue

        print(f"  {ev.decision.value}: {ev.motivo}")
        resumen[inf.traza.track_id] = ev.decision.value
        if ev.decision is Decision.INFRACCION and ev.evidencia is not None:
            e = ev.evidencia
            print(f"    foto1={e.foto1} (TIR {tir.get(e.foto1)})   "
                  f"foto2={e.foto2} (TIR {tir.get(e.foto2)})   "
                  f"video={e.video_desde}..{e.video_hasta}   {e.calidad_foto1.value}")
            if args.patente:
                # `foto1` es el frame del acta: el vehiculo con el rojo iniciado y
                # todavia sin terminar de cruzar. Es donde la camara enfrenta mejor
                # la chapa.
                patentes[inf.traza.track_id] = leer_dominio(inf.traza, e.foto1)
        print()

    guardar_frames()
    return 0


def dibujar(salida, imagenes, trazas, config, tir, infractores, resumen,
            patentes=None):
    """Guarda cada frame con lo que el sistema vio y lo que decidio."""
    salida.mkdir(parents=True, exist_ok=True)
    verde, gris, rojo, amarillo = (90, 220, 90), (150, 150, 150), (60, 60, 235), (0, 200, 235)

    for indice in sorted(imagenes):
        img = imagenes[indice].copy()
        # La salida se dibuja entera: sus tramos encadenados son por donde el
        # vehiculo puede despejar la bocacalle, de frente o doblando.
        tramos = [(config.linea, "DESDE")]
        tramos += [(t, "HASTA" if i == 0 else "")
                   for i, t in enumerate(config.tramos_salida)]
        for linea, etiqueta in tramos:
            cv2.line(img, (linea.x1, linea.y1), (linea.x2, linea.y2), amarillo, 5)
            if etiqueta:
                cv2.putText(img, etiqueta, (linea.x1 + 10, linea.y1 - 14),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.2, amarillo, 3)

        for traza in trazas:
            d = traza.en_frame(indice)
            if d is None:
                continue
            # Verde = infractor, rojo = a revision, gris = cruzo por ahi sin mas.
            estado = resumen.get(traza.track_id)
            color = (rojo if estado == "REVISION"
                     else verde if traza.track_id in infractores else gris)
            grosor = 6 if color is not gris else 2
            cv2.rectangle(img, (int(d.x1), int(d.y1)), (int(d.x2), int(d.y2)),
                          color, grosor)
            # El punto es lo que decide el cruce: las ruedas, sobre el asfalto.
            cx, cy = d.centro_inferior()
            cv2.circle(img, (int(cx), int(cy)), 12, color, -1)
            texto = f"#{traza.track_id}"
            if traza.track_id in infractores:
                texto += f" {estado or ''}"
            cv2.putText(img, texto, (int(d.x1), max(44, int(d.y1) - 14)),
                        cv2.FONT_HERSHEY_SIMPLEX, 1.4, color, 4)
            # El dominio va DEBAJO de la caja, para no taparse con la etiqueta de
            # estado y para quedar del lado donde esta la chapa.
            dominio = (patentes or {}).get(traza.track_id)
            if dominio:
                cv2.putText(img, dominio, (int(d.x1), min(int(d.y2) + 48,
                                                          img.shape[0] - 10)),
                            cv2.FONT_HERSHEY_SIMPLEX, 1.3, color, 4)

        valor = tir.get(indice)
        cabecera = (f"frame {indice}   TIR "
                    + (f"{valor:.1f}s  {'ROJO' if valor > 0 else 'amarillo'}"
                       if valor is not None else "sin determinar"))
        cv2.rectangle(img, (0, 0), (1100, 90), (0, 0, 0), -1)
        cv2.putText(img, cabecera, (20, 62), cv2.FONT_HERSHEY_SIMPLEX, 1.6,
                    (255, 255, 255), 4)
        cv2.imwrite(str(salida / f"{indice:03d}.jpg"), img)
    return len(imagenes)


if __name__ == "__main__":
    raise SystemExit(main())
