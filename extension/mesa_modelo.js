/**
 * La mesa de revisión, la parte que decide sin tocar el DOM.
 *
 * Todo lo que la mesa calcula —qué parte de la foto ampliar, qué cambió contra lo
 * que puso el bot, qué avisar, cuándo se puede aprobar— vive acá, puro, para poder
 * probarlo con `node --test` como el resto de la extensión. `mesa.js` dibuja y
 * escucha; esto no toca el documento.
 *
 * Las regiones y cajas van siempre en píxeles del cuadro original, como las manda
 * el servicio: `[x1, y1, x2, y2]`.
 *
 * Ver docs/superpowers/specs/2026-09-24-mesa-de-revision-design.md.
 */

// Los cuatro campos del formulario que son frames, en el orden en que se muestran.
const CAMPOS_DE_FRAME = ["foto1", "foto2", "fotoVideoDesde", "fotoVideoHasta"]

// Cómo se nombra cada campo cuando se le habla a la persona.
const NOMBRE_DE_CAMPO = {
  foto1: "foto1",
  foto2: "foto2",
  fotoVideoDesde: "inicio del video",
  fotoVideoHasta: "fin del video",
  dominio: "dominio",
  camara: "cámara",
  recorte: "recorte"
}

// Margen alrededor de la caja del vehículo, en fracciones de su tamaño. Más
// arriba que abajo: en estas cámaras el vehículo se aleja hacia arriba del
// cuadro, y lo que lo remolca —o lo que remolca él— queda adelante.
const MARGEN_DEL_VEHICULO = { costado: 0.25, arriba: 0.6, abajo: 0.3 }

// Píxeles contra el borde a partir de los cuales una caja está cortada.
const BORDE_DEL_CUADRO = 8

// Aire alrededor del rectángulo del semáforo que marcó la persona.
const AIRE_DEL_SEMAFORO = 0.3

// Aire alrededor del recuadro de la chapa en el zoom del dominio. Poco: la caja
// del detector ya es generosa (ver `HOLGURA_SOBRE_LA_CHAPA` en portal.js).
const AIRE_DE_LA_CHAPA = 0.12

// Por debajo de esta confianza la patente se avisa en "Para mirar". Es el
// objetivo del motor, el mismo que usa el panel (`UMBRAL_CONFIANZA_PATENTE`).
const CONFIANZA_SIN_AVISO = 0.9

// Cuánto se acerca el visor con el primer clic al marcar el semáforo, que en el
// cuadro entero mide unos pocos píxeles de pantalla.
const ACERCAMIENTO_DEL_VISOR = 4

/** La caja del vehículo en ese frame, o `null` si el seguimiento no lo vio ahí. */
function cajaEn(vehiculo, frame) {
  const vista = (vehiculo || []).find((v) => v.frame === frame)
  return vista ? vista.caja : null
}

function areaDeCaja([x1, y1, x2, y2]) {
  return Math.max(0, x2 - x1) * Math.max(0, y2 - y1)
}

function tocaElBorde([x1, y1, x2, y2], natural) {
  return x1 <= BORDE_DEL_CUADRO || y1 <= BORDE_DEL_CUADRO ||
    x2 >= natural.ancho - BORDE_DEL_CUADRO || y2 >= natural.alto - BORDE_DEL_CUADRO
}

/**
 * El frame donde mejor se ve el vehículo: el de caja más grande sin tocar el
 * borde, que es donde está más cerca y entero. Si todas tocan un borde, la más
 * grande igual. `null` sin cajas.
 */
function mejorVistaDelVehiculo(vehiculo, natural) {
  const todas = (vehiculo || []).filter((v) => v && v.caja)
  if (!todas.length) return null
  const enteras = todas.filter((v) => !tocaElBorde(v.caja, natural))
  const candidatas = enteras.length ? enteras : todas
  return candidatas.reduce((mejor, v) => (areaDeCaja(v.caja) > areaDeCaja(mejor.caja) ? v : mejor))
}

/**
 * La región dentro del cuadro, con su tamaño redondeado a píxeles enteros. Si se
 * sale, se CORRE hacia adentro en vez de achicarse, igual que `regionDeRecorte`:
 * mantiene el nivel de zoom contra el borde.
 */
