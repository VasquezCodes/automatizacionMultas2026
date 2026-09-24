/**
 * Escalón 2: pide el veredicto al servicio local y lo ofrece para completar.
 *
 * El ANÁLISIS arranca solo apenas la ráfaga terminó de cargar, porque tarda 20-30
 * segundos y así esa espera transcurre mientras el operador mira las fotos. El
 * panel queda PLEGADO: analizar no muestra nada, y ver el veredicto antes de
 * mirar las fotos anclaría el criterio.
 *
 * COMPLETAR el formulario siempre necesita un clic. En algo que termina en una
 * multa, el criterio del operador es la última garantía. Y si ese clic tirara un
 * error, la regla no negociable del proyecto es que el operador siga pudiendo
 * trabajar como si la extensión no existiera: por eso está en try/catch más
 * abajo, no sólo el análisis.
 */

let estado = null

/**
 * Desenlace que ocurrió antes de que el análisis devolviera su `fila_id`.
 *
 * El análisis tarda 20-30 segundos y la fila del registro recién se crea cuando
 * `/analizar` responde: hasta entonces no hay contra qué anotar la decisión, y
 * por eso hace falta guardarla en algún lado. Los casos que el operador resuelve
 * en ese rato no son una muestra al azar: son los obvios y los CIEGOS, donde no
 * tiene ningún motivo para esperar un panel que no le va a mostrar nada.
 * Descartarlos se comía justo la parte fácil de la muestra ciega, que es la
 * única medición no contaminada del acierto del motor.
 */
let desenlacePendiente = null

/**
 * Si hay un llenado del formulario corriendo ahora mismo.
 *
 * Vive en el módulo y no en el DOM porque `pintar()` reescribe el panel entero:
 * plegarlo y desplegarlo mientras se espera la recarga de los desplegables
 * —hasta 5 s, y es lo que uno hace justo mientras espera— volvía a emitir el
 * botón sin `disabled` y habilitaba una segunda corrida encima de la primera.
 * Eso es la carrera de dos llenados pisándose, con el panel reportando éxito y
 * los selects vacíos.
 */
let completando = false

/**
 * Si todavía puede llegar un `fila_id` para el caso que está en pantalla.
 *
 * Arranca en `true` porque el operador puede decidir antes de que el análisis
 * siquiera empiece. Pasa a `false` cuando el análisis termina, con veredicto o
 * con error: a partir de ahí un desenlace sin `fila_id` no corresponde a ninguna
 * fila, y recordarlo lo anotaría contra el caso siguiente.
 */
let esperandoFilaId = true

/**
 * Qué caso es el vigente. Sube con cada ráfaga nueva.
 *
 * El análisis tarda 20-30 s y el operador puede apretar `Siguiente` en el medio.
 * Sin esto, la respuesta del caso viejo llegaba después y se pintaba sobre el
 * nuevo: un veredicto que parece de la ráfaga que estás mirando y es de otra.
 * Cada tarea se queda con el número que le tocó y se descarta si ya no es el
 * vigente.
 */
let generacion = 0

/**
 * Si la mesa de revisión se abre cuando el acta queda lista. Apagada, todo
 * funciona como antes de la mesa: el acta queda preparada en el portal, el panel
 * dice "Acta lista" y el aviso suena. Se cambia acá y se recarga la extensión,
 * igual que `APRUEBA_SOLO`.
 */
const MESA_ENCENDIDA = true

/** Lo que dijo `/camara` del caso en pantalla: su clave, su línea, su semáforo. */
let camaraDelCaso = null

/**
 * Si hay una aprobación de la mesa en curso. Es la guarda contra el doble clic:
 * dos clics son dos actas. También le dice al escuchador que no cargue él la
 * acta siguiente, porque de eso se ocupa `aprobarDesdeLaMesa` después de cerrar
 * el aviso del portal.
 */
let aprobandoDesdeLaMesa = false

// El análisis normal tarda 20-30s. 120s cubre ese margen de sobra sin dejar la
// promesa colgada para siempre si el servicio acepta la conexión y se cuelga:
// sin esto "Analizando…" queda fijo en pantalla sin ningún aviso.
const TIMEOUT_ANALIZAR_MS = 120000

// El motor apunta a 0.90 de confianza en la patente (`SCORE_OBJETIVO` en
// `patente_local.py`). Por debajo de eso la lectura se carga igual, pero
// conviene que alguien la mire antes de confiar en ella.
const UMBRAL_CONFIANZA_PATENTE = 0.9

/** Escapa texto antes de interpolarlo en innerHTML. Nada del servicio entra sin pasar por acá. */
function escaparHtml(valor) {
  return String(valor).replace(/[&<>"']/g, (c) => ({
    "&": "&amp;",
    "<": "&lt;",
    ">": "&gt;",
    '"': "&quot;",
    "'": "&#39;"
  })[c])
}

// Vueltas seguidas con la misma ráfaga antes de darla por cargada.
const VUELTAS_QUIETAS = 2
const MS_ENTRE_VUELTAS = 300

/**
 * Vuelta a vuelta, qué corresponde hacer con lo que hay en pantalla.
 *
 * Son DOS señales y no una, porque las dos cosas que hay que hacer no necesitan
 * lo mismo:
 *
 * - `nuevo`: apareció una ráfaga distinta. Alcanza con UNA miniatura, porque la
 *   cámara sale de la ruta de la URL y es la misma en todos los frames. Con esto
 *   se pregunta si hay que calibrar, en el acto.
 * - `listo`: la ráfaga dejó de crecer. Recién acá se puede analizar, que sí
 *   necesita todos los frames.
 *
 * Tenerlas juntas obligaba a esperar la carga entera de la ráfaga para recién ahí
 * preguntar por la calibración: eso era "tarda un montón en preguntar".
 *
 * Se vigila para siempre y no una sola vez, porque el portal cambia de caso sin
 * recargar la página. La estabilidad se mide sobre la IDENTIDAD de la ráfaga y no
 * sobre cuántas miniaturas hay: dos casos seguidos suelen tener la misma
 * cantidad, y contándolas el contador nunca se reiniciaba.
 */
function vigia() {
  let anterior = null
  let quietas = 0
  let preguntado = null
  let analizado = null
  return function mirar(id) {
    quietas = id !== null && id === anterior ? quietas + 1 : 0
    anterior = id
    const nuevo = id !== null && id !== preguntado
    if (nuevo) preguntado = id
    const listo = quietas >= VUELTAS_QUIETAS && id !== null && id !== analizado
    if (listo) analizado = id
    return { nuevo, listo }
  }
}

/** Vigila la página y avisa cuando aparece un caso y cuando termina de cargar. */
function vigilar({ alAparecer, alCargar }) {
  const mirar = vigia()
  const vuelta = () => {
    const { nuevo, listo } = mirar(idEvento(miniaturas().map((m) => m.url)))
    if (nuevo) alAparecer()
    if (listo) alCargar()
    setTimeout(vuelta, MS_ENTRE_VUELTAS)
  }
  vuelta()
}

/** Pregunta al servicio si la cámara de esta ráfaga ya tiene línea de detención. */
async function consultarCamara(url) {
  try {
    const r = await fetch(`${SERVICIO}/camara?url=${encodeURIComponent(url)}`)
    return r.ok ? await r.json() : null
  } catch (e) {
    return null
  }
}

/**
 * Si el caso está esperando que alguien calibre la cámara.
 *
 * Analizar sin línea de detención devuelve REVISION diciendo justamente eso, así
 * que sería gastar el análisis entero para repetir lo que el panel ya muestra.
 */
let esperandoCalibracion = false

/** La consulta de cámara en vuelo. El análisis la espera antes de arrancar. */
let chequeoCamara = Promise.resolve()

/** Caso nuevo en pantalla: se limpia lo anterior y se pregunta por la cámara. */
function alAparecer() {
  const mio = ++generacion
  // Nada del caso anterior sobrevive. El veredicto viejo en pantalla sería el de
  // otra ráfaga, un desenlace pendiente se anotaría contra la fila equivocada, y
  // el panel tiene que volver a estar plegado — el operador no miró estas fotos.
  estado = null
  desenlacePendiente = null
  esperandoFilaId = true
  completando = false
  esperandoCalibracion = false
  camaraDelCaso = null
  // La mesa es del caso anterior: mostrarla sobre estas fotos sería mostrar un
  // acta sobre otra ráfaga.
  if (typeof cerrarMesa === "function") cerrarMesa()
  const caja = document.getElementById("triage-asistente")
  if (caja) caja.classList.remove("triage-abierto")
  pintar()

  chequeoCamara = (async () => {
    const urls = miniaturas().map((m) => m.url)
    if (!urls.length) return
    const respuesta = await consultarCamara(urls[0])
    if (mio !== generacion) return
    camaraDelCaso = respuesta
    const decision = arranque(respuesta)
    if (decision.accion !== "calibrar") return
    esperandoCalibracion = true
    // El panel se abre solo: acá no hay veredicto que pueda anclar el criterio,
    // hay una tarea que el operador tiene que hacer para que el análisis exista.
    estado = { sinCalibrar: true, clave: decision.clave, url: urls[0] }
    abrirPanel()
  })()
  return chequeoCamara
}

/** La ráfaga terminó de cargar: se analiza, salvo que falte calibrar. */
async function alCargar() {
  // Se espera la consulta de cámara aunque haya salido hace un instante: sin eso
  // una ráfaga que carga rápido arranca el análisis antes de saber si la cámara
  // está calibrada, y vuelve con "cámara sin calibrar" quince segundos después.
  await chequeoCamara
  if (esperandoCalibracion) return
  await analizar(generacion)
}

async function analizar(mio = generacion) {
  const urls = miniaturas().map((m) => m.url)
  if (!urls.length) {
    // Sin ráfaga no hay análisis, así que tampoco va a llegar ningún `fila_id`.
    esperandoFilaId = false
    return
  }
  estado = { cargando: true }
  pintar()

  const control = new AbortController()
  const venceTimeout = setTimeout(() => control.abort(), TIMEOUT_ANALIZAR_MS)
  try {
    const r = await fetch(`${SERVICIO}/analizar`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ evento_id: idEvento(urls), urls }),
      signal: control.signal
    })
    if (!r.ok) throw new Error(`el servicio respondió ${r.status}`)
    const datos = await r.json()
    // Llegó tarde: mientras se analizaba, el operador pasó a otro caso. Pintar
    // esto ahora sería mostrar el veredicto de una ráfaga sobre las fotos de otra.
    if (mio !== generacion) return
    estado = datos
  } catch (e) {
    // Mismo aviso que "no pude hablar con el servicio": lo que cambia es la
    // causa, no lo que tiene que hacer el operador (seguir a mano).
    const mensaje =
      e.name === "AbortError" ? "no respondió a tiempo (120s)" : e.message
    // El error también es del caso viejo: mostrarlo sobre el nuevo mandaría a
    // trabajar a mano una ráfaga que quizá se está analizando bien ahora mismo.
    if (mio !== generacion) return
    estado = { error: mensaje }
    // Nunca hubo `fila_id` y ya no va a haberlo: lo que el operador haya
    // decidido mientras tanto se descarta sin ruido, que es la regla del
    // proyecto — un error termina en que trabaja como hoy, no en otra cosa.
    desenlacePendiente = null
  } finally {
    clearTimeout(venceTimeout)
  }

  // Antes de pintar: si el operador ya decidió, la decisión se anota ahora que
  // hay fila donde anotarla.
  const pendiente = desenlacePendiente
  desenlacePendiente = null
  esperandoFilaId = false
  if (pendiente) registrarDesenlace(pendiente)

  pintar()

  // Separados a proposito, y en este orden. `completarSolo` retorna temprano
  // cuando no hay acta que llenar, asi que el desenlace NO puede vivir adentro:
  // ahi estuvo, y todo NO_INFRACCION se quedaba clavado en pantalla esperando que
  // una persona apretara Siguiente.
  // Por si quedó uno abierto del caso anterior: tapa la página entera y no se
  // recupera solo. Un intento, sin esperar — si no hay ninguno no cuesta nada.
  await aceptarAviso(1)
  await completarSolo()
  await decidirSolo(mio)
}

