# Asistente de triage en el navegador — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Que el operador analice la ráfaga que tiene en pantalla, vea el veredicto y complete el formulario del portal con un clic, quedando registrado qué decidió.

**Architecture:** El servicio local ya expone todo lo necesario y casi no cambia. La extensión de Chrome crece en dos archivos nuevos: uno que sabe del DOM del portal y otro que orquesta el flujo. El análisis arranca solo al terminar de cargar la ráfaga, con el panel plegado; completar el formulario siempre requiere un clic.

**Tech Stack:** Python 3.11 + FastAPI + pytest en el servicio. JavaScript plano (sin bundler) en la extensión, Manifest V3. Los tests de JS corren con `node --test`, que viene con Node 22 y no agrega dependencias.

**Spec:** `docs/superpowers/specs/2026-08-17-asistente-navegador-design.md`

## Global Constraints

- Nada se escribe en el formulario sin un clic explícito del operador.
- El muestreo ciego es 1 de cada 10, determinístico sobre el `evento_id`. En un caso ciego el panel no muestra veredicto ni ofrece completar.
- Todo error termina en que el operador trabaja como hoy, nunca en un formulario a medio completar.
- Si el índice que pide el motor no existe entre las opciones del desplegable, ese campo NO se toca y se avisa.
- Los comentarios y mensajes van en castellano, como el resto del proyecto.
- Correr `uv run pytest -q` antes de cada commit de Python; los 182 tests actuales tienen que seguir pasando.

---

### Task 1: La métrica deja de contar los salteados como desacuerdo

**Files:**
- Modify: `src/triage/registro.py:110-137`
- Test: `tests/test_registro.py`

**Interfaces:**
- Consumes: nada de tareas anteriores.
- Produces: `Registro.metricas()` devuelve un dict con las claves existentes
  (`total`, `ciegos`, `coincidencias`, `falsos_negativos`, `tasa_abstencion`) más
  una nueva: `salteados: int`. La extensión no la usa; la usa quien mire
  `GET /metricas`.

- [ ] **Step 1: Escribir el test que falla**

Agregar al final de `tests/test_registro.py`:

```python
def test_un_caso_salteado_no_cuenta_como_desacuerdo(tmp_path):
    """Saltear no es decidir, y contarlo como decision hunde la tasa de aciertos.

    `metricas` compara la decision del motor contra la humana. Si un salteo
    entrara en esa cuenta, el motor diria INFRACCION, el humano no diria APROBADO,
    y la metrica lo leeria como error del motor. Con suficientes salteos la
    decision de automatizar se tomaria sobre un numero falso.
    """
    r = Registro(tmp_path / "registro.db")
    f1 = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    r.registrar_decision(f1, "APROBADO")
    f2 = r.registrar_veredicto("evt-2", veredicto_ok(), ciego=True)
    r.registrar_decision(f2, "SALTEADO")

    m = r.metricas()
    assert m["ciegos"] == 1, "el salteado no entra en la comparacion"
    assert m["coincidencias"] == 1
    assert m["salteados"] == 1, "pero se cuenta aparte: el caso no era obvio"
```

- [ ] **Step 2: Correr el test y verificar que falla**

Run: `uv run pytest tests/test_registro.py::test_un_caso_salteado_no_cuenta_como_desacuerdo -q`
Expected: FAIL con `assert 2 == 1` en `ciegos` (hoy el salteado entra en la cuenta).

- [ ] **Step 3: Implementar**

En `src/triage/registro.py`, arriba del todo junto a `VERSION_CODIGO`:

```python
# Desenlaces posibles de un caso. `SALTEADO` no es una decision: es la ausencia
# de una, y por eso queda fuera de la comparacion contra el motor.
DECIDIDOS = ("APROBADO", "RECHAZADO")
SALTEADO = "SALTEADO"
```

Reemplazar el cuerpo de `metricas` por:

