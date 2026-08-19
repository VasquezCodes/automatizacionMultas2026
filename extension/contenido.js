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

// Un frame de ráfaga se reconoce por su NOMBRE DE ARCHIVO, que termina en el
// índice y la letra de carril: `..._025B.jpg`. Es el mismo patrón con el que se
// eligen las opciones del formulario.
const ARCHIVO_DE_FRAME = /_\d+[A-Z]?\.jpg(\?|$)/i

/**
 * Las miniaturas de la ráfaga.
 *
 * Se buscaban sólo por `id^="img-"`, y hay pantallas donde eso no encuentra
 * nada: en un caso de dos carriles las imágenes cuelgan de `#contentA` y
 * `#contentB` con otra numeración, y el asistente se quedaba sin ver la ráfaga.
 * Y como el panel se crea recién cuando el vigía detecta una, no aparecía nada en
 * pantalla — ni el panel, ni un aviso: el operador veía la herramienta muerta sin
 * ninguna pista.
 *
 * Se sigue prefiriendo el `id`, que es lo más específico, y si no da nada se cae
 * al nombre de archivo. Eso es lo que de verdad identifica un frame, y no depende
 * de cómo el portal numere los elementos.
 */
function miniaturas() {
  return elementosMiniatura()
    .map((img) => ({ id: img.id, url: img.src }))
    .filter((m) => m.url && m.url.startsWith("http"))
}

/**
 * Los elementos `<img>` de la ráfaga.
 *
 * Es la ÚNICA definición de "cuáles son las fotos de este caso". Estuvo duplicada
 * —`miniaturas()` con el respaldo por nombre de archivo y `miniaturaDelFrame()`
 * sólo por id— y el resultado fue que el análisis encontraba la ráfaga y el
 * recorte no: "no encontré la miniatura del frame 7" sobre un caso que se había
 * llenado bien.
 */
