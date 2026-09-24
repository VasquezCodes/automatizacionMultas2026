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

/** La miniatura que corresponde a ese índice de ráfaga. */
function miniaturaDelFrame(indice) {
  // Sale de `elementosMiniatura()` y no de un selector propio: tener dos formas
  // de decir cuáles son las fotos del caso hizo que el análisis encontrara la
  // ráfaga y el recorte no.
  return (
    elementosMiniatura().find((img) => indiceDeOpcion(img.src) === indice) || null
  )
}

// El recorte es de TAMAÑO FIJO, en píxeles del cuadro original, centrado en la
// placa. No proporcional a lo que mida la chapa.
//
// Se probó proporcional —dos veces el recuadro— y las actas salían de tamaños
// distintos según a qué distancia estuviera el vehículo: con uno cerca, el
// recorte se abría hasta comerse a los autos vecinos. El operador lo pidió
// estándar, y mirando uno suyo la selección era de unos 260x210 del original.
//
// De 280 se bajó a 220 mirando actas ya generadas: con 280 quedaba media calzada
// al costado del vehículo. Y de 220 a 190 a 160 el 31/08, por lo mismo dos
// escalones más abajo: sobre un vehículo lejano, 220 se comía el auto entero y
// 190 seguía quedando grande.
//
// DÓNDE ESTÁ EL PISO, para el que venga a bajarlo otra vez. Medido sobre 557
// actas archivadas, mirando qué rama decide el ancho:
//
//     estándar 220   manda el estándar 69%   ancho mediano 220
//     estándar 190   manda el estándar 51%   ancho mediano 190
//     estándar 160   manda el estándar 30%   ancho mediano 190
//     estándar 130   manda el estándar 11%   ancho mediano 190
//
// Por debajo de 190 la mediana NO baja: se clava porque toma el control
// `anchoUtil * HOLGURA_SOBRE_LA_CHAPA`, o sea la chapa misma con su margen.
// Bajar el estándar sigue achicando el recorte de los vehículos LEJANOS —que es
// para lo que se bajó— pero ya no mueve al conjunto. Si hiciera falta achicar
// todo, la perilla es `HOLGURA_SOBRE_LA_CHAPA`, no ésta.
//
// El piso existe para el caso opuesto: un vehículo muy cerca puede tener una
// chapa más ancha que la medida estándar, y el recorte tiene que dejarla entrar
// con algo de aire.
const ANCHO_ESTANDAR = 160
// De 1.2 a 0.9 el 31/08, cuando bajar `ANCHO_ESTANDAR` dejo de alcanzar: en
// vehiculos CERCA manda esta rama y la otra no interviene.
//
// Que sea menor a 1.0 no corta la chapa, y eso se verifico mirando: la caja que
// devuelve el detector ya es generosa —abarca hasta los focos, con la chapa
// ocupando cerca de la mitad—. Medido sobre 494 casos de vehiculo cerca, la caja
// mide 178x65 de mediana con aspecto 2.8, cuando una chapa argentina real tiene
// aspecto 3.1: el sobrante es margen, no chapa.
//
// El piso de `ANCHO_ESTANDAR` sigue protegiendo el caso chico, asi que ningun
// recorte baja de ahi por mucho que se achique este factor.
//
//     holgura 1.2 -> recorte mediano 214   p90 298
//     holgura 1.0 -> recorte mediano 178   p90 248
//     holgura 0.9 -> recorte mediano 160   p90 223
const HOLGURA_SOBRE_LA_CHAPA = 0.9

// Lo más ancha que puede ser una chapa respecto de su alto, antes de dar por
// hecho que la caja agarró algo más.
//
// Una patente argentina mide 400x130 mm: 3.1 a 1. Medido sobre las 308 cajas
// archivadas, la mediana da 2.9:1, que es exactamente eso. Las que se pasan de 5:1
// son nueve, y de esas la más ancha —1050x53, casi 20 a 1— no leyó ninguna
// patente: no era una chapa, era una franja del frente del vehículo.
//
// Se toma 4 y no 3.1 para dejar lugar a la perspectiva: una chapa vista de costado
// se ve más ancha que alta de lo que es.
const ASPECTO_MAXIMO_DE_CHAPA = 4

