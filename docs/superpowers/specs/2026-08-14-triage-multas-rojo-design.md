# Diseño: triage asistido de multas por cruce en rojo

Fecha: 2026-08-14
Estado: aprobado en conversación, pendiente de validar la Fase 0

## 1. Objetivo

Asistir la revisión manual de infracciones de semáforo en rojo. El sistema analiza una
ráfaga, propone un veredicto con su evidencia, y precarga los campos del formulario. La
decisión —aprobar, rechazar, siguiente— la toma la persona.

El objetivo de largo plazo es llegar a una precisión medida que justifique automatizar
parte del flujo. Ese paso no se toma por confianza sino por datos, y esos datos los
produce este mismo sistema mientras se usa.

### Alcance de esta etapa

Modo copiloto: el bot muestra veredicto y llena campos; el humano confirma siempre.
Automatizar rechazos o aprobaciones queda explícitamente fuera de alcance hasta que
exista la medición que lo respalde.

## 2. Contexto y activos existentes

El trabajo se hace hoy dentro de un sitio web autenticado (`sitve.com`,
`vial-argentina.com.ar`). Las imágenes se sirven desde Azure Blob Storage con SAS
tokens en la query string.

Existe una extensión de navegador funcionando en `D:\multas-copilot` (Plasmo +
TypeScript). Piezas reutilizables:

- Cliente de PlateRecognizer con recorte previo (`src/background/index.ts`).
- Filtro de formato de patente argentina —Mercosur, legacy, moto— que bloquea el
  autocompletado si ningún candidato matchea (`src/content.tsx:26-35`, `:458-467`).
- Mapeo del formulario destino: `#dominio`, `#camara`, `#foto1`, `#foto2`,
  `#fotoVideoDesde`, `#fotoVideoHasta`, `#aprobar_next_Btn`.

Pieza que **se descarta**: el cálculo de evidencia por offsets fijos (`idx+15`,
`idx-1`, `idx+16`). No conoce el estado del semáforo y puede seleccionar frames en
amarillo, que es exactamente lo que no puede pasar. Se reemplaza por la regla de la
sección 6.

### Hallazgo verificado

Las URLs de imágenes se descargan sin sesión del navegador: HTTP 200 con el SAS token,
404 sin él. El servicio local puede bajar los frames por su cuenta.

**Consecuencia:** los SAS tokens vencen en horas (`se=` en la query string). El servicio
descarga apenas recibe las URLs; nunca las encola para después. Para el registro
histórico se guardan bytes o derivados, nunca URLs.

## 3. Decisiones tomadas

| Decisión | Alternativa descartada | Motivo |
|---|---|---|
| Extensión + servicio Python local | Playwright con credenciales | No almacena credenciales; usa la sesión ya abierta. Es subconjunto estricto de Playwright: migrar después solo reemplaza la capa de acceso. |
| El TIR es la fuente primaria | Detección de color del semáforo | Ya medido y descartado: blooming y submuestreo de croma hacen que la máscara HSV señale la lámpara equivocada. |
| Discrepancia TIR/semáforo → warning | Discrepancia → REVISION | En modo copiloto el humano revisa todo igual. Se registra como campo para decidir con datos al llegar la autonomía. |
| Gabinete del semáforo sin calibrar por defecto | Calibrar las tres lámparas por cámara | Si la verificación cruzada solo emite warnings, calibrarla no cambia ninguna decisión. |
| Patente legible desde cualquier frame | Patente solo desde frames en rojo | La patente identifica el vehículo; no prueba la infracción. Eso lo hacen foto1 y foto2. |

## 3.bis Flujo de trabajo

Se construyen **dos escalones**, pero la adopción arranca en el segundo.

- **Escalón 1** — el bot lee el overlay: descarte multi-carril, tira de frames con TIR y
  rojo/amarillo, `fotoVideoDesde` = R, bloqueo de frames en amarillo. No sabe dónde está
  el vehículo, así que `foto1` y `foto2` los elige el operador. Se construye y se prueba,
  pero **no se adopta en producción**.
