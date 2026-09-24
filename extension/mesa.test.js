/**
 * La parte de la mesa de revisión que decide sin tocar el DOM: qué parte de la
 * foto ampliar, qué cambió contra lo que puso el bot, qué avisar, cuándo se puede
 * aprobar. Un error acá no se ve en la pantalla: se ve en el acta.
 *
 * Corre con `node --test extension/mesa.test.js`, sin instalar nada.
 */
const { test } = require("node:test")
const assert = require("node:assert")
const {
  cajaEn, mejorVistaDelVehiculo, regionDelVehiculo, regionDelSemaforo, regionDeLaChapa,
  regionAlrededor, puntoOriginal, rectanguloEntre, estiloDeRecorte, cajaEnPorcentajes,
  frameVecino, tirPorFrame, colorDelFrame, formatoTir, normalizarDominio,
  cambiosDelActa, textoDeCambios, avisosParaMirar, avisosDeFrames,
  textoDelBotonAprobar, puedeAprobar, lecturasAlternativas, marcasDeLaTira,
  lugarDeLaCamara, notaDelPadron, avisoDeAnulacion
} = require("./mesa_modelo.js")

const NATURAL = { ancho: 2560, alto: 1440 }

// El caso del 24/09 en florencio_varela/186/B: el Fiesta azul MTJ110.
const VEHICULO = [
  { frame: 17, caja: [714, 850, 1230, 1260] },
  { frame: 18, caja: [894, 732, 1310, 1060] },
  { frame: 22, caja: [1486, 314, 1598, 408] }
]

test("cajaEn: la caja de ese frame, o null si el seguimiento no lo vio", () => {
  assert.deepStrictEqual(cajaEn(VEHICULO, 18), [894, 732, 1310, 1060])
  assert.strictEqual(cajaEn(VEHICULO, 19), null)
  assert.strictEqual(cajaEn(undefined, 18), null)
})

test("mejorVistaDelVehiculo: la mas grande que no esta cortada por el borde", () => {
  const conCortada = [...VEHICULO, { frame: 16, caja: [600, 1000, 1400, 1440] }]
  assert.strictEqual(mejorVistaDelVehiculo(conCortada, NATURAL).frame, 17)
})

test("mejorVistaDelVehiculo: si todas tocan el borde, la mas grande igual", () => {
  const cortadas = [{ frame: 1, caja: [0, 0, 100, 100] }, { frame: 2, caja: [0, 0, 300, 300] }]
  assert.strictEqual(mejorVistaDelVehiculo(cortadas, NATURAL).frame, 2)
})

test("mejorVistaDelVehiculo: sin cajas no hay vista", () => {
  assert.strictEqual(mejorVistaDelVehiculo([], NATURAL), null)
  assert.strictEqual(mejorVistaDelVehiculo(undefined, NATURAL), null)
})

test("regionDelVehiculo: la caja con mas aire adelante que atras", () => {
  // 416 de ancho: 25% a cada costado. 328 de alto: 60% arriba, 30% abajo, para
  // que se vea si lo remolcan o si remolca a otro.
  assert.deepStrictEqual(regionDelVehiculo([894, 732, 1310, 1060], NATURAL),
    [790, 535, 1414, 1158])
})

test("regionDelVehiculo: contra el borde se corre hacia adentro en vez de achicarse", () => {
  const r = regionDelVehiculo([0, 1300, 200, 1440], NATURAL)
  assert.ok(r[0] >= 0 && r[1] >= 0 && r[2] <= 2560 && r[3] <= 1440, `${r}`)
  assert.strictEqual(r[2] - r[0], 300, "mantiene el ancho con el margen")
})

test("regionDelSemaforo: un cuadrado con aire alrededor del rectangulo marcado", () => {
  const [x1, y1, x2, y2] = regionDelSemaforo([1560, 100, 1606, 192], NATURAL)
  assert.strictEqual(x2 - x1, y2 - y1, "es cuadrado")
  assert.ok(x1 < 1560 && x2 > 1606 && y1 < 100 && y2 > 192, "contiene al semaforo")
})