```python
    def metricas(self) -> dict:
        """Las dos preguntas del spec: falsos negativos y tasa de abstención.

        Los salteados quedan afuera de la comparación. El humano no decidió, así
        que no hay contra qué comparar; meterlos contaría cada salteo como un
        error del motor. Se cuentan aparte porque dicen algo distinto y también
        útil: que el caso no era obvio tampoco para la persona.
        """
        equivalente = {"INFRACCION": "APROBADO", "NO_INFRACCION": "RECHAZADO"}
        with self._conexion() as con:
            filas = con.execute(
                "SELECT decision, decision_humana FROM eventos "
                "WHERE ciego = 1 AND decision_humana IS NOT NULL "
                "AND decision_humana != ?",
                (SALTEADO,),
            ).fetchall()
            total = con.execute("SELECT COUNT(*) AS n FROM eventos").fetchone()["n"]
            abstenciones = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision = 'REVISION'"
            ).fetchone()["n"]
            salteados = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision_humana = ?",
                (SALTEADO,),
            ).fetchone()["n"]

        coincidencias = sum(
            1 for f in filas if equivalente.get(f["decision"]) == f["decision_humana"]
        )
        falsos_negativos = sum(
            1
            for f in filas
            if f["decision"] == "NO_INFRACCION" and f["decision_humana"] == "APROBADO"
        )
        return {
            "total": total,
            "ciegos": len(filas),
            "coincidencias": coincidencias,
            "falsos_negativos": falsos_negativos,
            "salteados": salteados,
            "tasa_abstencion": abstenciones / total if total else 0.0,
        }
```

- [ ] **Step 4: Correr los tests**

Run: `uv run pytest -q`
Expected: PASS, 183 tests.

- [ ] **Step 5: Commit**

```bash
git add src/triage/registro.py tests/test_registro.py
git commit -m "fix: saltear un caso no es decidirlo, y contaba como desacuerdo"
```

---

### Task 2: El veredicto conserva el formulario en las revisiones que lo tienen

**Files:**
- Modify: `src/triage/veredicto.py`
- Test: `tests/test_veredicto.py`

**Interfaces:**
- Consumes: nada de tareas anteriores.
- Produces: función `con_formulario(veredicto: Veredicto, evidencia: Evidencia,
  camara: str | None, dominio: str | None = None) -> Veredicto`, que devuelve una
  copia del veredicto con `formulario` cargado. La usa `analizar_rafaga` en las
  tres salidas por revisión que hoy tiran la evidencia calculada.

- [ ] **Step 1: Escribir el test que falla**

Agregar al final de `tests/test_veredicto.py`:

```python
def test_una_revision_conserva_los_frames_que_el_motor_ya_calculo():
    """Una revision no significa que el motor no sepa nada.

    Cuando sale por vehiculo de emergencia o por patente no reconocida, el cruce
    ya se encontro y los cuatro frames ya se eligieron. Tirarlos obligaria al
    operador a tipear a mano algo que estaba calculado.
    """
    from triage.dominio import CalidadFoto1, Decision, Evidencia
    from triage.veredicto import Veredicto, con_formulario

    ev = Evidencia(foto1=4, foto2=9, video_desde=3, video_hasta=11,
                   calidad_foto1=CalidadFoto1.COMPLETO)
    revision = Veredicto(decision=Decision.REVISION, motivo="posible ambulancia")

    salida = con_formulario(revision, ev, camara="A")

    assert salida.decision is Decision.REVISION, "no cambia el veredicto"
    assert salida.motivo == "posible ambulancia"
    assert salida.formulario.foto1 == 4
    assert salida.formulario.foto2 == 9
    assert salida.formulario.fotoVideoDesde == 3
    assert salida.formulario.fotoVideoHasta == 11
    assert salida.formulario.camara == "A"
    assert salida.formulario.dominio is None, "sin patente leida no se inventa una"
```

- [ ] **Step 2: Correr el test y verificar que falla**

Run: `uv run pytest tests/test_veredicto.py::test_una_revision_conserva_los_frames_que_el_motor_ya_calculo -q`
Expected: FAIL con `ImportError: cannot import name 'con_formulario'`.

- [ ] **Step 3: Implementar la función**

En `src/triage/veredicto.py`, después de `_revision`:

```python
def con_formulario(
    veredicto: Veredicto,
    evidencia,
    camara: str | None,
    dominio: str | None = None,
) -> Veredicto:
    """Adjunta al veredicto los campos del formulario del portal.

    Se usa también en las salidas por REVISIÓN. Una revisión no significa que el
    motor no sepa nada: significa que no se anima a resolverla solo. Cuando sale
    por vehículo de emergencia, por patente no reconocida o por falta de token, el
    cruce ya se encontró y los cuatro frames ya se eligieron; descartarlos obliga
    al operador a tipear a mano algo que estaba calculado.
    """
    return veredicto.model_copy(
        update={
            "formulario": Formulario(
                dominio=dominio,
                camara=camara,
                foto1=evidencia.foto1,
                foto2=evidencia.foto2,
                fotoVideoDesde=evidencia.video_desde,
                fotoVideoHasta=evidencia.video_hasta,
            )
        }
    )
```