function dentroDelCuadro([x1, y1, x2, y2], natural) {
  const w = Math.max(1, Math.round(Math.min(x2 - x1, natural.ancho)))
  const h = Math.max(1, Math.round(Math.min(y2 - y1, natural.alto)))
  const nx1 = Math.round(Math.min(Math.max(x1, 0), natural.ancho - w))
  const ny1 = Math.round(Math.min(Math.max(y1, 0), natural.alto - h))
  return [nx1, ny1, nx1 + w, ny1 + h]
}

/** Lo que se muestra en "1 · Vehículo": la caja con margen. */
function regionDelVehiculo(caja, natural) {
  const [x1, y1, x2, y2] = caja
  const w = x2 - x1
  const h = y2 - y1
  return dentroDelCuadro([
    x1 - w * MARGEN_DEL_VEHICULO.costado,
    y1 - h * MARGEN_DEL_VEHICULO.arriba,
    x2 + w * MARGEN_DEL_VEHICULO.costado,
    y2 + h * MARGEN_DEL_VEHICULO.abajo
  ], natural)
}

/**
 * El zoom del semáforo: un cuadrado con aire alrededor del rectángulo que marcó
 * la persona. Cuadrado porque el hueco donde se muestra es cuadrado.
 */
function regionDelSemaforo(rect, natural) {
  const [x1, y1, x2, y2] = rect
  const cx = (x1 + x2) / 2
  const cy = (y1 + y2) / 2
  const lado = Math.max(x2 - x1, y2 - y1) * (1 + 2 * AIRE_DEL_SEMAFORO)
  return dentroDelCuadro([cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2], natural)
}

/** El zoom de la chapa en "3 · Dominio": el recuadro con un poco de aire. */
function regionDeLaChapa(caja, natural) {
  const [x1, y1, x2, y2] = caja
  const ax = (x2 - x1) * AIRE_DE_LA_CHAPA
  const ay = (y2 - y1) * AIRE_DE_LA_CHAPA
  return dentroDelCuadro([x1 - ax, y1 - ay, x2 + ax, y2 + ay], natural)
}

/** Una región `zoom` veces más chica que el cuadro, centrada en el punto. */
function regionAlrededor(punto, zoom, natural) {
  const w = natural.ancho / zoom
  const h = natural.alto / zoom
  return dentroDelCuadro([punto.x - w / 2, punto.y - h / 2, punto.x + w / 2, punto.y + h / 2], natural)
}

/** De un punto de la pantalla al píxel del cuadro, según la región a la vista. */
function puntoOriginal(region, rect, clientX, clientY) {
  const [x1, y1, x2, y2] = region
  return {
    x: Math.round(x1 + ((clientX - rect.left) / rect.width) * (x2 - x1)),
    y: Math.round(y1 + ((clientY - rect.top) / rect.height) * (y2 - y1))
  }
}

/** El rectángulo entre dos puntos, sin importar para qué lado se arrastró. */
function rectanguloEntre(a, b) {
  return [Math.min(a.x, b.x), Math.min(a.y, b.y), Math.max(a.x, b.x), Math.max(a.y, b.y)]
}

/**
 * Cómo mostrar solo `region` de la imagen: `object-view-box` la recorta a esa
 * región y la dibuja del tamaño de su lugar, que lleva la forma de la región. En
 * porcentajes del tamaño natural, así sirve aunque la imagen venga a otra
 * resolución, y no hace falta esperar a que cargue.
 *
 * Se probó primero agrandando la imagen entera y corriéndola dentro del
 * contenedor. La chapa ampliada pedía un elemento de más de 4.000 píxeles de
 * ancho, y con varios así Chrome se quedaba sin memoria de dibujo y mostraba las
 * fotos en negro.
 */
function estiloDeRecorte(region, natural) {
  const [x1, y1, x2, y2] = region
  const pct = (v, total) => `${(v * 100) / total}%`
  return {
    objectViewBox: `inset(${pct(y1, natural.alto)} ${pct(natural.ancho - x2, natural.ancho)} ` +
      `${pct(natural.alto - y2, natural.alto)} ${pct(x1, natural.ancho)})`,
    aspectRatio: `${x2 - x1} / ${y2 - y1}`
  }
}

