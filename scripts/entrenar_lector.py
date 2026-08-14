"""Entrena un clasificador de dígitos del overlay con datos sintéticos.

El problema no es la variedad de formas —son once símbolos de una fuente fija—
sino la variedad de fondos: el mismo dígito aparece como relleno blanco sobre
asfalto y como puro contorno sobre cielo quemado. Los dos enfoques anteriores
fallaron porque cada uno asumía una de las dos apariencias.

Acá la variabilidad se fabrica. Las siluetas verificadas se componen sobre
recortes de fondo tomados de las propias imágenes de ráfaga, reproduciendo cómo
el sistema quema el texto: relleno claro, contorno oscuro, y encima el desenfoque
y los artefactos de compresión de la cámara. Las dos apariencias salen solas
según qué fondo toque.

Uso:
    uv run python scripts/entrenar_lector.py --imagenes img --plantillas plantillas
"""

import argparse
import random
from pathlib import Path

import cv2
import numpy as np
import torch
import torch.nn as nn

ALTO = 40
ANCHO = 32
SIMBOLOS = [str(d) for d in range(10)] + ["."]
CLASES = SIMBOLOS + ["fondo"]


def cargar_siluetas(directorio: Path) -> dict[str, np.ndarray]:
    siluetas = {}
    for ruta in sorted(directorio.glob("*.png")):
        simbolo = "." if ruta.stem == "punto" else ruta.stem
        if simbolo not in SIMBOLOS:
            continue
        g = cv2.imread(str(ruta), cv2.IMREAD_GRAYSCALE)
        if g is not None:
            siluetas[simbolo] = ((g > 127) * 255).astype(np.uint8)
    return siluetas


def cargar_fondos(directorio: Path, cuantos: int = 4000) -> list[np.ndarray]:
    """Recortes de las propias imágenes, fuera de las bandas de overlay.

    Usar fondos reales es lo que hace que el modelo vea de verdad el cielo
    quemado, el asfalto y el follaje, en vez de un ruido sintético que no se
    parece a nada.
    """
    rutas = sorted(directorio.rglob("*.jpg"))
    fondos: list[np.ndarray] = []
    if not rutas:
        return fondos
    rng = random.Random(0)
    while len(fondos) < cuantos and rutas:
        img = cv2.imread(str(rng.choice(rutas)), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        alto, ancho = img.shape
        for _ in range(40):
            y = rng.randint(0, alto - ALTO - 1)
            x = rng.randint(0, ancho - ANCHO - 1)
            fondos.append(img[y : y + ALTO, x : x + ANCHO])
            if len(fondos) >= cuantos:
                break
    return fondos


SUPER = 4   # factor de supermuestreo para obtener bordes suaves al reducir


def componer(silueta: np.ndarray, fondo: np.ndarray, rng: random.Random) -> np.ndarray:
    """Quema un glifo sobre un fondo real, imitando cómo lo hace la cámara.

    Tres detalles importan más de lo que parece, y son la diferencia entre un
    sintético que se parece al render real y uno que no:

    - **Bordes suaves.** El glifo se arma a 4x y se reduce con INTER_AREA, lo que
      produce el antialiasing real en vez de un recorte duro. Después se compone
      por mezcla alfa, no por asignación.
    - **Contorno de grosor continuo.** Sale de una transformada de distancia, así
      que puede medir 1.7 píxeles y no solo 1, 2 o 3.
    - **Croma degradado.** El códec submuestrea color 4:2:0 y eso ensucia el
      borde; se simula pasando por un submuestreo antes de volver a gris.
    """
    alto_glifo = rng.randint(ALTO - 13, ALTO - 3)
    h, w = silueta.shape
    ancho_glifo = max(int(round(w * alto_glifo / h)), 3)

    grande = cv2.resize(
        silueta, (ancho_glifo * SUPER, alto_glifo * SUPER), interpolation=cv2.INTER_NEAREST
    )
    lienzo_g = np.zeros((ALTO * SUPER, ANCHO * SUPER), np.uint8)
    y0 = rng.randint(0, ALTO - alto_glifo) * SUPER
    x0 = rng.randint(0, max(ANCHO - ancho_glifo, 0)) * SUPER
    util = min(grande.shape[1], ANCHO * SUPER - x0)
    lienzo_g[y0 : y0 + grande.shape[0], x0 : x0 + util] = grande[:, :util]

    # Contorno: banda de grosor fraccionario alrededor del glifo.
    grosor = rng.uniform(1.2, 3.4) * SUPER
    fuera = cv2.distanceTransform((lienzo_g == 0).astype(np.uint8), cv2.DIST_L2, 3)
    anillo_g = ((fuera > 0) & (fuera <= grosor)).astype(np.uint8) * 255

    alfa_relleno = cv2.resize(lienzo_g, (ANCHO, ALTO), interpolation=cv2.INTER_AREA) / 255.0
    alfa_anillo = cv2.resize(anillo_g, (ANCHO, ALTO), interpolation=cv2.INTER_AREA) / 255.0

    out = fondo.astype(np.float32)
    out = out * (1 - alfa_anillo) + rng.uniform(0, 70) * alfa_anillo
    out = out * (1 - alfa_relleno) + rng.uniform(190, 255) * alfa_relleno

    if rng.random() < 0.7:                       # submuestreo de croma del códec
        color = cv2.cvtColor(np.clip(out, 0, 255).astype(np.uint8), cv2.COLOR_GRAY2BGR)
        yuv = cv2.cvtColor(color, cv2.COLOR_BGR2YUV)
        for canal in (1, 2):
            chico = cv2.resize(yuv[:, :, canal], (ANCHO // 2, ALTO // 2),
                               interpolation=cv2.INTER_AREA)
            yuv[:, :, canal] = cv2.resize(chico, (ANCHO, ALTO), interpolation=cv2.INTER_LINEAR)
        out = cv2.cvtColor(cv2.cvtColor(yuv, cv2.COLOR_YUV2BGR),
                           cv2.COLOR_BGR2GRAY).astype(np.float32)

    out = np.clip(out, 0, 255).astype(np.uint8)
    if rng.random() < 0.85:
        out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.4, 1.6))
    if rng.random() < 0.7:
        _, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, rng.randint(30, 92)])
        out = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    if rng.random() < 0.5:
        out = np.clip(
            out.astype(np.int16) + np.random.normal(0, rng.uniform(2, 10), out.shape),
            0, 255,
        ).astype(np.uint8)
    return out


