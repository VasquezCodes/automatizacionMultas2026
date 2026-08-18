# Asistente de triage en el navegador

## Qué resuelve

El motor ya decide. Sobre 43 ráfagas de 27 cámaras produce veredicto, elige los
cuatro frames de evidencia y lee la patente en 17 casos. Lo que falta no es
capacidad sino **cómo se usa en el trabajo diario**: hoy el operador abre caso por
caso en SITVE y completa el formulario a mano.

Este documento define ese uso.

## Decisiones tomadas y por qué

**Asistente en el navegador, no procesamiento en lote.** Se descartó que un bot
recorra la cola de noche y deje una lista de trabajo, aunque `extractor_imagenes`
ya prueba que la navegación es automatizable. Razón: nada del motor está validado
contra decisiones humanas todavía, y un lote que pre-clasifica invita a confiar en
él antes de tener con qué. El asistente no puede hacer daño — nada ocurre sin que
el operador lo vea.

**Completa al apretar un botón, nunca solo.** Ver el formulario ya cargado antes
de mirar las fotos ancla el criterio, y en algo que termina en una multa el
criterio del operador es la última garantía.

El ANÁLISIS es otra cosa y sí arranca solo, apenas las miniaturas terminaron de
cargar. Analizar no escribe nada ni muestra nada: el panel queda plegado. Lo que
se gana es que los 20-30 s de cómputo transcurran mientras el operador mira las
fotos, en vez de después.

**Se mantiene el muestreo ciego de 1 de cada 10.** `registro.es_ciego` ya lo
implementa de forma determinística sobre el `evento_id`. En esos casos el panel no
muestra nada y el operador trabaja a mano. Es la única medición que no queda
contaminada por lo que el motor opinó, y sin ella no hay forma de justificar más
adelante que se salteen casos.

## Arquitectura

Tres piezas; dos ya existen.

**El servicio local** (`uv run python -m triage`, 127.0.0.1:8000) no cambia su
forma. Ya expone lo necesario:

- `POST /analizar` — recibe `evento_id` y las URLs, devuelve
  `{fila_id, ciego, veredicto}`. El veredicto incluye `formulario` con los seis
  campos del portal.
- `POST /decision` — registra qué hizo el humano.
- `GET /camara` y `POST /calibrar` — calibración perezosa.
- `GET /metricas` — falsos negativos y tasa de abstención.

**La extensión** es lo que crece. Hoy hace el escalón 1: lee el overlay y muestra
la tira de TIR, y sabe calibrar la cámara con la polilínea de salida.

**El portal** no se toca. La extensión corre dentro de la sesión del navegador y
las URLs de las miniaturas traen su propio token SAS.

## Flujo por caso

1. El operador abre el caso. La extensión detecta las miniaturas
   (`img[id^="img-"]`).
2. Apenas la ráfaga terminó de cargar, la extensión llama a `/analizar` **sola**,
   con el panel plegado. El análisis tarda 20-30 s y arrancarlo cuanto antes hace
   que esa espera se superponga con el rato en que el operador mira las fotos, en
   vez de ser tiempo muerto. El panel plegado evita el anclaje: no se ve nada
   hasta que se lo abre.
3. Si el caso salió ciego, el panel dice sólo eso y no muestra nada más.
4. Si no, al abrir el panel se ve: decisión y motivo, TIR del frame del cruce, los
   cuatro frames elegidos, y la patente con su score. La patente lleva hasta **dos
   marcas independientes**, que pueden aparecer juntas o sueltas: una si el motor
   no le encontró formato argentino válido (`patente_valida: false`, el mismo
   motivo por el que el caso sale a REVISIÓN) y otra si el score vino por debajo
   de 0.90. Son cosas distintas —el formato de la patente y la confianza del
   lector en los caracteres— y marcar sólo por score dejaba pasar limpia una
   patente inválida con score alto.
5. El botón **Completar formulario** carga los seis campos. Está disponible
   también cuando el veredicto es REVISIÓN — ver abajo.
6. El operador aprueba, anula o saltea en el portal. La extensión lo detecta y
   manda `/decision`.

## Qué pasa cuando el veredicto es REVISIÓN

El panel **igual ofrece completar el formulario**, con lo que el motor haya podido
calcular. Una revisión no significa que el motor no sepa nada: significa que no se
anima a resolverlo solo. Obligar a tipear todo a mano en esos casos sería tirar
trabajo ya hecho.

Pero no todas las revisiones son iguales, y el panel tiene que distinguirlas
porque son los casos que el operador va a mirar con más atención:

**Revisiones con evidencia calculada.** El motor encontró el cruce, eligió los
cuatro frames, y la revisión vino de otra cosa: posible vehículo de emergencia,
patente no reconocida, o falta el token de PlateRecognizer. Acá se completa igual
y el panel muestra el motivo bien visible.

**Revisiones sin evidencia.** No hay cruce que documentar: la ráfaga era ilegible,
la cámara no está calibrada, el TIR supera la duración del rojo, se perdió el
seguimiento antes de ver despejar, o cruzaron varios vehículos. Acá no hay nada
que completar y el panel lo dice con el motivo.

## Mecánica del portal

Todo lo de esta sección está verificado contra el DOM real o contra
`multas-copilot`, que ya completa el formulario y funciona. No son supuestos.

Campos del formulario:

| Campo | Selector | Tipo |
|---|---|---|
| dominio | `#dominio` | text |
| cámara | `#camara` | select |
| foto1 | `#foto1` | select |
| foto2 | `#foto2` | select |
| video desde | `#fotoVideoDesde` | select |
| video hasta | `#fotoVideoHasta` | select |

