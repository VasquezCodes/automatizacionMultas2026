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
