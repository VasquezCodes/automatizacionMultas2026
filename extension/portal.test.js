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
const { indiceDeOpcion, decidirCamara } = require("./portal.js")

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