test("regionDelSemaforo: arriba de todo se corre hacia abajo y sigue cuadrado", () => {
  const r = regionDelSemaforo([1572, 5, 1593, 60], NATURAL)
  assert.strictEqual(r[1], 0)
  assert.strictEqual(r[2] - r[0], r[3] - r[1])
})

test("regionDeLaChapa: el recuadro con un poco de aire, sin abrirse de mas", () => {
  const [x1, y1, x2, y2] = regionDeLaChapa([882, 895, 1150, 1012], NATURAL)
  assert.ok(x1 < 882 && y1 < 895 && x2 > 1150 && y2 > 1012)
  assert.ok(x2 - x1 < 1.3 * (1150 - 882))
})

test("regionAlrededor: el acercamiento del visor, centrado en el clic y dentro del cuadro", () => {
  assert.deepStrictEqual(regionAlrededor({ x: 1280, y: 720 }, 4, NATURAL), [960, 540, 1600, 900])
  assert.deepStrictEqual(regionAlrededor({ x: 10, y: 10 }, 4, NATURAL), [0, 0, 640, 360])
})

test("puntoOriginal: de la pantalla al pixel del cuadro, segun la region a la vista", () => {
  const rect = { left: 100, top: 50, width: 640, height: 360 }
  assert.deepStrictEqual(puntoOriginal([960, 540, 1600, 900], rect, 100, 50), { x: 960, y: 540 })
  assert.deepStrictEqual(puntoOriginal([960, 540, 1600, 900], rect, 420, 230), { x: 1280, y: 720 })
})

test("rectanguloEntre: da igual para que lado se arrastro", () => {
  assert.deepStrictEqual(rectanguloEntre({ x: 50, y: 80 }, { x: 10, y: 20 }), [10, 20, 50, 80])
})

test("estiloDeRecorte: la imagen se recorta a la region, en porcentajes de su tamano", () => {
  // Porcentajes y no pixeles: asi sirve aunque la imagen venga a otra resolucion,
  // como las miniaturas del banco de pruebas.
  const e = estiloDeRecorte([640, 360, 1920, 1080], NATURAL)
  assert.strictEqual(e.objectViewBox, "inset(25% 25% 25% 25%)")
  assert.strictEqual(e.aspectRatio, "1280 / 720")
})

test("estiloDeRecorte: cada lado sale de su borde del cuadro", () => {
  // arriba 144/1440, derecha (2560-2048)/2560, abajo (1440-1008)/1440, izquierda 256/2560
  assert.strictEqual(estiloDeRecorte([256, 144, 2048, 1008], NATURAL).objectViewBox,
    "inset(10% 20% 30% 10%)")
})

test("cajaEnPorcentajes: el rectangulo dibujado encima, relativo a la region", () => {
  assert.deepStrictEqual(cajaEnPorcentajes([960, 540, 1280, 720], [640, 360, 1920, 1080]), {
    left: "25%", top: "25%", width: "25%", height: "25%"
  })
})

test("frameVecino: el anterior o el siguiente entre los que ofrece el portal", () => {
  const disponibles = [17, 18, 20, 22]
  assert.strictEqual(frameVecino(disponibles, 18, -1), 17)
  assert.strictEqual(frameVecino(disponibles, 18, 1), 20, "salta el 19, que no existe")
  assert.strictEqual(frameVecino(disponibles, 22, 1), null)
  assert.strictEqual(frameVecino(disponibles, 17, -1), null)
})

test("frameVecino: sin frame elegido arranca por la punta", () => {
  assert.strictEqual(frameVecino([3, 4, 5], null, 1), 3)
  assert.strictEqual(frameVecino([3, 4, 5], null, -1), 5)
  assert.strictEqual(frameVecino([], 4, 1), null)
})

test("tirPorFrame y colorDelFrame: rojo, amarillo o sin determinar", () => {
  const tir = tirPorFrame([{ frame: 10, tir: 0 }, { frame: 11, tir: 0.4 }])
  assert.strictEqual(colorDelFrame(tir, 10), "amarillo")
  assert.strictEqual(colorDelFrame(tir, 11), "rojo")
  assert.strictEqual(colorDelFrame(tir, 12), "sin")
  assert.strictEqual(colorDelFrame(tir, null), "sin")
  assert.deepStrictEqual(tirPorFrame(undefined), {})
})

