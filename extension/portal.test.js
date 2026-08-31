/**
 * Los valores de las opciones del portal NO son indices: son rutas de archivo.
 * Asignar `select.value = 5` no hace nada. Traducir mal esto pone el frame
 * equivocado en un acta, sin ninguna señal de que algo salio mal, asi que es la
 * pieza que mas merece un test.
 *
 * Corre con `node --test extension/portal.test.js`, sin instalar nada.
 */
const { test } = require("node:test")
const assert = require("node:assert")
const {
  indiceDeOpcion,
  decidirCamara,
  decidirDominio,
  esperarOpciones,
  encuadreDelPreview,
  ANCHO_ESTANDAR,
  HOLGURA_SOBRE_LA_CHAPA
} = require("./portal.js")

test("saca el indice de frame del nombre del archivo", () => {
  assert.strictEqual(
    indiceDeOpcion("FOTOS/florencio_varela/3/191/W15_025B.jpg"), 25)
  assert.strictEqual(indiceDeOpcion("algo/W15_00A.jpg"), 0)
})

test("tolera el token de acceso pegado al nombre", () => {
  assert.strictEqual(indiceDeOpcion("x/W15_007A.jpg?sig=abc&se=2026"), 7)
})

test("devuelve -1 cuando el valor no es una ruta de frame", () => {
  assert.strictEqual(indiceDeOpcion(""), -1)
  assert.strictEqual(indiceDeOpcion("Seleccione..."), -1)
})

test("decidirCamara: elemento no existe", () => {
  const resultado = decidirCamara("Berazategui", false)
  assert.strictEqual(resultado.escrito, null)
  assert.strictEqual(resultado.faltante, "camara (elemento no encontrado)")
})

test("decidirCamara: valor no viene en formulario", () => {
  const resultado = decidirCamara(undefined, true)
  assert.strictEqual(resultado.escrito, null)
  assert.strictEqual(resultado.faltante, "camara")
})

test("decidirCamara: ambas cosas existen", () => {
  const resultado = decidirCamara("Berazategui", true)
  assert.strictEqual(resultado.escrito, "camara")
  assert.strictEqual(resultado.faltante, null)
})

test("decidirDominio: elemento no existe", () => {
  const resultado = decidirDominio("AB123CD", false)
  assert.strictEqual(resultado.escrito, null)
  assert.ok(resultado.faltante.startsWith("dominio"))
})

test("decidirDominio: el motor no leyo la patente", () => {
  // Pasa en TODA revision con evidencia: `formulario.dominio` viene null por
  // construccion. Omitirlo en silencio hacia que el panel dijera "Complete
  // camara, foto1=4, foto2=9" sin mencionar el campo que identifica a quien se
  // multa.
  const resultado = decidirDominio(null, true)
  assert.strictEqual(resultado.escrito, null)
  assert.ok(resultado.faltante.startsWith("dominio"))
})

test("decidirDominio: ambas cosas existen", () => {
  const resultado = decidirDominio("AB123CD", true)
  assert.strictEqual(resultado.escrito, "dominio")
  assert.strictEqual(resultado.faltante, null)
})

/** Desplegable de mentira: solo `options`, que es lo unico que se le mira. */
function selectFalso(cantidad) {
  return { options: Array.from({ length: cantidad }, (_, i) => ({ value: `f${i}` })) }
}

test("esperarOpciones: opciones viejas en pantalla no son una recarga", async () => {
  // El portal ya trae los desplegables poblados, o es el segundo clic del boton
  // y siguen las opciones del primer llenado: la cantidad de opciones no
  // distingue "repoblo" de "estaban desde antes".
  const select = selectFalso(9)
  const resultado = await esperarOpciones({
    select,
    intentos: 3,
    observar: () => () => {},
    demorar: (fn) => fn()
  })
  assert.strictEqual(resultado.recargo, false)
})

test("no ver la recarga NO impide escribir los frames", async () => {
  // Se probo lo contrario -no escribir hasta ver la recarga- y en una camara
  // real del portal la recarga no ocurre nunca: los desplegables ya vienen
  // poblados. Los cuatro frames quedaban sin escribir y el panel reportaba "el
  // portal no repoblo los frames de esta camara" en los cuatro, o sea que la
  // herramienta se volvia inutil justo en lo que mas sirve.
  const resultado = await esperarOpciones({
    select: selectFalso(9),
    intentos: 2,
    observar: () => () => {},
    demorar: (fn) => fn()
  })
  assert.strictEqual(resultado.motivo, null,
    "sin recarga no hay motivo de falla: no es una falla")
})

