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
  const caja = document.getElementById("triage-asistente")
  if (caja) caja.classList.remove("triage-abierto")
  pintar()

  chequeoCamara = (async () => {
    const urls = miniaturas().map((m) => m.url)
    if (!urls.length) return
    const decision = arranque(await consultarCamara(urls[0]))
    if (mio !== generacion || decision.accion !== "calibrar") return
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
  completarSolo()
}

function claseDecision(decision) {
  if (decision === "INFRACCION") return "triage-rojo"
  if (decision === "REVISION") return "triage-revision"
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
 * su opinión. Llenarle el formulario sería contaminarla igual.
 */
async function completarSolo() {
  if (!estado || estado.ciego || !estado.veredicto || completando) return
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
  await recortarSolo()
  // El acta esta completa cuando se escribieron los seis campos Y se recorto la
  // patente. Las dos cosas hacen falta: el portal revienta al enviar sin recorte,
  // y un campo vacio emite un acta rota.
  if (estado) {
    estado = { ...estado, actaCompleta: !!estado.camposCompletos && !!estado.recorteHecho }
  }
  pintar()

  // Lo ultimo, porque los dos navegan: todo lo que haya que hacer sobre este caso
  // tiene que estar hecho antes.
  if (!(await aprobarSolo())) await saltearSolo()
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
 * dice por qué. Un caso CIEGO no se toca, igual que con el llenado.
 */
async function recortarSolo() {
  if (!estado || estado.ciego || !estado.veredicto) return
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

/** Aprieta un botón del portal marcando que el desenlace lo decidió el asistente. */
function apretarSolo(boton) {
  decidiendoSolo = true
  try {
    boton.click()
  } finally {
    decidiendoSolo = false
  }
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
async function aprobarSolo() {
  if (!estado || estado.ciego || !estado.veredicto) return false
  if (estado.veredicto.decision !== "INFRACCION") return false
  if (!estado.actaCompleta) return false

  const boton =
    document.querySelector("#aprobar_next_Btn") ||
    document.querySelector("#aprobarBtn")
  if (!boton) return false
  apretarSolo(boton)
  return true
}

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
  if (!estado || estado.ciego || !estado.veredicto) return
  if (!SE_SALTEAN_SOLAS.has(estado.veredicto.decision)) return
  const boton = document.querySelector("#siguienteBtn")
  if (!boton) return

  apretarSolo(boton)
}

/**
 * Qué hizo el operador. Es lo que alimenta la métrica: sin esto, el muestreo
 * ciego no mide nada.
 *
 * Son TRES desenlaces, no dos. `Siguiente` no rechaza: saltea, y saltear no es
 * decidir. Guardarlo como si lo fuera contaría cada salteo como un desacuerdo del
 * motor y hundiría la tasa de aciertos sobre un número falso.
 */
// Las decisiones que el asistente saltea solo. INFRACCION no esta: esa la aprueba
// una persona, que es la garantia que sostiene todo lo demas.
const SE_SALTEAN_SOLAS = new Set(["REVISION", "NO_INFRACCION"])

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

function registrarDesenlace(desenlace) {
  if (decidiendoSolo) desenlace = `${desenlace}_BOT`
  const destino = destinoDecision(estado, desenlace, esperandoFilaId)
  desenlacePendiente = destino.pendiente
  if (!destino.fila_id) return
  enviarDecision(destino.fila_id, desenlace)
  // Se borra el `fila_id` y nada más: alcanza para que un segundo clic no vuelva
  // a anotar la misma decisión, y deja el panel mostrando lo que mostraba en vez
  // de vaciarse en la cara del operador.
  estado = { ...estado, fila_id: null }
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
    SELECTOR_DESENLACES,
    DESENLACES
  }
} else {
  document.addEventListener(
    "click",
    (ev) => {
      const boton = ev.target.closest(SELECTOR_DESENLACES)
      const desenlace = boton && DESENLACES[boton.id]
      if (!desenlace) return
      registrarDesenlace(desenlace)
    },
    true
  )
  vigilar({ alAparecer, alCargar })
}