/** Un rectángulo del cuadro, en porcentajes de la región a la vista. */
function cajaEnPorcentajes(caja, region) {
  const [rx1, ry1, rx2, ry2] = region
  const w = rx2 - rx1
  const h = ry2 - ry1
  return {
    left: `${((caja[0] - rx1) / w) * 100}%`,
    top: `${((caja[1] - ry1) / h) * 100}%`,
    width: `${((caja[2] - caja[0]) / w) * 100}%`,
    height: `${((caja[3] - caja[1]) / h) * 100}%`
  }
}

/**
 * El frame anterior (`paso` -1) o siguiente (+1) entre los que ofrece el portal,
 * o `null` si no hay. Salta los que faltan: el portal no siempre ofrece todos.
 */
function frameVecino(disponibles, actual, paso) {
  const lista = [...new Set(disponibles || [])].sort((a, b) => a - b)
  if (!lista.length) return null
  if (actual === null || actual === undefined) return paso > 0 ? lista[0] : lista[lista.length - 1]
  if (paso > 0) return lista.find((i) => i > actual) ?? null
  const anteriores = lista.filter((i) => i < actual)
  return anteriores.length ? anteriores[anteriores.length - 1] : null
}

/** El TIR de cada frame como objeto, desde la lista que manda el servicio. */
function tirPorFrame(lista) {
  const tir = {}
  for (const { frame, tir: t } of lista || []) tir[frame] = t
  return tir
}

/** `"rojo"`, `"amarillo"` (TIR 0) o `"sin"` (sin determinar). */
function colorDelFrame(tir, frame) {
  const t = frame === null || frame === undefined ? undefined : tir[frame]
  if (t === undefined || t === null) return "sin"
  return t > 0 ? "rojo" : "amarillo"
}

/** "3,6 s", o "sin determinar". Con coma, como se escribe acá. */
function formatoTir(t) {
  return t === undefined || t === null ? "sin determinar" : `${t.toFixed(1).replace(".", ",")} s`
}

/**
 * El dominio como se compara y se escribe: mayúsculas, sin espacios ni guiones.
 * Es la misma regla que `oficiales.normalizar` del servicio.
 */
function normalizarDominio(texto) {
  return String(texto || "").toUpperCase().replace(/[^A-Z0-9]/g, "")
}

/**
 * Qué cambió la persona contra lo que armó el bot, campo por campo.
 *
 * `acta` es la del motor; `portal` lo que el formulario tiene ahora;
 * `recorteNuevo` el recorte que la persona rehízo en la mesa, o `null`. Solo se
 * listan los campos que difieren. Es lo que se anota en `/correccion`.
 */
function cambiosDelActa(acta, portal, recorteNuevo = null) {
  const bot = (acta && acta.formulario) || {}
  const cambios = []
  for (const campo of CAMPOS_DE_FRAME) {
    if ((portal[campo] ?? null) !== (bot[campo] ?? null)) {
      cambios.push({ campo, bot: bot[campo] ?? null, final: portal[campo] ?? null })
    }
  }
  if (normalizarDominio(portal.dominio) !== normalizarDominio(bot.dominio)) {
    cambios.push({ campo: "dominio", bot: bot.dominio ?? null, final: portal.dominio ?? null })
  }
  if (recorteNuevo) {
    cambios.push({ campo: "recorte", bot: (acta && acta.recuadro_patente) || null, final: recorteNuevo })
  }
  return cambios
}

/** El resumen de la barra: qué se va a aprobar. */
function textoDeCambios(cambios) {
  if (!cambios.length) return "Sin cambios: vas a aprobar lo que armó el bot"
  const partes = cambios.map((c) =>
    CAMPOS_DE_FRAME.includes(c.campo)
      ? `${NOMBRE_DE_CAMPO[c.campo]} (f${c.bot ?? "—"} → f${c.final ?? "—"})`
      : NOMBRE_DE_CAMPO[c.campo] || c.campo)
  return `Cambiaste: ${partes.join(" · ")}`
}

/**
 * Lo que la franja "Para mirar" avisa arriba. Cada aviso sale de un dato del
 * veredicto; sin ninguno, la franja no aparece.
 *
 * No hay avisos por TIR bajo: el 21/09 se decidió no tratar distinto los cruces
 * con poco rojo.
 */
