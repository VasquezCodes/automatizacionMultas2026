/**
 * La mesa de revisión: una pantalla sobre el portal para aprobar el acta que el
 * bot dejó preparada, mirando una sola pantalla y corrigiendo con el mouse.
 *
 * Aparece cuando el asistente deja un acta lista y se va al aprobar, anular,
 * saltear o cambiar de caso. NO APRUEBA NADA SOLA: sus botones llaman a las
 * `acciones` que le pasa el asistente, y el de Aprobar termina en un clic sobre el
 * botón del portal, que se anota como decisión de una persona.
 *
 * LO QUE SE VE ES LO QUE EL PORTAL TIENE. Cada vez que se pinta, la mesa lee el
 * formulario del portal —no la propuesta del bot— y al corregir escribe ahí y
 * vuelve a leer. Si una escritura no prende, se ve.
 *
 * Todo con el mouse: el teclado solo para tipear el dominio.
 *
 * Ver docs/superpowers/specs/2026-09-24-mesa-de-revision-design.md.
 */

// La mesa abierta, o `null`. Un solo objeto, para que cerrarla sea una línea.
let mesa = null

// Lo que la persona rehízo y el portal no cuenta por sí solo: el recorte. Vive
// fuera de `mesa` para sobrevivir a cerrarla y reabrirla sobre la misma acta —con
// "Ver el portal", o cuando el portal no tomó una aprobación— y se olvida al
// pasar a otra acta. Sin esto el recorte rehecho no llegaba a las correcciones.
// `recortada`: alguna vez salió un recorte desde la mesa en esta acta, así que el
// preview es de ella aunque el del bot haya fallado (`datos.recorteFallido`).
let memoriaDeLaMesa = { clave: null, recorteNuevo: null, recortada: false }

// Cada cuánto se mira si el portal abrió un aviso propio: la mesa lo taparía.
const MESA_MS_VIGILAR_AVISOS = 400

// Los botones rápidos de la nota cuando un dominio entra al padrón.
const TIPOS_DE_OFICIAL = ["Policía", "Bomberos", "Ambulancia", "Municipal", "Otro"]

/** Abre la mesa sobre `datos.acta`. Cierra la que hubiera. */
function abrirMesa(datos, acciones) {
  cerrarMesa()
  if (memoriaDeLaMesa.clave !== datos.clave) {
    memoriaDeLaMesa = { clave: datos.clave, recorteNuevo: null, recortada: false }
  }
  const raiz = el("div", { id: "triage-mesa", role: "dialog", "aria-label": "Mesa de revisión" })
  document.body.append(raiz)
  mesa = {
    raiz,
    datos,
    acciones,
    escribiendo: false,
    error: null,
    capa: null,
    editandoDominio: false,
    avisoVisto: false,
    vigia: setInterval(vigilarAvisosDelPortal, MESA_MS_VIGILAR_AVISOS)
  }
  pintarMesa()
}

/** Cierra la mesa y el botón de volver, si estaban. */
function cerrarMesa() {
  if (mesa) {
    clearInterval(mesa.vigia)
    mesa.raiz.remove()
  }
  mesa = null
  const volver = document.getElementById("triage-volver-mesa")
  if (volver) volver.remove()
}

function mesaAbierta() {
  return mesa !== null
}

/**
 * "Ver el portal": esconde la mesa sin olvidarla y deja un botón para volver. Es
 * la salida para todo lo que la mesa no hace: la persona trabaja en el portal
 * como siempre.
 */
function ocultarMesa() {
  if (!mesa) return
  mesa.raiz.hidden = true
  if (!document.getElementById("triage-volver-mesa")) {
    document.body.append(el("button", {
      id: "triage-volver-mesa", texto: "Volver a la revisión", alClick: mostrarMesa
    }))
  }
}

/** Vuelve de "Ver el portal". Relee el formulario: pudo haber cambiado a mano. */
function mostrarMesa() {
  const volver = document.getElementById("triage-volver-mesa")
  if (volver) volver.remove()
  if (!mesa) return
  mesa.raiz.hidden = false
  pintarMesa()
}