// Tope duro del recorte, en píxeles del cuadro original.
//
// El límite de arriba arregla las cajas geométricamente imposibles, pero no las de
// los COLECTIVOS: ahí la caja se infla en las dos dimensiones a la vez, porque la
// ventana de la chapa se guarda relativa a la caja del vehículo y un colectivo
// tiene una caja enorme. Una de 952x119 leyó la patente perfecto y aun así pedía
// un recorte de 1142 px.
//
// 480 sale de dos medidas, y la segunda es la que manda: el 98% de los recortes
// archivados son de 339 px o menos, PERO hay un recorte manual real del operador
// —chapa de 350 px, región de 420— que es correcto y tiene que seguir entrando.
// Un tope por debajo de un recorte bueno ya medido está mal puesto por definición.
//
// Se puso primero en 350 y rompió justamente ese caso.
const ANCHO_MAXIMO = 480

/**
 * La región a recortar: la chapa con contexto alrededor, sin salirse del cuadro.
 *
 * `proporcion` es alto/ancho de la ventana donde se va a ver. Se respeta para que
 * la foto no salga estirada: el recorte manual tiene proporción libre y el portal
 * lo deforma para llenar la ventana —medido, escala 0.896 a lo ancho contra 0.933
 * a lo alto—, y eso se puede evitar.
 *
 * Cuando la chapa cae contra un borde la región se corre hacia adentro en vez de
 * achicarse: mantiene el mismo nivel de zoom en los vehículos más cercanos, que
 * son justo los que mejor se leen.
 */
function regionDeRecorte(recuadro, proporcion, natural) {
  const [x1, y1, x2, y2] = recuadro
  // La caja puede venir más ancha que una chapa real —agarró el panel del
  // vehículo, o una franja del frente— y sin acotarla el recorte se dispara. Se
  // acota por su propio alto, que es la dimensión que menos se desborda.
  const anchoUtil = Math.min(x2 - x1, (y2 - y1) * ASPECTO_MAXIMO_DE_CHAPA)
  let ancho = Math.min(
    Math.max(ANCHO_ESTANDAR, anchoUtil * HOLGURA_SOBRE_LA_CHAPA),
    ANCHO_MAXIMO,
    natural.ancho
  )
  let alto = Math.min(ancho * proporcion, natural.alto)
  ancho = Math.min(ancho, alto / proporcion)

  const cx = (x1 + x2) / 2
  const cy = (y1 + y2) / 2
  const rx = Math.min(Math.max(cx - ancho / 2, 0), natural.ancho - ancho)
  const ry = Math.min(Math.max(cy - alto / 2, 0), natural.alto - alto)
  return [Math.round(rx), Math.round(ry),
          Math.round(rx + ancho), Math.round(ry + alto)]
}

/**
 * Cómo queda el `#preview` mostrando esa región.
 *
 * El portal no guarda el recorte como un recuadro: lo expresa como la imagen
 * agrandada y corrida con márgenes negativos dentro de una ventana con
 * `overflow:hidden`. Verificado contra un recorte manual real —ventana 376x350,
 * imagen 2560x1440, resultado `width:2294 height:1343 margin-left:-1251
 * margin-top:-983`—: la escala de cada eje es el tamaño de la ventana sobre el de
 * la región, y el margen es la esquina de la región llevada a esa escala.
 *
 * Se usa para VERIFICAR que el arrastre hizo lo que se esperaba, no para escribir
 * el recorte. Escribirlo a mano se probó y no alcanza: el portal guarda además
 * estado propio que no se ve desde afuera.
 */
function encuadreDelPreview(recuadro, ventana, natural) {
  const region = regionDeRecorte(recuadro, ventana.alto / ventana.ancho, natural)
  const ex = ventana.ancho / (region[2] - region[0])
  const ey = ventana.alto / (region[3] - region[1])
  return {
    width: Math.round(natural.ancho * ex),
    height: Math.round(natural.alto * ey),
    marginLeft: -Math.round(region[0] * ex),
    marginTop: -Math.round(region[1] * ey),
    region
  }
}

