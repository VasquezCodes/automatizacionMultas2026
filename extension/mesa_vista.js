/**
 * Piezas de DOM de la mesa de revisión, y el visor donde se marca un rectángulo.
 *
 * SIN innerHTML. Todo se arma con `el()`: el texto que llega del servicio o del
 * portal —un motivo, una patente— nunca se interpreta como HTML. Los estilos que
 * dependen del caso van por `element.style`, que la política de seguridad de la
 * página no bloquea; los fijos, en `mesa.css`, que inyecta el manifiesto.
 *
 * Usa las funciones puras de `mesa_modelo.js`, que se carga antes.
 */

/**
 * Un elemento con sus atributos y sus hijos.
 *
 * `clase` es la clase, `texto` el texto, `estilo` un objeto de estilos, y
 * `alClick`, `alChange`… agregan el escuchador de ese evento. Un atributo en
 * `false`, `null` o `undefined` no se pone: es lo que hace falta para `disabled`
 * y `checked`. Los hijos nulos se saltean y los arreglos se aplanan.
 */
function el(tag, atributos = {}, ...hijos) {
  const nodo = document.createElement(tag)
  for (const [clave, valor] of Object.entries(atributos || {})) {
    if (valor === null || valor === undefined || valor === false) continue
    if (clave === "clase") nodo.className = valor
    else if (clave === "texto") nodo.textContent = valor
    else if (clave === "estilo") Object.assign(nodo.style, valor)
    else if (/^al[A-Z]/.test(clave)) nodo.addEventListener(clave.slice(2).toLowerCase(), valor)
    else nodo.setAttribute(clave, valor === true ? "" : String(valor))
  }
  for (const hijo of hijos.flat(Infinity)) {
    if (hijo === null || hijo === undefined || hijo === false) continue
    nodo.append(hijo instanceof Node ? hijo : String(hijo))
  }
  return nodo
}

/**
 * Una imagen que, si no carga, lo dice en vez de mostrar el ícono roto: el token
 * de las URLs del portal vence, y una foto que no aparece no puede parecer una
 * foto en negro.
 */
function imagenQueAvisa(url) {
  const img = el("img", { src: url, alt: "", draggable: "false", decoding: "async" })
  img.addEventListener("error", () => {
    img.replaceWith(el("span", { clase: "tm-sin-imagen", texto: "no cargó la imagen" }))
  })
  return img
}

const ESPACIO_SVG = "http://www.w3.org/2000/svg"

function elSvg(tag, atributos = {}) {
  const nodo = document.createElementNS(ESPACIO_SVG, tag)
  for (const [clave, valor] of Object.entries(atributos)) nodo.setAttribute(clave, String(valor))
  return nodo
}

/**
 * Una parte de un frame, en grande. El contenedor tiene la forma de la región y la
 * imagen entera va agrandada y corrida adentro, en porcentajes: sirve a cualquier
 * tamaño y no hay que esperar a que la imagen cargue.
 *
 * `--tm-aspecto` le dice al CSS la forma de la región, para limitar el ancho por
 * el alto disponible sin deformarla.
 */
function imagenRecortada(url, region, natural, clase = "") {
  const e = estiloDeRecorte(region, natural)
  const img = imagenQueAvisa(url)
  Object.assign(img.style, { width: e.width, left: e.left, top: e.top })
  const caja = el("div", { clase: `tm-recorte ${clase}`.trim() }, img)
  caja.style.aspectRatio = e.aspectRatio
  caja.style.setProperty("--tm-aspecto", String((region[2] - region[0]) / (region[3] - region[1])))
  return caja
}

/**
 * El frame entero con el recuadro del infractor y las líneas de la cámara.
 *
 * Sin caja la foto sale sin recuadro y, si se pasa `sinCaja`, lo dice: no se
 * inventa un recuadro. El dibujo va en coordenadas del cuadro original, así que
 * coincide a cualquier tamaño.
 */
function fotoConDibujo({ url, natural, caja, linea, salida, sinCaja }) {
  const dibujo = elSvg("svg", {
    viewBox: `0 0 ${natural.ancho} ${natural.alto}`, preserveAspectRatio: "none", class: "tm-dibujo"
  })
  if (linea) {
    dibujo.append(elSvg("line", { x1: linea.x1, y1: linea.y1, x2: linea.x2, y2: linea.y2, class: "tm-linea" }))
  }
  if (salida && salida.length > 1) {
    dibujo.append(elSvg("polyline", { points: salida.map((p) => p.join(",")).join(" "), class: "tm-salida" }))
  }
  if (caja) {
    dibujo.append(elSvg("rect", {
      x: caja[0], y: caja[1], width: caja[2] - caja[0], height: caja[3] - caja[1], class: "tm-caja"
    }))
  }
  const foto = el("div", { clase: "tm-foto" },
    imagenQueAvisa(url),
    dibujo,
    !caja && sinCaja ? el("span", { clase: "tm-foto-nota", texto: sinCaja }) : null)
  foto.style.aspectRatio = `${natural.ancho} / ${natural.alto}`
  return foto
}