/**
 * Si el portal abre un aviso propio —un error al aprobar, la sesión vencida— la
 * mesa se corre para que se vea. UNA VEZ por aviso: si la persona vuelve con el
 * aviso todavía abierto, no se la vuelve a esconder en la cara.
 */
function vigilarAvisosDelPortal() {
  if (!mesa || mesa.escribiendo) return
  if (!mesa.acciones.hayAvisoDelPortal()) {
    mesa.avisoVisto = false
    return
  }
  if (mesa.avisoVisto || mesa.raiz.hidden) return
  mesa.avisoVisto = true
  ocultarMesa()
}

/** Vuelve a dibujar la mesa entera con lo que el portal tiene ahora. */
function pintarMesa() {
  if (!mesa) return
  const { datos, acciones } = mesa
  const portal = acciones.leerFormulario()
  const recorte = acciones.leerRecorte()
  const ctx = {
    datos,
    acciones,
    portal,
    recorte,
    tir: tirPorFrame(datos.veredicto.tir_por_frame),
    disponibles: acciones.framesDisponibles(),
    vehiculo: datos.acta.vehiculo || []
  }
  const cambios = cambiosDelActa(datos.acta, portal, memoriaDeLaMesa.recorteNuevo)
  const aprobable = aprobableAhora(portal, recorte, mesa.escribiendo)
  const avisos = avisosParaMirar({ veredicto: datos.veredicto, acta: datos.acta, portal })
  mesa.raiz.replaceChildren(...[
    cabeceraDeLaMesa(ctx),
    datos.mensaje ? el("div", { clase: "tm-mensaje", texto: datos.mensaje }) : null,
    avisos.length
      ? el("div", { clase: "tm-para-mirar" }, el("b", { texto: "⚠ Para mirar: " }), avisos.join(" · "))
      : null,
    el("div", { clase: "tm-cuerpo" }, panelDelVehiculo(ctx), panelDeFotos(ctx), panelDelDominio(ctx)),
    tiraDeLaRafaga(ctx),
    barraDeAcciones(ctx, cambios, aprobable),
    capaDeLaMesa(ctx)
  ].filter(Boolean))
}

function cabeceraDeLaMesa({ datos }) {
  const { acta } = datos
  const conTir = acta.tir !== null && acta.tir !== undefined
  const conCruce = acta.frame_cruce !== null && acta.frame_cruce !== undefined
  return el("header", { clase: "tm-cabecera" },
    el("span", { clase: "tm-insignia", texto: "INFRACCIÓN" }),
    conTir
      ? el("span", {}, "cruzó con ", el("b", { clase: "tm-rojo", texto: formatoTir(acta.tir) }),
          " de rojo", conCruce ? ` · frame ${acta.frame_cruce}` : "")
      : null,
    el("span", { clase: "tm-tenue", texto: lugarDeLaCamara(datos.camara.clave) }),
    el("span", { clase: "tm-tenue", texto: `Acta ${datos.k} de ${datos.total}` }),
    el("span", { clase: "tm-espacio" }),
    el("button", { clase: "tm-boton", texto: "Ver el portal ↗", alClick: ocultarMesa }))
}

function tituloDePanel(numero, texto) {
  return el("h3", { clase: "tm-titulo" }, el("b", { texto: String(numero) }), texto)
}

/* --- 1 · Vehículo --------------------------------------------------------- */

