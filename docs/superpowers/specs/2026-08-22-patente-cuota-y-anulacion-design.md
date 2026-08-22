# Patente: aprovechar el plan nuevo y anular la ráfaga que no tiene dominio

## Qué resuelve

Tres cosas, y las tres cuelgan del mismo cambio de plan en PlateRecognizer: se
pasó de la capa gratuita a **50.000 lecturas mensuales y 8 llamadas por segundo**.

1. **La cuota nueva no se usa.** `leer_dominio` corta apenas consigue una lectura
   que alcanza, así que el presupuesto extra no compra nada. Y las llamadas salen
   en serie sin saber cuánto van, así que el límite por segundo se pasa por ráfaga
   y se absorbe con reintentos: medido el 20/08, **24 de 60 llamadas volvieron
   429**.
2. **El reconocimiento decide con una lectura cuando podría votar.** Hoy dos
   lecturas distintas de la misma chapa son "discrepan → REVISION", sin importar
   que una tenga cinco frames de apoyo y la otra uno.
3. **La ráfaga sin patente legible no se cierra.** Sale a `REVISION` y el bot la
   saltea con `Siguiente`, que la devuelve a la cola. Mañana vuelve a salir, el
   motor vuelve a no poder leerla, y vuelve a saltearse. El portal tiene un motivo
   de anulación —"sin dominio u obstruido"— que es exactamente lo que corresponde
   y que hoy no se usa.

## Decisiones tomadas y por qué

**El limitador es del cliente, no del reintento.** El 429 se sigue reintentando,
pero deja de ser el mecanismo de control: se pide permiso antes de llamar. Un
reintento sabe que ya se pasó; un limitador evita pasarse.

**El limitador vive por ráfaga, no por llamada.** `_acta_de` corre una vez por
infractor (`veredicto.py:790` reparte a `_varias_actas`), así que un limitador
creado dentro de `leer_patente` dejaría pasar 8/seg *por vehículo* y tres autos
harían 24. Se crea al lado del `httpx.Client()` en `analizar` y baja por
`comunes`.

**Se leen todos los recortes disponibles, sin tope artificial.** Con 50.000
lecturas por mes el corte al primer acierto no ahorra nada que importe: a ~20
recortes por vehículo, la cuota da para unos 2.500 vehículos mensuales. El tope
queda como constante configurable para el día que ese número se acerque, no como
política.

**Se vota entre frames; no se amplía lo que se envía.** La forma de mejorar el
reconocimiento es más lecturas independientes del mismo objeto, no más contexto
por lectura. Mandar la caja del vehículo en vez del recorte de la chapa es lo que
produjo `KGY604` con 0.99 de confianza: no era una patente mal leída, era la de
otro auto. Ese camino queda cerrado.

**La anulación necesita una causa tipada, no una frase.** Hoy `Dominio.motivo` es
prosa para que la lea un humano. Ramificar una acción irreversible sobre una
cadena de texto es frágil por construcción: se agrega `Dominio.causa`, un enum, y
`motivo` sigue siendo la prosa que ve el operador.

**Sólo anula la falla de la imagen, nunca la falla nuestra.** Anular es la única
acción del bot que no se puede deshacer (`extension/asistente.js:1024`). Cerrar un
caso por un 429 agotado, por un token faltante o por un error de red escribiría en
el expediente que no se veía la patente cuando lo que pasó es que no llegamos a
mirarla.

**La anulación es de la ráfaga, no del vehículo.** Si de tres infractores dos no
tienen patente legible pero uno sí, se emite el acta del que sí y los otros dos
quedan en `sin_acta` → `Siguiente`, como hoy. Anular ahí tiraría una infracción
legítima.

**El motor nombra la causa; la extensión elige la opción del combo.** El veredicto
viaja con la clave `"SIN_DOMINIO"`, no con el código numérico del portal. El
código es del portal y puede renumerarse; la causa es del motor y no.

## Arquitectura

### Pieza nueva: `src/triage/cuota.py`

```python
class Limitador:
    """Token bucket. `esperar()` bloquea hasta que haya crédito."""
    def __init__(self, por_segundo: float, reloj=time.monotonic, dormir=time.sleep)
    def esperar(self) -> None
```

Thread-safe (un `threading.Lock` sobre el crédito). El reloj y el `sleep` se
inyectan para poder testear sin esperar de verdad.

`PLATE_RECOGNIZER_RPS` en `.env`, default `8`. Un cambio de plan no toca código.

### Cadena de llamada

```
analizar (veredicto.py)
  └─ httpx.Client() + Limitador(rps)        ← se crean juntos, uno por ráfaga
       └─ comunes
            └─ _acta_de  (una vez por infractor)
                 └─ leer_dominio(..., limitador)
                      └─ ThreadPoolExecutor(max_workers=rps)
                           └─ leer_patente(..., limitador)   ← esperar() antes del POST
```