- **Escalón 2** — el bot propone los cuatro campos y el veredicto. **Acá arranca el uso
  real.**

Consecuencia de no adoptar el escalón 1: no habrá elecciones humanas de `foto1`/`foto2`
recolectadas antes de que el bot empiece a proponerlas. El muestreo ciego 1-de-10 sigue
siendo la única medición no contaminada (ver §10).

Cómo se ve un evento en el escalón 2:

1. Se abre el evento en el sitio, como siempre.
2. La extensión enumera la ráfaga. Si mezcla carriles, avisa y no analiza.
3. El servicio descarga los frames, lee el TIR de cada uno, detecta el vehículo
   infractor y su cruce.
4. La extensión muestra una **tira con todos los frames**, cada uno con su TIR y marcado
   rojo/amarillo, con los cuatro frames de evidencia ya señalados y el veredicto arriba
   —del tipo *"Infracción — cruzó en el frame 12 con TIR 1.4s"*.
5. Los frames en amarillo están deshabilitados: no se puede cargar uno en el acta.
6. Si la propuesta está bien, se aprueba con el atajo de siempre. Si está mal, se corrige
   el frame con un clic **y esa corrección se registra** — es el dato más valioso del
   sistema.
7. Uno de cada diez eventos llega con el veredicto tapado hasta después de decidir.

Si el servicio local está apagado, la extensión avisa y se trabaja exactamente como hoy.
Nunca bloquea.

## 4. Arquitectura

Tres componentes. Regla que gobierna los límites: **la extensión no sabe nada de
visión, y el servicio no sabe nada del sitio.**

### Extensión (TypeScript / Plasmo)

Lo único que toca la página.

- Enumera la ráfaga leyendo el DOM. Los `<select>` de evidencia ya contienen las rutas
  completas de todos los frames.
- Aplica el descarte multi-carril comparando las letras de cámara de las URLs. Sin visión.
- Envía la lista de URLs al servicio local y recibe un veredicto.
- Muestra veredicto y evidencia en el overlay.
- Llena los campos del formulario. **Nunca dispara la decisión.**
- Registra la decisión final del humano.

### Servicio local (Python + FastAPI en `localhost`)

Toda la visión. Ningún conocimiento del sitio: no sabe qué es `#dominio`.

Un endpoint que recibe URLs y devuelve un veredicto. Descarga frames, lee overlay,
resuelve la config de cámara, detecta el cruce, recorta y consulta PlateRecognizer.

### Registro local (SQLite)

Una fila por evento: veredicto del bot, decisión del humano, frames elegidos, TIR
leído, patente, si hubo discrepancia, si el evento fue de los ciegos, versión del
código. Es el dataset que se construye hacia adelante y la base del backtesting.

## 5. Contrato del veredicto

El bot entrega una conclusión **con su evidencia al lado**. Una conclusión sola obliga a
rehacer el trabajo para confirmarla.

```
decision      INFRACCION | NO_INFRACCION | REVISION
motivo        texto corto, legible
frame_cruce   índice del frame de cruce
tir           TIR leído en ese frame
semaforo      ROJO | AMARILLO | ND
coincide      bool — ¿TIR y semáforo dicen lo mismo?
patente       texto + score + si pasó el filtro de formato
formulario    { dominio, camara, foto1, foto2, fotoVideoDesde, fotoVideoHasta }
```

`REVISION` es un resultado de primera clase, no un error. Va ahí todo lo que no sea
limpio. Cuando abstenerse es barato, abstenerse es correcto: la calidad se mide por lo
que el sistema se anima a decidir, no por acertar cuando decide.

## 6. Selección de evidencia

La parte legalmente crítica del sistema.

Los cuatro campos no son offsets: son la prueba de la infracción. `foto1` debe mostrar,
en una sola imagen, semáforo en rojo **y** el auto todavía sin cruzar del todo.