function avisosParaMirar({ veredicto, acta, portal }) {
  const v = veredicto || {}
  const a = acta || {}
  const bot = a.formulario || {}
  const avisos = []
  if (v.sin_acta > 0) {
    avisos.push(
      (v.sin_acta === 1
        ? "otro vehículo cruzó en rojo y quedó sin acta"
        : `${v.sin_acta} vehículos más cruzaron en rojo y quedaron sin acta`) +
      (v.motivo ? ` (${v.motivo})` : ""))
  }
  if (a.pasado_foto1 > 0 && portal.foto1 === bot.foto1) {
    avisos.push(`en foto1 el vehículo ya está ${Math.round(a.pasado_foto1 * 100)}% pasado de la línea`)
  }
  const vehiculo = a.vehiculo || []
  if (!vehiculo.length) {
    avisos.push("este veredicto no trae el recuadro del vehículo: fijate cuál es en las fotos")
  } else {
    for (const campo of ["foto1", "foto2"]) {
      const frame = portal[campo]
      if (frame !== null && frame !== undefined && !cajaEn(vehiculo, frame)) {
        avisos.push(`en ${campo} (f${frame}) el detector no vio al vehículo`)
      }
    }
  }
  if (a.patente_score > 0 && a.patente_score < CONFIANZA_SIN_AVISO) {
    avisos.push(`la patente se leyó con ${Math.round(a.patente_score * 100)}% de confianza`)
  }
  return avisos
}

/**
 * Lo que conviene saber de los frames elegidos ahora: en amarillo, sin TIR, o en
 * un orden que no cierra. AVISA, NO IMPIDE: decide la persona.
 *
 * "Sin TIR" solo se avisa si el servicio mandó el TIR por frame: sin eso —un
 * servicio sin reiniciar— todos saldrían sin TIR y el aviso no diría nada.
 */
function avisosDeFrames(portal, tir) {
  const avisos = []
  const conTir = Object.keys(tir || {}).length > 0
  for (const campo of CAMPOS_DE_FRAME) {
    const frame = portal[campo]
    if (frame === null || frame === undefined) continue
    const color = colorDelFrame(tir || {}, frame)
    if (color === "amarillo") avisos.push(`${NOMBRE_DE_CAMPO[campo]} (f${frame}) está en amarillo`)
    if (color === "sin" && conTir) avisos.push(`${NOMBRE_DE_CAMPO[campo]} (f${frame}) no tiene TIR determinado`)
  }
  const hay = (x) => x !== null && x !== undefined
  const { foto1, foto2, fotoVideoDesde: desde, fotoVideoHasta: hasta } = portal
  if (hay(foto1) && hay(foto2) && foto1 > foto2) avisos.push("foto1 quedó después de foto2")
  if (hay(desde) && hay(foto1) && desde > foto1) avisos.push("el video empieza después de foto1")
  if (hay(hasta) && hay(foto2) && hasta < foto2) avisos.push("el video termina antes de foto2")
  return avisos
}

/** El texto del botón de aprobar según queden actas del caso. `k` empieza en 1. */
function textoDelBotonAprobar(k, total) {
  return k < total ? `✓ Aprobar y seguir con el acta ${k + 1} de ${total}` : "✓ Aprobar"
}

/**
 * Si se puede apretar Aprobar, y si no, por qué. No es una salvaguarda de
 * criterio sino de correctitud: aprobar con un campo vacío emite un acta rota, y
 * el portal revienta al enviar sin recorte.
 *
 * `enviada`: la aprobación ya se mandó y el portal pudo haberla tomado aunque no
 * haya pasado al caso siguiente. Otra vez sería otra acta al mismo vehículo.
 *
 * `recorteDeOtraActa`: el recorte de esta acta no salió y nadie lo rehízo. Lo que
 * muestre el preview puede ser la chapa del vehículo de la acta anterior.
 */
function puedeAprobar({ portal, hayRecorte, escribiendo, enviada = false, recorteDeOtraActa = false }) {
  if (enviada) return { ok: false, motivo: "Esta acta ya se mandó al portal: seguí desde el portal" }
  if (escribiendo) return { ok: false, motivo: "Esperá: estoy escribiendo en el portal" }
  for (const campo of ["dominio", "camara", ...CAMPOS_DE_FRAME]) {
    const v = portal[campo]
    if (v === null || v === undefined || v === "") {
      return { ok: false, motivo: `Falta ${NOMBRE_DE_CAMPO[campo]} en el formulario del portal` }
    }
  }
  if (!hayRecorte) return { ok: false, motivo: "Falta el recorte de la patente" }
  if (recorteDeOtraActa) {
    return { ok: false, motivo: "El recorte de esta acta no salió: hacelo con ✂ Recortar de nuevo" }
  }
  return { ok: true, motivo: null }
}

