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


def componer(silueta: np.ndarray, fondo: np.ndarray, rng: random.Random) -> np.ndarray:
    """Quema un glifo sobre un fondo real, imitando cómo lo hace la cámara."""
    alto_glifo = rng.randint(ALTO - 12, ALTO - 4)
    h, w = silueta.shape
    ancho_glifo = max(int(round(w * alto_glifo / h)), 3)
    s = cv2.resize(silueta, (ancho_glifo, alto_glifo), interpolation=cv2.INTER_NEAREST)

    lienzo = np.zeros((ALTO, ANCHO), np.uint8)
    y0 = rng.randint(0, ALTO - alto_glifo)
    x0 = rng.randint(0, max(ANCHO - ancho_glifo, 0))
    ancho_util = min(ancho_glifo, ANCHO - x0)
    lienzo[y0 : y0 + alto_glifo, x0 : x0 + ancho_util] = s[:, :ancho_util]

    anillo = cv2.dilate(lienzo, np.ones((rng.choice([3, 5, 5, 7]),) * 2, np.uint8)) - lienzo

    out = fondo.astype(np.int16).copy()
    out[anillo > 0] = rng.randint(0, 70)            # contorno oscuro
    out[lienzo > 0] = rng.randint(195, 255)         # relleno claro
    out = out.astype(np.uint8)

    if rng.random() < 0.8:
        out = cv2.GaussianBlur(out, (0, 0), rng.uniform(0.3, 1.3))
    if rng.random() < 0.6:
        calidad = rng.randint(35, 92)
        _, buf = cv2.imencode(".jpg", out, [cv2.IMWRITE_JPEG_QUALITY, calidad])
        out = cv2.imdecode(buf, cv2.IMREAD_GRAYSCALE)
    if rng.random() < 0.5:
        out = np.clip(
            out.astype(np.int16) + np.random.normal(0, rng.uniform(2, 9), out.shape),
            0, 255,
        ).astype(np.uint8)
    return out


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