### Invariante duro

Los cuatro frames —`foto1`, `foto2`, `fotoVideoDesde`, `fotoVideoHasta`— deben tener
TIR > 0. Se verifica antes de emitir. Si alguno falla, `REVISION`.

La lectura de patente no está sujeta a este invariante y puede usar cualquier frame.

### Definiciones

- **R** — primer frame con TIR > 0 (arrancó el rojo).
- **V_completo** — primer frame con el vehículo infractor entero en cuadro.
- **V_parcial** — primer frame con el vehículo asomando.
- **C_inicio** — el frente del vehículo pasa la línea. Instante de la infracción.
- **C_fin** — el vehículo terminó de pasar la línea.

### Regla

```
Veredicto:
  si C_inicio < R   →  NO_INFRACCION (cruzó en amarillo)
  si C_inicio ≥ R   →  INFRACCION

Evidencia (solo si INFRACCION):
  fotoVideoDesde = R                      ← solo restricción de rojo
  foto1          = max(R, V_completo)     si existe y < C_fin
                 = max(R, V_parcial)      si no
                 = REVISION               si tampoco
  foto2          = C_fin + margen_acta
  fotoVideoHasta = foto2 + margen_video
```

`fotoVideoDesde` y `foto1` tienen pisos distintos porque tienen exigencias distintas: el
video solo necesita rojo, el acta necesita rojo y vehículo utilizable. Coinciden cuando
el auto ya estaba en cuadro al arrancar el rojo y se separan cuando apareció después. El
tramo entre ambos es puro video y nunca sale del rojo.

`margen_acta` y `margen_video` son las únicas constantes ajustables. Van a config.

**Sobre `foto2`:** el criterio es "ya cruzó la intersección", que está bastante más
adelante que "cruzó la línea". Se resuelve con `margen_acta` en frames, que es gratis.
Si se comprueba que no alcanza, la alternativa es calibrar también el borde lejano de la
intersección —un tercer clic por cámara— y usar ese cruce en vez del margen. Se arranca
con el margen.

### Por qué el veredicto usa `C_inicio`

Si el frente cruzó en amarillo no hay infracción, aunque el resto del vehículo haya
terminado de pasar ya en rojo. Es el criterio legal y además favorece al conductor en
los casos marginales, que es la dirección correcta cuando la salida es una multa.

### Casos límite que la regla genera sola

1. `max(R, V) ≥ C_fin` — no existe frame válido para el acta. `REVISION`. Cubre tanto el
   cruce en el primer frame rojo como el vehículo que entra en escena tarde. En ambos el
   caso es genuinamente débil.
2. Ráfaga que arranca ya en rojo — `R = f00`. Válido: el TIR indica hace cuánto está el
   rojo aunque la ráfaga no lo haya visto arrancar.
3. El vehículo nunca cruza — `NO_INFRACCION`.
4. Ráfaga con frames de dos carriles — `REVISION` sin analizar.

El registro guarda cuál de los tres escalones de `foto1` se usó, para poder decidir
después si las actas con vehículo parcial son aceptables.

## 7. Visión

### Lectura del TIR

Template matching: fuente monoespaciada, posición fija, alto contraste, ~10 plantillas
de dígitos. Determinístico, que en contexto legal vale más que un modelo probabilístico.

**No se asume que el ROI caiga siempre en los mismos píxeles.** El lector busca el bloque
de texto dentro de una banda de la esquina superior izquierda anclándose al literal
`TIR:`, y cachea las coordenadas por cámara. Esto lo hace independiente de que las
cámaras compartan resolución, cosa aún no verificada.

### Detección del cruce

YOLO + ByteTrack sobre la secuencia. Se identifica el vehículo infractor a partir del
cruce y se sigue su traza **hacia atrás** para determinar V. El orden de cómputo es
inverso al orden de los campos: primero `C`, después `V`, después `foto1`.

