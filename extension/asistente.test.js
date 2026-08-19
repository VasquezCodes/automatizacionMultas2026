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
const {
  escaparHtml,
  claseDecision,
  textoPatente,
  destinoDecision,
  htmlBotonCompletar,
  htmlBotonesRecorte,
  arranque,
  vigia,
  SELECTOR_DESENLACES,
  DESENLACES
} = require("./asistente.js")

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

test("textoPatente: la que el motor no da por confiable se marca aunque el score sea alto", () => {
  // El motor la rechazo y el caso salio a REVISION con el motivo puntual. Si el
  // panel la muestra limpia porque el score es alto, esa advertencia no llega a
  // nadie. Pasa de verdad: dos frames que discrepan en una letra ambigua dan
  // lecturas de 0.96 y 0.95, las dos altas, y una de las dos esta mal.
  const html = textoPatente({
    patente: "AB12CD", patente_score: 0.94, patente_valida: false
  })
  assert.ok(html.includes("triage-patente-dudosa"))
  assert.ok(html.includes("no la da por confiable"))
  assert.ok(html.includes("AB12CD (94%)"))
})

test("textoPatente: no confiable y score bajo son dos advertencias distintas", () => {
  const html = textoPatente({
    patente: "AB12CD", patente_score: 0.4, patente_valida: false
  })
  assert.ok(html.includes("no la da por confiable"), "falta la marca de confiabilidad")
  assert.ok(html.includes("revisar"), "falta la marca de confianza baja")
  assert.strictEqual(html.split("<br>").length, 3, "son dos renglones, no uno solo")
})

test("textoPatente: sin la bandera marca igual, que es el lado seguro", () => {
  // Si el campo dejara de viajar, callarse mostraria como buena una patente que
  // nadie valido. Marcar de mas cuesta una mirada; marcar de menos, una multa.
  const html = textoPatente({ patente: "AB123CD", patente_score: 0.99 })
  assert.ok(html.includes("triage-patente-dudosa"))
})

test("destinoDecision: con la fila abierta, la decision va al registro", () => {
  const destino = destinoDecision({ fila_id: 7 }, "APROBADO", true)
  assert.strictEqual(destino.fila_id, 7)
  assert.strictEqual(destino.pendiente, null)
})

test("destinoDecision: decidido durante el analisis, se recuerda", () => {
  // El analisis tarda 20-30s y la fila del registro recien se crea cuando
  // `/analizar` responde: hasta entonces la decision no tiene contra que
  // anotarse. Los casos que se deciden en ese rato no son cualquiera:
  // son los obvios y los CIEGOS, donde el operador no tiene ningun motivo para
  // esperar un panel que no le va a mostrar nada. Descartarlos se come justo la
  // parte facil de la muestra ciega, que es la unica medicion sin contaminar.
  const destino = destinoDecision({ cargando: true }, "APROBADO", true)
  assert.strictEqual(destino.fila_id, null)
  assert.strictEqual(destino.pendiente, "APROBADO")
})

test("destinoDecision: sin analisis en curso ni fila, se descarta", () => {
  // El analisis termino en error: nunca va a haber `fila_id` para este caso.
  // Recordarlo lo anotaria contra el caso siguiente, que es peor que perderlo.
  const destino = destinoDecision({ error: "no respondio" }, "APROBADO", false)
  assert.strictEqual(destino.fila_id, null)
  assert.strictEqual(destino.pendiente, null)
})

test("destinoDecision: saltear se recuerda igual que decidir", () => {
  // SALTEADO tambien se registra: el servicio lo cuenta aparte, no como
  // desacuerdo. Perderlo seria perder que el caso no era obvio para nadie.
  assert.strictEqual(
    destinoDecision({ cargando: true }, "SALTEADO", true).pendiente, "SALTEADO")
})

test("el filtro de desenlaces mira los ids, no los tags", () => {
  // El diseno del portal solo garantiza los ids. En `multas-copilot`
  // `#aprobar_next_Btn` se castea a HTMLElement, no a HTMLButtonElement: si
  // alguno es un <a> o un <div>, un filtro por tag no registra nada y no da
  // ninguna senal de que dejo de registrar.
  assert.ok(!/input|button/i.test(SELECTOR_DESENLACES))
  for (const id of Object.keys(DESENLACES)) {
    assert.ok(SELECTOR_DESENLACES.includes(`#${id}`), `falta ${id}`)
  }
})

test("el boton de completar se dibuja deshabilitado si hay un llenado en curso", () => {
  // `pintar()` reescribe el panel entero, asi que el `disabled` que se pone al
  // hacer clic se pierde en el siguiente repintado. Plegar y desplegar el panel
  // mientras se espera la recarga de los desplegables --hasta 5s, y es un gesto
  // natural mientras se espera-- devolvia un boton habilitado y permitia una
  // segunda corrida encima de la primera: la misma carrera de dos llenados
  // pisandose, con el panel reportando exito y los selects vacios. El estado
  // vive en el modulo y el render lo consulta.
  assert.ok(htmlBotonCompletar(true).includes("disabled"))
  assert.ok(!htmlBotonCompletar(false).includes("disabled"))
})