/**
 * Los dos extremos del arrastre, en coordenadas de PANTALLA.
 *
 * Se calcula desde el rectángulo de la IMAGEN y no del contenedor: cuando Jcrop
 * está activo la imagen puede estar más grande que su ventana y corrida con
 * `top`/`left` negativos, y su propio rectángulo ya tiene eso adentro. Medirlo
 * sobre el contenedor daría un punto corrido justo en los casos donde el portal
 * ya venía con un recorte hecho.
 */
function puntosEnPantalla(rect, natural, region) {
  const ex = rect.width / natural.ancho
  const ey = rect.height / natural.alto
  return {
    desde: { x: rect.left + region[0] * ex, y: rect.top + region[1] * ey },
    hasta: { x: rect.left + region[2] * ex, y: rect.top + region[3] * ey }
  }
}

/**
 * Reproduce el gesto del operador: apretar, mover, soltar.
 *
 * Tres detalles separan que funcione de que no pase nada, y los tres costaron:
 *
 * - **Dónde se aprieta.** Sobre el `.jcrop-tracker`, que es el div transparente
 *   que Jcrop pone encima de la imagen para escuchar. Disparar sobre el `<img>`
 *   no le llega: un evento en un elemento no alcanza a un hermano que está
 *   encima. Eso es lo que hacía que el gesto no hiciera absolutamente nada.
 * - **Dónde se mueve y se suelta.** En `document`: una vez apretado, Jcrop sigue
 *   el arrastre ahí para no perderlo si el mouse se sale del elemento.
 * - **El movimiento intermedio.** Jcrop recién empieza a dibujar la selección
 *   después del primer `move`; sin él el arrastre queda como un clic suelto.
 */
function arrastrar(destino, desde, hasta) {
  const medio = { x: (desde.x + hasta.x) / 2, y: (desde.y + hasta.y) / 2 }
  const emitir = (donde, tipos, punto, botones) => {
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
      donde.dispatchEvent(
        tipo.startsWith("pointer")
          ? new PointerEvent(tipo, { ...opciones, pointerId: 1,
                                     pointerType: "mouse", isPrimary: true })
          : new MouseEvent(tipo, opciones)
      )
    }
  }
  emitir(destino, ["pointerdown", "mousedown"], desde, 1)
  emitir(document, ["pointermove", "mousemove"], medio, 1)
  emitir(document, ["pointermove", "mousemove"], hasta, 1)
  emitir(document, ["pointerup", "mouseup"], hasta, 0)
  // Un arrastre de verdad termina con un `click`, y el gesto grabado en el portal
  // lo tiene. Los eventos sintéticos no lo generan solos.
  emitir(destino, ["click"], hasta, 0)
}

/** La ruta de una URL sin el token, para reconocer dos imágenes del mismo frame. */
function rutaSinToken(url) {
  try {
    return decodeURIComponent(new URL(url).pathname)
  } catch (e) {
    return String(url || "").split("?")[0]
  }
}

// Tamaño mínimo del recortador para darlo por listo. Jcrop se monta antes de que
// la copia cargue, y en ese rato su tracker mide 1x1 —medido: exactamente eso, un
// punto en el centro de la copia—. Arrastrar sobre un tracker de un píxel es
// mandar coordenadas que Jcrop recorta al borde, y eso deja una selección
// diminuta en una esquina que en el acta se ve como un recorte hecho.
const LADO_MINIMO_RECORTADOR = 20

/**
 * De los trackers del holder, el que cubre la imagen entera.
 *
 * Jcrop crea DOS: uno chico pegado a la selección —para moverla— y otro que tapa
 * todo el recuadro, que es donde se dibuja una selección nueva. Tomar el primero
 * del DOM agarraba el chico, que al no haber selección todavía mide 1x1. Eso es
 * lo que hacía que el recortador se descartara por tamaño y la espera no
 * terminara nunca.
 *
 * Se elige por área y no por orden: el orden en que Jcrop los inserta no está
 * documentado y no hay motivo para confiar en él.
 */