Botones del toolbar (`#operacionBackCountContainer`):

| Botón | Selector | Desenlace |
|---|---|---|
| Aprobar | `#aprobarBtn` | APROBADO |
| Aprobar y Generar otra | `#aprobar_next_Btn` | APROBADO |
| Anular Foto | `#anularFotoBtn` | RECHAZADO |
| Siguiente | `#siguienteBtn` | SALTEADO |

**El value de las opciones NO es el índice del frame: es la ruta del archivo.**
Algo como `FOTOS/.../W15..._025B.jpg`. Asignar `select.value = 5` no hace nada.
Hay que recorrer las opciones y elegir aquella cuyo nombre termina en `_NN`,
extrayendo el número con `/_(\d+)([A-Z])?\.jpg(\?|$)/i`.

**Hay que setear la cámara primero y esperar.** Cambiar `#camara` dispara una
carga asíncrona que repuebla los desplegables de frames. Si se escriben los frames
antes, se pierden. `multas-copilot` resuelve esto con polling cada 500 ms hasta
que `#foto2` tenga más de una opción, con un tope de 10 intentos.

**Hay que disparar eventos.** `change` e `input` con `bubbles: true` en los
selects; para `#dominio`, además `blur`, porque la validación corre ahí.

**La letra de carril sale de la URL** con `/_(\d+)([A-Z])\.jpg(\?|$)/i`.

## Qué aporta el motor sobre lo que ya existe

`multas-copilot` completa los mismos campos con offsets fijos: foto2 = foto1 + 15,
videoDesde = foto1 − 1, videoHasta = foto1 + 16, acotados al máximo disponible.
Funciona, pero es una heurística ciega: no sabe dónde cruzó el vehículo ni cuándo
despejó la bocacalle.

El motor sí. `foto1` es el último frame en rojo antes del cruce con el vehículo
entero en cuadro, corrido `margen_foto1` frames hacia atrás; `foto2` es el frame
en que despeja. Los dos salen de la geometría del cruce, medida, y no de un +15.

## Cambios en el motor

Chicos y acotados.

**El veredicto conserva el formulario en las revisiones que lo tienen.** Hoy
`analizar_rafaga` construye el `Formulario` sólo en la rama de INFRACCIÓN y sale
antes en cualquier revisión, así que se pierden los cuatro frames aunque estén
calculados. Los casos afectados son los que hoy salen por vehículo de emergencia,
patente inválida o falta de token: en todos ellos `seleccionar_evidencia` ya
devolvió evidencia. El cambio es adjuntarla también en esa salida.

**`registro.registrar_decision` acepta un tercer desenlace: SALTEADO.** Hoy el
campo es texto libre, así que ya lo acepta; lo que falta es que la métrica lo
entienda.

**`registro.metricas` excluye los salteados del cálculo de coincidencia.** Hoy
cuenta como coincidencia las filas ciegas donde la decisión del motor equivale a
la humana, y toma todas las que tienen `decision_humana` no nula. Un salteo
guardado ahí contaría como **desacuerdo**: el motor dijo infracción, el humano no
dijo APROBADO, y la métrica lo lee como error del motor. Con suficientes salteos
la tasa de aciertos se hunde sola y la decisión de automatizar se tomaría sobre un
número falso.

Los salteados se cuentan aparte. Dicen algo útil y distinto: que el caso no era
obvio tampoco para el humano.

## Manejo de errores

Todo error termina en que el operador trabaja como hoy, nunca en un formulario a
medio completar.

- **Servicio caído**: el panel lo dice con esas palabras y cómo levantarlo. Es el
  caso más frecuente y ya está resuelto así en la extensión actual.
- **Cámara sin calibrar**: `/analizar` devuelve REVISION con el motivo. El panel
  ofrece el botón de calibrar, que ya existe.
- **Ráfaga multicarril**: se informa y se saltea, como quedó acordado.
- **Una opción que no existe**: si el índice que pide el motor no aparece entre las
  opciones del desplegable, ese campo queda sin tocar y el panel lo avisa. No se
  elige una opción aproximada.

## Qué se testea

**Unidad, en el motor**: que `metricas` excluya los salteados del cálculo de
coincidencia y los cuente aparte. Es la pieza donde un error se traduce en una
decisión de negocio equivocada.

**A mano, en la extensión**: no hay banco de pruebas de JavaScript en el proyecto
y montarlo para esto no se justifica. Se verifica sobre un caso real que los seis
campos queden con el valor esperado, que el desenlace se registre, y que un caso
ciego no muestre nada.

## Lo que NO entra en este alcance

- El lote nocturno y la lista de trabajo.
- Saltear el balde de descarte. Eso necesita la evidencia del modo sombra: ~500
  casos con cero falsos negativos, que es lo que este asistente va a construir.
- Tocar el veredicto del motor.

## Riesgos y puntos a verificar

**El índice del motor contra el `_NN` del archivo.** El motor numera por orden de
la ráfaga; los archivos van `f00`, `f01`. Deberían coincidir, pero es exactamente
el supuesto que produce un acta con el frame equivocado sin ninguna señal. Va con
una comprobación explícita en la implementación: si no coinciden, no se completa.

**Anclaje.** El asistente muestra su veredicto antes de que el operador decida.
Los 9 de cada 10 casos visibles quedan contaminados por construcción, y por eso el
décimo importa tanto.

**El tiempo de análisis.** 20-30 s por ráfaga. Si en la práctica resulta más lento
que trabajar a mano, la respuesta no es apurar el motor sino analizar el caso
siguiente mientras el operador trabaja en el actual — que requiere anticipar la
navegación y no entra en este alcance.