- [ ] **Step 4: Correr el test y verificar que pasa**

Run: `uv run pytest tests/test_veredicto.py -q`
Expected: PASS.

- [ ] **Step 5: Usarla en las tres salidas por revisión**

En `analizar_rafaga`, mover `ev = resultado.evidencia` para que quede ANTES del
chequeo del TIR, y reemplazar las tres salidas.

La salida por TIR indeterminado pasa de:

```python
    if cruce.c_inicio not in tir_por_indice:
        return _revision(
            f"no se pudo determinar el TIR del frame donde el vehículo cruzó la "
            f"línea (frame {cruce.c_inicio})"
        )
    ev = resultado.evidencia
```

a:

```python
    ev = resultado.evidencia
    camara = frames_url[0].camara
    if cruce.c_inicio not in tir_por_indice:
        return con_formulario(
            _revision(
                f"no se pudo determinar el TIR del frame donde el vehículo cruzó "
                f"la línea (frame {cruce.c_inicio})"
            ),
            ev, camara,
        )
```

La salida por emergencia pasa de `return _revision(motivo_emergencia(marca))` a:

```python
        return con_formulario(_revision(motivo_emergencia(marca)), ev, camara)
```

La salida por falta de token pasa de `return _revision("falta el token...")` a:

```python
        return con_formulario(
            _revision(
                "falta el token de PlateRecognizer (variable "
                "PLATE_RECOGNIZER_TOKEN): el overlay se leyó bien, pero no se "
                "puede reconocer la patente"
            ),
            ev, camara,
        )
```

En el `return` final, reemplazar `camara=frames_url[0].camara` por `camara=camara`.

- [ ] **Step 6: Correr todos los tests**

Run: `uv run pytest -q`
Expected: PASS, 184 tests.

- [ ] **Step 7: Commit**

```bash
git add src/triage/veredicto.py tests/test_veredicto.py
git commit -m "feat: las revisiones conservan los frames que el motor ya calculo"
```

---

### Task 3: `portal.js` — traducir índices de frame a opciones del desplegable

**Files:**
- Create: `extension/portal.js`
- Create: `extension/portal.test.js`
- Modify: `extension/manifest.json`

**Interfaces:**
- Consumes: nada de tareas anteriores.
- Produces, en el ámbito global de los content scripts:
  - `indiceDeOpcion(valor: string) -> number` — extrae el número de frame del
    value de una opción, o `-1` si no lo encuentra.
  - `completarFormulario(formulario: {dominio, camara, foto1, foto2, fotoVideoDesde, fotoVideoHasta}) -> Promise<{escritos: string[], faltantes: string[]}>`

- [ ] **Step 1: Escribir los tests que fallan**

Crear `extension/portal.test.js`:

```javascript
/**
 * Los valores de las opciones del portal NO son indices: son rutas de archivo.
 * Asignar `select.value = 5` no hace nada. Traducir mal esto pone el frame
 * equivocado en un acta, sin ninguna señal de que algo salio mal, asi que es la
 * pieza que mas merece un test.
 *
 * Corre con `node --test extension/portal.test.js`, sin instalar nada.
 */
const { test } = require("node:test")
const assert = require("node:assert")
const { indiceDeOpcion } = require("./portal.js")

test("saca el indice de frame del nombre del archivo", () => {
  assert.strictEqual(
    indiceDeOpcion("FOTOS/florencio_varela/3/191/W15_025B.jpg"), 25)
  assert.strictEqual(indiceDeOpcion("algo/W15_00A.jpg"), 0)
})

test("tolera el token de acceso pegado al nombre", () => {
  assert.strictEqual(indiceDeOpcion("x/W15_007A.jpg?sig=abc&se=2026"), 7)
})

test("devuelve -1 cuando el valor no es una ruta de frame", () => {
  assert.strictEqual(indiceDeOpcion(""), -1)
  assert.strictEqual(indiceDeOpcion("Seleccione..."), -1)
})
```

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `node --test extension/portal.test.js`
Expected: FAIL con `Cannot find module './portal.js'`.

