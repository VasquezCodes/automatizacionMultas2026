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

## Qué significa TIR (CONFIRMADO)

**TIR = segundos transcurridos desde que arrancó la fase roja, medido en ese frame.**

Confirmado por cuatro vías independientes:

1. **Aritmética, a mano.** En el evento `fv 000002`, `timestamp − TIR = 3.0` en los
   ocho frames.
2. **Un técnico de la cámara** confirmó que TIR significa *time in red*.
3. **Progresiones limpias.** Ordenados por TIR, los frames de cada evento de
   Florencio Varela avanzan de a 0,5 s exactos. (El paso NO es el mismo en todas las
   cámaras: no asumir un intervalo fijo.)
4. **Aritmética, automática y a escala.** Con ambas líneas leídas por OCR y los
   frames agrupados por cercanía temporal, **9 de 10 eventos dan una constante
   `timestamp − TIR` única**, con hasta 11 frames coincidiendo en el mismo valor.

De la cuarta sale la pieza que sostiene el pipeline: como `T₀ = timestamp − TIR` es
constante dentro del evento, el TIR de un frame cuya banda no se pudo leer **se
despeja desde su timestamp**. Sin eso, con 71% de cobertura por frame, una ráfaga de
diez frames tendría 3% de probabilidad de leerse entera.

Dos cuidados al calcular T₀:
- **Excluir los frames en amarillo**: ahí el contador está clavado en 0.0, así que
  `timestamp − 0` no es T₀ y corrompe la constante.
- **Excluir los frames recuperados** al usar la constante como guarda de coherencia:
  su TIR salió justamente de ella y la cumplirían por construcción.

Evidencia original que llevó a la hipótesis:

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

### El conjunto de referencia

`tests/datos/tir_referencia.json` tiene **113 pares imagen → TIR leídos a ojo**, y es
la vara contra la que se mide cualquier cambio en el lector. Su existencia cambió el
proyecto: antes de tenerlo se reportó "8 de 10 aciertos" desde una muestra de diez
imágenes, y el número real sobre las 113 era **57%**. Muestras chicas mienten en la
dirección optimista.

Al medir, mirar **tres** columnas y no una: cuántas lee, cuántas acierta y **cuántas
devuelve mal**. La tercera es la que manda. Una lectura ausente cuesta una revisión
manual; una lectura equivocada puede convertir un cruce en amarillo en una multa. Un
lector que cubre más y se equivoca más es peor, no mejor.

El propio conjunto está validado: ordenados por TIR, los valores de cada evento
forman progresiones aritméticas limpias, cosa que un valor mal leído rompería.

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
  +-- Bloque arriba-izq -> OCR de escena -> TIR por frame
  +-- Bloque abajo-izq  -> OCR de escena -> dirección + carril + timestamp
  |     |
  |     +-- despeje: TIR = timestamp − T₀, con T₀ constante del evento
  |         (recupera los frames cuyo TIR no se leyó)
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
- Posición de los bloques del overlay
- Modelo de OCR (RapidOCR / PP-OCRv4) y de detección de vehículos

*Verificar con frames de 3-4 esquinas distintas que el overlay caiga siempre en los
mismos píxeles.*

**Por cámara (una vez cada una):**
- Línea de detención: dos puntos, por donde el vehículo **entra** a la senda
- Polilínea de salida: dos puntos o más, por donde **despeja** la bocacalle. Va
  encadenada, y con más de un tramo porque de una bocacalle se sale por más de un
  lado. Con un solo borde lejano, el que cruza en rojo y **dobla** nunca lo
  atraviesa y el caso se reporta como "ningún vehículo atravesó la senda" — pasó
  en la ráfaga 000005 de Florencio Varela con 29 s de rojo.
- Opcional: ROI del gabinete del semáforo para verificación cruzada

Con 20-100 cámaras esto es media hora de trabajo total. Estrategia recomendada:
**calibración perezosa** — cuando aparece una cámara desconocida, la herramienta muestra
el frame y pide los dos clics en el momento. En dos semanas de uso normal quedan todas
calibradas sin dedicarle una sesión.

## Lectura del overlay: OCR de escena

**Esta sección decía lo contrario y estaba equivocada.** Decía que alcanzaba con
template matching contra plantillas de dígitos, y que no hacía falta un OCR. Se
construyó así, se midió, y no funcionó: **29% de cobertura y 5 lecturas
equivocadas de cada 33**. Se descartó y se reemplazó por RapidOCR (PP-OCRv4 sobre
ONNX Runtime).

