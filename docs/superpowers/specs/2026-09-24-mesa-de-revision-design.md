# Mesa de revisión: aprobar un acta desde una sola pantalla

**Fecha:** 24/09/2026
**Estado:** diseño acordado en conversación, con maquetas sobre un caso real.
Falta que el dueño revise este documento antes de planificar.

## Para qué

Desde el 22/09 el bot analiza, saltea y anula solo, y cuando encuentra una
infracción **deja el acta preparada** (los seis campos y el recorte) y espera el
clic de una persona (`APRUEBA_SOLO = false` en `extension/asistente.js`). Casi todo
se aprueba: el 23/09 fueron 141 actas aprobadas, 4 salteadas y 2 anuladas.

Revisar hoy es incómodo. El panel del asistente es una caja de 280 px que muestra
números (`foto1=11`, `foto2=24`…), y para verificar hay que ir a buscar cada
miniatura al portal. La persona trabaja con una serie en el otro monitor, porque la
tarea es tediosa. El aviso sonoro la trae de vuelta, y en ese momento tiene que
poder decidir en segundos.

**Objetivo:** mostrar en una sola pantalla todo lo que la persona revisa, y dejar
que corrija lo que haga falta con el mouse, sin ir al portal.

**Cómo se sabe que funciona:**

- Un acta sin nada para corregir se aprueba con **un clic**, después de mirar una
  sola pantalla.
- Cualquiera de las cuatro correcciones (frames, dominio, recorte, anular) se hace
  **sin salir de la mesa**.
- Lo que se emite es **exactamente lo que se ve**.

## Qué revisa la persona, en este orden

1. **El vehículo:** que no sea oficial, que no esté remolcado, que sea el que cruzó.
2. **Las fotos del acta:** la posición del vehículo en foto1 y foto2, y que el
   semáforo se vea en rojo en las fotos.
3. **El dominio:** que esté bien tipeado.
4. **Los frames:** cambiarlos si el bot eligió mal.

Cuando algo está mal, las cuatro correcciones ocurren en la práctica: cambiar
frames, corregir el dominio, rehacer el recorte, anular o saltear.

## Principios

1. **La multa la emite el clic de la persona.** La mesa nunca aprueba sola. Su
   botón Aprobar aprieta el del portal, y el registro lo anota como `APROBADO` a
   secas, igual que hoy.
2. **Lo que se ve es lo que el portal tiene.** La mesa muestra los valores que
   están escritos en el formulario del portal (desplegables, dominio, recorte), no
   la propuesta del bot. Al corregir, escribe en el portal con el mismo mecanismo
   que ya usa el bot (`asignar`, `recortarPatente`) y **vuelve a leer**. Si una
   escritura no prende, se ve.
3. **Todo con el mouse.** El teclado solo se usa para tipear letras del dominio.
4. **Nada lee la lámpara.** El zoom del semáforo es un recorte fijo por cámara que
   marca una persona, para que lo mire una persona. Ningún cálculo sale de esos
   píxeles, así que se respeta lo decidido el 20 y el 21/09 (sin lectura de
   lámpara, manda el TIR).
5. **Todo cambio se ve contra lo que puso el bot y se puede deshacer** con un clic.

## Cuándo aparece y cuándo se va

**Aparece** cuando el asistente deja un acta preparada, en el mismo momento en que
suena el aviso (`prepararParaAprobar`). En un caso con varias actas vuelve a
aparecer cuando se carga la siguiente.

**Se va:**

- al aprobar, anular o saltear desde la mesa;
- cuando el portal cambia de caso;
- con **Ver el portal**. En ese caso queda un botón flotante, **Volver a la
  revisión**, y la mesa vuelve a leer el formulario al reabrirse. Si mientras
  tanto se tocó algo en el portal, lo muestra.

**No aparece** en lo que hoy resuelve el bot solo (REVISIÓN y NO_INFRACCIÓN se
saltean, ANULAR se anula), ni en errores o cámaras sin calibrar. Esos siguen en el
panel actual, que no cambia.

## La pantalla (opción A, "en el orden de la revisión")

Ocupa la pestaña entera, sobre el portal. Su tamaño es relativo a la ventana, así
que se adapta a cualquier monitor.