/**
 * Con qué color se pinta la decisión del motor.
 *
 * `ANULAR` tiene la suya y no comparte con `NO_INFRACCION`: las dos significan
 * que no se emite multa, pero una devuelve el caso a la cola y la otra CIERRA el
 * expediente sin vuelta. El operador que mira trabajar al bot tiene que poder
 * distinguirlas de un vistazo, que es justo el argumento por el que `REVISION`
 * dejó de pintarse como `NO_INFRACCION`.
 */
function claseDecision(decision) {
  if (decision === "INFRACCION") return "triage-rojo"
  if (decision === "REVISION") return "triage-revision"
  if (decision === "ANULAR") return "triage-anulado"
  return "triage-amarillo"
}

/**
 * Texto de la patente, con sus advertencias.
 *
 * Son DOS cosas distintas y pueden aparecer juntas o sueltas:
 *
 * - **No confiable**: el motor ubicó la chapa y la leyó, pero la lectura no pasó
 *   las tres condiciones para cargarse sola (formato argentino, confianza
 *   suficiente, y ninguna letra ambigua sin confirmar desde otro frame). Devuelve
 *   igual el texto —ahorra tipearlo entero— marcado con `patente_valida: false`,
 *   y el caso sale a REVISION con el motivo puntual a la vista. Marcar sólo por
 *   score dejaba pasar limpia una lectura que el propio motor había rechazado.
 * - **Confianza**: el score de PlateRecognizer contra el objetivo del motor.
 *
 * Ante la duda se marca: el campo se compara contra `true`, no contra `false`,
 * así que si la bandera dejara de viajar la patente aparece marcada en vez de
 * aparecer validada por omisión. Marcar de más cuesta una mirada; de menos,
 * una multa al vehículo equivocado.
 */
function textoPatente(v) {
  if (!v.patente) return "sin leer"
  const porcentaje = (v.patente_score * 100).toFixed(0)
  const valor = `${escaparHtml(v.patente)} (${porcentaje}%)`

  const advertencias = []
  if (v.patente_valida !== true) {
    advertencias.push("el motor no la da por confiable — verificá contra la foto")
  }
  if (v.patente_score < UMBRAL_CONFIANZA_PATENTE) {
    advertencias.push("confianza por debajo de 0.90 — revisar contra la foto")
  }
  if (!advertencias.length) return valor

  const renglones = advertencias.map((a) => `<br>· ${a}`).join("")
  return `<span class="triage-patente-dudosa">⚠ ${valor}${renglones}</span>`
}

/**
 * Qué hacer cuando la ráfaga terminó de cargar, según lo que dijo `/camara`.
 *
 * La calibración es perezosa a propósito: en vez de una sesión dedicada a marcar
 * las 20-100 cámaras, la herramienta pide los dos clics la primera vez que
 * aparece una. Preguntar ANTES de analizar evita gastar 20-30 s y cuota de dos
 * APIs para terminar en "cámara sin calibrar".
 *
 * Si la pregunta falla no se bloquea: la causa es casi siempre el servicio
 * caído, y el análisis lo dice con esas palabras. Mandar a calibrar ahí sería
 * hacer marcar líneas que después no se van a poder guardar.
 */
function arranque(respuesta) {
  if (!respuesta || respuesta.calibrada) return { accion: "analizar" }
  return { accion: "calibrar", clave: respuesta.clave }
}

/** El botón que completa el formulario, según haya o no un llenado en curso. */
function htmlBotonCompletar(enCurso) {
  return enCurso
    ? `<button id="triage-completar" disabled>Completando…</button>`
    : `<button id="triage-completar">Completar formulario</button>`
}