function elementosMiniatura() {
  const conId = [...document.querySelectorAll('img[id^="img-"]')]
  if (conId.length) return conId
  return [...document.querySelectorAll("img")].filter((img) =>
    ARCHIVO_DE_FRAME.test(img.src || "")
  )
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
      Levantalo con <code>uv run python -m triage</code>.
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

/* ---------------------------------------------------------------------------
 * Calibración de la línea de detención
 *
 * Dos clics por cámara, una sola vez. Sin esto el escalón 2 no puede decidir
 * dónde cruzó el vehículo y todo va a revisión.
 *
 * Los clics NO se toman sobre la imagen del sitio: ahí está Jcrop encima y se
 * los queda. Se abre una copia propia sobre un canvas, que además deja dibujar
 * la línea mientras se marca — en algo que termina en una multa, conviene ver
 * qué se está definiendo antes de guardarlo.
 * ------------------------------------------------------------------------- */

function cargarImagen(url) {
  return new Promise((ok, falla) => {
    const img = new Image()
    // Sin `crossOrigin`: sólo se dibuja, nunca se leen los píxeles, así que el
    // lienzo contaminado no molesta y se evita pedir CORS al blob storage.
    img.onload = () => ok(img)
    img.onerror = () => falla(new Error("no se pudo cargar la imagen"))
    img.src = url
  })
}

/**
 * Pide los clics de la línea de detención y la salida, y guarda la cámara.
 *
 * Devuelve `true` si quedó guardada. El asistente encadena el análisis con eso:
 * calibrar es el paso que hace que el análisis exista, así que quien lo llama
 * necesita saber si ocurrió y no solo dispararlo.
 */
async function calibrar(url) {
  let img
  try {
    img = await cargarImagen(url)
  } catch (e) {
    mostrar(`<div class="triage-aviso triage-error">${e.message}</div>`)
    return false
  }

  let avisar
  const guardada = new Promise((resolver) => { avisar = resolver })

  const fondo = document.createElement("div")
  fondo.id = "triage-modal"
  const lienzo = document.createElement("canvas")
  const ayuda = document.createElement("div")
  ayuda.className = "triage-ayuda"
  const acciones = document.createElement("div")
  acciones.className = "triage-acciones"

  // La imagen se escala para entrar en pantalla, así que los clics están en
  // píxeles de pantalla y el servicio espera píxeles de la imagen original.
  // Guardar la escala equivocada calibraría la línea en el lugar equivocado.
  const escala = Math.min(
    (window.innerWidth * 0.9) / img.naturalWidth,
    (window.innerHeight * 0.8) / img.naturalHeight,
    1
  )
  lienzo.width = Math.round(img.naturalWidth * escala)
  lienzo.height = Math.round(img.naturalHeight * escala)
  const ctx = lienzo.getContext("2d")

  // Los dos primeros clics son la línea DESDE, por donde el vehículo entra a la
  // senda. Del tercero en adelante se arma la POLILÍNEA de salida: cada clic la
  // continúa desde el anterior. Va encadenada y no en tramos sueltos para que no
  // quede una cuña entre dos por donde un vehículo salga sin cruzar ninguno.
  const CYAN = "#22d3ee"
  const NARANJA = "#fb923c"
  const puntos = []

  function tramo(a, b, color) {
    ctx.beginPath()
    ctx.moveTo(puntos[a].x, puntos[a].y)
    ctx.lineTo(puntos[b].x, puntos[b].y)
    ctx.strokeStyle = color
    ctx.stroke()
  }

  function textoAyuda() {
    const n = puntos.length
    if (n === 0) return "Marcá el primer extremo de la línea de detención"
    if (n === 1) return "Marcá el otro extremo"
    if (n === 2) return "Ahora la SALIDA: dónde arranca el borde lejano de la bocacalle"
    if (n === 3) return "Marcá el otro extremo del borde lejano"
    return (
      `Salida con ${n - 3} tramo(s). Seguí clickeando para agregar más ` +
      `(por ejemplo bajando por el cordón, para el que dobla) o guardá.`
    )
  }

  function repintar() {
    ctx.drawImage(img, 0, 0, lienzo.width, lienzo.height)
    ctx.lineWidth = 2
    if (puntos.length > 1) tramo(0, 1, CYAN)
    for (let k = 3; k < puntos.length; k++) tramo(k - 1, k, NARANJA)
    puntos.forEach((p, k) => {
      ctx.beginPath()
      ctx.arc(p.x, p.y, 5, 0, Math.PI * 2)
      ctx.fillStyle = k < 2 ? CYAN : NARANJA
      ctx.fill()
    })
    ayuda.textContent = textoAyuda()
  }

  lienzo.addEventListener("click", (ev) => {
    const caja = lienzo.getBoundingClientRect()
    puntos.push({ x: ev.clientX - caja.left, y: ev.clientY - caja.top })
    repintar()
  })

  const guardar = document.createElement("button")
  guardar.textContent = "Guardar línea"
  guardar.addEventListener("click", async () => {
    if (puntos.length < 4) {
      ayuda.textContent =
        "Faltan marcas: dos clics para la DESDE y al menos dos para la salida"
      return
    }
    const aOriginal = (v) => Math.round(v / escala)
    try {
      const r = await fetch(`${SERVICIO}/calibrar`, {
        method: "POST",
        headers: { "content-type": "application/json" },
        body: JSON.stringify({
          url,
          x1: aOriginal(puntos[0].x),
          y1: aOriginal(puntos[0].y),
          x2: aOriginal(puntos[1].x),
          y2: aOriginal(puntos[1].y),
          salida: puntos.slice(2).map((p) => [aOriginal(p.x), aOriginal(p.y)])
        })
      })
      if (!r.ok) throw new Error(`el servicio respondió ${r.status}`)
      const datos = await r.json()
      fondo.remove()
      mostrar(`<div class="triage-aviso">Cámara <b>${datos.clave}</b> calibrada.</div>`)
      avisar(true)
    } catch (e) {
      ayuda.textContent = `No se pudo guardar: ${e.message}`
    }
  })

  // Los clics ya no se reinician solos al completar una línea, porque la salida
  // no tiene una cantidad fija de puntos. Hace falta una forma de empezar de nuevo.
  const rehacer = document.createElement("button")
  rehacer.textContent = "Volver a marcar"
  rehacer.addEventListener("click", () => {
    puntos.length = 0
    repintar()
  })

  const cancelar = document.createElement("button")
  cancelar.textContent = "Cancelar"
  cancelar.addEventListener("click", () => {
    fondo.remove()
    avisar(false)
  })

  acciones.append(guardar, rehacer, cancelar)
  fondo.append(lienzo, ayuda, acciones)
  document.body.appendChild(fondo)
  repintar()
  return guardada
}

async function calibrarActual() {
  const marcos = miniaturas()
  if (!marcos.length) {
    mostrar(`<div class="triage-aviso">No encontré miniaturas en esta página.</div>`)
    return
  }
  await calibrar(marcos[0].url)
}

function botonCalibrar() {
  const b = document.createElement("button")
  b.id = "triage-boton-calibrar"
  b.textContent = "Calibrar línea"
  b.title = "Marca la línea de detención de esta cámara. Se hace una sola vez."
  b.addEventListener("click", calibrarActual)
  document.body.appendChild(b)
}

botonCalibrar()