def cosechar_reales(dir_imagenes: Path, dir_plantillas: Path) -> tuple[list, list]:
    """Recorta glifos reales, etiquetados por el lector de correlación.

    Ese lector cubre poco pero acierta mucho, así que sirve de maestro: lo que
    reconoce con buen puntaje se guarda como ejemplo real y etiquetado. Es la
    forma más directa de cerrar la brecha entre el sintético y la imagen de
    cámara, porque estos ejemplos SON imagen de cámara.
    """
    import sys

    sys.path.insert(0, str(Path(__file__).parent.parent / "src"))
    from triage.overlay.digitos import cargar_plantillas, preparar_para_correlacion
    from triage.overlay.lector import ALTO_DIGITO, BANDA_Y, VENTANA_X, _picos

    plantillas = cargar_plantillas(dir_plantillas)
    X, y = [], []
    for ruta in sorted(dir_imagenes.rglob("*.jpg")):
        img = cv2.imread(str(ruta), cv2.IMREAD_GRAYSCALE)
        if img is None:
            continue
        alto, ancho = img.shape
        by0, bx0 = int(alto * BANDA_Y[0]), int(ancho * VENTANA_X[0])
        banda = img[by0 : int(alto * BANDA_Y[1]), bx0 : int(ancho * VENTANA_X[1])]
        preparadas = preparar_para_correlacion(plantillas, max(int(round(alto * ALTO_DIGITO)), 8))
        for puntaje, x, simbolo, w in _picos(banda, preparadas):
            if puntaje > 0.28 or simbolo not in SIMBOLOS:
                continue
            cx, cy = bx0 + x + w // 2, by0 + banda.shape[0] // 2
            y0, x0 = cy - ALTO // 2, cx - ANCHO // 2
            if y0 < 0 or x0 < 0 or y0 + ALTO > alto or x0 + ANCHO > ancho:
                continue
            X.append(img[y0 : y0 + ALTO, x0 : x0 + ANCHO])
            y.append(SIMBOLOS.index(simbolo))

        # Negativos de la misma banda: las letras de "TIR:" y "seg.". Sin esto el
        # modelo clasifica la `s` como un 5 y ensucia el final de cada lectura,
        # porque nunca vio una letra y devuelve el dígito más parecido.
        detectados = [x for _, x, s, _ in _picos(banda, preparadas) if s in SIMBOLOS]
        negativos = 0
        for x in range(0, banda.shape[1] - ANCHO, 6):
            if any(abs(x - d) < 22 for d in detectados):
                continue
            cy = by0 + banda.shape[0] // 2
            y0, x0 = cy - ALTO // 2, bx0 + x
            if y0 < 0 or y0 + ALTO > alto or x0 + ANCHO > ancho:
                continue
            recorte = img[y0 : y0 + ALTO, x0 : x0 + ANCHO]
            if recorte.std() > 12 and negativos < 4:   # acotados: si dominan, el modelo rechaza todo
                X.append(recorte)
                y.append(len(SIMBOLOS))
                negativos += 1
    return X, y