```
┌ INFRACCIÓN · cruzó con 5,0 s de rojo · frame 21 · Florencio Varela · cámara B · Acta 1 de 1   [Ver el portal] ┐
├ ⚠ Para mirar: …                                                                                               ┤
├ 1 VEHÍCULO ─────────┬ 2 FOTOS DEL ACTA ───────────────────────┬ 3 DOMINIO ──────────────────────────────────┤
│ el vehículo         │ ◀ foto1 · f18 · TIR 3,6 s ▶  [semáforo] │ la chapa ampliada                           │
│ ampliado            │ [foto grande con recuadro y línea]      │ [ M T J 1 1 0 ]   ✓ 100%                    │
│                     │ ◀ foto2 · f22 · TIR 6,0 s ▶  [semáforo] │ [✎ Corregir] [✂ Recortar de nuevo]          │
│                     │ [foto grande con recuadro y línea]      │ el recorte que va al acta                   │
│                     │ video ◀ f17 ▶ → ◀ f23 ▶ [semáforos]      │                                             │
├ RÁFAGA  0 1 2 … 17▶ 18F1 … 21cruce 22F2 23■  (clic en un cuadro para usarlo) ───────────────────────────────┤
└ [Anular ▾] [Siguiente]                         Sin cambios: vas a aprobar lo que armó el bot   [✓ Aprobar] ┘
```

Las maquetas aprobadas están en `.superpowers/brainstorm/1202-1790282115/content/`
(`layout-v2.html` opción A, `correcciones.html`, `semaforo.html`), hechas con el caso
real `florencio_varela/3/186/B` del 24/09.

### Encabezado y "Para mirar"

El encabezado dice la decisión, el TIR del cruce, la cámara y "Acta k de N".

La franja **Para mirar** aparece solo si hay algo. Cada aviso sale de un dato del
veredicto:

| Aviso | De dónde sale |
|---|---|
| Otro vehículo cruzó en rojo y quedó sin acta (con el motivo) | `sin_acta > 0` y `motivo` |
| foto1 con el vehículo ya X% pasado | `pasado_foto1 > 0` |
| En tal foto el detector no vio al vehículo | la foto no tiene caja en `vehiculo` |
| Patente con confianza menor a 0,90 | `patente_score` |

Sin avisos, la franja no aparece. **No hay avisos por TIR bajo:** el 21/09 se
decidió no tratar distinto los cruces con poco rojo.

### 1 · Vehículo

Es un recorte ampliado del infractor, sacado del frame donde su caja es más grande
sin tocar los bordes del cuadro, o sea donde está más cerca y entero. Deja un margen
de 25% a los costados y de 60% hacia adelante, para que se vea si lo remolcan o si
remolca a otro. Si no hay cajas, se muestra foto1 entera.

Debajo van tres recordatorios: ¿oficial? ¿remolcado? ¿es el que cruzó? Si no
corresponde multar, se usa **Anular ▾**.

### 2 · Fotos del acta

- foto1 arriba de foto2. Cada una tiene su frame y su TIR, y a la derecha el
  **semáforo de cerca** en ese mismo frame.
- Sobre cada foto se dibujan el **recuadro del infractor** (celeste), la **línea
  de detención** (celeste punteada) y la **salida** (naranja punteada). Es lo que
  deja ver, por ejemplo, que en una foto2 donde lo más visible es una moto el acta
  es del auto del fondo.
- Abajo va el video, de desde a hasta, con los semáforos de esos dos frames en
  chico.
- Si un frame no tiene TIR determinado, dice "TIR sin determinar". Si el detector
  no vio al vehículo en ese frame, la foto sale sin recuadro y lo dice: **no se
  inventa un recuadro**.

### 3 · Dominio

- La **chapa ampliada**, sacada de `recuadro_patente` en su frame, para comparar
  letra por letra.
- El **dominio tal como está escrito en el portal**, en letra grande, con la
  confianza de la lectura.
- **El recorte que va al acta**, tal como lo tiene el portal ahora. Se lee del
  preview del portal, no se recalcula.
- Botones **✎ Corregir** y **✂ Recortar de nuevo**.

