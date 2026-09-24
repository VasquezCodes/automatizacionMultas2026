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
  arranque,
  vigia,
  botonDeAprobar,
  desenlaceDelBot,
  actaTrasElClic,
  APRUEBA_SOLO,
  avisaConSonido,
  partituraDeAviso,
  actasDelCaso,
  actaCargable,
  secuenciaDeBotones,
  cargarActa,
  nombreDelDesenlace,
  aceptarAviso,
  SELECTOR_ACEPTAR,
  SELECTOR_CUERPO_AVISO,
  esSecuenciaRepetida,
  motivoDeRepetida,
  anularPorRepetida,
  dialogoDeAnulacion,
  cerrarAnulacion,
  MOTIVO_SECUENCIA_REPETIDA,
  MOTIVOS_DE_ANULACION,
  opcionDeMotivo,
  anularPorMotivo,
  planDeAnulacion,
  hayQueTocarElFormulario,
  ID_SIGUIENTE,
  ID_APROBAR,
  ID_APROBAR_Y_GENERAR_OTRA,
  SELECTOR_DESENLACES,
  DESENLACES,
  motivosDelMenu,
  motivoConocido,
  destinoTrasAprobar,
  esAvisoDeExito,
  planDeAprobacion,
  mesaCorrespondeAlCaso,
  aprobarDesdeLaMesa,
  siguienteDesdeLaMesa,
  alClicEnDesenlace,
  reaperturaSinAvance,
  mesaTrasCargar,
  enviarCorrecciones,
  enviarAlPadron,
  tomarAvisosPendientes,
  abrirMesaDelActa,
  anularDesdeLaMesa,
  cerrarTrasAprobar,
  alAparecer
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

