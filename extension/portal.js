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

/** Decide si el campo camara debe reportarse como escrito o faltante. */
function decidirCamara(valorFormulario, elementoExiste) {
  if (!elementoExiste) {
    return { escrito: null, faltante: "camara (elemento no encontrado)" }
  }
  if (valorFormulario === null || valorFormulario === undefined) {
    return { escrito: null, faltante: "camara" }
  }
  return { escrito: "camara", faltante: null }
}

/** Decide si el campo dominio debe reportarse como escrito o faltante.
 *
 * Sin este `else` el campo se omitía en silencio, y `formulario.dominio` viene
 * `null` en TODA revisión con evidencia: el panel decía "Completé camara,
 * foto1=4, foto2=9…" sin mencionar que el campo que identifica a quién se multa
 * había quedado vacío.
 */
function decidirDominio(valorFormulario, elementoExiste) {
  if (!elementoExiste) {
    return { escrito: null, faltante: "dominio (elemento no encontrado)" }
  }
  if (!valorFormulario) {
    return { escrito: null, faltante: "dominio (el motor no leyó la patente)" }
  }
  return { escrito: "dominio", faltante: null }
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

/** Avisa cuando el navegador reemplaza las opciones de un desplegable.
 *
 * Es la única forma de distinguir "el portal repobló" de "las opciones estaban
 * ahí desde antes": la lista puede quedar idéntica —mismo evento, misma cámara,
 * segundo clic del botón— y aun así haber sido reemplazada.
 */
function observarRepoblado(select, alCambiar) {
  const observador = new MutationObserver(alCambiar)
  observador.observe(select, { childList: true })
  return () => observador.disconnect()
}

/**
 * Espera a que el portal repueble el desplegable de frames tras fijar la cámara.
 *
 * Devuelve `{ recargo }`: si la recarga OCURRIÓ, no si hay opciones. Mirar sólo
 * las opciones da un falso positivo cuando siguen ahí las del llenado anterior.
 *
 * El dato es informativo y NO decide si se escribe. Se probó a la inversa —no
 * escribir hasta ver la recarga— y en una cámara real del portal la recarga no
 * ocurre nunca: los desplegables ya vienen poblados, así que los cuatro frames
 * quedaban sin escribir y el panel reportaba "el portal no repobló los frames de
 * esta cámara" en los cuatro. La herramienta se volvía inútil justo en lo que más
 * sirve. Lo que sí protege de escribir sobre opciones condenadas es releer los
 * campos después, en `sobrevivieron`.
 *
 * `observar` y `demorar` se inyectan para poder probar esto sin un navegador.
 */
function esperarOpciones({
  select,
  intentos = 10,
  espera = 500,
  observar = observarRepoblado,
  demorar = setTimeout
} = {}) {
  const sel = select !== undefined ? select : document.querySelector(CAMPOS.foto2)
  if (!sel) {
    return Promise.resolve({
      recargo: false,
      motivo: "no encontré el desplegable de frames"
    })
  }
  return new Promise((listo) => {
    let repoblado = false
    const cortar = observar(sel, () => (repoblado = true))
    const terminar = (resultado) => {
      cortar()
      listo(resultado)
    }
    const mirar = (quedan) => {
      if (repoblado && sel.options.length > 1) {
        return terminar({ recargo: true, motivo: null })
      }
      if (quedan <= 0) {
        return terminar({ recargo: false, motivo: null })
      }
      demorar(() => mirar(quedan - 1), espera)
    }
    mirar(intentos)
  })
}

/**
 * Los dos puntos del arrastre, en coordenadas de PANTALLA.
 *
 * El motor da el recuadro de la chapa en píxeles del cuadro original —2560x1440—
 * y la miniatura se muestra a unos 570 px de ancho. Arrastrar con las
 * coordenadas del original pondría el recuadro cinco veces más lejos de donde va.
 * Es el mismo error que ya se cometió una vez con la línea de detención, y por eso
 * la escala se calcula por eje: nada garantiza que el portal escale igual el
 * ancho y el alto.
 */
function puntosDelArrastre(caja, natural, recuadro) {
  const [x1, y1, x2, y2] = recuadro
  const ex = caja.width / natural.ancho
  const ey = caja.height / natural.alto
  return {
    desde: { x: caja.left + x1 * ex, y: caja.top + y1 * ey },
    hasta: { x: caja.left + x2 * ex, y: caja.top + y2 * ey }
  }
}

/** La miniatura que corresponde a ese índice de ráfaga. */
function miniaturaDelFrame(indice) {
  return (
    [...document.querySelectorAll('img[id^="img-"]')].find(
      (img) => indiceDeOpcion(img.src) === indice
    ) || null
  )
}

/**
 * Reproduce el gesto del operador: apretar, mover, soltar.
 *
 * Se simulan eventos en vez de llamar a la librería de recorte del portal, porque
 * no hace falta saber cuál es: el gesto es el mismo que hace una persona y lo
 * entiende cualquiera de ellas. Pero hay que imitarlo con cuidado, porque tres
 * detalles hacen la diferencia entre que funcione y que no pase nada:
 *
 * - **Dónde se aprieta.** Estas librerías suelen tapar la imagen con un div
 *   transparente que es el que escucha; disparar sobre el `<img>` no le llega,
 *   porque un evento en un elemento no alcanza a un hermano que está encima. Por
 *   eso el `mousedown` va sobre lo que realmente está en ese punto de la pantalla.
 * - **Dónde se mueve y se suelta.** Una vez apretado, casi todas siguen el
 *   arrastre en `document` y no en el elemento, para no perderlo si el mouse se
 *   sale. Por eso el resto va ahí.
 * - **Qué se dispara.** Las viejas escuchan eventos de mouse y las nuevas de
 *   puntero. Se mandan los dos: la que no entienda uno ignora ese y usa el otro.
 *
 * El movimiento intermedio no es adorno: varias sólo empiezan a dibujar la
 * selección después del primer `move`, y sin él el arrastre queda como un clic.
 */
function arrastrar(_elemento, desde, hasta) {
  const medio = { x: (desde.x + hasta.x) / 2, y: (desde.y + hasta.y) / 2 }
  const bajo = document.elementFromPoint(desde.x, desde.y)
  if (!bajo) return false

  const emitir = (destino, tipos, punto, botones) => {
    for (const tipo of tipos) {
      const opciones = {
        bubbles: true,
        cancelable: true,
        view: window,
        clientX: Math.round(punto.x),
        clientY: Math.round(punto.y),
        button: 0,
        buttons: botones
      }
      destino.dispatchEvent(
        tipo.startsWith("pointer")
          ? new PointerEvent(tipo, { ...opciones, pointerId: 1,
                                     pointerType: "mouse", isPrimary: true })
          : new MouseEvent(tipo, opciones)
      )
    }
  }

  emitir(bajo, ["pointerdown", "mousedown"], desde, 1)
  emitir(document, ["pointermove", "mousemove"], medio, 1)
  emitir(document, ["pointermove", "mousemove"], hasta, 1)
  emitir(document, ["pointerup", "mouseup"], hasta, 0)
  return true
}

/**
 * Qué hay bajo el punto donde habría que apretar, y qué librerías de recorte
 * están cargadas. Es para diagnosticar desde la consola cuando el recorte no
 * aparece: sin saber quién escucha, imitar el gesto es adivinar.
 */
function diagnosticoRecorte(indice) {
  const img = miniaturaDelFrame(indice)
  if (!img) return { error: `no encontré la miniatura del frame ${indice}` }
  const caja = img.getBoundingClientRect()
  const centro = { x: caja.left + caja.width / 2, y: caja.top + caja.height / 2 }
  const bajo = document.elementFromPoint(centro.x, centro.y)
  const jq = window.jQuery || window.$
  return {
    miniatura: { id: img.id, natural: [img.naturalWidth, img.naturalHeight],
                 mostrada: [Math.round(caja.width), Math.round(caja.height)] },
    encima: bajo
      ? { tag: bajo.tagName, id: bajo.id, clases: bajo.className,
          html: bajo.outerHTML.slice(0, 300) }
      : null,
    librerias: {
      jquery: jq ? (jq.fn && jq.fn.jquery) || true : false,
      imgAreaSelect: !!(jq && jq.fn && jq.fn.imgAreaSelect),
      Jcrop: !!(jq && jq.fn && jq.fn.Jcrop),
      Cropper: typeof window.Cropper !== "undefined"
    }
  }
}

// Cuanto mas ancha que la chapa tiene que ser la region recortada. El recorte del
// operador, medido sobre uno real: chapa de ~70 px de ancho dentro de una region
// de 420. Mandar la chapa pelada daria un acta con un zoom brutal donde no se ve
// nada mas que las letras deformadas, y el sentido de esa foto es que se
// reconozca el vehiculo, no solo el numero.
VECES_LA_CHAPA = 6
ANCHO_MINIMO_REGION = 360

/**
 * Cómo hay que dejar el `#preview` para que muestre la chapa recortada.
 *
 * El portal no guarda el recorte como un recuadro: lo expresa como la imagen
 * agrandada y corrida con márgenes negativos dentro de una ventana con
 * `overflow:hidden`. Medido sobre un recorte manual real —ventana de 376x350,
 * `width:2294px; height:1343px; margin-left:-1251px; margin-top:-983px` sobre una
 * imagen de 2560x1440— la cuenta es directa: la escala de cada eje es el tamaño
 * de la ventana sobre el de la región elegida, y el margen es la esquina de esa
 * región llevada a la escala nueva.
 *
 * La región se arma centrada en la chapa, con la proporción de la ventana y
 * varias veces su ancho, y después se corre hacia adentro si se salió del cuadro.
 * Correrla es mejor que achicarla: mantiene el mismo nivel de zoom en las chapas
 * que caen contra un borde, que son las de los vehículos más cercanos.
 */
function encuadreDelPreview(recuadro, ventana, natural) {
  const [x1, y1, x2, y2] = recuadro
  const proporcion = ventana.alto / ventana.ancho

  let ancho = Math.max((x2 - x1) * VECES_LA_CHAPA, ANCHO_MINIMO_REGION)
  ancho = Math.min(ancho, natural.ancho)
  let alto = Math.min(ancho * proporcion, natural.alto)
  ancho = Math.min(ancho, alto / proporcion)

  const cx = (x1 + x2) / 2
  const cy = (y1 + y2) / 2
  const rx = Math.min(Math.max(cx - ancho / 2, 0), natural.ancho - ancho)
  const ry = Math.min(Math.max(cy - alto / 2, 0), natural.alto - alto)

  const ex = ventana.ancho / ancho
  const ey = ventana.alto / alto
  return {
    width: Math.round(natural.ancho * ex),
    height: Math.round(natural.alto * ey),
    marginLeft: -Math.round(rx * ex),
    marginTop: -Math.round(ry * ey),
    region: [Math.round(rx), Math.round(ry),
             Math.round(rx + ancho), Math.round(ry + alto)]
  }
}

/**
 * Deja el `#preview` mostrando la chapa, como si el operador hubiera arrastrado.
 *
 * Se descubrió midiendo dos veces: al recortar a mano NO cambia ningún campo del
 * formulario, y tampoco sale ninguna petición al servidor. El recorte vive en
 * este elemento y se lee al aprobar, así que acá es donde hay que escribirlo.
 *
 * NO se toca el `src`. El preview muestra el frame que el operador eligió, y
 * cambiárselo desde acá cambiaría cuál es la foto del acta sin que él lo pida —
 * y si el backend recorta la imagen que este elemento referencia, sería recortar
 * la foto equivocada. Cuando el frame que hay no es el que se pide, se dice y se
 * deja que el operador haga el clic.
 */
function recortarEnPreview(indice, recuadro) {
  const img = document.getElementById("preview")
  const caja = document.getElementById("previewContainer")
  if (!img || !caja) return { ok: false, motivo: "no encontré el preview" }

  const enPantalla = indiceDeOpcion(img.src || "")
  if (enPantalla !== null && enPantalla !== indice) {
    return {
      ok: false,
      motivo: `el preview quedó en el frame ${enPantalla} y no en el ${indice}`
    }
  }
  // El tamaño original sale del PREVIEW y no de la miniatura: la miniatura puede
  // estar sin cargar si quedó fuera de la vista, y ahí `naturalWidth` es 0 y la
  // cuenta del recorte se va a cero. El preview, en cambio, es la imagen que se
  // va a recortar, así que es la medida que corresponde.
  const natural = { ancho: img.naturalWidth, alto: img.naturalHeight }
  if (!natural.ancho || !natural.alto) {
    return { ok: false, motivo: "el preview todavía no cargó la imagen" }
  }

  const ventana = {
    ancho: caja.clientWidth || caja.getBoundingClientRect().width,
    alto: caja.clientHeight || caja.getBoundingClientRect().height
  }
  if (!ventana.ancho || !ventana.alto) {
    return { ok: false, motivo: "el preview todavía no tiene tamaño" }
  }

  const e = encuadreDelPreview(recuadro, ventana, natural)
  img.style.width = `${e.width}px`
  img.style.height = `${e.height}px`
  img.style.marginLeft = `${e.marginLeft}px`
  img.style.marginTop = `${e.marginTop}px`
  return { ok: true, region: e.region }
}

// Se carga una sola vez. `puente.js` corre EN la pagina, donde jQuery existe;
// este archivo corre en el mundo aislado de la extension, donde no.
let puenteCargado = false

function cargarPuente() {
  if (puenteCargado) return
  puenteCargado = true
  const s = document.createElement("script")
  s.src = chrome.runtime.getURL("puente.js")
  s.onload = () => s.remove()
  ;(document.head || document.documentElement).appendChild(s)
}

/**
 * Le pide a Jcrop la selección, a través del puente.
 *
 * Resuelve `null` si el puente no contesta a tiempo: puede no haber cargado, o
 * la página puede no tener Jcrop en esa miniatura. El llamador cae al gesto.
 */
function pedirAJcrop(id, recuadro, espera = 600) {
  cargarPuente()
  return new Promise((listo) => {
    const vencimiento = setTimeout(() => {
      window.removeEventListener("triage-recorte-hecho", alContestar)
      listo(null)
    }, espera)
    function alContestar(ev) {
      clearTimeout(vencimiento)
      window.removeEventListener("triage-recorte-hecho", alContestar)
      listo(ev.detail)
    }
    window.addEventListener("triage-recorte-hecho", alContestar)
    window.dispatchEvent(
      new CustomEvent("triage-recorte-pedido", { detail: { id, recuadro } })
    )
  })
}

/**
 * Deja el preview mostrando ese frame, con el mismo clic que hace el operador.
 *
 * El preview se carga al hacer clic en la miniatura. Hacerlo desde acá es la
 * misma acción que hace una persona sobre la misma pantalla —no le fabrica nada
 * al backend, que es donde estaría el problema— y sin eso el recorte automático
 * no sirve de nada: obligaba a un clic manual antes de cada uno.
 *
 * Se espera a que la imagen esté REALMENTE cargada y no sólo asignada: el
 * recorte se calcula con su tamaño original, y con la imagen a medio cargar ese
 * tamaño es cero y el encuadre sale en cualquier lado.
 */
function abrirEnPreview(img, indice, { intentos = 30, espera = 100 } = {}) {
  const preview = document.getElementById("preview")
  if (!preview) return Promise.resolve({ ok: false, motivo: "no encontré el preview" })

  const yaEsta = () =>
    indiceDeOpcion(preview.src || "") === indice &&
    preview.complete &&
    preview.naturalWidth > 0

  if (yaEsta()) return Promise.resolve({ ok: true })

  // El clic va sobre el ancla que envuelve a la miniatura, que es lo que el
  // portal engancha; si no hay ancla, sobre la imagen misma.
  ;(img.closest("a") || img).click()

  return new Promise((listo) => {
    const mirar = (quedan) => {
      if (yaEsta()) return listo({ ok: true })
      if (quedan <= 0) {
        return listo({
          ok: false,
          motivo: `el preview no llegó a mostrar el frame ${indice}`
        })
      }
      setTimeout(() => mirar(quedan - 1), espera)
    }
    mirar(intentos)
  })
}

/**
 * Marca el recuadro de la chapa sobre la miniatura de ese frame.
 *
 * `recuadro` viene del motor en píxeles del cuadro original: es la misma ventana
 * con la que recortó la chapa para leerla.
 *
 * Se intenta primero por la API de Jcrop, que es la librería que usa el portal:
 * ahí la selección se pide con coordenadas exactas y no depende de que la
 * miniatura esté a la vista ni de acertarle al elemento que escucha. Si eso no
 * sale —otra versión, otra librería, el puente sin cargar— se cae al gesto, que
 * es lo mismo que hace una persona.
 */
async function recortarPatente(indice, recuadro) {
  const img = miniaturaDelFrame(indice)
  if (!img) {
    return { ok: false, motivo: `no encontré la miniatura del frame ${indice}` }
  }
  const abierto = await abrirEnPreview(img, indice)
  if (!abierto.ok) return abierto

  // El preview es donde vive el recorte: se midio dos veces, ni cambia un campo
  // del formulario ni sale una peticion al servidor cuando se recorta a mano.
  // Jcrop quedo atras porque en esta pantalla no esta iniciado sobre nada -cero
  // `.jcrop-holder`, cero `.jcrop-tracker`, ninguna imagen con su API-.
  const enPreview = recortarEnPreview(indice, recuadro)
  if (enPreview.ok) {
    return { ok: true, motivo: null, via: "preview", region: enPreview.region }
  }
  if (enPreview.motivo) return enPreview

  const porApi = await pedirAJcrop(img.id, recuadro)
  if (porApi && porApi.ok) return { ok: true, motivo: null, via: porApi.via }

  // El gesto necesita la miniatura a la vista: `elementFromPoint` no devuelve
  // nada de lo que esta fuera de la pantalla, y sin eso no hay donde apretar.
  img.scrollIntoView({ block: "center" })
  const caja = img.getBoundingClientRect()
  if (!img.naturalWidth || !caja.width) {
    return { ok: false, motivo: "la miniatura todavía no terminó de cargar" }
  }
  const { desde, hasta } = puntosDelArrastre(
    img.getBoundingClientRect(),
    { ancho: img.naturalWidth, alto: img.naturalHeight },
    recuadro
  )
  if (!arrastrar(img, desde, hasta)) {
    const porque = porApi && porApi.motivo ? ` (Jcrop: ${porApi.motivo})` : ""
    return { ok: false, motivo: `no hay nada en pantalla donde apretar${porque}` }
  }
  return { ok: true, motivo: null, via: "gesto" }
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
  const resultadoCamara = decidirCamara(formulario.camara, !!camara)
  if (resultadoCamara.escrito) {
    asignar(camara, formulario.camara)
    // Se le da tiempo al portal por si repuebla, pero no se espera de brazos
    // cruzados a que ocurra: hay cámaras donde no ocurre nunca.
    await esperarOpciones()
    escritos.push(resultadoCamara.escrito)
  } else {
    faltantes.push(resultadoCamara.faltante)
  }

  const dominio = document.querySelector(CAMPOS.dominio)
  const resultadoDominio = decidirDominio(formulario.dominio, !!dominio)
  if (resultadoDominio.escrito) {
    asignar(dominio, String(formulario.dominio).toUpperCase())
    escritos.push(resultadoDominio.escrito)
  } else {
    faltantes.push(resultadoDominio.faltante)
  }

  const puestos = []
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
    puestos.push({ campo, indice, valor: opcion.value })
  }

  // Recién ahora se dice qué quedó escrito, releyendo los campos. Es la única
  // comprobación que no depende de suponer cómo se comporta el portal: si una
  // recarga tardía los vació, el valor ya no está y el operador se entera.
  for (const { campo, indice, valor } of await sobrevivieron(puestos)) {
    if (valor === null) {
      faltantes.push(`${campo} (el portal lo borró después de escribirlo)`)
    } else {
      escritos.push(`${campo}=${indice}`)
    }
  }
  return { escritos, faltantes }
}

/**
 * Relee los campos recién escritos y dice cuáles siguen puestos.
 *
 * Se espera un instante primero: la recarga que borra los frames es asíncrona y
 * llega justo después de fijar la cámara, así que preguntar en el acto la vería
 * intacta. `demorar` se inyecta para poder probarlo sin navegador.
 */
async function sobrevivieron(puestos, { espera = 600, demorar = setTimeout } = {}) {
  if (!puestos.length) return []
  await new Promise((listo) => demorar(listo, espera))
  return puestos.map(({ campo, indice, valor }) => {
    const select = document.querySelector(CAMPOS[campo])
    const sigue = select && select.value === valor
    return { campo, indice, valor: sigue ? valor : null }
  })
}

// Para poder testear las funciones puras con `node --test`. En el navegador esta
// rama no existe y el archivo se comporta como un content script normal.
if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    indiceDeOpcion,
    decidirCamara,
    decidirDominio,
    esperarOpciones,
    puntosDelArrastre,
    encuadreDelPreview,
    recortarPatente,
    diagnosticoRecorte,
    sobrevivieron,
    completarFormulario
  }
}
