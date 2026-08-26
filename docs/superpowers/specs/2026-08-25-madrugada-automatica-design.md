# Madrugada automática: el bot arranca solo cuando cargan multas

## Por qué

Las multas del portal `sitve.com` son **una carrera**. La cantidad disponible por
concesión es un pozo compartido: sólo es tuyo el caso que abrís, y lo que no
abriste se lo lleva otro operador. Mientras el operador duerme, ese pozo se
vacía sin él.

Ya existe `multas-watcher`: un proceso Node que hace poll al portal cada 5
minutos y avisa por Telegram cuando aparecen multas nuevas. El aviso llega, pero
a las 4 de la mañana no hay nadie para actuar.

**Lo que este trabajo agrega:** que ese mismo aviso ponga a trabajar al bot de
triage que ya existe, sin intervención humana, hasta vaciar la cola.

## Alcance

**Concesiones habilitadas:** Florencio Varela, Rawson, San Francisco.
**Pocito queda excluido** por decisión del operador.

**Tipo de infracción:** `Semaforo Luz Roja`.

**Fuera de alcance:** cualquier cambio al criterio con que el motor decide. Este
trabajo mueve *cuándo* y *sobre qué* corre el bot, nunca *qué decide*.

## Lo que se midió del portal

Todo lo de esta sección se leyó del portal real el 25/08, no se supone.

**Pantalla de selección** — `GET /transitoPortal/private/captura_dropbox/seleccion`

```html
<form id="pre-digitacion-form" action="/transitoPortal/private/captura_dropbox" method="post">
  <select name="concesionId">      <!-- 26 opciones -->
  <select name="tipoInfraccionId"> <!-- 6 opciones -->
  <input type="hidden" name="concesion">        <!-- lo llena jQuery on change -->
  <input type="hidden" name="tipoInfraccion">   <!-- lo llena jQuery on change -->
```

| Concesión | `concesionId` |
|---|---|
| Florencio Varela | `11` |
| Rawson | `39` |
| San Francisco | `42` |
| ~~Pocito~~ (excluido) | `43` |

`Semaforo Luz Roja` = `tipoInfraccionId` **3**. Los otros cinco tipos (`2` Senda,
`8` Giro, `9` Cruce Vial, `10` Pesados, `15` Giro Indebido) no se tocan.

**La tabla de disponibles sólo lista concesiones que tienen trabajo.** Si
Florencio Varela no aparece, es que está en cero.

**Login** — `GET /transitoPortal/index.html`

```html
<form action="/transitoPortal/j_spring_security_check" method="post" id="login-form">
  <input type="text" name="j_username">
  <input type="password" name="j_password">
```

**Cola vacía** — al agotarse una concesión el portal abre un modal de bootbox
con el cuerpo `No se encontraron más operaciones` y un botón
`[data-bb-handler="main"]` que dice `Volver`.

**Límite por caso:** 29 minutos. Sobra: un caso cuesta entre 15 y 30 segundos.

## Restricciones que mandan sobre el diseño

**Una sola sesión por usuario.** Cada login nuevo invalida el anterior. El
watcher se loguea, y el navegador también. **Esta es la restricción central.**

**Saltear regala el caso.** Un caso salteado va a la cola de otro operador y no
vuelve. Con el bot salteando el 49% de los casos —medido sobre 2.158—, una
madrugada le entrega la mitad de lo que abre al competidor. **Es el precio
aceptado de no emitir actas sin revisar.**

**El bot no es headless.** El servicio en `127.0.0.1:8000` y una extensión
dentro de Chrome. La PC queda prendida con Chrome abierto.

**El piloto automático es incondicional.** `asistente.js` termina con
`vigilar({alAparecer, alCargar})` sin bandera de apagado, el `manifest.json` sólo
declara `content_scripts` —no hay service worker ni permiso `storage`— y la cola
avanza sin recargar la página. **Nada de lo que pase en el servicio lo detiene
por sí solo.** De acá sale el diseño de los frenos.