El razonamiento que fallaba era este: "fuente monoespaciada, tamaño fijo, posición
fija ⇒ problema fácil". La premisa es cierta y la conclusión no. La posición es
fija, **el fondo no**: el overlay está compuesto sobre la escena, y detrás del
texto pasan postes, cables y follaje con tanto contraste como las letras. Además
el relleno blanco del glifo es el mismo blanco que el cielo quemado, así que sobre
fondo claro el dígito queda definido solo por su contorno negro. Eso no es OCR de
documento, es **texto en escena**, que es justo lo que un correlador de plantillas
maneja mal por construcción.

Medido sobre 113 imágenes con el valor verificado a mano
(`tests/datos/tir_referencia.json`):

| lector | cobertura | correctas | erróneas | velocidad |
|--------|-----------|-----------|----------|-----------|
| template matching | 29% | 28 | 5 | 4,0 s/img |
| EasyOCR | 44% | 48 | 2 | 4,0 s/img |
| **RapidOCR + DirectML** | **71%** | **81** | **0** | **0,27 s/img** |

Tres cosas que costaron encontrar y conviene no volver a descubrir:

- **Hay que pasarle el bloque de cuatro líneas, no el número recortado.** Un
  detector de texto en escena necesita contexto para segmentar; con el número solo
  la cobertura cae a menos de la mitad.
- **No conviene combinar dos motores.** Sumarle EasyOCR sube la cobertura a 76%
  pero reintroduce 4 lecturas equivocadas.
- **Las cajas del detector se superponen y repiten caracteres en el borde.**
  `'...00min 3'` seguido de `'33.6s'` da `333.6`. Como la fuente es monoespaciada,
  el ancho de caja sobre su cantidad de caracteres da los píxeles por carácter y
  el solape se traduce a cuántos sobran (`ocr.unir`). Eso solo llevó la línea de
  fecha de 43 a 67 lecturas.

Sobre "determinístico vale más que probabilístico en contexto legal": el criterio
correcto no es cómo funciona el lector por dentro sino **cuántas veces se
equivoca**, y eso se mide. El determinístico se equivocaba 5 veces de 33; el
probabilístico, 0 de 81. Lo que da la garantía legal no es el algoritmo: es el
conjunto de referencia, el invariante aritmético y la revisión humana.

### ROJO / AMARILLO / VERDE: leerlos sí, confiar en un frame no

Las otras tres líneas del bloque dan las duraciones de fase de la esquina. Sirven
como cota independiente: **el TIR no puede superar la duración del rojo**.

Cuidado con un error que ya se cometió dos veces en este proyecto: **no aplicar la
tabla de confusiones letra→dígito en estas líneas**. Ahí la etiqueta es solo letras
y el valor solo cifras, así que traducir solo puede inventar números — `ROJO` daba
`0` y `AMARIL` daba `1`, y esas lecturas fantasma llegaron a ser mayoría y a hacer
concluir que las líneas eran ilegibles cuando el OCR las leía perfecto.

Frame a frame **no son confiables**: en Berazategui el `88` del rojo sale `68` o
`86` en la mitad de los frames. En Florencio Varela, en cambio, las ráfagas leen
`75 / 3 / 27` de forma unánime. Así que hay que **votar sobre la ráfaga y exigir
mayoría amplia** (60%). Con mayoría simple, Berazategui habría fijado `68` y
entonces todo TIR entre 68 y 88 sería rechazado como imposible siendo válido.

Con esa regla, sobre los 14 eventos de referencia: las ráfagas ruidosas se
abstienen, las unánimes fijan el valor correcto y **no hay un solo rechazo falso**.

El `AMARILLO` y el `VERDE` siguen siendo poco fiables incluso votados (aparecen
`amarillo: 69`, `verde: 7`). Hoy solo se usa el rojo. No usar los otros dos para
autoconfigurar una cámara sin volver a medirlos.

## Orden de construcción

| Fase | Qué | Estimado |
|------|-----|----------|
| 0 | **Validar qué significa TIR** (a mano, sin código) | 30 min |
| 1 | ~~Template matching~~ → OCR de escena del overlay + verificar TIR | Hecho |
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

- Python + OpenCV para recortes y medición de brillo
- RapidOCR (PP-OCRv4 sobre ONNX Runtime) para leer el overlay.
  En Windows con GPU AMD hay que instalar `onnxruntime-directml` en lugar
  de `onnxruntime`: EasyOCR solo acelera por CUDA, o sea NVIDIA. DirectML
  corre sobre cualquier GPU DirectX 12 y baja la lectura de 4 a 0,27 s por
  imagen. Sin GPU cae a CPU solo, más lento pero funcional
- Ultralytics YOLO (v11/v12) para detección de vehículos
- `supervision` de Roboflow para `LineZone` / `PolygonZone` y lógica de cruce
- ByteTrack para asociar detecciones entre frames
- Config por cámara en JSON, indexada por la dirección leída del overlay
