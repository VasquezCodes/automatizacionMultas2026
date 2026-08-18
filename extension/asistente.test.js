/**
 * Funciones puras del escalón 2: lo que decide color, texto y escapado antes de
 * ir a innerHTML. Un error acá no rompe el semáforo (eso lo prueba el motor,
 * en Python), pero sí puede colar HTML del servicio en la página o mezclar
 * REVISION con NO_INFRACCION, que es justo lo que el operador tiene que poder
 * distinguir de un vistazo.
 *
 * Corre con `node --test extension/asistente.test.js`, sin instalar nada.
 */
const { test } = require("node:test")
const assert = require("node:assert")
const { escaparHtml, claseDecision, textoPatente } = require("./asistente.js")

test("escaparHtml deja intacto el texto sin caracteres especiales", () => {
  assert.strictEqual(escaparHtml("AB123CD"), "AB123CD")
})

test("escaparHtml escapa los cinco caracteres peligrosos de innerHTML", () => {
  assert.strictEqual(
    escaparHtml(`<b>a & "b" 'c'</b>`),
    "&lt;b&gt;a &amp; &quot;b&quot; &#39;c&#39;&lt;/b&gt;"
  )
})

test("escaparHtml no deja pasar una inyección con motivo/patente hostiles", () => {
  const motivo = `<img src=x onerror=alert(1)>`
  assert.ok(!escaparHtml(motivo).includes("<img"))
})

test("escaparHtml convierte valores no-string, como los índices de frame", () => {
  assert.strictEqual(escaparHtml(25), "25")
})

test("claseDecision: INFRACCION es roja", () => {
  assert.strictEqual(claseDecision("INFRACCION"), "triage-rojo")
})

test("claseDecision: REVISION tiene su propia clase, distinta de NO_INFRACCION", () => {
  const revision = claseDecision("REVISION")
  const noInfraccion = claseDecision("NO_INFRACCION")
  assert.strictEqual(revision, "triage-revision")
  assert.strictEqual(noInfraccion, "triage-amarillo")
  assert.notStrictEqual(revision, noInfraccion)
})

test("textoPatente: sin patente leída", () => {
  assert.strictEqual(textoPatente({ patente: null, patente_score: 0 }), "sin leer")
})

test("textoPatente: por debajo del objetivo del motor (0.90) se marca para revisar", () => {
  const html = textoPatente({
    patente: "AB123CD", patente_score: 0.75, patente_valida: true
  })
  assert.ok(html.includes("triage-patente-dudosa"))
  assert.ok(html.includes("revisar"))
  assert.ok(html.includes("AB123CD (75%)"))
})

test("textoPatente: en el objetivo o por encima no se marca", () => {
  const html = textoPatente({
    patente: "AB123CD", patente_score: 0.9, patente_valida: true
  })
  assert.ok(!html.includes("triage-patente-dudosa"))
  assert.strictEqual(html, "AB123CD (90%)")
})

test("textoPatente escapa el texto de la patente", () => {
  const html = textoPatente({
    patente: "<b>AB123CD</b>", patente_score: 0.95, patente_valida: true
  })
  assert.ok(!html.includes("<b>AB123CD</b>"))
  assert.ok(html.includes("&lt;b&gt;"))
})

test("textoPatente: formato invalido se marca aunque el score sea alto", () => {
  // El motor la dio por invalida y el caso salio a REVISION con el motivo "no se
  // reconocio una patente con formato argentino valido". Si el panel la muestra
  // limpia porque el score es alto, la advertencia del motor no llega a nadie.
  const html = textoPatente({
    patente: "AB12CD", patente_score: 0.94, patente_valida: false
  })
  assert.ok(html.includes("triage-patente-dudosa"))
  assert.ok(html.includes("formato argentino"))
  assert.ok(html.includes("AB12CD (94%)"))
})

test("textoPatente: formato invalido y score bajo son dos advertencias distintas", () => {
  const html = textoPatente({
    patente: "AB12CD", patente_score: 0.4, patente_valida: false
  })
  assert.ok(html.includes("formato argentino"), "falta la marca de formato")
  assert.ok(html.includes("revisar"), "falta la marca de confianza baja")
  assert.strictEqual(html.split("<br>").length, 3, "son dos renglones, no uno solo")
})

test("textoPatente: sin la bandera marca igual, que es el lado seguro", () => {
  // Si el campo dejara de viajar, callarse mostraria como buena una patente que
  // nadie valido. Marcar de mas cuesta una mirada; marcar de menos, una multa.
  const html = textoPatente({ patente: "AB123CD", patente_score: 0.99 })
  assert.ok(html.includes("triage-patente-dudosa"))
})