function panelDelVehiculo({ datos, acciones, portal, vehiculo }) {
  const vista = mejorVistaDelVehiculo(vehiculo, datos.natural)
  const url = acciones.urlDelFrame(vista ? vista.frame : portal.foto1)
  let imagen
  if (!url) imagen = el("div", { clase: "tm-hueco", texto: "No encontré esa imagen en el portal" })
  else if (vista) imagen = imagenRecortada(url, regionDelVehiculo(vista.caja, datos.natural), datos.natural, "tm-vehiculo")
  else imagen = el("img", { clase: "tm-vehiculo-entero", src: url, alt: "" })
  return el("section", { clase: "tm-panel tm-panel-vehiculo" },
    tituloDePanel(1, "Vehículo"),
    imagen,
    el("div", { clase: "tm-chips" },
      ["¿oficial?", "¿remolcado?", "¿es el que cruzó?"].map((t) => el("span", { clase: "tm-chip", texto: t }))),
    el("p", { clase: "tm-tenue tm-chico", texto: "Si no corresponde multar: Anular, abajo a la izquierda." }))
}

/* --- 2 · Fotos del acta ----------------------------------------------------- */

function panelDeFotos(ctx) {
  const avisos = avisosDeFrames(ctx.portal, ctx.tir)
  return el("section", { clase: "tm-panel tm-panel-fotos" },
    tituloDePanel(2, "Fotos del acta · semáforo de cerca"),
    filaDeFoto(ctx, "foto1"),
    filaDeFoto(ctx, "foto2"),
    filaDelVideo(ctx),
    avisos.length ? el("p", { clase: "tm-alerta", texto: `⚠ ${avisos.join(" · ")}` }) : null)
}

function filaDeFoto(ctx, campo) {
  const { datos, acciones, portal, tir, vehiculo } = ctx
  const frame = portal[campo]
  const url = frame === null ? null : acciones.urlDelFrame(frame)
  return el("div", { clase: "tm-fila-foto" },
    el("div", { clase: "tm-columna" },
      el("div", { clase: "tm-rotulo" },
        flechaDeFrame(ctx, campo, -1),
        el("b", { texto: campo }),
        el("span", { clase: "tm-tenue", texto: frame === null ? "sin elegir" : `f${frame}` }),
        el("span", { clase: `tm-tir tm-tir-${colorDelFrame(tir, frame)}`, texto: `TIR ${formatoTir(tir[frame])}` }),
        flechaDeFrame(ctx, campo, 1),
        marcaDeCambio(campo, datos.acta.formulario[campo], frame)),
      url
        ? fotoConDibujo({
            url,
            natural: datos.natural,
            caja: cajaEn(vehiculo, frame),
            linea: datos.camara.linea,
            salida: datos.camara.salida,
            sinCaja: vehiculo.length ? "el detector no vio al vehículo en este frame" : null
          })
        : el("div", { clase: "tm-hueco", texto: "sin foto" })),
    lamparaDe(ctx, frame, "grande"))
}

function flechaDeFrame({ portal, disponibles }, campo, paso) {
  const destino = frameVecino(disponibles, portal[campo], paso)
  return el("button", {
    clase: "tm-flecha",
    texto: paso < 0 ? "◀" : "▶",
    title: destino === null ? "no hay más frames para ese lado" : `usar f${destino}`,
    disabled: destino === null || mesa.escribiendo,
    alClick: () => escribirFrameDeLaMesa(campo, destino)
  })
}

/** "cambiada · el bot había puesto f18 · ↺ volver a f18", o nada. */
function marcaDeCambio(campo, delBot, actual) {
  if (delBot === null || delBot === undefined || delBot === actual) return null
  return el("span", { clase: "tm-cambio" },
    el("span", { clase: "tm-etiqueta", texto: `cambiada · el bot había puesto f${delBot}` }),
    el("button", { clase: "tm-enlace", texto: `↺ volver a f${delBot}`,
                   alClick: () => escribirFrameDeLaMesa(campo, delBot) }))
}