test("formatoTir: con coma, y dice cuando no se sabe", () => {
  assert.strictEqual(formatoTir(3.6), "3,6 s")
  assert.strictEqual(formatoTir(0), "0,0 s")
  assert.strictEqual(formatoTir(undefined), "sin determinar")
})

test("normalizarDominio: mayusculas, sin espacios ni guiones", () => {
  assert.strictEqual(normalizarDominio(" ag 132-mi "), "AG132MI")
  assert.strictEqual(normalizarDominio(null), "")
})

const ACTA_DEL_BOT = {
  formulario: { dominio: "MTJ110", camara: "B", foto1: 18, foto2: 22,
                fotoVideoDesde: 17, fotoVideoHasta: 23 },
  recuadro_patente: { frame: 18, caja: [882, 895, 1150, 1012] }
}
const PORTAL = { ...ACTA_DEL_BOT.formulario }

test("cambiosDelActa: sin tocar nada no hay cambios", () => {
  assert.deepStrictEqual(cambiosDelActa(ACTA_DEL_BOT, { ...PORTAL }), [])
})

test("cambiosDelActa: cada campo distinto, con lo que puso el bot y lo que quedo", () => {
  const portal = { ...PORTAL, foto1: 17, dominio: "MTJ118" }
  assert.deepStrictEqual(cambiosDelActa(ACTA_DEL_BOT, portal), [
    { campo: "foto1", bot: 18, final: 17 },
    { campo: "dominio", bot: "MTJ110", final: "MTJ118" }
  ])
})

test("cambiosDelActa: el dominio se compara normalizado", () => {
  assert.deepStrictEqual(cambiosDelActa(ACTA_DEL_BOT, { ...PORTAL, dominio: "mtj 110" }), [])
})

test("cambiosDelActa: el recorte rehecho en la mesa tambien cuenta", () => {
  const nuevo = { frame: 17, caja: [700, 1000, 800, 1060] }
  assert.deepStrictEqual(cambiosDelActa(ACTA_DEL_BOT, { ...PORTAL }, nuevo), [
    { campo: "recorte", bot: ACTA_DEL_BOT.recuadro_patente, final: nuevo }
  ])
})

test("textoDeCambios: lo que dice la barra antes de aprobar", () => {
  assert.strictEqual(textoDeCambios([]), "Sin cambios: vas a aprobar lo que armó el bot")
  assert.strictEqual(
    textoDeCambios([{ campo: "foto1", bot: 18, final: 17 }, { campo: "dominio", bot: "A", final: "B" }]),
    "Cambiaste: foto1 (f18 → f17) · dominio")
})

const VEREDICTO = { sin_acta: 0, motivo: "cruzó con el rojo iniciado hace 5.0s" }
const ACTA_LIMPIA = { ...ACTA_DEL_BOT, vehiculo: VEHICULO, patente_score: 1, pasado_foto1: 0 }

test("avisosParaMirar: un acta limpia no avisa nada", () => {
  assert.deepStrictEqual(avisosParaMirar({ veredicto: VEREDICTO, acta: ACTA_LIMPIA, portal: PORTAL }), [])
})

test("avisosParaMirar: el vehiculo que quedo sin acta, con el motivo", () => {
  const v = { sin_acta: 1, motivo: "Quedaron 1 sin acta: el del frame 15" }
  const avisos = avisosParaMirar({ veredicto: v, acta: ACTA_LIMPIA, portal: PORTAL })
  assert.strictEqual(avisos.length, 1)
  assert.match(avisos[0], /otro vehículo cruzó en rojo y quedó sin acta/)
  assert.match(avisos[0], /frame 15/)
})

