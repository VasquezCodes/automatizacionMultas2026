"""Recorta los glifos del overlay y los guarda como candidatos a plantilla.

Uso: uv run python scripts/extraer_plantillas.py <imagen.jpg> [más imágenes...]

Coordenadas medidas sobre 113 imágenes reales de Berazategui y Florencio Varela
(2026-08-14). Las cuatro líneas del bloque superior izquierdo caen en los mismos
píxeles en ambas localidades, con la misma fuente y el mismo tamaño, sobre imágenes
de 2560x1440. Ver spec §13.bis.

Los dígitos de las cuatro líneas son la misma fuente, así que conviene extraer de
todas: `ROJO: 88` y `VERDE: 30` aportan el 8 y el 0, que rara vez aparecen en el TIR.

IMPORTANTE — sobre qué imágenes correr esto:
    Solo sirven las de FONDO OSCURO en la zona del overlay. El texto es blanco con
    contorno negro: sobre cielo quemado el relleno se confunde con el fondo y la
    máscara devuelve el glifo hueco, que no sirve como plantilla. Para elegir
    candidatas, ordenar por la mediana de gris de la banda y tomar las más bajas.

Después hay que renombrar a mano cada recorte con el símbolo que representa
(`0.png`..`9.png`, `punto.png`) y moverlo a `plantillas/`. El alfabeto tiene que
quedar COMPLETO antes de usarse: con plantillas faltantes, un dígito ausente se
matchea contra el más parecido de los presentes y el lector devuelve un número
equivocado con confianza alta.
"""

import sys
from pathlib import Path

import cv2
import numpy as np

# Bandas verticales de las cuatro líneas del overlay superior izquierdo,
# para imágenes de 2560x1440.
BANDAS = {
    "ROJO": (15, 60),
    "AMARILLO": (64, 110),
    "VERDE": (114, 160),
    "TIR": (165, 220),
}
X_FIN = 520
UMBRAL_BLANCO = 200
ANCHO_MINIMO = 4
ALTO_MINIMO = 14


def segmentar(mascara: np.ndarray) -> list[np.ndarray]:
    """Corta la banda en glifos por columnas sin tinta y recorta verticalmente."""
    columnas = (mascara == 255).sum(axis=0)
    tramos, inicio = [], None
    for x, tinta in enumerate(columnas):
        if tinta > 0 and inicio is None:
            inicio = x
        elif tinta == 0 and inicio is not None:
            if x - inicio >= ANCHO_MINIMO:
                tramos.append((inicio, x))
            inicio = None
    if inicio is not None:
        tramos.append((inicio, len(columnas)))

    glifos = []
    for a, b in tramos:
        sub = mascara[:, a:b]
        filas = np.where(sub.any(axis=1))[0]
        if filas.size < ALTO_MINIMO:
            continue
        glifos.append(sub[filas.min() : filas.max() + 1])
    return glifos


def main(rutas: list[str]) -> int:
    salida = Path("plantillas/_sin_clasificar")
    salida.mkdir(parents=True, exist_ok=True)
    total = 0

    for ruta in rutas:
        imagen = cv2.imread(ruta)
        if imagen is None:
            print(f"no se pudo leer: {ruta}")
            continue
        alto, ancho = imagen.shape[:2]
        if (ancho, alto) != (2560, 1440):
            print(f"{ruta}: {ancho}x{alto} — las bandas están medidas para 2560x1440")
            continue

        for linea, (y0, y1) in BANDAS.items():
            gris = cv2.cvtColor(imagen[y0:y1, 0:X_FIN], cv2.COLOR_BGR2GRAY)
            if np.median(gris) > 150:
                print(f"{Path(ruta).name} / {linea}: fondo claro, se saltea")
                continue
            mascara = ((gris >= UMBRAL_BLANCO) * 255).astype(np.uint8)
            for i, glifo in enumerate(segmentar(mascara)):
                destino = salida / f"{Path(ruta).stem[:20]}_{linea}_{i:02d}.png"
                cv2.imwrite(str(destino), glifo)
                total += 1

    print(f"\n{total} glifos en {salida}")
    print("Renombrarlos a 0.png..9.png y punto.png, y moverlos a plantillas/")
    return 0


if __name__ == "__main__":
    if len(sys.argv) < 2:
        print(__doc__)
        raise SystemExit(2)
    raise SystemExit(main(sys.argv[1:]))