function filaDelVideo(ctx) {
  const { datos, portal, tir } = ctx
  const extremo = (campo) => {
    const frame = portal[campo]
    return [
      flechaDeFrame(ctx, campo, -1),
      lamparaDe(ctx, frame, "chica"),
      el("b", { texto: frame === null ? "—" : `f${frame}` }),
      el("span", { clase: `tm-tir tm-tir-${colorDelFrame(tir, frame)}`, texto: formatoTir(tir[frame]) }),
      flechaDeFrame(ctx, campo, 1),
      marcaDeCambio(campo, datos.acta.formulario[campo], frame)
    ]
  }
  return el("div", { clase: "tm-fila-video" },
    el("span", { clase: "tm-tenue", texto: "video" }),
    extremo("fotoVideoDesde"),
    el("span", { clase: "tm-tenue", texto: "→" }),
    extremo("fotoVideoHasta"))
}

/**
 * El semáforo de cerca en ese frame. Es un recorte fijo que marcó una persona:
 * nadie lee la lámpara, la mira quien revisa. Sin marca, el hueco la pide.
 */
function lamparaDe({ datos, acciones }, frame, tamano) {
  const zoom = datos.camara.zoom_semaforo
  if (!zoom) {
    if (tamano !== "grande") return null
    return el("div", { clase: "tm-lampara tm-lampara-grande tm-lampara-hueco" },
      el("span", { texto: "Semáforo sin marcar en esta cámara" }),
      el("button", { clase: "tm-boton tm-azul", texto: "Marcar", alClick: marcarSemaforo }))
  }
  const url = frame === null || frame === undefined ? null : acciones.urlDelFrame(frame)
  return el("div", { clase: `tm-lampara tm-lampara-${tamano}` },
    url ? imagenRecortada(url, regionDelSemaforo(zoom, datos.natural), datos.natural) : el("div", { clase: "tm-hueco" }),
    tamano === "grande" ? el("button", { clase: "tm-enlace", texto: "remarcar", alClick: marcarSemaforo }) : null)
}

/* --- 3 · Dominio -------------------------------------------------------------- */

function panelDelDominio({ datos, acciones, portal, recorte }) {
  const { acta, natural } = datos
  const donde = acta.recuadro_patente || {}
  const urlChapa = donde.frame === null || donde.frame === undefined ? null : acciones.urlDelFrame(donde.frame)
  const zoom = urlChapa && donde.caja
    ? imagenRecortada(urlChapa, regionDeLaChapa(donde.caja, natural), natural, "tm-chapa")
    : el("div", { clase: "tm-hueco", texto: "El bot no dijo dónde está la chapa" })
  const delBot = acta.formulario.dominio
  const cambiado = normalizarDominio(portal.dominio) !== normalizarDominio(delBot)
  const confianza = Math.round((acta.patente_score || 0) * 100)
  return el("section", { clase: "tm-panel tm-panel-dominio" },
    tituloDePanel(3, "Dominio"),
    zoom,
    mesa.editandoDominio
      ? editorDeDominio(portal.dominio, acta)
      : el("div", { clase: "tm-dominio", texto: portal.dominio || "—" }),
    cambiado
      ? el("div", { clase: "tm-cambio" },
          el("span", { clase: "tm-etiqueta", texto: `corregido · el bot leyó ${delBot || "—"}` }),
          delBot ? el("button", { clase: "tm-enlace", texto: `↺ volver a ${delBot}`, alClick: () => guardarDominio(delBot) }) : null)
      : el("div", {},
          el("span", { clase: confianza >= 90 ? "tm-ok" : "tm-alerta", texto: `${confianza >= 90 ? "✓" : "⚠"} ${confianza}%` }),
          el("span", { clase: "tm-tenue", texto: " de confianza en la lectura" })),
    mesa.editandoDominio ? null : el("div", { clase: "tm-botones" },
      el("button", { clase: "tm-boton", texto: "✎ Corregir", disabled: mesa.escribiendo,
                     alClick: () => { mesa.editandoDominio = true; pintarMesa() } }),
      el("button", { clase: "tm-boton", texto: "✂ Recortar de nuevo", disabled: mesa.escribiendo,
                     alClick: recortarDeNuevo })),
    el("div", { clase: "tm-recorte-actual" },
      recorte
        ? imagenRecortada(recorte.url, recorte.region, natural, "tm-recorte-mini")
        : el("div", { clase: "tm-hueco tm-recorte-mini", texto: "sin recorte" }),
      recorte && recorteEnDuda()
        ? el("span", { clase: "tm-alerta", texto: "⚠ puede ser de la acta anterior: recortá de nuevo" })
        : el("span", { clase: "tm-tenue",
                       texto: memoriaDeLaMesa.recorteNuevo ? "el recorte que va al acta (lo rehiciste vos)" : "el recorte que va al acta" }),
      memoriaDeLaMesa.recorteNuevo && donde.caja
        ? el("button", { clase: "tm-enlace", texto: "↺ volver al del bot", disabled: mesa.escribiendo,
                         alClick: volverAlRecorteDelBot })
        : null))
}