test("avisosParaMirar: foto1 medio pasada, mientras siga siendo la del bot", () => {
  const acta = { ...ACTA_LIMPIA, pasado_foto1: 0.4 }
  assert.match(avisosParaMirar({ veredicto: VEREDICTO, acta, portal: PORTAL })[0], /40% pasado/)
  assert.deepStrictEqual(
    avisosParaMirar({ veredicto: VEREDICTO, acta, portal: { ...PORTAL, foto1: 17 } }), [],
    "si la persona la cambio, el porcentaje ya no habla de esa foto")
})

test("avisosParaMirar: la foto donde el detector no vio al vehiculo", () => {
  assert.deepStrictEqual(
    avisosParaMirar({ veredicto: VEREDICTO, acta: ACTA_LIMPIA, portal: { ...PORTAL, foto2: 23 } }),
    ["en foto2 (f23) el detector no vio al vehículo"])
})

test("avisosParaMirar: un veredicto viejo, sin cajas, avisa una sola vez", () => {
  // Pasa hasta que se reinicia el servicio: la extension ya espera `vehiculo` y
  // el servicio viejo no lo manda. La mesa se arma igual y lo dice.
  const acta = { ...ACTA_DEL_BOT, patente_score: 1 }
  const avisos = avisosParaMirar({ veredicto: VEREDICTO, acta, portal: PORTAL })
  assert.strictEqual(avisos.length, 1)
  assert.match(avisos[0], /no trae el recuadro/)
})

test("avisosParaMirar: patente con menos de 90% de confianza", () => {
  const acta = { ...ACTA_LIMPIA, patente_score: 0.87 }
  assert.deepStrictEqual(avisosParaMirar({ veredicto: VEREDICTO, acta, portal: PORTAL }),
    ["la patente se leyó con 87% de confianza"])
})

const TIR_DEL_CASO = tirPorFrame([
  { frame: 16, tir: 0 }, { frame: 17, tir: 3.4 }, { frame: 18, tir: 3.6 },
  { frame: 22, tir: 6 }, { frame: 23, tir: 7 }
])

test("avisosDeFrames: con los frames del bot, nada", () => {
  assert.deepStrictEqual(avisosDeFrames(PORTAL, TIR_DEL_CASO), [])
})

test("avisosDeFrames: amarillo, y un orden que no cierra", () => {
  assert.deepStrictEqual(avisosDeFrames({ ...PORTAL, foto1: 16 }, TIR_DEL_CASO),
    ["foto1 (f16) está en amarillo", "el video empieza después de foto1"])
  assert.deepStrictEqual(avisosDeFrames({ ...PORTAL, foto1: 23 }, TIR_DEL_CASO),
    ["foto1 quedó después de foto2"])
})

test("avisosDeFrames: sin TIR por frame (servicio viejo) no avisa de mas", () => {
  assert.deepStrictEqual(avisosDeFrames(PORTAL, {}), [])
})

test("avisosDeFrames: un frame sin TIR se avisa cuando los demas lo tienen", () => {
  const tir = tirPorFrame([{ frame: 17, tir: 3.4 }, { frame: 18, tir: 3.6 }, { frame: 23, tir: 7 }])
  assert.deepStrictEqual(avisosDeFrames(PORTAL, tir), ["foto2 (f22) no tiene TIR determinado"])
})

test("textoDelBotonAprobar: dice cuantas actas quedan", () => {
  assert.strictEqual(textoDelBotonAprobar(1, 1), "✓ Aprobar")
  assert.strictEqual(textoDelBotonAprobar(1, 3), "✓ Aprobar y seguir con el acta 2 de 3")
  assert.strictEqual(textoDelBotonAprobar(3, 3), "✓ Aprobar")
})

test("puedeAprobar: con todo escrito y recortado, si", () => {
  assert.deepStrictEqual(puedeAprobar({ portal: PORTAL, hayRecorte: true, escribiendo: false }),
    { ok: true, motivo: null })
})

test("puedeAprobar: un campo que el portal vacio frena, y dice cual", () => {
  const r = puedeAprobar({ portal: { ...PORTAL, foto2: null }, hayRecorte: true, escribiendo: false })
  assert.strictEqual(r.ok, false)
  assert.match(r.motivo, /foto2/)
})

