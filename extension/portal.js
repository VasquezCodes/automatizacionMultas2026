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

/** Asigna y avisa. Sin los eventos el portal no se entera del cambio. */
function asignar(elemento, valor) {
  elemento.value = valor
  for (const tipo of ["input", "change", "blur"]) {
    elemento.dispatchEvent(new Event(tipo, { bubbles: true }))
  }
  elemento.style.backgroundColor = "#e6fffa"
  setTimeout(() => (elemento.style.backgroundColor = ""), 1200)
}

/** Espera a que el portal repueble los desplegables después de fijar la cámara. */
function esperarOpciones(intentos = 10) {
  return new Promise((listo) => {
    const mirar = (quedan) => {
      const sel = document.querySelector(CAMPOS.foto2)
      if ((sel && sel.options.length > 1) || quedan <= 0) return listo(!!sel)
      setTimeout(() => mirar(quedan - 1), 500)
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
  if (resultadoCamara.escrito) {
    asignar(camara, formulario.camara)
    await esperarOpciones()
    escritos.push(resultadoCamara.escrito)
  } else {
    faltantes.push(resultadoCamara.faltante)
  }

  const dominio = document.querySelector(CAMPOS.dominio)
  if (dominio && formulario.dominio) {
    asignar(dominio, String(formulario.dominio).toUpperCase())
    escritos.push("dominio")
  }

  for (const campo of ["foto1", "foto2", "fotoVideoDesde", "fotoVideoHasta"]) {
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
  module.exports = { indiceDeOpcion, decidirCamara }
}