function cuerpo() {
  if (!estado) return ""
  if (estado.cargando) return `<div class="triage-aviso">Analizando…</div>`
  if (estado.error) {
    return `<div class="triage-aviso triage-error">
      No pude hablar con el servicio local (${escaparHtml(estado.error)}).<br>
      Levantalo con <code>uv run python -m triage</code>.
    </div>`
  }
  if (estado.sinCalibrar) {
    return `<div class="triage-aviso">
      <b>Cámara sin calibrar.</b> Esta es la primera vez que aparece
      <b>${escaparHtml(estado.clave)}</b>, así que todavía no sé por dónde pasa su
      línea de detención. Marcala una vez y el análisis arranca solo.
    </div>
    <button id="triage-calibrar-ahora">Calibrar esta cámara</button>`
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
  const frames = hayFrames
    ? `<div class="triage-fila"><span>foto1</span><span>${escaparHtml(f.foto1)}</span></div>
       <div class="triage-fila"><span>foto2</span><span>${escaparHtml(f.foto2)}</span></div>
       <div class="triage-fila"><span>video</span>
         <span>${escaparHtml(f.fotoVideoDesde)}..${escaparHtml(f.fotoVideoHasta)}</span></div>
       <div class="triage-fila"><span>dominio</span><span>${textoPatente(v)}</span></div>
       ${htmlBotonCompletar(completando)}`
    : `<div class="triage-aviso">No hay frames que completar.</div>`

  const clase = claseDecision(v.decision)
  return `<div class="triage-fila ${clase}"><b class="triage-decision">${escaparHtml(v.decision)}</b></div>
    <div class="triage-aviso">${escaparHtml(v.motivo)}</div>
    ${v.tir !== null && v.tir !== undefined
      ? `<div class="triage-fila"><span>TIR del cruce</span>
           <span>${v.tir.toFixed(1)}s</span></div>`
      : ""}
    ${frames}
    <div class="triage-aviso" id="triage-resultado">${
      escaparHtml(estado.llenado || "")}</div>`
}

/** Escribe el resultado del llenado en el panel que esté en pantalla ahora.
 *
 * Se busca al momento de escribir porque entre el clic y la respuesta el panel
 * pudo repintarse, y el nodo capturado antes ya estaría fuera del documento: el
 * informe de qué se escribió y qué no es justo lo que no se puede perder.
 */
function mostrarResultado(texto) {
  // Se guarda en `estado` y no solo en el DOM: el llenado ahora ocurre con el
  // panel plegado, asi que cuando el operador lo abre el nodo es otro y el
  // mensaje escrito antes ya no esta. Sin esto, el informe de que se escribio y
  // que no se perdia justo en el caso normal.
  if (estado) estado = { ...estado, llenado: texto }
  const salida = document.querySelector("#triage-resultado")
  if (salida) salida.textContent = texto
}

/** Despliega el panel y lo pinta. Para lo que el operador TIENE que ver. */
function abrirPanel() {
  pintar()
  const caja = document.getElementById("triage-asistente")
  if (caja && !caja.classList.contains("triage-abierto")) {
    caja.classList.add("triage-abierto")
    pintar()
  }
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
  const titulo = estado && estado.sinCalibrar
    ? "Falta calibrar"
    : `Veredicto ${listo ? "listo" : "…"}`
  caja.innerHTML = `
    <div class="triage-cabecera" id="triage-titulo">
      ${titulo} ${abierto ? "▾" : "▸"}
    </div>
    ${abierto ? cuerpo() : ""}`

  caja.querySelector("#triage-titulo").addEventListener("click", () => {
    caja.classList.toggle("triage-abierto")
    pintar()
  })

  const calibrarAhora = caja.querySelector("#triage-calibrar-ahora")
  if (calibrarAhora) {
    calibrarAhora.addEventListener("click", async () => {
      calibrarAhora.disabled = true
      const guardada = await calibrar(estado.url)
      if (!guardada) {
        // Canceló. Se deja el pedido en pantalla: sin línea no hay análisis, y
        // decirlo es más honesto que dejar el panel mudo.
        calibrarAhora.disabled = false
        return
      }
      // La cámara recién calibrada ya tiene línea: la mesa la dibuja.
      camaraDelCaso = await consultarCamara(estado.url)
      // Se repliega antes de analizar. El panel estaba abierto porque el
      // operador vino a calibrar, no a ver un veredicto, y dejarlo abierto haría
      // que el resultado le aparezca antes de mirar las fotos — que es
      // exactamente el anclaje que el panel plegado evita.
      caja.classList.remove("triage-abierto")
      esperandoCalibracion = false
      await analizar(generacion)
    })
  }

  const completar = caja.querySelector("#triage-completar")
  if (completar) {
    completar.addEventListener("click", async () => {
      // La bandera es la guarda de verdad: el `disabled` del elemento se pierde
      // en cuanto `pintar()` vuelve a escribir el panel, y el botón que quede
      // después de eso puede ser otro. El elemento se deshabilita igual, para
      // que se vea, pero lo que impide la segunda corrida es esto.
      if (completando) return
      completando = true
      completar.disabled = true
      try {
        const { escritos, faltantes } = await completarFormulario(
          estado.veredicto.formulario
        )
        mostrarResultado(
          faltantes.length
            ? `Completé ${escritos.join(", ")}. NO pude: ${faltantes.join(", ")}.`
            : `Completé ${escritos.join(", ")}.`
        )
      } catch (e) {
        // Igual que con el análisis: el error se muestra y ahí termina. El
        // operador nunca queda sin saber si el formulario quedó a medio llenar.
        mostrarResultado(
          `No pude completar el formulario (${e.message}). Cargalo a mano.`
        )
      } finally {
        // Se rehabilita pase lo que pase —un botón muerto también deja al
        // operador sin la herramienta— y sobre el botón que esté vivo ahora,
        // que no tiene por qué ser el mismo de recién.
        completando = false
        const vivo = document.querySelector("#triage-completar")
        if (vivo) {
          vivo.disabled = false
          vivo.textContent = "Completar formulario"
        }
      }
    })
  }
}

/**
 * Completa el formulario apenas hay veredicto, sin esperar un clic.
 *
 * Esto CAMBIA una garantía que el diseño tenía a propósito: que nada se
 * escribiera sin que el operador lo pidiera, para que el formulario ya cargado no
 * le anclara el criterio antes de mirar las fotos. Se cambió a pedido suyo, con
 * el objetivo de que el caso quede listo sin intervención. Lo que NO cambia es
 * quién decide: aprobar, anular o saltear lo sigue haciendo una persona, y el
 * formulario lleno no aprueba nada por sí solo.
 *
 * Un caso CIEGO no se toca. Ahí el motor no muestra ni escribe nada, porque es la
 * única medición de si acierta que no está contaminada por haberle mostrado antes
 * su opinión. Llenarle el formulario sería contaminarla igual. El que se va a
 * anular tampoco: ver `hayQueTocarElFormulario`.
 */
async function completarSolo() {
  if (!hayQueTocarElFormulario(estado) || completando) return
  const formulario = estado.veredicto.formulario || {}
  if (formulario.foto1 === null || formulario.foto1 === undefined) return

  completando = true
  pintar()
  try {
    const { escritos, faltantes } = await completarFormulario(formulario)
    if (estado) estado = { ...estado, camposCompletos: faltantes.length === 0 }
    mostrarResultado(
      faltantes.length
        ? `Completé ${escritos.join(", ")}. NO pude: ${faltantes.join(", ")}.`
        : `Completé ${escritos.join(", ")}.`
    )
  } catch (e) {
    mostrarResultado(
      `No pude completar el formulario (${e.message}). Cargalo a mano.`
    )
  } finally {
    completando = false
    pintar()
  }
}

/**
 * Marca el recuadro de la chapa, sin que el operador toque nada.
 *
 * El portal exige el recorte: mandar sin él revienta con `outImage is null`. Así
 * que es parte del caso, no un adorno, y dejarlo para un clic manual le sacaba el
 * sentido a automatizar el resto.
 *
 * Va DESPUÉS del llenado y no antes: el recorte hace clic en una miniatura para
 * montar el recortador, y ese clic puede tocar los desplegables del formulario.
 * Con el formulario ya escrito, lo que se ve es lo que quedó.
 *
 * Que falle no rompe nada: el operador recorta a mano como siempre y el panel le
 * dice por qué. El caso CIEGO y el que se va a anular no se tocan, igual que con
 * el llenado.
 */
async function recortarSolo() {
  if (!hayQueTocarElFormulario(estado)) return
  // El motor dice EN QUÉ FRAME está la chapa, y no es necesariamente una foto del
  // acta: es aquel del que salió la lectura, que es donde mejor se ve. Recortar
  // en foto1 salía mal —la ventana de la chapa es relativa a la caja del vehículo
  // y en otro frame lo agarra girado— y el recorte caía sobre el costado.
  const donde = estado.veredicto.recuadro_patente || {}
  if (donde.frame === undefined || donde.frame === null || !donde.caja) return

  try {
    const r = await recortarPatente(donde.frame, donde.caja)
    if (estado) estado = { ...estado, recorteHecho: r.ok }
    sumarAlResultado(
      r.ok
        ? `Recorté la patente en el frame ${donde.frame}.`
        : `No pude recortar la patente: ${r.motivo}.`
    )
  } catch (e) {
    sumarAlResultado(`No pude recortar la patente (${e.message}).`)
  }
}

/** Agrega una línea al informe sin pisar lo que ya decía. */
function sumarAlResultado(texto) {
  const previo = (estado && estado.llenado) || ""
  mostrarResultado(previo ? `${previo} ${texto}` : texto)
}

/** Si el desenlace que esta ocurriendo lo disparo el asistente y no una persona. */
let decidiendoSolo = false

/**
 * Si el clic que está ocurriendo tiene que anotarse en el registro.
 *
 * Un caso con tres infractores aprieta tres botones y es UN caso: anotar los tres
 * contaría tres desenlaces sobre la misma fila. Se anota solamente el último.
 */
let registrarEsteClick = true

/**
 * Si el caso que se está cerrando emitió actas pero deja algún vehículo sin la
 * suya. Cambia cómo se anota: `APROBADO_PARCIAL_BOT` en vez de `APROBADO_BOT`.
 */
let emisionParcial = false

/** Aprieta un botón del portal marcando que el desenlace lo decidió el asistente. */
function apretarSolo(boton, registrar = true) {
  decidiendoSolo = true
  registrarEsteClick = registrar
  try {
    boton.click()
  } finally {
    decidiendoSolo = false
    registrarEsteClick = true
  }
}

/**
 * Las actas a cargar, en orden. Siempre al menos una.
 *
 * Una ráfaga puede tener MÁS DE UN infractor, y entonces el motor manda `actas`
 * con una entrada por vehículo, cada una con sus propios cuatro frames: `foto1` de
 * un auto y `foto1` del otro son frames distintos. En el caso normal —un solo
 * infractor— `actas` viene vacía y los campos de arriba del veredicto ya son el
 * acta única; se normalizan acá para que el resto del código tenga UN solo camino.
 */
function actasDelCaso(veredicto) {
  if (!veredicto) return []
  if (veredicto.actas && veredicto.actas.length) return veredicto.actas
  return [
    {
      formulario: veredicto.formulario || {},
      recuadro_patente: veredicto.recuadro_patente || {},
      // Lo que la mesa de revisión muestra de cada acta. Con varias, cada una ya
      // lo trae desde el servicio.
      vehiculo: veredicto.vehiculo || [],
      patente: veredicto.patente,
      patente_score: veredicto.patente_score,
      lecturas_patente: veredicto.lecturas_patente || [],
      frame_cruce: veredicto.frame_cruce,
      tir: veredicto.tir,
      pasado_foto1: veredicto.pasado_foto1
    }
  ]
}

const CAMPOS_DEL_ACTA = [
  "dominio",
  "camara",
  "foto1",
  "foto2",
  "fotoVideoDesde",
  "fotoVideoHasta"
]

/**
 * Si un acta trae todo lo necesario para cargarla sin intervención.
 *
 * Se mira ANTES de apretar nada, y de TODAS las actas. Con varios infractores los
 * botones emiten de a una: si la segunda no se puede cargar y ya se apretó
 * "Aprobar y Generar otra" por la primera, queda una multa emitida y otra sin
 * emitir, y nadie se entera —el operador ve un caso ya aprobado y pasa de largo—.
 * Comprobarlas todas primero es lo que hace que sea todo o nada también acá.
 */
function actaCargable(acta) {
  const f = (acta && acta.formulario) || {}
  if (CAMPOS_DEL_ACTA.some((c) => f[c] === null || f[c] === undefined)) return false
  const r = (acta && acta.recuadro_patente) || {}
  return r.frame !== null && r.frame !== undefined && !!r.caja
}

// Las decisiones que el asistente saltea solo. `Siguiente` no rechaza: devuelve el
// caso a la cola, así que saltear es diferir y no descartar. INFRACCION no está:
// esa se aprueba o se deja para una persona, nunca se difiere.
const SE_SALTEAN_SOLAS = new Set(["REVISION", "NO_INFRACCION"])

/**
 * Si el asistente APRUEBA solo.
 *
 * En `false`, una INFRACCIÓN con el acta completa queda PREPARADA: los seis campos
 * y el recorte se cargan igual, el panel avisa que está lista, y aprobar lo hace
 * una persona. Su clic se anota como `APROBADO` a secas, sin `_BOT`, así que el
 * registro mide cuántas veces el criterio de una persona coincide con el veredicto.
 * `Siguiente` y `Anular` siguen solos: no cambian con esta llave.
 *
 * APAGADA desde el 22/09 por decisión del dueño. Estuvo apagada del 20 al 21/09
 * para probar lo nuevo, se encendió, y ese mismo día la auditoría de lo aprobado
 * encontró una foto1 en amarillo, dos oficiales y cuatro multas duplicadas: los
 * arreglos entraron, pero el dueño prefiere que la multa la emita su clic. Se
 * cambia acá y se recarga la extensión.
 */
const APRUEBA_SOLO = false

/**
 * Qué hace el asistente con un veredicto ya analizado.
 *
 * `"APROBAR"`, `"SALTEAR"`, `"ANULAR"`, o `null` para no tocar nada y dejarlo a una
 * persona.
 *
 * Está acá, pura y en un solo lugar, porque esta decisión vivía repartida entre
 * tres funciones y ahí nació el bug: el desenlace colgaba del final de
 * `completarSolo`, que retorna temprano cuando no hay formulario, así que ningún
 * NO_INFRACCION llegaba a saltearse.
 *
 * La INFRACCIÓN con el acta incompleta se saltea. Aprobarla no es opción —le falta
 * un campo o el recorte, y saldría un acta rota— y frenarse a esperar a una
 * persona tampoco: por decisión del dueño del sistema, el bot no para nunca. El
 * caso vuelve a la cola, que es reversible; si el motor sigue sin poder
 * completarla, va a volver a aparecer y a saltearse, y eso se ve en el registro
 * como INFRACCION → SALTEADO_BOT.
 *
 * `null` queda solo para lo que el bot no debe tocar: sin veredicto, caso ciego, o
 * una decisión que el motor no conoce.
 */
function desenlaceDelBot(estadoActual, { apruebaSolo = APRUEBA_SOLO } = {}) {
  if (!estadoActual || estadoActual.ciego || !estadoActual.veredicto) return null
  const decision = estadoActual.veredicto.decision
  if (decision === "INFRACCION") {
    // Dos condiciones distintas. La primera es MEDIDA sobre la primera acta: se
    // escribieron los seis campos y se recortó la chapa, comprobado después de
    // hacerlo. La segunda es PREVIA sobre todas: que el motor haya mandado todo lo
    // necesario para cargar cada una, mirado antes de apretar el primer botón.
    if (!estadoActual.actaCompleta) return "SALTEAR"
    const actas = actasDelCaso(estadoActual.veredicto)
    if (!actas.length || !actas.every(actaCargable)) return "SALTEAR"
    // `"PREPARAR"` es la misma acta, con la misma completitud, sin el clic: queda
    // cargada y una persona la aprueba. Ver `APRUEBA_SOLO`.
    return apruebaSolo ? "APROBAR" : "PREPARAR"
  }
  // ANULAR NO ENTRA EN `SE_SALTEAN_SOLAS`. Saltear difiere; anular cierra. Es el
  // único desenlace del bot que no se puede deshacer, así que se nombra aparte en
  // vez de compartir el conjunto con los reversibles.
  if (decision === "ANULAR") return "ANULAR"
  return SE_SALTEAN_SOLAS.has(decision) ? "SALTEAR" : null
}

/**
 * Si vale la pena preparar el acta de este caso: llenarla y recortar la chapa.
 *
 * NO SE PREPARA UN ACTA QUE SE VA A CERRAR. Un veredicto `ANULAR` viene con el
 * formulario completo —el motor lo arma igual, porque hasta el último paso no
 * sabe si va a poder leer la patente—, así que el llenado y el recorte salían
 * igual y después se anulaba. Además de trabajo tirado, es una interacción con el
 * portal —escribir seis campos, montar el recortador sobre una miniatura— que
 * nadie probó, y ocurre justo antes de apretar el único botón irreversible.
 *
 * El caso CIEGO tampoco se toca: el modo sombra mide sin escribir nada, porque un
 * formulario ya cargado le ancla el criterio al operador igual que mostrarle el
 * veredicto.
 *
 * `REVISION` y `NO_INFRACCION` sí se llenan: ésos se saltean, y saltear devuelve
 * el caso a la cola, así que lo escrito le ahorra el tipeo a quien lo mire.
 */
function hayQueTocarElFormulario(estadoActual) {
  if (!estadoActual || estadoActual.ciego || !estadoActual.veredicto) return false
  return desenlaceDelBot(estadoActual) !== "ANULAR"
}

/**
 * Recorta, evalúa si el acta quedó completa, y aprueba o saltea.
 *
 * `mio` es la generación del análisis. Los dos botones navegan, así que si el
 * operador ya pasó a otro caso no se aprieta nada: decidiría una ráfaga que
 * nadie miró.
 */
async function decidirSolo(mio = generacion) {
  if (mio !== generacion) return
  await recortarSolo()
  // El acta está completa cuando se escribieron los seis campos Y se recortó la
  // patente. Las dos hacen falta: el portal revienta al enviar sin recorte, y un
  // campo vacío emite un acta rota.
  if (estado) {
    estado = { ...estado, actaCompleta: !!estado.camposCompletos && !!estado.recorteHecho }
  }
  pintar()
  if (mio !== generacion) return

  const que = desenlaceDelBot(estado)
  try {
    if (que === "APROBAR") await aprobarSolo()
    else if (que === "PREPARAR") prepararParaAprobar()
    else if (que === "SALTEAR") await saltearSolo()
    else if (que === "ANULAR") await anularSolo()
    // Despues de dejar el acta lista, y no antes: el sonido es un adorno del
    // flujo, y si algo de arriba revienta el panel tiene que decirlo primero.
    if (avisaConSonido(que)) sonarAviso()
  } catch (e) {
    // Nada puede dejar un caso abierto sin que se note. Si algo revienta acá el
    // bot se detiene en ese caso —no aprieta nada, porque no sabe en qué estado
    // quedó el formulario— pero lo dice en el panel en vez de quedarse mudo.
    sumarAlResultado(`Me quedé a mitad de camino (${e.message}). Terminá a mano.`)
    pintar()
  }
}

/**
 * Si un desenlace del bot tiene que avisarse con sonido: solo cuando el acta
 * queda PREPARADA y el bot se frena a esperar el clic. Lo que resuelve solo no
 * necesita a nadie. Pura, para probarla.
 */
function avisaConSonido(que) {
  return que === "PREPARAR"
}

/**
 * La partitura del aviso: qué suena y cuándo, en segundos desde el arranque.
 *
 * Dos tonos alternados, agudos, dos veces. Agudos porque los parlantes de una
 * notebook casi no reproducen graves. La primera versión iba a todo volumen con
 * onda cuadrada —"un sonido fuerte", decía el pedido— y el dueño la describió
 * así: "me reventó las orejas". Quedó a un cuarto del volumen y con onda
 * senoidal, que no tiene los armónicos que hacen chirriar a la cuadrada. Para
 * subirlo o bajarlo, `VOLUMEN_DEL_AVISO`. Pura, para poder probarla.
 */
const VOLUMEN_DEL_AVISO = 0.25

function partituraDeAviso() {
  const notas = []
  let t = 0
  for (let vuelta = 0; vuelta < 2; vuelta++) {
    for (const hz of [880, 1175, 880, 1175]) {
      notas.push({ hz, desde: t, dura: 0.22, volumen: VOLUMEN_DEL_AVISO, onda: "sine" })
      t += 0.26
    }
    t += 0.35
  }
  return notas
}

/** Un solo contexto de audio para toda la página: crearlos por aviso los agota. */
let audio = null

/**
 * Hace sonar el aviso. Nunca tira: el sonido es un adorno del flujo y un error
 * acá no puede dejar un caso a medio preparar.
 *
 * El navegador puede tener el audio SUSPENDIDO hasta que la persona toque la
 * página (política de autoplay). En este portal casi nunca pasa —el operador
 * aprieta botones todo el tiempo y Chrome recuerda que interactuó con el
 * dominio—, pero si pasa, se avisa en el panel y el aviso suena con el primer
 * clic que haga en la página.
 */
function sonarAviso(partitura = partituraDeAviso()) {
  try {
    const Contexto = window.AudioContext || window.webkitAudioContext
    if (!Contexto) return
    if (!audio) audio = new Contexto()
    const tocar = () => {
      const ahora = audio.currentTime + 0.05
      for (const n of partitura) {
        const osc = audio.createOscillator()
        const gain = audio.createGain()
        osc.type = n.onda || "sine"
        osc.frequency.value = n.hz
        // Sube y baja en 15 ms en vez de arrancar de golpe: el corte seco es el
        // "clic" que suena a golpe en el parlante.
        const desde = ahora + n.desde
        const hasta = desde + n.dura
        gain.gain.setValueAtTime(0, desde)
        gain.gain.linearRampToValueAtTime(n.volumen, desde + 0.015)
        gain.gain.setValueAtTime(n.volumen, hasta - 0.015)
        gain.gain.linearRampToValueAtTime(0, hasta)
        osc.connect(gain).connect(audio.destination)
        osc.start(ahora + n.desde)
        osc.stop(ahora + n.desde + n.dura + 0.01)
      }
    }
    if (audio.state === "suspended") {
      audio.resume().then(() => {
        if (audio.state === "running") tocar()
        else {
          sumarAlResultado("(El navegador bloqueó el sonido: suena con tu próximo clic en la página.)")
          pintar()
          document.addEventListener("click", () => audio.resume().then(tocar), { once: true })
        }
      })
      return
    }
    tocar()
  } catch (e) {
    console.warn("triage: no pude hacer sonar el aviso", e)
  }
}

/**
 * Deja el acta cargada y se lo dice al operador, sin apretar nada.
 *
 * Es lo que hace el asistente con una infracción cuando `APRUEBA_SOLO` está
 * apagada. La primera acta ya la cargó `completarSolo` y la recortó
 * `recortarSolo`; acá solo se anota cuántas van y se avisa. Si el caso tiene más
 * de una, las siguientes se cargan después de cada "Aprobar y Generar otra" de la
 * persona: ver `actaTrasElClic`.
 */
function prepararParaAprobar() {
  const actas = actasDelCaso(estado && estado.veredicto)
  estado = {
    ...estado,
    actasCargadas: 1,
    // Se guardan AHORA, antes de cualquier clic. El escuchador borra `fila_id` al
    // anotar el primero, y la mesa tiene que poder anotar las correcciones de la
    // segunda acta; y el caso, para no abrirse nunca sobre otra ráfaga.
    filaDeLaMesa: estado && estado.fila_id,
    eventoDeLaMesa: idEvento(miniaturas().map((m) => m.url))
  }
  sumarAlResultado(
    actas.length > 1
      ? `Acta 1 de ${actas.length} lista. Revisala y apretá "Aprobar y Generar ` +
          `otra": cargo la siguiente.`
      : "Acta lista. Revisala y apretá Aprobar."
  )
  pintar()
  abrirMesaDelActa()
}

/**
 * Qué acta cargar después de un clic HUMANO en "Aprobar y Generar otra".
 *
 * Con la aprobación manual, el asistente carga la primera acta y espera. Cuando
 * la persona la aprueba y pide otra, el portal deja el formulario en blanco y
 * toca cargar la siguiente. Es pura: la siguiente de las que faltan, o `null` si
 * no hay nada que cargar —ya están todas, el botón fue otro, el bot aprueba solo,
 * o no hay acta preparada por el asistente y la persona está cargando a mano—.
 */
function actaTrasElClic(estadoActual, idBoton, apruebaSolo = APRUEBA_SOLO) {
  if (apruebaSolo || idBoton !== ID_APROBAR_Y_GENERAR_OTRA) return null
  if (!estadoActual || !estadoActual.veredicto || !estadoActual.actasCargadas) return null
  const actas = actasDelCaso(estadoActual.veredicto)
  const k = estadoActual.actasCargadas
  return k < actas.length ? actas[k] : null
}

/**
 * Lo que la mesa tiene que saber de una acta recién cargada: qué no salió y si
 * su recorte está en duda. Pura.
 *
 * Si el recorte no salió, el preview del portal puede seguir mostrando la chapa
 * de la acta anterior —el recortador queda abierto después de "Generar otra"—, y
 * la mesa no tiene cómo distinguirla: `recorteFallido` le dice que no la acepte
 * hasta que la persona recorte de nuevo.
 */
function mesaTrasCargar(r) {
  const faltantes = (r && r.faltantes) || []
  const recorte = (r && r.recorte) || {}
  if (!recorte.ok) {
    return {
      recorteFallido: true,
      mensaje: `No pude recortar la chapa de esta acta (${recorte.motivo || "sin motivo"}). ` +
        "El recorte que muestra el portal puede ser del vehículo anterior: hacelo con ✂ Recortar de nuevo." +
        (faltantes.length ? ` Tampoco pude completar ${faltantes.join(", ")}.` : "")
    }
  }
  if (faltantes.length) {
    return {
      recorteFallido: false,
      mensaje: `No pude completar ${faltantes.join(", ")}: completalo a mano en el portal o apretá Siguiente.`
    }
  }
  return { mensaje: null, recorteFallido: false }
}

/** Carga la acta que toca tras el clic de la persona, y avisa cómo quedó. */
async function cargarLaSiguiente(acta) {
  const total = actasDelCaso(estado && estado.veredicto).length
  const r = await cargarActa(acta)
  const k = (estado && estado.actasCargadas) || 0
  const { mensaje, recorteFallido } = mesaTrasCargar(r)
  estado = { ...estado, actasCargadas: k + 1, recorteFallido }
  sumarAlResultado(
    r.ok
      ? `Acta ${k + 1} de ${total} lista. Revisala y apretá ` +
          (k + 1 < total ? `"Aprobar y Generar otra".` : "Aprobar.")
      : `No pude cargar el acta ${k + 1} de ${total} ` +
          `(${(r.faltantes || []).join(", ") || (r.recorte && r.recorte.motivo) || ""}). ` +
          `Cargala a mano o apretá Siguiente.`
  )
  pintar()
  abrirMesaDelActa(mensaje)
}

/** El que aprueba y nada más. */
const ID_APROBAR = "aprobarBtn"

/**
 * El que aprueba y además deja armada OTRA acta sobre la misma ráfaga.
 *
 * Nombrado a propósito, aunque no se use: el asistente lo apretó una vez —estaba
 * primero en la cadena de selectores— y generó de más. Sin el nombre acá, el
 * próximo que lea `botonDeAprobar` no tiene cómo saber que la omisión es la
 * decisión y no un olvido.
 */
const ID_APROBAR_Y_GENERAR_OTRA = "aprobar_next_Btn"

/** El que devuelve el caso a la cola sin decidir nada. */
const ID_SIGUIENTE = "siguienteBtn"

/**
 * El botón con el que el asistente aprueba, o `null` si no está.
 *
 * Sin respaldo a propósito. Si el de aprobar no está, no aprobar es la salida
 * correcta —el caso cae en `saltearSolo` y vuelve a la cola—; apretar uno cuyo
 * efecto de más nadie pidió, no.
 *
 * Que `DESENLACES` cuente los dos ids como APROBADO no contradice esto: ahí se
 * observa lo que hizo una persona, y para medir su criterio los dos dan igual.
 * Acá se elige cuál apretar, y ahí no dan igual.
 */
function botonDeAprobar(doc) {
  return doc.querySelector(`#${ID_APROBAR}`)
}

/**
 * Aprueba el acta cuando el motor la llamó infracción.
 *
 * ESTO EMITE UNA MULTA SIN QUE NADIE LA MIRE. Va acá escrito porque es la
 * consecuencia de esta función y no debería descubrirse leyendo el diff: un falso
 * positivo ya no cuesta trabajo de más, cuesta un acta contra alguien que no
 * cruzó en rojo, o —si la patente salió mal— contra alguien que no estaba ahí.
 * Se hace por decisión explícita del dueño del sistema, con el dato a la vista de
 * que sobre los casos medidos el motor acertó 3 de 3 las infracciones.
 *
 * Lo único que se exige es que el acta esté COMPLETA: los seis campos escritos y
 * la patente recortada. Eso no es una salvaguarda de criterio —el criterio ya se
 * delegó— sino de correctitud: aprobar con un campo vacío emite un acta rota, y
 * el portal además revienta al enviar sin recorte.
 */
/**
 * Qué botones hay que apretar, en orden, para cerrar un caso.
 *
 * Toda la coreografía del portal en un solo lugar y sin tocar el DOM, porque es
 * donde se decide si un caso queda emitido o vuelve a la cola:
 *
 * - Cada acta menos la última se cierra con "Aprobar y Generar otra", que la emite
 *   y deja el formulario limpio para la siguiente sobre la misma ráfaga.
 * - La última cierra el caso con "Aprobar".
 *
 * NO DEPENDE DE SI QUEDÓ ALGUIEN SIN ACTA. Estuvo hecho así —con una acta y algún
 * vehículo pendiente se emitía con "Aprobar y Generar otra" y se cerraba con
 * "Siguiente", devolviendo el caso a la cola— y el operador lo cambió: se emite lo
 * que se pueda y el caso queda resuelto.
 *
 * La consecuencia, que él conoce: el vehículo que no se pudo multar NO se multa y
 * el caso no vuelve a aparecer. A cambio no queda ningún formulario en blanco
 * colgando, y no hay forma de que una ráfaga con actas ya emitidas se procese dos
 * veces. Cuántas veces pasa se cuenta en `aprobados_parciales`.
 */
function secuenciaDeBotones(cuantasActas) {
  if (!cuantasActas) return []
  const pasos = []
  for (let k = 0; k < cuantasActas; k++) {
    pasos.push(k === cuantasActas - 1 ? ID_APROBAR : ID_APROBAR_Y_GENERAR_OTRA)
  }
  return pasos
}

/**
 * Espera a que el portal pase al caso siguiente. `true` si pasó.
 *
 * Es la única forma de saber si el `Aprobar` prosperó sin depender de qué diga el
 * modal que sale después. Cuando el acta se genera, el portal navega y las
 * miniaturas cambian; cuando la rechaza, sale un aviso y el caso se queda.
 */
async function elCasoAvanzo(idAntes, intentos = 25) {
  for (let i = 0; i < intentos; i++) {
    await new Promise((listo) => setTimeout(listo, 200))
    const ahora = idEvento(miniaturas().map((m) => m.url))
    if (ahora && ahora !== idAntes) return true
  }
  return false
}

async function aprobarSolo() {
  const veredicto = estado && estado.veredicto
  const actas = actasDelCaso(veredicto)
  if (!actas.length) return false

  const pasos = secuenciaDeBotones(actas.length)
  // No cambia qué botones se aprietan; cambia cómo se anota el caso. Es el número
  // que dice cuántas multas se están dejando sin emitir.
  emisionParcial = ((veredicto && veredicto.sin_acta) || 0) > 0
  // Con qué caso arrancamos, para saber después si el portal llegó a pasar al
  // siguiente o se quedó donde estaba.
  const idDelCaso = idEvento(miniaturas().map((m) => m.url))
  // Si el portal contestó que la secuencia ya está cargada. Se acumula sobre todo
  // el recorrido porque un caso puede emitir varias actas y la repetida ser
  // cualquiera de ellas.
  let repetidaPorElPortal = false
  // La fila se anota en el primer clic y ahi se borra, pero el recorrido puede
  // cortarse despues: se guarda para poder corregir el desenlace si eso pasa.
  const filaDelCaso = estado && estado.fila_id

  for (let k = 0; k < actas.length; k++) {
    // La primera ya está cargada: la llenó `completarSolo` y es la que el operador
    // ve en el panel. De la segunda en adelante hay que cargarla acá, sobre el
    // formulario en blanco que dejó "Aprobar y Generar otra".
    if (k > 0) {
      const r = await cargarActa(actas[k])
      if (!r.ok) {
        // Ya hay k actas emitidas y ésta no salió. Acá SÍ va `Siguiente`, y es la
        // única excepción a "se cierra con Aprobar": el formulario en el que
        // estamos parados quedó en blanco o a medio llenar —lo limpió el "Generar
        // otra" anterior— y apretarle `Aprobar` emitiría un acta rota contra
        // quién sabe quién. Abandonarlo es lo único correcto.
        sumarAlResultado(
          `Emití ${k} de ${actas.length} actas. La ${k + 1} no se pudo cargar ` +
            `(${r.faltantes.join(", ") || r.recorte.motivo}). Devuelvo el caso a la cola.`
        )
        pintar()
        // El desenlace se anoto en el primer clic, cuando el motor decia que las
        // actas estaban todas. Se corrige ahora: el caso emitio algunas y vuelve a
        // la cola, que es exactamente una aprobacion parcial.
        if (!emisionParcial && filaDelCaso) {
          enviarDecision(filaDelCaso, "APROBADO_PARCIAL_BOT")
        }
        await apretarSiguiente(false)
        return true
      }
    }

    const id = pasos[k]
    const cierraElCaso = id === ID_APROBAR
    const boton = cierraElCaso
      ? botonDeAprobar(document)
      : document.querySelector(`#${id}`)
    if (!boton) return false

    // Se anota UNA sola vez, en el PRIMER clic de aprobación: es un caso, no N
    // desenlaces. En el primero y no en el último porque el recorrido puede
    // cortarse a la mitad —una acta que no se pudo cargar—, y ahí el caso igual
    // emitió actas. Anotando al final, esos casos no dejaban ningún rastro.
    //
    // Se anota como aprobación aunque después venga un `Siguiente`: lo que la
    // métrica mide es si el bot emitió actas sin que nadie las mirara, y acá las
    // emitió.
    apretarSolo(boton, k === 0)
    // Después de TODAS, no sólo de las que generan otra: el aviso sale también al
    // apretar `Aprobar`, y ahí no se cerraba nunca. Un modal abierto tapa la
    // página entera y el caso siguiente arranca contra una pantalla bloqueada.
    if (esSecuenciaRepetida(await aceptarAviso())) repetidaPorElPortal = true
  }

  // ACEPTAR Y, SI NO PASÓ NADA, SIGUIENTE.
  //
  // El aviso que sale al aprobar no siempre es el de "se generó correctamente":
  // el portal tiene su propia deteccion de duplicados y contesta "infracción
  // repetida", y ahí el caso NO avanza. El bot aceptaba el modal, daba el caso por
  // cerrado y se quedaba sentado para siempre, porque `vigia` sólo se dispara
  // cuando cambia el caso y el caso seguía siendo el mismo.
  //
  // Se comprueba lo único que distingue los dos desenlaces sin leer el modal: si
  // el portal pasó al siguiente. Si no pasó, se aprieta `Siguiente` y la cola
  // sigue andando.
  //
  // Con el motivo que dio el portal cuando lo dio. `Siguiente` sólo devuelve el
  // caso a la cola: mañana vuelve a salir y vuelve a chocar contra el mismo
  // duplicado, para siempre. Anularlo por "Secuencia Repetida" lo cierra, y es
  // exactamente lo que haría una persona leyendo ese mismo aviso.
  await cerrarTrasAprobar({ idDelCaso, repetida: repetidaPorElPortal, porPersona: false })
  return true
}

/**
 * El final de toda aprobación: si el portal contestó "repetida", anular por
 * Secuencia Repetida; y comprobar que el caso haya avanzado.
 *
 * El aviso que sale al aprobar no siempre es el de "se generó correctamente": el
 * portal tiene su propia detección de duplicados y contesta "infracción
 * repetida", y ahí el caso NO avanza. `Siguiente` solo lo devolvería a la cola, y
 * mañana volvería a chocar contra el mismo duplicado; anularlo por "Secuencia
 * Repetida" lo cierra, que es lo que haría una persona leyendo ese aviso.
 *
 * Lo comparten el bot (`aprobarSolo`) y la persona (`aprobarDesdeLaMesa`), para
 * que los dos caminos no se separen. Difieren en UNA cosa, a propósito: si el
 * portal no avanzó, el bot aprieta Siguiente —el caso vuelve a la cola y la cola
 * sigue andando— y la persona NO: una aprobación suya que no prosperó tiene que
 * verla, y la mesa vuelve a abrirse con lo que dijo el portal.
 * `avanzo` se inyecta para las pruebas.
 */
async function cerrarTrasAprobar({ idDelCaso, repetida, porPersona, avanzo = elCasoAvanzo }) {
  if (repetida) {
    sumarAlResultado("El portal dice que la secuencia ya está cargada. La anulo por repetida.")
    pintar()
    if (!(await anularPorRepetida())) {
      sumarAlResultado(porPersona ? "No pude anularla." : "No pude anularla. Le doy Siguiente.")
      pintar()
    }
  }
  // La comprobación corre TAMBIÉN después de anular, a propósito: que el botón
  // Aceptar se haya apretado no prueba que el portal haya avanzado.
  if (await avanzo(idDelCaso)) return { avanzo: true }
  if (porPersona) return { avanzo: false }
  sumarAlResultado("El portal no pasó al caso siguiente. Le doy Siguiente.")
  pintar()
  await apretarSiguiente(false)
  return { avanzo: false }
}

/** Aprieta `Siguiente`, que devuelve el caso a la cola. */
async function apretarSiguiente(registrar = true) {
  const boton = document.querySelector(`#${ID_SIGUIENTE}`)
  if (!boton) return false
  apretarSolo(boton, registrar)
  return true
}

/**
 * Llena el formulario y recorta la chapa de un acta. Devuelve si quedó completa.
 *
 * Es lo mismo que hace `completarSolo` con la primera, sin tocar el estado del
 * panel: acá se carga una de las siguientes, sobre un formulario que el portal ya
 * limpió.
 */
async function cargarActa(acta) {
  // NUNCA TIRA. `completarSolo` —que carga la primera— siempre tuvo su `try`, y
  // ésta no lo tenía: una excepción acá subía por `aprobarSolo`, `decidirSolo` y
  // `analizar`, y el flujo moría justo después de haber apretado "Aprobar y
  // Generar otra". El caso quedaba pegado con el formulario en blanco, sin
  // aprobar y sin saltear, esperando a una persona que no sabía que la esperaban.
  //
  // Devolver `ok: false` deja que el que llama decida, que es lo que corresponde:
  // acá no se sabe qué hacer con el caso, allá sí.
  try {
    const { faltantes } = await completarFormulario(acta.formulario || {})
    const donde = acta.recuadro_patente || {}
    const recorte =
      donde.caja && donde.frame !== undefined && donde.frame !== null
        ? await recortarPatente(donde.frame, donde.caja)
        : { ok: false, motivo: "el motor no dijo dónde está la chapa" }
    return { ok: faltantes.length === 0 && recorte.ok, faltantes, recorte }
  } catch (e) {
    return { ok: false, faltantes: [], recorte: { ok: false, motivo: e.message } }
  }
}

/**
 * El botón "Aceptar" del aviso que sale al emitir un acta.
 *
 * El portal usa **bootbox**, que arma el modal así:
 *
 *     <div class="bootbox modal fade in" style="display: block">
 *       …<div class="modal-footer">
 *           <button data-bb-handler="success" class="btn btn-success">Aceptar</button>
 *
 * Se apunta por `data-bb-handler`, que es el rol del botón dentro del modal y no
 * su texto ni su color: `btn-success` es presentación y "Aceptar" es idioma. El
 * `.bootbox` de adelante lo ata a ESTE modal y no a cualquier otro de la página.
 */
const SELECTOR_ACEPTAR = '.bootbox .modal-footer button[data-bb-handler="success"]'

/**
 * Cierra el aviso de "Se generó correctamente la infracción".
 *
 * SIN CHEQUEO DE VISIBILIDAD. Estaba con `boton.offsetParent !== null` y ese es el
 * motivo por el que el aviso se quedaba abierto: `offsetParent` no es una prueba
 * de que algo esté a la vista, y adentro de un modal posicionado devuelve `null`
 * aunque el botón esté ahí para apretar. Bootbox saca el modal del DOM al
 * cerrarlo, así que encontrarlo YA significa que está abierto.
 *
 * Si no aparece ninguno sigue igual: el aviso puede no salir y quedarse esperando
 * frenaría el caso entero.
 */
async function aceptarAviso(intentos = 30) {
  for (let i = 0; i < intentos; i++) {
    const boton = document.querySelector(SELECTOR_ACEPTAR)
    if (boton) {
      // El texto se lee ANTES de apretar: bootbox saca el modal del DOM al
      // cerrarlo, asi que despues del click ya no hay nada que leer. Y hace falta
      // leerlo, porque este mismo modal dice dos cosas opuestas —"se genero
      // correctamente" y "infraccion repetida"— y el caso sigue distinto en cada
      // una.
      const cuerpo = document.querySelector(SELECTOR_CUERPO_AVISO)
      const texto = cuerpo ? (cuerpo.textContent || "").trim() : ""
      boton.click()
      return texto
    }
    if (i < intentos - 1) await new Promise((listo) => setTimeout(listo, 100))
  }
  return ""
}

/** El cuerpo del aviso, de donde sale de qué está avisando. */
const SELECTOR_CUERPO_AVISO = ".bootbox .modal-body"

/**
 * Si el aviso que contestó el portal es el de secuencia ya multada.
 *
 * Se busca `repetid` y no la frase entera: el portal dice "infracción repetida"
 * en el aviso y "Secuencia Repetida" en la lista de motivos, y la redacción del
 * medio no es algo sobre lo que valga la pena apostar. Lo que sí es estable es la
 * raíz.
 */
function esSecuenciaRepetida(aviso) {
  return /repetid/i.test(aviso || "")
}

/** El botón que anula el caso. */
const ID_ANULAR = "anularFotoBtn"

/**
 * Los motivos de anulación del portal que el bot sabe usar.
 *
 * `codigo` es lo que viaja al servidor; `raiz` es la parte estable del texto que
 * el operador lee. Se busca por código y SE CONFIRMA POR TEXTO: si el portal
 * renumera los motivos, anular con el código equivocado archiva el caso con una
 * razón falsa y eso queda escrito en el expediente. Recién si el código no dice lo
 * que esperamos se cae al texto.
 *
 * Las raíces son cortas a propósito. El portal dice "infracción repetida" en el
 * aviso y "Secuencia Repetida" en la lista, y la redacción del medio no es algo
 * sobre lo que valga la pena apostar.
 *
 * Combo real del portal, leído el 22/08: 100 Sin Movimiento, 101 Giro Permitido,
 * 102 Semáforo en verde, 103 Secuencia Repetida, 233 Sin dominio u obstruido,
 * 234 Invasión de Senda Peatonal, 235 Dominio Extranjero, 236 Vehículos
 * Oficiales, 237 Motos, 238 Fuera de horario, 239 Condición climática, 240 Fuera
 * de foco, 241 Poda pendiente, 242 Vehículos adelantados.
 */
const MOTIVOS_DE_ANULACION = {
  SIN_MOVIMIENTO: { codigo: "100", raiz: /sin\s*movimiento/i, texto: "Sin Movimiento" },
  GIRO_PERMITIDO: { codigo: "101", raiz: /giro/i, texto: "Giro Permitido" },
  SEMAFORO_VERDE: { codigo: "102", raiz: /verde/i, texto: "Semáforo en verde" },
  REPETIDA: { codigo: "103", raiz: /repetid/i, texto: "Secuencia Repetida" },
  SIN_DOMINIO: { codigo: "233", raiz: /sin\s*dominio|obstru/i, texto: "Sin dominio u obstruido" },
  INVASION_SENDA: { codigo: "234", raiz: /senda/i, texto: "Invasión de Senda Peatonal" },
  DOMINIO_EXTRANJERO: { codigo: "235", raiz: /extranjer/i, texto: "Dominio Extranjero" },
  // `oficial` y no `veh[ií]culo`: el combo tiene tambien un `242 Vehículos
  // adelantados`, y la raiz es lo que confirma que el codigo dice lo que
  // esperamos antes de mandarlo. Un motivo equivocado queda escrito en el
  // expediente.
  VEHICULO_OFICIAL: { codigo: "236", raiz: /oficial/i, texto: "Vehículos Oficiales" },
  MOTOS: { codigo: "237", raiz: /moto/i, texto: "Motos" },
  FUERA_DE_HORARIO: { codigo: "238", raiz: /horario/i, texto: "Fuera de horario" },
  CONDICION_CLIMATICA: { codigo: "239", raiz: /clim/i, texto: "Condición climática" },
  FUERA_DE_FOCO: { codigo: "240", raiz: /foco/i, texto: "Fuera de foco" },
  PODA_PENDIENTE: { codigo: "241", raiz: /poda/i, texto: "Poda pendiente" },
  VEHICULOS_ADELANTADOS: { codigo: "242", raiz: /adelantad/i, texto: "Vehículos adelantados" }
}

/**
 * El orden del menú Anular de la mesa: primero los que una persona usa al
 * revisar un acta preparada —el oficial, la chapa tapada, la moto—, después el
 * resto en el orden del portal.
 */
const MENU_DE_ANULACION = [
  "VEHICULO_OFICIAL", "SIN_DOMINIO", "MOTOS", "SEMAFORO_VERDE", "FUERA_DE_FOCO",
  "VEHICULOS_ADELANTADOS", "SIN_MOVIMIENTO", "GIRO_PERMITIDO", "REPETIDA",
  "DOMINIO_EXTRANJERO", "INVASION_SENDA", "CONDICION_CLIMATICA", "FUERA_DE_HORARIO",
  "PODA_PENDIENTE"
]

function motivosDelMenu() {
  return MENU_DE_ANULACION.map((clave) => ({ clave, texto: MOTIVOS_DE_ANULACION[clave].texto }))
}

/** El código de "Secuencia Repetida". Se conserva: tiene asserts propios. */
const MOTIVO_SECUENCIA_REPETIDA = MOTIVOS_DE_ANULACION.REPETIDA.codigo

/**
 * Si `clave` es uno de los motivos que el bot sabe usar.
 *
 * `hasOwnProperty` y no `MOTIVOS_DE_ANULACION[clave]` a secas: con la búsqueda
 * directa, `"toString"` o `"constructor"` devuelven algo HEREDADO del prototipo
 * que pasa el chequeo de truthiness y después revienta al buscarle `.raiz`. Y
 * reventar ahí es peor que devolver `null`: la excepción escapa DESPUÉS de que
 * `apretarSolo` ya apretó Anular y abrió el diálogo, así que se saltea el
 * `cerrarAnulacion()` que lo cierra y el modal queda tapando la página.
 */
function motivoConocido(clave) {
  return Object.prototype.hasOwnProperty.call(MOTIVOS_DE_ANULACION, clave)
}

/**
 * La opción del combo que corresponde a `clave`, o `null`.
 *
 * Por VALOR primero y confirmando por TEXTO, por lo que dice
 * `MOTIVOS_DE_ANULACION`.
 */
function opcionDeMotivo(select, clave) {
  if (!motivoConocido(clave)) return null
  const motivo = MOTIVOS_DE_ANULACION[clave]
  const opciones = Array.from(select.options || [])
  const porCodigo = opciones.find((o) => o.value === motivo.codigo)
  if (porCodigo && motivo.raiz.test(porCodigo.textContent)) return porCodigo
  return opciones.find((o) => motivo.raiz.test(o.textContent)) || null
}

/** La opción "Secuencia Repetida" del combo de motivos. */
function motivoDeRepetida(select) {
  return opcionDeMotivo(select, "REPETIDA")
}

/**
 * Anula el caso con el motivo `clave` de `MOTIVOS_DE_ANULACION`. Devuelve si
 * llegó a anularlo.
 *
 * ANULAR ES LA ÚNICA ACCIÓN DEL BOT QUE NO SE PUEDE DESHACER SOLA, así que se
 * hace únicamente con un motivo que el bot reconoce y encontró en el combo. Si
 * algo del recorrido no aparece —el botón, el diálogo, la opción— no se
 * improvisa: se devuelve `false` y el que llama cae en `Siguiente`, que no cierra
 * nada.
 *
 * El diálogo es jQuery UI, no bootbox: se cuelga del `.ui-dialog` que contiene a
 * `#tipoDatoAnulacionDialog`, porque el botón Aceptar vive en el `buttonpane`,
 * que es HERMANO del contenido y no descendiente. Anclarlo por `.btn-info` sería
 * anclarlo al color.
 */
async function anularPorMotivo(clave, intentos = 30) {
  const boton = document.querySelector(`#${ID_ANULAR}`)
  if (!boton) return false
  apretarSolo(boton, false)

  for (let i = 0; i < intentos; i++) {
    const abierto = dialogoDeAnulacion()
    if (abierto) {
      const select = abierto.caja.querySelector("#tipoDatoAnulacionSelect")
      const motivo = select && opcionDeMotivo(select, clave)
      if (motivo) {
        select.value = motivo.value
        // El portal es jQuery, que escucha el evento y no la asignación. jQuery
        // engancha eventos nativos, así que este `change` le llega igual.
        select.dispatchEvent(new Event("change", { bubbles: true }))
        await demorar(250)
        // SE VUELVE A LEER DEL DOM. Es la única prueba de que quedó puesto, y sin
        // ella esto ya falló una vez: el motivo se eligió en el instante entre que
        // el nodo aparece y que jQuery UI ABRE el diálogo, y al abrirlo el portal
        // resetea el formulario. El combo volvió a "Sin Movimiento" —el primero de
        // la lista— y el caso se anuló, o casi, con el motivo equivocado.
        if (select.value === motivo.value) {
          const aceptar = abierto.marco.querySelector(SELECTOR_ACEPTAR_ANULACION)
          if (aceptar) {
            apretarSolo(aceptar, false)
            return true
          }
        }
      }
    }
    await demorar(100)
  }

  // NO SE DEJA EL DIÁLOGO ABIERTO. Es modal: tapa la página entera, y con él
  // arriba ni `Siguiente` ni nada del caso siguiente se puede apretar. Que la
  // anulación no salga es recuperable —el caso vuelve a la cola—; dejar la
  // pantalla bloqueada frena al bot para siempre.
  cerrarAnulacion()
  return false
}

/**
 * Anula por secuencia repetida. Lo aprieta el flujo del aviso del portal, cuando
 * el portal contesta que la infracción ya está cargada: `Siguiente` devolvería el
 * caso a la cola y volvería a salir mañana, para volver a chocar contra el mismo
 * duplicado. Anular lo cierra.
 */
async function anularPorRepetida(intentos = 30) {
  return anularPorMotivo("REPETIDA", intentos)
}

/** El botón Aceptar del diálogo de anulación, por su lugar y no por su color. */
const SELECTOR_ACEPTAR_ANULACION = ".ui-dialog-buttonpane button"

/**
 * El diálogo de anulación, sólo si está ABIERTO. `{caja, marco}` o `null`.
 *
 * Que el nodo exista no significa que el diálogo esté abierto: jQuery UI lo deja
 * en el DOM y lo esconde poniéndole `display: none` al marco. Confundir las dos
 * cosas es exactamente el error que hacía elegir el motivo demasiado temprano.
 *
 * `caja` es el contenido —de donde cuelga el combo— y `marco` es el `.ui-dialog`
 * que lo envuelve, donde vive el botón Aceptar: está en el `buttonpane`, que es
 * HERMANO del contenido y no descendiente.
 */
function dialogoDeAnulacion() {
  const caja = document.querySelector("#tipoDatoAnulacionDialog")
  const marco = caja && caja.closest(".ui-dialog")
  if (!marco || (marco.style && marco.style.display === "none")) return null
  return { caja, marco }
}

/** Cierra el diálogo sin anular nada, por la cruz del encabezado. */
function cerrarAnulacion() {
  const abierto = dialogoDeAnulacion()
  const cruz = abierto && abierto.marco.querySelector(".ui-dialog-titlebar-close")
  if (cruz) cruz.click()
  return Boolean(cruz)
}

const demorar = (ms) => new Promise((listo) => setTimeout(listo, ms))


/**
 * Saltea el caso cuando el motor no lo llamó infracción.
 *
 * `Siguiente` no rechaza: devuelve el caso a la cola. Por eso saltear es diferir
 * y no descartar, y por eso esto es aceptable sin que nadie mire: un caso mal
 * salteado vuelve a aparecer.
 *
 * INFRACCIÓN nunca se saltea sola, y tampoco se aprueba sola. Esa la decide una
 * persona, y es la única garantía que queda en pie ahora que el resto del
 * recorrido es automático.
 *
 * Se registra como salteo DEL BOT y no como salteo humano: son cosas distintas.
 * Uno dice que el caso no era obvio para una persona; el otro no dice nada del
 * caso, sólo que el motor no lo llamó infracción.
 */
async function saltearSolo() {
  return apretarSiguiente(true)
}

/**
 * Qué hacer con un caso que el motor mandó anular: la parte que DECIDE, sin DOM.
 *
 * Está separada por el mismo motivo que `desenlaceDelBot`: la decisión vivía
 * repartida entre varias funciones y ahí nació el bug. Acá el bug fue cuál es la
 * fila contra la que se anota — se leía DESPUÉS de que el portal navegó, y para
 * entonces `estado` ya podía ser el del caso siguiente, o `null`.
 *
 * `filaDelCaso` se captura de ESTE estado, antes de apretar nada. `anularSolo`
 * ejecuta el plan y no vuelve a mirar `estado`.
 */
function planDeAnulacion(estadoActual) {
  const clave =
    (estadoActual && estadoActual.veredicto && estadoActual.veredicto.motivo_anulacion) ||
    null
  // La clave se mira ANTES de apretar nada. Abrir el diálogo de la acción
  // irreversible para descubrir después que no conocemos el motivo deja un modal
  // tapando la página a cambio de nada.
  if (!clave || !motivoConocido(clave)) {
    return {
      accion: "SALTEAR",
      aviso: "El motor pidió anular con un motivo que no conozco. Le doy Siguiente."
    }
  }
  return {
    accion: "ANULAR",
    clave,
    filaDelCaso: (estadoActual && estadoActual.fila_id) || null
  }
}

/**
 * Anula el caso con el motivo que dio el motor, y saltea si no pudo.
 *
 * `anularPorMotivo` devuelve `false` cuando falta el botón, el diálogo o la
 * opción. Ahí NO se improvisa: se cae en `Siguiente`, que devuelve el caso a la
 * cola. Que la anulación no salga es recuperable; anular con el motivo equivocado
 * no.
 *
 * `RECHAZADO_BOT` y no un nombre nuevo: `RECHAZADO` es lo que `DESENLACES` ya
 * anota cuando una persona aprieta ese mismo botón, y el sufijo lo pone
 * `nombreDelDesenlace`, que es de donde sale el nombre en los dos caminos.
 *
 * QUE `anularPorMotivo` HAYA DEVUELTO `true` SÓLO PRUEBA QUE SE APRETÓ ACEPTAR,
 * NO QUE EL PORTAL CERRÓ EL CASO. Mismo motivo que en `aprobarSolo`, con las
 * mismas dos consecuencias si no se comprueba: `vigilar` sólo dispara cuando
 * cambia el id del caso y no hay watchdog, así que un portal que no navega deja
 * al bot sentado en este caso para siempre; y anotar sin que haya cerrado deja
 * escrito un desenlace que no ocurrió. Por eso se anota recién después de
 * confirmar que avanzó, con el mismo mecanismo que usa `aprobarSolo`: el id se
 * captura ANTES de apretar nada, y `elCasoAvanzo` lo compara después.
 */
async function anularSolo() {
  const plan = planDeAnulacion(estado)
  if (plan.accion === "SALTEAR") {
    sumarAlResultado(plan.aviso)
    pintar()
    await saltearSolo()
    return
  }
  const idDelCaso = idEvento(miniaturas().map((m) => m.url))
  if (!(await anularPorMotivo(plan.clave))) {
    sumarAlResultado("No pude anularla. Le doy Siguiente.")
    pintar()
    await saltearSolo()
    return
  }
  if (!(await elCasoAvanzo(idDelCaso))) {
    sumarAlResultado("Apreté Aceptar pero el portal no pasó al caso siguiente. Le doy Siguiente.")
    pintar()
    await apretarSiguiente(false)
    return
  }
  // SE ANOTA DIRECTO, sin pasar por `registrarDesenlace`/`destinoDecision`.
  //
  // Esas dos leen el `estado` del módulo, y a esta altura el portal YA navegó:
  // `vigilar` (poll de 300 ms) compite con `elCasoAvanzo` (poll de 200 ms) por
  // notar el mismo cambio. Si gana `vigilar`, `alAparecer()` dejó `estado = null`
  // y `esperandoFilaId = true`, así que el desenlace quedaba pendiente y lo
  // anotaba el `analizar` del caso SIGUIENTE contra la fila del siguiente —que
  // ademas perdía la suya—; y si `alAparecer()` caía justo en el medio, no se
  // anotaba en ningún lado. El único registro de que el bot cerró un expediente
  // sin vuelta era una moneda al aire.
  //
  // Tampoco puede colgar del interceptor de clics, que es como se anota todo lo
  // demás: el clic en `#anularFotoBtn` ocurre ANTES de saber si el motivo estaba
  // en el combo, así que anotaría casos que terminaron en `Siguiente`.
  //
  // Sin fila no se anota nada. Un caso puede llegar acá antes de que el análisis
  // vuelva con su `fila_id`, y guardarlo como pendiente lo escribiría contra la
  // fila del caso siguiente: perder el registro de una anulación es malo, pero
  // escribirla en el expediente de otro es peor.
  if (plan.filaDelCaso) {
    enviarDecision(plan.filaDelCaso, nombreDelDesenlace("RECHAZADO", { porElBot: true }))
  }
}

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

/**
 * Por ID, no por tag.
 *
 * El diseño del portal garantiza los identificadores, no los elementos: en
 * `multas-copilot`, `#aprobar_next_Btn` se castea a `HTMLElement` y no a
 * `HTMLButtonElement`. Con un filtro por tag, un `<a>` o un `<div>` no registra
 * nada y no queda ninguna señal de que dejó de registrar: el modo sombra
 * recolectaría cero y se vería igual que si funcionara.
 */
const SELECTOR_DESENLACES = Object.keys(DESENLACES)
  .map((id) => `#${id}`)
  .join(", ")

/**
 * Adónde va un desenlace: a la fila del registro, a la memoria, o a ningún lado.
 *
 * Es pura para poder probar los tres caminos, que es donde se decide si la
 * medición del modo sombra tiene agujeros.
 */
function destinoDecision(estadoActual, desenlace, puedeLlegarFila) {
  if (estadoActual && estadoActual.fila_id) {
    return { fila_id: estadoActual.fila_id, pendiente: null }
  }
  if (puedeLlegarFila) return { fila_id: null, pendiente: desenlace }
  return { fila_id: null, pendiente: null }
}

function enviarDecision(fila_id, desenlace) {
  // `keepalive` porque estos botones navegan: sin él, el pedido se cancela al
  // irse la página y la decisión se pierde justo en el momento en que ocurre.
  fetch(`${SERVICIO}/decision`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ fila_id, decision_humana: desenlace }),
    keepalive: true
  }).catch((e) => {
    // Tragado en silencio, el modo sombra puede recolectar cero y verse igual
    // que si funcionara. No molesta al operador —su trabajo sigue igual— pero
    // deja rastro de por qué el registro quedó vacío.
    console.warn("triage: no pude registrar la decisión del operador", e)
  })
}

