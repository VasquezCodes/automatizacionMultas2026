/**
 * Todo lo que la extensión sabe del DOM del portal SITVE.
 *
 * Está separado del resto porque es lo que se rompe cuando el portal cambia, y
 * porque es donde un error no se ve: completar el campo equivocado produce un
 * acta con el frame equivocado sin ninguna señal.
 *
 * Tres mecánicas del portal que no son obvias y están medidas contra el DOM real:
 *
 * 1. El `value` de las opciones no es el índice del frame, es la ruta del
 *    archivo. Asignar `select.value = 5` no hace nada.
 * 2. Cambiar la cámara dispara una carga asíncrona que REPUEBLA los desplegables
 *    de frames. Si se escriben los frames antes, se pierden.
 * 3. El portal escucha eventos, así que asignar `.value` sin dispararlos deja el
 *    formulario visualmente cargado y funcionalmente vacío.
 */

const CAMPOS = {
  dominio: "#dominio",
  camara: "#camara",
  foto1: "#foto1",
  foto2: "#foto2",
  fotoVideoDesde: "#fotoVideoDesde",
  fotoVideoHasta: "#fotoVideoHasta"
}

/** `.../W15_025B.jpg?sig=...` -> 25. Devuelve -1 si no es una ruta de frame. */
function indiceDeOpcion(valor) {
  const m = String(valor || "").match(/_(\d+)([A-Z])?\.jpg(\?|$)/i)
  return m ? parseInt(m[1], 10) : -1
}

/** Decide si el campo camara debe reportarse como escrito o faltante. */
function decidirCamara(valorFormulario, elementoExiste) {
  if (!elementoExiste) {
    return { escrito: null, faltante: "camara (elemento no encontrado)" }
  }
  if (valorFormulario === null || valorFormulario === undefined) {
    return { escrito: null, faltante: "camara" }
  }
  return { escrito: "camara", faltante: null }
}

/** Decide si el campo dominio debe reportarse como escrito o faltante.
 *
 * Sin este `else` el campo se omitía en silencio, y `formulario.dominio` viene
 * `null` en TODA revisión con evidencia: el panel decía "Completé camara,
 * foto1=4, foto2=9…" sin mencionar que el campo que identifica a quién se multa
 * había quedado vacío.
 */
function decidirDominio(valorFormulario, elementoExiste) {
  if (!elementoExiste) {
    return { escrito: null, faltante: "dominio (elemento no encontrado)" }
  }
  if (!valorFormulario) {
    return { escrito: null, faltante: "dominio (el motor no leyó la patente)" }
  }
  return { escrito: "dominio", faltante: null }
}

/** Asigna y avisa. Sin los eventos el portal no se entera del cambio. */
function asignar(elemento, valor) {
  elemento.value = valor
  for (const tipo of ["input", "change", "blur"]) {
    elemento.dispatchEvent(new Event(tipo, { bubbles: true }))
  }
  elemento.style.backgroundColor = "#e6fffa"
  setTimeout(() => (elemento.style.backgroundColor = ""), 1200)
}

/** Avisa cuando el navegador reemplaza las opciones de un desplegable.
 *
 * Es la única forma de distinguir "el portal repobló" de "las opciones estaban
 * ahí desde antes": la lista puede quedar idéntica —mismo evento, misma cámara,
 * segundo clic del botón— y aun así haber sido reemplazada.
 */
function observarRepoblado(select, alCambiar) {
  const observador = new MutationObserver(alCambiar)
  observador.observe(select, { childList: true })
  return () => observador.disconnect()
}

/**
 * Espera a que el portal repueble el desplegable de frames tras fijar la cámara.
 *
 * Devuelve `{ recargo, motivo }`: si la recarga OCURRIÓ, no si hay opciones.
 * Mirar sólo las opciones daba un falso positivo en los dos casos que más
 * pasan —el portal que ya trae los desplegables poblados, y el segundo clic del
 * botón, donde siguen ahí las opciones del llenado anterior—: volvía al
 * instante, se escribían los cuatro frames y la recarga asíncrona los borraba
 * después, con el panel informando que los había escrito.
 *
 * `observar` y `demorar` se inyectan para poder probar esto sin un navegador.
 */
function esperarOpciones({
  select,
  intentos = 10,
  espera = 500,
  observar = observarRepoblado,
  demorar = setTimeout
} = {}) {
  const sel = select !== undefined ? select : document.querySelector(CAMPOS.foto2)
  if (!sel) {
    return Promise.resolve({
      recargo: false,
      motivo: "no encontré el desplegable de frames"
    })
  }
  return new Promise((listo) => {
    let repoblado = false
    const cortar = observar(sel, () => (repoblado = true))
    const terminar = (resultado) => {
      cortar()
      listo(resultado)
    }
    const mirar = (quedan) => {
      if (repoblado && sel.options.length > 1) {
        return terminar({ recargo: true, motivo: null })
      }
      if (quedan <= 0) {
        return terminar({
          recargo: false,
          motivo: "el portal no repobló los frames de esta cámara"
        })
      }
      demorar(() => mirar(quedan - 1), espera)
    }
    mirar(intentos)
  })
}

/**
 * Completa los seis campos. Devuelve qué se escribió y qué no.
 *
 * Un campo cuyo índice no aparece entre las opciones se deja intacto: elegir la
 * opción más parecida sería poner un frame que nadie eligió.
 */
async function completarFormulario(formulario) {
  const escritos = []
  const faltantes = []

  const camara = document.querySelector(CAMPOS.camara)
  const resultadoCamara = decidirCamara(formulario.camara, !!camara)
  // `null` mientras no se haya tocado la cámara: sin cambio de cámara no hay
  // recarga pendiente que pueda borrar los frames, así que se escriben como
  // siempre. Cuando sí se tocó, los frames dependen de que la recarga haya
  // ocurrido de verdad.
  let recarga = null
  if (resultadoCamara.escrito) {
    asignar(camara, formulario.camara)
    recarga = await esperarOpciones()
    escritos.push(resultadoCamara.escrito)
  } else {
    faltantes.push(resultadoCamara.faltante)
  }

  const dominio = document.querySelector(CAMPOS.dominio)
  const resultadoDominio = decidirDominio(formulario.dominio, !!dominio)
  if (resultadoDominio.escrito) {
    asignar(dominio, String(formulario.dominio).toUpperCase())
    escritos.push(resultadoDominio.escrito)
  } else {
    faltantes.push(resultadoDominio.faltante)
  }

  for (const campo of ["foto1", "foto2", "fotoVideoDesde", "fotoVideoHasta"]) {
    // Escribir sobre opciones que el portal está por reemplazar deja el
    // formulario vacío y el panel diciendo que lo completó. Va a faltantes.
    if (recarga && !recarga.recargo) {
      faltantes.push(`${campo} (${recarga.motivo})`)
      continue
    }
    const indice = formulario[campo]
    const select = document.querySelector(CAMPOS[campo])
    if (indice === null || indice === undefined || !select) {
      faltantes.push(campo)
      continue
    }
    const opcion = [...select.options].find(
      (o) => indiceDeOpcion(o.value) === indice
    )
    if (!opcion) {
      faltantes.push(`${campo} (frame ${indice})`)
      continue
    }
    asignar(select, opcion.value)
    escritos.push(`${campo}=${indice}`)
  }
  return { escritos, faltantes }
}

// Para poder testear las funciones puras con `node --test`. En el navegador esta
// rama no existe y el archivo se comporta como un content script normal.
if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    indiceDeOpcion,
    decidirCamara,
    decidirDominio,
    esperarOpciones,
    completarFormulario
  }
}