test("claseDecision: ANULAR tiene su propia clase, distinta de NO_INFRACCION", () => {
  // Es el unico desenlace que cierra un expediente sin vuelta. Pintado igual que
  // NO_INFRACCION, el operador que mira trabajar al bot no puede distinguir de un
  // vistazo un caso CERRADO PARA SIEMPRE de uno diferido a la cola.
  const anular = claseDecision("ANULAR")
  assert.strictEqual(anular, "triage-anulado")
  assert.notStrictEqual(anular, claseDecision("NO_INFRACCION"))
  assert.notStrictEqual(anular, claseDecision("REVISION"))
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






/**
 * Un `document` de mentira con los botones que se le pidan, por id.
 *
 * Alcanza con `querySelector` sobre `#id` porque es lo unico que hace
 * `botonDeAprobar`, y lo que se prueba es CUAL elige teniendo los dos delante.
 */
function paginaCon(...ids) {
  const botones = new Map(ids.map((id) => [id, { id, apretado: false }]))
  return {
    querySelector(selector) {
      return botones.get(selector.replace(/^#/, "")) || null
    }
  }
}

test("botonDeAprobar: con los dos botones en la pagina, elige el de aprobar solo", () => {
  // El bug que motivo este test: el asistente aprieta "Aprobar y Generar otra",
  // que aprueba Y deja armada otra acta sobre la misma rafaga. Los dos botones
  // conviven en el portal, asi que una cadena de selectores mal ordenada agarra
  // el equivocado sin que nada falle.
  const doc = paginaCon(ID_APROBAR_Y_GENERAR_OTRA, ID_APROBAR)
  assert.strictEqual(botonDeAprobar(doc).id, ID_APROBAR)
})

test("botonDeAprobar: sin el boton de aprobar, no cae en el de generar otra", () => {
  // Preferir no aprobar antes que apretar uno cuyo efecto de mas nadie pidio: el
  // caso cae en saltearSolo y vuelve a la cola, que es reversible.
  const doc = paginaCon(ID_APROBAR_Y_GENERAR_OTRA)
  assert.strictEqual(botonDeAprobar(doc), null)
})

test("los dos ids de aprobar son distintos y los dos cuentan como APROBADO", () => {
  // DESENLACES observa lo que hizo una PERSONA: ahi los dos son una aprobacion.
  // La distincion importa solo al elegir cual apretar, que es otra funcion.
  assert.notStrictEqual(ID_APROBAR, ID_APROBAR_Y_GENERAR_OTRA)
  assert.strictEqual(DESENLACES[ID_APROBAR], "APROBADO")
  assert.strictEqual(DESENLACES[ID_APROBAR_Y_GENERAR_OTRA], "APROBADO")
})


/** Un acta entera, como la manda el motor cuando pudo con todo. */
function actaLlena(foto1 = 3) {
  return {
    formulario: {
      dominio: "AB123CD",
      camara: "A",
      foto1,
      foto2: foto1 + 5,
      fotoVideoDesde: foto1 - 1,
      fotoVideoHasta: foto1 + 7
    },
    recuadro_patente: { frame: foto1, caja: [1, 2, 3, 4] }
  }
}

/** Un estado como el que deja `analizar`, con lo justo para decidir. */
function conVeredicto(decision, extra = {}) {
  const a = actaLlena()
  return {
    veredicto: {
      decision,
      formulario: a.formulario,
      recuadro_patente: a.recuadro_patente
    },
    ...extra
  }
}

test("desenlaceDelBot: NO_INFRACCION se saltea sola", () => {
  // El bug que motivo este test: el desenlace colgaba del final de
  // `completarSolo`, que retorna temprano cuando no hay acta que llenar. Un
  // NO_INFRACCION no tiene formulario, asi que nunca llegaba a apretar Siguiente
  // y el caso se quedaba clavado en pantalla esperando a una persona.
  assert.strictEqual(desenlaceDelBot(conVeredicto("NO_INFRACCION")), "SALTEAR")
})

test("desenlaceDelBot: REVISION se saltea sola", () => {
  assert.strictEqual(desenlaceDelBot(conVeredicto("REVISION")), "SALTEAR")
})

test("desenlaceDelBot: INFRACCION con el acta completa se aprueba, si el bot aprueba solo", () => {
  const e = conVeredicto("INFRACCION", { actaCompleta: true })
  assert.strictEqual(desenlaceDelBot(e, { apruebaSolo: true }), "APROBAR")
})

test("desenlaceDelBot: con la aprobacion automatica apagada, la infraccion completa se PREPARA", () => {
  // Decision del dueno del 20/09: el bot rellena y recorta, pero aprobar lo hace
  // una persona, para medir lo nuevo contra su criterio. Siguiente y Anular no
  // cambian.
  const e = conVeredicto("INFRACCION", { actaCompleta: true })
  assert.strictEqual(desenlaceDelBot(e, { apruebaSolo: false }), "PREPARAR")
  assert.strictEqual(desenlaceDelBot(conVeredicto("REVISION"), { apruebaSolo: false }), "SALTEAR")
  assert.strictEqual(desenlaceDelBot(conVeredicto("ANULAR"), { apruebaSolo: false }), "ANULAR")
  // La incompleta sigue salteandose: no hay nada que una persona pueda aprobar.
  const incompleta = conVeredicto("INFRACCION", { actaCompleta: false })
  assert.strictEqual(desenlaceDelBot(incompleta, { apruebaSolo: false }), "SALTEAR")
})

test("desenlaceDelBot: la llave esta APAGADA hoy, y por defecto se prepara", () => {
  // Apagada el 20/09, encendida el 21/09 y apagada de nuevo el 22/09 por decision
  // del dueno: la multa la emite su clic. Si cambia, este test es el que lo dice.
  assert.strictEqual(APRUEBA_SOLO, false)
  const e = conVeredicto("INFRACCION", { actaCompleta: true })
  assert.strictEqual(desenlaceDelBot(e), "PREPARAR")
})

test("desenlaceDelBot: INFRACCION con el acta incompleta se saltea, no se aprueba", () => {
  // Aprobarla emitiria un acta rota -le falta un campo o el recorte-. Y frenarse
  // a esperar a una persona no es opcion: el bot no para. Vuelve a la cola.
  const e = conVeredicto("INFRACCION", { actaCompleta: false })
  assert.strictEqual(desenlaceDelBot(e), "SALTEAR")
})

test("desenlaceDelBot: el unico camino a APROBAR es la infraccion con el acta completa", () => {
  // La regla que sostiene todo: ninguna otra combinacion emite una multa.
  const decisiones = ["INFRACCION", "REVISION", "NO_INFRACCION", "ALGO_NUEVO"]
  const aprueban = []
  for (const d of decisiones) {
    for (const completa of [true, false]) {
      for (const ciego of [true, false]) {
        const e = conVeredicto(d, { actaCompleta: completa, ciego })
        if (desenlaceDelBot(e, { apruebaSolo: true }) === "APROBAR") {
          aprueban.push(`${d}/${completa}/${ciego}`)
        }
        // Con la llave apagada NADA se aprueba solo, y lo unico que se prepara es
        // exactamente lo que antes se aprobaba.
        assert.notStrictEqual(desenlaceDelBot(e, { apruebaSolo: false }), "APROBAR")
        assert.strictEqual(
          desenlaceDelBot(e, { apruebaSolo: false }) === "PREPARAR",
          d === "INFRACCION" && completa && !ciego
        )
      }
    }
  }
  assert.deepStrictEqual(aprueban, ["INFRACCION/true/false"])
})

test("actaTrasElClic: tras 'Aprobar y Generar otra' de una persona, toca la siguiente acta", () => {
  // Un caso con tres infractores tiene tres actas. Con la aprobacion manual, el
  // asistente carga la primera y espera; cuando la persona aprieta "Aprobar y
  // Generar otra", carga la segunda, y asi.
  const actas = [actaLlena(1), actaLlena(11), actaLlena(21)]
  const e = { veredicto: { decision: "INFRACCION", actas }, actasCargadas: 1 }
  assert.deepStrictEqual(actaTrasElClic(e, "aprobar_next_Btn", false), actas[1])
  assert.deepStrictEqual(actaTrasElClic({ ...e, actasCargadas: 2 }, "aprobar_next_Btn", false), actas[2])
  // Ya estan todas cargadas: no hay nada mas que cargar.
  assert.strictEqual(actaTrasElClic({ ...e, actasCargadas: 3 }, "aprobar_next_Btn", false), null)
  // "Aprobar" a secas cierra el caso: nada que cargar. Siguiente y Anular tampoco.
  assert.strictEqual(actaTrasElClic(e, "aprobarBtn", false), null)
  assert.strictEqual(actaTrasElClic(e, "siguienteBtn", false), null)
  // Con el bot aprobando solo, la carga la hace `aprobarSolo`, no el clic.
  assert.strictEqual(actaTrasElClic(e, "aprobar_next_Btn", true), null)
  // Sin acta preparada por el asistente no se toca nada: la persona esta
  // cargando a mano.
  assert.strictEqual(actaTrasElClic({ veredicto: { decision: "INFRACCION", actas } }, "aprobar_next_Btn", false), null)
})

test("desenlaceDelBot: sin veredicto, o cargando, no se toca nada", () => {
  assert.strictEqual(desenlaceDelBot(null), null)
  assert.strictEqual(desenlaceDelBot({ cargando: true }), null)
  assert.strictEqual(desenlaceDelBot({ error: "el servicio no respondio" }), null)
})

test("desenlaceDelBot: un caso ciego no se decide solo", () => {
  const e = conVeredicto("NO_INFRACCION", { ciego: true })
  assert.strictEqual(desenlaceDelBot(e), null)
})

test("desenlaceDelBot: una decision que el motor no conoce no se toca", () => {
  // Si el servicio agrega un veredicto nuevo, el bot se abstiene en vez de
  // adivinar que hacer con el.
  assert.strictEqual(desenlaceDelBot(conVeredicto("ALGO_NUEVO")), null)
})


// --- varias actas en una misma rafaga ---------------------------------------

test("actasDelCaso: sin lista, el veredicto ES el acta unica", () => {
  // El caso normal. Se normaliza para que el resto del codigo tenga un solo
  // camino en vez de un `if` por cada uso.
  const v = { formulario: { foto1: 3 }, recuadro_patente: { frame: 3, caja: [1, 2, 3, 4] } }
  const actas = actasDelCaso(v)
  assert.strictEqual(actas.length, 1)
  assert.strictEqual(actas[0].formulario.foto1, 3)
})

test("actasDelCaso: con lista, se respetan el orden y los frames de cada una", () => {
  // Los cuatro frames salen del cruce de ESE vehiculo: dos autos que cruzan con
  // dos segundos de diferencia dan dos juegos distintos.
  const v = { actas: [actaLlena(3), actaLlena(9)], formulario: actaLlena(3).formulario }
  const actas = actasDelCaso(v)
  assert.deepStrictEqual(actas.map((a) => a.formulario.foto1), [3, 9])
  assert.deepStrictEqual(actas.map((a) => a.recuadro_patente.frame), [3, 9])
})

test("actasDelCaso: sin veredicto no hay actas", () => {
  assert.deepStrictEqual(actasDelCaso(null), [])
  assert.deepStrictEqual(actasDelCaso(undefined), [])
})

test("actaCargable: le falta un campo del formulario", () => {
  for (const campo of ["dominio", "camara", "foto1", "foto2", "fotoVideoDesde", "fotoVideoHasta"]) {
    const a = actaLlena()
    a.formulario[campo] = null
    assert.strictEqual(actaCargable(a), false, `paso sin ${campo}`)
  }
  assert.strictEqual(actaCargable(actaLlena()), true)
})

test("actaCargable: sin recuadro de chapa no se puede cargar", () => {
  // El portal revienta al enviar sin recorte, asi que un acta sin recuadro no es
  // cargable aunque tenga los seis campos.
  const sinCaja = actaLlena()
  sinCaja.recuadro_patente = { frame: 3 }
  assert.strictEqual(actaCargable(sinCaja), false)
  const sinFrame = actaLlena()
  sinFrame.recuadro_patente = { caja: [1, 2, 3, 4] }
  assert.strictEqual(actaCargable(sinFrame), false)
  const vacio = actaLlena()
  vacio.recuadro_patente = {}
  assert.strictEqual(actaCargable(vacio), false)
})

test("desenlaceDelBot: dos actas completas se aprueban, o se preparan", () => {
  const e = {
    veredicto: { decision: "INFRACCION", actas: [actaLlena(3), actaLlena(9)] },
    actaCompleta: true
  }
  assert.strictEqual(desenlaceDelBot(e, { apruebaSolo: true }), "APROBAR")
  assert.strictEqual(desenlaceDelBot(e, { apruebaSolo: false }), "PREPARAR")
})

test("desenlaceDelBot: si la SEGUNDA acta no es cargable, no se aprueba ninguna", () => {
  // Todo o nada. Los botones emiten de a una: si se aprieta "Aprobar y Generar
  // otra" por la primera y la segunda no se puede cargar, queda una multa emitida
  // y otra sin emitir, y nadie se entera.
  const rota = actaLlena(9)
  rota.recuadro_patente = {}
  const e = {
    veredicto: { decision: "INFRACCION", actas: [actaLlena(3), rota] },
    actaCompleta: true
  }
  assert.strictEqual(desenlaceDelBot(e), "SALTEAR")
})


// --- la coreografia de botones ----------------------------------------------

test("secuenciaDeBotones: una acta se cierra con Aprobar", () => {
  assert.deepStrictEqual(secuenciaDeBotones(1), [ID_APROBAR])
})

test("secuenciaDeBotones: cada acta menos la ultima genera la siguiente", () => {
  assert.deepStrictEqual(secuenciaDeBotones(3), [
    ID_APROBAR_Y_GENERAR_OTRA,
    ID_APROBAR_Y_GENERAR_OTRA,
    ID_APROBAR
  ])
})

test("secuenciaDeBotones: no depende de si quedo alguien sin acta", () => {
  // Estuvo hecho al reves -con un pendiente se cerraba con Siguiente, devolviendo
  // el caso a la cola- y el operador lo cambio: se emite lo que se pueda y el caso
  // queda resuelto. El que no se pudo multar no se multa. Cuantas veces pasa se
  // cuenta en `aprobados_parciales`, no se arregla apretando otro boton.
  assert.deepStrictEqual(secuenciaDeBotones(1), [ID_APROBAR])
  assert.deepStrictEqual(secuenciaDeBotones(2), [ID_APROBAR_Y_GENERAR_OTRA, ID_APROBAR])
})

test("secuenciaDeBotones: el caso SIEMPRE termina cerrado", () => {
  // Ningun recorrido deja el caso abierto ni un formulario en blanco colgando.
  for (let actas = 1; actas <= 5; actas++) {
    const pasos = secuenciaDeBotones(actas)
    assert.strictEqual(pasos[pasos.length - 1], ID_APROBAR, `actas=${actas}`)
    assert.ok(!pasos.includes(ID_SIGUIENTE), "Siguiente no es parte del cierre normal")
  }
})

test("secuenciaDeBotones: se emite exactamente una vez por acta", () => {
  // Ni de mas -seria una multa duplicada- ni de menos.
  for (let actas = 1; actas <= 5; actas++) {
    assert.strictEqual(secuenciaDeBotones(actas).length, actas)
  }
})

test("secuenciaDeBotones: sin actas no se aprieta nada", () => {
  assert.deepStrictEqual(secuenciaDeBotones(0), [])
})

// --- como se anota cada desenlace -------------------------------------------

test("nombreDelDesenlace: lo que decide una persona va tal cual", () => {
  assert.strictEqual(nombreDelDesenlace("APROBADO", { porElBot: false }), "APROBADO")
  assert.strictEqual(nombreDelDesenlace("SALTEADO", {}), "SALTEADO")
})

test("nombreDelDesenlace: lo del bot va aparte de lo humano", () => {
  // Contarlos juntos daria una coincidencia perfecta para siempre: el motor se
  // estaria comparando consigo mismo.
  assert.strictEqual(
    nombreDelDesenlace("APROBADO", { porElBot: true }), "APROBADO_BOT")
  assert.strictEqual(
    nombreDelDesenlace("SALTEADO", { porElBot: true }), "SALTEADO_BOT")
})

test("nombreDelDesenlace: la aprobacion parcial tiene su propio valor", () => {
  // El caso emitio actas y AUN ASI volvio a la cola. Sin separarlo, uno que emitio
  // 2 de 3 se ve identico a uno que emitio las 3.
  assert.strictEqual(
    nombreDelDesenlace("APROBADO", { porElBot: true, parcial: true }),
    "APROBADO_PARCIAL_BOT"
  )
})

test("nombreDelDesenlace: parcial solo aplica a la aprobacion", () => {
  // Un salteo no emite nada, asi que no puede ser parcial.
  assert.strictEqual(
    nombreDelDesenlace("SALTEADO", { porElBot: true, parcial: true }),
    "SALTEADO_BOT"
  )
})


// --- el aviso que sale al emitir un acta ------------------------------------

function conDoc(doc, fn) {
  const antes = global.document
  global.document = doc
  try {
    return fn()
  } finally {
    global.document = antes
  }
}

test("aceptarAviso: aprieta el boton aunque offsetParent sea null", async () => {
  // LA REGRESION. Estaba con `boton.offsetParent !== null` como chequeo de
  // visibilidad, y adentro de un modal posicionado eso da null aunque el boton
  // este ahi para apretar. El aviso se quedaba abierto y tapaba la pagina entera.
  let apretado = false
  const boton = { offsetParent: null, click: () => { apretado = true } }
  const doc = { querySelector: (sel) => (sel === SELECTOR_ACEPTAR ? boton : null) }

  const doc2 = {
    querySelector: (sel) => (sel === SELECTOR_ACEPTAR ? boton : { textContent: " listo " })
  }
  assert.strictEqual(await conDoc(doc2, () => aceptarAviso(1)), "listo")
  assert.strictEqual(apretado, true, "no lo apreto")
})

test("aceptarAviso: devuelve el texto del aviso, leido ANTES de cerrarlo", async () => {
  // Bootbox saca el modal del DOM al cerrarlo. Si el texto se leyera despues del
  // click no habria nada que leer, y sin el texto no se distingue "se genero
  // correctamente" de "infraccion repetida", que dejan el caso en estados opuestos.
  let cerrado = false
  const boton = { click: () => { cerrado = true } }
  const doc = {
    querySelector: (sel) => {
      if (sel === SELECTOR_ACEPTAR) return boton
      if (sel === SELECTOR_CUERPO_AVISO) return { textContent: cerrado ? "" : "Infracción repetida" }
      return null
    }
  }
  assert.strictEqual(await conDoc(doc, () => aceptarAviso(1)), "Infracción repetida")
})

test("aceptarAviso: sin aviso devuelve false y no se cuelga", async () => {
  // El aviso puede no salir. Quedarse esperando frenaria el caso entero.
  const doc = { querySelector: () => null }
  assert.strictEqual(await conDoc(doc, () => aceptarAviso(1)), "")
})

test("aceptarAviso: lo busca por el rol del boton en el modal", () => {
  // `data-bb-handler` es lo que el boton HACE dentro del bootbox. `btn-success` es
  // presentacion y "Aceptar" es idioma: los dos pueden cambiar sin avisar.
  assert.ok(SELECTOR_ACEPTAR.includes('data-bb-handler="success"'))
  assert.ok(SELECTOR_ACEPTAR.startsWith(".bootbox"), "atado a ESE modal")
})


// --- cargar un acta nunca puede tirar --------------------------------------
//
// El bug: `completarSolo` -que carga la primera- siempre tuvo su `try`, y
// `cargarActa` no. Una excepcion subia por `aprobarSolo`, `decidirSolo` y
// `analizar`, y el flujo moria justo despues de haber apretado "Aprobar y Generar
// otra". El caso quedaba pegado con el formulario en blanco, sin aprobar y sin
// saltear. Lo reporto el operador: "quiso multar a 2, uno no tenia placa legible y
// se quedo pegado ahi".

test("cargarActa: si completar el formulario tira, devuelve ok:false", async () => {
  const antes = global.completarFormulario
  global.completarFormulario = async () => { throw new Error("el select no existe") }
  try {
    const r = await cargarActa({ formulario: { foto1: 3 } })
    assert.strictEqual(r.ok, false)
    assert.match(r.recorte.motivo, /el select no existe/)
  } finally {
    global.completarFormulario = antes
  }
})

test("cargarActa: sin recuadro de chapa devuelve ok:false y lo dice", async () => {
  const antes = global.completarFormulario
  global.completarFormulario = async () => ({ escritos: ["foto1"], faltantes: [] })
  try {
    const r = await cargarActa({ formulario: { foto1: 3 }, recuadro_patente: {} })
    assert.strictEqual(r.ok, false)
    assert.match(r.recorte.motivo, /d[oó]nde est[aá] la chapa/)
  } finally {
    global.completarFormulario = antes
  }
})

test("cargarActa: con todo en orden devuelve ok:true", async () => {
  const antesC = global.completarFormulario
  const antesR = global.recortarPatente
  global.completarFormulario = async () => ({ escritos: ["foto1"], faltantes: [] })
  global.recortarPatente = async () => ({ ok: true, motivo: null })
  try {
    const r = await cargarActa({
      formulario: { foto1: 3 },
      recuadro_patente: { frame: 3, caja: [1, 2, 3, 4] }
    })
    assert.strictEqual(r.ok, true)
  } finally {
    global.completarFormulario = antesC
    global.recortarPatente = antesR
  }
})


// --- anulacion por secuencia repetida ---------------------------------------

// Los motivos, copiados del `#tipoDatoAnulacionSelect` del portal.
const MOTIVOS = [
  ["100", "Sin Movimiento"], ["103", "Secuencia Repetida"], ["102", "Semáforo en verde"],
  ["233", "Sin dominio u obstruido"], ["101", "Giro Permitido"],
  ["234", "Invasión de Senda Peatonal"], ["235", "Dominio Extranjero"],
  ["236", "Vehículos Oficiales"], ["237", "Motos (Únicamente Bariloche)"],
  ["238", "Fuera de horario"], ["239", "Condición climática (lluvia, neblina, nieve)"],
  ["240", "Fuera de foco"], ["241", "Poda pendiente"], ["242", "Vehículos adelantados"]
]

const comboDeMotivos = (pares = MOTIVOS) => ({
  value: "",
  options: pares.map(([value, textContent]) => ({ value, textContent })),
  dispatchEvent: () => true
})

test("esSecuenciaRepetida: reconoce como lo dice el portal en los dos lugares", () => {
  assert.ok(esSecuenciaRepetida("Infracción repetida"))
  assert.ok(esSecuenciaRepetida("Secuencia Repetida"))
  assert.ok(!esSecuenciaRepetida("Se generó correctamente la infracción"))
  assert.ok(!esSecuenciaRepetida(""))
  assert.ok(!esSecuenciaRepetida(undefined))
})

test("motivoDeRepetida: elige el 103 del combo real del portal", () => {
  const opcion = motivoDeRepetida(comboDeMotivos())
  assert.strictEqual(opcion.value, MOTIVO_SECUENCIA_REPETIDA)
  assert.strictEqual(opcion.textContent, "Secuencia Repetida")
})

test("motivoDeRepetida: si el 103 pasa a decir otra cosa, no lo usa", () => {
  // Anular manda el codigo al servidor y eso queda escrito en el expediente. Si el
  // portal renumera los motivos, un 103 a ciegas archiva el caso con una razon
  // falsa. Por eso el codigo se confirma contra el texto y, si no coincide, se cae
  // al texto.
  const raro = comboDeMotivos([["103", "Fuera de horario"], ["777", "Secuencia Repetida"]])
  assert.strictEqual(motivoDeRepetida(raro).value, "777")
})

test("motivoDeRepetida: sin el motivo en la lista devuelve null", () => {
  assert.strictEqual(motivoDeRepetida(comboDeMotivos([["100", "Sin Movimiento"]])), null)
})

// Un portal de mentira que se comporta como el de verdad: jQuery UI deja el
// dialogo en el DOM con `display: none`, y cuando lo ABRE resetea el formulario.
// Ese reseteo es lo que rompio la primera version -el motivo quedaba en "Sin
// Movimiento", el primero de la lista- asi que el doble tiene que hacerlo.
function portalDeAnulacion({ pares = MOTIVOS, demoraEnAbrir = 150, conAceptar = true } = {}) {
  const apretados = []
  const select = comboDeMotivos(pares)
  const aceptar = { click: () => apretados.push("aceptar") }
  const cruz = { click: () => { marco.style.display = "none"; apretados.push("cerrar") } }
  const marco = {
    style: { display: "none" },
    querySelector: (sel) => {
      if (sel.includes("buttonpane")) return conAceptar ? aceptar : null
      if (sel.includes("titlebar-close")) return cruz
      return null
    }
  }
  const caja = {
    querySelector: (sel) => (sel === "#tipoDatoAnulacionSelect" ? select : null),
    closest: (sel) => (sel === ".ui-dialog" ? marco : null)
  }
  const abrir = () => {
    marco.style.display = "block"
    select.value = pares[0][0]   // EL RESETEO: vuelve al primero de la lista
  }
  const doc = {
    querySelector: (sel) => {
      if (sel === "#anularFotoBtn") {
        return { click: () => { apretados.push("anular"); setTimeout(abrir, demoraEnAbrir) } }
      }
      if (sel === "#tipoDatoAnulacionDialog") return caja
      return null
    }
  }
  return { doc, apretados, select, marco }
}

async function conDocAsync(doc, fn) {
  // `conDoc` restaura `global.document` en su `finally`, que corre ANTES de que
  // una funcion async termine. Todo lo que espera necesita esta version.
  const antesDoc = global.document
  const antesEvent = global.Event
  global.document = doc
  global.Event = class { constructor(tipo) { this.type = tipo } }
  try {
    return await fn()
  } finally {
    global.document = antesDoc
    global.Event = antesEvent
  }
}

test("dialogoDeAnulacion: existir en el DOM no es estar abierto", () => {
  // LA CONFUSION QUE ROMPIO LA PRIMERA VERSION. jQuery UI no saca el dialogo del
  // DOM al cerrarlo: le pone `display: none`. Tomar "el nodo existe" por "el
  // dialogo esta abierto" hacia elegir el motivo antes de tiempo.
  const { doc, marco } = portalDeAnulacion()
  assert.strictEqual(conDoc(doc, () => dialogoDeAnulacion()), null, "cerrado")
  marco.style.display = "block"
  assert.ok(conDoc(doc, () => dialogoDeAnulacion()), "abierto")
})

test("anularPorRepetida: espera a que el dialogo ABRA y recien ahi elige el motivo", async () => {
  // LA REGRESION, con el portal comportandose como el real: el motivo se elige,
  // el dialogo abre despues y resetea el combo. Sin releer el valor del DOM, el
  // caso se anulaba con "Sin Movimiento".
  const { doc, apretados, select } = portalDeAnulacion({ demoraEnAbrir: 150 })
  assert.strictEqual(await conDocAsync(doc, () => anularPorRepetida()), true)
  assert.deepStrictEqual(apretados, ["anular", "aceptar"])
  assert.strictEqual(select.value, MOTIVO_SECUENCIA_REPETIDA,
    "se anulo con el motivo equivocado")
})

test("anularPorRepetida: no aprieta Aceptar antes de confirmar el motivo", async () => {
  // El orden importa y es lo unico que separa "anulado por repetida" de "anulado
  // por Sin Movimiento", que es una razon falsa escrita en el expediente.
  const { doc, apretados, select } = portalDeAnulacion({ demoraEnAbrir: 400 })
  await conDocAsync(doc, () => anularPorRepetida())
  assert.strictEqual(apretados.indexOf("aceptar"), apretados.length - 1)
  assert.strictEqual(select.value, MOTIVO_SECUENCIA_REPETIDA)
})

test("anularPorRepetida: sin el motivo en la lista NO anula, y cierra el dialogo", async () => {
  // Anular es lo unico que hace el bot que no se deshace solo. Y el dialogo es
  // modal: dejarlo abierto tapa la pagina entera y el bot no puede ni dar
  // Siguiente. Paso el 20/08 y el caso quedo congelado en pantalla.
  const { doc, apretados } = portalDeAnulacion({ pares: [["100", "Sin Movimiento"]] })
  assert.strictEqual(await conDocAsync(doc, () => anularPorRepetida(6)), false)
  assert.ok(!apretados.includes("aceptar"), "no puede anular con otro motivo")
  assert.ok(apretados.includes("cerrar"), "dejo el modal tapando la pagina")
})

test("anularPorRepetida: si el dialogo nunca abre, tampoco lo deja abierto", async () => {
  const { doc, apretados } = portalDeAnulacion({ demoraEnAbrir: 100000 })
  assert.strictEqual(await conDocAsync(doc, () => anularPorRepetida(4)), false)
  assert.deepStrictEqual(apretados, ["anular"], "no anulo nada a ciegas")
})

test("anularPorRepetida: sin boton Aceptar no se cuelga", async () => {
  const { doc, apretados } = portalDeAnulacion({ conAceptar: false })
  assert.strictEqual(await conDocAsync(doc, () => anularPorRepetida(8)), false)
  assert.ok(!apretados.includes("aceptar"))
})

test("cerrarAnulacion: sin dialogo abierto no hace nada y no rompe", () => {
  const { doc } = portalDeAnulacion()
  assert.strictEqual(conDoc(doc, () => cerrarAnulacion()), false)
})


// --- anular con motivo -------------------------------------------------------

test("desenlaceDelBot: ANULAR se ejecuta solo", () => {
  assert.strictEqual(desenlaceDelBot(conVeredicto("ANULAR")), "ANULAR")
})

test("desenlaceDelBot: un caso ciego no se anula ni aunque el motor lo pida", () => {
  // El modo sombra mide sin tocar nada. Anular ahi cerraria un expediente en el
  // unico camino que existe para saber si el motor merece que se le crea.
  const e = { ...conVeredicto("ANULAR"), ciego: true }
  assert.strictEqual(desenlaceDelBot(e), null)
})

test("MOTIVOS_DE_ANULACION: sin dominio es el 233 del portal", () => {
  assert.strictEqual(MOTIVOS_DE_ANULACION.SIN_DOMINIO.codigo, "233")
  assert.ok(MOTIVOS_DE_ANULACION.SIN_DOMINIO.raiz.test("Sin dominio u obstruido"))
  assert.ok(!MOTIVOS_DE_ANULACION.SIN_DOMINIO.raiz.test("Sin Movimiento"),
    "no puede confundirse con el primero de la lista, que es el que queda al resetear")
})

test("opcionDeMotivo: elige el 233 del combo real del portal", () => {
  assert.strictEqual(opcionDeMotivo(comboDeMotivos(), "SIN_DOMINIO").value, "233")
})

test("opcionDeMotivo: si el 233 dice otra cosa, cae al texto", () => {
  // El portal renumero los motivos. Anular con el codigo equivocado archiva el
  // caso con una razon falsa, y eso queda escrito en el expediente.
  const combo = comboDeMotivos([
    ["233", "Giro Permitido"],
    ["999", "Sin dominio u obstruido"],
  ])
  assert.strictEqual(opcionDeMotivo(combo, "SIN_DOMINIO").value, "999",
    "manda lo que el operador lee, no el numero que esperabamos")
})

test("opcionDeMotivo: una clave que no conocemos no elige nada", () => {
  assert.strictEqual(opcionDeMotivo(comboDeMotivos(), "INVENTADA"), null)
})

test("opcionDeMotivo: una clave heredada del prototipo no elige nada ni revienta", () => {
  // `MOTIVOS_DE_ANULACION["toString"]` es truthy por herencia. Con una busqueda
  // directa pasaba el chequeo y reventaba al buscarle `.raiz`, y la excepcion
  // escapaba con el modal ya abierto.
  for (const clave of ["INVENTADA", "toString", "constructor", "__proto__"]) {
    assert.strictEqual(opcionDeMotivo(comboDeMotivos(), clave), null, clave)
  }
})

test("anularPorMotivo: anula por sin dominio con el combo real", async () => {
  const { doc, apretados, select } = portalDeAnulacion()
  assert.strictEqual(
    await conDocAsync(doc, () => anularPorMotivo("SIN_DOMINIO")), true)
  assert.deepStrictEqual(apretados, ["anular", "aceptar"])
  assert.strictEqual(select.value, "233", "se anulo con el motivo equivocado")
})

test("anularPorMotivo: sin la opcion en el combo NO anula, y cierra el dialogo", async () => {
  // Mismo contrato que `anularPorRepetida`: devuelve false y el que llama cae en
  // Siguiente, que no cierra nada. Y el modal es modal: dejarlo abierto tapa la
  // pagina entera y el bot no puede ni dar Siguiente.
  const { doc, apretados } = portalDeAnulacion({ pares: [["100", "Sin Movimiento"]] })
  assert.strictEqual(
    await conDocAsync(doc, () => anularPorMotivo("SIN_DOMINIO", 6)), false)
  assert.ok(!apretados.includes("aceptar"), "no puede anular con otro motivo")
  assert.ok(apretados.includes("cerrar"), "dejo el modal tapando la pagina")
})

test("anularPorRepetida sigue anulando por el 103", async () => {
  const { doc, select } = portalDeAnulacion()
  assert.strictEqual(await conDocAsync(doc, () => anularPorRepetida()), true)
  assert.strictEqual(select.value, MOTIVO_SECUENCIA_REPETIDA)
})


// --- la anulacion se anota contra SU caso ------------------------------------
//
// `anularSolo` anotaba despues de que el portal ya habia navegado, y ahi `vigilar`
// (poll de 300 ms) compite con `elCasoAvanzo` (poll de 200 ms) por notar el mismo
// cambio. Si ganaba `vigilar`, `alAparecer()` ya habia puesto `estado = null` y el
// RECHAZADO_BOT se anotaba contra la fila del caso SIGUIENTE -que ademas perdia el
// suyo-; si `alAparecer()` caia justo en el medio, no se anotaba en ningun lado.
// El unico registro de que el bot cerro un expediente sin vuelta era una moneda al
// aire. Ahora la fila se captura ANTES de apretar nada, y por eso la parte que
// DECIDE esta separada de la que ejecuta.

function estadoParaAnular(extra = {}) {
  return {
    fila_id: 77,
    veredicto: { decision: "ANULAR", motivo_anulacion: "SIN_DOMINIO" },
    ...extra
  }
}

test("planDeAnulacion: con motivo conocido, anula y se queda con la fila del caso", () => {
  const plan = planDeAnulacion(estadoParaAnular())
  assert.strictEqual(plan.accion, "ANULAR")
  assert.strictEqual(plan.clave, "SIN_DOMINIO")
  assert.strictEqual(plan.filaDelCaso, 77,
    "la fila se lee del estado de ESTE caso, antes de que el portal navegue")
})

test("planDeAnulacion: un motivo que no conocemos no abre el dialogo", () => {
  // Abrir el modal de la accion irreversible para descubrir despues que no
  // sabemos que motivo elegir deja la pagina tapada a cambio de nada.
  const plan = planDeAnulacion(estadoParaAnular({
    veredicto: { decision: "ANULAR", motivo_anulacion: "INVENTADO" }
  }))
  assert.strictEqual(plan.accion, "SALTEAR")
  assert.ok(plan.aviso, "el operador tiene que enterarse de por que se salteo")
})

test("planDeAnulacion: sin motivo tampoco se anula", () => {
  const plan = planDeAnulacion(estadoParaAnular({
    veredicto: { decision: "ANULAR" }
  }))
  assert.strictEqual(plan.accion, "SALTEAR")
})

test("planDeAnulacion: una clave heredada del prototipo no anula ni revienta", () => {
  for (const clave of ["toString", "constructor", "__proto__"]) {
    const plan = planDeAnulacion(estadoParaAnular({
      veredicto: { decision: "ANULAR", motivo_anulacion: clave }
    }))
    assert.strictEqual(plan.accion, "SALTEAR", clave)
  }
})

test("planDeAnulacion: sin estado no hay nada que anular", () => {
  assert.strictEqual(planDeAnulacion(null).accion, "SALTEAR")
})

test("planDeAnulacion: un caso todavia sin fila anula igual, pero sin fila", () => {
  // Anular no depende del registro: el caso se cierra igual. Lo que no se puede
  // es inventar contra que fila anotarlo, asi que viaja en null y el que ejecuta
  // decide no anotar.
  const plan = planDeAnulacion(estadoParaAnular({ fila_id: null }))
  assert.strictEqual(plan.accion, "ANULAR")
  assert.strictEqual(plan.filaDelCaso, null)
})

test("la anulacion del bot se anota con el nombre que el registro separa", () => {
  // `RECHAZADO_BOT` es lo que `registro.py` excluye de la comparacion y cuenta
  // aparte: es una decision del bot, no de una persona.
  assert.strictEqual(
    nombreDelDesenlace("RECHAZADO", { porElBot: true }), "RECHAZADO_BOT")
})


// --- no se prepara un acta que se va a cerrar --------------------------------

test("hayQueTocarElFormulario: un caso normal se llena", () => {
  assert.strictEqual(hayQueTocarElFormulario(conVeredicto("INFRACCION")), true)
})

test("hayQueTocarElFormulario: el que se va a anular no se toca", () => {
  // Un veredicto ANULAR viene con formulario completo, asi que el llenado y el
  // recorte salian igual: trabajo tirado, y una interaccion con el portal que
  // nadie probo justo antes de apretar el boton irreversible.
  const e = { ...conVeredicto("ANULAR"), veredicto: {
    ...conVeredicto("ANULAR").veredicto, motivo_anulacion: "SIN_DOMINIO" } }
  assert.strictEqual(hayQueTocarElFormulario(e), false)
})

test("hayQueTocarElFormulario: un caso ciego no se toca, aunque diga ANULAR", () => {
  // El modo sombra no escribe nada: mostrarle el veredicto al operador -o
  // dejarselo escrito en el formulario- contamina la unica medicion que hay.
  assert.strictEqual(
    hayQueTocarElFormulario({ ...conVeredicto("ANULAR"), ciego: true }), false)
  assert.strictEqual(
    hayQueTocarElFormulario({ ...conVeredicto("INFRACCION"), ciego: true }), false)
})

test("hayQueTocarElFormulario: sin veredicto no hay nada que llenar", () => {
  assert.strictEqual(hayQueTocarElFormulario(null), false)
  assert.strictEqual(hayQueTocarElFormulario({ cargando: true }), false)
})

test("hayQueTocarElFormulario: REVISION si se llena, porque el caso vuelve", () => {
  // Se saltea, no se cierra: `Siguiente` lo devuelve a la cola y alguien lo va a
  // mirar. Lo escrito le ahorra el tipeo.
  assert.strictEqual(hayQueTocarElFormulario(conVeredicto("REVISION")), true)
})

test("MOTIVOS_DE_ANULACION: vehiculo oficial es el 236 del portal", () => {
  // El combo real tiene catorce opciones y varias se parecen. El codigo es lo que
  // viaja al servidor; el texto lo confirma. Anular con el codigo equivocado deja
  // escrita una razon falsa en el expediente.
  assert.strictEqual(MOTIVOS_DE_ANULACION.VEHICULO_OFICIAL.codigo, "236")
  assert.ok(MOTIVOS_DE_ANULACION.VEHICULO_OFICIAL.raiz.test("Vehículos Oficiales"))
  assert.ok(!MOTIVOS_DE_ANULACION.VEHICULO_OFICIAL.raiz.test("Vehículos adelantados"),
    "el 242 dice 'Vehículos' tambien y NO es este")
})

test("opcionDeMotivo: elige el 236 del combo real del portal", () => {
  assert.strictEqual(opcionDeMotivo(comboDeMotivos(), "VEHICULO_OFICIAL").value, "236")
  assert.strictEqual(
    opcionDeMotivo(comboDeMotivos(), "VEHICULO_OFICIAL").textContent,
    "Vehículos Oficiales")
})


// --- el aviso sonoro cuando un acta queda esperando el clic --------------------
//
// Con la aprobacion manual el bot se frena y espera. Si el operador esta en otra
// ventana no se entera, y el caso queda abierto. Pidio un sonido fuerte.


test("avisaConSonido: suena solo cuando el acta queda PREPARADA esperando el clic", () => {
  assert.strictEqual(avisaConSonido("PREPARAR"), true)
  // Lo que el bot resuelve solo no necesita a nadie: no molesta.
  for (const que of ["APROBAR", "SALTEAR", "ANULAR", null]) {
    assert.strictEqual(avisaConSonido(que), false, que)
  }
})

test("partituraDeAviso: se oye desde otra ventana sin reventar las orejas", () => {
  // La primera version iba a todo volumen con onda cuadrada, y el dueno la
  // describio asi: "me revento las orejas". Un cuarto del volumen y onda suave.
  const notas = partituraDeAviso()
  assert.ok(notas.length >= 6, "varios pitidos, no uno solo")
  for (const n of notas) {
    assert.ok(n.hz >= 700 && n.hz <= 1500, `frecuencia audible en parlantes chicos: ${n.hz}`)
    assert.ok(n.dura > 0 && n.desde >= 0)
    assert.ok(n.volumen >= 0.15 && n.volumen <= 0.35, `volumen moderado: ${n.volumen}`)
    assert.strictEqual(n.onda, "sine", "onda suave, sin los armonicos de la cuadrada")
  }
  const fin = Math.max(...notas.map((n) => n.desde + n.dura))
  assert.ok(fin >= 1.5 && fin <= 4, `dura entre 1.5 y 4 s, dura ${fin}`)
  // Sin solapes: cada nota arranca cuando termino la anterior o despues.
  const orden = [...notas].sort((a, b) => a.desde - b.desde)
  for (let i = 1; i < orden.length; i++) {
    assert.ok(orden[i].desde >= orden[i - 1].desde + orden[i - 1].dura - 1e-9)
  }
})

// --- la mesa de revision -------------------------------------------------------

async function conGlobales(globales, fn) {
  const antes = {}
  for (const [nombre, valor] of Object.entries(globales)) {
    antes[nombre] = global[nombre]
    global[nombre] = valor
  }
  try {
    return await fn()
  } finally {
    for (const [nombre, valor] of Object.entries(antes)) global[nombre] = valor
  }
}

test("MOTIVOS_DE_ANULACION: los 14 del portal, cada uno por codigo y confirmado por texto", () => {
  for (const [codigo, texto] of MOTIVOS) {
    const clave = Object.keys(MOTIVOS_DE_ANULACION).find((c) => MOTIVOS_DE_ANULACION[c].codigo === codigo)
    assert.ok(clave, `falta el motivo ${codigo} ${texto}`)
    assert.strictEqual(opcionDeMotivo(comboDeMotivos(), clave).value, codigo, texto)
  }
})

test("MOTIVOS_DE_ANULACION: cada raiz reconoce un solo motivo del combo", () => {
  // Una raiz que reconoce dos textos confirma el codigo equivocado cuando el
  // portal renumera: "Vehículos Oficiales" y "Vehículos adelantados" empiezan igual.
  for (const [clave, motivo] of Object.entries(MOTIVOS_DE_ANULACION)) {
    const reconoce = MOTIVOS.filter(([, texto]) => motivo.raiz.test(texto))
    assert.strictEqual(reconoce.length, 1, `${clave} reconoce ${reconoce.map(([, t]) => t)}`)
  }
})

test("motivosDelMenu: los 14, con Vehículos Oficiales primero", () => {
  const menu = motivosDelMenu()
  assert.strictEqual(menu.length, 14)
  assert.deepStrictEqual(menu[0], { clave: "VEHICULO_OFICIAL", texto: "Vehículos Oficiales" })
  assert.ok(menu.every((m) => motivoConocido(m.clave) && m.texto))
})

test("destinoTrasAprobar: la ultima acta se comprueba, o se anula si el portal dice repetida", () => {
  assert.strictEqual(destinoTrasAprobar({ aviso: "Se generó correctamente la infracción", quedanActas: false }), "COMPROBAR")
  assert.strictEqual(destinoTrasAprobar({ aviso: "", quedanActas: false }), "COMPROBAR")
  assert.strictEqual(destinoTrasAprobar({ aviso: "Infracción repetida", quedanActas: false }), "ANULAR_REPETIDA")
  assert.strictEqual(destinoTrasAprobar({ aviso: "Error inesperado", quedanActas: false }), "COMPROBAR")
})

test("destinoTrasAprobar: con actas por delante, solo sigue si el portal no se quejo", () => {
  assert.strictEqual(destinoTrasAprobar({ aviso: "Se generó correctamente la infracción", quedanActas: true }), "SIGUIENTE_ACTA")
  assert.strictEqual(destinoTrasAprobar({ aviso: "", quedanActas: true }), "SIGUIENTE_ACTA")
  assert.strictEqual(destinoTrasAprobar({ aviso: "Infracción repetida", quedanActas: true }), "MOSTRAR")
  assert.strictEqual(destinoTrasAprobar({ aviso: "Debe completar el dominio", quedanActas: true }), "MOSTRAR")
})

test("esAvisoDeExito: reconoce el aviso de acta generada", () => {
  assert.ok(esAvisoDeExito("Se generó correctamente la infracción"))
  assert.ok(!esAvisoDeExito("Infracción repetida"))
  assert.ok(!esAvisoDeExito(undefined))
})

test("actasDelCaso: el acta unica lleva tambien la caja, el cruce y la chapa del vehiculo", () => {
  const v = {
    formulario: { foto1: 3 }, recuadro_patente: { frame: 3, caja: [1, 2, 3, 4] },
    vehiculo: [{ frame: 3, caja: [5, 6, 7, 8] }], frame_cruce: 4, tir: 1.2, pasado_foto1: 0.1,
    patente: "AB123CD", patente_score: 0.95, lecturas_patente: [{ frame: 3 }]
  }
  const [acta] = actasDelCaso(v)
  assert.deepStrictEqual(acta.vehiculo, v.vehiculo)
  assert.strictEqual(acta.frame_cruce, 4)
  assert.strictEqual(acta.tir, 1.2)
  assert.strictEqual(acta.pasado_foto1, 0.1)
  assert.strictEqual(acta.patente_score, 0.95)
  assert.deepStrictEqual(acta.lecturas_patente, [{ frame: 3 }])
})

test("planDeAprobacion: un acta sola se cierra con Aprobar", () => {
  const plan = planDeAprobacion({ veredicto: { formulario: { foto1: 3 }, recuadro_patente: {} }, filaDeLaMesa: 7 })
  assert.strictEqual(plan.idBoton, ID_APROBAR)
  assert.strictEqual(plan.quedanActas, false)
  assert.strictEqual(plan.fila, 7)
  assert.strictEqual(plan.acta, 0)
})

test("planDeAprobacion: con actas por delante, Aprobar y Generar otra, y cual sigue", () => {
  const v = { actas: [actaLlena(3), actaLlena(9)], formulario: actaLlena(3).formulario }
  const plan = planDeAprobacion({ veredicto: v, actasCargadas: 1, filaDeLaMesa: 7 })
  assert.strictEqual(plan.idBoton, ID_APROBAR_Y_GENERAR_OTRA)
  assert.strictEqual(plan.siguiente.formulario.foto1, 9)
})

test("planDeAprobacion: la segunda acta se anota contra la fila del caso aunque fila_id ya no este", () => {
  // El escuchador borra `fila_id` al anotar el primer clic. Sin la fila guardada
  // al preparar el acta, las correcciones de la segunda se perdian.
  const v = { actas: [actaLlena(3), actaLlena(9)], formulario: actaLlena(3).formulario }
  const plan = planDeAprobacion({ veredicto: v, actasCargadas: 2, fila_id: null, filaDeLaMesa: 7 })
  assert.strictEqual(plan.idBoton, ID_APROBAR)
  assert.strictEqual(plan.fila, 7)
  assert.strictEqual(plan.acta, 1)
})

test("mesaCorrespondeAlCaso: nunca sobre otra rafaga", () => {
  // Una aprobacion lenta puede terminar cuando el portal ya paso al caso
  // siguiente: reabrir la mesa ahi mostraria un acta sobre las fotos de otro.
  assert.strictEqual(mesaCorrespondeAlCaso({ eventoDeLaMesa: "caso-1" }, "caso-1"), true)
  assert.strictEqual(mesaCorrespondeAlCaso({ eventoDeLaMesa: "caso-1" }, "caso-2"), false)
  assert.strictEqual(mesaCorrespondeAlCaso(null, "caso-1"), false)
  assert.strictEqual(mesaCorrespondeAlCaso({}, "caso-1"), false)
})

test("aprobarDesdeLaMesa: dos clics seguidos aprietan el boton del portal una sola vez", async () => {
  // Dos clics son dos actas contra la misma persona por un solo cruce.
  let clics = 0
  const doc = { querySelector: (sel) => (sel === "#aprobarBtn" ? { click: () => { clics++ } } : null) }
  const estadoActual = { veredicto: { formulario: { foto1: 3 }, recuadro_patente: {} }, filaDeLaMesa: 7 }
  const lento = () => new Promise((listo) => setTimeout(() => listo(""), 30))
  const cerrar = async () => ({ avanzo: true })
  await conGlobales({
    document: doc, cerrarMesa: () => {}, miniaturas: () => [], idEvento: () => "caso-1"
  }, () => Promise.all([
    aprobarDesdeLaMesa([], { estadoActual, esperarAviso: lento, cerrar }),
    aprobarDesdeLaMesa([], { estadoActual, esperarAviso: lento, cerrar })
  ]))
  assert.strictEqual(clics, 1)
})

test("siguienteDesdeLaMesa: aprieta Siguiente una vez y cierra la mesa", async () => {
  let clics = 0
  let cerrada = false
  const doc = { querySelector: (sel) => (sel === "#siguienteBtn" ? { click: () => { clics++ } } : null) }
  await conGlobales({ document: doc, cerrarMesa: () => { cerrada = true } }, () => siguienteDesdeLaMesa())
  assert.strictEqual(clics, 1)
  assert.ok(cerrada)
})

test("alClicEnDesenlace: si la persona decide en el portal, la mesa de esa acta se cierra", async () => {
  // Con la mesa escondida por "Ver el portal", un "Aprobar y Generar otra"
  // apretado en el portal carga la acta siguiente, y "Volver a la revision"
  // mostraba la mesa de la acta anterior sobre el formulario de la nueva: su
  // Aprobar emitia otra acta al mismo vehiculo.
  for (const id of [ID_APROBAR, ID_APROBAR_Y_GENERAR_OTRA, ID_SIGUIENTE, "anularFotoBtn"]) {
    let cerrada = 0
    await conGlobales({ cerrarMesa: () => { cerrada++ } }, () => alClicEnDesenlace({ id }))
    assert.strictEqual(cerrada, 1, id)
  }
  let cerrada = 0
  await conGlobales({ cerrarMesa: () => { cerrada++ } }, () => alClicEnDesenlace(null))
  assert.strictEqual(cerrada, 0, "un clic que no es de desenlace no toca la mesa")
})

test("reaperturaSinAvance: si el portal dijo que la genero, o no dijo nada, no se ofrece aprobar de nuevo", () => {
  // El acta puede haber salido y el portal estar lento: otra aprobacion seria
  // otra acta al mismo vehiculo.
  for (const aviso of ["Se generó correctamente la infracción", ""]) {
    const r = reaperturaSinAvance(aviso)
    assert.strictEqual(r.enviada, true, aviso)
    assert.ok(r.mensaje, aviso)
  }
})

test("reaperturaSinAvance: un error del portal deja reintentar, y lo muestra", () => {
  const r = reaperturaSinAvance("Debe completar el dominio")
  assert.strictEqual(r.enviada, false)
  assert.match(r.mensaje, /Debe completar el dominio/)
})

test("aprobarDesdeLaMesa: si el portal dijo que la genero y no avanzo, la mesa vuelve sin Aprobar", async () => {
  // El portal tardo mas de lo que espera `elCasoAvanzo` en pasar al caso
  // siguiente. La mesa volvia con el formulario lleno y Aprobar habilitado.
  const doc = { querySelector: (sel) => (sel === "#aprobarBtn" ? { click: () => {} } : null) }
  const estadoActual = { veredicto: { formulario: { foto1: 3 }, recuadro_patente: {} }, filaDeLaMesa: 7 }
  const reaperturas = []
  await conGlobales({
    document: doc, cerrarMesa: () => {}, miniaturas: () => [], idEvento: () => "caso-1"
  }, () => aprobarDesdeLaMesa([], {
    estadoActual,
    esperarAviso: async () => "Se generó correctamente la infracción",
    cerrar: async () => ({ avanzo: false }),
    reabrir: (mensaje, opciones = {}) => { reaperturas.push({ mensaje, ...opciones }) }
  }))
  assert.strictEqual(reaperturas.length, 1)
  assert.strictEqual(reaperturas[0].enviada, true)
})

test("mesaTrasCargar: si el recorte de la acta no salio, la mesa lo sabe y dice por que", () => {
  // El preview puede seguir mostrando la chapa de la acta anterior: sin esto la
  // mesa la tomaba por buena y habilitaba Aprobar.
  const r = mesaTrasCargar({ ok: false, faltantes: [], recorte: { ok: false, motivo: "el arrastre no cambió el recorte" } })
  assert.strictEqual(r.recorteFallido, true)
  assert.match(r.mensaje, /el arrastre no cambió el recorte/)
  assert.match(r.mensaje, /Recortar de nuevo/)
})

test("mesaTrasCargar: un campo que no se pudo escribir se nombra, y un recorte que salio no se sospecha", () => {
  const r = mesaTrasCargar({ ok: false, faltantes: ["foto2"], recorte: { ok: true } })
  assert.strictEqual(r.recorteFallido, false)
  assert.match(r.mensaje, /foto2/)
})

// El `console.warn` que deja rastro en el navegador, callado en las pruebas.
const CONSOLA_MUDA = { ...console, warn: () => {} }

test("enviarAlPadron: si el servicio no lo guarda, la proxima mesa lo dice", async () => {
  // Un servicio sin reiniciar no tiene /oficiales y contesta 404. La mesa ya le
  // habia dicho a la persona "la proxima vez el bot lo anula solo".
  const r = await conGlobales({
    console: CONSOLA_MUDA, SERVICIO: "http://servicio", fetch: async () => ({ ok: false, status: 404 })
  }, () => enviarAlPadron("AB123CD", "Policía"))
  assert.strictEqual(r.ok, false)
  const avisos = tomarAvisosPendientes()
  assert.strictEqual(avisos.length, 1)
  assert.match(avisos[0], /AB123CD/)
  assert.match(avisos[0], /404/)
  assert.deepStrictEqual(tomarAvisosPendientes(), [], "se dice una sola vez")
})

test("enviarCorrecciones: sin servicio se avisa igual", async () => {
  await conGlobales({
    console: CONSOLA_MUDA, SERVICIO: "http://servicio", fetch: async () => { throw new Error("Failed to fetch") }
  }, () => enviarCorrecciones(7, 0, [{ campo: "foto1", bot: 3, final: 4 }]))
  const avisos = tomarAvisosPendientes()
  assert.strictEqual(avisos.length, 1)
  assert.match(avisos[0], /correcciones/)
  assert.match(avisos[0], /Failed to fetch/)
})

test("enviarAlPadron: si el servicio lo guarda, no hay nada que avisar", async () => {
  const r = await conGlobales({
    SERVICIO: "http://servicio", fetch: async () => ({ ok: true, status: 200 })
  }, () => enviarAlPadron("AB123CD", "Policía"))
  assert.strictEqual(r.ok, true)
  assert.deepStrictEqual(tomarAvisosPendientes(), [])
})

// Un documento con lo justo para que `pintar()` dibuje el panel chico, y los
// botones del portal que se le pasen, por selector.
function docConPanel(botones = {}) {
  const caja = {
    classList: { contains: () => false, add() {}, remove() {}, toggle() {} },
    innerHTML: "",
    querySelector: (sel) => (sel === "#triage-titulo" ? { addEventListener() {} } : null)
  }
  return {
    getElementById: (id) => (id === "triage-asistente" ? caja : null),
    createElement: () => caja,
    body: { appendChild() {} },
    querySelector: (sel) => botones[sel] || null
  }
}

// Lo que `abrirMesaDelActa` necesita del contenido para armar la mesa del caso-1.
const ESTADO_DE_LA_MESA = {
  eventoDeLaMesa: "caso-1",
  veredicto: { formulario: { foto1: 3 }, recuadro_patente: {} }
}
const PAGINA_DEL_CASO = {
  miniaturas: () => [], idEvento: () => "caso-1", elementosMiniatura: () => [],
  // Lo de portal.js que `accionesDeLaMesa` toma por nombre.
  leerFormulario: () => ({}), framesDisponibles: () => [], leerRecorte: () => null, hayAvisoDelPortal: () => false
}

test("abrirMesaDelActa: la mesa que se abre dice lo que no se pudo guardar antes", async () => {
  await conGlobales({
    console: CONSOLA_MUDA, SERVICIO: "http://servicio", fetch: async () => ({ ok: false, status: 404 })
  }, () => enviarAlPadron("AB123CD", "Policía"))
  const abiertas = []
  await conGlobales({ ...PAGINA_DEL_CASO, abrirMesa: (datos) => { abiertas.push(datos) } },
    () => abrirMesaDelActa(null, { estadoActual: ESTADO_DE_LA_MESA }))
  assert.strictEqual(abiertas.length, 1)
  assert.match(abiertas[0].mensaje, /AB123CD NO entró al padrón/)
  assert.deepStrictEqual(tomarAvisosPendientes(), [], "ya se dijo")
})

test("abrirMesaDelActa: si la mesa revienta al abrirse, no deja nada tapando el portal", async () => {
  // `abrirMesa` pone la capa en la pagina antes de pintarla. Si pintar revienta,
  // la capa vacia quedaba encima del portal y no se podia trabajar ni a mano.
  let cerradas = 0
  await conGlobales({
    ...PAGINA_DEL_CASO,
    console: CONSOLA_MUDA,
    document: docConPanel(),
    abrirMesa: () => { throw new Error("se rompió") },
    cerrarMesa: () => { cerradas++ }
  }, () => abrirMesaDelActa(null, { estadoActual: ESTADO_DE_LA_MESA }))
  assert.strictEqual(cerradas, 1)
})

// Un servicio que contesta que si a todo y anota que le pidieron, por ruta.
function servicioQueAnota() {
  const pedidos = []
  const fetch = async (url, opciones) => {
    pedidos.push({ ruta: url.replace("http://servicio", ""), cuerpo: JSON.parse(opciones.body) })
    return { ok: true, status: 200 }
  }
  return { pedidos, fetch }
}

test("anularDesdeLaMesa: anota RECHAZADO de una persona, el motivo y el padron, cuando el caso avanzo", async () => {
  // Anular es lo unico que no se deshace. Anotado como del bot, desapareceria de
  // la comparacion contra el criterio humano, que es lo que mide el registro.
  const { pedidos, fetch } = servicioQueAnota()
  const r = await conGlobales({ ...PAGINA_DEL_CASO, SERVICIO: "http://servicio", fetch, cerrarMesa: () => {} },
    () => anularDesdeLaMesa("VEHICULO_OFICIAL", { dominio: "AB123CD", nota: "Policía" }, {
      estadoActual: { filaDeLaMesa: 7, actasCargadas: 1 }, anular: async () => true, avanzo: async () => true
    }))
  assert.strictEqual(r, true)
  const de = (ruta) => pedidos.filter((p) => p.ruta === ruta).map((p) => p.cuerpo)
  assert.deepStrictEqual(de("/decision"), [{ fila_id: 7, decision_humana: "RECHAZADO" }])
  assert.deepStrictEqual(de("/correccion"),
    [{ fila_id: 7, acta: 0, cambios: [{ campo: "anulacion", bot: null, final: "VEHICULO_OFICIAL" }] }])
  assert.deepStrictEqual(de("/oficiales"), [{ dominio: "AB123CD", nota: "Policía" }])
})

test("anularDesdeLaMesa: si el portal no anulo, o no paso al caso siguiente, no se anota nada ni entra nada al padron", async () => {
  for (const [anulo, avanzo] of [[false, true], [true, false]]) {
    const { pedidos, fetch } = servicioQueAnota()
    const r = await conGlobales({ ...PAGINA_DEL_CASO, SERVICIO: "http://servicio", fetch, cerrarMesa: () => {} },
      () => anularDesdeLaMesa("VEHICULO_OFICIAL", { dominio: "AB123CD", nota: "Policía" }, {
        estadoActual: { filaDeLaMesa: 7 }, anular: async () => anulo, avanzo: async () => avanzo
      }))
    assert.strictEqual(r, false)
    assert.deepStrictEqual(pedidos, [], `anulo=${anulo} avanzo=${avanzo}`)
  }
})

test("anularDesdeLaMesa: si la persona no lo pidio, el dominio no entra al padron", async () => {
  const { pedidos, fetch } = servicioQueAnota()
  await conGlobales({ ...PAGINA_DEL_CASO, SERVICIO: "http://servicio", fetch, cerrarMesa: () => {} },
    () => anularDesdeLaMesa("SIN_DOMINIO", null, {
      estadoActual: { filaDeLaMesa: 7 }, anular: async () => true, avanzo: async () => true
    }))
  assert.ok(pedidos.some((p) => p.ruta === "/decision"), "la anulacion se anoto")
  assert.ok(!pedidos.some((p) => p.ruta === "/oficiales"))
})

test("cerrarTrasAprobar: si el portal no avanzo, el bot saltea y una persona ve el caso", async () => {
  // La unica diferencia a proposito entre los dos caminos: una aprobacion de una
  // persona que no prospero tiene que verla, no perderse en la cola.
  for (const [porPersona, siguientes] of [[true, 0], [false, 1]]) {
    let clics = 0
    const doc = docConPanel({ "#siguienteBtn": { click: () => { clics++ } } })
    const r = await conGlobales({ document: doc }, () =>
      cerrarTrasAprobar({ idDelCaso: "caso-1", repetida: false, porPersona, avanzo: async () => false }))
    assert.deepStrictEqual(r, { avanzo: false })
    assert.strictEqual(clics, siguientes, porPersona ? "persona" : "bot")
  }
})

test("alAparecer: un caso nuevo cierra la mesa del anterior", async () => {
  // Mostrarla sobre las fotos nuevas seria mostrar un acta sobre otra rafaga.
  let cerradas = 0
  await conGlobales({ ...PAGINA_DEL_CASO, document: docConPanel(), cerrarMesa: () => { cerradas++ } },
    () => alAparecer())
  assert.strictEqual(cerradas, 1)
})

test("aprobarDesdeLaMesa: con actas por delante, si el portal se queja la mesa vuelve con el aviso y deja decidir", async () => {
  const doc = { querySelector: (sel) => (sel === `#${ID_APROBAR_Y_GENERAR_OTRA}` ? { click: () => {} } : null) }
  const v = { actas: [actaLlena(3), actaLlena(9)], formulario: actaLlena(3).formulario }
  const reaperturas = []
  await conGlobales({ document: doc, cerrarMesa: () => {}, miniaturas: () => [], idEvento: () => "caso-1" }, () =>
    aprobarDesdeLaMesa([], {
      estadoActual: { veredicto: v, actasCargadas: 1, filaDeLaMesa: 7 },
      esperarAviso: async () => "Infracción repetida",
      reabrir: (mensaje, opciones = {}) => { reaperturas.push({ mensaje, ...opciones }) }
    }))
  assert.strictEqual(reaperturas.length, 1)
  assert.match(reaperturas[0].mensaje, /Infracción repetida/)
  assert.ok(!reaperturas[0].enviada, "un aviso que no es de exito deja reintentar")
})

test("mesaTrasCargar: con todo cargado no hay nada que decir", () => {
  assert.deepStrictEqual(
    mesaTrasCargar({ ok: true, faltantes: [], recorte: { ok: true } }),
    { mensaje: null, recorteFallido: false })
})