test("el boton en curso dice que esta trabajando", () => {
  assert.ok(htmlBotonCompletar(true).includes("Completando"))
  assert.ok(htmlBotonCompletar(false).includes("Completar formulario"))
})

test("el boton siempre conserva su id, que es de donde lo agarra el panel", () => {
  for (const enCurso of [true, false]) {
    assert.ok(htmlBotonCompletar(enCurso).includes('id="triage-completar"'))
  }
})

test("arranque: una camara calibrada va derecho al analisis", () => {
  assert.deepStrictEqual(arranque({ clave: "eva-peron-3089", calibrada: true }), {
    accion: "analizar"
  })
})

test("arranque: una camara sin calibrar pide los clics antes de analizar", () => {
  // Analizar primero seria gastar 20-30 s y cuota de dos APIs para terminar en
  // "camara sin calibrar". La calibracion es perezosa a proposito: se pide en el
  // momento en que aparece una camara nueva.
  assert.deepStrictEqual(arranque({ clave: "9-de-julio-1200", calibrada: false }), {
    accion: "calibrar",
    clave: "9-de-julio-1200"
  })
})

test("arranque: si no se pudo preguntar, se analiza igual", () => {
  // Sin respuesta la causa es casi siempre el servicio caido, y entonces el
  // analisis falla solo y muestra el aviso de siempre con cómo levantarlo.
  // Bloquear con "calibrá" mandaria al operador a marcar lineas que no se van a
  // poder guardar.
  assert.deepStrictEqual(arranque(null), { accion: "analizar" })
})





test("vigia: la camara se pregunta apenas aparece la rafaga", () => {
  // La camara sale de la RUTA de la URL, igual en todos los frames: se sabe con
  // una sola miniatura. Esperar a que la rafaga termine de cargar para recien ahi
  // preguntar si hay que calibrar era demora pura.
  const mirar = vigia()
  assert.deepStrictEqual(mirar("caso-a"), { nuevo: true, listo: false })
})

test("vigia: el analisis espera a que la rafaga deje de crecer", () => {
  const mirar = vigia()
  assert.strictEqual(mirar("caso-a").listo, false)
  assert.strictEqual(mirar("caso-a").listo, false)
  assert.strictEqual(mirar("caso-a").listo, true, "quieta dos vueltas: ya cargo")
})

test("vigia: ninguna de las dos señales se repite para el mismo caso", () => {
  // Sin esto se re-analizaria cada vuelta para siempre: 10-20 s de computo y
  // cuota de dos APIs por vez.
  const mirar = vigia()
  ;["caso-a", "caso-a", "caso-a"].forEach(mirar)
  assert.deepStrictEqual(mirar("caso-a"), { nuevo: false, listo: false })
  assert.deepStrictEqual(mirar("caso-a"), { nuevo: false, listo: false })
})

test("vigia: el caso siguiente dispara las dos aunque la pagina no recargue", () => {
  // El portal cambia de caso sin navegar, asi que un arranque de una sola vez
  // nunca se volvia a disparar y el operador veia el veredicto del caso anterior.
  const mirar = vigia()
  ;["caso-a", "caso-a", "caso-a"].forEach(mirar)
  assert.deepStrictEqual(mirar("caso-b"), { nuevo: true, listo: false })
  assert.strictEqual(mirar("caso-b").listo, false)
  assert.strictEqual(mirar("caso-b").listo, true)
})

test("vigia: sin miniaturas no hay nada que preguntar ni que analizar", () => {
  const mirar = vigia()
  assert.deepStrictEqual(mirar(null), { nuevo: false, listo: false })
})


test("htmlBotonesRecorte: uno por foto con recuadro", () => {
  const html = htmlBotonesRecorte(
    { foto1: [10, 20, 70, 40], foto2: [30, 25, 95, 47] },
    { foto1: 12, foto2: 21 }
  )
  assert.ok(html.includes('data-foto="foto1"'))
  assert.ok(html.includes('data-frame="12"'))
  assert.ok(html.includes('data-foto="foto2"'))
  assert.ok(html.includes('data-frame="21"'))
})

test("htmlBotonesRecorte: sin recuadro no ofrece nada", () => {
  // Que el motor no haya podido ubicar la chapa no es un error que valga
  // molestar: el operador recorta a mano como siempre.
  assert.strictEqual(htmlBotonesRecorte({}, { foto1: 12, foto2: 21 }), "")
  assert.strictEqual(htmlBotonesRecorte(undefined, { foto1: 12 }), "")
})

test("htmlBotonesRecorte: sin la foto elegida no se ofrece esa", () => {
  const html = htmlBotonesRecorte({ foto2: [1, 2, 3, 4] }, { foto1: null, foto2: 9 })
  assert.ok(!html.includes('data-foto="foto1"'))
  assert.ok(html.includes('data-foto="foto2"'))
})
