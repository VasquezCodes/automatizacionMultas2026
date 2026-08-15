/**
 * Escalón 1: lee el overlay de la ráfaga que está en pantalla y muestra, por
 * frame, si el semáforo ya estaba en rojo y hacía cuánto.
 *
 * No decide ni completa nada. La elección de foto1 y foto2 sigue siendo tuya;
 * esto sólo evita equivocarse de fase, que es el error caro.
 *
 * Corre dentro de la sesión del navegador, así que no necesita autenticarse: las
 * miniaturas ya están en el DOM y sus URLs traen su propio token SAS.
 */

const SERVICIO = "http://127.0.0.1:8000"

/** Las miniaturas de la ráfaga. El sitio las numera `img-0`, `img-1`, ... */
function miniaturas() {
  return [...document.querySelectorAll('img[id^="img-"]')]
    .map((img) => ({ id: img.id, url: img.src }))
    .filter((m) => m.url && m.url.startsWith("http"))
}

/**
 * Identificador estable del evento, para el registro y el muestreo ciego.
 *
 * Sale del nombre del primer frame sin su token SAS: el token cambia en cada
 * carga de la página, así que incluirlo haría que el mismo evento contara como
 * uno nuevo cada vez y rompería el muestreo de 1 en 10.
 */
function idEvento(urls) {
  if (!urls.length) return null
  try {
    return decodeURIComponent(new URL(urls[0]).pathname)
  } catch {
    return urls[0].split("?")[0]
  }
}

function panel() {
  let caja = document.getElementById("triage-panel")
  if (!caja) {
    caja = document.createElement("div")
    caja.id = "triage-panel"
    document.body.appendChild(caja)
  }
  return caja
}

function mostrar(html) {
  panel().innerHTML = `<div class="triage-cabecera">TIR por frame</div>${html}`
}

function fila(f) {
  const clase = f.en_rojo ? "triage-rojo" : "triage-amarillo"
  const fase = f.en_rojo ? "ROJO" : "amarillo"
  return `<div class="triage-fila ${clase}">
    <span class="triage-idx">${f.indice}</span>
    <span class="triage-tir">${f.tir.toFixed(1)}s</span>
    <span class="triage-fase">${fase}</span>
  </div>`
}

async function leerRafaga() {
  const marcos = miniaturas()
  if (!marcos.length) {
    mostrar(`<div class="triage-aviso">No encontré miniaturas en esta página.</div>`)
    return
  }

  const urls = marcos.map((m) => m.url)
  mostrar(`<div class="triage-aviso">Leyendo ${urls.length} frames…</div>`)

  let datos
  try {
    const respuesta = await fetch(`${SERVICIO}/rafaga`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ evento_id: idEvento(urls), urls })
    })
    if (!respuesta.ok) throw new Error(`el servicio respondió ${respuesta.status}`)
    datos = await respuesta.json()
  } catch (e) {
    // El caso normal es que el servicio local no esté levantado. Decirlo con esas
    // palabras ahorra buscar el problema en la extensión, que es donde no está.
    mostrar(`<div class="triage-aviso triage-error">
      No pude hablar con el servicio local (${e.message}).<br>
      Levantalo con <code>uv run uvicorn triage.__main__:app</code>.
    </div>`)
    return
  }

  if (datos.multicarril) {
    mostrar(`<div class="triage-aviso">La ráfaga mezcla dos carriles. Se saltea.</div>`)
    return
  }
  if (datos.error) {
    mostrar(`<div class="triage-aviso triage-error">${datos.error}</div>`)
    return
  }

  const sinLeer = urls.length - datos.frames.length
  const encabezado =
    datos.primer_frame_rojo === null
      ? `<div class="triage-aviso">Ningún frame con el rojo iniciado.</div>`
      : `<div class="triage-aviso">Primer frame en rojo: <b>${datos.primer_frame_rojo}</b></div>`
  const pie = sinLeer
    ? `<div class="triage-aviso">${sinLeer} frame(s) sin determinar: revisalos a ojo.</div>`
    : ""

  mostrar(encabezado + datos.frames.map(fila).join("") + pie)
}

function boton() {
  const b = document.createElement("button")
  b.id = "triage-boton"
  b.textContent = "Leer ráfaga"
  // A pedido, no automático: la página carga las miniaturas de a poco y disparar
  // solo llenaría el servicio de lecturas a medio cargar.
  b.addEventListener("click", leerRafaga)
  document.body.appendChild(b)
}

boton()