### 4 · Ráfaga

Todos los frames en una tira, con su número y una marca de color según el TIR:
rojo, amarillo (TIR 0) o sin determinar. Llevan las marcas F1, F2, ▶ (inicio del
video), ■ (fin) y **cruce**.

La maqueta tenía además una marca "sin acta" sobre el frame del otro vehículo.
Queda afuera: el veredicto dice ese frame solo dentro del texto del motivo, y el
aviso de "Para mirar" ya lo cubre.

### Barra de acciones

**Anular ▾** y **Siguiente** van a la izquierda, lejos de **✓ Aprobar**, que va a la
derecha, para que un clic apurado no anule. En el medio va el resumen de cambios:
"Sin cambios: vas a aprobar lo que armó el bot" o "Cambiaste: foto1 (f18 → f17) ·
dominio".

Con varias actas el botón dice **✓ Aprobar y seguir con el acta 2 de 3**.

Aprobar se deshabilita, diciendo por qué, mientras se está escribiendo algo en el
portal o si al acta le falta un campo o el recorte.

## Correcciones, todas con el mouse

**Mover una foto un frame.** Las flechas ◀ ▶ al lado de foto1, foto2, inicio y fin
del video corren ese campo al frame anterior o siguiente de los que ofrece el
desplegable del portal. La foto, el recuadro, el TIR y el semáforo se actualizan
solos. El campo queda marcado "cambiada · el bot había puesto f18 · ↺ volver".

**Elegir cualquier frame.** Un clic en un cuadro de la tira abre una ventanita con
ese frame grande, su TIR y cuatro botones: *usar como foto1 / foto2 / inicio del
video / fin del video*.

Al elegir un frame se avisa, **sin impedirlo**, si está en amarillo o sin TIR, o si
el orden queda incoherente (foto1 después de foto2, o un video que no contiene a las
dos fotos). La persona decide.

**Corregir el dominio.** ✎ Corregir convierte el texto en un campo editable con todo
seleccionado. Guardar escribe `#dominio` en el portal (en mayúsculas y sin
espacios, disparando los eventos que el portal escucha), y Cancelar lo deja como
estaba. Si el bot tuvo otras lecturas para esa chapa (candidatos de
`lecturas_patente` distintos del actual), aparecen como botones para elegir con un
clic.

**Recortar de nuevo.** Se abre un visor con el vehículo ampliado en el frame de la
chapa. Tiene ◀ ▶ para cambiar de frame y **ver el cuadro entero**, para tomar la
chapa de otro vehículo, como el que remolca.

La persona arrastra un rectángulo sobre la chapa. Al costado ve **cómo va a quedar
en el acta**, calculado con la misma `regionDeRecorte` que usa el portal. **Usar
este recorte** llama a `recortarPatente(frame, caja)`. Si sale bien, la mesa
muestra el preview nuevo del portal; si falla, dice por qué y deja el recorte
anterior.

**Anular.** El menú **Anular ▾** tiene los 14 motivos del portal. Cada uno se busca
por código y se confirma por texto, como hoy (`opcionDeMotivo`), así que
`MOTIVOS_DE_ANULACION` pasa de 3 a 14 entradas.

Con **Vehículos Oficiales** aparece una confirmación con la casilla *"Sumar AB123CD
al padrón de oficiales: la próxima vez el bot lo anula solo"*, marcada de entrada,
y botones rápidos para la nota (Policía, Bomberos, Ambulancia, Municipal, Otro).
El dominio que se muestra es el que va a entrar al padrón, ya con las correcciones.

**Siguiente.** Aprieta `#siguienteBtn` y devuelve el caso a la cola, como hoy.

**Actas 2 en adelante de un mismo caso.** Ahí el caso ya emitió actas, y el
comportamiento del portal al anular en ese estado no está medido. La mesa no ofrece
Anular: para no multar a ese vehículo se usa **Siguiente**, que es lo mismo que
hace hoy el bot cuando no puede cargar una acta posterior.

## El semáforo: se marca una vez por cámara, cuando aparece

