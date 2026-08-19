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
  encuadreDelPreview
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
  // Se le pide el mismo encuadre a partir de un recuadro de 350 px centrado ahi
  // -uno tan ancho que pisa la medida estandar y manda la holgura, dando esos
  // 420- y tiene que devolver los mismos numeros en el eje X.
  const e = encuadreDelPreview(
    [1431, 1180, 1781, 1303],
    { ancho: 376.33, alto: 350 },
    { ancho: 2560, alto: 1440 }
  )
  assert.ok(Math.abs(e.width - 2294) <= 12, `width ${e.width}`)
  assert.ok(Math.abs(e.marginLeft + 1251) <= 12, `marginLeft ${e.marginLeft}`)
  assert.ok(e.region[0] <= 1431 && e.region[2] >= 1781, "la chapa entra en la region")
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
  assert.ok(e.region[2] - e.region[0] >= 220, "la region no es la chapa pelada")
})