function trackerMasGrande(holder) {
  let elegido = null
  let mayor = -1
  for (const t of holder.querySelectorAll(".jcrop-tracker")) {
    const c = t.getBoundingClientRect()
    const area = c.width * c.height
    if (area > mayor) {
      mayor = area
      elegido = t
    }
  }
  return elegido
}

/**
 * El recortador de ESE frame: el div que escucha y la imagen que Jcrop envuelve.
 *
 * Jcrop no se monta sobre la miniatura sino sobre una COPIA que el portal crea al
 * hacerle click. Por eso el holder se busca por la RUTA de la imagen y no por
 * parentesco: es lo que lo ata al frame correcto. Agarrar el de otra foto dejaría
 * el acta con el recorte de un frame que nadie eligió.
 */
function recortadorDe(img, previos = null) {
  const ruta = rutaSinToken(img.src)
  const holders = [...document.querySelectorAll(".jcrop-holder")]
  const conTracker = holders
    .map((h) => ({ holder: h, tracker: trackerMasGrande(h), img: h.querySelector("img") }))
    .filter((r) => r.tracker && r.img)

  const propio = conTracker.find((r) => rutaSinToken(r.img.src) === ruta)
  if (propio) return propio

  // Si no hay coincidencia de ruta pero hay UN solo recortador NUEVO, es el
  // nuestro: se acaba de hacer click en esta miniatura y el portal abre uno por
  // vez. La copia puede llegar con otra URL —otro token, otra ruta— y exigir que
  // coincida dejaba el recorte sin hacer.
  //
  // `previos` son los recortadores que ya estaban ANTES de clickear, y excluirlos
  // es lo que hace que esto funcione con varias actas sobre la misma ráfaga. Sin
  // eso, la segunda acta no coincidía por ruta —es otro frame—, caía en este
  // respaldo, y se llevaba el recortador que había quedado abierto de la primera:
  // el acta del segundo vehículo terminaba con el recorte del primero. Con una
  // sola acta por ráfaga no podía pasar, porque no había ninguno abierto de antes.
  const nuevos = previos
    ? conTracker.filter((r) => !previos.has(r.holder))
    : conTracker

  // Con más de uno no se elige: agarrar el de otra foto pondría en el acta el
  // recorte de un frame que nadie eligió, y eso no se ve como un error.
  return nuevos.length === 1 ? nuevos[0] : null
}

/** Qué recortadores hay y cómo están, para contarlo cuando no aparece el nuestro. */
function estadoDeRecortadores(img) {
  const holders = [...document.querySelectorAll(".jcrop-holder")]
  if (!holders.length) return "no hay ningún recortador en la página"
  const r = (v) => Math.round(v)
  return holders
    .map((h, n) => {
      const t = h.querySelector(".jcrop-tracker")
      const i = h.querySelector("img")
      const c = t ? t.getBoundingClientRect() : null
      return (
        `#${n}: tracker ${c ? `${r(c.width)}x${r(c.height)}` : "no hay"}` +
        `, foto …${(i ? rutaSinToken(i.src) : "").slice(-24)}`
      )
    })
    .join("; ") + `; buscaba …${rutaSinToken(img.src).slice(-24)}`
}

/**
 * Hace click en la miniatura y espera a que el recortador esté USABLE.
 *
 * El click es el gesto que el portal escucha: medido con `getEventListeners`, la
 * miniatura tiene un único manejador y es de `click`. Un arrastre sintético
 * —`mousedown`, `mousemove`, `mouseup`— no genera un `click`, que sí genera un
 * gesto real, así que arrastrar sobre la miniatura no disparaba nada.
 *
 * Se espera a que el tracker tenga TAMAÑO y no sólo a que exista: Jcrop se monta
 * antes de que la copia cargue y en ese rato mide un píxel.
 */
