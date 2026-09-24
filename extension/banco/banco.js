/**
 * Banco de pruebas de la mesa de revisión: la monta sobre un caso real archivado,
 * con un portal de mentira en memoria, sin tocar el portal de verdad.
 *
 * Los datos los arma `scripts/banco_mesa.py` en `datos/caso.js`. Se abre
 * `mesa.html` en el navegador —con doble clic alcanza— y la mesa aparece sola.
 *
 * Parámetros de la URL, para mirar cada estado sin clics:
 *   ?k=2&total=3              segunda acta de tres
 *   ?mensaje=texto            la franja roja de un aviso del portal
 *   ?cambio=foto1:17          un campo ya cambiado antes de abrir (varios con coma)
 *   ?capa=frame:20 | anular | oficial
 *   ?editando=1               el dominio en edición
 *   ?sinCamara=1              cámara sin líneas ni semáforo marcado
 *   ?zoom=x1,y1,x2,y2         cámara con el semáforo ya marcado ahí
 *   ?visor=recorte|semaforo   solo el visor; con &simular=1 arrastra solo
 *   ?semaforo=x1,y1,x2,y2     dónde está el semáforo, para simular su marca
 *   ?enviada=1                la aprobación ya se mandó y el portal no avanzó
 *   ?recorteFallido=1         el recorte de esta acta no salió
 */
const caso = window.CASO_DEL_BANCO
const parametros = new URLSearchParams(location.search)
const bitacora = (texto) => {
  document.getElementById("bitacora").textContent += `${texto}\n`
}

const formulario = { ...caso.veredicto.formulario }
for (const par of (parametros.get("cambio") || "").split(",").filter(Boolean)) {
  const [campo, valor] = par.split(":")
  formulario[campo] = campo === "dominio" ? valor : Number(valor)
}

const urlDelFrame = (frame) => {
  const f = caso.frames.find((x) => x.frame === frame)
  return f ? f.url : null
}
const PROPORCION_DEL_PREVIEW = 350 / 376
const recorteDe = (frame, caja) => ({
  url: urlDelFrame(frame),
  region: regionDeRecorte(caja, PROPORCION_DEL_PREVIEW, caso.natural)
})
const donde = caso.veredicto.recuadro_patente || {}
let recorte = donde.caja ? recorteDe(donde.frame, donde.caja) : null

/** El acta como la normaliza `actasDelCaso` en asistente.js. */
function actaDelBanco(v) {
  if (v.actas && v.actas.length) return v.actas[0]
  return {
    formulario: v.formulario, recuadro_patente: v.recuadro_patente || {},
    vehiculo: v.vehiculo || [], patente: v.patente, patente_score: v.patente_score,
    lecturas_patente: v.lecturas_patente || [], frame_cruce: v.frame_cruce,
    tir: v.tir, pasado_foto1: v.pasado_foto1
  }
}

const camara = parametros.get("sinCamara")
  ? { clave: caso.camara.clave, linea: null, salida: [], zoom_semaforo: null }
  : { ...caso.camara }
// ?zoom=x1,y1,x2,y2 simula una cámara con el semáforo ya marcado.
if (parametros.get("zoom")) camara.zoom_semaforo = parametros.get("zoom").split(",").map(Number)

const MOTIVOS_DEL_BANCO = [
  ["VEHICULO_OFICIAL", "Vehículos Oficiales"], ["SIN_DOMINIO", "Sin dominio u obstruido"],
  ["MOTOS", "Motos"], ["SEMAFORO_VERDE", "Semáforo en verde"], ["FUERA_DE_FOCO", "Fuera de foco"],
  ["VEHICULOS_ADELANTADOS", "Vehículos adelantados"], ["SIN_MOVIMIENTO", "Sin Movimiento"],
  ["GIRO_PERMITIDO", "Giro Permitido"], ["REPETIDA", "Secuencia Repetida"],
  ["DOMINIO_EXTRANJERO", "Dominio Extranjero"], ["INVASION_SENDA", "Invasión de Senda Peatonal"],
  ["CONDICION_CLIMATICA", "Condición climática"], ["FUERA_DE_HORARIO", "Fuera de horario"],
  ["PODA_PENDIENTE", "Poda pendiente"]
].map(([clave, texto]) => ({ clave, texto }))

const acciones = {
  leerFormulario: () => ({ ...formulario }),
  framesDisponibles: () => caso.frames.map((f) => f.frame),
  urlDelFrame,
  leerRecorte: () => recorte,
  escribirFrame: async (campo, frame) => {
    formulario[campo] = frame
    bitacora(`escribí ${campo} = ${frame}`)
    return { ok: true, motivo: null }
  },
  escribirDominio: (texto) => {
    formulario.dominio = texto
    bitacora(`escribí dominio = ${texto}`)
    return { ok: true, motivo: null }
  },
  regionDeRecorte: (caja) => regionDeRecorte(caja, PROPORCION_DEL_PREVIEW, caso.natural),
  recortar: async (frame, caja) => {
    recorte = recorteDe(frame, caja)
    bitacora(`recorté f${frame} [${caja}]`)
    return { ok: true, motivo: null }
  },
  guardarSemaforo: async (caja) => {
    bitacora(`semáforo [${caja}]`)
    return { ok: true, motivo: null }
  },
  hayAvisoDelPortal: () => false,
  aprobar: (cambios) => { bitacora(`APROBAR ${JSON.stringify(cambios)}`); cerrarMesa() },
  anular: (clave, padron) => { bitacora(`ANULAR ${clave} ${JSON.stringify(padron)}`); cerrarMesa() },
  siguiente: () => { bitacora("SIGUIENTE"); cerrarMesa() }
}