/**
 * El visor: un frame en grande donde se arrastra un rectángulo. Lo usan
 * "Recortar de nuevo" (la chapa) y "Marcar" (el semáforo de la cámara).
 *
 * Devuelve una promesa con `{frame, caja}` al guardar, o `null` al cancelar. La
 * caja va en píxeles del cuadro original, como todo lo que viaja al portal y al
 * servicio.
 *
 * Va en su propio contenedor, arriba de la mesa y no adentro: la mesa se vuelve a
 * pintar entera y se llevaría puesto al visor.
 *
 * `acercarConClic`: el primer clic acerca ×4 alrededor del punto y recién ahí se
 * marca. Es para el semáforo, que en el cuadro entero mide pocos píxeles.
 */
function abrirVisor(o) {
  return new Promise((resolver) => {
    let frame = o.frame
    let entero = false
    let region = o.encuadre ? o.encuadre(frame) : null
    let caja = null
    let desde = null
    const raiz = el("div", { id: "triage-visor", role: "dialog", "aria-label": o.titulo })
    document.body.append(raiz)

    const terminar = (valor) => {
      raiz.remove()
      resolver(valor)
    }
    const vista = () => region || [0, 0, o.natural.ancho, o.natural.alto]
    const faltaAcercar = () => Boolean(o.acercarConClic) && !region
    const ayuda = () =>
      faltaAcercar() ? "Hacé clic cerca del semáforo para acercarte"
        : !caja ? o.instruccion
        : "Si quedó bien, guardalo. Si no, arrastrá de nuevo."

    function marcar(lienzo, r) {
      let marca = lienzo.querySelector(".tm-visor-marca")
      if (!caja) {
        if (marca) marca.remove()
        return
      }
      if (!marca) {
        marca = el("div", { clase: "tm-visor-marca" })
        lienzo.append(marca)
      }
      Object.assign(marca.style, cajaEnPorcentajes(caja, r))
    }

    function pintar() {
      const r = vista()
      const lienzo = imagenRecortada(o.url(frame), r, o.natural, "tm-visor-lienzo")
      // Para el banco de pruebas, que arrastra solo y tiene que saber qué se ve.
      lienzo.dataset.region = r.join(",")
      marcar(lienzo, r)
      const punto = (e) => puntoOriginal(r, lienzo.getBoundingClientRect(), e.clientX, e.clientY)
      lienzo.addEventListener("pointerdown", (e) => {
        e.preventDefault()
        try {
          lienzo.setPointerCapture(e.pointerId)
        } catch (_) {
          // Un evento sintético no tiene puntero activo: sin captura igual anda.
        }
        desde = punto(e)
      })
      lienzo.addEventListener("pointermove", (e) => {
        if (!desde || faltaAcercar()) return
        caja = rectanguloEntre(desde, punto(e))
        marcar(lienzo, r)
      })
      lienzo.addEventListener("pointerup", (e) => {
        if (!desde) return
        const inicio = desde
        desde = null
        if (faltaAcercar()) {
          region = regionAlrededor(inicio, ACERCAMIENTO_DEL_VISOR, o.natural)
          caja = null
          pintar()
          return
        }
        const nueva = rectanguloEntre(inicio, punto(e))
        // Un clic suelto no borra lo marcado: marcar es arrastrar.
        if (nueva[2] - nueva[0] >= 4 && nueva[3] - nueva[1] >= 4) caja = nueva
        pintar()
      })

      const previa = caja && o.vistaPrevia ? o.vistaPrevia(frame, caja) : null
      raiz.replaceChildren(
        el("div", { clase: "tm-visor-cabecera" },
          el("b", { texto: o.titulo }),
          el("span", { clase: "tm-tenue", texto: ayuda() })),
        el("div", { clase: "tm-visor-cuerpo" },
          el("div", { clase: "tm-visor-centro" },
            lienzo,
            el("div", { clase: "tm-botones" },
              o.frames ? el("button", { clase: "tm-flecha", texto: "◀", alClick: () => cambiarFrame(-1) }) : null,
              o.frames ? el("span", { clase: "tm-tenue", texto: `frame ${frame}` }) : null,
              o.frames ? el("button", { clase: "tm-flecha", texto: "▶", alClick: () => cambiarFrame(1) }) : null,
              o.permitirCuadroEntero
                ? el("button", { clase: "tm-enlace", texto: entero ? "volver al vehículo" : "ver el cuadro entero", alClick: alternarEntero })
                : null,
              o.acercarConClic && region
                ? el("button", { clase: "tm-enlace", texto: "alejar", alClick: alejar })
                : null)),
          el("div", { clase: "tm-visor-lado" },
            previa ? el("span", { clase: "tm-tenue", texto: o.textoPrevia }) : null,
            previa ? imagenRecortada(previa.url, previa.region, o.natural, "tm-visor-previa") : null,
            el("button", { clase: "tm-boton tm-verde", texto: o.textoGuardar, disabled: !caja,
                           alClick: () => terminar({ frame, caja }) }),
            el("button", { clase: "tm-boton", texto: "Volver a marcar", disabled: !caja,
                           alClick: () => { caja = null; pintar() } }),
            el("button", { clase: "tm-boton", texto: "Cancelar", alClick: () => terminar(null) })))
      )
    }

    function cambiarFrame(paso) {
      const otro = frameVecino(o.frames, frame, paso)
      if (otro === null) return
      frame = otro
      caja = null
      if (!entero) region = o.encuadre ? o.encuadre(frame) : null
      pintar()
    }

    function alternarEntero() {
      entero = !entero
      region = entero ? null : o.encuadre ? o.encuadre(frame) : null
      caja = null
      pintar()
    }

    function alejar() {
      region = null
      caja = null
      pintar()
    }

    pintar()
  })
}
