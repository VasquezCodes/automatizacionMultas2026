"""Mide, sobre los casos archivados, que patente habria cargado cada regla.

POR QUE EXISTE

El 20/08 cambio la regla que decide que lectura de la chapa se carga en el acta.
Antes se recorria la lista de resultados de PlateRecognizer y se tomaba EL PRIMERO
CON FORMATO ARGENTINO, mirara lo que mirara el score. Ahora manda el score, y si
la mejor lectura no tiene forma argentina el caso va a REVISION.

El cambio se hizo por un caso concreto —una chapa chilena que se cargo como
`PXG255` y se aprobo sola— pero no habia con que medirlo: de toda la respuesta de
la API se guardaba el texto ganador y su score, y nada mas. Desde el 20/08 el
veredicto archivado guarda la respuesta entera, en el orden en que llego, y este
script la relee.

QUE COMPARA, EXACTAMENTE

La unidad NO es la lectura de un frame: es la CHAPA de un vehiculo, leida en hasta
cinco frames. Elegir entre esos frames lo hace `lector_dominio.decidir`, y despues
`patente_local.resolver` decide si lo que salio se puede cargar solo —formato,
`SCORE_MINIMO`, y letras ambiguas confirmadas desde otro frame—. Una discrepancia
en un frame que igual perdia no cambia ninguna acta.

Por eso esto NO reimplementa esa cadena: la LLAMA. Se sintetiza lo que cada regla
habria devuelto por frame y se se lo pasa a la `decidir` de verdad. Lo unico que se
replica a mano es la regla de seleccion, que son cuatro lineas.

UNA ADVERTENCIA SOBRE LO QUE ESTO NO ES

La comparacion corre con el `resolver` de HOY en las dos ramas. O sea: no dice que
habria pasado el 19/08, dice que pasa hoy con una regla de seleccion y con la otra.
Es la comparacion que sirve para decidir si conviene conservar el cambio, y no un
registro historico.

Tampoco se puede medir hacia atras: los casos archivados antes del 20/08 no tienen
el campo, y la respuesta de la API de ese momento no se puede reconstruir. La
medicion arranca vacia y se llena sola con el uso.

USO

    uv run python scripts/medir_seleccion_patente.py datos/casos
    uv run python scripts/medir_seleccion_patente.py datos/casos --discrepancias
"""

import argparse
import json
import sys
from collections import Counter
from pathlib import Path

from triage.lector_dominio import decidir
from triage.patente import ResultadoPatente

# Cuando el primer candidato le gana al segundo por menos que esto, el lector no
# esta eligiendo entre dos lecturas: esta dudando entre dos caracteres.
#
# El umbral sale de UN caso medido y no esta calibrado sobre una muestra: en la
# chapa chilena de `812/B` la API contesto 0.765 / 0.737 / 0.699 / 0.671, o sea
# 0.028 entre las dos primeras. Esta aca para que el script REPORTE la
# distribucion y se pueda elegir un umbral con datos. Nada decide con el.
MARGEN_ESTRECHO = 0.05


# --- las dos reglas de seleccion, que es lo unico que se replica a mano --------


def regla_vieja(detecciones: list[dict]) -> dict | None:
    """El PRIMER resultado con formato argentino. Sin mirar el score.

    Copia de `patente.elegir_candidato` tal como estaba hasta el 20/08. El orden de
    la lista es el de la API, que por eso se guarda sin reordenar.
    """
    for d in detecciones:
        if d.get("formato_valido"):
            return d
    return _mayor_score(detecciones)


def regla_nueva(detecciones: list[dict]) -> dict | None:
    """El de MAYOR score, tenga o no formato argentino."""
    return _mayor_score(detecciones)


def _mayor_score(detecciones: list[dict]) -> dict | None:
    # `max` sin `key` estable: ante empate se queda con el primero, igual que
    # `max()` en el codigo real.
    return max(detecciones, key=lambda d: d.get("score") or 0.0, default=None)