test("esperarOpciones: informa la recarga cuando el portal repuebla de verdad", async () => {
  const select = selectFalso(1)
  let avisarCambio = null
  let cortado = false
  const resultado = await esperarOpciones({
    select,
    intentos: 5,
    observar: (_sel, alCambiar) => {
      avisarCambio = alCambiar
      return () => (cortado = true)
    },
    demorar: (fn) => {
      Object.assign(select, selectFalso(9))
      avisarCambio()
      fn()
    }
  })
  assert.strictEqual(resultado.recargo, true)
  assert.strictEqual(cortado, true, "deja de observar al terminar")
})

test("esperarOpciones: sin desplegable no inventa una recarga", async () => {
  const resultado = await esperarOpciones({ select: null })
  assert.strictEqual(resultado.recargo, false)
  assert.ok(resultado.motivo)
})





// --- Encuadre del preview ---------------------------------------------------

test("encuadreDelPreview: la cuenta es la misma que hace el portal", () => {
  // Medido sobre un recorte manual real: ventana 376.33x350, imagen 2560x1440, y
  // el portal dejo `width:2294 height:1343 margin-left:-1251 margin-top:-983`. De
  // ahi se despeja que la region elegida iba de (1396, 1054) a (1816, 1429), o
  // sea 420 px de ancho.
  //
  // Lo que se cuida aca es esa cuenta -de una region a los tres numeros que el
  // portal escribe en el estilo-, NO cuanto mide la region. Por eso el ancho del
  // recuadro se despeja de la holgura en vez de escribirse a mano: cuando la
  // holgura se movio de 1.2 a 0.9 este test se cayo por pinchar la constante en
  // un literal, sin que la cuenta que le importa hubiera cambiado en nada.
  const ancho = 420 / HOLGURA_SOBRE_LA_CHAPA
  const centro = 1606
  const e = encuadreDelPreview(
    [centro - ancho / 2, 1180, centro + ancho / 2, 1303],
    { ancho: 376.33, alto: 350 },
    { ancho: 2560, alto: 1440 }
  )
  assert.ok(Math.abs(e.width - 2294) <= 12, `width ${e.width}`)
  assert.ok(Math.abs(e.marginLeft + 1251) <= 12, `marginLeft ${e.marginLeft}`)
})

test("encuadreDelPreview: la region queda centrada en el recuadro", () => {
  // Reemplaza a un "la chapa entra en la region" que comparaba la region contra
  // el recuadro ENTERO. Eso valia mientras la holgura era mayor a 1, y dejo de
  // valer al bajarla: con 0.9 la region es a proposito mas angosta que la caja.
  //
  // No recorta la chapa igual, porque la caja del detector no es la chapa: mide
  // cerca del doble, y abarca hasta los focos. Lo que hay que cuidar entonces no
  // es que entre la caja, es que el recorte no se corra del centro, que es donde
  // la chapa esta.
  const recuadro = [1431, 1180, 1781, 1303]
  const e = encuadreDelPreview(
    recuadro, { ancho: 376, alto: 350 }, { ancho: 2560, alto: 1440 })
  const centroCaja = (recuadro[0] + recuadro[2]) / 2
  const centroRegion = (e.region[0] + e.region[2]) / 2
  assert.ok(Math.abs(centroRegion - centroCaja) <= 1,
    `la region se corrio: ${centroRegion} contra ${centroCaja}`)
})

test("encuadreDelPreview: el recorte no deforma la imagen", () => {
  // El eje Y a proposito NO reproduce el recorte manual. Ese tenia proporcion
  // libre -420x375 contra una ventana de 376x350- y el portal lo estira para
  // llenarla: escala 0.896 a lo ancho contra 0.933 a lo alto, o sea que la foto
  // del acta sale deformada. Se usa la proporcion de la ventana, que da la misma
  // escala en los dos ejes.
  const ventana = { ancho: 376, alto: 350 }
  const natural = { ancho: 2560, alto: 1440 }
  const e = encuadreDelPreview([1571, 1230, 1641, 1253], ventana, natural)
  const ex = e.width / natural.ancho
  const ey = e.height / natural.alto
  assert.ok(Math.abs(ex - ey) < 0.005, `escalas distintas: ${ex} vs ${ey}`)
})