function esperarRecortador(img, { intentos = 40, espera = 100 } = {}) {
  // Los recortadores que YA estaban. Todo lo que aparezca después del click es
  // nuestro; lo que ya estaba, sólo si coincide por ruta. Es lo que impide que la
  // segunda acta se lleve el recortador abierto de la primera.
  const previos = new Set(document.querySelectorAll(".jcrop-holder"))
  const usable = () => {
    const r = recortadorDe(img, previos)
    if (!r) return null
    const caja = r.tracker.getBoundingClientRect()
    return caja.width >= LADO_MINIMO_RECORTADOR &&
           caja.height >= LADO_MINIMO_RECORTADOR
      ? r
      : null
  }
  if (usable()) return Promise.resolve(usable())
  img.click()
  return new Promise((listo) => {
    const mirar = (quedan) => {
      const r = usable()
      if (r) return listo(r)
      if (quedan <= 0) return listo(null)
      setTimeout(() => mirar(quedan - 1), espera)
    }
    mirar(intentos)
  })
}

/** Qué está mostrando el preview: la foto y cómo está encuadrada. */
function huellaDelPreview(preview) {
  return `${preview.src}|${preview.getAttribute("style") || ""}`
}

/** Espera a que el portal actualice el preview, que es cómo se sabe que agarró. */
function esperarCambioDelPreview(antes, { intentos = 20, espera = 100 } = {}) {
  const preview = document.getElementById("preview")
  if (!preview) return Promise.resolve(false)
  return new Promise((listo) => {
    const mirar = (quedan) => {
      if (huellaDelPreview(preview) !== antes) return listo(true)
      if (quedan <= 0) return listo(false)
      setTimeout(() => mirar(quedan - 1), espera)
    }
    mirar(intentos)
  })
}

/** El final de la ruta de una URL, sin el token de acceso. Para poder contarlo. */
function rutaCorta(url) {
  try {
    return decodeURIComponent(new URL(url).pathname).slice(-38)
  } catch (e) {
    return String(url || "").split("?")[0].slice(-38)
  }
}

/** Espera a que la miniatura tenga su tamaño real, que es con lo que se mide. */
function esperarCargada(img, { intentos = 30, espera = 100 } = {}) {
  return new Promise((listo) => {
    const mirar = (quedan) => {
      if (img.naturalWidth > 0 && img.naturalHeight > 0) return listo(true)
      if (quedan <= 0) return listo(false)
      setTimeout(() => mirar(quedan - 1), espera)
    }
    mirar(intentos)
  })
}

/**
 * Marca el recuadro de la chapa sobre la miniatura de ese frame.
 *
 * El recorte lo hace la PÁGINA, no la extensión: se reproduce el gesto y el
 * portal calcula lo suyo. Escribir el `#preview` a mano se probó y no alcanza —
 * el portal guarda además estado propio que no se ve desde afuera— y fabricarle
 * datos al backend sería otra cosa, en un sistema que emite multas.
 *
 * Descartado por medición, con Jcrop ya vivo: pedirle la selección a su API.
 * `$(img).data('Jcrop')` devuelve null, así que el objeto queda en un closure de
 * la página y no hay a quién pedirle `setSelect`.
 */
/**
 * Las medidas del recorte, en una línea, para poder contarlas.
 *
 * Cuando el recorte sale en el lugar equivocado, mirar el resultado no dice por
 * qué: puede ser el tamaño original mal tomado, la copia mostrada a otra escala,
 * o el recortador cubriendo sólo una parte. Los tres se distinguen con estos
 * números y con ninguna otra cosa.
 */
function medidas(lienzo, rect, area, region, desde, hasta) {
  const r = (v) => Math.round(v)
  return (
    `original ${lienzo.naturalWidth}x${lienzo.naturalHeight}; ` +
    `copia ${r(rect.width)}x${r(rect.height)} en (${r(rect.left)},${r(rect.top)}); ` +
    `recortador ${r(area.width)}x${r(area.height)} en (${r(area.left)},${r(area.top)}); ` +
    `region [${region}]; ` +
    `arrastre (${r(desde.x)},${r(desde.y)})->(${r(hasta.x)},${r(hasta.y)})`
  )
}

/** Alto sobre ancho de la ventana del preview del portal: la forma del recorte. */
function proporcionDelPreview() {
  const caja = document.getElementById("previewContainer")
  return caja && caja.clientWidth ? caja.clientHeight / caja.clientWidth : 350 / 376
}