Cada cámara guarda un rectángulo nuevo, `zoom_semaforo: [x1, y1, x2, y2]`, en
píxeles del cuadro original, dentro de `datos/camaras.json`. **No es una ROI de
lectura:** ningún código mira esos píxeles. Solo dice qué parte de la foto ampliar.

**Cuándo se marca.** La mesa lo pide sola la primera vez que llega un acta de una
cámara sin semáforo marcado. Donde iría el zoom aparece un hueco con *"Semáforo sin
marcar en esta cámara · Marcar"*. Marcarlo **no es obligatorio**: se puede aprobar
igual, y lo vuelve a pedir en la próxima acta de esa cámara.

**Cómo se marca:**

1. Clic en Marcar: se abre foto1 grande.
2. Un clic cerca del semáforo, sin necesidad de puntería: la imagen se acerca ×4
   alrededor de ese punto.
3. Se arrastra un rectángulo que abarque las tres luces. Al costado se ve cómo va a
   quedar el zoom, y Guardar lo manda a `POST /camara/semaforo`.

Desde ahí el zoom aparece solo en los cuatro frames del acta, con el rectángulo más
un 30% de aire. Debajo de los zooms queda siempre un enlace **remarcar**, para
cuando una cámara se mueve.

**Cuánto trabajo es.** Del 17 al 24/09 hubo 839 infracciones de 81 cámaras. Las 10
más frecuentes cubren el 75% de las actas, y las 20 más frecuentes, el 86%. Serían
unos 20-30 clics el primer día, repartidos a medida que aparecen.

Recalibrar la línea de una cámara conserva su `zoom_semaforo`, igual que conserva
`margen_lampara`.

## Después de apretar Aprobar

1. Si hubo cambios, la mesa los manda a `POST /correccion` con `keepalive`, porque
   el portal navega. La fila del caso se toma al abrir la mesa, no después: tras el
   primer clic `estado.fila_id` se borra.
2. Aprieta `#aprobarBtn`, o `#aprobar_next_Btn` si quedan actas. El escuchador que
   ya existe lo anota como `APROBADO` de una persona.
3. Cierra sola el aviso del portal, en el mismo orden que usa `aprobarSolo`:
   apretar, cerrar el aviso y **recién ahí** cargar la acta siguiente, si la hay.
   - **"Se generó correctamente"**: el portal pasa al caso siguiente.
   - **"Infracción repetida"**: se anula por Secuencia Repetida, igual que lo haría
     el bot.
   - **Otro mensaje, o el caso no avanzó**: **la mesa vuelve a aparecer con el
     mensaje del portal**, y **no** se aprieta Siguiente. Si una aprobación de una
     persona no prosperó, tiene que verla. El bot, en cambio, saltea: esa
     diferencia es a propósito.
   - Con **"Aprobar y seguir"**, el caso no avanza porque sigue la misma ráfaga. Si
     el aviso es de éxito o no hay aviso, se carga la acta siguiente y la mesa
     vuelve a aparecer con ella. Si el portal contesta otra cosa, incluida
     "repetida", la mesa vuelve a aparecer con ese mensaje y decide la persona.
   - La mesa **nunca se reabre sobre otro caso**. Antes de abrirse comprueba que la
     ráfaga en pantalla sea la misma para la que se preparó el acta.

La cola del proceso (cerrar el aviso, detectar la repetida, comprobar que el caso
avanzó) sale de `aprobarSolo` a una función compartida, para que el camino del bot
y el de la persona no se separen.

## Lo que aprende el bot

**Correcciones.** Se agrega una tabla nueva en `datos/registro.db`:
`correcciones(id, fila_id, acta, campo, bot, final, momento)`. Los campos posibles
son `foto1`, `foto2`, `fotoVideoDesde`, `fotoVideoHasta`, `dominio`, `recorte` y
`anulacion`. En `recorte`, `bot` y `final` guardan el frame y la región (el del bot
y el que marcó la persona). En `anulacion`, `final` es la clave del motivo.

`/metricas` suma un bloque `revision_humana` con cuatro cifras:
- cuántas actas aprobó una persona;
- cuántas de esas aprobó con cambios;
- cuántas veces se cambió cada campo;
- cuántas veces se anuló por cada motivo.