/**
 * Con qué nombre se anota un desenlace en el registro.
 *
 * Lo que decidió el bot va aparte de lo que decidió una persona: contarlos juntos
 * daría una tasa de coincidencia perfecta para siempre, porque el motor se estaría
 * comparando consigo mismo.
 *
 * Y la aprobación PARCIAL —emitió algunas actas de la ráfaga y devolvió el caso a
 * la cola porque quedó algún vehículo sin acta— va aparte de la completa. El caso
 * no quedó resuelto: va a volver a aparecer y una persona lo va a decidir de nuevo
 * sobre una ráfaga que YA tiene actas emitidas. Sin separarla, un caso que emitió
 * 2 de 3 se ve idéntico a uno que emitió las 3, y no hay forma de contar cuántas
 * veces pasa.
 */
function nombreDelDesenlace(desenlace, { porElBot, parcial } = {}) {
  if (!porElBot) return desenlace
  if (parcial && desenlace === "APROBADO") return "APROBADO_PARCIAL_BOT"
  return `${desenlace}_BOT`
}

function registrarDesenlace(desenlace) {
  desenlace = nombreDelDesenlace(desenlace, {
    porElBot: decidiendoSolo,
    parcial: emisionParcial
  })
  const destino = destinoDecision(estado, desenlace, esperandoFilaId)
  desenlacePendiente = destino.pendiente
  if (!destino.fila_id) return
  enviarDecision(destino.fila_id, desenlace)
  // Se borra el `fila_id` y nada más: alcanza para que un segundo clic no vuelva
  // a anotar la misma decisión, y deja el panel mostrando lo que mostraba en vez
  // de vaciarse en la cara del operador.
  estado = { ...estado, fila_id: null }
}