**Geometría de vista trasera:** la mayoría de las cámaras ven el vehículo desde atrás, o
sea que el auto entra cerca y se aleja al cruzar. El frente del vehículo es el borde
*lejano* de la caja. `supervision` ancla por defecto en el centro-inferior, que en esta
geometría es la cola: mediría `C_fin` en lugar de `C_inicio` y correría el veredicto
sistemáticamente hacia "hay infracción". **El ancla se elige explícitamente.**

Efecto secundario favorable de esta geometría: `foto1` es naturalmente el mejor plano del
vehículo de toda la evidencia, porque cuanto más atrás en el tiempo, más cerca de la
cámara está.

### Franja de tolerancia

Si el cruce ocurre dentro de una franja de N píxeles alrededor de la línea, el caso va a
`REVISION`. Esto convierte el error de calibración en abstención en vez de en veredicto
equivocado, y hace que la precisión exigida al calibrar sea baja.

### Verificación cruzada del semáforo (opcional, desactivada por defecto)

Medir **posición, no color**: cuál de las tres sub-ROIs del gabinete tiene mayor brillo,
con voto temporal sobre varios frames para absorber el PWM de los LEDs.

No cambia el veredicto. Si discrepa del TIR, emite warning y lo registra como campo. Una
discrepancia suelta es ruido; muchas de la misma cámara indican desalineación.

## 8. Calibración

**Por cámara: dos clics.** Los dos extremos de la línea de detención. Nada más.

El gabinete del semáforo no se calibra por defecto. Queda disponible como opción puntual.

**Calibración perezosa:** cuando aparece una cámara desconocida, en lugar de un veredicto
se muestra el frame con el pedido de marcar la línea. Se guarda y esa esquina funciona
sola desde ahí. Editable en cualquier momento. Nunca hay una sesión de calibración
dedicada; las cámaras se calibran solas mientras se trabaja.

**Identidad de cámara:** si las URLs tienen estructura de ruta con localidad y número de
cámara, la identidad sale de ahí —exacto y gratis. En ese caso el OCR de la dirección
pasa a ser metadato opcional en vez de una dependencia del lookup. A confirmar sobre una
ráfaga real.

## 9. Manejo de errores

**Todo error termina en `REVISION`. Nunca en un veredicto por defecto.**

| Situación | Comportamiento |
|---|---|
| SAS vencido vs. imagen inexistente | Ambos dan 404. Se distinguen mirando `se=` antes de pedir. |
| PlateRecognizer caído o sin cuota | El veredicto de cruce sale igual; patente vacía; `REVISION`. |
| Servicio local apagado | La extensión avisa y deja trabajar a mano. Nunca bloquea el trabajo. |
| Cámara desconocida | Calibración perezosa. |
| TIR ilegible en algún frame | `REVISION`, registrando en cuál. |

## 10. Medición

Modo copiloto con **muestreo ciego 1 de cada 10**: en esos eventos el veredicto queda
tapado hasta que el humano decide, y recién ahí se destapa y se registra la coincidencia.

Al haberse decidido ir directo al flujo completo, **el muestreo ciego es la única
medición no contaminada que va a existir**. No hay una etapa previa en la que el operador
elija `foto1` y `foto2` sin ver la propuesta del bot, así que no habrá un conjunto de
referencia recolectado de antemano contra el cual contrastar. Esto sube la importancia
del muestreo: no es un refinamiento, es el instrumento.

Consecuencia práctica: el muestreo ciego tiene que estar operativo **desde el primer día
de uso**, no agregarse después.

El motivo es que mostrar el veredicto antes de decidir produce anclaje: el acuerdo
observado mezcla acierto del bot con seguimiento del humano, y ese número es justamente
el que después respaldaría la decisión de automatizar. Cincuenta mediciones sin
contaminar valen más que quinientas contaminadas.