# --- la cadena real, que NO se replica: se llama -------------------------------


def patente_del_acta(chapa: list[dict], regla) -> str | None:
    """La patente que terminaria en el formulario, o None si el caso va a REVISION.

    `chapa` son las lecturas de UN vehiculo, una por frame. Se arma con lo que cada
    regla habria devuelto en cada frame y se llama a `lector_dominio.decidir`, que
    es quien elige entre frames y quien aplica `resolver`. Reimplementar eso aca
    seria abrir la puerta a que las dos copias se separen sin que nadie se entere,
    y entonces el numero que este script imprime hablaria de una cadena que no
    existe.
    """
    intentadas = []
    for lectura in chapa:
        elegida = regla(lectura.get("detecciones") or [])
        if elegida is None:
            intentadas.append((lectura.get("frame"), ResultadoPatente(None, 0.0, False)))
            continue
        intentadas.append((
            lectura.get("frame"),
            ResultadoPatente(
                texto=elegida.get("texto") or None,
                score=elegida.get("score") or 0.0,
                formato_valido=bool(elegida.get("formato_valido")),
            ),
        ))
    if not intentadas:
        return None
    resuelto = decidir(intentadas)
    return resuelto.texto if resuelto.confiable else None


# --- leer los casos archivados -------------------------------------------------


def chapas_del_caso(veredicto: dict):
    """Las lecturas agrupadas POR VEHICULO. Cada grupo es una chapa.

    Agrupar importa: la unidad de la decision es la chapa, no el frame. Y hay que
    hacerlo con cuidado en las rafagas con varios infractores, donde las lecturas
    viven en dos lugares —`actas[i]` las de los que se multan, y el nivel de arriba
    las de los que no llegaron a acta, mezcladas y etiquetadas con `vehiculo`—.
    """
    arriba = veredicto.get("lecturas_patente") or []
    sueltas, por_vehiculo = [], {}
    for lectura in arriba:
        vehiculo = lectura.get("vehiculo")
        if vehiculo is None:
            sueltas.append(lectura)          # caso normal: un solo infractor
        else:
            por_vehiculo.setdefault(vehiculo, []).append(lectura)
    if sueltas:
        yield sueltas
    for vehiculo in sorted(por_vehiculo):
        yield por_vehiculo[vehiculo]
    for acta in veredicto.get("actas") or []:
        propias = acta.get("lecturas_patente") or []
        if propias:
            yield propias


def margen_de_la_chapa(chapa: list[dict]) -> float | None:
    """Cuanto le saca la mejor lectura a la segunda, en la deteccion que se eligio.

    Se mide sobre la deteccion que la regla ELIGE y en el frame que gana, no sobre
    la primera de la lista: si la API detecto dos chapas en el recorte, la duda que
    importa es la de la que se va a cargar.
    """
    mejor, mejor_score = None, -1.0
    for lectura in chapa:
        elegida = regla_nueva(lectura.get("detecciones") or [])
        if elegida and (elegida.get("score") or 0.0) > mejor_score:
            mejor, mejor_score = elegida, elegida.get("score") or 0.0
    if not mejor:
        return None
    scores = sorted(
        (c.get("score") or 0.0 for c in (mejor.get("candidatos") or [])), reverse=True
    )
    return scores[0] - scores[1] if len(scores) >= 2 else None