function editorDeDominio(actual, acta) {
  const entrada = el("input", {
    clase: "tm-entrada", value: actual || "", maxlength: "10", spellcheck: "false", autocomplete: "off"
  })
  const guardar = () => guardarDominio(entrada.value)
  const cancelar = () => {
    mesa.editandoDominio = false
    pintarMesa()
  }
  // Las teclas no salen del campo: el portal no tiene por qué enterarse.
  entrada.addEventListener("keydown", (e) => {
    e.stopPropagation()
    if (e.key === "Enter") guardar()
    if (e.key === "Escape") cancelar()
  })
  setTimeout(() => {
    entrada.focus()
    entrada.select()
  }, 0)
  const alternativas = lecturasAlternativas(acta.lecturas_patente, actual)
  return el("div", { clase: "tm-editor" },
    entrada,
    el("div", { clase: "tm-botones" },
      el("button", { clase: "tm-boton tm-verde", texto: "✓ Guardar", alClick: guardar }),
      el("button", { clase: "tm-boton", texto: "✕ Cancelar", alClick: cancelar })),
    alternativas.length
      ? el("div", { clase: "tm-chips" },
          el("span", { clase: "tm-tenue", texto: "Otras lecturas del bot:" }),
          alternativas.map((t) => el("button", { clase: "tm-chip", texto: t, alClick: () => guardarDominio(t) })))
      : null)
}

/* --- 4 · La ráfaga ---------------------------------------------------------- */

function tiraDeLaRafaga({ datos, acciones, portal, tir, disponibles }) {
  const marcas = marcasDeLaTira(portal, datos.acta.frame_cruce)
  return el("nav", { clase: "tm-tira", "aria-label": "Ráfaga" },
    disponibles.map((frame) => {
      const url = acciones.urlDelFrame(frame)
      return el("button", {
        clase: `tm-cuadro tm-cuadro-${colorDelFrame(tir, frame)}`,
        title: `frame ${frame} · TIR ${formatoTir(tir[frame])} · clic para usarlo`,
        alClick: () => {
          mesa.capa = { tipo: "frame", frame }
          pintarMesa()
        }
      },
        url ? el("img", { src: url, alt: "", loading: "lazy", decoding: "async" }) : el("span", { clase: "tm-hueco" }),
        el("span", { clase: "tm-marcas" }, (marcas[frame] || []).map((m) => el("b", { texto: m }))),
        el("span", { texto: String(frame) }))
    }))
}

/* --- barra y ventanas ----------------------------------------------------- */