`httpx.Client` es thread-safe, así que se comparte el mismo entre los hilos.

### `patente.py`

- `leer_patente` recibe `limitador` y llama a `limitador.esperar()` antes de cada
  POST, incluidos los reintentos.
- `ESPERA_INICIAL` baja de 1.2 a 0.4. Con el limitador puesto, un 429 significa
  que nos pasamos por poco.
- `ResultadoPatente` gana `sin_cuota: bool`. Hoy el 429 agotado devuelve lo mismo
  que "no se encontró ninguna patente" (`patente.py:236`), y sin separarlos la
  anulación no puede distinguir "no se ve" de "no llegamos a mirar". El mismo
  campo se marca cuando la llamada falla por transporte (`httpx.HTTPError`): los
  dos son "no llegamos a mirar".

### `lector_dominio.py`

- `INTENTOS` deja de ser 5 y de cortar al primer acierto. Se leen **todos** los
  recortes que devuelve `recortes`, en paralelo, con un techo alto y configurable
  (`PLATE_RECOGNIZER_FRAMES`, default 24) que existe sólo para acotar una ráfaga
  patológica.
- `decidir` pasa a votar:
  1. Se agrupan las lecturas con formato argentino por texto normalizado.
  2. Gana el texto con **más apoyo** —cuántos frames lo leyeron—; desempata el
     mejor score.
  3. Sobre el ganador se aplican las tres condiciones de `patente_local.resolver`
     (formato, confianza, ambigüedad). La "segunda lectura" que resuelve las
     letras ambiguas pasa a ser el apoyo medido y no otra lectura cualquiera.
  4. Un empate real entre dos textos sigue yendo a REVISION. Lo que deja de ir es
     el caso con ganador claro: `AC652CU` en cinco frames contra `AC652CV` en uno.
- `Dominio` gana `causa: Causa`.

```python
class Causa(StrEnum):
    OK             = "OK"              # se leyó y se puede cargar
    SIN_DETECTOR   = "SIN_DETECTOR"    # faltan ROBOFLOW_*
    SIN_TOKEN      = "SIN_TOKEN"       # falta PLATE_RECOGNIZER_TOKEN
                                       # (el chequeo se muda de `veredicto.py` a
                                       #  `leer_dominio`, donde ya vive el del
                                       #  detector: son la misma condición)
    SIN_RECORTE    = "SIN_RECORTE"     # la ventana quedó vacía o no se pudo codificar
    SIN_CUOTA      = "SIN_CUOTA"       # 429 agotado o error de red en todas las lecturas
    SIN_CHAPA      = "SIN_CHAPA"       # el detector no la ubicó en ningún frame
    SIN_LECTURA    = "SIN_LECTURA"     # chapa ubicada, ninguna lectura con formato válido
    LECTURA_FLOJA  = "LECTURA_FLOJA"   # formato válido, score por debajo del piso
    DISCREPANCIA   = "DISCREPANCIA"    # dos textos empatados en apoyo
```

Sólo `SIN_CHAPA` y `SIN_LECTURA` habilitan anular. Se define como un conjunto
explícito, `CAUSAS_QUE_ANULAN`, para que agregar una causa nueva no la habilite
por descuido.

`SIN_CUOTA` gana sobre `SIN_LECTURA`: si alguna de las lecturas se quedó sin
cuota o no llegó a salir, no consta que la chapa no se lea.

### `dominio.py` y `veredicto.py`

- `Decision` gana `ANULAR`. Es el único desenlace que cierra un caso sin vuelta, y
  merece un valor propio en vez de viajar escondido dentro de `REVISION`.
- `Veredicto` gana `motivo_anulacion: str | None` con la clave `"SIN_DOMINIO"`.
- En `_acta_de`, la rama `if not dominio.confiable` deja de mandar todo a
  `REVISION`: manda a `ANULAR` cuando `dominio.causa in CAUSAS_QUE_ANULAN`, y a
  `REVISION` en todo lo demás. El `motivo` en prosa se conserva en los dos casos.
- En `_varias_actas`, la ráfaga se anula **sólo si no salió ninguna acta y todos
  los que cruzaron en rojo fallaron con una causa que anula**. Basta un acta
  emitida, o un fallo por otra causa, para que el caso siga cerrándose con
  `Siguiente`.

### `registro.py`

**El vocabulario ya existe y no se inventa uno nuevo.** `asistente.js:1145` mapea
`anularFotoBtn → "RECHAZADO"`: cuando una persona anula un caso, el registro ya lo
anota así. La anulación del bot es la misma acción, así que:

- Constante `RECHAZADO_BOT = "RECHAZADO_BOT"`, que es lo que produce
  `nombreDelDesenlace("RECHAZADO", {porElBot: true})` sin tocar esa función.