- [ ] **Step 3: Escribir `portal.js`**

Crear `extension/portal.js`:

```javascript
/**
 * Todo lo que la extensión sabe del DOM del portal SITVE.
 *
 * Está separado del resto porque es lo que se rompe cuando el portal cambia, y
 * porque es donde un error no se ve: completar el campo equivocado produce un
 * acta con el frame equivocado sin ninguna señal.
 *
 * Tres mecánicas del portal que no son obvias y están medidas contra el DOM real:
 *
 * 1. El `value` de las opciones no es el índice del frame, es la ruta del
 *    archivo. Asignar `select.value = 5` no hace nada.
 * 2. Cambiar la cámara dispara una carga asíncrona que REPUEBLA los desplegables
 *    de frames. Si se escriben los frames antes, se pierden.
 * 3. El portal escucha eventos, así que asignar `.value` sin dispararlos deja el
 *    formulario visualmente cargado y funcionalmente vacío.
 */

const CAMPOS = {
  dominio: "#dominio",
  camara: "#camara",
  foto1: "#foto1",
  foto2: "#foto2",
  fotoVideoDesde: "#fotoVideoDesde",
  fotoVideoHasta: "#fotoVideoHasta"
}

/** `.../W15_025B.jpg?sig=...` -> 25. Devuelve -1 si no es una ruta de frame. */
function indiceDeOpcion(valor) {
  const m = String(valor || "").match(/_(\d+)([A-Z])?\.jpg(\?|$)/i)
  return m ? parseInt(m[1], 10) : -1
}

/** Asigna y avisa. Sin los eventos el portal no se entera del cambio. */
function asignar(elemento, valor) {
  elemento.value = valor
  for (const tipo of ["input", "change", "blur"]) {
    elemento.dispatchEvent(new Event(tipo, { bubbles: true }))
  }
  elemento.style.backgroundColor = "#e6fffa"
  setTimeout(() => (elemento.style.backgroundColor = ""), 1200)
}

/** Espera a que el portal repueble los desplegables después de fijar la cámara. */
function esperarOpciones(intentos = 10) {
  return new Promise((listo) => {
    const mirar = (quedan) => {
      const sel = document.querySelector(CAMPOS.foto2)
      if ((sel && sel.options.length > 1) || quedan <= 0) return listo(!!sel)
      setTimeout(() => mirar(quedan - 1), 500)
    }
    mirar(intentos)
  })
}

/**
 * Completa los seis campos. Devuelve qué se escribió y qué no.
 *
 * Un campo cuyo índice no aparece entre las opciones se deja intacto: elegir la
 * opción más parecida sería poner un frame que nadie eligió.
 */
async function completarFormulario(formulario) {
  const escritos = []
  const faltantes = []

  const camara = document.querySelector(CAMPOS.camara)
  if (camara && formulario.camara) {
    asignar(camara, formulario.camara)
    await esperarOpciones()
  }

  const dominio = document.querySelector(CAMPOS.dominio)
  if (dominio && formulario.dominio) {
    asignar(dominio, String(formulario.dominio).toUpperCase())
    escritos.push("dominio")
  }

  for (const campo of ["foto1", "foto2", "fotoVideoDesde", "fotoVideoHasta"]) {
    const indice = formulario[campo]
    const select = document.querySelector(CAMPOS[campo])
    if (indice === null || indice === undefined || !select) {
      faltantes.push(campo)
      continue
    }
    const opcion = [...select.options].find(
      (o) => indiceDeOpcion(o.value) === indice
    )
    if (!opcion) {
      faltantes.push(`${campo} (frame ${indice})`)
      continue
    }
    asignar(select, opcion.value)
    escritos.push(`${campo}=${indice}`)
  }
  return { escritos, faltantes }
}

// Para poder testear las funciones puras con `node --test`. En el navegador esta
// rama no existe y el archivo se comporta como un content script normal.
if (typeof module !== "undefined" && module.exports) {
  module.exports = { indiceDeOpcion }
}
```

- [ ] **Step 4: Correr los tests y verificar que pasan**

Run: `node --test extension/portal.test.js`
Expected: PASS, 3 tests.

- [ ] **Step 5: Declarar el archivo en el manifest**

En `extension/manifest.json`, cambiar `"js": ["contenido.js"]` por:

```json
      "js": ["portal.js", "contenido.js"],
```

El orden importa: los content scripts comparten ámbito global y `contenido.js`
va a usar lo que define `portal.js`.

- [ ] **Step 6: Commit**

```bash
git add extension/portal.js extension/portal.test.js extension/manifest.json
git commit -m "feat: la extension sabe traducir indices de frame a opciones del portal"
```

---

### Task 4: El asistente analiza solo y muestra el veredicto

**Files:**
- Create: `extension/asistente.js`
- Modify: `extension/manifest.json`
- Modify: `extension/estilos.css`

**Interfaces:**
- Consumes de Task 3: `completarFormulario`.
- Consumes de `contenido.js` (ya existe): `miniaturas()`, `idEvento(urls)`,
  `SERVICIO`.
- Produces: nada que otras tareas consuman.

- [ ] **Step 1: Escribir `asistente.js`**

Crear `extension/asistente.js`:

```javascript
/**
 * Escalón 2: pide el veredicto al servicio local y lo ofrece para completar.
 *
 * El ANÁLISIS arranca solo apenas la ráfaga terminó de cargar, porque tarda 20-30
 * segundos y así esa espera transcurre mientras el operador mira las fotos. El
 * panel queda PLEGADO: analizar no muestra nada, y ver el veredicto antes de
 * mirar las fotos anclaría el criterio.
 *
 * COMPLETAR el formulario siempre necesita un clic. En algo que termina en una
 * multa, el criterio del operador es la última garantía.
 */

let estado = null

/** La ráfaga terminó de cargar cuando la cantidad de miniaturas deja de crecer. */
function cuandoCargue(alListo) {
  let anterior = -1
  let quietas = 0
  const mirar = () => {
    const n = miniaturas().length
    quietas = n === anterior && n > 0 ? quietas + 1 : 0
    anterior = n
    if (quietas >= 2) return alListo()
    setTimeout(mirar, 700)
  }
  mirar()
}

async function analizar() {
  const urls = miniaturas().map((m) => m.url)
  if (!urls.length) return
  estado = { cargando: true }
  pintar()
  try {
    const r = await fetch(`${SERVICIO}/analizar`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ evento_id: idEvento(urls), urls })
    })
    if (!r.ok) throw new Error(`el servicio respondió ${r.status}`)
    estado = await r.json()
  } catch (e) {
    estado = { error: e.message }
  }
  pintar()
}

function cuerpo() {
  if (!estado) return ""
  if (estado.cargando) return `<div class="triage-aviso">Analizando…</div>`
  if (estado.error) {
    return `<div class="triage-aviso triage-error">
      No pude hablar con el servicio local (${estado.error}).<br>
      Levantalo con <code>uv run python -m triage</code>.
    </div>`
  }
  if (estado.ciego) {
    return `<div class="triage-aviso">
      <b>Caso ciego.</b> Trabajalo a mano: es 1 de cada 10 y es lo único que
      permite medir si el motor acierta sin que su opinión te condicione.
    </div>`
  }

  const v = estado.veredicto
  const f = v.formulario || {}
  const hayFrames = f.foto1 !== null && f.foto1 !== undefined
  const patente = v.patente
    ? `${v.patente} (${(v.patente_score * 100).toFixed(0)}%)`
    : "sin leer"
  const frames = hayFrames
    ? `<div class="triage-fila"><span>foto1</span><span>${f.foto1}</span></div>
       <div class="triage-fila"><span>foto2</span><span>${f.foto2}</span></div>
       <div class="triage-fila"><span>video</span>
         <span>${f.fotoVideoDesde}..${f.fotoVideoHasta}</span></div>
       <div class="triage-fila"><span>dominio</span><span>${patente}</span></div>
       <button id="triage-completar">Completar formulario</button>`
    : `<div class="triage-aviso">No hay frames que completar.</div>`

  const clase = v.decision === "INFRACCION" ? "triage-rojo" : "triage-amarillo"
  return `<div class="triage-fila ${clase}"><b>${v.decision}</b></div>
    <div class="triage-aviso">${v.motivo}</div>
    ${v.tir !== null && v.tir !== undefined
      ? `<div class="triage-fila"><span>TIR del cruce</span>
           <span>${v.tir.toFixed(1)}s</span></div>`
      : ""}
    ${frames}
    <div class="triage-aviso" id="triage-resultado"></div>`
}

function pintar() {
  let caja = document.getElementById("triage-asistente")
  if (!caja) {
    caja = document.createElement("div")
    caja.id = "triage-asistente"
    document.body.appendChild(caja)
  }
  const abierto = caja.classList.contains("triage-abierto")
  const listo = estado && !estado.cargando
  caja.innerHTML = `
    <div class="triage-cabecera" id="triage-titulo">
      Veredicto ${listo ? "listo" : "…"} ${abierto ? "▾" : "▸"}
    </div>
    ${abierto ? cuerpo() : ""}`

  caja.querySelector("#triage-titulo").addEventListener("click", () => {
    caja.classList.toggle("triage-abierto")
    pintar()
  })

  const completar = caja.querySelector("#triage-completar")
  if (completar) {
    completar.addEventListener("click", async () => {
      const { escritos, faltantes } = await completarFormulario(
        estado.veredicto.formulario
      )
      const salida = caja.querySelector("#triage-resultado")
      salida.textContent = faltantes.length
        ? `Completé ${escritos.join(", ")}. NO pude: ${faltantes.join(", ")}.`
        : `Completé ${escritos.join(", ")}.`
    })
  }
}

cuandoCargue(analizar)
```