function barraDeAcciones({ datos }, cambios, aprobable) {
  const primera = datos.k === 1
  let porQueNoAnular = null
  if (datos.enviada) porQueNoAnular = "Esta acta ya se mandó al portal: seguí desde el portal"
  else if (!primera) porQueNoAnular = "El caso ya emitió actas: para no multar a este vehículo, Siguiente"
  return el("footer", { clase: "tm-barra" },
    el("button", {
      clase: "tm-boton tm-anular",
      texto: "Anular ▾",
      disabled: Boolean(porQueNoAnular) || mesa.escribiendo,
      title: porQueNoAnular || "Anular el caso con un motivo del portal",
      alClick: () => {
        mesa.capa = { tipo: "anular" }
        pintarMesa()
      }
    }),
    el("button", { clase: "tm-boton", texto: "Siguiente · dejar para después", disabled: mesa.escribiendo,
                   alClick: () => mesa.acciones.siguiente() }),
    el("span", { clase: "tm-espacio" }),
    mesa.error ? el("span", { clase: "tm-error", texto: mesa.error }) : null,
    el("span", { clase: aprobable.ok ? "tm-tenue" : "tm-alerta",
                 texto: aprobable.ok ? textoDeCambios(cambios) : aprobable.motivo }),
    el("button", { clase: "tm-boton tm-aprobar", texto: textoDelBotonAprobar(datos.k, datos.total),
                   disabled: !aprobable.ok, alClick: alAprobarEnLaMesa }))
}

function capaDeLaMesa(ctx) {
  const capa = mesa.capa
  if (!capa) return null
  const cerrar = () => {
    mesa.capa = null
    pintarMesa()
  }
  let contenido = null
  if (capa.tipo === "frame") contenido = ventanaDeFrame(ctx, capa.frame, cerrar)
  if (capa.tipo === "anular") contenido = menuDeAnulacion(ctx, cerrar)
  if (capa.tipo === "confirmar") contenido = confirmacionDeAnulacion(ctx, capa, cerrar)
  return el("div", { clase: "tm-capa", alClick: (e) => { if (e.target === e.currentTarget) cerrar() } }, contenido)
}

function ventanaDeFrame({ datos, acciones, tir, vehiculo }, frame, cerrar) {
  const url = acciones.urlDelFrame(frame)
  const usar = (campo) => {
    mesa.capa = null
    escribirFrameDeLaMesa(campo, frame)
  }
  return el("div", { clase: "tm-ventana" },
    url ? fotoConDibujo({ url, natural: datos.natural, caja: cajaEn(vehiculo, frame),
                          linea: datos.camara.linea, salida: datos.camara.salida }) : null,
    el("div", { clase: "tm-ventana-lado" },
      el("div", {}, el("b", { texto: `Frame ${frame}` }), " · ",
        el("span", { clase: `tm-tir tm-tir-${colorDelFrame(tir, frame)}`, texto: `TIR ${formatoTir(tir[frame])}` })),
      el("span", { clase: "tm-tenue", texto: "Usar como:" }),
      CAMPOS_DE_FRAME.map((campo) => el("button", { clase: "tm-boton", texto: NOMBRE_DE_CAMPO[campo],
                                                    alClick: () => usar(campo) })),
      el("button", { clase: "tm-boton", texto: "Cerrar", alClick: cerrar })))
}

function menuDeAnulacion({ datos }, cerrar) {
  return el("div", { clase: "tm-ventana tm-menu" },
    el("b", { texto: "Anular con el motivo:" }),
    el("div", { clase: "tm-motivos" },
      datos.motivos.map(({ clave, texto }) => el("button", {
        clase: "tm-boton tm-motivo",
        texto,
        alClick: () => {
          mesa.capa = { tipo: "confirmar", clave, texto, padron: true, tipoOficial: TIPOS_DE_OFICIAL[0] }
          pintarMesa()
        }
      }))),
    el("button", { clase: "tm-boton", texto: "Cancelar", alClick: cerrar }))
}

/**
 * Anular cierra el expediente sin vuelta: por eso pide un segundo clic. Con
 * Vehículos Oficiales ofrece sumar el dominio al padrón, mostrando cuál entra.
 */