test("puedeAprobar: sin recorte no, porque el portal revienta al enviar", () => {
  const r = puedeAprobar({ portal: PORTAL, hayRecorte: false, escribiendo: false })
  assert.strictEqual(r.ok, false)
  assert.match(r.motivo, /recorte/)
})

test("puedeAprobar: mientras escribe en el portal, no", () => {
  assert.strictEqual(puedeAprobar({ portal: PORTAL, hayRecorte: true, escribiendo: true }).ok, false)
})

test("puedeAprobar: un acta que ya se mando al portal no se aprueba dos veces", () => {
  // El portal dijo "se genero" pero tardo en pasar al caso siguiente: la mesa
  // vuelve con el formulario todavia lleno, y apretar de nuevo emitia otra acta.
  const r = puedeAprobar({ portal: PORTAL, hayRecorte: true, escribiendo: false, enviada: true })
  assert.strictEqual(r.ok, false)
  assert.match(r.motivo, /ya se mandó/)
})

test("puedeAprobar: el recorte que quedo de la acta anterior no cuenta como el de esta", () => {
  // Segunda acta de un caso: si su recorte no salio, el preview del portal puede
  // seguir mostrando la chapa del vehiculo anterior, y el acta saldria con ella.
  const r = puedeAprobar({ portal: PORTAL, hayRecorte: true, escribiendo: false, recorteDeOtraActa: true })
  assert.strictEqual(r.ok, false)
  assert.match(r.motivo, /Recortar de nuevo/)
})

test("lecturasAlternativas: las otras lecturas validas, de mas a menos confianza", () => {
  const lecturas = [
    { detecciones: [{ candidatos: [
      { texto: "UKU155", score: 0.888, formato_valido: true },
      { texto: "DKU155", score: 0.82, formato_valido: true },
      { texto: "UXU155", score: 0.81, formato_valido: true },
      { texto: "UKU1S5", score: 0.9, formato_valido: false }
    ] }] },
    { detecciones: [{ candidatos: [{ texto: "DKU155", score: 0.85, formato_valido: true }] }] }
  ]
  assert.deepStrictEqual(lecturasAlternativas(lecturas, "UKU155"), ["DKU155", "UXU155"])
  assert.deepStrictEqual(lecturasAlternativas(undefined, "UKU155"), [])
})

test("marcasDeLaTira: F1, F2, video y cruce; dos en el mismo frame se apilan", () => {
  const marcas = marcasDeLaTira({ ...PORTAL, fotoVideoDesde: 18 }, 21)
  assert.deepStrictEqual(marcas[18], ["▶", "F1"])
  assert.deepStrictEqual(marcas[21], ["cruce"])
  assert.deepStrictEqual(marcas[22], ["F2"])
  assert.deepStrictEqual(marcas[23], ["■"])
})

test("lugarDeLaCamara: la clave dicha como se lee", () => {
  assert.strictEqual(lugarDeLaCamara("FOTOS/florencio_varela/3/186/B"),
    "Florencio Varela · 186 · cámara B")
  assert.strictEqual(lugarDeLaCamara("FOTOS/pocito/3/814"), "Pocito · 814")
  assert.strictEqual(lugarDeLaCamara(undefined), "")
})

test("avisoDeAnulacion: con varias actas, anular se lleva el caso entero y lo dice", () => {
  // Quien anula al patrullero de la acta 1 espera que el auto de la acta 2 se
  // multe igual. No: anular cierra el caso, y las otras actas no salen.
  assert.strictEqual(avisoDeAnulacion(1), null)
  assert.match(avisoDeAnulacion(2), /la otra acta/)
  assert.match(avisoDeAnulacion(3), /las otras 2 actas/)
})

test("notaDelPadron: de donde salio el dato, para poder revisarlo despues", () => {
  assert.strictEqual(notaDelPadron("Policía", "FOTOS/pocito/3/814/B", "2026-09-24"),
    "Policía; anulado desde la revisión, FOTOS/pocito/3/814/B, 2026-09-24")
})
