/**
 * Puente al contexto de la página, para hablarle a Jcrop directamente.
 *
 * POR QUE HACE FALTA
 *
 * El portal recorta la chapa con Jcrop, que es un plugin de jQuery. Un content
 * script vive en un mundo aislado: ve el mismo DOM pero NO las variables de la
 * página, así que desde ahí `window.jQuery` no existe y la API de Jcrop es
 * inalcanzable. Este archivo se inyecta EN la página —donde jQuery sí está— y
 * hace de intermediario.
 *
 * Se comunican por eventos del DOM, que es lo único que cruza la frontera entre
 * los dos mundos.
 *
 * POR QUE NO ALCANZABA CON SIMULAR EL MOUSE
 *
 * Simular apretar y arrastrar funciona a veces y falla en silencio: depende de
 * que la miniatura esté visible en pantalla, de acertarle al elemento que
 * escucha, y de que la librería no filtre eventos sintéticos. Pedirle a Jcrop la
 * selección con coordenadas exactas no depende de nada de eso. La simulación
 * queda como respaldo, en `portal.js`.
 */

;(() => {
  const PEDIDO = "triage-recorte-pedido"
  const RESPUESTA = "triage-recorte-hecho"

  const jq = () => window.jQuery || window.$

  /**
   * La API de Jcrop del elemento, buscada por los lugares donde suele quedar.
   *
   * Cambia entre versiones: 0.9.x la guarda en `data('Jcrop')` y algunas
   * integraciones la dejan colgada del elemento. Se prueban todas en vez de
   * apostar a una, porque acertar o no es la diferencia entre que el recorte se
   * haga solo o haya que hacerlo a mano.
   */
  function apiDe(elemento) {
    const $ = jq()
    if ($) {
      const guardada = $(elemento).data("Jcrop")
      if (guardada && typeof guardada.setSelect === "function") return guardada
    }
    for (const clave of ["Jcrop", "jcrop", "_jcrop"]) {
      const suelta = elemento[clave]
      if (suelta && typeof suelta.setSelect === "function") return suelta
    }
    return null
  }

  /**
   * Pasa el recuadro al sistema de coordenadas en que Jcrop lo espera.
   *
   * Con `trueSize` configurado, Jcrop trabaja en píxeles de la imagen original y
   * el recuadro va tal cual. Sin él trabaja en píxeles de pantalla, y hay que
   * escalarlo — por eje, porque esta miniatura se muestra a 336x240 desde
   * 2560x1440 y esas dos escalas no son iguales.
   */
  function enCoordenadasDeJcrop(api, recuadro, natural) {
    const [x1, y1, x2, y2] = recuadro
    let limites = null
    try {
      limites = typeof api.getBounds === "function" ? api.getBounds() : null
    } catch (e) {
      limites = null
    }
    if (!limites || !limites[0] || !limites[1]) return [x1, y1, x2, y2]
    const ex = limites[0] / natural[0]
    const ey = limites[1] / natural[1]
    return [
      Math.round(x1 * ex), Math.round(y1 * ey),
      Math.round(x2 * ex), Math.round(y2 * ey)
    ]
  }

  window.addEventListener(PEDIDO, (ev) => {
    const responder = (ok, motivo, via) =>
      window.dispatchEvent(
        new CustomEvent(RESPUESTA, { detail: { ok, motivo, via } })
      )

    const { id, recuadro } = ev.detail || {}
    const img = id && document.getElementById(id)
    if (!img) return responder(false, `no está la miniatura ${id}`, "puente")
    if (!jq()) return responder(false, "la página no tiene jQuery", "puente")

    const api = apiDe(img)
    if (!api) return responder(false, "esa miniatura no tiene Jcrop iniciado", "puente")

    try {
      api.setSelect(
        enCoordenadasDeJcrop(api, recuadro, [img.naturalWidth, img.naturalHeight])
      )
      responder(true, null, "jcrop")
    } catch (e) {
      responder(false, `Jcrop rechazó la selección: ${e.message}`, "jcrop")
    }
  })
})()