/* ---------------------------------------------------------------------------
 * La mesa de revisión: la abre el asistente cuando el acta queda preparada, y
 * ejecuta lo que la persona decide en ella. Ver extension/mesa.js.
 * ------------------------------------------------------------------------- */

/** Si la mesa corresponde a la ráfaga que está en pantalla ahora. */
function mesaCorrespondeAlCaso(estadoActual, idActual) {
  return Boolean(estadoActual && estadoActual.eventoDeLaMesa &&
    estadoActual.eventoDeLaMesa === idActual)
}

/** El tamaño original de los frames: de la primera miniatura que ya cargó. */
function naturalDeLaRafaga() {
  const img = elementosMiniatura().find((i) => i.naturalWidth > 0)
  return img ? { ancho: img.naturalWidth, alto: img.naturalHeight } : { ancho: 2560, alto: 1440 }
}

/**
 * Abre la mesa sobre la acta que toca, con un mensaje arriba si lo hay.
 *
 * NUNCA sobre otro caso: si el portal ya pasó a otra ráfaga, no se abre. Y si
 * revienta, el acta sigue preparada en el portal como antes de la mesa: el panel
 * lo dice y nada se aprueba por eso.
 *
 * `enviada`: la aprobación de esta acta ya se mandó al portal, y la mesa vuelve
 * sin Aprobar ni Anular (ver `reaperturaSinAvance`). `estadoActual` se inyecta
 * para las pruebas.
 */