- [ ] **Step 2: Agregar los estilos**

Al final de `extension/estilos.css`:

```css
/* Panel del escalón 2. Arranca plegado: analizar no muestra nada. */
#triage-asistente {
  position: fixed;
  right: 12px;
  bottom: 96px;
  z-index: 2147483646;
  width: 280px;
  background: #111827;
  color: #e5e7eb;
  border-radius: 6px;
  font: 13px/1.5 system-ui, sans-serif;
  overflow: hidden;
}
#triage-asistente .triage-cabecera { cursor: pointer; }
#triage-asistente button {
  width: 100%;
  margin: 8px 0 0;
  padding: 7px;
  border: 0;
  border-radius: 5px;
  background: #0e7490;
  color: #fff;
  font: 600 13px system-ui;
  cursor: pointer;
}
```

- [ ] **Step 3: Declarar el archivo en el manifest**

En `extension/manifest.json`:

```json
      "js": ["portal.js", "contenido.js", "asistente.js"],
```

`asistente.js` va último porque usa `miniaturas`, `idEvento` y `SERVICIO` de
`contenido.js`, y `completarFormulario` de `portal.js`.

- [ ] **Step 4: Verificar a mano sobre un caso real**

1. Levantar el servicio: `uv run python -m triage`.
2. Recargar la extensión en `chrome://extensions`.
3. Abrir un caso en el portal y esperar a que carguen las miniaturas.
4. Comprobar: aparece el panel plegado; **no** muestra el veredicto sin abrirlo.
5. Abrirlo pasados ~30 s: muestra decisión, motivo, TIR, los cuatro frames y la
   patente.
6. Apretar **Completar formulario** y verificar en el portal que `#dominio`,
   `#camara`, `#foto1`, `#foto2`, `#fotoVideoDesde` y `#fotoVideoHasta` quedaron
   con los valores que muestra el panel.
7. **Comprobación crítica**: que el número de frame que muestra el panel sea el
   mismo que el sufijo `_NN` del archivo elegido en `#foto1`. Si no coinciden,
   parar acá: el motor y el portal numeran distinto y hay que resolver eso antes
   de seguir.

- [ ] **Step 5: Commit**

```bash
git add extension/asistente.js extension/estilos.css extension/manifest.json
git commit -m "feat: el asistente analiza solo y completa el formulario a pedido"
```

---

### Task 5: Registrar qué decidió el operador

**Files:**
- Modify: `extension/asistente.js`

**Interfaces:**
- Consumes de Task 4: la variable `estado`, que tiene `fila_id`.
- Produces: nada que otras tareas consuman.

- [ ] **Step 1: Agregar la captura de desenlace**

Al final de `extension/asistente.js`:

