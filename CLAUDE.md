# Proyecto: triage automático de multas por cruce en rojo

## Contexto

Trabajo de revisión manual de infracciones de semáforo en rojo. Cada evento es una
**ráfaga de imágenes** (frames `f00`, `f01`, `f02`...) capturada por cámaras fijas de
enforcement municipal en provincia de Buenos Aires. Hay entre **20 y 100 cámaras**
distintas, cada una con su ángulo, altura y condiciones de luz.

La tarea humana es decidir, por cada evento, si corresponde multa.

**El objetivo NO es reemplazar el criterio humano.** Es hacer triage: descartar
automáticamente los casos obvios para revisar a mano solo los difíciles. La decisión
final sobre una multa siempre la toma una persona.

## La decisión se descompone en dos preguntas

1. **¿El semáforo estaba en rojo cuando el vehículo cruzó la línea de detención?**
2. **¿En qué momento exacto el vehículo cruzó la línea?**

Hay infracción solo si el cruce ocurrió con el rojo ya iniciado. **Si cruzó en amarillo
no corresponde multa**, aunque los frames posteriores muestren el semáforo en rojo.

## Datos disponibles

### Overlay quemado en el pixel

Cada imagen trae texto grabado en píxeles, en fuente monoespaciada, blanco con contorno
negro, en **posición fija**.

Arriba a la izquierda:

```
ROJO: 88 seg.        <- duración de la fase roja (constante de la esquina)
AMARILLO: 3 seg.     <- duración de la fase amarilla
VERDE: 30 seg.       <- duración de la fase verde
TIR: 0.8 seg.        <- valor propio de este frame (ver abajo)
```

Abajo a la izquierda:

```
Carril 1-2
Av. Eva Peron 3089, Sent. Ascendente, Berazategui - Buenos Aires
Fecha: 2025/08/24 18h 15min 13.8s
```

La **dirección funciona como identificador único de cámara**: permite buscar la
configuración de esa esquina automáticamente, sin intervención manual.

El **timestamp tiene décimas de segundo**, lo que da resolución sub-segundo por frame.

### Convención de nombres de archivo

```
berazategui-semaforo_luz_roja-000002-f09-nodom-a6db4dc9f0.jpg
    |              |             |     |    |
localidad    tipo infracción  evento frame  ?
```

`nodom` aparece en varios archivos — hipótesis a confirmar: "sin dominio", es decir
patente no legible. Si es así, es otro eje de triage gratuito.

## Qué significa TIR (hipótesis principal, PENDIENTE DE VALIDAR)

**TIR = segundos transcurridos desde que arrancó la fase roja, medido en ese frame.**

Evidencia a favor:

- Un frame `f00` (primer frame de la ráfaga) tiene `TIR: 0.0` **con el semáforo en
  amarillo**. Consistente con: el contador vale 0.0 mientras no hay rojo.
- Otro evento tiene `f09` con `TIR: 0.8`, con el semáforo en rojo.
- Implica que **la ráfaga empieza antes del rojo**, capturando la aproximación durante
  el amarillo.

Si la hipótesis es correcta, la regla de decisión queda:

> Encontrar el frame donde el vehículo cruza la línea de detención.
> Leer el TIR **de ese frame**.
> - TIR = 0.0 → cruzó en amarillo → **NO hay infracción**
> - TIR > 0 → cruzó en rojo → **infracción**

No hace falta interpolar ni reconstruir la línea de tiempo del ciclo. El dato viene
calculado por frame desde el controlador del semáforo.

### PRIMER PASO OBLIGATORIO antes de escribir código

Abrir una ráfaga completa (todos los frames de un mismo evento) y tabular a mano:

| Frame | TIR | ¿El vehículo pasó la línea? |
|-------|-----|------------------------------|

Tres resultados posibles:

1. TIR arranca en 0.0, se mantiene unos frames, después sube → **hipótesis confirmada**,
   el diseño se sostiene.
2. Igual que 1 pero el cruce ocurre con TIR = 0.0 → además de confirmar, se encontró un
   caso de rechazo (cruce en amarillo).
3. TIR constante en toda la ráfaga → **hipótesis incorrecta**, hay que replantear el
   diseño entero.

**No escribir el pipeline antes de resolver esto.**

## Qué NO hacer: detección de color del semáforo

Ya se intentó y falla. No reintentar por este camino.

**Por qué falla:** el núcleo de la lámpara encendida se sobreexpone y se quema a blanco.
Medición real sobre una cámara (ROI de 13x13 px sobre cada lámpara):

| Lámpara | Brillo medio | Saturación | Máscara HSV "rojo" |
|---------|--------------|------------|--------------------|
| Rojo (encendida) | 244 | 64 | **7%** de píxeles |
| Amarillo (apagada) | 132 | 139 | **83%** de píxeles |
| Verde (apagada) | 81 | 19 | 0% |

El halo de blooming se derrama sobre la lente de la lámpara de abajo, que **no** está
sobreexpuesta y por lo tanto conserva hue y saturación de rojo perfectos. Una máscara
HSV de rojo señala la lámpara equivocada. No es un problema de umbrales.

Agrava el problema el **submuestreo de croma** de los códecs (4:2:0): a esa distancia
el canal de color se degrada, el de luminancia no.

## Qué SÍ hacer si se necesita leer el semáforo (verificación cruzada)