/**
 * Las otras lecturas que el bot tuvo para esa chapa, para elegir con un clic:
 * distintas de la actual, con formato válido, de mayor a menor confianza.
 */
function lecturasAlternativas(lecturas, actual, maximo = 4) {
  const vistas = new Map()
  const propia = normalizarDominio(actual)
  for (const lectura of lecturas || []) {
    for (const deteccion of lectura.detecciones || []) {
      for (const c of deteccion.candidatos || []) {
        const texto = normalizarDominio(c.texto)
        if (!texto || !c.formato_valido || texto === propia) continue
        vistas.set(texto, Math.max(vistas.get(texto) || 0, c.score || 0))
      }
    }
  }
  return [...vistas.entries()].sort((a, b) => b[1] - a[1]).slice(0, maximo).map(([t]) => t)
}

/** Lo que la tira marca sobre cada frame: ▶, F1, cruce, F2 y ■, en ese orden. */
function marcasDeLaTira(portal, frameCruce) {
  const marcas = {}
  const poner = (frame, marca) => {
    if (frame === null || frame === undefined) return
    if (!marcas[frame]) marcas[frame] = []
    marcas[frame].push(marca)
  }
  poner(portal.fotoVideoDesde, "▶")
  poner(portal.foto1, "F1")
  poner(frameCruce, "cruce")
  poner(portal.foto2, "F2")
  poner(portal.fotoVideoHasta, "■")
  return marcas
}

/** "Florencio Varela · 186 · cámara B", desde `FOTOS/florencio_varela/3/186/B`. */
function lugarDeLaCamara(clave) {
  const partes = String(clave || "").split("/").filter(Boolean)
  if (partes[0] === "FOTOS") partes.shift()
  if (!partes.length) return ""
  const localidad = partes[0].split("_")
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1)).join(" ")
  const ultima = partes[partes.length - 1]
  const carril = partes.length > 1 && /^[A-Z]$/.test(ultima) ? ultima : null
  const resto = carril ? partes.slice(1, -1) : partes.slice(1)
  const esquina = resto.length ? resto[resto.length - 1] : null
  return [localidad, esquina, carril ? `cámara ${carril}` : null].filter(Boolean).join(" · ")
}

/**
 * Lo que se pierde al anular un caso con varias actas: el caso entero, con las
 * actas de los otros vehículos. Anular solo se ofrece en la primera, así que las
 * demás todavía no salieron.
 */
function avisoDeAnulacion(total) {
  if (!(total > 1)) return null
  return total === 2
    ? "Anula el caso entero: la otra acta tampoco se emite."
    : `Anula el caso entero: las otras ${total - 1} actas tampoco se emiten.`
}

/** La nota con la que un dominio entra al padrón desde la mesa. */
function notaDelPadron(tipo, clave, fecha) {
  return `${tipo}; anulado desde la revisión, ${clave}, ${fecha}`
}

// Para poder testear con `node --test`. En el navegador esta rama no existe.
if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    CAMPOS_DE_FRAME,
    NOMBRE_DE_CAMPO,
    ACERCAMIENTO_DEL_VISOR,
    cajaEn,
    mejorVistaDelVehiculo,
    dentroDelCuadro,
    regionDelVehiculo,
    regionDelSemaforo,
    regionDeLaChapa,
    regionAlrededor,
    puntoOriginal,
    rectanguloEntre,
    estiloDeRecorte,
    cajaEnPorcentajes,
    frameVecino,
    tirPorFrame,
    colorDelFrame,
    formatoTir,
    normalizarDominio,
    cambiosDelActa,
    textoDeCambios,
    avisosParaMirar,
    avisosDeFrames,
    textoDelBotonAprobar,
    puedeAprobar,
    lecturasAlternativas,
    marcasDeLaTira,
    lugarDeLaCamara,
    avisoDeAnulacion,
    notaDelPadron
  }
}