Las dos preguntas que el registro tiene que poder responder:

1. ¿Cuántos falsos negativos hay en el balde de descarte?
2. ¿Qué porcentaje de eventos logra decidir sin abstenerse?

El umbral del CLAUDE.md se mantiene: ~500 casos con cero falsos negativos antes de
saltear nada.

## 11. Testing

**La lógica legalmente crítica se testea sin imágenes.** La selección de evidencia es
aritmética pura sobre R, V, C_inicio y C_fin. Todos los casos límite de la sección 6 se
cubren con tests unitarios. Que esa lógica esté separada de la visión es lo que la hace
verificable.

El lector de TIR se testea con frames reales guardados y sus valores esperados. Es
determinístico: pasa o no pasa.

El registro habilita backtesting: reprocesar eventos guardados con código nuevo y
comparar. Por eso se guardan bytes y no URLs.

## 12. Orden de construcción

Se construyen ambos escalones. La adopción arranca en el escalón 2.

| Fase | Qué | Escalón |
|---|---|---|
| 0 | Recolectar fixtures de una ráfaga real y verificar que el TIR vale 0.0 en amarillo | — |
| 1 | Servicio local + lector de overlay → R, timestamp, descarte multi-carril | 1 |
| 2 | Registro SQLite + esquema del veredicto | 1 |
| 3 | Extensión: tira de frames, bloqueo de amarillo, `fotoVideoDesde`. **Escalón 1 completo.** | 1 |
| 4 | Calibración perezosa de la línea de detención | 2 |
| 5 | YOLO + ByteTrack → C_inicio, C_fin, V → selección de los cuatro campos | 2 |
| 6 | Extensión: veredicto y muestreo ciego. **Acá arranca el uso real.** | 2 |
| 7 | Verificación cruzada del semáforo (warning) | — |
| 8 | Medición del muestreo ciego → decisión sobre autonomía | — |

Riesgo asumido: como el escalón 1 no se adopta, no hay retroalimentación de uso real
hasta la fase 6. Se mitiga validando cada fase contra ráfagas guardadas.

## 13. Supuestos abiertos

Marcados como tales porque el diseño se apoya en ellos y todavía no están verificados.

1. ~~**TIR = segundos desde que arrancó la fase roja.**~~ **CONFIRMADO Y CERRADO**
   (2026-08-14): un técnico de la cámara confirmó que TIR significa *time in red*, y el
   operador confirmó que **TIR 0 equivale a semáforo en cualquier color que no sea
   rojo**. La hipótesis central del diseño queda validada por ambas puntas: el
   significado del contador y su comportamiento fuera del rojo. La regla de descarte
   —TIR 0 en el frame de cruce → cruzó en amarillo → no hay infracción— se apoya en
   hecho confirmado, no en inferencia.
2. **Las cámaras pueden no compartir resolución.** Mitigado por diseño: el lector de
   overlay busca el bloque de texto en vez de asumir coordenadas fijas.
3. **Volumen de eventos por día.** No relevado. Afecta el costo de PlateRecognizer y el
   dimensionamiento del servicio, no la arquitectura.
4. **Proporción de rechazos actual.** No relevada. Determina qué balde conviene atacar
   primero, no el diseño.
5. **Estructura de las URLs de ráfaga.** Si identifican la cámara, se evita el OCR de la
   dirección para el lookup.

## 13.bis Hallazgos sobre imágenes reales (2026-08-14)

Medido sobre 113 imágenes de Berazategui y Florencio Varela.

**Confirmado — el TIR es exacto y por frame.** Sobre el evento 000002 de Florencio
Varela, la diferencia entre el timestamp del overlay inferior y el TIR es **3.0 s
constante en los ocho frames medidos**, sin error de décimas. El rojo arrancó a las
19:44:03.0 y el TIR cuenta desde ahí. La hipótesis central queda probada
aritméticamente.

