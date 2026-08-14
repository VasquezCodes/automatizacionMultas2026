"""Lectura del TIR por correlación normalizada con máscara.

No binariza ni segmenta: desliza cada plantilla sobre la banda en gris. La
máscara excluye el fondo del cálculo, así que el resultado no depende de que
atrás haya cielo quemado o asfalto — solo del contraste entre el relleno
blanco de la letra y su anillo negro, que es idéntico en ambos casos.
"""

import re
from pathlib import Path

import cv2
import numpy as np

RAIZ = Path("D:/automatizacionMultas2026/img")
PL = Path("D:/automatizacionMultas2026/plantillas")
ALTO = 36            # alto real de los dígitos en la banda del TIR (2560x1440)
BANDA = (160, 225)   # y
VENTANA = (95, 245)  # x — solo el número: excluye "TIR:" a la izquierda y "seg." a la derecha


def preparar() -> dict:
    """Plantilla = imagen (relleno 255 / anillo 0) + máscara que ignora el fondo."""
    out = {}
    for p in sorted(PL.glob("*.png")):
        simbolo = "." if p.stem == "punto" else p.stem
        sil = cv2.imread(str(p), cv2.IMREAD_GRAYSCALE)
        sil = ((sil > 127) * 255).astype(np.uint8)
        h, w = sil.shape
        sil = cv2.resize(sil, (max(int(round(w * ALTO / h)), 3), ALTO),
                         interpolation=cv2.INTER_NEAREST)
        sil = cv2.copyMakeBorder(sil, 3, 3, 3, 3, cv2.BORDER_CONSTANT, value=0)
        anillo = cv2.dilate(sil, np.ones((5, 5), np.uint8)) - sil
        out[simbolo] = (sil, ((sil | anillo) > 0).astype(np.uint8) * 255)
    return out


def picos(gris, tpls, umbral=0.35):
    todos = []
    for simbolo, (img, msk) in tpls.items():
        if gris.shape[0] < img.shape[0] or gris.shape[1] < img.shape[1]:
            continue
        r = cv2.matchTemplate(gris, img, cv2.TM_SQDIFF_NORMED, mask=msk)
        r = np.nan_to_num(r, nan=1.0, posinf=1.0, neginf=1.0)
        for y, x in zip(*np.where(r < umbral)):
            todos.append((float(r[y, x]), int(x), simbolo, img.shape[1]))
    todos.sort()
    elegidos = []
    for sc, x, simbolo, w in todos:
        if all(abs(x - xx) >= w * 0.55 for _, xx, _, _ in elegidos):
            elegidos.append((sc, x, simbolo, w))
    elegidos.sort(key=lambda e: e[1])
    return elegidos


def componer(elegidos) -> str | None:
    """El formato es siempre <enteros>.<una décima>: la última cifra es la décima."""
    digitos = [e for e in elegidos if e[2].isdigit()]
    if not digitos:
        return None
    if len(digitos) == 1:
        return digitos[0][2]
    return "".join(e[2] for e in digitos[:-1]) + "." + digitos[-1][2]


ESPERADO = {"000009-f02": 65.5, "000009-f10": 63.5, "000009-f14": 64.0,
            "000009-f15": 65.0, "000009-f18": 64.5, "000002-f00": 5.5,
            "000002-f01": 2.5, "000002-f02": 3.5, "000002-f03": 2.0,
            "000002-f04": 3.0, "000002-f06": 4.0, "000002-f07": 6.5,
            "000002-f13": 4.5, "000006-f03": 0.0}

if __name__ == "__main__":
    tpls = preparar()
    ok = 0
    for pat, esp in ESPERADO.items():
        arch = list((RAIZ / "fv").glob(f"*{pat}-*.jpg"))[0]
        gris = cv2.cvtColor(
            cv2.imread(str(arch))[BANDA[0]:BANDA[1], VENTANA[0]:VENTANA[1]],
            cv2.COLOR_BGR2GRAY)
        el = picos(gris, tpls)
        txt = componer(el)
        leido = float(txt) if txt and re.fullmatch(r"\d+\.?\d*", txt) else None
        bien = leido == esp
        ok += bien
        print(f"  {pat}: esp={esp:5} leído={leido}  {'OK' if bien else 'FALLA'}  crudo='{txt}'")
    print(f"\n{ok}/{len(ESPERADO)} correctos")