## Arquitectura

Cinco estados. El **servicio de triage** es el único que los conoce: es lo único
que ya corre 24/7 con supervisor, y lo único con lo que las otras dos piezas ya
hablan.

```
   REPOSO ─────────────────────────────────────────────────────┐
     │  el watcher polea cada 5 min                             │
     │  detecta FV / Rawson / San Francisco  →  POST /trabajo   │
     ▼                                                          │
   PENDIENTE            (vence a los 3 min)                     │
     │  el watcher deja de polear                               │
     │  una pestaña lo reclama  →  POST /trabajo/tomo → token   │
     ▼                                                          │
   TRABAJANDO           (vence a los 5 min sin latido)          │
     │  login si hace falta → selección → casos                 │
     │                                                          │
     ├── cola vacía en las tres concesiones ────────────────────┤
     ├── freno (sesión, modal, anulaciones, operador) ──────────┤
     ▼                                                          │
   FRENADO                                                      │
     │  el piloto queda desarmado; la extensión confirma        │
     ▼                                                          │
   ENFRIANDO            (30 min si el fin no fue normal)  ──────┘
```

**Por qué hay un estado FRENADO antes de liberar al watcher.** Frenar no es
cambiar un estado: es dejar de apretar botones. Hasta que la extensión no
confirme que dejó de actuar, liberar al watcher significa que su próximo login
tumbe la sesión **en medio de una anulación**, dejando el expediente a mitad de
camino contra una pantalla de login. Primero se desarma, después se libera.

**Por qué PENDIENTE vence.** Si Chrome está cerrado o la PC se reinició, nadie
reclama el trabajo y el watcher se quedaría pausado **para siempre y en
silencio** — y como el estado se persiste, reiniciar el servicio no lo arregla.
Se acabaron también los Telegram que hoy sí funcionan. El reloj arranca en el
`POST /trabajo`, no en el primer latido, y al vencer vuelve a REPOSO con un
aviso: *"anuncié trabajo y nadie lo tomó"*.

**Por qué hay ENFRIANDO.** El watcher sólo avisa cuando una fila **aumentó**
respecto de `state.json`. Sin enfriamiento, un freno a las 3:00 se re-dispara a
las 3:05 con el próximo +1 y el bot vuelve a chocar con lo mismo toda la noche.
Los frenos por sesión caída y modal desconocido **no se re-arman solos**: exigen
que el operador los levante.

## El watcher

Tres cambios, y uno de ellos corrige un supuesto equivocado del primer borrador.

**1. Antes de cada ciclo consulta `GET /trabajo`.** Si el estado no es REPOSO,
saltea el ciclo sin loguearse, sin pedir la lista y sin tocar la sesión.

**2. Falla CERRADO, no abierto.** Si el servicio no contesta, el watcher
**también saltea el ciclo** dentro de la franja nocturna configurada.

> El primer borrador decía lo contrario —"si el servicio no contesta, sigue como
> hoy"— y estaba mal. "Como hoy" es: `fetchList` recibe un 302 y llama a
> `loginIfCooldownAllows` → `login()`. O sea que un servicio caído produce
> exactamente el login que le tumba la sesión al bot. Un ciclo perdido no cuesta
> nada; un login cuesta la noche.

**3. Al detectar una concesión habilitada**, además del Telegram hace
`POST /trabajo`.

**Relé de Telegram.** La respuesta de `GET /trabajo` puede traer mensajes que el
servicio quiere mandar. El watcher los emite con el bot que ya tiene. No hace
falta canal nuevo ni duplicar el token.

## El servicio — el recurso `/trabajo`