test("encuadreDelPreview: una chapa contra el borde no se sale del cuadro", () => {
  // Es el caso de los vehiculos mas cercanos, que son justo los que mejor se leen.
  const e = encuadreDelPreview(
    [10, 1400, 80, 1425],
    { ancho: 376, alto: 350 },
    { ancho: 2560, alto: 1440 }
  )
  const [rx, ry, rx2, ry2] = e.region
  assert.ok(rx >= 0 && ry >= 0, `esquina ${rx},${ry}`)
  assert.ok(rx2 <= 2560 && ry2 <= 1440, `esquina ${rx2},${ry2}`)
  assert.ok(e.marginLeft <= 0 && e.marginTop <= 0, "los margenes tiran hacia adentro")
})

test("encuadreDelPreview: una chapa chica igual da una region mirable", () => {
  // Con la chapa pelada -60x22- el acta saldria con un zoom donde no se ve mas
  // que las letras deformadas, y esa foto existe para reconocer el vehiculo.
  const e = encuadreDelPreview(
    [1200, 700, 1260, 722],
    { ancho: 376, alto: 350 },
    { ancho: 2560, alto: 1440 }
  )
  // Contra la constante y no contra un literal: el ancho estandar se fue bajando
  // -280, 220, 190- mirando actas reales, y lo que este test cuida es que la
  // region NO sea la chapa pelada, no cuanto mide hoy.
  assert.ok(e.region[2] - e.region[0] >= ANCHO_ESTANDAR,
    "la region no es la chapa pelada")
})


// --- un recortador por acta -------------------------------------------------
//
// Con varias actas sobre la misma rafaga hay que recortar una chapa por vehiculo,
// en frames distintos. El recortador de la primera puede quedar abierto, y
// entonces "hay un solo recortador, es el mio" deja de ser cierto.

const { recortadorDe } = require("./portal.js")

/** Un `document` de mentira con los holders que se le pidan. */
function paginaConHolders(rutas) {
  const holders = rutas.map((ruta) => {
    const h = {
      _ruta: ruta,
      querySelector: (sel) => (sel === "img" ? { src: ruta } : null),
      querySelectorAll: () => [
        { getBoundingClientRect: () => ({ width: 400, height: 300 }) }
      ]
    }
    return h
  })
  return {
    holders,
    doc: { querySelectorAll: (sel) => (sel === ".jcrop-holder" ? holders : []) }
  }
}

function conDocumento(doc, fn) {
  const antes = global.document
  global.document = doc
  try {
    return fn()
  } finally {
    global.document = antes
  }
}

test("recortadorDe: elige por ruta cuando coincide", () => {
  const { doc } = paginaConHolders(["x/W15_003A.jpg", "x/W15_009A.jpg"])
  const r = conDocumento(doc, () => recortadorDe({ src: "x/W15_009A.jpg?sig=z" }))
  assert.strictEqual(r.img.src, "x/W15_009A.jpg")
})

test("recortadorDe: con un solo recortador y sin previos, es el nuestro", () => {
  // La copia puede llegar con otra ruta. Exigir coincidencia dejaba el recorte
  // sin hacer, y con una sola acta por rafaga no habia ninguno abierto de antes.
  const { doc } = paginaConHolders(["x/copia_rara.jpg"])
  const r = conDocumento(doc, () => recortadorDe({ src: "x/W15_003A.jpg" }))
  assert.ok(r, "deberia agarrar el unico que hay")
})

test("recortadorDe: NO se lleva el recortador que quedo abierto de la acta anterior", () => {
  // El bug: la acta 2 pide el frame 9, no coincide por ruta con el holder del
  // frame 3 que quedo abierto, y caia en el respaldo del unico. Resultado: el
  // acta del segundo vehiculo con el recorte del primero, y sin ninguna señal.
  const { doc, holders } = paginaConHolders(["x/W15_003A.jpg"])
  const previos = new Set(holders)
  const r = conDocumento(doc, () =>
    recortadorDe({ src: "x/W15_009A.jpg" }, previos)
  )
  assert.strictEqual(r, null, "prefiere no recortar antes que recortar el frame ajeno")
})

test("recortadorDe: si aparece uno nuevo despues del click, ese si", () => {
  const viejo = paginaConHolders(["x/W15_003A.jpg"])
  const previos = new Set(viejo.holders)
  // El portal abre el de la acta 2 con una ruta que no coincide (otra copia).
  const ahora = paginaConHolders(["x/W15_003A.jpg", "x/copia_de_la_2.jpg"])
  ahora.holders[0] = viejo.holders[0]        // el viejo sigue siendo el mismo nodo
  const r = conDocumento(ahora.doc, () =>
    recortadorDe({ src: "x/W15_009A.jpg" }, previos)
  )
  assert.ok(r, "el nuevo es el nuestro")
  assert.strictEqual(r.img.src, "x/copia_de_la_2.jpg")
})