def medir(raiz: Path):
    cuenta = Counter()
    discrepancias = []
    margenes = []

    for ruta in sorted(raiz.glob("*/veredicto.json")):
        cuenta["casos"] += 1
        try:
            veredicto = json.loads(ruta.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            cuenta["ilegibles"] += 1
            continue

        chapas = [c for c in chapas_del_caso(veredicto) if c]
        if not chapas:
            # Archivado antes del cambio, o el caso no llego a leer ninguna chapa.
            cuenta["sin_el_campo"] += 1
            continue
        cuenta["casos_con_lecturas"] += 1

        for chapa in chapas:
            if not any(l.get("detecciones") for l in chapa):
                cuenta["chapas_sin_respuesta"] += 1
                continue
            cuenta["chapas"] += 1

            antes = patente_del_acta(chapa, regla_vieja)
            ahora = patente_del_acta(chapa, regla_nueva)
            if antes == ahora:
                cuenta["coinciden"] += 1
            else:
                cuenta["difieren"] += 1
                if antes and not ahora:
                    cuenta["la_nueva_manda_a_revision"] += 1
                elif ahora and not antes:
                    cuenta["la_nueva_carga_y_la_vieja_no"] += 1
                else:
                    cuenta["cargan_patentes_distintas"] += 1
                discrepancias.append(
                    (ruta.parent.name, chapa[0].get("frame"), antes, ahora)
                )

            margen = margen_de_la_chapa(chapa)
            if margen is not None:
                margenes.append(margen)
                if margen < MARGEN_ESTRECHO:
                    cuenta["margen_estrecho"] += 1

    return cuenta, discrepancias, margenes


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    p.add_argument("carpeta", type=Path, help="la carpeta de casos archivados")
    p.add_argument("--discrepancias", action="store_true",
                   help="lista chapa por chapa donde las dos reglas no coinciden")
    args = p.parse_args()

    if not args.carpeta.is_dir():
        print(f"no existe la carpeta {args.carpeta}", file=sys.stderr)
        return 2

    cuenta, discrepancias, margenes = medir(args.carpeta)

    print(f"casos archivados            {cuenta['casos']}")
    print(f"  ilegibles                 {cuenta['ilegibles']}")
    print(f"  sin lecturas guardadas    {cuenta['sin_el_campo']}   "
          f"(archivados antes del 20/08, o sin lectura de chapa)")
    print(f"  con lecturas guardadas    {cuenta['casos_con_lecturas']}")
    print()
    if not cuenta["chapas"]:
        print("Todavia no hay ninguna chapa con respuesta guardada. La medicion")
        print("arranca vacia y se llena sola a medida que el bot procese casos.")
        return 0

    print(f"chapas leidas               {cuenta['chapas']}   "
          f"(un vehiculo cada una, hasta 5 frames)")
    print(f"  la API no contesto nada   {cuenta['chapas_sin_respuesta']}")
    print(f"  las dos reglas coinciden  {cuenta['coinciden']}"
          f"   ({100 * cuenta['coinciden'] / cuenta['chapas']:.1f}%)")
    print(f"  difieren                  {cuenta['difieren']}"
          f"   ({100 * cuenta['difieren'] / cuenta['chapas']:.1f}%)")
    print(f"    la nueva manda a revision y la vieja cargaba   "
          f"{cuenta['la_nueva_manda_a_revision']}   <- lo que CUESTA el cambio")
    print(f"    la nueva carga y la vieja mandaba a revision   "
          f"{cuenta['la_nueva_carga_y_la_vieja_no']}")
    print(f"    las dos cargan, con patentes DISTINTAS         "
          f"{cuenta['cargan_patentes_distintas']}   <- una de las dos multa mal")
    print()
    if margenes:
        margenes.sort()
        mediana = margenes[len(margenes) // 2]
        print(f"margen entre las dos mejores lecturas de la chapa que se elige "
              f"({len(margenes)} chapas)")
        print(f"  mediana                   {mediana:.3f}")
        print(f"  por debajo de {MARGEN_ESTRECHO}         {cuenta['margen_estrecho']}"
              f"   ({100 * cuenta['margen_estrecho'] / len(margenes):.1f}%)"
              f"   <- el lector duda entre caracteres")

    if args.discrepancias and discrepancias:
        print()
        print("donde difieren:")
        for caso, frame, antes, ahora in discrepancias:
            print(f"  {caso[:66]:<66} f{frame}  vieja={antes!s:<10} nueva={ahora}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