| Verbo | Qué hace | Quién |
|---|---|---|
| `GET /trabajo` | Estado, credenciales (sólo en PENDIENTE), mensajes a enviar | watcher y extensión |
| `POST /trabajo` | Anuncia trabajo detectado | watcher |
| `POST /trabajo/tomo` | **Reclama** el trabajo. Devuelve token; el segundo que llame recibe "ya tomado" | extensión |
| `POST /trabajo/login` | Autoriza un intento de login. Niega a partir del segundo fallido | extensión |
| `POST /trabajo/latido` | Refresca la marca de vida. Exige token | extensión |
| `POST /trabajo/fin` | Cierra con un motivo. Exige token | extensión |

**El reclamo es un POST y no un efecto del GET.** Sin verbo propio, la
transición la dispararía el `GET` — que también llama el watcher— y dos pestañas
del portal arrancarían las dos sobre el mismo trabajo.

**Los contadores viven en el servicio, no en la página.** El login navega y el
content script se reinicia con cada navegación, así que un contador en la página
no cuenta nada. Y las anulaciones se cuentan sobre `registro.db`, que es lo
durable y ya las tiene como `RECHAZADO_BOT`.

**La marca de vida** se refresca **al empezar y al terminar cada caso**, no sólo
al terminar. Vence a los **5 minutos**, con margen sobre el peor caso medido
(un caso cuesta 15-30 s; el timeout de `/analizar` es menor).

**Credenciales.** El servicio las lee del `.env` del watcher y las devuelve en
`GET /trabajo` **sólo mientras el estado es PENDIENTE**. Nunca se loguean.

## La extensión

Un módulo nuevo, separado del piloto automático probado. Responsabilidades:

1. **Reclamar** el trabajo con `POST /trabajo/tomo`. Si no gana, no hace nada.
2. **Loguearse** si hace falta, pidiendo permiso al servicio primero.
3. **Navegar**: selección, concesión, tipo, enviar.
4. **Vigilar** al piloto mientras trabaja, y **desarmarlo** al frenar.
5. **Reportar** con latidos y un fin con motivo.

**El detalle que hay que hacer bien o el formulario viaja vacío.** Los `select`
tienen ocultos gemelos que jQuery llena en el evento `change`. Asignar `.value`
no lo dispara. Hay que despachar `change`.

**Confirmación por texto antes de enviar.** El `concesionId` viaja al servidor
pero el texto de la opción lo valida — el mismo patrón que ya usan los motivos de
anulación. Entrar a la concesión equivocada sería procesar multas de otro
cliente.

**Orden: por total disponible** en la tabla viva al volver a selección. Es lo que
maximiza el trabajo hecho antes de un corte.

> El primer borrador decía "el mismo criterio con que el watcher ya ordena" y era
> falso: el watcher ordena por `delta` —cuántas aparecieron— no por total.

**Los IDs viven en config**, no en el código.

## Los frenos

### El actuador: cómo se apaga realmente el piloto

Los frenos no son transiciones de estado. El que aprieta botones es el piloto, y
es incondicional. **El apagado usa un mecanismo que ya existe y está probado:**
`/analizar` ya devuelve `ciego`, y con `ciego: true` el piloto no toca nada
—`desenlaceDelBot` retorna `null` y `hayQueTocarElFormulario` también—.

Al frenar, el servicio **marca ciego todo análisis** hasta que el trabajo se
cierre. Eso desarma al piloto sin tocar una línea del código probado. Además el
módulo saca la pestaña de la pantalla de caso.

Recién cuando la extensión confirma el desarme se libera al watcher.

### Los cinco frenos

| Freno | Detección | Se re-arma solo |
|---|---|---|
| **Cola vacía** | Modal bootbox `No se encontraron más operaciones` → Volver → siguiente concesión | Sí, es el fin normal |
| **Sesión caída** | Redirección a `index.html`/`logon`, o desaparece el formulario | **No.** Nunca re-loguea |
| **Modal desconocido** | Un `.bootbox` fuera del catálogo compartido | **No** |
| **Operador presente** | Evento con `isTrusted` fuera de la ventana de supresión del bot | Sí, al próximo disparo |
| **Anulaciones** | Más del 50% de `ANULAR` en los últimos 20 casos, sobre `registro.db` | **No** |