**Corrección grave — `fNN` NO es el orden temporal.** En ese mismo evento, el orden
real por reloj es `f03 → f01 → f04 → f02 → f06 → f13 → f00 → f07`, a 0.5 s por
captura. El archivo llamado `f00` es el séptimo de la ráfaga.

Consecuencias:

- **El orden de la ráfaga sale del timestamp del overlay inferior**, no del nombre de
  archivo ni de la URL. La línea `Fecha:` pasa de metadato opcional a pieza obligatoria
  del pipeline.
- No alcanza con ordenar por TIR: todos los frames en amarillo valen 0.0 y quedarían
  empatados justo en el tramo donde `fotoVideoDesde` debe elegir el primero.
- `fNN` se conserva solo como identificador para escribir en los `<select>` del sitio.
- `parsear_rafaga` ordena hoy por el índice del nombre. Queda marcado como defecto: la
  selección de evidencia razona sobre ese orden y produciría `foto1` y `foto2`
  equivocadas.

**Resolución y posición del overlay son globales.** Las dos localidades son 2560x1440,
con la misma fuente y las mismas coordenadas. La línea del TIR cae en `y=172..215`,
`x≈9..430`. Cae el riesgo de resoluciones distintas por cámara, y las plantillas de
dígitos sirven para todo el sistema.

**El texto es blanco con contorno negro, y ninguna de las dos capas es fiable sola.**
Sobre cielo quemado solo se ve el contorno; sobre fondo oscuro solo el relleno. Cuatro
estrategias de binarización probadas contra las 113 imágenes rinden entre 22 y 64
aciertos. La lectura de overlay necesita una máscara que combine ambas capas; queda
como trabajo pendiente medido, con línea base conocida.

**Observación sin confirmar:** el desfasaje de 3.0 s coincide con el `AMARILLO: 3 seg.`
de esa cámara. Con una sola ráfaga no alcanza para afirmar que el origen del reloj sea
el inicio del amarillo.

### El umbral de correlación es un parámetro de seguridad, no de ajuste

Medido sobre las 113 imágenes, con seis valores verificados a mano como referencia:

| Umbral | Imágenes leídas | Aciertos sobre los 6 conocidos |
|---|---|---|
| **0.35** | 43% | **6/6** |
| 0.55 | 90% | 1/6 |
| 0.75 | 100% | 0/6 |

Aflojar el umbral **lee más y acierta menos**: a 0.75 lee las 113 y se equivoca en
todas. No hay un punto intermedio que gane las dos cosas.

Por eso queda en 0.35. El 43% de lectura no es una falla a corregir subiendo el
umbral: es abstención, y cada imagen no leída va a `REVISION`, que es el
comportamiento correcto. Un TIR mal leído puede convertir un cruce en amarillo en una
multa; uno no leído solo cuesta una revisión manual.

Subir este número sin volver a correr esta medición sería introducir errores
silenciosos en el peor lugar posible.

### La lectura del overlay es un problema de visión, no un ajuste

Confirmado con el operador (2026-08-14): el TIR y el timestamp **no están disponibles
como dato** en ningún lado fuera del píxel. Hay que leerlos de la imagen.

Dos enfoques independientes medidos sobre los mismos valores de referencia:

| Enfoque | Devuelve lectura | Acierta de las que lee |
|---|---|---|
| Correlación con plantillas propias | 42% | **8/10** |
| RapidOCR genérico, sin ajustar | ~100% | **4/10** |

Ninguno alcanza. El genérico siempre contesta pero se equivoca la mitad de las veces
—lee `64.0` como `61.0`, `6.5` como `1.5`—; el propio es preciso pero se calla en más
de la mitad de los casos.

**Causa común:** el overlay es difícil para una máquina. Fuente delgada, contorno de
dos píxeles, quemado sobre escenas de contraste extremo, y con dos apariencias muy
distintas según el fondo — relleno blanco visible sobre fondo oscuro, solo contorno
sobre cielo quemado. Que sea trivial de leer a ojo no lo hace fácil de automatizar.