async function recortarPatente(indice, recuadro) {
  const img = miniaturaDelFrame(indice)
  if (!img) {
    return { ok: false, motivo: `no encontré la miniatura del frame ${indice}` }
  }

  img.scrollIntoView({ block: "center" })
  if (!(await esperarCargada(img))) {
    return { ok: false, motivo: `la miniatura del frame ${indice} no cargó` }
  }

  const recortador = await esperarRecortador(img)
  if (!recortador) {
    return {
      ok: false,
      motivo:
        `el portal no dejó listo el recortador del frame ${indice}. ` +
        estadoDeRecortadores(img)
    }
  }

  // Se mide sobre la imagen que Jcrop envuelve, que es la copia y puede estar a
  // otro tamaño que la miniatura.
  const lienzo = recortador.img
  if (!(await esperarCargada(lienzo))) {
    return { ok: false, motivo: "la copia que recorta el portal no cargó" }
  }
  const natural = { ancho: lienzo.naturalWidth, alto: lienzo.naturalHeight }

  const region = regionDeRecorte(recuadro, proporcionDelPreview(), natural)

  const rect = lienzo.getBoundingClientRect()
  const area = recortador.tracker.getBoundingClientRect()
  if (!rect.width || !rect.height) {
    return { ok: false, motivo: "el recortador no quedó a la vista" }
  }
  const { desde, hasta } = puntosEnPantalla(rect, natural, region)

  // El arrastre le llega al tracker aunque el punto caiga afuera, y ahí Jcrop lo
  // recorta al borde: un recorte en el lugar equivocado, que en el acta se ve
  // prolijo y nadie mira dos veces. Se comprueba antes.
  const margen = 2
  const adentro = (p) =>
    p.x >= area.left - margen && p.x <= area.right + margen &&
    p.y >= area.top - margen && p.y <= area.bottom + margen
  if (!adentro(desde) || !adentro(hasta)) {
    return {
      ok: false,
      motivo: `el recuadro cae fuera del recortador. ` +
        medidas(lienzo, rect, area, region, desde, hasta)
    }
  }

  const preview = document.getElementById("preview")
  const antes = preview ? huellaDelPreview(preview) : null
  arrastrar(recortador.tracker, desde, hasta)

  const agarro = await esperarCambioDelPreview(antes)
  return agarro
    ? { ok: true, motivo: null, region,
        medidas: medidas(lienzo, rect, area, region, desde, hasta) }
    : {
        ok: false,
        motivo: `el arrastre no cambió el recorte. ` +
          medidas(lienzo, rect, area, region, desde, hasta)
      }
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

/* ---------------------------------------------------------------------------
 * Lo que la mesa de revisión lee y escribe del formulario.
 *
 * La mesa muestra LO QUE EL PORTAL TIENE, no lo que propuso el bot: por eso lee
 * de acá en cada pintada y escribe por el mismo `asignar` que usa el llenado.
 * ------------------------------------------------------------------------- */

/** Lo que el formulario tiene escrito AHORA, con los frames como índice. */
function leerFormulario() {
  const valor = (campo) => {
    const e = document.querySelector(CAMPOS[campo])
    return e && e.value ? e.value : null
  }
  const frame = (campo) => {
    const i = indiceDeOpcion(valor(campo))
    return i >= 0 ? i : null
  }
  return {
    camara: valor("camara"),
    dominio: valor("dominio"),
    foto1: frame("foto1"),
    foto2: frame("foto2"),
    fotoVideoDesde: frame("fotoVideoDesde"),
    fotoVideoHasta: frame("fotoVideoHasta")
  }
}

/** Los frames que ofrece el desplegable, en orden: los únicos que se pueden elegir. */
function framesDisponibles() {
  const select = document.querySelector(CAMPOS.foto1)
  if (!select) return []
  const indices = [...select.options].map((o) => indiceDeOpcion(o.value)).filter((i) => i >= 0)
  return [...new Set(indices)].sort((a, b) => a - b)
}

/**
 * Escribe un frame en su desplegable y comprueba que quedó.
 *
 * Mismo cuidado que el llenado: la opción se elige por índice —el `value` es una
 * ruta—, y se relee después, porque una recarga del portal puede vaciar lo recién
 * escrito sin ninguna señal.
 */
async function escribirFrame(campo, indice, { espera = 300, demorar = setTimeout } = {}) {
  const select = document.querySelector(CAMPOS[campo])
  if (!select) return { ok: false, motivo: `no encontré el campo ${campo}` }
  const opcion = [...select.options].find((o) => indiceDeOpcion(o.value) === indice)
  if (!opcion) {
    return { ok: false, motivo: `el frame ${indice} no está entre las opciones de ${campo}` }
  }
  asignar(select, opcion.value)
  const [quedo] = await sobrevivieron([{ campo, indice, valor: opcion.value }], { espera, demorar })
  return quedo.valor === null
    ? { ok: false, motivo: `el portal borró ${campo} después de escribirlo` }
    : { ok: true, motivo: null }
}

/** Escribe el dominio tal cual. La mesa ya lo pasa en mayúsculas y sin espacios. */
function escribirDominio(texto) {
  const campo = document.querySelector(CAMPOS.dominio)
  if (!campo) return { ok: false, motivo: "no encontré el campo dominio" }
  asignar(campo, texto)
  return campo.value === texto
    ? { ok: true, motivo: null }
    : { ok: false, motivo: "el portal no tomó el dominio" }
}

/**
 * La región del cuadro que muestra el preview: la cuenta de `encuadreDelPreview`
 * al revés. `estilo` son las medidas del `#preview` en píxeles.
 */
function regionDelPreview(estilo, natural, ventana) {
  const { width, height, marginLeft, marginTop } = estilo
  const valido = width > 0 && height > 0 && natural.ancho > 0 && natural.alto > 0 &&
    ventana.ancho > 0 && ventana.alto > 0
  if (!valido) return null
  const ex = width / natural.ancho
  const ey = height / natural.alto
  const x1 = -marginLeft / ex
  const y1 = -marginTop / ey
  return [Math.round(x1), Math.round(y1),
          Math.round(x1 + ventana.ancho / ex), Math.round(y1 + ventana.alto / ey)]
}

/** El recorte que el portal va a mandar con el acta, o `null` si no hay. */
function leerRecorte() {
  const preview = document.getElementById("preview")
  const caja = document.getElementById("previewContainer")
  if (!preview || !caja || !preview.getAttribute("src")) return null
  const px = (v) => parseFloat(v) || 0
  const region = regionDelPreview(
    { width: px(preview.style.width), height: px(preview.style.height),
      marginLeft: px(preview.style.marginLeft), marginTop: px(preview.style.marginTop) },
    { ancho: preview.naturalWidth, alto: preview.naturalHeight },
    { ancho: caja.clientWidth, alto: caja.clientHeight }
  )
  return region ? { url: preview.src, region } : null
}

/**
 * Si el portal tiene abierto un aviso propio (bootbox) o un diálogo de jQuery UI.
 * La mesa se corre cuando pasa: tapa la página entera y el aviso quedaría abajo.
 */
function hayAvisoDelPortal() {
  if (document.querySelector(".bootbox")) return true
  return [...document.querySelectorAll(".ui-dialog")].some((d) => d.style.display !== "none")
}

// Para poder testear las funciones puras con `node --test`. En el navegador esta
// rama no existe y el archivo se comporta como un content script normal.
if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    leerFormulario,
    framesDisponibles,
    escribirFrame,
    escribirDominio,
    regionDelPreview,
    leerRecorte,
    hayAvisoDelPortal,
    proporcionDelPreview,
    indiceDeOpcion,
    decidirCamara,
    decidirDominio,
    esperarOpciones,
    regionDeRecorte,
    ANCHO_ESTANDAR,
    HOLGURA_SOBRE_LA_CHAPA,
    encuadreDelPreview,
    puntosEnPantalla,
    recortarPatente,
    recortadorDe,
    sobrevivieron,
    completarFormulario
  }
}