def generar(siluetas, fondos, por_clase=3000, semilla=0):
    rng = random.Random(semilla)
    np.random.seed(semilla)
    X, y = [], []
    for indice, simbolo in enumerate(SIMBOLOS):
        if simbolo not in siluetas:
            continue
        for _ in range(por_clase):
            X.append(componer(siluetas[simbolo], rng.choice(fondos), rng))
            y.append(indice)
    for _ in range(por_clase * 3):                  # la clase "fondo" pesa más
        X.append(rng.choice(fondos))
        y.append(len(SIMBOLOS))
    X = np.stack(X).astype(np.float32) / 255.0
    return torch.from_numpy(X).unsqueeze(1), torch.tensor(y)


class Red(nn.Module):
    """Chica a propósito: once símbolos de una fuente fija no necesitan más."""

    def __init__(self, clases=len(CLASES)):
        super().__init__()
        self.cuerpo = nn.Sequential(
            nn.Conv2d(1, 16, 3, padding=1), nn.BatchNorm2d(16), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(16, 32, 3, padding=1), nn.BatchNorm2d(32), nn.ReLU(), nn.MaxPool2d(2),
            nn.Conv2d(32, 64, 3, padding=1), nn.BatchNorm2d(64), nn.ReLU(),
            nn.AdaptiveAvgPool2d((4, 3)),
        )
        self.cabeza = nn.Sequential(nn.Flatten(), nn.Dropout(0.3), nn.Linear(64 * 12, clases))

    def forward(self, x):
        return self.cabeza(self.cuerpo(x))


def main() -> int:
    p = argparse.ArgumentParser()
    p.add_argument("--imagenes", default="img")
    p.add_argument("--plantillas", default="plantillas")
    p.add_argument("--salida", default="modelos/lector_overlay.pt")
    p.add_argument("--epocas", type=int, default=8)
    p.add_argument("--por-clase", type=int, default=3000)
    args = p.parse_args()

    siluetas = cargar_siluetas(Path(args.plantillas))
    faltan = set(SIMBOLOS) - set(siluetas)
    if faltan:
        print(f"faltan siluetas: {sorted(faltan)}")
        return 1
    fondos = cargar_fondos(Path(args.imagenes))
    if not fondos:
        print(f"no se encontraron imágenes en {args.imagenes}")
        return 1
    print(f"{len(siluetas)} siluetas, {len(fondos)} recortes de fondo")

    X, y = generar(siluetas, fondos, args.por_clase)

    Xr, yr = cosechar_reales(Path(args.imagenes), Path(args.plantillas))
    if Xr:
        # Se repiten para que pesen frente al sintético, que es mucho más
        # abundante: son pocos pero son los únicos ejemplos de cámara real.
        repes = max(1, len(X) // (len(Xr) * 6))
        Xr_t = torch.from_numpy(np.stack(Xr).astype(np.float32) / 255.0).unsqueeze(1)
        yr_t = torch.tensor(yr)
        X = torch.cat([X] + [Xr_t] * repes)
        y = torch.cat([y] + [yr_t] * repes)
        print(f"{len(Xr)} recortes reales auto-etiquetados, repetidos x{repes}")

    corte = int(len(X) * 0.9)
    perm = torch.randperm(len(X))
    X, y = X[perm], y[perm]
    Xtr, ytr, Xva, yva = X[:corte], y[:corte], X[corte:], y[corte:]
    print(f"entrenamiento {len(Xtr)}, validación {len(Xva)}")

    modelo = Red()
    opt = torch.optim.AdamW(modelo.parameters(), lr=2e-3, weight_decay=1e-4)
    perdida = nn.CrossEntropyLoss()
    lote = 256

    for epoca in range(args.epocas):
        modelo.train()
        orden = torch.randperm(len(Xtr))
        for i in range(0, len(Xtr), lote):
            idx = orden[i : i + lote]
            opt.zero_grad()
            salida = modelo(Xtr[idx])
            l = perdida(salida, ytr[idx])
            l.backward()
            opt.step()
        modelo.eval()
        with torch.no_grad():
            acierto = (modelo(Xva).argmax(1) == yva).float().mean().item()
        print(f"  época {epoca + 1}/{args.epocas}  validación={acierto:.4f}")

    Path(args.salida).parent.mkdir(parents=True, exist_ok=True)
    torch.save({"estado": modelo.state_dict(), "clases": CLASES,
                "alto": ALTO, "ancho": ANCHO}, args.salida)
    print(f"modelo guardado en {args.salida}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