function abrirLaMesa() {
  if (typeof abrirMesa !== "function") {
    bitacora("mesa.js todavía no está: solo se puede probar el visor (?visor=recorte)")
    return
  }
  const k = Number(parametros.get("k") || 1)
  abrirMesa({
    clave: `banco#${k}`,
    veredicto: caso.veredicto,
    acta: actaDelBanco(caso.veredicto),
    k,
    total: Number(parametros.get("total") || k),
    camara,
    natural: caso.natural,
    motivos: MOTIVOS_DEL_BANCO,
    mensaje: parametros.get("mensaje"),
    enviada: Boolean(parametros.get("enviada")),
    recorteFallido: Boolean(parametros.get("recorteFallido"))
  }, acciones)
  const capa = parametros.get("capa") || ""
  if (capa.startsWith("frame:")) mesa.capa = { tipo: "frame", frame: Number(capa.slice(6)) }
  if (capa === "anular") mesa.capa = { tipo: "anular" }
  if (capa === "oficial") {
    mesa.capa = { tipo: "confirmar", clave: "VEHICULO_OFICIAL", texto: "Vehículos Oficiales",
                  padron: true, tipoOficial: "Policía" }
  }
  if (parametros.get("editando")) mesa.editandoDominio = true
  if (capa || parametros.get("editando")) pintarMesa()
}

async function probarVisor(modo) {
  const semaforo = modo === "semaforo"
  const vehiculo = actaDelBanco(caso.veredicto).vehiculo
  const promesa = abrirVisor({
    titulo: semaforo ? "Marcar el semáforo de esta cámara" : "Recortar la chapa de nuevo",
    instruccion: semaforo ? "Arrastrá un rectángulo que abarque las tres luces"
      : "Arrastrá un rectángulo sobre la chapa",
    textoGuardar: semaforo ? "✓ Guardar para esta cámara" : "✓ Usar este recorte",
    textoPrevia: semaforo ? "Así va a quedar el zoom:" : "Así va a quedar en el acta:",
    frame: semaforo ? formulario.foto1 : donde.frame ?? formulario.foto1,
    frames: semaforo ? null : caso.frames.map((f) => f.frame),
    url: urlDelFrame,
    natural: caso.natural,
    encuadre: semaforo ? null : (f) => {
      const c = cajaEn(vehiculo, f)
      return c ? regionDelVehiculo(c, caso.natural) : null
    },
    permitirCuadroEntero: !semaforo,
    acercarConClic: semaforo,
    vistaPrevia: (f, c) => semaforo
      ? { url: urlDelFrame(f), region: regionDelSemaforo(c, caso.natural) }
      : recorteDe(f, c)
  })
  promesa.then((r) => bitacora(`visor: ${JSON.stringify(r)}`))
  if (parametros.get("simular")) await simularMarca(semaforo)
}

/** Arrastra solo sobre el visor, para poder sacarle una foto sin mouse. */
async function simularMarca(semaforo) {
  const esperar = (ms) => new Promise((listo) => setTimeout(listo, ms))
  const aPantalla = (lienzo, x, y) => {
    const r = lienzo.dataset.region.split(",").map(Number)
    const rect = lienzo.getBoundingClientRect()
    return {
      clientX: rect.left + ((x - r[0]) / (r[2] - r[0])) * rect.width,
      clientY: rect.top + ((y - r[1]) / (r[3] - r[1])) * rect.height
    }
  }
  const arrastrar = async ([x1, y1, x2, y2]) => {
    const lienzo = document.querySelector("#triage-visor .tm-visor-lienzo")
    const disparar = (tipo, punto) => lienzo.dispatchEvent(
      new PointerEvent(tipo, { bubbles: true, pointerId: 1, isPrimary: true, ...punto }))
    disparar("pointerdown", aPantalla(lienzo, x1, y1))
    disparar("pointermove", aPantalla(lienzo, x2, y2))
    disparar("pointerup", aPantalla(lienzo, x2, y2))
    await esperar(50)
  }
  await esperar(300)
  if (semaforo) {
    const [x1, y1, x2, y2] = caso.camara.zoom_semaforo ||
      (parametros.get("semaforo") || "1560,18,1606,92").split(",").map(Number)
    const cx = (x1 + x2) / 2
    const cy = (y1 + y2) / 2
    await arrastrar([cx, cy, cx, cy])   // el clic que acerca
    await arrastrar([x1, y1, x2, y2])
  } else if (donde.caja) {
    await arrastrar(donde.caja)
  }
}

document.getElementById("reabrir").addEventListener("click", abrirLaMesa)
const visor = parametros.get("visor")
if (visor) probarVisor(visor)
else abrirLaMesa()
