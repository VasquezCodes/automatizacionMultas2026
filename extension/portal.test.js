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
  puntosDelArrastre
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


// --- Recuadro de la chapa sobre la miniatura --------------------------------

test("puntosDelArrastre: convierte del cuadro original a la pantalla", () => {
  // El motor da el recuadro en pixeles del cuadro -2560x1440- y la miniatura se
  // muestra a 640x360, o sea un cuarto. Arrastrar con las coordenadas del
  // original pondria el recuadro cuatro veces mas lejos de donde va.
  const { desde, hasta } = puntosDelArrastre(
    { left: 100, top: 50, width: 640, height: 360 },
    { ancho: 2560, alto: 1440 },
    [400, 800, 560, 860]
  )
  assert.deepStrictEqual(desde, { x: 100 + 100, y: 50 + 200 })
  assert.deepStrictEqual(hasta, { x: 100 + 140, y: 50 + 215 })
})

test("puntosDelArrastre: la escala se calcula por eje", () => {
  // Nada garantiza que el portal escale igual el ancho y el alto. Usar una sola
  // escala para los dos deforma el recuadro justo en la direccion equivocada.
  const { hasta } = puntosDelArrastre(
    { left: 0, top: 0, width: 1280, height: 360 },
    { ancho: 2560, alto: 1440 },
    [2560, 1440, 2560, 1440]
  )
  assert.deepStrictEqual(hasta, { x: 1280, y: 360 })
})