function abrirMesaDelActa(mensaje = null, { enviada = false, estadoActual = estado } = {}) {
  if (!MESA_ENCENDIDA || typeof abrirMesa !== "function") return
  const idActual = idEvento(miniaturas().map((m) => m.url))
  if (!mesaCorrespondeAlCaso(estadoActual, idActual)) return
  const actas = actasDelCaso(estadoActual.veredicto)
  const k = estadoActual.actasCargadas || 1
  if (!actas[k - 1]) return
  const avisos = tomarAvisosPendientes()
  try {
    abrirMesa({
      clave: `${idActual}#${k}`,
      veredicto: estadoActual.veredicto,
      acta: actas[k - 1],
      k,
      total: actas.length,
      camara: camaraDelCaso || {},
      natural: naturalDeLaRafaga(),
      motivos: motivosDelMenu(),
      mensaje: [...avisos, mensaje].filter(Boolean).join(" · ") || null,
      enviada,
      recorteFallido: Boolean(estadoActual.recorteFallido)
    }, accionesDeLaMesa())
  } catch (e) {
    // `abrirMesa` pone la capa en la página antes de pintarla: si lo que revienta
    // es la pintada, la capa vacía quedaría tapando el portal. Y lo que había
    // para avisar espera a la próxima mesa.
    if (typeof cerrarMesa === "function") cerrarMesa()
    avisosPendientes.unshift(...avisos)
    console.warn("triage: no pude abrir la mesa de revisión", e)
    sumarAlResultado(`(No pude abrir la mesa de revisión: ${e.message}. Revisá en el portal.)`)
    pintar()
  }
}