function confirmacionDeAnulacion({ datos, portal }, capa, cerrar) {
  const oficial = capa.clave === "VEHICULO_OFICIAL"
  const dominio = normalizarDominio(portal.dominio)
  const partes = [el("b", { texto: `Anular por ${capa.texto}` })]
  const todoElCaso = avisoDeAnulacion(datos.total)
  if (todoElCaso) partes.push(el("p", { clase: "tm-alerta", texto: `⚠ ${todoElCaso}` }))
  if (oficial && dominio) {
    partes.push(
      el("label", { clase: "tm-padron" },
        el("input", { type: "checkbox", checked: capa.padron,
                      alChange: (e) => { capa.padron = e.target.checked } }),
        el("span", {}, "Sumar ", el("b", { texto: dominio }),
          " al padrón de oficiales. La próxima vez el bot lo anula solo.")),
      el("span", { clase: "tm-tenue", texto: "¿Qué vehículo es?" }),
      el("div", { clase: "tm-chips" },
        TIPOS_DE_OFICIAL.map((t) => el("button", {
          clase: `tm-chip${capa.tipoOficial === t ? " tm-elegido" : ""}`,
          texto: t,
          alClick: () => {
            capa.tipoOficial = t
            pintarMesa()
          }
        }))))
  }
  partes.push(el("div", { clase: "tm-botones" },
    el("button", {
      clase: "tm-boton tm-anular-fuerte",
      texto: "Anular",
      alClick: () => {
        const padron = oficial && dominio && capa.padron
          ? { dominio, nota: notaDelPadron(capa.tipoOficial, datos.camara.clave, new Date().toISOString().slice(0, 10)) }
          : null
        mesa.acciones.anular(capa.clave, padron)
      }
    }),
    el("button", { clase: "tm-boton", texto: "Cancelar", alClick: cerrar })))
  return el("div", { clase: "tm-ventana tm-confirmar" }, partes)
}

/* --- lo que hacen los botones --------------------------------------------- */