**El catálogo de modales es compartido.** El piloto abre bootbox propios en su
flujo normal —"Se generó correctamente la infracción", "infracción repetida", el
diálogo de anulación—. Un clasificador que sólo conozca los del módulo nuevo
frenaría en cada caso aprobado. Un único clasificador de texto puro, usado por
los dos módulos, testeable con `node --test`.

**`isTrusted` y ventana de supresión.** El piloto clickea y arrastra dentro de la
página. Sin filtrar, el freno de "operador presente" se dispara con los clics del
propio bot.

**Anulaciones: tasa sobre ventana, no seguidas.** "10 seguidas" casi nunca
dispara: basta una aprobación intercalada para reiniciar el contador. La tasa
sobre las últimas 20 detecta el patrón real —una cámara mal calibrada anulando de
a ratos— y el contador vive en el servicio, que sobrevive a las navegaciones.

### Dos bloqueos que no son frenos y también matan la noche

**Cámara sin calibrar.** `alAparecer` pone `esperandoCalibracion = true` y
`alCargar` retorna sin analizar hasta que aparezca otro caso. A las 4 AM nadie va
a dar los dos clics: el bot queda sentado. **En modo madrugada, una cámara sin
calibrar se saltea** y se encola un mensaje con la clave de cámara para
calibrarla de día.

**`/analizar` falla o vence.** El catch deja `estado = {error}`, `desenlaceDelBot`
devuelve `null` y no se aprieta nada: el bot queda sentado sin que ningún freno
lo destrabe. **Se reintenta con tope y, agotado, se saltea el caso.**

**Watchdog por caso**, además del de trabajo: si un caso lleva más de N segundos
sin desenlace, se saltea. El vencimiento del trabajo entero es la última red, no
la primera.

## Qué NO hace

- **No baja el listón del motor.** Un caso que hoy va a REVISION sigue yendo.
- **No abre Chrome.** Sin Chrome no hay madrugada.
- **No re-loguea tras perder la sesión.** Para y avisa.
- **No reintenta el login.** Un intento por trabajo, autorizado por el servicio.
- **No toca Pocito** ni ningún tipo que no sea Semaforo Luz Roja.

## Cómo se prueba

**Python** — endpoints, máquina de estados, vencimiento de PENDIENTE y de la
marca de vida, exclusión del reclamo, contador de anulaciones sobre `registro.db`,
que las credenciales no se sirvan fuera de PENDIENTE, que el estado persistido se
venza contra su timestamp guardado y no contra la hora de arranque.

**JavaScript** — funciones puras: el clasificador de modales compartido, cuál
concesión sigue, cuándo hay que frenar, cómo se arma el formulario. Con
`node --test`.

**Lo que ninguna suite puede probar: el portal real.** Que el `POST` de selección
entre bien, que el modal aparezca donde se cree, que el login funcione desde la
extensión.

**Por eso la primera corrida es vigilada y no es opcional:** de día, con el
operador mirando, sobre una concesión con pocas multas.

## Riesgos aceptados, por escrito

**El bot emite actas sin que nadie las mire.** Ya lo hace hoy —el 90% de las 842
multas las emitió solo— pero de día hay alguien que puede notar algo raro. De
madrugada no. Los frenos reemplazan a esa vigilancia y son más débiles que un
humano atento.

**Se regala la mitad de lo que se abre.** El 49% de salteos, en una carrera, son
casos que se lleva el competidor. Es deliberado.

**Las credenciales del portal se sirven por HTTP local sin autenticación**
mientras hay trabajo pendiente. Decisión explícita del operador.

**El apagado del piloto depende de que la extensión siga viva.** Si Chrome muere
justo al frenar, el desarme no llega a aplicarse — pero tampoco queda nadie
apretando botones, así que el modo de falla es benigno.