Es la primera medición de **cuántas veces el acta del bot necesitaba arreglo**. Es
el dato que haría falta para discutir con números si algún tipo de caso puede volver
a aprobarse solo. Esta spec no propone eso.

**Padrón de oficiales.** `POST /oficiales` llama a
`PadronOficiales.agregar(dominio, nota, fuente="revision")`. La nota lleva el tipo
elegido, la cámara y la fecha. Respeta la regla del padrón ("no se alimenta sola
desde las anulaciones por rotulación"), porque lo decide una persona mirando la
foto, y el dominio que entra es el que esa persona vio y confirmó.

## Cambios en el servicio

- **`veredicto.py`.** Se agregan dos datos, que **no cambian ninguna decisión**:
  - `vehiculo`, en `Acta` y en `Veredicto`: lista de `{"frame", "caja"}` con la caja
    del infractor en cada frame donde lo vio el seguimiento (`traza.detecciones`),
    en píxeles enteros del cuadro original.
  - En `Acta`, además, `frame_cruce`, `tir` y `pasado_foto1` de ESE vehículo. Hoy
    solo los tiene el veredicto, que es la copia de la primera acta, y el encabezado
    y los avisos de la segunda acta en adelante los necesitan.
  - `tir_por_frame`, en `Veredicto`: lista de `{"frame", "tir"}` con el TIR
    determinado de cada frame, recuperados por aritmética incluidos. Un frame que
    no está es un frame sin determinar.
- **`camaras.py`.** `ConfigCamara.zoom_semaforo: tuple[int, int, int, int] | None`.
  `RepositorioCamaras.obtener` lo lee y `guardar` lo escribe. Ojo: `obtener` arma la
  config campo por campo, así que sin leerlo ahí el dato se perdería en silencio.
- **`api.py`:**
  - `GET /camara` suma `linea`, `salida` y `zoom_semaforo` cuando la cámara está
    calibrada. Ya se consulta al empezar cada caso.
  - `POST /camara/semaforo {url, x1, y1, x2, y2}` guarda el rectángulo sin tocar
    nada más. Si la cámara no está calibrada, responde 404.
  - `POST /correccion {fila_id, acta, cambios: [{campo, bot, final}]}`.
  - `POST /oficiales {dominio, nota}`.
  - `/metricas` suma `revision_humana`.
- **`registro.py`.** La tabla `correcciones` se crea con `CREATE TABLE IF NOT
  EXISTS` al abrir el registro, como el resto del esquema, junto con
  `registrar_correcciones` y las cifras nuevas.

## Cambios en la extensión

- **Tres archivos nuevos, separados por responsabilidad:**
  - **`mesa_modelo.js`:** todo lo que se calcula sin tocar el DOM. Se exporta para
    probarlo con `node --test`, igual que los otros archivos. Por ejemplo:
    - la región del vehículo;
    - la región del zoom del semáforo;
    - el frame anterior o siguiente entre los disponibles;
    - la lista de cambios contra el bot;
    - los avisos de "Para mirar" y de frames dudosos;
    - el texto del botón Aprobar.
  - **`mesa_vista.js`:** las piezas de DOM (crear elementos sin `innerHTML`,
    mostrar una parte de un frame, dibujar el recuadro y las líneas) y el **visor**
    donde se arrastra el rectángulo de la chapa o del semáforo.
  - **`mesa.js`:** la pantalla, su estado y sus botones.
- **`mesa.css`** (nuevo): los estilos, **inyectados por el manifiesto como
  `estilos.css`** y acotados a los contenedores `#triage-mesa` y `#triage-visor`.
  **No se usa Shadow DOM**: el CSS que inyecta el manifiesto no llega adentro de un
  Shadow DOM, y cargarlo de otra forma quedaría sujeto a la política de seguridad
  (CSP) del portal, que no está medida. El panel actual ya convive así con el
  portal.
- **`mesa.test.js`** (nuevo): las pruebas de `mesa_modelo.js`.
- **Un banco de pruebas** (`extension/banco/` y `scripts/banco_mesa.py`): monta la
  mesa sobre un caso real archivado, con un portal de mentira, fuera del manifiesto.
  Los datos que genera tienen fotos y patentes reales, así que quedan fuera de git.
- **`asistente.js`:**
  - abre la mesa en `prepararParaAprobar` y cuando termina de cargar la acta
    siguiente, y la cierra en `alAparecer`;
  - guarda en `estado` lo que devolvió `/camara`;
  - comparte con `aprobarSolo` la cola de "después de aprobar", con la diferencia
    para mensajes inesperados descrita arriba;
  - agrega el camino de anulación de una persona: `anularPorMotivo` sin marcar
    `decidiendoSolo`, anotando `RECHAZADO` recién cuando el caso avanzó, como hace
    `anularSolo`;
  - extiende `MOTIVOS_DE_ANULACION` a los 14 motivos.
- **`portal.js`:** suma `leerFormulario()`, `framesDisponibles()`,
  `escribirFrame(campo, indice)`, `escribirDominio(texto)` y `leerRecorte()`, y
  reutiliza `recortarPatente`. Todo lo que sabe del DOM del portal sigue en este
  archivo.
- **`manifest.json`:** carga `mesa.js` antes de `asistente.js` y declara `mesa.css`.
- **README de la extensión:** una sección sobre la mesa.

El panel chico (`#triage-asistente`) sigue como está para los otros estados: el
análisis en curso, los errores y el pedido de calibración. El aviso sonoro tampoco
cambia: suena al abrirse la mesa, que es cuando se lo necesita.

## Errores

Todos terminan en que la persona sigue pudiendo trabajar. En el peor caso es con
**Ver el portal**, a mano como hoy.

- **Falta un dato nuevo** (servicio viejo, un veredicto sin `vehiculo` o sin
  `tir_por_frame`): la mesa se arma igual, sin recuadros ni TIR en esa parte, y lo
  dice.
- **Una imagen no carga:** se ve un hueco que lo dice. Aprobar no depende de las
  imágenes.
- **Una escritura en el portal no prende** (una opción que no existe, un campo que
  el portal borró): el campo muestra el error y el valor que de verdad quedó, leído
  de vuelta.
- **El recorte falla:** se muestra el motivo que devuelve `recortarPatente` y queda
  el recorte anterior.
- **Aparece un aviso del portal que la mesa no conoce:** la mesa se corre para que
  se vea.
- **El servicio no responde al guardar una corrección, el semáforo o el padrón:** se
  avisa y **no se frena la aprobación**. Son datos para medir, no parte del acta.
- **La mesa revienta al abrirse:** el acta queda preparada en el portal como hoy,
  el panel chico dice "Acta lista" y lo que falló. Nada se aprueba por eso.
- **Hay una llave para apagarla**, `MESA_ENCENDIDA` en `asistente.js`, como
  `APRUEBA_SOLO`. Apagada, todo vuelve a funcionar como antes de la mesa.

## Pruebas

- **`node --test`:** las funciones puras de `mesa.js`, las ramas nuevas de
  `asistente.js` (abrir y cerrar la mesa, el camino de una persona después de
  aprobar, la anulación de una persona, los 14 motivos con código confirmado por
  texto) y las funciones nuevas de `portal.js`, con DOM falso como las pruebas
  actuales.
- **`pytest`:**
  - los dos campos nuevos del veredicto;
  - que `zoom_semaforo` se guarde, se lea y **sobreviva a una recalibración**;
  - los endpoints nuevos;
  - la tabla de correcciones y las cifras de `/metricas`.
- **Banco de pruebas:** una página local, fuera del manifiesto, que monta la mesa
  sobre un portal falso con un caso real del archivo. Sirve para verla y probarla
  con capturas antes de tocar el portal de verdad.
- **Primer día en el portal real:** el dueño la usa. Se comprueba en el registro que
  las aprobaciones se anotan como `APROBADO` y que las correcciones llegan.

## Fuera de alcance

- Atajos de teclado. Solo Enter y Esc dentro del campo del dominio, que es lo
  normal en un campo de texto.
- Mostrar en la mesa los casos de REVISIÓN.
- Armar un acta para el vehículo que quedó "sin acta". La mesa lo avisa; se hace en
  el portal.
- Cualquier lectura automática de la lámpara.
- Volver a aprobar solo.