- `metricas`: el mapa `equivalente` gana `"ANULAR": "RECHAZADO"`. Que dos
  decisiones del motor —`NO_INFRACCION` y `ANULAR`— mapeen al mismo desenlace
  humano es correcto: las dos significan que no se emite multa, y el portal no
  distingue quién de las dos fue.
- `RECHAZADO_BOT` se excluye de la comparación igual que `APROBADO_BOT` y
  `SALTEADO_BOT`: es una decisión del bot, no de una persona, y contarla como
  coincidencia mide al motor contra sí mismo.

### `extension/asistente.js`

- `desenlaceDelBot` devuelve `"ANULAR"` cuando `decision === "ANULAR"`. Sigue
  devolviendo `null` para caso ciego o sin veredicto, así que **el modo sombra no
  anula nada** sin tocar una línea más.
- `anularPorRepetida` se generaliza a `anularPorMotivo(clave)`. La tabla de
  motivos queda en un solo lugar:

```js
const MOTIVOS_DE_ANULACION = {
  REPETIDA:    { codigo: "103", raiz: /repetid/i },
  SIN_DOMINIO: { codigo: "233", raiz: /sin\s*dominio|obstru/i },
}
```

  Se busca por código y **se confirma por texto**, igual que hoy: el código es lo
  que viaja al servidor y el texto es idioma, pero si el portal renumera los
  motivos, anular con el código equivocado archiva el caso con una razón falsa y
  eso queda escrito en el expediente. Recién si no hay un `233` que diga lo que
  esperamos se cae a buscar por la raíz del texto.

  Combo real leído del portal el 22/08 — el `233` está entre catorce opciones, y
  varias de las otras corresponden a cosas que el motor ya sabe detectar
  (`236 Vehículos Oficiales` contra `detectar_emergencia`, `235 Dominio
  Extranjero` contra el rechazo por formato no argentino). **Ninguna de esas entra
  en este trabajo**; quedan anotadas acá para no tener que volver a leer el combo.

- Se conserva íntegra la salida segura que ya tiene: si falta el botón, el diálogo
  o la opción, devuelve `false` y el que llama cae en `saltearSolo`, que no cierra
  nada. Anular mal es peor que no anular.

## Errores y bordes

| Situación | Qué pasa |
|---|---|
| 429 agotado en **alguna** lectura | `SIN_CUOTA` → REVISION → `Siguiente`. Nunca anula. |
| Error de red en **alguna** lectura | `SIN_CUOTA` → REVISION. Nunca anula. |
| Falta token o detector | `SIN_TOKEN` / `SIN_DETECTOR` → REVISION. Nunca anula. |
| Tres infractores, uno con patente | Se emite esa acta; los otros dos en `sin_acta` → `Siguiente`. No anula. |
| Tres infractores, ninguno con patente, todos `SIN_CHAPA`/`SIN_LECTURA` | ANULAR con `SIN_DOMINIO`. |
| Caso ciego (modo sombra) | `desenlaceDelBot` devuelve `null`. No se toca nada. |
| El combo no tiene la opción | `anularPorMotivo` devuelve `false` → `saltearSolo`. |

## Testing

- **`Limitador`**: reloj y `sleep` inyectados. Se verifica que N llamadas a
  `esperar()` con crédito 8/seg piden dormir lo que corresponde, y que es correcto
  bajo hilos concurrentes. Sin esperas reales en la suite.
- **`decidir`**: tabla de votaciones — ganador claro con apoyo, empate real,
  apoyo único, ambigua confirmada por apoyo, ambigua contradicha.
- **`Causa`**: un test por rama, **más uno que recorra `Causa` entera y verifique
  que ninguna causa nuestra está en `CAUSAS_QUE_ANULAN`**. Ese test es el que
  impide que una causa agregada mañana empiece a anular sin que nadie lo decida.
- **`_varias_actas`**: un acta emitida y dos sin patente no anula; ninguna acta y
  todos sin chapa sí anula.
- **`asistente.test.js`**: `desenlaceDelBot` con `ANULAR`, con caso ciego, y
  `anularPorMotivo` contra un combo que no tiene la opción.

## Fuera de alcance

- Votar a nivel de **candidatos** (las lecturas alternativas que ya se guardan en
  `Deteccion.candidatos`). La señal está —cuatro lecturas apretadas dentro de una
  décima es un lector diciendo que no puede resolver los caracteres ambiguos— pero
  es un eje distinto del apoyo entre frames y merece su propia medición.
- Mandar variantes del mismo recorte (escalas, realces). Se descartó en el diseño:
  primero hay que ver cuánto compra la votación entre frames sola.
- Cualquier cambio en la detección del semáforo, el TIR o la evidencia.