```javascript
/**
 * Qué hizo el operador. Es lo que alimenta la métrica: sin esto, el muestreo
 * ciego no mide nada.
 *
 * Son TRES desenlaces, no dos. `Siguiente` no rechaza: saltea, y saltear no es
 * decidir. Guardarlo como si lo fuera contaría cada salteo como un desacuerdo del
 * motor y hundiría la tasa de aciertos sobre un número falso.
 */
const DESENLACES = {
  aprobarBtn: "APROBADO",
  aprobar_next_Btn: "APROBADO",
  anularFotoBtn: "RECHAZADO",
  siguienteBtn: "SALTEADO"
}

document.addEventListener(
  "click",
  (ev) => {
    const boton = ev.target.closest("input[id], button[id]")
    const desenlace = boton && DESENLACES[boton.id]
    // Sin `fila_id` no hay caso registrado contra el cual anotar la decisión: es
    // lo que pasa si el servicio estaba caído cuando se abrió el caso.
    if (!desenlace || !estado || !estado.fila_id) return
    // `keepalive` porque estos botones navegan: sin él, el pedido se cancela al
    // irse la página y la decisión se pierde justo en el momento en que ocurre.
    fetch(`${SERVICIO}/decision`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({
        fila_id: estado.fila_id,
        decision_humana: desenlace
      }),
      keepalive: true
    }).catch(() => {})
    estado = null
  },
  true
)
```

- [ ] **Step 2: Verificar a mano que se registra**

1. Con el servicio levantado, abrir un caso y esperar el análisis.
2. Apretar **Siguiente** en el portal.
3. Correr en una terminal:

```bash
uv run python -c "import sqlite3; c=sqlite3.connect('datos/registro.db'); print(c.execute('SELECT evento_id, decision, decision_humana FROM eventos ORDER BY id DESC LIMIT 3').fetchall())"
```

Expected: la fila más reciente tiene `decision_humana = 'SALTEADO'`.

4. Repetir con **Aprobar** y verificar `APROBADO`, y con **Anular Foto** y
   verificar `RECHAZADO`.

- [ ] **Step 3: Verificar que la métrica los separa**

Run: `curl http://127.0.0.1:8000/metricas`
Expected: el salteo aparece en `salteados` y NO en `ciegos`.

- [ ] **Step 4: Commit**

```bash
git add extension/asistente.js
git commit -m "feat: la extension registra si aprobaste, anulaste o salteaste"
```

---

### Task 6: Actualizar el README de la extensión

**Files:**
- Modify: `extension/README.md`

**Interfaces:**
- Consumes: todo lo anterior.
- Produces: nada.

- [ ] **Step 1: Reescribir las secciones que quedaron viejas**

El README describe hoy sólo el escalón 1 y dice "No decide ni completa nada" y
"Sólo lee el overlay". Reemplazar la introducción por:

```markdown
# Extensión: asistente de triage

Analiza la ráfaga que tenés en pantalla y te dice si hubo infracción, con qué TIR
cruzó el vehículo, qué cuatro frames sirven de evidencia y qué patente leyó. Con
un botón completa el formulario del portal.

**Vos seguís decidiendo.** Nada se escribe sin tu clic, y el veredicto no se
muestra hasta que abrís el panel.

## Casos ciegos

Uno de cada diez casos sale **ciego**: el motor lo analiza y lo registra, pero no
te muestra nada y lo trabajás a mano. Es a propósito. Es la única medición de si
el motor acierta que no está contaminada por haberte mostrado antes su opinión, y
es lo que va a decidir si algún día se le puede confiar el balde de descarte.
```

Y reemplazar la sección "Límites conocidos" por:

```markdown
## Límites conocidos

- El análisis tarda 20-30 segundos. Arranca solo apenas la ráfaga termina de
  cargar, para que esa espera transcurra mientras mirás las fotos.
- Si un frame que el motor eligió no aparece entre las opciones del desplegable,
  ese campo queda sin tocar y el panel te lo dice. No elige uno parecido.
- La patente se carga sólo si supera el piso de confianza; si viene por debajo del
  objetivo, se muestra igual pero marcada.
```

- [ ] **Step 2: Commit**

```bash
git add extension/README.md
git commit -m "docs: el README de la extension describe el asistente, no solo el lector"
```

---

## Verificación final

Después de la última tarea:

- [ ] `uv run pytest -q` — 184 tests en verde.
- [ ] `node --test extension/portal.test.js` — 3 tests en verde.
- [ ] Sobre un caso real: el panel arranca plegado, el veredicto aparece al
      abrirlo, completar carga los seis campos, y el desenlace queda registrado
      en `datos/registro.db`.
- [ ] Sobre un caso ciego: el panel dice que es ciego y no ofrece completar.