Medir **posición, no color**: cuál de las tres sub-ROIs del gabinete tiene mayor brillo.
Es una comparación relativa dentro del mismo frame, inmune a balance de blancos,
exposición y sobreexposición. Rojo y amarillo se separan por posición, no por hue.

Validado sobre la cámara de Av. Eva Perón 3089 (Berazategui), coordenadas
`x=1860`, lámparas en `y=396 / 440 / 474`, radio 6 px, imagen 2560x1440:

| Lámpara | Frame con rojo | Frame con amarillo |
|---------|----------------|--------------------|
| Rojo (y=396) | **254** | 129 |
| Amarillo (y=440) | 134 | **254** |
| Verde (y=474) | 98 | 107 |

Mismas coordenadas, sin ajustes, dos estados detectados correctamente. En ambos casos
la saturación de la lámpara encendida fue **0**.

Refinamientos recomendados:
- Elegir el cabezal de semáforo más cercano/grande de cada cámara.
- Restar una línea base de brillo en estado apagado, calculada por cámara.
- Votar temporalmente sobre los frames de la ráfaga (los LEDs con PWM pueden aparecer
  apagados en frames sueltos).

**El TIR es la fuente primaria. Esto es solo verificación cruzada** — si ambos
discrepan, el caso va a revisión manual, y además sirve de alarma de que la cámara se
desalineó.

## Arquitectura propuesta

```
Ráfaga de imágenes
  |
  +-- ROI fijo arriba-izq  -> template matching -> TIR por frame
  +-- ROI fijo abajo-izq   -> OCR -> dirección + carril + timestamp
  |
  +-- dirección -> lookup de config de cámara -> línea de detención
  |
  +-- YOLO + ByteTrack -> trayectoria del vehículo por frame
  |
  +-- frame de cruce -> TIR de ese frame -> veredicto
  |
  +-- Triage:
        - Descarte automático (no se acercó, o cruzó con TIR 0.0)
        - Pre-aprobado (cruce limpio con TIR > 0, se confirma en 2 segundos)
        - Revisión manual (dudoso: oclusión, cruce marginal, discrepancia)
```

### Qué es global vs. por cámara

**Global (se calibra una vez, sirve para todas las cámaras):**
- Posición de los ROIs del overlay
- Plantillas de dígitos para template matching
- Modelo de detección de vehículos y tracker

*Verificar con frames de 3-4 esquinas distintas que el overlay caiga siempre en los
mismos píxeles.*

**Por cámara (una vez cada una):**
- Línea de detención: dos puntos
- Opcional: ROI del gabinete del semáforo para verificación cruzada

Con 20-100 cámaras esto es media hora de trabajo total. Estrategia recomendada:
**calibración perezosa** — cuando aparece una cámara desconocida, la herramienta muestra
el frame y pide los dos clics en el momento. En dos semanas de uso normal quedan todas
calibradas sin dedicarle una sesión.

## Lectura del overlay: template matching, no OCR genérico

Fuente monoespaciada, tamaño fijo, posición fija, alto contraste. Recortar el ROI,
binarizar, segmentar por columnas, comparar contra ~10 plantillas de dígitos.
**Determinístico**, que en contexto legal vale más que un modelo probabilístico.
No hace falta Tesseract ni un VLM.

## Orden de construcción

| Fase | Qué | Estimado |
|------|-----|----------|
| 0 | **Validar qué significa TIR** (a mano, sin código) | 30 min |
| 1 | Template matching del overlay + verificar TIR programáticamente | Un fin de semana |
| 2 | Canvas de calibración perezosa de línea de detención | Un día |
| 3 | YOLO + ByteTrack + detección de cruce | Una semana |
| 4 | **Modo sombra**: clasificar sin mostrar, comparar contra decisiones manuales | 3-4 semanas |
| 5 | Empezar a saltear el balde de descarte | — |

La fase 1 ya da valor sola: datos estructurados de cada evento en vez de leer overlays
a ojo.

## Modo sombra: no opcional

No se confía en el triage hasta medirlo. Durante la fase 4, el sistema clasifica cada
ráfaga pero **no muestra el resultado**; la revisión sigue siendo 100% manual; al final
del día se comparan.

Recién cuando haya ~500 casos con **cero falsos negativos** en el balde de descarte se
empieza a saltear. En un contexto donde la salida es una multa, esta medición es lo que
respalda la decisión de automatizar.

Efecto secundario útil: como no hay acceso al histórico de casos ya revisados, el modo
sombra **construye ese dataset hacia adelante**, con el criterio del propio revisor y
sin trabajo extra.

## Restricciones importantes

- **Privacidad**: las imágenes contienen patentes y personas identificables. Confirmar
  con el empleador antes de procesarlas fuera del sistema oficial o enviarlas a APIs de
  terceros. El pipeline local evita el problema.
- **Revisión humana**: el sistema nunca emite un veredicto final por sí solo.
- **No hay acceso al histórico** de casos aprobados/rechazados. Cualquier diseño que
  dependa de datos etiquetados previos no es viable hoy.

## Stack sugerido

- Python + OpenCV para ROIs, template matching y medición de brillo
- Ultralytics YOLO (v11/v12) para detección de vehículos
- `supervision` de Roboflow para `LineZone` / `PolygonZone` y lógica de cruce
- ByteTrack para asociar detecciones entre frames
- Config por cámara en JSON, indexada por la dirección leída del overlay