/** Lo que la mesa puede hacer, atado al portal real y al servicio. */
function accionesDeLaMesa() {
  return {
    leerFormulario,
    framesDisponibles,
    urlDelFrame: (frame) => {
      const img = miniaturaDelFrame(frame)
      return img ? img.src : null
    },
    leerRecorte,
    escribirFrame: (campo, frame) => escribirFrame(campo, frame),
    escribirDominio: (texto) => escribirDominio(texto),
    regionDeRecorte: (caja) => regionDeRecorte(caja, proporcionDelPreview(), naturalDeLaRafaga()),
    recortar: (frame, caja) => recortarPatente(frame, caja),
    guardarSemaforo: guardarZoomSemaforo,
    hayAvisoDelPortal,
    aprobar: (cambios) => aprobarDesdeLaMesa(cambios),
    anular: (clave, padron) => anularDesdeLaMesa(clave, padron),
    siguiente: siguienteDesdeLaMesa
  }
}

/** Guarda en el servicio dónde está el semáforo de esta cámara. */
async function guardarZoomSemaforo(caja) {
  const urls = miniaturas().map((m) => m.url)
  if (!urls.length) return { ok: false, motivo: "no encontré las fotos del caso" }
  try {
    const r = await fetch(`${SERVICIO}/camara/semaforo`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ url: urls[0], x1: caja[0], y1: caja[1], x2: caja[2], y2: caja[3] })
    })
    if (!r.ok) return { ok: false, motivo: `el servicio respondió ${r.status}` }
    if (camaraDelCaso) camaraDelCaso.zoom_semaforo = caja
    return { ok: true, motivo: null }
  } catch (e) {
    return { ok: false, motivo: `no pude hablar con el servicio (${e.message})` }
  }
}

/**
 * Lo que no se pudo guardar en el servicio y la persona tiene que saber. Lo dice
 * la próxima mesa que se abra: cuando llega la respuesta, la de esa acta ya se
 * cerró y el portal pasó a otra cosa.
 */
let avisosPendientes = []

/** Los avisos que todavía no se mostraron. Al tomarlos se olvidan. */
function tomarAvisosPendientes() {
  return avisosPendientes.splice(0)
}

/** Un POST al servicio con `keepalive`, porque el portal navega. Nunca tira. */
function enviarAlServicio(ruta, cuerpo) {
  return fetch(`${SERVICIO}${ruta}`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify(cuerpo),
    keepalive: true
  }).then(
    (r) => (r.ok ? { ok: true, motivo: null } : { ok: false, motivo: `el servicio respondió ${r.status}` }),
    (e) => ({ ok: false, motivo: `no pude hablar con el servicio: ${e.message}` }))
}