/** Escribe un frame en el portal y vuelve a pintar con lo que quedó. */
async function escribirFrameDeLaMesa(campo, frame) {
  if (!mesa || mesa.escribiendo || frame === null || frame === undefined) return
  mesa.escribiendo = true
  mesa.error = null
  pintarMesa()
  try {
    const r = await mesa.acciones.escribirFrame(campo, frame)
    if (mesa && !r.ok) mesa.error = r.motivo
  } catch (e) {
    if (mesa) mesa.error = `No pude escribir ${campo}: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

async function guardarDominio(texto) {
  if (!mesa || mesa.escribiendo) return
  const limpio = normalizarDominio(texto)
  if (!limpio) {
    mesa.error = "El dominio no puede quedar vacío"
    pintarMesa()
    return
  }
  mesa.escribiendo = true
  pintarMesa()
  try {
    const r = await mesa.acciones.escribirDominio(limpio)
    if (!mesa) return
    mesa.error = r.ok ? null : r.motivo
    if (r.ok) mesa.editandoDominio = false
  } catch (e) {
    if (mesa) mesa.error = `No pude escribir el dominio: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

/** Abre el visor sobre el vehículo, y lo marcado se reproduce en el portal. */
async function recortarDeNuevo() {
  if (!mesa || mesa.escribiendo) return
  const { datos, acciones } = mesa
  const { natural } = datos
  const vehiculo = datos.acta.vehiculo || []
  const donde = datos.acta.recuadro_patente || {}
  const elegido = await abrirVisor({
    titulo: "Recortar la chapa de nuevo",
    instruccion: "Arrastrá un rectángulo sobre la chapa",
    textoGuardar: "✓ Usar este recorte",
    textoPrevia: "Así va a quedar en el acta:",
    frame: donde.frame ?? acciones.leerFormulario().foto1,
    frames: acciones.framesDisponibles(),
    url: (f) => acciones.urlDelFrame(f),
    natural,
    encuadre: (f) => {
      const caja = cajaEn(vehiculo, f)
      return caja ? regionDelVehiculo(caja, natural) : null
    },
    permitirCuadroEntero: true,
    vistaPrevia: (f, caja) => ({ url: acciones.urlDelFrame(f), region: acciones.regionDeRecorte(caja) })
  })
  if (!elegido || !mesa) return
  mesa.escribiendo = true
  pintarMesa()
  try {
    const r = await acciones.recortar(elegido.frame, elegido.caja)
    if (!mesa) return
    if (r.ok) {
      memoriaDeLaMesa.recorteNuevo = { frame: elegido.frame, caja: elegido.caja }
      memoriaDeLaMesa.recortada = true
      mesa.error = null
    } else {
      mesa.error = `No pude recortar: ${r.motivo}`
    }
  } catch (e) {
    if (mesa) mesa.error = `No pude recortar: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

/** Deshace un recorte rehecho: vuelve a marcar en el portal la chapa del bot. */
async function volverAlRecorteDelBot() {
  if (!mesa || mesa.escribiendo) return
  const donde = mesa.datos.acta.recuadro_patente || {}
  if (donde.frame === null || donde.frame === undefined || !donde.caja) return
  mesa.escribiendo = true
  pintarMesa()
  try {
    const r = await mesa.acciones.recortar(donde.frame, donde.caja)
    if (!mesa) return
    if (r.ok) {
      memoriaDeLaMesa.recorteNuevo = null
      memoriaDeLaMesa.recortada = true
      mesa.error = null
    } else {
      mesa.error = `No pude volver al recorte del bot: ${r.motivo}`
    }
  } catch (e) {
    if (mesa) mesa.error = `No pude volver al recorte del bot: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

/** Marca —o remarca— dónde está el semáforo de esta cámara. Una vez por cámara. */
async function marcarSemaforo() {
  if (!mesa || mesa.escribiendo) return
  const { datos, acciones } = mesa
  const elegido = await abrirVisor({
    titulo: "Marcar el semáforo de esta cámara",
    instruccion: "Arrastrá un rectángulo que abarque las tres luces",
    textoGuardar: "✓ Guardar para esta cámara",
    textoPrevia: "Así va a quedar el zoom:",
    frame: acciones.leerFormulario().foto1 ?? acciones.framesDisponibles()[0],
    frames: null,
    url: (f) => acciones.urlDelFrame(f),
    natural: datos.natural,
    encuadre: null,
    acercarConClic: true,
    vistaPrevia: (f, caja) => ({ url: acciones.urlDelFrame(f), region: regionDelSemaforo(caja, datos.natural) })
  })
  if (!elegido || !mesa) return
  mesa.escribiendo = true
  pintarMesa()
  try {
    const r = await acciones.guardarSemaforo(elegido.caja)
    if (!mesa) return
    if (r.ok) {
      datos.camara.zoom_semaforo = elegido.caja
      mesa.error = null
    } else {
      mesa.error = `No pude guardar el semáforo: ${r.motivo}`
    }
  } catch (e) {
    if (mesa) mesa.error = `No pude guardar el semáforo: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

/** Si el recorte del preview puede no ser de esta acta: el del bot falló y nadie lo rehízo. */
function recorteEnDuda() {
  return Boolean(mesa.datos.recorteFallido) && !memoriaDeLaMesa.recortada
}

/** `puedeAprobar` con lo que la mesa sabe de esta acta y el portal no dice. */
function aprobableAhora(portal, recorte, escribiendo) {
  return puedeAprobar({
    portal,
    hayRecorte: Boolean(recorte),
    escribiendo,
    enviada: Boolean(mesa.datos.enviada),
    recorteDeOtraActa: recorteEnDuda()
  })
}

/**
 * Aprueba lo que está a la vista. Se vuelve a comprobar que se pueda —el botón
 * pudo quedar de una pintada vieja— y la decisión la ejecuta el asistente.
 */
function alAprobarEnLaMesa() {
  if (!mesa || mesa.escribiendo) return
  const portal = mesa.acciones.leerFormulario()
  const aprobable = aprobableAhora(portal, mesa.acciones.leerRecorte(), false)
  if (!aprobable.ok) {
    mesa.error = aprobable.motivo
    pintarMesa()
    return
  }
  mesa.acciones.aprobar(cambiosDelActa(mesa.datos.acta, portal, memoriaDeLaMesa.recorteNuevo))
}