**Enfoque recomendado: clasificador propio entrenado con datos sintéticos.** Son once
símbolos de una fuente fija; un modelo chico alcanza. Los datos de entrenamiento se
generan componiendo las siluetas ya extraídas sobre recortes de fondo reales tomados de
las propias imágenes, variando contraste, desenfoque y artefactos de compresión hasta
cubrir las dos apariencias. Eso ataca la causa —la variabilidad del fondo— en vez de
esquivarla.

Activos ya disponibles para eso: las once plantillas verificadas, 113 imágenes reales de
dos localidades, y valores de referencia validados contra los timestamps.

No es trabajo de una tarde. Presupuestarlo como proyecto.

### Control cruzado sin etiquetas

Dentro de un evento, `timestamp − TIR` tiene que ser constante: ambos miden el mismo
reloj desde orígenes distintos. Eso permite verificar los dos lectores sin etiquetar
nada a mano. Sobre las 113 imágenes, el evento `fv/000002` da diferencia constante en
sus seis frames.

Conviene incorporarlo al pipeline como guarda: si la diferencia no es constante a lo
largo de la ráfaga, alguno de los dos lectores falló y el caso va a `REVISION`.

Tasas de lectura actuales, como línea base: TIR 49/113 (43%), fecha 39/113 (35%). Las
que fallan son las de fondo claro.

### El paso entre capturas NO es constante entre cámaras

Confirmado por el operador (2026-08-14). En Florencio Varela se midió 0.5 s entre
capturas, pero el intervalo depende de la cámara. **Ningún diseño puede asumir un paso
fijo.**

La relación que sí se sostiene es `TIR = timestamp − constante_del_evento`, donde la
constante es el instante en que arrancó el rojo. No depende del intervalo de captura ni
de cuántos frames traiga la ráfaga.

De ahí salen tres cosas, en orden de valor:

1. **Recuperar el TIR desde el timestamp.** En los frames donde la fecha se lee pero el
   TIR no, el TIR se obtiene por resta. No es una estimación: es exacto, y la guarda de
   coherencia lo valida. Como los dos lectores no fallan en los mismos frames, esto sube
   la disponibilidad del TIR sin agregar ninguna plantilla.
2. **Ordenar los frames en amarillo.** Todos tienen TIR 0.0 y no se pueden ordenar entre
   sí; el timestamp los separa. Importa porque `fotoVideoDesde` tiene que elegir el
   primero de ese tramo.
3. **Bootstrap de plantillas para fondo claro.** Con el TIR deducido se sabe qué dígito
   hay en cada posición de una imagen ilegible, y se lo puede recortar como plantilla de
   la modalidad que falta. Rompe la circularidad que bloqueaba el segundo juego de
   plantillas.

## 14. Riesgos conocidos

- **Token de PlateRecognizer hardcodeado y commiteado** en `multas-copilot`
  (`src/background/index.ts:14`). Está en el historial de git, así que borrarlo del
  archivo no lo saca. Conviene rotarlo.
- **Privacidad:** las imágenes contienen patentes y personas identificables, y
  PlateRecognizer es un tercero. El pipeline local evita el problema para todo salvo la
  lectura de patente. Confirmar con el empleador el alcance del envío a terceros.
- **Autonomía futura:** el CLAUDE.md establece que el sistema nunca emite un veredicto
  final por sí solo. Operar desatendido cambia esa restricción y requiere piezas que este
  diseño no incluye: auditoría, umbral de abstención explícito y kill-switch. Fuera de
  alcance hasta que la medición lo respalde.

## 15. Fuera de alcance

- Automatizar la decisión (aprobar/rechazar sin humano).
- Rechazos automáticos con motivo tipificado.
- Reemplazar la extensión por Playwright.
- Cualquier diseño que dependa del histórico de casos ya revisados: no hay acceso.