/** Lo que la persona cambió, contra su caso. Si no se guarda, se avisa. */
function enviarCorrecciones(fila_id, acta, cambios) {
  return enviarAlServicio("/correccion", { fila_id, acta, cambios }).then((r) => {
    if (!r.ok) {
      console.warn("triage: no pude anotar las correcciones", r.motivo)
      avisosPendientes.push(`No se anotaron las correcciones de la acta anterior (${r.motivo}).`)
    }
    return r
  })
}

/**
 * Un dominio al padrón de oficiales, decidido por una persona mirando la foto.
 * Si no entra hay que decirlo: la mesa prometió que la próxima vez el bot lo
 * anula solo.
 */
function enviarAlPadron(dominio, nota) {
  return enviarAlServicio("/oficiales", { dominio, nota }).then((r) => {
    if (!r.ok) {
      console.warn("triage: no pude sumar el dominio al padrón", r.motivo)
      avisosPendientes.push(`${dominio} NO entró al padrón de oficiales (${r.motivo}): el bot no lo va a anular solo.`)
    }
    return r
  })
}

/** Si el aviso del portal es el de acta generada. */
function esAvisoDeExito(aviso) {
  return /correctamente/i.test(aviso || "")
}

/**
 * Qué hacer después de que una persona aprobó desde la mesa, según lo que
 * contestó el portal.
 *
 * - Última acta: "repetida" anula como lo haría el bot; si no, se comprueba que
 *   el caso haya avanzado (`COMPROBAR`), que es lo único que prueba que prosperó.
 * - Con actas por delante el caso no avanza —sigue la misma ráfaga—, así que se
 *   mira el aviso: éxito o nada, la acta siguiente; cualquier otra cosa, incluida
 *   "repetida", se le MUESTRA a la persona, que decide.
 */
function destinoTrasAprobar({ aviso, quedanActas }) {
  const texto = aviso || ""
  if (quedanActas) {
    if (esSecuenciaRepetida(texto)) return "MOSTRAR"
    if (texto && !esAvisoDeExito(texto)) return "MOSTRAR"
    return "SIGUIENTE_ACTA"
  }
  return esSecuenciaRepetida(texto) ? "ANULAR_REPETIDA" : "COMPROBAR"
}

/**
 * Con qué vuelve la mesa si una persona aprobó y el portal no pasó al caso
 * siguiente. `enviada` bloquea Aprobar y Anular en esa acta.
 *
 * Si el portal dijo que la generó, o no dijo nada, el acta PUEDE haber salido y
 * el portal estar lento: aprobar otra vez emitiría otra acta al mismo vehículo, y
 * anular cerraría un caso con un acta ya emitida. Solo un aviso que no es de
 * éxito —un error del portal— deja reintentar desde la mesa.
 */
function reaperturaSinAvance(aviso) {
  if (esAvisoDeExito(aviso)) {
    return {
      enviada: true,
      mensaje: `El portal contestó "${aviso}" pero no pasó al caso siguiente. ` +
        "El acta ya salió: no la apruebes de nuevo, seguí desde el portal."
    }
  }
  if (!aviso) {
    return {
      enviada: true,
      mensaje: "El portal no contestó ni pasó al caso siguiente, y el acta puede haber salido. " +
        "Para no emitirla dos veces, seguí desde el portal."
    }
  }
  return { enviada: false, mensaje: `El portal contestó "${aviso}" y no pasó al caso siguiente.` }
}

/** Qué botón apretar, contra qué fila anotar, y qué acta sigue. Puro. */
function planDeAprobacion(estadoActual) {
  const actas = actasDelCaso(estadoActual && estadoActual.veredicto)
  const k = (estadoActual && estadoActual.actasCargadas) || 1
  if (!actas[k - 1]) return null
  const quedanActas = k < actas.length
  return {
    idBoton: quedanActas ? ID_APROBAR_Y_GENERAR_OTRA : ID_APROBAR,
    quedanActas,
    acta: k - 1,
    siguiente: quedanActas ? actas[k] : null,
    fila: (estadoActual && estadoActual.filaDeLaMesa) || null
  }
}

/**
 * Aprueba el acta que está en la mesa: LA DECISIÓN DE UNA PERSONA.
 *
 * Aprieta el botón del portal con un clic directo —no por `apretarSolo`—, así que
 * el escuchador lo anota como `APROBADO` a secas. Después cierra el aviso del
 * portal, que antes cerraba la persona a mano, y sigue según `destinoTrasAprobar`.
 *
 * Una sola a la vez: `aprobandoDesdeLaMesa` es lo que impide que un doble clic
 * emita dos actas. Y si el portal pudo haberla tomado sin pasar al caso
 * siguiente, la mesa vuelve sin Aprobar: ver `reaperturaSinAvance`.
 * `esperarAviso`, `cerrar` y `reabrir` se inyectan para las pruebas.
 */
async function aprobarDesdeLaMesa(cambios = [], {
  estadoActual = estado, esperarAviso = aceptarAviso, cerrar = cerrarTrasAprobar,
  reabrir = abrirMesaDelActa
} = {}) {
  if (aprobandoDesdeLaMesa) return false
  const plan = planDeAprobacion(estadoActual)
  if (!plan) return false
  const boton = document.querySelector(`#${plan.idBoton}`)
  if (!boton) {
    reabrir("No encontré el botón de aprobar del portal. Aprobá desde el portal.")
    return false
  }
  aprobandoDesdeLaMesa = true
  try {
    if (plan.fila && cambios.length) enviarCorrecciones(plan.fila, plan.acta, cambios)
    const idDelCaso = idEvento(miniaturas().map((m) => m.url))
    cerrarMesa()
    boton.click()
    const aviso = await esperarAviso()
    const destino = destinoTrasAprobar({ aviso, quedanActas: plan.quedanActas })
    if (destino === "SIGUIENTE_ACTA") {
      await cargarLaSiguiente(plan.siguiente)
    } else if (destino === "MOSTRAR") {
      reabrir(`El portal contestó "${aviso}". Revisá si el acta se emitió antes de seguir.`)
    } else {
      const { avanzo } = await cerrar({ idDelCaso, repetida: destino === "ANULAR_REPETIDA", porPersona: true })
      if (!avanzo) {
        const { mensaje, enviada } = reaperturaSinAvance(aviso)
        reabrir(mensaje, { enviada })
      }
    }
    return true
  } finally {
    aprobandoDesdeLaMesa = false
  }
}

/**
 * Anula el caso con el motivo que eligió la persona.
 *
 * `anularPorMotivo` es el mismo que usa el bot: busca el motivo por código, lo
 * confirma por texto y no improvisa. Lo que cambia es cómo se anota: `RECHAZADO`
 * a secas, recién cuando el portal pasó al caso siguiente, como `anularSolo`. Y
 * si la persona lo pidió, el dominio entra al padrón, también recién ahí.
 * `anular` y `avanzo` se inyectan para las pruebas.
 */
async function anularDesdeLaMesa(clave, padron, {
  estadoActual = estado, anular = anularPorMotivo, avanzo = elCasoAvanzo
} = {}) {
  if (!motivoConocido(clave)) {
    abrirMesaDelActa(`No conozco el motivo ${clave}. Anulá desde el portal.`)
    return false
  }
  const fila = (estadoActual && estadoActual.filaDeLaMesa) || null
  const acta = ((estadoActual && estadoActual.actasCargadas) || 1) - 1
  const idDelCaso = idEvento(miniaturas().map((m) => m.url))
  cerrarMesa()
  if (!(await anular(clave))) {
    abrirMesaDelActa("No pude anular: el portal no mostró ese motivo en su lista. Anulá desde el portal.")
    return false
  }
  if (!(await avanzo(idDelCaso))) {
    abrirMesaDelActa("Apreté Aceptar pero el portal no pasó al caso siguiente. Revisalo en el portal.")
    return false
  }
  if (fila) {
    enviarDecision(fila, nombreDelDesenlace("RECHAZADO", { porElBot: false }))
    enviarCorrecciones(fila, acta, [{ campo: "anulacion", bot: null, final: clave }])
  }
  if (padron) enviarAlPadron(padron.dominio, padron.nota)
  return true
}

/**
 * Devuelve el caso a la cola. Clic directo, no por `apretarSolo`: el escuchador
 * lo anota como `SALTEADO` de una persona, no del bot.
 */
function siguienteDesdeLaMesa() {
  const boton = document.querySelector(`#${ID_SIGUIENTE}`)
  if (!boton) {
    abrirMesaDelActa("No encontré el botón Siguiente del portal.")
    return false
  }
  cerrarMesa()
  boton.click()
  return true
}

/** Lo que pasa con cada clic en un botón de desenlace del portal: se anota. */
function alClicEnDesenlace(boton) {
  const desenlace = boton && DESENLACES[boton.id]
  if (!desenlace) return
  // Se mira ANTES de registrar: registrar borra el `fila_id` del estado pero
  // no las actas, y lo que decide qué cargar son las actas.
  // Si el clic vino de la mesa, la acta siguiente la carga ella, DESPUÉS de
  // cerrar el aviso del portal. Cargarla acá la escribiría con el aviso encima.
  const siguiente = aprobandoDesdeLaMesa ? null : actaTrasElClic(estado, boton.id)
  // Si la persona decidió en el portal, la mesa de esa acta ya no corresponde:
  // "Volver a la revisión" la mostraría sobre la acta siguiente mientras se carga,
  // o sobre el caso que el portal está por dejar, y su Aprobar emitiría otra acta.
  // Si hay acta siguiente, `cargarLaSiguiente` abre la suya cuando queda lista.
  if (!aprobandoDesdeLaMesa && typeof cerrarMesa === "function") cerrarMesa()
  registrarDesenlace(desenlace)
  if (siguiente) cargarLaSiguiente(siguiente)
}

// Para poder testear las funciones puras con `node --test`. En el navegador esta
// rama no existe (no hay `module`) y el archivo arranca el análisis como siempre.
if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    escaparHtml,
    claseDecision,
    textoPatente,
    destinoDecision,
    htmlBotonCompletar,
    arranque,
    vigia,
    botonDeAprobar,
    desenlaceDelBot,
    actaTrasElClic,
    APRUEBA_SOLO,
    avisaConSonido,
    partituraDeAviso,
    actasDelCaso,
    actaCargable,
    secuenciaDeBotones,
    cargarActa,
    elCasoAvanzo,
    esSecuenciaRepetida,
    motivoDeRepetida,
    anularPorRepetida,
    dialogoDeAnulacion,
    cerrarAnulacion,
    MOTIVO_SECUENCIA_REPETIDA,
    MOTIVOS_DE_ANULACION,
    motivoConocido,
    opcionDeMotivo,
    anularPorMotivo,
    anularSolo,
    planDeAnulacion,
    hayQueTocarElFormulario,
    SELECTOR_CUERPO_AVISO,
    nombreDelDesenlace,
    aceptarAviso,
    ID_SIGUIENTE,
    SELECTOR_ACEPTAR,
    SE_SALTEAN_SOLAS,
    ID_APROBAR,
    ID_APROBAR_Y_GENERAR_OTRA,
    SELECTOR_DESENLACES,
    DESENLACES,
    MESA_ENCENDIDA,
    motivosDelMenu,
    destinoTrasAprobar,
    esAvisoDeExito,
    reaperturaSinAvance,
    mesaTrasCargar,
    enviarCorrecciones,
    enviarAlPadron,
    tomarAvisosPendientes,
    abrirMesaDelActa,
    planDeAprobacion,
    mesaCorrespondeAlCaso,
    aprobarDesdeLaMesa,
    anularDesdeLaMesa,
    siguienteDesdeLaMesa,
    alClicEnDesenlace,
    cerrarTrasAprobar,
    alAparecer
  }
} else {
  document.addEventListener(
    "click",
    (ev) => {
      if (!registrarEsteClick) return
      alClicEnDesenlace(ev.target.closest(SELECTOR_DESENLACES))
    },
    true
  )
  vigilar({ alAparecer, alCargar })
}
