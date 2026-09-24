# Mesa de revisión — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Una pantalla sobre el portal que aparece cuando el bot deja un acta preparada y muestra en un solo lugar el vehículo, las fotos con el infractor recuadrado y el semáforo de cerca, y el dominio con su chapa. Ahí la persona corrige con el mouse lo que haga falta y aprueba con un clic.

**Architecture:** El servicio suma al veredicto dos datos que ya calcula: la caja del vehículo por frame y el TIR de cada frame. A la cámara le agrega `zoom_semaforo`, y al registro una tabla de correcciones y la carga al padrón. En la extensión, `mesa_modelo.js` hace las cuentas puras, `mesa_vista.js` tiene las piezas de DOM y el visor de rectángulos, y `mesa.js` es la pantalla. `asistente.js` la abre en `prepararParaAprobar` y le pasa `acciones` que escriben en el portal por `portal.js`. Aprobar termina en un clic sobre el botón del portal, que se anota como decisión de una persona.

**Tech Stack:** Python 3.11+, FastAPI, pydantic v2, sqlite3, pytest. Extensión MV3 en JavaScript sin build, con pruebas en `node --test` (Node 22). Pillow para el banco de pruebas.

**Spec:** `docs/superpowers/specs/2026-09-24-mesa-de-revision-design.md`

## Global Constraints

- **La multa la emite el clic de una persona.** Nada en la mesa aprueba sola. `APRUEBA_SOLO` sigue en `false` y no se toca.
- **Lo que se ve es lo que el portal tiene.** Cada pintada de la mesa lee el formulario del portal (`acciones.leerFormulario()`, `acciones.leerRecorte()`). La propuesta del bot solo se usa para comparar y para "↺ volver".
- **Todo con el mouse.** El teclado solo se usa en el campo del dominio: Enter guarda, Esc cancela.
- **Nada lee la lámpara.** `zoom_semaforo` es una región para mostrar. Ningún código mira esos píxeles ni decide con ellos.
- **Sin `innerHTML` en la mesa.** Todo el DOM se arma con `el()` / `elSvg()`, y los estilos que dependen del caso van por `element.style`.
- **Los content scripts comparten el ámbito global.** No se puede repetir un nombre de nivel superior de `portal.js`, `contenido.js` o `asistente.js`, porque un `const` repetido rompe la carga.
- **La mesa nunca rompe el flujo de hoy.** Si falla al abrirse, el acta queda preparada como antes. `MESA_ENCENDIDA = false` la apaga.
- **Se trabaja en un worktree.** El servicio y la extensión del dueño corren en vivo desde `D:\automatizacionMultas2026`. Se trabaja en `D:\automatizacionMultas2026-mesa`, rama `feat/mesa-de-revision`, y se integra al final con su visto bueno.
- **Pruebas de Python** desde el worktree, con el venv principal: `D:/automatizacionMultas2026/.venv/Scripts/python.exe -m pytest -q`. El `pythonpath = ["src"]` de pytest hace que se importe el `src` del worktree.
- **Pruebas de JS:** `node --test extension/asistente.test.js extension/portal.test.js extension/mesa.test.js`. Hay que pasar los archivos, porque `node --test extension/` no los encuentra.
- **Estado de partida medido:** Python 546 pasan y 5 se saltean; JS 127 pasan.
- **Idioma:** español, como el repo. Los comentarios explican por qué.
- **Commits:** mensaje en español con prefijo `feat:`, `fix:`, `test:` o `docs:`, y al final la línea `Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>`.

## Review Focus

1. **Dos aprobaciones seguidas (doble clic, o un clic mientras la primera sigue en curso).** El botón del portal tiene que apretarse una sola vez; dos veces son dos actas. Lo prueba la Tarea 8: "aprobarDesdeLaMesa: dos clics seguidos aprietan el botón del portal una sola vez".
2. **La mesa se reabre cuando el portal ya pasó a otro caso**, por ejemplo después de una aprobación lenta. Nunca tiene que mostrar un acta sobre otra ráfaga. Lo prueba la Tarea 8: `mesaCorrespondeAlCaso`.
3. **Un frame que no está entre las opciones del portal, o que el portal borra después de escribirlo.** La mesa tiene que mostrar el error y el valor que de verdad quedó. Lo prueba la Tarea 4: `escribirFrame`.
4. **Un veredicto de un servicio sin reiniciar**, sin `vehiculo` ni `tir_por_frame`. La mesa se arma igual, avisa una sola vez y no llena la pantalla de "sin TIR". Lo prueba la Tarea 5: `avisosParaMirar` y `avisosDeFrames`.
5. **Un formulario incompleto**, con un campo que el portal vació o sin recorte. Aprobar queda deshabilitado y dice por qué. Lo prueba la Tarea 5: `puedeAprobar`.

---

## File Structure

| Archivo | Responsabilidad |
|---|---|
| `src/triage/veredicto.py` | `Acta` y `Veredicto` suman `vehiculo`, y `Acta` además `frame_cruce`, `tir` y `pasado_foto1`. `Veredicto` suma `tir_por_frame`. Ninguno decide nada. |
| `src/triage/camaras.py` | `ConfigCamara.zoom_semaforo`, que se lee y se guarda. |
| `src/triage/registro.py` | La tabla `correcciones`, `registrar_correcciones`, `correcciones_de` y el bloque `revision_humana` de `metricas`. |
| `src/triage/api.py` | `GET /camara` con la geometría. Nuevos: `POST /camara/semaforo`, `POST /correccion` y `POST /oficiales`. |
| `extension/portal.js` | Lo que la mesa lee y escribe del portal: `leerFormulario`, `framesDisponibles`, `escribirFrame`, `escribirDominio`, `leerRecorte` (con `regionDelPreview`), `hayAvisoDelPortal` y `proporcionDelPreview`. |
| `extension/mesa_modelo.js` | **Nuevo.** Las cuentas puras de la mesa. |
| `extension/mesa.test.js` | **Nuevo.** Las pruebas de `mesa_modelo.js`. |
| `extension/mesa_vista.js` | **Nuevo.** `el`, `elSvg`, `imagenRecortada`, `fotoConDibujo` y el visor `abrirVisor`. |
| `extension/mesa.js` | **Nuevo.** La pantalla: estado, pintado y botones. |
| `extension/mesa.css` | **Nuevo.** Los estilos, acotados a `#triage-mesa`, `#triage-visor` y `#triage-volver-mesa`. |
| `extension/asistente.js` | Abre la mesa y le pasa las `acciones`. También: aprobar, anular y saltear de una persona, los 14 motivos, correcciones y padrón. |
| `extension/manifest.json` | Carga los tres archivos nuevos y `mesa.css`. |
| `extension/banco/mesa.html`, `extension/banco/banco.js` | **Nuevos.** El banco de pruebas: la mesa sobre un caso real con un portal de mentira. |
| `scripts/banco_mesa.py` | **Nuevo.** Arma `extension/banco/datos/` a partir de un caso archivado. |
| `.gitignore` | `extension/banco/datos/` y `extension/banco/capturas/`, porque tienen fotos y patentes reales. |
| `extension/README.md` | Una sección sobre la mesa. |

---

## Preparación: el worktree

- [ ] **Crear el worktree y comprobar el estado de partida**

```bash
cd D:/automatizacionMultas2026
git worktree add ../automatizacionMultas2026-mesa -b feat/mesa-de-revision
cd ../automatizacionMultas2026-mesa
# `datos/` no va a git, y dos pruebas de emergencia leen su vocabulario real.
mkdir -p datos && cp ../automatizacionMultas2026/datos/vocabulario_emergencia.json datos/
D:/automatizacionMultas2026/.venv/Scripts/python.exe -m pytest -q
node --test extension/asistente.test.js extension/portal.test.js
```

Esperado: `546 passed, 5 skipped` y `# pass 127`. Si no da eso, se para acá.

Todos los comandos que siguen corren desde `D:/automatizacionMultas2026-mesa`. Para acortar, en este plan `PY` es `D:/automatizacionMultas2026/.venv/Scripts/python.exe`.

---

## Task 1: El veredicto trae la caja del vehículo y el TIR de cada frame

**Files:**
- Modify: `src/triage/veredicto.py`: clases `Acta` (~87-104) y `Veredicto` (~107-188), helpers nuevos después de `_recuadro_de_chapa` (~254), el `model_copy` final de `_acta_de` (~1617), el `Acta(...)` de `_varias_actas` (~1430) y los dos `return` de `_analizar` (~1236 y ~1246)
- Test: `tests/test_veredicto.py`, `tests/test_multiples_cruces.py`

**Interfaces:**
- Produces: `Veredicto.vehiculo: list[dict]` con la forma `[{"frame": int, "caja": [int, int, int, int]}]`, y `Veredicto.tir_por_frame: list[dict]` con la forma `[{"frame": int, "tir": float}]`. `Acta` suma `vehiculo`, `frame_cruce`, `tir` y `pasado_foto1`. En el JSON de `/analizar` viajan con esos nombres.

- [ ] **Step 1: Pruebas que fallan**

En `tests/test_veredicto.py`, `_acta_con_dominio` recibe la traza. Hay que cambiar la firma y la línea del `elegido`:

```python
def _acta_con_dominio(monkeypatch, tmp_path, patente, traza=None):
```

```python
    elegido = SimpleNamespace(
        traza=traza, cruce=Cruce(c_inicio=5, c_fin=6, c_previo=4, c_mitad=4),
        visibilidad=None, salida_confirmada=True, pasada={}, sin_salida=None,
    )
```

Y al final del archivo:

```python
# --- lo que necesita la mesa de revision -------------------------------------


def test_acta_de_lleva_la_caja_del_vehiculo_en_cada_frame(monkeypatch, tmp_path):
    """La mesa de revision recuadra al infractor en cada foto con esto.

    Sin el recuadro no se sabe de quien es el acta cuando la foto2 muestra en
    primer plano a otro vehiculo: paso el 24/09 en `florencio_varela/186/B`, con
    una moto adelante y el auto multado al fondo.
    """
    from triage.asociacion import Deteccion, Traza

    traza = Traza(track_id=7, detecciones=[
        Deteccion(frame=5, track_id=7, x1=100.4, y1=200.6, x2=300.0, y2=400.0, confianza=0.9),
        Deteccion(frame=4, track_id=7, x1=90.0, y1=250.0, x2=290.0, y2=460.0, confianza=0.9),
    ])
    veredicto = _acta_con_dominio(monkeypatch, tmp_path, "AB123CD", traza=traza)
    assert veredicto.vehiculo == [
        {"frame": 4, "caja": [90, 250, 290, 460]},
        {"frame": 5, "caja": [100, 201, 300, 400]},
    ]


def test_sin_traza_el_vehiculo_viaja_vacio(monkeypatch, tmp_path):
    veredicto = _acta_con_dominio(monkeypatch, tmp_path, "AB123CD")
    assert veredicto.vehiculo == []


def test_analizar_deja_el_tir_de_cada_frame(monkeypatch):
    """La tira de la mesa pinta cada frame en rojo o en amarillo con esto."""
    import numpy as np
    import triage.veredicto as V
    from pathlib import Path
    from types import SimpleNamespace

    lecturas = [
        _lectura(3, 0.0, None),
        _lectura(4, 0.46, None),
        _lectura(5, 1.0, None, recuperado=True),
    ]
    monkeypatch.setattr(V, "leer_rafaga", lambda imagenes, clave: lecturas)
    monkeypatch.setattr(V, "ordenar_temporalmente", lambda l: l)
    monkeypatch.setattr(V, "fases_consensuadas", lambda *a, **kw: {})
    monkeypatch.setattr(V, "detectar_cajas", lambda imagenes: {})
    monkeypatch.setattr(V, "asociar", lambda cajas, instantes=None: [])
    monkeypatch.setattr(V, "analizar_cruces", lambda **kw: [])
    monkeypatch.setattr(V, "contar_mano_contraria", lambda *a, **kw: 0)
    monkeypatch.setattr(V, "_acta_de", lambda elegido, **comunes: V.Veredicto(
        decision=V.Decision.NO_INFRACCION, motivo="nadie cruzo"))

    v = V._analizar(
        {3: np.zeros((10, 10, 3), np.uint8)}, [],
        SimpleNamespace(linea=None, tramos_salida=None),
        SimpleNamespace(ruta=Path("datos/camaras.json")), "x", clave="FOTOS/sf/3/F14/A",
    )
    assert v.tir_por_frame == [
        {"frame": 3, "tir": 0.0},
        {"frame": 4, "tir": 0.5},
        {"frame": 5, "tir": 1.0},
    ]
```

En `tests/test_multiples_cruces.py`, al final:

```python
def test_cada_acta_lleva_la_caja_y_el_cruce_de_SU_vehiculo(monkeypatch):
    """La mesa recuadra y encabeza cada acta con lo de su vehiculo.

    Los campos de arriba del veredicto son los de la primera acta: sin llevarlos
    en cada una, la segunda se mostraria con el recuadro y el TIR de la primera.
    """
    v, _ = _con_actas(monkeypatch, [
        _acta_lista("AB123CD", 3, 8, 2, 10).model_copy(update={
            "vehiculo": [{"frame": 3, "caja": [1, 2, 3, 4]}],
            "frame_cruce": 4, "tir": 1.5, "pasado_foto1": 0.2}),
        _acta_lista("EF456GH", 7, 14, 6, 16).model_copy(update={
            "vehiculo": [{"frame": 7, "caja": [5, 6, 7, 8]}],
            "frame_cruce": 9, "tir": 3.0}),
    ])
    assert [a.vehiculo[0]["frame"] for a in v.actas] == [3, 7]
    assert [a.frame_cruce for a in v.actas] == [4, 9]
    assert [a.tir for a in v.actas] == [1.5, 3.0]
    assert v.actas[0].pasado_foto1 == 0.2
    assert v.actas[1].pasado_foto1 is None
```

- [ ] **Step 2: Verificar que fallan**

Run: `$PY -m pytest tests/test_veredicto.py tests/test_multiples_cruces.py -q -k "vehiculo or tir_de_cada or cruce_de_SU"`
Esperado: 4 FAIL. Pydantic rechaza `vehiculo` y `tir_por_frame` porque no existen, o `_acta_con_dominio` no acepta `traza`.

- [ ] **Step 3: Implementar**

En `class Acta`, después de `lecturas_patente`:

```python
    # La caja de ESTE vehiculo en cada frame, su cruce y cuanto estaba pasado en
    # `foto1`. Los campos de arriba del veredicto son los de la primera acta, y la
    # mesa de revision necesita los de cada una para recuadrar al infractor y
    # encabezar la segunda en adelante. Ver `Veredicto.vehiculo`.
    vehiculo: list[dict] = []
    frame_cruce: int | None = None
    tir: float | None = None
    pasado_foto1: float | None = None
```

En `class Veredicto`, después de `mano_contraria`:

```python
    # La caja del infractor en cada frame donde lo vio el seguimiento:
    # `[{"frame": 17, "caja": [x1, y1, x2, y2]}, ...]`, en pixeles enteros del
    # cuadro original. NO DECIDE NADA: es para la mesa de revision, que recuadra
    # al vehiculo en cada foto. Hace falta porque la foto2 puede mostrar en primer
    # plano a otro vehiculo -una moto, un colectivo- y sin el recuadro no se sabe
    # de quien es el acta.
    vehiculo: list[dict] = []
    # El TIR de cada frame de la rafaga, los recuperados por aritmetica incluidos:
    # `[{"frame": 3, "tir": 0.0}, ...]`. Un frame que no esta es un frame sin TIR
    # determinado. Tampoco decide nada: la mesa pinta con esto la tira de la
    # rafaga y el TIR de cada foto.
    tir_por_frame: list[dict] = []
```

Después de `_recuadro_de_chapa`:

```python
def _cajas_del_vehiculo(traza) -> list[dict]:
    """La caja del vehiculo en cada frame donde lo vio el seguimiento.

    Para la mesa de revision, que recuadra al infractor en cada foto. En enteros,
    porque son pixeles y es lo que se dibuja.
    """
    if traza is None:
        return []
    return [
        {"frame": d.frame, "caja": [round(d.x1), round(d.y1), round(d.x2), round(d.y2)]}
        for d in traza.detecciones
    ]


def _tir_por_frame(tir_por_indice: dict[int, float]) -> list[dict]:
    """El TIR de cada frame, en orden, a la decima que muestra el overlay."""
    return [{"frame": i, "tir": round(t, 1)} for i, t in sorted(tir_por_indice.items())]
```

En `_acta_de`, dentro del `update` del `return veredicto.model_copy(...)` final, junto a `"recuadro_patente"`:

```python
            "vehiculo": _cajas_del_vehiculo(traza_del_caso),
```

En `_varias_actas`, el `Acta(...)` de la lista `actas` queda así:

```python
                Acta(
                    formulario=a.formulario,
                    patente=a.patente,
                    patente_score=a.patente_score,
                    recuadro_patente=a.recuadro_patente,
                    lecturas_patente=a.lecturas_patente,
                    vehiculo=a.vehiculo,
                    frame_cruce=a.frame_cruce,
                    tir=a.tir,
                    pasado_foto1=a.pasado_foto1,
                )
```

En `_analizar`, los dos `return` finales:

```python
    if len(culpables) > 1 or (culpables and sin_juzgar):
        return _varias_actas(
            culpables, comunes, sin_juzgar=len(sin_juzgar), ya_multadas=ya_multadas
        ).model_copy(update={"mano_contraria": contramano,
                             "tir_por_frame": _tir_por_frame(tir_por_indice)})
```

```python
    return _sin_la_ya_multada(_acta_de(elegido, **comunes), ya_multadas).model_copy(
        update={"mano_contraria": contramano,
                "tir_por_frame": _tir_por_frame(tir_por_indice)}
    )
```

- [ ] **Step 4: Verificar que pasan, y la suite entera**

Run: `$PY -m pytest -q`
Esperado: `550 passed, 5 skipped` (4 más que al partir).

- [ ] **Step 5: Commit**

```bash
git add src/triage/veredicto.py tests/test_veredicto.py tests/test_multiples_cruces.py
git commit -m "feat: el veredicto trae la caja del vehiculo por frame y el TIR de cada frame

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## Task 2: La cámara guarda dónde está su semáforo, y el servicio lo expone

**Files:**
- Modify: `src/triage/camaras.py`: `ConfigCamara` (~175-265), helper `_zoom_de` y `RepositorioCamaras.obtener` (~297-313)
- Modify: `src/triage/api.py`: imports, modelo nuevo, `GET /camara` y `POST /camara/semaforo`
- Test: `tests/test_camaras.py`, `tests/test_api.py` (se cambia también `test_calibrar_por_url_deriva_la_clave`)

**Interfaces:**
- Produces:
  - `ConfigCamara.zoom_semaforo: tuple[int, int, int, int] | None`.
  - `GET /camara?url=` → `{"clave", "calibrada", "linea": {"x1","y1","x2","y2"}, "salida": [[x, y], ...], "zoom_semaforo": [x1, y1, x2, y2] | null}`. Los tres últimos solo vienen si la cámara está calibrada.
  - `POST /camara/semaforo {url, x1, y1, x2, y2}` → `{"estado": "ok", "clave"}`. Responde 404 si la cámara no está calibrada y 422 si el rectángulo está vacío.

- [ ] **Step 1: Pruebas que fallan**

En `tests/test_camaras.py`, al final:

```python
def test_el_zoom_del_semaforo_se_guarda_y_se_lee(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    repo.guardar(ConfigCamara(clave="rawson/11/B", linea=LineaDetencion(0, 100, 200, 100),
                              zoom_semaforo=(1540, 10, 1620, 95)))
    config = RepositorioCamaras(tmp_path / "camaras.json").obtener("rawson/11/B")
    assert config.zoom_semaforo == (1540, 10, 1620, 95)


def test_una_camara_sin_semaforo_marcado_no_tiene_zoom(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    repo.guardar(ConfigCamara(clave="rawson/11/B", linea=LineaDetencion(0, 100, 200, 100)))
    assert repo.obtener("rawson/11/B").zoom_semaforo is None
```

En `tests/test_api.py`, `test_calibrar_por_url_deriva_la_clave` compara igualdad exacta con la respuesta de `/camara`, que ahora trae más campos. Hay que reemplazar su último `assert`:

```python
    r = c.get("/camara", params={"url": URL_FRAME}).json()
    assert (r["clave"], r["calibrada"]) == (clave, True)
```

Y al final del archivo:

```python
def test_camara_calibrada_devuelve_sus_lineas_y_el_zoom_del_semaforo(tmp_path):
    """La mesa de revision dibuja la linea y la salida sobre cada foto."""
    c = cliente(tmp_path)
    c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20, "x2": 30, "y2": 40,
                              "salida": [[1, 2], [3, 4]]})
    r = c.get("/camara", params={"url": URL_FRAME}).json()
    assert r["calibrada"] is True
    assert r["linea"] == {"x1": 10, "y1": 20, "x2": 30, "y2": 40}
    assert r["salida"] == [[1, 2], [3, 4]]
    assert r["zoom_semaforo"] is None


def test_marcar_el_semaforo_lo_guarda_sin_tocar_lo_demas(tmp_path):
    """Como recalibrar: remarcar una cosa no reinicia la camara.

    `margen_lampara` es una MEDICION del retardo de la lampara de esa esquina, y
    perderla al marcar el semaforo haria volver las actas en amarillo.
    """
    from dataclasses import replace

    from triage.camaras import RepositorioCamaras

    c = cliente(tmp_path)
    clave = c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20,
                                      "x2": 30, "y2": 40}).json()["clave"]
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    repo.guardar(replace(repo.obtener(clave), margen_lampara=0.7))

    r = c.post("/camara/semaforo", json={"url": URL_FRAME, "x1": 1620, "y1": 95,
                                         "x2": 1540, "y2": 10})
    assert r.status_code == 200

    config = RepositorioCamaras(tmp_path / "camaras.json").obtener(clave)
    assert config.zoom_semaforo == (1540, 10, 1620, 95), "se guarda ordenado"
    assert config.margen_lampara == 0.7
    assert config.linea.x1 == 10
    assert c.get("/camara", params={"url": URL_FRAME}).json()["zoom_semaforo"] == [
        1540, 10, 1620, 95]


def test_marcar_el_semaforo_de_una_camara_sin_calibrar_es_404(tmp_path):
    r = cliente(tmp_path).post("/camara/semaforo", json={"url": URL_FRAME, "x1": 1,
                                                         "y1": 2, "x2": 30, "y2": 40})
    assert r.status_code == 404


def test_un_rectangulo_de_semaforo_vacio_no_se_guarda(tmp_path):
    c = cliente(tmp_path)
    c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20, "x2": 30, "y2": 40})
    r = c.post("/camara/semaforo", json={"url": URL_FRAME, "x1": 5, "y1": 5,
                                         "x2": 6, "y2": 90})
    assert r.status_code == 422


def test_recalibrar_conserva_el_zoom_del_semaforo(tmp_path):
    c = cliente(tmp_path)
    c.post("/calibrar", json={"url": URL_FRAME, "x1": 10, "y1": 20, "x2": 30, "y2": 40})
    c.post("/camara/semaforo", json={"url": URL_FRAME, "x1": 1540, "y1": 10,
                                     "x2": 1620, "y2": 95})
    c.post("/calibrar", json={"url": URL_FRAME, "x1": 11, "y1": 21, "x2": 31, "y2": 41})
    assert c.get("/camara", params={"url": URL_FRAME}).json()["zoom_semaforo"] == [
        1540, 10, 1620, 95]
```

- [ ] **Step 2: Verificar que fallan**

Run: `$PY -m pytest tests/test_camaras.py tests/test_api.py -q`
Esperado: FAIL por el campo `zoom_semaforo` que no existe, la ruta `/camara/semaforo` que da 404/405 y la respuesta de `/camara` sin `linea`.

- [ ] **Step 3: Implementar**

En `ConfigCamara`, como ÚLTIMO campo:

```python
    # Donde esta el semaforo en el cuadro, para AMPLIARLO en la mesa de revision:
    # `(x1, y1, x2, y2)` en pixeles del cuadro original, o `None` si todavia nadie
    # lo marco. NO ES UNA ROI DE LECTURA: ningun codigo mira esos pixeles. La
    # lectura de la lampara se descarto (ver CLAUDE.md); esto solo le dice a la
    # mesa que parte de la foto mostrarle grande a una persona, que es la que mira.
    zoom_semaforo: tuple[int, int, int, int] | None = None
```

Después de `_salida_de`:

```python
def _zoom_de(datos: dict) -> tuple[int, int, int, int] | None:
    """El rectangulo del semaforo, o `None` si la camara no lo tiene marcado."""
    zoom = datos.get("zoom_semaforo")
    return tuple(int(v) for v in zoom) if zoom else None
```

En `RepositorioCamaras.obtener`, un argumento más al `ConfigCamara(...)`. `obtener` arma la config campo por campo, así que si no se lee acá, el dato se pierde en silencio en la próxima recalibración:

```python
            margen_fin_rojo=datos.get("margen_fin_rojo", MARGEN_FIN_ROJO),
            zoom_semaforo=_zoom_de(datos),
        )
```

En `src/triage/api.py`, cambiar `from dataclasses import replace` por:

```python
from dataclasses import asdict, replace
```

Después de `class PedidoCalibracion`:

```python
class PedidoZoomSemaforo(BaseModel):
    """El rectangulo del semaforo de una camara, para ampliarlo en la mesa.

    Por `url` de cualquier frame, como `/calibrar`: la identidad de la camara se
    deriva en un solo lugar.
    """

    url: str
    x1: int
    y1: int
    x2: int
    y2: int
```

Reemplazar el endpoint `camara` entero:

```python
    @app.get("/camara")
    def camara(url: str) -> dict:
        """Identidad de la camara de esa URL, si ya tiene linea, y su geometria.

        Es lo que habilita la calibracion perezosa: la extension pregunta antes de
        analizar y, si falta, pide los clics en el momento. La geometria -linea,
        salida y semaforo- es para la mesa de revision, que la dibuja sobre las
        fotos.
        """
        clave = clave_camara(url)
        try:
            config = repo.obtener(clave)
        except CamaraNoCalibrada:
            return {"clave": clave, "calibrada": False}
        return {
            "clave": clave,
            "calibrada": True,
            "linea": asdict(config.linea),
            "salida": [list(p) for p in config.salida],
            "zoom_semaforo": list(config.zoom_semaforo) if config.zoom_semaforo else None,
        }

    @app.post("/camara/semaforo")
    def zoom_semaforo(pedido: PedidoZoomSemaforo) -> dict:
        """Guarda donde esta el semaforo de la camara, sin tocar nada mas.

        Mismo cuidado que `/calibrar`: se reemplaza UN campo sobre la config que ya
        estaba, porque `guardar` escribe la entrada entera y un default pisaria los
        margenes medidos.
        """
        clave = clave_camara(pedido.url)
        try:
            previa = repo.obtener(clave)
        except CamaraNoCalibrada:
            raise HTTPException(404, f"la camara '{clave}' no esta calibrada")
        x1, x2 = sorted((pedido.x1, pedido.x2))
        y1, y2 = sorted((pedido.y1, pedido.y2))
        if x2 - x1 < 4 or y2 - y1 < 4:
            raise HTTPException(422, "el rectangulo del semaforo esta vacio")
        repo.guardar(replace(previa, zoom_semaforo=(x1, y1, x2, y2)))
        return {"estado": "ok", "clave": clave}
```

- [ ] **Step 4: Verificar**

Run: `$PY -m pytest -q`
Esperado: `557 passed, 5 skipped` (7 más).

- [ ] **Step 5: Commit**

```bash
git add src/triage/camaras.py src/triage/api.py tests/test_camaras.py tests/test_api.py
git commit -m "feat: cada camara guarda donde esta su semaforo, para ampliarlo en la revision

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## Task 3: Las correcciones se anotan, se cuentan, y los oficiales entran al padrón

**Files:**
- Modify: `src/triage/registro.py`: `ESQUEMA_CORRECCIONES`, `Registro.__init__`, `registrar_correcciones`, `correcciones_de` y el bloque nuevo de `metricas`
- Modify: `src/triage/api.py`: modelos `Cambio`, `PedidoCorreccion`, `PedidoOficial` y endpoints `/correccion` y `/oficiales`
- Test: `tests/test_registro.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: `PadronOficiales`, `NOMBRE_DEL_ARCHIVO` y `normalizar` de `triage.oficiales`.
- Produces:
  - `Registro.registrar_correcciones(fila_id: int, acta: int, cambios: list[dict]) -> None`. Cada cambio es `{"campo": str, "bot": Any, "final": Any}`.
  - `Registro.correcciones_de(fila_id) -> list[dict]`.
  - `metricas()["revision_humana"] == {"casos_aprobados", "casos_con_cambios", "cambios_por_campo", "anulaciones_por_motivo"}`.
  - `POST /correccion {fila_id, acta, cambios}` y `POST /oficiales {dominio, nota}`; el segundo responde 422 si el dominio queda vacío.

- [ ] **Step 1: Pruebas que fallan**

En `tests/test_registro.py`, al final:

```python
# --- las correcciones de la mesa de revision --------------------------------


def test_las_correcciones_de_la_mesa_se_anotan_y_se_cuentan(tmp_path):
    """La primera medicion de cuantas veces el acta del bot necesitaba arreglo."""
    r = Registro(tmp_path / "registro.db")
    f1 = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    f2 = r.registrar_veredicto("evt-2", veredicto_ok(), ciego=False)
    f3 = r.registrar_veredicto("evt-3", veredicto_ok(), ciego=False)
    for f in (f1, f2, f3):
        r.registrar_decision(f, "APROBADO")
    r.registrar_correcciones(f1, 0, [
        {"campo": "foto1", "bot": 18, "final": 17},
        {"campo": "dominio", "bot": "MTJ110", "final": "MTJ118"},
    ])
    r.registrar_correcciones(f2, 0, [{"campo": "foto1", "bot": 5, "final": 4}])

    m = r.metricas()["revision_humana"]
    assert m["casos_aprobados"] == 3
    assert m["casos_con_cambios"] == 2
    assert m["cambios_por_campo"] == {"foto1": 2, "dominio": 1}
    assert m["anulaciones_por_motivo"] == {}


def test_las_anulaciones_de_la_mesa_se_cuentan_por_motivo(tmp_path):
    r = Registro(tmp_path / "registro.db")
    f = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    r.registrar_decision(f, "RECHAZADO")
    r.registrar_correcciones(f, 0, [
        {"campo": "anulacion", "bot": None, "final": "VEHICULO_OFICIAL"}])
    m = r.metricas()["revision_humana"]
    assert m["anulaciones_por_motivo"] == {"VEHICULO_OFICIAL": 1}
    assert m["casos_con_cambios"] == 0, "anular no es aprobar con cambios"


def test_el_valor_de_la_correccion_se_guarda_tal_cual(tmp_path):
    r = Registro(tmp_path / "registro.db")
    f = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    cambio = {"campo": "recorte", "bot": {"frame": 4, "caja": [1, 2, 3, 4]},
              "final": {"frame": 5, "caja": [5, 6, 7, 8]}}
    r.registrar_correcciones(f, 1, [cambio])
    assert r.correcciones_de(f) == [{"acta": 1, **cambio}]


def test_una_base_vieja_sin_la_tabla_de_correcciones_sigue_andando(tmp_path):
    ruta = tmp_path / "registro.db"
    with sqlite3.connect(ruta) as con:
        con.executescript(ESQUEMA)
    r = Registro(ruta)
    f = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    r.registrar_correcciones(f, 0, [{"campo": "foto2", "bot": 9, "final": 10}])
    assert r.metricas()["revision_humana"]["cambios_por_campo"] == {"foto2": 1}
```

En `tests/test_api.py`, al final:

```python
def test_la_correccion_se_anota_contra_su_caso(tmp_path):
    from triage.registro import Registro

    c = cliente(tmp_path)
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    fila = c.post("/analizar", json={"evento_id": "evt-1",
                                     "urls": [f"{base}_001A.jpg"]}).json()["fila_id"]
    r = c.post("/correccion", json={"fila_id": fila, "acta": 0, "cambios": [
        {"campo": "foto1", "bot": 18, "final": 17}]})
    assert r.status_code == 200
    assert Registro(tmp_path / "registro.db").correcciones_de(fila) == [
        {"acta": 0, "campo": "foto1", "bot": 18, "final": 17}]


def test_sumar_al_padron_desde_la_mesa(tmp_path):
    """Lo decide una persona mirando la foto: por eso si puede entrar solo."""
    from triage.oficiales import PadronOficiales

    r = cliente(tmp_path).post("/oficiales", json={
        "dominio": "ag 132-mi", "nota": "Policía; anulado desde la revisión"})
    assert r.status_code == 200
    ficha = PadronOficiales(tmp_path / "dominios_oficiales.json").contiene("AG132MI")
    assert ficha["fuente"] == "revision"
    assert "Policía" in ficha["nota"]


def test_un_dominio_vacio_no_entra_al_padron(tmp_path):
    r = cliente(tmp_path).post("/oficiales", json={"dominio": " - ", "nota": "x"})
    assert r.status_code == 422


def test_metricas_traen_la_revision_humana(tmp_path):
    assert "revision_humana" in cliente(tmp_path).get("/metricas").json()
```

- [ ] **Step 2: Verificar que fallan**

Run: `$PY -m pytest tests/test_registro.py tests/test_api.py -q`
Esperado: FAIL con `AttributeError: 'Registro' object has no attribute 'registrar_correcciones'` y 404 en los endpoints.

- [ ] **Step 3: Implementar el registro**

En `src/triage/registro.py`, después de `INDICE_UNICO`:

```python
# Lo que una persona cambio en la mesa de revision antes de aprobar o anular. Una
# fila por campo: `bot` es lo que armo el motor, `final` lo que quedo, los dos en
# JSON porque un frame es un numero y un recorte es un objeto. Es la primera
# medicion de cuantas veces el acta del bot necesitaba arreglo.
ESQUEMA_CORRECCIONES = """
CREATE TABLE IF NOT EXISTS correcciones (
    id        INTEGER PRIMARY KEY AUTOINCREMENT,
    fila_id   INTEGER NOT NULL,
    acta      INTEGER NOT NULL,
    campo     TEXT NOT NULL,
    bot       TEXT,
    final     TEXT,
    momento   TEXT NOT NULL
);
"""
```

En `Registro.__init__`, al final del `with`, después del `ALTER TABLE`:

```python
            # Las bases viejas no la tienen; `IF NOT EXISTS` la crea sin tocar nada.
            con.executescript(ESQUEMA_CORRECCIONES)
```

Después de `registrar_decision`:

```python
    def registrar_correcciones(self, fila_id: int, acta: int, cambios: list[dict]) -> None:
        """Lo que la persona cambio en la mesa, campo por campo, contra su caso.

        `acta` es el numero de acta dentro del caso, desde 0: una rafaga con varios
        infractores tiene una por vehiculo y cada una se corrige por separado.
        """
        momento = datetime.now(UTC).isoformat()
        with self._conexion() as con:
            con.executemany(
                "INSERT INTO correcciones (fila_id, acta, campo, bot, final, momento) "
                "VALUES (?, ?, ?, ?, ?, ?)",
                [
                    (fila_id, acta, c["campo"],
                     json.dumps(c.get("bot"), ensure_ascii=False),
                     json.dumps(c.get("final"), ensure_ascii=False),
                     momento)
                    for c in cambios
                ],
            )

    def correcciones_de(self, fila_id: int) -> list[dict]:
        """Las correcciones de un caso, en el orden en que se anotaron."""
        with self._conexion() as con:
            filas = con.execute(
                "SELECT acta, campo, bot, final FROM correcciones WHERE fila_id = ? "
                "ORDER BY id",
                (fila_id,),
            ).fetchall()
        return [
            {"acta": f["acta"], "campo": f["campo"],
             "bot": json.loads(f["bot"]), "final": json.loads(f["final"])}
            for f in filas
        ]
```

En `metricas`, dentro del `with`, después de `rechazados_bot`:

```python
            # LA REVISION HUMANA. Por caso y no por acta: `decision_humana` es una
            # por fila, y un caso con tres actas es una fila. Los aprobados antes
            # de que existiera la mesa cuentan como "sin cambios" porque nadie los
            # anoto: la cifra sirve desde el dia en que la mesa entra en uso.
            casos_aprobados = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision_humana = ?",
                (APROBADO,),
            ).fetchone()["n"]
            casos_con_cambios = con.execute(
                "SELECT COUNT(DISTINCT c.fila_id) AS n FROM correcciones c "
                "JOIN eventos e ON e.id = c.fila_id "
                "WHERE c.campo != 'anulacion' AND e.decision_humana = ?",
                (APROBADO,),
            ).fetchone()["n"]
            cambios_por_campo = {
                f["campo"]: f["n"]
                for f in con.execute(
                    "SELECT campo, COUNT(*) AS n FROM correcciones "
                    "WHERE campo != 'anulacion' GROUP BY campo"
                )
            }
            anulaciones_por_motivo = {
                json.loads(f["final"]): f["n"]
                for f in con.execute(
                    "SELECT final, COUNT(*) AS n FROM correcciones "
                    "WHERE campo = 'anulacion' GROUP BY final"
                )
            }
```

Y en el `return` de `metricas`, antes de `"tasa_abstencion"`:

```python
            # Cuantas actas del bot tuvo que arreglar una persona, y en que. Es el
            # dato que haria falta para discutir con numeros si algun tipo de caso
            # puede volver a aprobarse solo.
            "revision_humana": {
                "casos_aprobados": casos_aprobados,
                "casos_con_cambios": casos_con_cambios,
                "cambios_por_campo": cambios_por_campo,
                "anulaciones_por_motivo": anulaciones_por_motivo,
            },
```

- [ ] **Step 4: Implementar la API**

En `src/triage/api.py`, a los imports:

```python
from typing import Any

from triage.oficiales import NOMBRE_DEL_ARCHIVO, PadronOficiales, normalizar
```

Después de `PedidoZoomSemaforo`:

```python
class Cambio(BaseModel):
    """Un campo que la persona cambio en la mesa: lo del bot y lo que quedo."""

    campo: str
    bot: Any = None
    final: Any = None


class PedidoCorreccion(BaseModel):
    fila_id: int
    acta: int = 0
    cambios: list[Cambio]


class PedidoOficial(BaseModel):
    dominio: str
    nota: str
```

Después del endpoint `decision`:

```python
    @app.post("/correccion")
    def correccion(pedido: PedidoCorreccion) -> dict:
        """Lo que una persona cambio en la mesa de revision antes de decidir."""
        registro.registrar_correcciones(
            pedido.fila_id, pedido.acta, [c.model_dump() for c in pedido.cambios]
        )
        return {"estado": "ok"}

    @app.post("/oficiales")
    def oficiales(pedido: PedidoOficial) -> dict:
        """Suma un dominio al padron de oficiales desde la mesa de revision.

        Respeta la regla del padron: no se alimenta de lecturas automaticas de
        rotulacion. Lo decide una persona mirando la foto, que ademas confirmo el
        dominio que entra.
        """
        padron = PadronOficiales(Path(directorio_datos) / NOMBRE_DEL_ARCHIVO)
        try:
            ficha = padron.agregar(pedido.dominio, nota=pedido.nota, fuente="revision")
        except ValueError as e:
            raise HTTPException(422, str(e))
        return {"estado": "ok", "dominio": normalizar(pedido.dominio), **ficha}
```

- [ ] **Step 5: Verificar**

Run: `$PY -m pytest -q`
Esperado: `565 passed, 5 skipped` (8 más).

- [ ] **Step 6: Commit**

```bash
git add src/triage/registro.py src/triage/api.py tests/test_registro.py tests/test_api.py
git commit -m "feat: se anotan las correcciones de la revision y un oficial entra al padron desde ahi

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## Task 4: portal.js lee y escribe el formulario para la mesa

**Files:**
- Modify: `extension/portal.js`: funciones nuevas antes del bloque `module.exports`, y `recortarPatente` usa `proporcionDelPreview`
- Test: `extension/portal.test.js`

**Interfaces:**
- Consumes: `CAMPOS`, `indiceDeOpcion`, `asignar`, `sobrevivieron` y `encuadreDelPreview`, que ya están en `portal.js`.
- Produces:
  - `leerFormulario() -> {camara, dominio, foto1, foto2, fotoVideoDesde, fotoVideoHasta}`, con los frames como índice o `null`.
  - `framesDisponibles() -> number[]`.
  - `escribirFrame(campo, indice, {espera, demorar}) -> Promise<{ok, motivo}>`.
  - `escribirDominio(texto) -> {ok, motivo}`.
  - `regionDelPreview(estilo, natural, ventana) -> [x1, y1, x2, y2] | null`.
  - `leerRecorte() -> {url, region} | null`.
  - `hayAvisoDelPortal() -> boolean`.
  - `proporcionDelPreview() -> number`.

- [ ] **Step 1: Pruebas que fallan**

En `extension/portal.test.js`, sumar al `require` de arriba: `leerFormulario`, `framesDisponibles`, `escribirFrame`, `escribirDominio`, `regionDelPreview` y `hayAvisoDelPortal`. Al final del archivo:

```js
// --- lo que la mesa de revision lee y escribe -------------------------------

const RUTA = "FOTOS/florencio_varela/3/186/18620260924143835_T002"

/** Un desplegable del portal: el valor de cada opcion es la ruta del archivo. */
function desplegable(indices, elegido = null) {
  const valorDe = (i) => `${RUTA}_${String(i).padStart(2, "0")}B.jpg`
  return {
    options: [{ value: "", textContent: "Seleccione..." },
      ...indices.map((i) => ({ value: valorDe(i), textContent: String(i) }))],
    value: elegido === null ? "" : valorDe(elegido),
    style: {},
    dispatchEvent: () => true
  }
}

function documentoDelFormulario(campos) {
  const porSelector = {
    "#camara": campos.camara, "#dominio": campos.dominio,
    "#foto1": campos.foto1, "#foto2": campos.foto2,
    "#fotoVideoDesde": campos.fotoVideoDesde, "#fotoVideoHasta": campos.fotoVideoHasta
  }
  return { querySelector: (sel) => porSelector[sel] || null, querySelectorAll: () => [] }
}

async function conDocumento(doc, fn) {
  const antes = global.document
  global.document = doc
  try {
    return await fn()
  } finally {
    global.document = antes
  }
}

test("leerFormulario: los frames salen como indice, no como ruta", async () => {
  const f = [17, 18, 22, 23]
  const doc = documentoDelFormulario({
    camara: { value: "B" }, dominio: { value: "MTJ110" },
    foto1: desplegable(f, 18), foto2: desplegable(f, 22),
    fotoVideoDesde: desplegable(f, 17), fotoVideoHasta: desplegable(f, 23)
  })
  assert.deepStrictEqual(await conDocumento(doc, () => leerFormulario()), {
    camara: "B", dominio: "MTJ110", foto1: 18, foto2: 22, fotoVideoDesde: 17, fotoVideoHasta: 23
  })
})

test("leerFormulario: un campo vacio o que no existe es null, no un frame", async () => {
  const doc = documentoDelFormulario({ camara: { value: "" }, foto1: desplegable([1, 2]) })
  const f = await conDocumento(doc, () => leerFormulario())
  assert.strictEqual(f.foto1, null)
  assert.strictEqual(f.dominio, null)
  assert.strictEqual(f.camara, null)
})

test("framesDisponibles: solo los frames, sin repetir y en orden", async () => {
  const doc = documentoDelFormulario({ foto1: desplegable([22, 17, 18, 17]) })
  assert.deepStrictEqual(await conDocumento(doc, () => framesDisponibles()), [17, 18, 22])
})

test("escribirFrame: elige la opcion por el indice y la deja escrita", async () => {
  const select = desplegable([17, 18, 22], 18)
  const r = await conDocumento(documentoDelFormulario({ foto1: select }),
    () => escribirFrame("foto1", 17, { espera: 0 }))
  assert.deepStrictEqual(r, { ok: true, motivo: null })
  assert.strictEqual(indiceDeOpcion(select.value), 17)
})

test("escribirFrame: un frame que no esta entre las opciones no se escribe", async () => {
  const select = desplegable([17, 18, 22], 18)
  const r = await conDocumento(documentoDelFormulario({ foto1: select }),
    () => escribirFrame("foto1", 40, { espera: 0 }))
  assert.strictEqual(r.ok, false)
  assert.match(r.motivo, /40/)
  assert.strictEqual(indiceDeOpcion(select.value), 18, "no toco lo que habia")
})

test("escribirFrame: si el portal lo borra despues de escribirlo, lo dice", async () => {
  // La recarga asincrona de los desplegables vacia lo recien escrito. La mesa
  // tiene que mostrar lo que de verdad quedo, no lo que pidio.
  const select = desplegable([17, 18, 22], 18)
  select.dispatchEvent = () => {
    setTimeout(() => { select.value = "" }, 0)
    return true
  }
  const r = await conDocumento(documentoDelFormulario({ foto1: select }),
    () => escribirFrame("foto1", 17, { espera: 20 }))
  assert.strictEqual(r.ok, false)
  assert.match(r.motivo, /borró/)
})

test("escribirDominio: escribe el texto tal cual se lo pasan", async () => {
  const campo = { value: "MTJ110", style: {}, dispatchEvent: () => true }
  const r = await conDocumento(documentoDelFormulario({ dominio: campo }),
    () => escribirDominio("MTJ118"))
  assert.deepStrictEqual(r, { ok: true, motivo: null })
  assert.strictEqual(campo.value, "MTJ118")
})

test("escribirDominio: sin el campo en la pagina, lo dice", async () => {
  const r = await conDocumento(documentoDelFormulario({}), () => escribirDominio("MTJ118"))
  assert.strictEqual(r.ok, false)
})

test("regionDelPreview: es la cuenta de encuadreDelPreview al reves", () => {
  // La mesa muestra el recorte que el portal TIENE, leido de su preview, no el
  // que calculo el bot. Si esta cuenta se desvia, la mesa mostraria un recorte
  // distinto del que va al acta.
  const natural = { ancho: 2560, alto: 1440 }
  const ventana = { ancho: 376, alto: 350 }
  const enc = encuadreDelPreview([882, 895, 1150, 1012], ventana, natural)
  const region = regionDelPreview(enc, natural, ventana)
  enc.region.forEach((v, i) =>
    assert.ok(Math.abs(region[i] - v) <= 2, `${region} contra ${enc.region}`))
})

test("regionDelPreview: un preview sin medidas no es un recorte", () => {
  assert.strictEqual(regionDelPreview({ width: 0, height: 0, marginLeft: 0, marginTop: 0 },
    { ancho: 2560, alto: 1440 }, { ancho: 376, alto: 350 }), null)
})

test("hayAvisoDelPortal: un aviso de bootbox abierto cuenta", async () => {
  // Bootbox saca el modal del DOM al cerrarlo: si esta, esta abierto.
  const doc = { querySelector: (sel) => (sel === ".bootbox" ? {} : null), querySelectorAll: () => [] }
  assert.strictEqual(await conDocumento(doc, () => hayAvisoDelPortal()), true)
})

test("hayAvisoDelPortal: el dialogo de anulacion escondido no cuenta", async () => {
  // jQuery UI deja el dialogo en el DOM con display:none. Contarlo escondería la
  // mesa en cada caso, porque el dialogo de anulacion esta siempre.
  const doc = {
    querySelector: () => null,
    querySelectorAll: (sel) => (sel === ".ui-dialog" ? [{ style: { display: "none" } }] : [])
  }
  assert.strictEqual(await conDocumento(doc, () => hayAvisoDelPortal()), false)
})

test("hayAvisoDelPortal: un dialogo a la vista cuenta", async () => {
  const doc = {
    querySelector: () => null,
    querySelectorAll: (sel) => (sel === ".ui-dialog" ? [{ style: { display: "block" } }] : [])
  }
  assert.strictEqual(await conDocumento(doc, () => hayAvisoDelPortal()), true)
})
```

Si `indiceDeOpcion` o `encuadreDelPreview` todavía no están en el `require`, hay que agregarlos también.

- [ ] **Step 2: Verificar que fallan**

Run: `node --test extension/portal.test.js`
Esperado: FAIL con `leerFormulario is not a function` y similares.

- [ ] **Step 3: Implementar**

En `extension/portal.js`, antes de `async function recortarPatente`:

```js
/** Alto sobre ancho de la ventana del preview del portal: la forma del recorte. */
function proporcionDelPreview() {
  const caja = document.getElementById("previewContainer")
  return caja && caja.clientWidth ? caja.clientHeight / caja.clientWidth : 350 / 376
}
```

Y en `recortarPatente`, reemplazar las tres líneas que calculan `proporcion`:

```js
  const region = regionDeRecorte(recuadro, proporcionDelPreview(), natural)
```

Antes del bloque `if (typeof module !== "undefined" ...)`:

```js
/* ---------------------------------------------------------------------------
 * Lo que la mesa de revisión lee y escribe del formulario.
 *
 * La mesa muestra LO QUE EL PORTAL TIENE, no lo que propuso el bot: por eso lee
 * de acá en cada pintada y escribe por el mismo `asignar` que usa el llenado.
 * ------------------------------------------------------------------------- */

/** Lo que el formulario tiene escrito AHORA, con los frames como índice. */
function leerFormulario() {
  const valor = (campo) => {
    const e = document.querySelector(CAMPOS[campo])
    return e && e.value ? e.value : null
  }
  const frame = (campo) => {
    const i = indiceDeOpcion(valor(campo))
    return i >= 0 ? i : null
  }
  return {
    camara: valor("camara"),
    dominio: valor("dominio"),
    foto1: frame("foto1"),
    foto2: frame("foto2"),
    fotoVideoDesde: frame("fotoVideoDesde"),
    fotoVideoHasta: frame("fotoVideoHasta")
  }
}

/** Los frames que ofrece el desplegable, en orden: los únicos que se pueden elegir. */
function framesDisponibles() {
  const select = document.querySelector(CAMPOS.foto1)
  if (!select) return []
  const indices = [...select.options].map((o) => indiceDeOpcion(o.value)).filter((i) => i >= 0)
  return [...new Set(indices)].sort((a, b) => a - b)
}

/**
 * Escribe un frame en su desplegable y comprueba que quedó.
 *
 * Mismo cuidado que el llenado: la opción se elige por índice —el `value` es una
 * ruta—, y se relee después, porque una recarga del portal puede vaciar lo recién
 * escrito sin ninguna señal.
 */
async function escribirFrame(campo, indice, { espera = 300, demorar = setTimeout } = {}) {
  const select = document.querySelector(CAMPOS[campo])
  if (!select) return { ok: false, motivo: `no encontré el campo ${campo}` }
  const opcion = [...select.options].find((o) => indiceDeOpcion(o.value) === indice)
  if (!opcion) {
    return { ok: false, motivo: `el frame ${indice} no está entre las opciones de ${campo}` }
  }
  asignar(select, opcion.value)
  const [quedo] = await sobrevivieron([{ campo, indice, valor: opcion.value }], { espera, demorar })
  return quedo.valor === null
    ? { ok: false, motivo: `el portal borró ${campo} después de escribirlo` }
    : { ok: true, motivo: null }
}

/** Escribe el dominio tal cual. La mesa ya lo pasa en mayúsculas y sin espacios. */
function escribirDominio(texto) {
  const campo = document.querySelector(CAMPOS.dominio)
  if (!campo) return { ok: false, motivo: "no encontré el campo dominio" }
  asignar(campo, texto)
  return campo.value === texto
    ? { ok: true, motivo: null }
    : { ok: false, motivo: "el portal no tomó el dominio" }
}

/**
 * La región del cuadro que muestra el preview: la cuenta de `encuadreDelPreview`
 * al revés. `estilo` son las medidas del `#preview` en píxeles.
 */
function regionDelPreview(estilo, natural, ventana) {
  const { width, height, marginLeft, marginTop } = estilo
  const valido = width > 0 && height > 0 && natural.ancho > 0 && natural.alto > 0 &&
    ventana.ancho > 0 && ventana.alto > 0
  if (!valido) return null
  const ex = width / natural.ancho
  const ey = height / natural.alto
  const x1 = -marginLeft / ex
  const y1 = -marginTop / ey
  return [Math.round(x1), Math.round(y1),
          Math.round(x1 + ventana.ancho / ex), Math.round(y1 + ventana.alto / ey)]
}

/** El recorte que el portal va a mandar con el acta, o `null` si no hay. */
function leerRecorte() {
  const preview = document.getElementById("preview")
  const caja = document.getElementById("previewContainer")
  if (!preview || !caja || !preview.getAttribute("src")) return null
  const px = (v) => parseFloat(v) || 0
  const region = regionDelPreview(
    { width: px(preview.style.width), height: px(preview.style.height),
      marginLeft: px(preview.style.marginLeft), marginTop: px(preview.style.marginTop) },
    { ancho: preview.naturalWidth, alto: preview.naturalHeight },
    { ancho: caja.clientWidth, alto: caja.clientHeight }
  )
  return region ? { url: preview.src, region } : null
}

/**
 * Si el portal tiene abierto un aviso propio (bootbox) o un diálogo de jQuery UI.
 * La mesa se corre cuando pasa: tapa la página entera y el aviso quedaría abajo.
 */
function hayAvisoDelPortal() {
  if (document.querySelector(".bootbox")) return true
  return [...document.querySelectorAll(".ui-dialog")].some((d) => d.style.display !== "none")
}
```

Sumar al `module.exports`: `leerFormulario`, `framesDisponibles`, `escribirFrame`, `escribirDominio`, `regionDelPreview`, `leerRecorte`, `hayAvisoDelPortal` y `proporcionDelPreview`.

- [ ] **Step 4: Verificar**

Run: `node --test extension/portal.test.js extension/asistente.test.js`
Esperado: todo PASS, con 13 pruebas más que antes.

- [ ] **Step 5: Commit**

```bash
git add extension/portal.js extension/portal.test.js
git commit -m "feat: portal.js lee y escribe el formulario para la mesa de revision

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## Task 5: Las cuentas de la mesa, puras y probadas

**Files:**
- Create: `extension/mesa_modelo.js`
- Create: `extension/mesa.test.js`

**Interfaces:**
- Produces (globales en el navegador, `module.exports` en node):
  - constantes: `CAMPOS_DE_FRAME`, `NOMBRE_DE_CAMPO`, `ACERCAMIENTO_DEL_VISOR`;
  - geometría: `cajaEn(vehiculo, frame)`, `mejorVistaDelVehiculo(vehiculo, natural)`, `dentroDelCuadro(region, natural)`, `regionDelVehiculo(caja, natural)`, `regionDelSemaforo(rect, natural)`, `regionDeLaChapa(caja, natural)`, `regionAlrededor(punto, zoom, natural)`, `puntoOriginal(region, rect, clientX, clientY)`, `rectanguloEntre(a, b)`, `estiloDeRecorte(region, natural)`, `cajaEnPorcentajes(caja, region)`;
  - frames y TIR: `frameVecino(disponibles, actual, paso)`, `tirPorFrame(lista)`, `colorDelFrame(tir, frame)` (devuelve `"rojo"`, `"amarillo"` o `"sin"`), `formatoTir(t)`;
  - textos y reglas: `normalizarDominio(texto)`, `cambiosDelActa(acta, portal, recorteNuevo)`, `textoDeCambios(cambios)`, `avisosParaMirar({veredicto, acta, portal})`, `avisosDeFrames(portal, tir)`, `textoDelBotonAprobar(k, total)`, `puedeAprobar({portal, hayRecorte, escribiendo})`, `lecturasAlternativas(lecturas, actual)`, `marcasDeLaTira(portal, frameCruce)`, `lugarDeLaCamara(clave)`, `notaDelPadron(tipo, clave, fecha)`.

- [ ] **Step 1: Pruebas que fallan**

Crear `extension/mesa.test.js`:

```js
/**
 * La parte de la mesa de revisión que decide sin tocar el DOM: qué parte de la
 * foto ampliar, qué cambió contra lo que puso el bot, qué avisar, cuándo se puede
 * aprobar. Un error acá no se ve en la pantalla: se ve en el acta.
 *
 * Corre con `node --test extension/mesa.test.js`, sin instalar nada.
 */
const { test } = require("node:test")
const assert = require("node:assert")
const {
  cajaEn, mejorVistaDelVehiculo, regionDelVehiculo, regionDelSemaforo, regionDeLaChapa,
  regionAlrededor, puntoOriginal, rectanguloEntre, estiloDeRecorte, cajaEnPorcentajes,
  frameVecino, tirPorFrame, colorDelFrame, formatoTir, normalizarDominio,
  cambiosDelActa, textoDeCambios, avisosParaMirar, avisosDeFrames,
  textoDelBotonAprobar, puedeAprobar, lecturasAlternativas, marcasDeLaTira,
  lugarDeLaCamara, notaDelPadron
} = require("./mesa_modelo.js")

const NATURAL = { ancho: 2560, alto: 1440 }

// El caso del 24/09 en florencio_varela/186/B: el Fiesta azul MTJ110.
const VEHICULO = [
  { frame: 17, caja: [714, 850, 1230, 1260] },
  { frame: 18, caja: [894, 732, 1310, 1060] },
  { frame: 22, caja: [1486, 314, 1598, 408] }
]

test("cajaEn: la caja de ese frame, o null si el seguimiento no lo vio", () => {
  assert.deepStrictEqual(cajaEn(VEHICULO, 18), [894, 732, 1310, 1060])
  assert.strictEqual(cajaEn(VEHICULO, 19), null)
  assert.strictEqual(cajaEn(undefined, 18), null)
})

test("mejorVistaDelVehiculo: la mas grande que no esta cortada por el borde", () => {
  const conCortada = [...VEHICULO, { frame: 16, caja: [600, 1000, 1400, 1440] }]
  assert.strictEqual(mejorVistaDelVehiculo(conCortada, NATURAL).frame, 17)
})

test("mejorVistaDelVehiculo: si todas tocan el borde, la mas grande igual", () => {
  const cortadas = [{ frame: 1, caja: [0, 0, 100, 100] }, { frame: 2, caja: [0, 0, 300, 300] }]
  assert.strictEqual(mejorVistaDelVehiculo(cortadas, NATURAL).frame, 2)
})

test("mejorVistaDelVehiculo: sin cajas no hay vista", () => {
  assert.strictEqual(mejorVistaDelVehiculo([], NATURAL), null)
  assert.strictEqual(mejorVistaDelVehiculo(undefined, NATURAL), null)
})

test("regionDelVehiculo: la caja con mas aire adelante que atras", () => {
  // 416 de ancho: 25% a cada costado. 328 de alto: 60% arriba, 30% abajo, para
  // que se vea si lo remolcan o si remolca a otro.
  assert.deepStrictEqual(regionDelVehiculo([894, 732, 1310, 1060], NATURAL),
    [790, 535, 1414, 1158])
})

test("regionDelVehiculo: contra el borde se corre hacia adentro en vez de achicarse", () => {
  const r = regionDelVehiculo([0, 1300, 200, 1440], NATURAL)
  assert.ok(r[0] >= 0 && r[1] >= 0 && r[2] <= 2560 && r[3] <= 1440, `${r}`)
  assert.strictEqual(r[2] - r[0], 300, "mantiene el ancho con el margen")
})

test("regionDelSemaforo: un cuadrado con aire alrededor del rectangulo marcado", () => {
  const [x1, y1, x2, y2] = regionDelSemaforo([1560, 100, 1606, 192], NATURAL)
  assert.strictEqual(x2 - x1, y2 - y1, "es cuadrado")
  assert.ok(x1 < 1560 && x2 > 1606 && y1 < 100 && y2 > 192, "contiene al semaforo")
})

test("regionDelSemaforo: arriba de todo se corre hacia abajo y sigue cuadrado", () => {
  const r = regionDelSemaforo([1572, 5, 1593, 60], NATURAL)
  assert.strictEqual(r[1], 0)
  assert.strictEqual(r[2] - r[0], r[3] - r[1])
})

test("regionDeLaChapa: el recuadro con un poco de aire, sin abrirse de mas", () => {
  const [x1, y1, x2, y2] = regionDeLaChapa([882, 895, 1150, 1012], NATURAL)
  assert.ok(x1 < 882 && y1 < 895 && x2 > 1150 && y2 > 1012)
  assert.ok(x2 - x1 < 1.3 * (1150 - 882))
})

test("regionAlrededor: el acercamiento del visor, centrado en el clic y dentro del cuadro", () => {
  assert.deepStrictEqual(regionAlrededor({ x: 1280, y: 720 }, 4, NATURAL), [960, 540, 1600, 900])
  assert.deepStrictEqual(regionAlrededor({ x: 10, y: 10 }, 4, NATURAL), [0, 0, 640, 360])
})

test("puntoOriginal: de la pantalla al pixel del cuadro, segun la region a la vista", () => {
  const rect = { left: 100, top: 50, width: 640, height: 360 }
  assert.deepStrictEqual(puntoOriginal([960, 540, 1600, 900], rect, 100, 50), { x: 960, y: 540 })
  assert.deepStrictEqual(puntoOriginal([960, 540, 1600, 900], rect, 420, 230), { x: 1280, y: 720 })
})

test("rectanguloEntre: da igual para que lado se arrastro", () => {
  assert.deepStrictEqual(rectanguloEntre({ x: 50, y: 80 }, { x: 10, y: 20 }), [10, 20, 50, 80])
})

test("estiloDeRecorte: la imagen se agranda y se corre para que se vea solo la region", () => {
  const e = estiloDeRecorte([640, 360, 1920, 1080], NATURAL)
  assert.strictEqual(e.width, "200%")
  assert.strictEqual(e.left, "-50%")
  assert.strictEqual(e.top, "-50%")
  assert.strictEqual(e.aspectRatio, "1280 / 720")
})

test("cajaEnPorcentajes: el rectangulo dibujado encima, relativo a la region", () => {
  assert.deepStrictEqual(cajaEnPorcentajes([960, 540, 1280, 720], [640, 360, 1920, 1080]), {
    left: "25%", top: "25%", width: "25%", height: "25%"
  })
})

test("frameVecino: el anterior o el siguiente entre los que ofrece el portal", () => {
  const disponibles = [17, 18, 20, 22]
  assert.strictEqual(frameVecino(disponibles, 18, -1), 17)
  assert.strictEqual(frameVecino(disponibles, 18, 1), 20, "salta el 19, que no existe")
  assert.strictEqual(frameVecino(disponibles, 22, 1), null)
  assert.strictEqual(frameVecino(disponibles, 17, -1), null)
})

test("frameVecino: sin frame elegido arranca por la punta", () => {
  assert.strictEqual(frameVecino([3, 4, 5], null, 1), 3)
  assert.strictEqual(frameVecino([3, 4, 5], null, -1), 5)
  assert.strictEqual(frameVecino([], 4, 1), null)
})

test("tirPorFrame y colorDelFrame: rojo, amarillo o sin determinar", () => {
  const tir = tirPorFrame([{ frame: 10, tir: 0 }, { frame: 11, tir: 0.4 }])
  assert.strictEqual(colorDelFrame(tir, 10), "amarillo")
  assert.strictEqual(colorDelFrame(tir, 11), "rojo")
  assert.strictEqual(colorDelFrame(tir, 12), "sin")
  assert.strictEqual(colorDelFrame(tir, null), "sin")
  assert.deepStrictEqual(tirPorFrame(undefined), {})
})

test("formatoTir: con coma, y dice cuando no se sabe", () => {
  assert.strictEqual(formatoTir(3.6), "3,6 s")
  assert.strictEqual(formatoTir(0), "0,0 s")
  assert.strictEqual(formatoTir(undefined), "sin determinar")
})

test("normalizarDominio: mayusculas, sin espacios ni guiones", () => {
  assert.strictEqual(normalizarDominio(" ag 132-mi "), "AG132MI")
  assert.strictEqual(normalizarDominio(null), "")
})

const ACTA_DEL_BOT = {
  formulario: { dominio: "MTJ110", camara: "B", foto1: 18, foto2: 22,
                fotoVideoDesde: 17, fotoVideoHasta: 23 },
  recuadro_patente: { frame: 18, caja: [882, 895, 1150, 1012] }
}
const PORTAL = { ...ACTA_DEL_BOT.formulario }

test("cambiosDelActa: sin tocar nada no hay cambios", () => {
  assert.deepStrictEqual(cambiosDelActa(ACTA_DEL_BOT, { ...PORTAL }), [])
})

test("cambiosDelActa: cada campo distinto, con lo que puso el bot y lo que quedo", () => {
  const portal = { ...PORTAL, foto1: 17, dominio: "MTJ118" }
  assert.deepStrictEqual(cambiosDelActa(ACTA_DEL_BOT, portal), [
    { campo: "foto1", bot: 18, final: 17 },
    { campo: "dominio", bot: "MTJ110", final: "MTJ118" }
  ])
})

test("cambiosDelActa: el dominio se compara normalizado", () => {
  assert.deepStrictEqual(cambiosDelActa(ACTA_DEL_BOT, { ...PORTAL, dominio: "mtj 110" }), [])
})

test("cambiosDelActa: el recorte rehecho en la mesa tambien cuenta", () => {
  const nuevo = { frame: 17, caja: [700, 1000, 800, 1060] }
  assert.deepStrictEqual(cambiosDelActa(ACTA_DEL_BOT, { ...PORTAL }, nuevo), [
    { campo: "recorte", bot: ACTA_DEL_BOT.recuadro_patente, final: nuevo }
  ])
})

test("textoDeCambios: lo que dice la barra antes de aprobar", () => {
  assert.strictEqual(textoDeCambios([]), "Sin cambios: vas a aprobar lo que armó el bot")
  assert.strictEqual(
    textoDeCambios([{ campo: "foto1", bot: 18, final: 17 }, { campo: "dominio", bot: "A", final: "B" }]),
    "Cambiaste: foto1 (f18 → f17) · dominio")
})

const VEREDICTO = { sin_acta: 0, motivo: "cruzó con el rojo iniciado hace 5.0s" }
const ACTA_LIMPIA = { ...ACTA_DEL_BOT, vehiculo: VEHICULO, patente_score: 1, pasado_foto1: 0 }

test("avisosParaMirar: un acta limpia no avisa nada", () => {
  assert.deepStrictEqual(avisosParaMirar({ veredicto: VEREDICTO, acta: ACTA_LIMPIA, portal: PORTAL }), [])
})

test("avisosParaMirar: el vehiculo que quedo sin acta, con el motivo", () => {
  const v = { sin_acta: 1, motivo: "Quedaron 1 sin acta: el del frame 15" }
  const avisos = avisosParaMirar({ veredicto: v, acta: ACTA_LIMPIA, portal: PORTAL })
  assert.strictEqual(avisos.length, 1)
  assert.match(avisos[0], /otro vehículo cruzó en rojo y quedó sin acta/)
  assert.match(avisos[0], /frame 15/)
})

test("avisosParaMirar: foto1 medio pasada, mientras siga siendo la del bot", () => {
  const acta = { ...ACTA_LIMPIA, pasado_foto1: 0.4 }
  assert.match(avisosParaMirar({ veredicto: VEREDICTO, acta, portal: PORTAL })[0], /40% pasado/)
  assert.deepStrictEqual(
    avisosParaMirar({ veredicto: VEREDICTO, acta, portal: { ...PORTAL, foto1: 17 } }), [],
    "si la persona la cambio, el porcentaje ya no habla de esa foto")
})

test("avisosParaMirar: la foto donde el detector no vio al vehiculo", () => {
  assert.deepStrictEqual(
    avisosParaMirar({ veredicto: VEREDICTO, acta: ACTA_LIMPIA, portal: { ...PORTAL, foto2: 23 } }),
    ["en foto2 (f23) el detector no vio al vehículo"])
})

test("avisosParaMirar: un veredicto viejo, sin cajas, avisa una sola vez", () => {
  // Pasa hasta que se reinicia el servicio: la extension ya espera `vehiculo` y
  // el servicio viejo no lo manda. La mesa se arma igual y lo dice.
  const acta = { ...ACTA_DEL_BOT, patente_score: 1 }
  const avisos = avisosParaMirar({ veredicto: VEREDICTO, acta, portal: PORTAL })
  assert.strictEqual(avisos.length, 1)
  assert.match(avisos[0], /no trae el recuadro/)
})

test("avisosParaMirar: patente con menos de 90% de confianza", () => {
  const acta = { ...ACTA_LIMPIA, patente_score: 0.87 }
  assert.deepStrictEqual(avisosParaMirar({ veredicto: VEREDICTO, acta, portal: PORTAL }),
    ["la patente se leyó con 87% de confianza"])
})

const TIR_DEL_CASO = tirPorFrame([
  { frame: 16, tir: 0 }, { frame: 17, tir: 3.4 }, { frame: 18, tir: 3.6 },
  { frame: 22, tir: 6 }, { frame: 23, tir: 7 }
])

test("avisosDeFrames: con los frames del bot, nada", () => {
  assert.deepStrictEqual(avisosDeFrames(PORTAL, TIR_DEL_CASO), [])
})

test("avisosDeFrames: amarillo, y un orden que no cierra", () => {
  assert.deepStrictEqual(avisosDeFrames({ ...PORTAL, foto1: 16 }, TIR_DEL_CASO),
    ["foto1 (f16) está en amarillo", "el video empieza después de foto1"])
  assert.deepStrictEqual(avisosDeFrames({ ...PORTAL, foto1: 23 }, TIR_DEL_CASO),
    ["foto1 quedó después de foto2"])
})

test("avisosDeFrames: sin TIR por frame (servicio viejo) no avisa de mas", () => {
  assert.deepStrictEqual(avisosDeFrames(PORTAL, {}), [])
})

test("avisosDeFrames: un frame sin TIR se avisa cuando los demas lo tienen", () => {
  const tir = tirPorFrame([{ frame: 17, tir: 3.4 }, { frame: 18, tir: 3.6 }, { frame: 23, tir: 7 }])
  assert.deepStrictEqual(avisosDeFrames(PORTAL, tir), ["foto2 (f22) no tiene TIR determinado"])
})

test("textoDelBotonAprobar: dice cuantas actas quedan", () => {
  assert.strictEqual(textoDelBotonAprobar(1, 1), "✓ Aprobar")
  assert.strictEqual(textoDelBotonAprobar(1, 3), "✓ Aprobar y seguir con el acta 2 de 3")
  assert.strictEqual(textoDelBotonAprobar(3, 3), "✓ Aprobar")
})

test("puedeAprobar: con todo escrito y recortado, si", () => {
  assert.deepStrictEqual(puedeAprobar({ portal: PORTAL, hayRecorte: true, escribiendo: false }),
    { ok: true, motivo: null })
})

test("puedeAprobar: un campo que el portal vacio frena, y dice cual", () => {
  const r = puedeAprobar({ portal: { ...PORTAL, foto2: null }, hayRecorte: true, escribiendo: false })
  assert.strictEqual(r.ok, false)
  assert.match(r.motivo, /foto2/)
})

test("puedeAprobar: sin recorte no, porque el portal revienta al enviar", () => {
  const r = puedeAprobar({ portal: PORTAL, hayRecorte: false, escribiendo: false })
  assert.strictEqual(r.ok, false)
  assert.match(r.motivo, /recorte/)
})

test("puedeAprobar: mientras escribe en el portal, no", () => {
  assert.strictEqual(puedeAprobar({ portal: PORTAL, hayRecorte: true, escribiendo: true }).ok, false)
})

test("lecturasAlternativas: las otras lecturas validas, de mas a menos confianza", () => {
  const lecturas = [
    { detecciones: [{ candidatos: [
      { texto: "UKU155", score: 0.888, formato_valido: true },
      { texto: "DKU155", score: 0.82, formato_valido: true },
      { texto: "UXU155", score: 0.81, formato_valido: true },
      { texto: "UKU1S5", score: 0.9, formato_valido: false }
    ] }] },
    { detecciones: [{ candidatos: [{ texto: "DKU155", score: 0.85, formato_valido: true }] }] }
  ]
  assert.deepStrictEqual(lecturasAlternativas(lecturas, "UKU155"), ["DKU155", "UXU155"])
  assert.deepStrictEqual(lecturasAlternativas(undefined, "UKU155"), [])
})

test("marcasDeLaTira: F1, F2, video y cruce; dos en el mismo frame se apilan", () => {
  const marcas = marcasDeLaTira({ ...PORTAL, fotoVideoDesde: 18 }, 21)
  assert.deepStrictEqual(marcas[18], ["▶", "F1"])
  assert.deepStrictEqual(marcas[21], ["cruce"])
  assert.deepStrictEqual(marcas[22], ["F2"])
  assert.deepStrictEqual(marcas[23], ["■"])
})

test("lugarDeLaCamara: la clave dicha como se lee", () => {
  assert.strictEqual(lugarDeLaCamara("FOTOS/florencio_varela/3/186/B"),
    "Florencio Varela · 186 · cámara B")
  assert.strictEqual(lugarDeLaCamara("FOTOS/pocito/3/814"), "Pocito · 814")
  assert.strictEqual(lugarDeLaCamara(undefined), "")
})

test("notaDelPadron: de donde salio el dato, para poder revisarlo despues", () => {
  assert.strictEqual(notaDelPadron("Policía", "FOTOS/pocito/3/814/B", "2026-09-24"),
    "Policía; anulado desde la revisión, FOTOS/pocito/3/814/B, 2026-09-24")
})
```

- [ ] **Step 2: Verificar que fallan**

Run: `node --test extension/mesa.test.js`
Esperado: FAIL con `Cannot find module './mesa_modelo.js'`.

- [ ] **Step 3: Implementar**

Crear `extension/mesa_modelo.js`:

```js
/**
 * La mesa de revisión, la parte que decide sin tocar el DOM.
 *
 * Todo lo que la mesa calcula —qué parte de la foto ampliar, qué cambió contra lo
 * que puso el bot, qué avisar, cuándo se puede aprobar— vive acá, puro, para poder
 * probarlo con `node --test` como el resto de la extensión. `mesa.js` dibuja y
 * escucha; esto no toca el documento.
 *
 * Las regiones y cajas van siempre en píxeles del cuadro original, como las manda
 * el servicio: `[x1, y1, x2, y2]`.
 *
 * Ver docs/superpowers/specs/2026-09-24-mesa-de-revision-design.md.
 */

// Los cuatro campos del formulario que son frames, en el orden en que se muestran.
const CAMPOS_DE_FRAME = ["foto1", "foto2", "fotoVideoDesde", "fotoVideoHasta"]

// Cómo se nombra cada campo cuando se le habla a la persona.
const NOMBRE_DE_CAMPO = {
  foto1: "foto1",
  foto2: "foto2",
  fotoVideoDesde: "inicio del video",
  fotoVideoHasta: "fin del video",
  dominio: "dominio",
  camara: "cámara",
  recorte: "recorte"
}

// Margen alrededor de la caja del vehículo, en fracciones de su tamaño. Más
// arriba que abajo: en estas cámaras el vehículo se aleja hacia arriba del
// cuadro, y lo que lo remolca —o lo que remolca él— queda adelante.
const MARGEN_DEL_VEHICULO = { costado: 0.25, arriba: 0.6, abajo: 0.3 }

// Píxeles contra el borde a partir de los cuales una caja está cortada.
const BORDE_DEL_CUADRO = 8

// Aire alrededor del rectángulo del semáforo que marcó la persona.
const AIRE_DEL_SEMAFORO = 0.3

// Aire alrededor del recuadro de la chapa en el zoom del dominio. Poco: la caja
// del detector ya es generosa (ver `HOLGURA_SOBRE_LA_CHAPA` en portal.js).
const AIRE_DE_LA_CHAPA = 0.12

// Por debajo de esta confianza la patente se avisa en "Para mirar". Es el
// objetivo del motor, el mismo que usa el panel (`UMBRAL_CONFIANZA_PATENTE`).
const CONFIANZA_SIN_AVISO = 0.9

// Cuánto se acerca el visor con el primer clic al marcar el semáforo, que en el
// cuadro entero mide unos pocos píxeles de pantalla.
const ACERCAMIENTO_DEL_VISOR = 4

/** La caja del vehículo en ese frame, o `null` si el seguimiento no lo vio ahí. */
function cajaEn(vehiculo, frame) {
  const vista = (vehiculo || []).find((v) => v.frame === frame)
  return vista ? vista.caja : null
}

function areaDeCaja([x1, y1, x2, y2]) {
  return Math.max(0, x2 - x1) * Math.max(0, y2 - y1)
}

function tocaElBorde([x1, y1, x2, y2], natural) {
  return x1 <= BORDE_DEL_CUADRO || y1 <= BORDE_DEL_CUADRO ||
    x2 >= natural.ancho - BORDE_DEL_CUADRO || y2 >= natural.alto - BORDE_DEL_CUADRO
}

/**
 * El frame donde mejor se ve el vehículo: el de caja más grande sin tocar el
 * borde, que es donde está más cerca y entero. Si todas tocan un borde, la más
 * grande igual. `null` sin cajas.
 */
function mejorVistaDelVehiculo(vehiculo, natural) {
  const todas = (vehiculo || []).filter((v) => v && v.caja)
  if (!todas.length) return null
  const enteras = todas.filter((v) => !tocaElBorde(v.caja, natural))
  const candidatas = enteras.length ? enteras : todas
  return candidatas.reduce((mejor, v) => (areaDeCaja(v.caja) > areaDeCaja(mejor.caja) ? v : mejor))
}

/**
 * La región dentro del cuadro, con su tamaño redondeado a píxeles enteros. Si se
 * sale, se CORRE hacia adentro en vez de achicarse, igual que `regionDeRecorte`:
 * mantiene el nivel de zoom contra el borde.
 */
function dentroDelCuadro([x1, y1, x2, y2], natural) {
  const w = Math.max(1, Math.round(Math.min(x2 - x1, natural.ancho)))
  const h = Math.max(1, Math.round(Math.min(y2 - y1, natural.alto)))
  const nx1 = Math.round(Math.min(Math.max(x1, 0), natural.ancho - w))
  const ny1 = Math.round(Math.min(Math.max(y1, 0), natural.alto - h))
  return [nx1, ny1, nx1 + w, ny1 + h]
}

/** Lo que se muestra en "1 · Vehículo": la caja con margen. */
function regionDelVehiculo(caja, natural) {
  const [x1, y1, x2, y2] = caja
  const w = x2 - x1
  const h = y2 - y1
  return dentroDelCuadro([
    x1 - w * MARGEN_DEL_VEHICULO.costado,
    y1 - h * MARGEN_DEL_VEHICULO.arriba,
    x2 + w * MARGEN_DEL_VEHICULO.costado,
    y2 + h * MARGEN_DEL_VEHICULO.abajo
  ], natural)
}

/**
 * El zoom del semáforo: un cuadrado con aire alrededor del rectángulo que marcó
 * la persona. Cuadrado porque el hueco donde se muestra es cuadrado.
 */
function regionDelSemaforo(rect, natural) {
  const [x1, y1, x2, y2] = rect
  const cx = (x1 + x2) / 2
  const cy = (y1 + y2) / 2
  const lado = Math.max(x2 - x1, y2 - y1) * (1 + 2 * AIRE_DEL_SEMAFORO)
  return dentroDelCuadro([cx - lado / 2, cy - lado / 2, cx + lado / 2, cy + lado / 2], natural)
}

/** El zoom de la chapa en "3 · Dominio": el recuadro con un poco de aire. */
function regionDeLaChapa(caja, natural) {
  const [x1, y1, x2, y2] = caja
  const ax = (x2 - x1) * AIRE_DE_LA_CHAPA
  const ay = (y2 - y1) * AIRE_DE_LA_CHAPA
  return dentroDelCuadro([x1 - ax, y1 - ay, x2 + ax, y2 + ay], natural)
}

/** Una región `zoom` veces más chica que el cuadro, centrada en el punto. */
function regionAlrededor(punto, zoom, natural) {
  const w = natural.ancho / zoom
  const h = natural.alto / zoom
  return dentroDelCuadro([punto.x - w / 2, punto.y - h / 2, punto.x + w / 2, punto.y + h / 2], natural)
}

/** De un punto de la pantalla al píxel del cuadro, según la región a la vista. */
function puntoOriginal(region, rect, clientX, clientY) {
  const [x1, y1, x2, y2] = region
  return {
    x: Math.round(x1 + ((clientX - rect.left) / rect.width) * (x2 - x1)),
    y: Math.round(y1 + ((clientY - rect.top) / rect.height) * (y2 - y1))
  }
}

/** El rectángulo entre dos puntos, sin importar para qué lado se arrastró. */
function rectanguloEntre(a, b) {
  return [Math.min(a.x, b.x), Math.min(a.y, b.y), Math.max(a.x, b.x), Math.max(a.y, b.y)]
}

/**
 * Cómo poner la imagen entera para que se vea solo `region`: agrandada y corrida,
 * en porcentajes del contenedor, que lleva la forma de la región. Sirve a
 * cualquier tamaño y no hace falta esperar a que la imagen cargue.
 */
function estiloDeRecorte(region, natural) {
  const [x1, y1, x2, y2] = region
  const w = x2 - x1
  const h = y2 - y1
  return {
    width: `${(natural.ancho / w) * 100}%`,
    left: `${(-x1 / w) * 100}%`,
    top: `${(-y1 / h) * 100}%`,
    aspectRatio: `${w} / ${h}`
  }
}

/** Un rectángulo del cuadro, en porcentajes de la región a la vista. */
function cajaEnPorcentajes(caja, region) {
  const [rx1, ry1, rx2, ry2] = region
  const w = rx2 - rx1
  const h = ry2 - ry1
  return {
    left: `${((caja[0] - rx1) / w) * 100}%`,
    top: `${((caja[1] - ry1) / h) * 100}%`,
    width: `${((caja[2] - caja[0]) / w) * 100}%`,
    height: `${((caja[3] - caja[1]) / h) * 100}%`
  }
}

/**
 * El frame anterior (`paso` -1) o siguiente (+1) entre los que ofrece el portal,
 * o `null` si no hay. Salta los que faltan: el portal no siempre ofrece todos.
 */
function frameVecino(disponibles, actual, paso) {
  const lista = [...new Set(disponibles || [])].sort((a, b) => a - b)
  if (!lista.length) return null
  if (actual === null || actual === undefined) return paso > 0 ? lista[0] : lista[lista.length - 1]
  if (paso > 0) return lista.find((i) => i > actual) ?? null
  const anteriores = lista.filter((i) => i < actual)
  return anteriores.length ? anteriores[anteriores.length - 1] : null
}

/** El TIR de cada frame como objeto, desde la lista que manda el servicio. */
function tirPorFrame(lista) {
  const tir = {}
  for (const { frame, tir: t } of lista || []) tir[frame] = t
  return tir
}

/** `"rojo"`, `"amarillo"` (TIR 0) o `"sin"` (sin determinar). */
function colorDelFrame(tir, frame) {
  const t = frame === null || frame === undefined ? undefined : tir[frame]
  if (t === undefined || t === null) return "sin"
  return t > 0 ? "rojo" : "amarillo"
}

/** "3,6 s", o "sin determinar". Con coma, como se escribe acá. */
function formatoTir(t) {
  return t === undefined || t === null ? "sin determinar" : `${t.toFixed(1).replace(".", ",")} s`
}

/**
 * El dominio como se compara y se escribe: mayúsculas, sin espacios ni guiones.
 * Es la misma regla que `oficiales.normalizar` del servicio.
 */
function normalizarDominio(texto) {
  return String(texto || "").toUpperCase().replace(/[^A-Z0-9]/g, "")
}

/**
 * Qué cambió la persona contra lo que armó el bot, campo por campo.
 *
 * `acta` es la del motor; `portal` lo que el formulario tiene ahora;
 * `recorteNuevo` el recorte que la persona rehízo en la mesa, o `null`. Solo se
 * listan los campos que difieren. Es lo que se anota en `/correccion`.
 */
function cambiosDelActa(acta, portal, recorteNuevo = null) {
  const bot = (acta && acta.formulario) || {}
  const cambios = []
  for (const campo of CAMPOS_DE_FRAME) {
    if ((portal[campo] ?? null) !== (bot[campo] ?? null)) {
      cambios.push({ campo, bot: bot[campo] ?? null, final: portal[campo] ?? null })
    }
  }
  if (normalizarDominio(portal.dominio) !== normalizarDominio(bot.dominio)) {
    cambios.push({ campo: "dominio", bot: bot.dominio ?? null, final: portal.dominio ?? null })
  }
  if (recorteNuevo) {
    cambios.push({ campo: "recorte", bot: (acta && acta.recuadro_patente) || null, final: recorteNuevo })
  }
  return cambios
}

/** El resumen de la barra: qué se va a aprobar. */
function textoDeCambios(cambios) {
  if (!cambios.length) return "Sin cambios: vas a aprobar lo que armó el bot"
  const partes = cambios.map((c) =>
    CAMPOS_DE_FRAME.includes(c.campo)
      ? `${NOMBRE_DE_CAMPO[c.campo]} (f${c.bot ?? "—"} → f${c.final ?? "—"})`
      : NOMBRE_DE_CAMPO[c.campo] || c.campo)
  return `Cambiaste: ${partes.join(" · ")}`
}

/**
 * Lo que la franja "Para mirar" avisa arriba. Cada aviso sale de un dato del
 * veredicto; sin ninguno, la franja no aparece.
 *
 * No hay avisos por TIR bajo: el 21/09 se decidió no tratar distinto los cruces
 * con poco rojo.
 */
function avisosParaMirar({ veredicto, acta, portal }) {
  const v = veredicto || {}
  const a = acta || {}
  const bot = a.formulario || {}
  const avisos = []
  if (v.sin_acta > 0) {
    avisos.push(
      (v.sin_acta === 1
        ? "otro vehículo cruzó en rojo y quedó sin acta"
        : `${v.sin_acta} vehículos más cruzaron en rojo y quedaron sin acta`) +
      (v.motivo ? ` (${v.motivo})` : ""))
  }
  if (a.pasado_foto1 > 0 && portal.foto1 === bot.foto1) {
    avisos.push(`en foto1 el vehículo ya está ${Math.round(a.pasado_foto1 * 100)}% pasado de la línea`)
  }
  const vehiculo = a.vehiculo || []
  if (!vehiculo.length) {
    avisos.push("este veredicto no trae el recuadro del vehículo: fijate cuál es en las fotos")
  } else {
    for (const campo of ["foto1", "foto2"]) {
      const frame = portal[campo]
      if (frame !== null && frame !== undefined && !cajaEn(vehiculo, frame)) {
        avisos.push(`en ${campo} (f${frame}) el detector no vio al vehículo`)
      }
    }
  }
  if (a.patente_score > 0 && a.patente_score < CONFIANZA_SIN_AVISO) {
    avisos.push(`la patente se leyó con ${Math.round(a.patente_score * 100)}% de confianza`)
  }
  return avisos
}

/**
 * Lo que conviene saber de los frames elegidos ahora: en amarillo, sin TIR, o en
 * un orden que no cierra. AVISA, NO IMPIDE: decide la persona.
 *
 * "Sin TIR" solo se avisa si el servicio mandó el TIR por frame: sin eso —un
 * servicio sin reiniciar— todos saldrían sin TIR y el aviso no diría nada.
 */
function avisosDeFrames(portal, tir) {
  const avisos = []
  const conTir = Object.keys(tir || {}).length > 0
  for (const campo of CAMPOS_DE_FRAME) {
    const frame = portal[campo]
    if (frame === null || frame === undefined) continue
    const color = colorDelFrame(tir || {}, frame)
    if (color === "amarillo") avisos.push(`${NOMBRE_DE_CAMPO[campo]} (f${frame}) está en amarillo`)
    if (color === "sin" && conTir) avisos.push(`${NOMBRE_DE_CAMPO[campo]} (f${frame}) no tiene TIR determinado`)
  }
  const hay = (x) => x !== null && x !== undefined
  const { foto1, foto2, fotoVideoDesde: desde, fotoVideoHasta: hasta } = portal
  if (hay(foto1) && hay(foto2) && foto1 > foto2) avisos.push("foto1 quedó después de foto2")
  if (hay(desde) && hay(foto1) && desde > foto1) avisos.push("el video empieza después de foto1")
  if (hay(hasta) && hay(foto2) && hasta < foto2) avisos.push("el video termina antes de foto2")
  return avisos
}

/** El texto del botón de aprobar según queden actas del caso. `k` empieza en 1. */
function textoDelBotonAprobar(k, total) {
  return k < total ? `✓ Aprobar y seguir con el acta ${k + 1} de ${total}` : "✓ Aprobar"
}

/**
 * Si se puede apretar Aprobar, y si no, por qué. No es una salvaguarda de
 * criterio sino de correctitud: aprobar con un campo vacío emite un acta rota, y
 * el portal revienta al enviar sin recorte.
 */
function puedeAprobar({ portal, hayRecorte, escribiendo }) {
  if (escribiendo) return { ok: false, motivo: "Esperá: estoy escribiendo en el portal" }
  for (const campo of ["dominio", "camara", ...CAMPOS_DE_FRAME]) {
    const v = portal[campo]
    if (v === null || v === undefined || v === "") {
      return { ok: false, motivo: `Falta ${NOMBRE_DE_CAMPO[campo]} en el formulario del portal` }
    }
  }
  if (!hayRecorte) return { ok: false, motivo: "Falta el recorte de la patente" }
  return { ok: true, motivo: null }
}

/**
 * Las otras lecturas que el bot tuvo para esa chapa, para elegir con un clic:
 * distintas de la actual, con formato válido, de mayor a menor confianza.
 */
function lecturasAlternativas(lecturas, actual, maximo = 4) {
  const vistas = new Map()
  const propia = normalizarDominio(actual)
  for (const lectura of lecturas || []) {
    for (const deteccion of lectura.detecciones || []) {
      for (const c of deteccion.candidatos || []) {
        const texto = normalizarDominio(c.texto)
        if (!texto || !c.formato_valido || texto === propia) continue
        vistas.set(texto, Math.max(vistas.get(texto) || 0, c.score || 0))
      }
    }
  }
  return [...vistas.entries()].sort((a, b) => b[1] - a[1]).slice(0, maximo).map(([t]) => t)
}

/** Lo que la tira marca sobre cada frame: ▶, F1, cruce, F2 y ■, en ese orden. */
function marcasDeLaTira(portal, frameCruce) {
  const marcas = {}
  const poner = (frame, marca) => {
    if (frame === null || frame === undefined) return
    if (!marcas[frame]) marcas[frame] = []
    marcas[frame].push(marca)
  }
  poner(portal.fotoVideoDesde, "▶")
  poner(portal.foto1, "F1")
  poner(frameCruce, "cruce")
  poner(portal.foto2, "F2")
  poner(portal.fotoVideoHasta, "■")
  return marcas
}

/** "Florencio Varela · 186 · cámara B", desde `FOTOS/florencio_varela/3/186/B`. */
function lugarDeLaCamara(clave) {
  const partes = String(clave || "").split("/").filter(Boolean)
  if (partes[0] === "FOTOS") partes.shift()
  if (!partes.length) return ""
  const localidad = partes[0].split("_")
    .map((p) => p.charAt(0).toUpperCase() + p.slice(1)).join(" ")
  const ultima = partes[partes.length - 1]
  const carril = partes.length > 1 && /^[A-Z]$/.test(ultima) ? ultima : null
  const resto = carril ? partes.slice(1, -1) : partes.slice(1)
  const esquina = resto.length ? resto[resto.length - 1] : null
  return [localidad, esquina, carril ? `cámara ${carril}` : null].filter(Boolean).join(" · ")
}

/** La nota con la que un dominio entra al padrón desde la mesa. */
function notaDelPadron(tipo, clave, fecha) {
  return `${tipo}; anulado desde la revisión, ${clave}, ${fecha}`
}

// Para poder testear con `node --test`. En el navegador esta rama no existe.
if (typeof module !== "undefined" && module.exports) {
  module.exports = {
    CAMPOS_DE_FRAME,
    NOMBRE_DE_CAMPO,
    ACERCAMIENTO_DEL_VISOR,
    cajaEn,
    mejorVistaDelVehiculo,
    dentroDelCuadro,
    regionDelVehiculo,
    regionDelSemaforo,
    regionDeLaChapa,
    regionAlrededor,
    puntoOriginal,
    rectanguloEntre,
    estiloDeRecorte,
    cajaEnPorcentajes,
    frameVecino,
    tirPorFrame,
    colorDelFrame,
    formatoTir,
    normalizarDominio,
    cambiosDelActa,
    textoDeCambios,
    avisosParaMirar,
    avisosDeFrames,
    textoDelBotonAprobar,
    puedeAprobar,
    lecturasAlternativas,
    marcasDeLaTira,
    lugarDeLaCamara,
    notaDelPadron
  }
}
```

- [ ] **Step 4: Verificar**

Run: `node --test extension/mesa.test.js`
Esperado: todo PASS.

- [ ] **Step 5: Commit**

```bash
git add extension/mesa_modelo.js extension/mesa.test.js
git commit -m "feat: las cuentas de la mesa de revision, puras y probadas

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## Task 6: Las piezas de DOM, el visor y el banco de pruebas

**Files:**
- Create: `extension/mesa_vista.js`
- Create: `extension/mesa.css`
- Create: `extension/banco/mesa.html`
- Create: `extension/banco/banco.js`
- Create: `scripts/banco_mesa.py`
- Modify: `.gitignore`

**Interfaces:**
- Consumes: todo `mesa_modelo.js` (Tarea 5) y `regionDeRecorte` de `portal.js`.
- Produces:
  - `el(tag, atributos, ...hijos) -> Element`.
  - `elSvg(tag, atributos) -> SVGElement`.
  - `imagenRecortada(url, region, natural, clase) -> Element`.
  - `fotoConDibujo({url, natural, caja, linea, salida, sinCaja}) -> Element`.
  - `abrirVisor(opciones) -> Promise<{frame, caja} | null>`. Las opciones son: `titulo`, `instruccion`, `textoGuardar`, `textoPrevia`, `frame`, `frames`, `url(frame)`, `natural`, `encuadre(frame)`, `permitirCuadroEntero`, `acercarConClic`, `vistaPrevia(frame, caja) -> {url, region}`.
  - El banco: `extension/banco/mesa.html` lee `datos/caso.js` (`window.CASO_DEL_BANCO = {veredicto, natural, frames: [{frame, url}], camara}`).

Esta tarea no tiene pruebas de node: es DOM. Sus cuentas ya están probadas en la Tarea 5. Se verifica en el banco, con capturas de Chrome sin ventana.

- [ ] **Step 1: El script que arma los datos del banco**

Crear `scripts/banco_mesa.py`:

```python
"""Arma el banco de pruebas de la mesa de revision con un caso archivado.

    uv run python scripts/banco_mesa.py <carpeta del caso> [--clave CLAVE]
        [--camaras datos/camaras.json] [--extra extra.json]

Deja en `extension/banco/datos/` -fuera de git: son fotos y patentes reales- las
imagenes del caso y `caso.js`, que `extension/banco/mesa.html` carga para montar
la mesa sin el portal.

El archivo guarda en tamano completo solo los frames del acta. Los demas salen de
la hoja de contacto (`rafaga.jpg`) a 320 de ancho: alcanzan para la tira y para
ver la escena, no para leer una chapa. Se asume que los frames van de 0 en
adelante, que es lo normal; la hoja no dice otra cosa.

`--extra` mezcla un JSON sobre el veredicto. Sirve para los casos archivados antes
de que el veredicto trajera `vehiculo` y `tir_por_frame`.
"""

import argparse
import json
import re
import shutil
from pathlib import Path

from PIL import Image

DESTINO = Path("extension/banco/datos")
# Asi arma la hoja `archivo.hoja_de_contacto`.
ANCHO_MINIATURA = 320
POR_FILA = 5
DEL_ACTA = re.compile(r"(?:acta\d+_)?(foto1|foto2|video_desde|video_hasta)_(\d+)")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="Banco de pruebas de la mesa de revision")
    ap.add_argument("caso", type=Path)
    ap.add_argument("--clave", help="la camara, p. ej. FOTOS/florencio_varela/3/186/B")
    ap.add_argument("--camaras", type=Path, default=Path("datos/camaras.json"))
    ap.add_argument("--extra", type=Path)
    args = ap.parse_args(argv)

    veredicto = json.loads((args.caso / "veredicto.json").read_text(encoding="utf-8"))
    if args.extra:
        veredicto.update(json.loads(args.extra.read_text(encoding="utf-8")))

    grandes = {}
    for foto in sorted(args.caso.glob("*.jpg")):
        m = DEL_ACTA.fullmatch(foto.stem)
        if m:
            grandes[int(m.group(2))] = foto
    if not grandes:
        raise SystemExit("el caso no tiene frames del acta: ¿es una infraccion?")
    ancho, alto = Image.open(next(iter(grandes.values()))).size

    if DESTINO.exists():
        shutil.rmtree(DESTINO)
    DESTINO.mkdir(parents=True)

    hoja = Image.open(args.caso / "rafaga.jpg")
    alto_mini = round(alto * ANCHO_MINIATURA / ancho)
    frames = []
    for pos in range(POR_FILA * (hoja.height // alto_mini)):
        fila, col = divmod(pos, POR_FILA)
        mini = hoja.crop((col * ANCHO_MINIATURA, fila * alto_mini,
                          (col + 1) * ANCHO_MINIATURA, (fila + 1) * alto_mini))
        if max(mini.convert("L").getextrema()) < 8:   # el relleno negro del final
            break
        nombre = f"f{pos:03d}.jpg"
        if pos in grandes:
            shutil.copy(grandes[pos], DESTINO / nombre)
        else:
            mini.save(DESTINO / nombre, quality=85)
        frames.append({"frame": pos, "url": f"datos/{nombre}"})

    camara = {"clave": args.clave or "", "linea": None, "salida": [], "zoom_semaforo": None}
    if args.clave and args.camaras.exists():
        datos = json.loads(args.camaras.read_text(encoding="utf-8")).get(args.clave)
        if datos:
            camara.update(linea=datos["linea"], salida=datos.get("salida", []),
                          zoom_semaforo=datos.get("zoom_semaforo"))

    caso = {"veredicto": veredicto, "natural": {"ancho": ancho, "alto": alto},
            "frames": frames, "camara": camara}
    (DESTINO / "caso.js").write_text(
        "// Generado por scripts/banco_mesa.py. Fotos y patentes reales: no va a git.\n"
        f"window.CASO_DEL_BANCO = {json.dumps(caso, ensure_ascii=False, indent=1)}\n",
        encoding="utf-8",
    )
    print(f"banco listo: {len(frames)} frames, {len(grandes)} en tamano completo -> {DESTINO}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
```

Agregar a `.gitignore`:

```
# El banco de la mesa: fotos y patentes reales, igual que datos/.
extension/banco/datos/
extension/banco/capturas/
```

- [ ] **Step 2: Las piezas de DOM y el visor**

Crear `extension/mesa_vista.js`:

```js
/**
 * Piezas de DOM de la mesa de revisión, y el visor donde se marca un rectángulo.
 *
 * SIN innerHTML. Todo se arma con `el()`: el texto que llega del servicio o del
 * portal —un motivo, una patente— nunca se interpreta como HTML. Los estilos que
 * dependen del caso van por `element.style`, que la política de seguridad de la
 * página no bloquea; los fijos, en `mesa.css`, que inyecta el manifiesto.
 *
 * Usa las funciones puras de `mesa_modelo.js`, que se carga antes.
 */

/**
 * Un elemento con sus atributos y sus hijos.
 *
 * `clase` es la clase, `texto` el texto, `estilo` un objeto de estilos, y
 * `alClick`, `alChange`… agregan el escuchador de ese evento. Un atributo en
 * `false`, `null` o `undefined` no se pone: es lo que hace falta para `disabled`
 * y `checked`. Los hijos nulos se saltean y los arreglos se aplanan.
 */
function el(tag, atributos = {}, ...hijos) {
  const nodo = document.createElement(tag)
  for (const [clave, valor] of Object.entries(atributos || {})) {
    if (valor === null || valor === undefined || valor === false) continue
    if (clave === "clase") nodo.className = valor
    else if (clave === "texto") nodo.textContent = valor
    else if (clave === "estilo") Object.assign(nodo.style, valor)
    else if (/^al[A-Z]/.test(clave)) nodo.addEventListener(clave.slice(2).toLowerCase(), valor)
    else nodo.setAttribute(clave, valor === true ? "" : String(valor))
  }
  for (const hijo of hijos.flat(Infinity)) {
    if (hijo === null || hijo === undefined || hijo === false) continue
    nodo.append(hijo instanceof Node ? hijo : String(hijo))
  }
  return nodo
}

/**
 * Una imagen que, si no carga, lo dice en vez de mostrar el ícono roto: el token
 * de las URLs del portal vence, y una foto que no aparece no puede parecer una
 * foto en negro.
 */
function imagenQueAvisa(url) {
  const img = el("img", { src: url, alt: "", draggable: "false", decoding: "async" })
  img.addEventListener("error", () => {
    img.replaceWith(el("span", { clase: "tm-sin-imagen", texto: "no cargó la imagen" }))
  })
  return img
}

const ESPACIO_SVG = "http://www.w3.org/2000/svg"

function elSvg(tag, atributos = {}) {
  const nodo = document.createElementNS(ESPACIO_SVG, tag)
  for (const [clave, valor] of Object.entries(atributos)) nodo.setAttribute(clave, String(valor))
  return nodo
}

/**
 * Una parte de un frame, en grande. El contenedor tiene la forma de la región y la
 * imagen entera va agrandada y corrida adentro, en porcentajes: sirve a cualquier
 * tamaño y no hay que esperar a que la imagen cargue.
 *
 * `--tm-aspecto` le dice al CSS la forma de la región, para limitar el ancho por
 * el alto disponible sin deformarla.
 */
function imagenRecortada(url, region, natural, clase = "") {
  const e = estiloDeRecorte(region, natural)
  const img = imagenQueAvisa(url)
  Object.assign(img.style, { width: e.width, left: e.left, top: e.top })
  const caja = el("div", { clase: `tm-recorte ${clase}`.trim() }, img)
  caja.style.aspectRatio = e.aspectRatio
  caja.style.setProperty("--tm-aspecto", String((region[2] - region[0]) / (region[3] - region[1])))
  return caja
}

/**
 * El frame entero con el recuadro del infractor y las líneas de la cámara.
 *
 * Sin caja la foto sale sin recuadro y, si se pasa `sinCaja`, lo dice: no se
 * inventa un recuadro. El dibujo va en coordenadas del cuadro original, así que
 * coincide a cualquier tamaño.
 */
function fotoConDibujo({ url, natural, caja, linea, salida, sinCaja }) {
  const dibujo = elSvg("svg", {
    viewBox: `0 0 ${natural.ancho} ${natural.alto}`, preserveAspectRatio: "none", class: "tm-dibujo"
  })
  if (linea) {
    dibujo.append(elSvg("line", { x1: linea.x1, y1: linea.y1, x2: linea.x2, y2: linea.y2, class: "tm-linea" }))
  }
  if (salida && salida.length > 1) {
    dibujo.append(elSvg("polyline", { points: salida.map((p) => p.join(",")).join(" "), class: "tm-salida" }))
  }
  if (caja) {
    dibujo.append(elSvg("rect", {
      x: caja[0], y: caja[1], width: caja[2] - caja[0], height: caja[3] - caja[1], class: "tm-caja"
    }))
  }
  const foto = el("div", { clase: "tm-foto" },
    imagenQueAvisa(url),
    dibujo,
    !caja && sinCaja ? el("span", { clase: "tm-foto-nota", texto: sinCaja }) : null)
  foto.style.aspectRatio = `${natural.ancho} / ${natural.alto}`
  return foto
}

/**
 * El visor: un frame en grande donde se arrastra un rectángulo. Lo usan
 * "Recortar de nuevo" (la chapa) y "Marcar" (el semáforo de la cámara).
 *
 * Devuelve una promesa con `{frame, caja}` al guardar, o `null` al cancelar. La
 * caja va en píxeles del cuadro original, como todo lo que viaja al portal y al
 * servicio.
 *
 * Va en su propio contenedor, arriba de la mesa y no adentro: la mesa se vuelve a
 * pintar entera y se llevaría puesto al visor.
 *
 * `acercarConClic`: el primer clic acerca ×4 alrededor del punto y recién ahí se
 * marca. Es para el semáforo, que en el cuadro entero mide pocos píxeles.
 */
function abrirVisor(o) {
  return new Promise((resolver) => {
    let frame = o.frame
    let entero = false
    let region = o.encuadre ? o.encuadre(frame) : null
    let caja = null
    let desde = null
    const raiz = el("div", { id: "triage-visor", role: "dialog", "aria-label": o.titulo })
    document.body.append(raiz)

    const terminar = (valor) => {
      raiz.remove()
      resolver(valor)
    }
    const vista = () => region || [0, 0, o.natural.ancho, o.natural.alto]
    const faltaAcercar = () => Boolean(o.acercarConClic) && !region
    const ayuda = () =>
      faltaAcercar() ? "Hacé clic cerca del semáforo para acercarte"
        : !caja ? o.instruccion
        : "Si quedó bien, guardalo. Si no, arrastrá de nuevo."

    function marcar(lienzo, r) {
      let marca = lienzo.querySelector(".tm-visor-marca")
      if (!caja) {
        if (marca) marca.remove()
        return
      }
      if (!marca) {
        marca = el("div", { clase: "tm-visor-marca" })
        lienzo.append(marca)
      }
      Object.assign(marca.style, cajaEnPorcentajes(caja, r))
    }

    function pintar() {
      const r = vista()
      const lienzo = imagenRecortada(o.url(frame), r, o.natural, "tm-visor-lienzo")
      // Para el banco de pruebas, que arrastra solo y tiene que saber qué se ve.
      lienzo.dataset.region = r.join(",")
      marcar(lienzo, r)
      const punto = (e) => puntoOriginal(r, lienzo.getBoundingClientRect(), e.clientX, e.clientY)
      lienzo.addEventListener("pointerdown", (e) => {
        e.preventDefault()
        try {
          lienzo.setPointerCapture(e.pointerId)
        } catch (_) {
          // Un evento sintético no tiene puntero activo: sin captura igual anda.
        }
        desde = punto(e)
      })
      lienzo.addEventListener("pointermove", (e) => {
        if (!desde || faltaAcercar()) return
        caja = rectanguloEntre(desde, punto(e))
        marcar(lienzo, r)
      })
      lienzo.addEventListener("pointerup", (e) => {
        if (!desde) return
        const inicio = desde
        desde = null
        if (faltaAcercar()) {
          region = regionAlrededor(inicio, ACERCAMIENTO_DEL_VISOR, o.natural)
          caja = null
          pintar()
          return
        }
        const nueva = rectanguloEntre(inicio, punto(e))
        // Un clic suelto no borra lo marcado: marcar es arrastrar.
        if (nueva[2] - nueva[0] >= 4 && nueva[3] - nueva[1] >= 4) caja = nueva
        pintar()
      })

      const previa = caja && o.vistaPrevia ? o.vistaPrevia(frame, caja) : null
      raiz.replaceChildren(
        el("div", { clase: "tm-visor-cabecera" },
          el("b", { texto: o.titulo }),
          el("span", { clase: "tm-tenue", texto: ayuda() })),
        el("div", { clase: "tm-visor-cuerpo" },
          el("div", { clase: "tm-visor-centro" },
            lienzo,
            el("div", { clase: "tm-botones" },
              o.frames ? el("button", { clase: "tm-flecha", texto: "◀", alClick: () => cambiarFrame(-1) }) : null,
              o.frames ? el("span", { clase: "tm-tenue", texto: `frame ${frame}` }) : null,
              o.frames ? el("button", { clase: "tm-flecha", texto: "▶", alClick: () => cambiarFrame(1) }) : null,
              o.permitirCuadroEntero
                ? el("button", { clase: "tm-enlace", texto: entero ? "volver al vehículo" : "ver el cuadro entero", alClick: alternarEntero })
                : null,
              o.acercarConClic && region
                ? el("button", { clase: "tm-enlace", texto: "alejar", alClick: alejar })
                : null)),
          el("div", { clase: "tm-visor-lado" },
            previa ? el("span", { clase: "tm-tenue", texto: o.textoPrevia }) : null,
            previa ? imagenRecortada(previa.url, previa.region, o.natural, "tm-visor-previa") : null,
            el("button", { clase: "tm-boton tm-verde", texto: o.textoGuardar, disabled: !caja,
                           alClick: () => terminar({ frame, caja }) }),
            el("button", { clase: "tm-boton", texto: "Volver a marcar", disabled: !caja,
                           alClick: () => { caja = null; pintar() } }),
            el("button", { clase: "tm-boton", texto: "Cancelar", alClick: () => terminar(null) })))
      )
    }

    function cambiarFrame(paso) {
      const otro = frameVecino(o.frames, frame, paso)
      if (otro === null) return
      frame = otro
      caja = null
      if (!entero) region = o.encuadre ? o.encuadre(frame) : null
      pintar()
    }

    function alternarEntero() {
      entero = !entero
      region = entero ? null : o.encuadre ? o.encuadre(frame) : null
      caja = null
      pintar()
    }

    function alejar() {
      region = null
      caja = null
      pintar()
    }

    pintar()
  })
}
```

- [ ] **Step 3: Los estilos**

Crear `extension/mesa.css`:

```css
/* Mesa de revisión: pantalla completa sobre el portal para aprobar el acta que
   el bot dejó preparada. Ver extension/mesa.js.

   TODO LLEVA EL ID ADELANTE: #triage-mesa, #triage-visor o #triage-volver-mesa.
   El portal es Bootstrap + jQuery UI. Sin el id, sus reglas de h3, p, label o img
   le ganarían a las de acá, y las de acá podrían alcanzar al portal. Por la misma
   razón las clases tienen prefijo tm-. */

#triage-mesa,
#triage-visor {
  --tm-fondo: #0b0f17;
  --tm-panel: #111827;
  --tm-borde: #1f2937;
  --tm-linea: #374151;
  --tm-texto: #e5e7eb;
  --tm-tenue: #9ca3af;
  --tm-rojo: #f87171;
  --tm-amarillo: #fbbf24;
  --tm-celeste: #22d3ee;
  --tm-naranja: #fb923c;
  --tm-verde: #15803d;
  --tm-azul: #2563eb;
  position: fixed;
  inset: 0;
  z-index: 2147483646;
  display: flex;
  flex-direction: column;
  container-type: size;
  background: var(--tm-fondo);
  color: var(--tm-texto);
  font: 14px/1.35 system-ui, -apple-system, "Segoe UI", sans-serif;
  text-align: left;
}

/* El visor va arriba de la mesa; el modal de calibración, arriba de los dos. */
#triage-visor {
  z-index: 2147483647;
  gap: 12px;
  padding: 16px 20px;
  background: rgb(3 7 18 / 96%);
}

#triage-mesa[hidden] {
  display: none;
}

:is(#triage-mesa, #triage-visor) * {
  box-sizing: border-box;
  margin: 0;
  font: inherit;
  line-height: inherit;
  color: inherit;
  text-transform: none;
  letter-spacing: normal;
}

:is(#triage-mesa, #triage-visor) :is(b, strong) {
  font-weight: 700;
}

/* --- botones y textos comunes --------------------------------------------- */

:is(#triage-mesa, #triage-visor) button {
  appearance: none;
  border: 1px solid var(--tm-linea);
  border-radius: 6px;
  padding: 6px 12px;
  background: #1f2937;
  color: var(--tm-texto);
  cursor: pointer;
  white-space: nowrap;
}

:is(#triage-mesa, #triage-visor) button:hover:not(:disabled) {
  background: #273449;
}

:is(#triage-mesa, #triage-visor) button:disabled {
  opacity: 0.45;
  cursor: not-allowed;
}

:is(#triage-mesa, #triage-visor) .tm-verde,
#triage-mesa .tm-aprobar {
  border-color: #16a34a;
  background: var(--tm-verde);
  color: #fff;
  font-weight: 700;
}

#triage-mesa .tm-aprobar {
  padding: 9px 26px;
  font-size: 16px;
}

:is(#triage-mesa, #triage-visor) .tm-azul {
  border-color: var(--tm-azul);
  background: var(--tm-azul);
  color: #fff;
}

#triage-mesa .tm-anular {
  border-color: #9a3412;
  color: #fdba74;
}

#triage-mesa .tm-anular-fuerte {
  border-color: #c2410c;
  background: #9a3412;
  color: #fff;
  font-weight: 700;
}

:is(#triage-mesa, #triage-visor) .tm-flecha {
  min-width: 28px;
  padding: 2px 8px;
}

:is(#triage-mesa, #triage-visor) .tm-enlace,
:is(#triage-mesa, #triage-visor) .tm-enlace:hover:not(:disabled) {
  border: 0;
  padding: 0 2px;
  background: none;
  color: #93c5fd;
  font-size: 12.5px;
  text-decoration: underline;
}

:is(#triage-mesa, #triage-visor) .tm-tenue {
  color: var(--tm-tenue);
}

:is(#triage-mesa, #triage-visor) .tm-chico {
  font-size: 12px;
}

:is(#triage-mesa, #triage-visor) .tm-espacio {
  flex: 1;
}

:is(#triage-mesa, #triage-visor) .tm-botones {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

#triage-mesa .tm-alerta {
  color: var(--tm-amarillo);
}

#triage-mesa .tm-error {
  color: #fca5a5;
  font-weight: 600;
}

#triage-mesa .tm-ok {
  color: #4ade80;
}

/* --- partes de un frame ---------------------------------------------------- */

:is(#triage-mesa, #triage-visor) .tm-recorte {
  position: relative;
  width: 100%;
  overflow: hidden;
  border-radius: 6px;
  background: #000;
}

/* `max-width: none` con !important: si el portal limita las imágenes al ancho
   de su contenedor, la imagen agrandada del recorte queda chica y se ve otra
   parte del cuadro. */
:is(#triage-mesa, #triage-visor) .tm-recorte > img {
  position: absolute;
  display: block;
  height: auto;
  max-width: none !important;
  max-height: none !important;
  border: 0;
  user-select: none;
  -webkit-user-drag: none;
}

:is(#triage-mesa, #triage-visor) .tm-foto {
  position: relative;
  overflow: hidden;
  border-radius: 6px;
  background: #000;
}

:is(#triage-mesa, #triage-visor) .tm-foto > img {
  display: block;
  width: 100%;
  height: 100%;
  max-width: none !important;
  border: 0;
}

:is(#triage-mesa, #triage-visor) .tm-foto > svg {
  position: absolute;
  inset: 0;
  width: 100%;
  height: 100%;
  pointer-events: none;
}

:is(#triage-mesa, #triage-visor) .tm-linea {
  stroke: var(--tm-celeste);
  stroke-width: 2;
  stroke-dasharray: 8 5;
  vector-effect: non-scaling-stroke;
}

:is(#triage-mesa, #triage-visor) .tm-salida {
  fill: none;
  stroke: var(--tm-naranja);
  stroke-width: 2;
  stroke-dasharray: 8 5;
  opacity: 0.8;
  vector-effect: non-scaling-stroke;
}

:is(#triage-mesa, #triage-visor) .tm-caja {
  fill: none;
  stroke: var(--tm-celeste);
  stroke-width: 3;
  vector-effect: non-scaling-stroke;
}

#triage-mesa .tm-foto-nota {
  position: absolute;
  left: 8px;
  bottom: 8px;
  padding: 3px 8px;
  border-radius: 4px;
  background: rgb(0 0 0 / 70%);
  color: #fcd34d;
  font-size: 12px;
}

:is(#triage-mesa, #triage-visor) .tm-tir {
  font-weight: 700;
  font-variant-numeric: tabular-nums;
}

:is(#triage-mesa, #triage-visor) .tm-tir-rojo {
  color: var(--tm-rojo);
}

:is(#triage-mesa, #triage-visor) .tm-tir-amarillo {
  color: var(--tm-amarillo);
}

:is(#triage-mesa, #triage-visor) .tm-tir-sin {
  color: var(--tm-tenue);
  font-weight: 400;
}

:is(#triage-mesa, #triage-visor) .tm-sin-imagen {
  position: absolute;
  inset: 0;
  display: grid;
  place-items: center;
  color: var(--tm-tenue);
  font-size: 12px;
}

#triage-mesa .tm-hueco {
  display: grid;
  place-items: center;
  min-height: 40px;
  padding: 6px;
  border-radius: 6px;
  background: #1f2937;
  color: var(--tm-tenue);
  font-size: 12px;
}

/* --- cabecera y franjas ---------------------------------------------------- */

#triage-mesa .tm-cabecera {
  flex: none;
  display: flex;
  gap: 14px;
  align-items: center;
  padding: 8px 16px;
  border-bottom: 1px solid var(--tm-borde);
  background: var(--tm-panel);
  font-size: 15px;
}

#triage-mesa .tm-insignia {
  padding: 3px 10px;
  border-radius: 5px;
  background: #b91c1c;
  color: #fff;
  font-weight: 700;
  letter-spacing: 0.05em;
}

#triage-mesa .tm-rojo {
  color: var(--tm-rojo);
  font-weight: 700;
}

#triage-mesa .tm-mensaje {
  flex: none;
  padding: 7px 16px;
  background: #7f1d1d;
  color: #fee2e2;
  font-weight: 600;
}

#triage-mesa .tm-para-mirar {
  flex: none;
  padding: 6px 16px;
  background: #422006;
  color: #fcd34d;
}

/* --- cuerpo: vehículo, fotos, dominio -------------------------------------- */

/* El alto que le toca a cada foto: lo que queda de la pantalla menos cabecera,
   franjas, tira, barra y rótulos, dividido en dos. */
#triage-mesa .tm-cuerpo {
  --tm-alto-foto: max(150px, calc((100cqh - 400px) / 2));
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) auto minmax(0, 1fr);
  gap: 12px;
  padding: 12px 16px;
}

#triage-mesa .tm-panel {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-height: 0;
  overflow: auto;
  padding: 10px 12px;
  border-radius: 8px;
  background: var(--tm-panel);
}

#triage-mesa .tm-titulo {
  display: flex;
  gap: 6px;
  align-items: center;
  color: #93c5fd;
  font-size: 12px;
  font-weight: 600;
  letter-spacing: 0.08em;
  text-transform: uppercase;
}

#triage-mesa .tm-titulo b {
  display: inline-grid;
  place-items: center;
  width: 20px;
  height: 20px;
  border-radius: 50%;
  background: #1d4ed8;
  color: #fff;
  font-size: 12px;
}

#triage-mesa .tm-vehiculo {
  align-self: center;
  width: min(100%, calc((100cqh - 330px) * var(--tm-aspecto, 1)));
}

#triage-mesa .tm-vehiculo-entero {
  width: 100%;
  border-radius: 6px;
}

#triage-mesa .tm-chips {
  display: flex;
  flex-wrap: wrap;
  gap: 6px;
  align-items: center;
}

#triage-mesa .tm-chip {
  padding: 2px 10px;
  border: 1px solid var(--tm-linea);
  border-radius: 999px;
  background: none;
  color: #d1d5db;
  font-size: 12.5px;
}

#triage-mesa .tm-chip.tm-elegido {
  border-color: #1d4ed8;
  background: #1d4ed8;
  color: #fff;
}

#triage-mesa .tm-fila-foto {
  display: flex;
  gap: 10px;
  align-items: flex-start;
}

#triage-mesa .tm-columna {
  display: flex;
  flex-direction: column;
  gap: 4px;
}

#triage-mesa .tm-rotulo {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
  min-height: 28px;
}

#triage-mesa .tm-cuerpo .tm-foto {
  width: min(31cqw, calc(var(--tm-alto-foto) * 16 / 9));
}

#triage-mesa .tm-fila-video {
  display: flex;
  flex-wrap: wrap;
  gap: 8px;
  align-items: center;
}

#triage-mesa .tm-cambio {
  display: inline-flex;
  gap: 8px;
  align-items: center;
}

#triage-mesa .tm-etiqueta {
  padding: 1px 8px;
  border-radius: 5px;
  background: #1e3a8a;
  color: #bfdbfe;
  font-size: 12.5px;
}

#triage-mesa .tm-lampara {
  flex: none;
  display: flex;
  flex-direction: column;
  gap: 4px;
  align-items: center;
}

#triage-mesa .tm-lampara-grande {
  width: min(8cqw, 130px);
  margin-top: 32px;
}

#triage-mesa .tm-lampara-chica {
  width: 42px;
}

#triage-mesa .tm-lampara-hueco {
  aspect-ratio: 1;
  justify-content: center;
  padding: 8px;
  border: 2px dashed var(--tm-linea);
  border-radius: 8px;
  color: var(--tm-tenue);
  font-size: 12px;
  text-align: center;
}

#triage-mesa .tm-dominio {
  padding: 6px 0 6px 0.22em;
  border-radius: 6px;
  background: #f3f4f6;
  color: #111827;
  font: 700 min(3.4cqw, 44px)/1.1 ui-monospace, Consolas, monospace;
  letter-spacing: 0.22em;
  text-align: center;
}

#triage-mesa .tm-editor {
  display: flex;
  flex-direction: column;
  gap: 8px;
}

#triage-mesa .tm-entrada {
  width: 100%;
  padding: 4px 10px;
  border: 3px solid #3b82f6;
  border-radius: 6px;
  background: #fff;
  color: #111827;
  font: 700 min(3cqw, 38px)/1.1 ui-monospace, Consolas, monospace;
  letter-spacing: 0.2em;
  text-transform: uppercase;
}

#triage-mesa .tm-recorte-actual {
  display: flex;
  gap: 10px;
  align-items: center;
}

#triage-mesa .tm-recorte-mini {
  flex: none;
  width: 150px;
}

/* --- tira de la ráfaga ------------------------------------------------------ */

#triage-mesa .tm-tira {
  flex: none;
  display: grid;
  grid-auto-flow: column;
  grid-auto-columns: minmax(58px, 1fr);
  gap: 4px;
  padding: 6px 16px 8px;
  overflow-x: auto;
  border-top: 1px solid var(--tm-borde);
  background: #0f172a;
}

#triage-mesa .tm-cuadro,
#triage-mesa .tm-cuadro:hover:not(:disabled) {
  position: relative;
  display: flex;
  flex-direction: column;
  gap: 2px;
  align-items: center;
  padding: 0;
  border: 0;
  background: none;
  color: var(--tm-tenue);
  font-size: 11px;
}

#triage-mesa .tm-cuadro > img {
  width: 100%;
  max-width: none !important;
  aspect-ratio: 16 / 9;
  object-fit: cover;
  border-top: 4px solid var(--tm-linea);
  border-radius: 3px;
}

#triage-mesa .tm-cuadro-rojo > img {
  border-top-color: #dc2626;
}

#triage-mesa .tm-cuadro-amarillo > img {
  border-top-color: #ca8a04;
  opacity: 0.8;
}

#triage-mesa .tm-cuadro:hover > img {
  outline: 2px solid #fff;
}

#triage-mesa .tm-marcas {
  position: absolute;
  top: 6px;
  left: 0;
  right: 0;
  display: flex;
  gap: 2px;
  justify-content: center;
}

#triage-mesa .tm-marcas b {
  padding: 0 4px;
  border-radius: 3px;
  background: #1d4ed8;
  color: #fff;
  font-size: 10.5px;
}

/* --- barra de acciones ------------------------------------------------------ */

#triage-mesa .tm-barra {
  flex: none;
  display: flex;
  gap: 10px;
  align-items: center;
  padding: 8px 16px;
  border-top: 1px solid var(--tm-borde);
  background: var(--tm-panel);
}

/* --- ventanas sobre la mesa: un frame, anular, confirmar ------------------- */

#triage-mesa .tm-capa {
  position: absolute;
  inset: 0;
  z-index: 1;
  display: grid;
  place-items: center;
  background: rgb(0 0 0 / 60%);
}

#triage-mesa .tm-ventana {
  display: flex;
  gap: 16px;
  align-items: flex-start;
  max-width: 92cqw;
  max-height: 92cqh;
  overflow: auto;
  padding: 16px;
  border: 1px solid var(--tm-linea);
  border-radius: 10px;
  background: var(--tm-panel);
  box-shadow: 0 12px 40px rgb(0 0 0 / 60%);
}

#triage-mesa .tm-ventana .tm-foto {
  width: min(60cqw, calc((100cqh - 220px) * 16 / 9));
}

#triage-mesa .tm-ventana-lado {
  display: flex;
  flex-direction: column;
  gap: 8px;
  min-width: 180px;
}

#triage-mesa .tm-menu,
#triage-mesa .tm-confirmar {
  flex-direction: column;
  gap: 12px;
}

#triage-mesa .tm-confirmar {
  max-width: 520px;
}

#triage-mesa .tm-motivos {
  display: grid;
  grid-template-columns: 1fr 1fr;
  gap: 6px;
}

#triage-mesa .tm-motivo {
  text-align: left;
}

#triage-mesa .tm-padron {
  display: flex;
  gap: 8px;
  align-items: flex-start;
  padding: 8px 10px;
  border: 1px solid #166534;
  border-radius: 8px;
  background: #052e16;
  cursor: pointer;
}

#triage-mesa .tm-padron input {
  flex: none;
  width: 16px;
  height: 16px;
  margin-top: 2px;
}

/* --- volver de "Ver el portal" ---------------------------------------------- */

#triage-volver-mesa {
  position: fixed;
  left: 50%;
  bottom: 16px;
  z-index: 2147483647;
  transform: translateX(-50%);
  padding: 10px 22px;
  border: 0;
  border-radius: 999px;
  background: #1d4ed8;
  color: #fff;
  font: 700 15px/1.2 system-ui, sans-serif;
  box-shadow: 0 6px 20px rgb(0 0 0 / 40%);
  cursor: pointer;
}

/* --- el visor --------------------------------------------------------------- */

#triage-visor .tm-visor-cabecera {
  display: flex;
  gap: 14px;
  align-items: baseline;
  font-size: 16px;
}

#triage-visor .tm-visor-cuerpo {
  flex: 1 1 auto;
  min-height: 0;
  display: grid;
  grid-template-columns: minmax(0, 1fr) 300px;
  gap: 16px;
}

#triage-visor .tm-visor-centro {
  display: flex;
  flex-direction: column;
  gap: 8px;
  align-items: center;
  min-height: 0;
}

#triage-visor .tm-visor-lienzo {
  width: min(100%, calc((100cqh - 130px) * var(--tm-aspecto, 1.78)));
  cursor: crosshair;
  touch-action: none;
  user-select: none;
}

#triage-visor .tm-visor-marca {
  position: absolute;
  border: 2px dashed var(--tm-celeste);
  background: rgb(34 211 238 / 12%);
  pointer-events: none;
}

#triage-visor .tm-visor-lado {
  display: flex;
  flex-direction: column;
  gap: 10px;
}

#triage-visor .tm-visor-previa {
  width: 100%;
}
```

- [ ] **Step 4: La página del banco**

Crear `extension/banco/mesa.html`:

```html
<!doctype html>
<html lang="es">
<head>
  <meta charset="utf-8">
  <title>Banco de la mesa de revisión</title>
  <link rel="stylesheet" href="../mesa.css">
  <style>
    body { margin: 0; background: #e5e7eb; font: 14px system-ui, sans-serif; }
    .portal-falso { padding: 16px; }
    pre { background: #fff; padding: 8px; }
  </style>
</head>
<body>
  <div class="portal-falso">
    <p>Portal de mentira. La mesa se monta sola con el caso de <code>datos/caso.js</code>.</p>
    <button id="reabrir">Reabrir la mesa</button>
    <pre id="bitacora"></pre>
  </div>
  <script src="datos/caso.js"></script>
  <script src="../portal.js"></script>
  <script src="../mesa_modelo.js"></script>
  <script src="../mesa_vista.js"></script>
  <script src="../mesa.js"></script>
  <script src="banco.js"></script>
</body>
</html>
```

Crear `extension/banco/banco.js`:

```js
/**
 * Banco de pruebas de la mesa de revisión: la monta sobre un caso real archivado,
 * con un portal de mentira en memoria, sin tocar el portal de verdad.
 *
 * Los datos los arma `scripts/banco_mesa.py` en `datos/caso.js`. Se abre
 * `mesa.html` en el navegador —con doble clic alcanza— y la mesa aparece sola.
 *
 * Parámetros de la URL, para mirar cada estado sin clics:
 *   ?k=2&total=3              segunda acta de tres
 *   ?mensaje=texto            la franja roja de un aviso del portal
 *   ?cambio=foto1:17          un campo ya cambiado antes de abrir (varios con coma)
 *   ?capa=frame:20 | anular | oficial
 *   ?editando=1               el dominio en edición
 *   ?sinCamara=1              cámara sin líneas ni semáforo marcado
 *   ?visor=recorte|semaforo   solo el visor; con &simular=1 arrastra solo
 *   ?semaforo=x1,y1,x2,y2     dónde está el semáforo, para simular su marca
 */
const caso = window.CASO_DEL_BANCO
const parametros = new URLSearchParams(location.search)
const bitacora = (texto) => {
  document.getElementById("bitacora").textContent += `${texto}\n`
}

const formulario = { ...caso.veredicto.formulario }
for (const par of (parametros.get("cambio") || "").split(",").filter(Boolean)) {
  const [campo, valor] = par.split(":")
  formulario[campo] = campo === "dominio" ? valor : Number(valor)
}

const urlDelFrame = (frame) => {
  const f = caso.frames.find((x) => x.frame === frame)
  return f ? f.url : null
}
const PROPORCION_DEL_PREVIEW = 350 / 376
const recorteDe = (frame, caja) => ({
  url: urlDelFrame(frame),
  region: regionDeRecorte(caja, PROPORCION_DEL_PREVIEW, caso.natural)
})
const donde = caso.veredicto.recuadro_patente || {}
let recorte = donde.caja ? recorteDe(donde.frame, donde.caja) : null

/** El acta como la normaliza `actasDelCaso` en asistente.js. */
function actaDelBanco(v) {
  if (v.actas && v.actas.length) return v.actas[0]
  return {
    formulario: v.formulario, recuadro_patente: v.recuadro_patente || {},
    vehiculo: v.vehiculo || [], patente: v.patente, patente_score: v.patente_score,
    lecturas_patente: v.lecturas_patente || [], frame_cruce: v.frame_cruce,
    tir: v.tir, pasado_foto1: v.pasado_foto1
  }
}

const camara = parametros.get("sinCamara")
  ? { clave: caso.camara.clave, linea: null, salida: [], zoom_semaforo: null }
  : { ...caso.camara }

const MOTIVOS_DEL_BANCO = [
  ["VEHICULO_OFICIAL", "Vehículos Oficiales"], ["SIN_DOMINIO", "Sin dominio u obstruido"],
  ["MOTOS", "Motos"], ["SEMAFORO_VERDE", "Semáforo en verde"], ["FUERA_DE_FOCO", "Fuera de foco"],
  ["VEHICULOS_ADELANTADOS", "Vehículos adelantados"], ["SIN_MOVIMIENTO", "Sin Movimiento"],
  ["GIRO_PERMITIDO", "Giro Permitido"], ["REPETIDA", "Secuencia Repetida"],
  ["DOMINIO_EXTRANJERO", "Dominio Extranjero"], ["INVASION_SENDA", "Invasión de Senda Peatonal"],
  ["CONDICION_CLIMATICA", "Condición climática"], ["FUERA_DE_HORARIO", "Fuera de horario"],
  ["PODA_PENDIENTE", "Poda pendiente"]
].map(([clave, texto]) => ({ clave, texto }))

const acciones = {
  leerFormulario: () => ({ ...formulario }),
  framesDisponibles: () => caso.frames.map((f) => f.frame),
  urlDelFrame,
  leerRecorte: () => recorte,
  escribirFrame: async (campo, frame) => {
    formulario[campo] = frame
    bitacora(`escribí ${campo} = ${frame}`)
    return { ok: true, motivo: null }
  },
  escribirDominio: (texto) => {
    formulario.dominio = texto
    bitacora(`escribí dominio = ${texto}`)
    return { ok: true, motivo: null }
  },
  regionDeRecorte: (caja) => regionDeRecorte(caja, PROPORCION_DEL_PREVIEW, caso.natural),
  recortar: async (frame, caja) => {
    recorte = recorteDe(frame, caja)
    bitacora(`recorté f${frame} [${caja}]`)
    return { ok: true, motivo: null }
  },
  guardarSemaforo: async (caja) => {
    bitacora(`semáforo [${caja}]`)
    return { ok: true, motivo: null }
  },
  hayAvisoDelPortal: () => false,
  aprobar: (cambios) => { bitacora(`APROBAR ${JSON.stringify(cambios)}`); cerrarMesa() },
  anular: (clave, padron) => { bitacora(`ANULAR ${clave} ${JSON.stringify(padron)}`); cerrarMesa() },
  siguiente: () => { bitacora("SIGUIENTE"); cerrarMesa() }
}

function abrirLaMesa() {
  if (typeof abrirMesa !== "function") {
    bitacora("mesa.js todavía no está: solo se puede probar el visor (?visor=recorte)")
    return
  }
  const k = Number(parametros.get("k") || 1)
  abrirMesa({
    clave: `banco#${k}`,
    veredicto: caso.veredicto,
    acta: actaDelBanco(caso.veredicto),
    k,
    total: Number(parametros.get("total") || k),
    camara,
    natural: caso.natural,
    motivos: MOTIVOS_DEL_BANCO,
    mensaje: parametros.get("mensaje")
  }, acciones)
  const capa = parametros.get("capa") || ""
  if (capa.startsWith("frame:")) mesa.capa = { tipo: "frame", frame: Number(capa.slice(6)) }
  if (capa === "anular") mesa.capa = { tipo: "anular" }
  if (capa === "oficial") {
    mesa.capa = { tipo: "confirmar", clave: "VEHICULO_OFICIAL", texto: "Vehículos Oficiales",
                  padron: true, tipoOficial: "Policía" }
  }
  if (parametros.get("editando")) mesa.editandoDominio = true
  if (capa || parametros.get("editando")) pintarMesa()
}

async function probarVisor(modo) {
  const semaforo = modo === "semaforo"
  const vehiculo = actaDelBanco(caso.veredicto).vehiculo
  const promesa = abrirVisor({
    titulo: semaforo ? "Marcar el semáforo de esta cámara" : "Recortar la chapa de nuevo",
    instruccion: semaforo ? "Arrastrá un rectángulo que abarque las tres luces"
      : "Arrastrá un rectángulo sobre la chapa",
    textoGuardar: semaforo ? "✓ Guardar para esta cámara" : "✓ Usar este recorte",
    textoPrevia: semaforo ? "Así va a quedar el zoom:" : "Así va a quedar en el acta:",
    frame: semaforo ? formulario.foto1 : donde.frame ?? formulario.foto1,
    frames: semaforo ? null : caso.frames.map((f) => f.frame),
    url: urlDelFrame,
    natural: caso.natural,
    encuadre: semaforo ? null : (f) => {
      const c = cajaEn(vehiculo, f)
      return c ? regionDelVehiculo(c, caso.natural) : null
    },
    permitirCuadroEntero: !semaforo,
    acercarConClic: semaforo,
    vistaPrevia: (f, c) => semaforo
      ? { url: urlDelFrame(f), region: regionDelSemaforo(c, caso.natural) }
      : recorteDe(f, c)
  })
  promesa.then((r) => bitacora(`visor: ${JSON.stringify(r)}`))
  if (parametros.get("simular")) await simularMarca(semaforo)
}

/** Arrastra solo sobre el visor, para poder sacarle una foto sin mouse. */
async function simularMarca(semaforo) {
  const esperar = (ms) => new Promise((listo) => setTimeout(listo, ms))
  const aPantalla = (lienzo, x, y) => {
    const r = lienzo.dataset.region.split(",").map(Number)
    const rect = lienzo.getBoundingClientRect()
    return {
      clientX: rect.left + ((x - r[0]) / (r[2] - r[0])) * rect.width,
      clientY: rect.top + ((y - r[1]) / (r[3] - r[1])) * rect.height
    }
  }
  const arrastrar = async ([x1, y1, x2, y2]) => {
    const lienzo = document.querySelector("#triage-visor .tm-visor-lienzo")
    const disparar = (tipo, punto) => lienzo.dispatchEvent(
      new PointerEvent(tipo, { bubbles: true, pointerId: 1, isPrimary: true, ...punto }))
    disparar("pointerdown", aPantalla(lienzo, x1, y1))
    disparar("pointermove", aPantalla(lienzo, x2, y2))
    disparar("pointerup", aPantalla(lienzo, x2, y2))
    await esperar(50)
  }
  await esperar(300)
  if (semaforo) {
    const [x1, y1, x2, y2] = caso.camara.zoom_semaforo ||
      (parametros.get("semaforo") || "1560,18,1606,92").split(",").map(Number)
    const cx = (x1 + x2) / 2
    const cy = (y1 + y2) / 2
    await arrastrar([cx, cy, cx, cy])   // el clic que acerca
    await arrastrar([x1, y1, x2, y2])
  } else if (donde.caja) {
    await arrastrar(donde.caja)
  }
}

document.getElementById("reabrir").addEventListener("click", abrirLaMesa)
const visor = parametros.get("visor")
if (visor) probarVisor(visor)
else abrirLaMesa()
```

- [ ] **Step 5: Armar el banco con el caso de las maquetas y verificar el visor**

El caso de las maquetas se archivó antes de que el veredicto trajera `vehiculo` y `tir_por_frame`, así que se completan a mano. Estas cajas y TIR se midieron a ojo sobre sus frames el 24/09. Primero se crea `extension/banco/capturas/extra_mtj110.json`, que queda fuera de git:

```json
{
  "vehiculo": [
    {"frame": 17, "caja": [714, 850, 1230, 1260]},
    {"frame": 18, "caja": [894, 732, 1310, 1060]},
    {"frame": 22, "caja": [1486, 314, 1598, 408]}
  ],
  "tir_por_frame": [
    {"frame": 17, "tir": 3.4}, {"frame": 18, "tir": 3.6}, {"frame": 21, "tir": 5.0},
    {"frame": 22, "tir": 6.0}, {"frame": 23, "tir": 7.0}
  ]
}
```

```bash
mkdir -p extension/banco/capturas
$PY scripts/banco_mesa.py \
  "D:/automatizacionMultas2026/datos/casos/gvialblobcontainer_FOTOS_florencio_varela_3_186_18620260924143835_T002_18620260924143835_T002_00B.jpg" \
  --clave FOTOS/florencio_varela/3/186/B --camaras D:/automatizacionMultas2026/datos/camaras.json \
  --extra extension/banco/capturas/extra_mtj110.json
CHROME="/c/Program Files/Google/Chrome/Application/chrome.exe"
BANCO="file:///D:/automatizacionMultas2026-mesa/extension/banco/mesa.html"
for modo in recorte semaforo; do
  "$CHROME" --headless=new --disable-gpu --hide-scrollbars --allow-file-access-from-files \
    --window-size=1920,970 --virtual-time-budget=4000 \
    --screenshot="D:/automatizacionMultas2026-mesa/extension/banco/capturas/visor-$modo.png" \
    "$BANCO?visor=$modo&simular=1"
done
```

Esperado: `banco listo: 24 frames, 4 en tamaño completo`, y dos PNG. Se miran con la herramienta de lectura de imágenes:
- `visor-recorte.png` tiene que mostrar el Fiesta azul ampliado, el rectángulo celeste punteado sobre la chapa, a la derecha "Así va a quedar en el acta:" con la chapa MTJ 110 legible, y "✓ Usar este recorte" habilitado.
- `visor-semaforo.png` tiene que mostrar el semáforo acercado ×4, el rectángulo alrededor de las tres luces, el zoom cuadrado a la derecha y "alejar".

Si el recorte cae corrido de la chapa, está mal la cuenta de `aPantalla` o la de `puntoOriginal`. Se corrige antes de seguir.

- [ ] **Step 6: Commit**

```bash
git add extension/mesa_vista.js extension/mesa.css extension/banco/mesa.html extension/banco/banco.js scripts/banco_mesa.py .gitignore
git commit -m "feat: piezas de DOM de la mesa, el visor de rectangulos y un banco de pruebas con un caso real

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## Task 7: La pantalla de la mesa

**Files:**
- Create: `extension/mesa.js`

**Interfaces:**
- Consumes: `mesa_modelo.js` (Tarea 5) y `el`, `imagenRecortada`, `fotoConDibujo` y `abrirVisor` (Tarea 6).
- Produces, globales usados por `asistente.js` (Tarea 8) y por el banco:
  - `abrirMesa(datos, acciones)`, `cerrarMesa()`, `mesaAbierta()`, `ocultarMesa()`, `mostrarMesa()`, `pintarMesa()`, y la variable `mesa`.
  - `datos = {clave, veredicto, acta, k, total, camara: {clave, linea, salida, zoom_semaforo}, natural: {ancho, alto}, motivos: [{clave, texto}], mensaje}`.
  - `acciones = {leerFormulario, framesDisponibles, urlDelFrame, leerRecorte, escribirFrame, escribirDominio, regionDeRecorte, recortar, guardarSemaforo, hayAvisoDelPortal, aprobar(cambios), anular(clave, padron|null), siguiente()}`.

Como en la Tarea 6, se verifica en el banco.

- [ ] **Step 1: Escribir la pantalla**

Crear `extension/mesa.js`:

```js
/**
 * La mesa de revisión: una pantalla sobre el portal para aprobar el acta que el
 * bot dejó preparada, mirando una sola pantalla y corrigiendo con el mouse.
 *
 * Aparece cuando el asistente deja un acta lista y se va al aprobar, anular,
 * saltear o cambiar de caso. NO APRUEBA NADA SOLA: sus botones llaman a las
 * `acciones` que le pasa el asistente, y el de Aprobar termina en un clic sobre el
 * botón del portal, que se anota como decisión de una persona.
 *
 * LO QUE SE VE ES LO QUE EL PORTAL TIENE. Cada vez que se pinta, la mesa lee el
 * formulario del portal —no la propuesta del bot— y al corregir escribe ahí y
 * vuelve a leer. Si una escritura no prende, se ve.
 *
 * Todo con el mouse: el teclado solo para tipear el dominio.
 *
 * Ver docs/superpowers/specs/2026-09-24-mesa-de-revision-design.md.
 */

// La mesa abierta, o `null`. Un solo objeto, para que cerrarla sea una línea.
let mesa = null

// Lo que la persona rehízo y el portal no cuenta por sí solo: el recorte. Vive
// fuera de `mesa` para sobrevivir a cerrarla y reabrirla sobre la misma acta —con
// "Ver el portal", o cuando el portal no tomó una aprobación— y se olvida al
// pasar a otra acta. Sin esto el recorte rehecho no llegaba a las correcciones.
let memoriaDeLaMesa = { clave: null, recorteNuevo: null }

// Cada cuánto se mira si el portal abrió un aviso propio: la mesa lo taparía.
const MESA_MS_VIGILAR_AVISOS = 400

// Los botones rápidos de la nota cuando un dominio entra al padrón.
const TIPOS_DE_OFICIAL = ["Policía", "Bomberos", "Ambulancia", "Municipal", "Otro"]

/** Abre la mesa sobre `datos.acta`. Cierra la que hubiera. */
function abrirMesa(datos, acciones) {
  cerrarMesa()
  if (memoriaDeLaMesa.clave !== datos.clave) {
    memoriaDeLaMesa = { clave: datos.clave, recorteNuevo: null }
  }
  const raiz = el("div", { id: "triage-mesa", role: "dialog", "aria-label": "Mesa de revisión" })
  document.body.append(raiz)
  mesa = {
    raiz,
    datos,
    acciones,
    escribiendo: false,
    error: null,
    capa: null,
    editandoDominio: false,
    avisoVisto: false,
    vigia: setInterval(vigilarAvisosDelPortal, MESA_MS_VIGILAR_AVISOS)
  }
  pintarMesa()
}

/** Cierra la mesa y el botón de volver, si estaban. */
function cerrarMesa() {
  if (mesa) {
    clearInterval(mesa.vigia)
    mesa.raiz.remove()
  }
  mesa = null
  const volver = document.getElementById("triage-volver-mesa")
  if (volver) volver.remove()
}

function mesaAbierta() {
  return mesa !== null
}

/**
 * "Ver el portal": esconde la mesa sin olvidarla y deja un botón para volver. Es
 * la salida para todo lo que la mesa no hace: la persona trabaja en el portal
 * como siempre.
 */
function ocultarMesa() {
  if (!mesa) return
  mesa.raiz.hidden = true
  if (!document.getElementById("triage-volver-mesa")) {
    document.body.append(el("button", {
      id: "triage-volver-mesa", texto: "Volver a la revisión", alClick: mostrarMesa
    }))
  }
}

/** Vuelve de "Ver el portal". Relee el formulario: pudo haber cambiado a mano. */
function mostrarMesa() {
  const volver = document.getElementById("triage-volver-mesa")
  if (volver) volver.remove()
  if (!mesa) return
  mesa.raiz.hidden = false
  pintarMesa()
}

/**
 * Si el portal abre un aviso propio —un error al aprobar, la sesión vencida— la
 * mesa se corre para que se vea. UNA VEZ por aviso: si la persona vuelve con el
 * aviso todavía abierto, no se la vuelve a esconder en la cara.
 */
function vigilarAvisosDelPortal() {
  if (!mesa || mesa.escribiendo) return
  if (!mesa.acciones.hayAvisoDelPortal()) {
    mesa.avisoVisto = false
    return
  }
  if (mesa.avisoVisto || mesa.raiz.hidden) return
  mesa.avisoVisto = true
  ocultarMesa()
}

/** Vuelve a dibujar la mesa entera con lo que el portal tiene ahora. */
function pintarMesa() {
  if (!mesa) return
  const { datos, acciones } = mesa
  const portal = acciones.leerFormulario()
  const recorte = acciones.leerRecorte()
  const ctx = {
    datos,
    acciones,
    portal,
    recorte,
    tir: tirPorFrame(datos.veredicto.tir_por_frame),
    disponibles: acciones.framesDisponibles(),
    vehiculo: datos.acta.vehiculo || []
  }
  const cambios = cambiosDelActa(datos.acta, portal, memoriaDeLaMesa.recorteNuevo)
  const aprobable = puedeAprobar({ portal, hayRecorte: Boolean(recorte), escribiendo: mesa.escribiendo })
  const avisos = avisosParaMirar({ veredicto: datos.veredicto, acta: datos.acta, portal })
  mesa.raiz.replaceChildren(...[
    cabeceraDeLaMesa(ctx),
    datos.mensaje ? el("div", { clase: "tm-mensaje", texto: datos.mensaje }) : null,
    avisos.length
      ? el("div", { clase: "tm-para-mirar" }, el("b", { texto: "⚠ Para mirar: " }), avisos.join(" · "))
      : null,
    el("div", { clase: "tm-cuerpo" }, panelDelVehiculo(ctx), panelDeFotos(ctx), panelDelDominio(ctx)),
    tiraDeLaRafaga(ctx),
    barraDeAcciones(ctx, cambios, aprobable),
    capaDeLaMesa(ctx)
  ].filter(Boolean))
}

function cabeceraDeLaMesa({ datos }) {
  const { acta } = datos
  const conTir = acta.tir !== null && acta.tir !== undefined
  const conCruce = acta.frame_cruce !== null && acta.frame_cruce !== undefined
  return el("header", { clase: "tm-cabecera" },
    el("span", { clase: "tm-insignia", texto: "INFRACCIÓN" }),
    conTir
      ? el("span", {}, "cruzó con ", el("b", { clase: "tm-rojo", texto: formatoTir(acta.tir) }),
          " de rojo", conCruce ? ` · frame ${acta.frame_cruce}` : "")
      : null,
    el("span", { clase: "tm-tenue", texto: lugarDeLaCamara(datos.camara.clave) }),
    el("span", { clase: "tm-tenue", texto: `Acta ${datos.k} de ${datos.total}` }),
    el("span", { clase: "tm-espacio" }),
    el("button", { clase: "tm-boton", texto: "Ver el portal ↗", alClick: ocultarMesa }))
}

function tituloDePanel(numero, texto) {
  return el("h3", { clase: "tm-titulo" }, el("b", { texto: String(numero) }), texto)
}

/* --- 1 · Vehículo --------------------------------------------------------- */

function panelDelVehiculo({ datos, acciones, portal, vehiculo }) {
  const vista = mejorVistaDelVehiculo(vehiculo, datos.natural)
  const url = acciones.urlDelFrame(vista ? vista.frame : portal.foto1)
  let imagen
  if (!url) imagen = el("div", { clase: "tm-hueco", texto: "No encontré esa imagen en el portal" })
  else if (vista) imagen = imagenRecortada(url, regionDelVehiculo(vista.caja, datos.natural), datos.natural, "tm-vehiculo")
  else imagen = el("img", { clase: "tm-vehiculo-entero", src: url, alt: "" })
  return el("section", { clase: "tm-panel tm-panel-vehiculo" },
    tituloDePanel(1, "Vehículo"),
    imagen,
    el("div", { clase: "tm-chips" },
      ["¿oficial?", "¿remolcado?", "¿es el que cruzó?"].map((t) => el("span", { clase: "tm-chip", texto: t }))),
    el("p", { clase: "tm-tenue tm-chico", texto: "Si no corresponde multar: Anular, abajo a la izquierda." }))
}

/* --- 2 · Fotos del acta ----------------------------------------------------- */

function panelDeFotos(ctx) {
  const avisos = avisosDeFrames(ctx.portal, ctx.tir)
  return el("section", { clase: "tm-panel tm-panel-fotos" },
    tituloDePanel(2, "Fotos del acta · semáforo de cerca"),
    filaDeFoto(ctx, "foto1"),
    filaDeFoto(ctx, "foto2"),
    filaDelVideo(ctx),
    avisos.length ? el("p", { clase: "tm-alerta", texto: `⚠ ${avisos.join(" · ")}` }) : null)
}

function filaDeFoto(ctx, campo) {
  const { datos, acciones, portal, tir, vehiculo } = ctx
  const frame = portal[campo]
  const url = frame === null ? null : acciones.urlDelFrame(frame)
  return el("div", { clase: "tm-fila-foto" },
    el("div", { clase: "tm-columna" },
      el("div", { clase: "tm-rotulo" },
        flechaDeFrame(ctx, campo, -1),
        el("b", { texto: campo }),
        el("span", { clase: "tm-tenue", texto: frame === null ? "sin elegir" : `f${frame}` }),
        el("span", { clase: `tm-tir tm-tir-${colorDelFrame(tir, frame)}`, texto: `TIR ${formatoTir(tir[frame])}` }),
        flechaDeFrame(ctx, campo, 1),
        marcaDeCambio(campo, datos.acta.formulario[campo], frame)),
      url
        ? fotoConDibujo({
            url,
            natural: datos.natural,
            caja: cajaEn(vehiculo, frame),
            linea: datos.camara.linea,
            salida: datos.camara.salida,
            sinCaja: vehiculo.length ? "el detector no vio al vehículo en este frame" : null
          })
        : el("div", { clase: "tm-hueco", texto: "sin foto" })),
    lamparaDe(ctx, frame, "grande"))
}

function flechaDeFrame({ portal, disponibles }, campo, paso) {
  const destino = frameVecino(disponibles, portal[campo], paso)
  return el("button", {
    clase: "tm-flecha",
    texto: paso < 0 ? "◀" : "▶",
    title: destino === null ? "no hay más frames para ese lado" : `usar f${destino}`,
    disabled: destino === null || mesa.escribiendo,
    alClick: () => escribirFrameDeLaMesa(campo, destino)
  })
}

/** "cambiada · el bot había puesto f18 · ↺ volver a f18", o nada. */
function marcaDeCambio(campo, delBot, actual) {
  if (delBot === null || delBot === undefined || delBot === actual) return null
  return el("span", { clase: "tm-cambio" },
    el("span", { clase: "tm-etiqueta", texto: `cambiada · el bot había puesto f${delBot}` }),
    el("button", { clase: "tm-enlace", texto: `↺ volver a f${delBot}`,
                   alClick: () => escribirFrameDeLaMesa(campo, delBot) }))
}

function filaDelVideo(ctx) {
  const { datos, portal, tir } = ctx
  const extremo = (campo) => {
    const frame = portal[campo]
    return [
      flechaDeFrame(ctx, campo, -1),
      lamparaDe(ctx, frame, "chica"),
      el("b", { texto: frame === null ? "—" : `f${frame}` }),
      el("span", { clase: `tm-tir tm-tir-${colorDelFrame(tir, frame)}`, texto: formatoTir(tir[frame]) }),
      flechaDeFrame(ctx, campo, 1),
      marcaDeCambio(campo, datos.acta.formulario[campo], frame)
    ]
  }
  return el("div", { clase: "tm-fila-video" },
    el("span", { clase: "tm-tenue", texto: "video" }),
    extremo("fotoVideoDesde"),
    el("span", { clase: "tm-tenue", texto: "→" }),
    extremo("fotoVideoHasta"))
}

/**
 * El semáforo de cerca en ese frame. Es un recorte fijo que marcó una persona:
 * nadie lee la lámpara, la mira quien revisa. Sin marca, el hueco la pide.
 */
function lamparaDe({ datos, acciones }, frame, tamano) {
  const zoom = datos.camara.zoom_semaforo
  if (!zoom) {
    if (tamano !== "grande") return null
    return el("div", { clase: "tm-lampara tm-lampara-grande tm-lampara-hueco" },
      el("span", { texto: "Semáforo sin marcar en esta cámara" }),
      el("button", { clase: "tm-boton tm-azul", texto: "Marcar", alClick: marcarSemaforo }))
  }
  const url = frame === null || frame === undefined ? null : acciones.urlDelFrame(frame)
  return el("div", { clase: `tm-lampara tm-lampara-${tamano}` },
    url ? imagenRecortada(url, regionDelSemaforo(zoom, datos.natural), datos.natural) : el("div", { clase: "tm-hueco" }),
    tamano === "grande" ? el("button", { clase: "tm-enlace", texto: "remarcar", alClick: marcarSemaforo }) : null)
}

/* --- 3 · Dominio -------------------------------------------------------------- */

function panelDelDominio({ datos, acciones, portal, recorte }) {
  const { acta, natural } = datos
  const donde = acta.recuadro_patente || {}
  const urlChapa = donde.frame === null || donde.frame === undefined ? null : acciones.urlDelFrame(donde.frame)
  const zoom = urlChapa && donde.caja
    ? imagenRecortada(urlChapa, regionDeLaChapa(donde.caja, natural), natural, "tm-chapa")
    : el("div", { clase: "tm-hueco", texto: "El bot no dijo dónde está la chapa" })
  const delBot = acta.formulario.dominio
  const cambiado = normalizarDominio(portal.dominio) !== normalizarDominio(delBot)
  const confianza = Math.round((acta.patente_score || 0) * 100)
  return el("section", { clase: "tm-panel tm-panel-dominio" },
    tituloDePanel(3, "Dominio"),
    zoom,
    mesa.editandoDominio
      ? editorDeDominio(portal.dominio, acta)
      : el("div", { clase: "tm-dominio", texto: portal.dominio || "—" }),
    cambiado
      ? el("div", { clase: "tm-cambio" },
          el("span", { clase: "tm-etiqueta", texto: `corregido · el bot leyó ${delBot || "—"}` }),
          delBot ? el("button", { clase: "tm-enlace", texto: `↺ volver a ${delBot}`, alClick: () => guardarDominio(delBot) }) : null)
      : el("div", {},
          el("span", { clase: confianza >= 90 ? "tm-ok" : "tm-alerta", texto: `${confianza >= 90 ? "✓" : "⚠"} ${confianza}%` }),
          el("span", { clase: "tm-tenue", texto: " de confianza en la lectura" })),
    mesa.editandoDominio ? null : el("div", { clase: "tm-botones" },
      el("button", { clase: "tm-boton", texto: "✎ Corregir", disabled: mesa.escribiendo,
                     alClick: () => { mesa.editandoDominio = true; pintarMesa() } }),
      el("button", { clase: "tm-boton", texto: "✂ Recortar de nuevo", disabled: mesa.escribiendo,
                     alClick: recortarDeNuevo })),
    el("div", { clase: "tm-recorte-actual" },
      recorte
        ? imagenRecortada(recorte.url, recorte.region, natural, "tm-recorte-mini")
        : el("div", { clase: "tm-hueco tm-recorte-mini", texto: "sin recorte" }),
      el("span", { clase: "tm-tenue",
                   texto: memoriaDeLaMesa.recorteNuevo ? "el recorte que va al acta (lo rehiciste vos)" : "el recorte que va al acta" }),
      memoriaDeLaMesa.recorteNuevo && donde.caja
        ? el("button", { clase: "tm-enlace", texto: "↺ volver al del bot", disabled: mesa.escribiendo,
                         alClick: volverAlRecorteDelBot })
        : null))
}

function editorDeDominio(actual, acta) {
  const entrada = el("input", {
    clase: "tm-entrada", value: actual || "", maxlength: "10", spellcheck: "false", autocomplete: "off"
  })
  const guardar = () => guardarDominio(entrada.value)
  const cancelar = () => {
    mesa.editandoDominio = false
    pintarMesa()
  }
  // Las teclas no salen del campo: el portal no tiene por qué enterarse.
  entrada.addEventListener("keydown", (e) => {
    e.stopPropagation()
    if (e.key === "Enter") guardar()
    if (e.key === "Escape") cancelar()
  })
  setTimeout(() => {
    entrada.focus()
    entrada.select()
  }, 0)
  const alternativas = lecturasAlternativas(acta.lecturas_patente, actual)
  return el("div", { clase: "tm-editor" },
    entrada,
    el("div", { clase: "tm-botones" },
      el("button", { clase: "tm-boton tm-verde", texto: "✓ Guardar", alClick: guardar }),
      el("button", { clase: "tm-boton", texto: "✕ Cancelar", alClick: cancelar })),
    alternativas.length
      ? el("div", { clase: "tm-chips" },
          el("span", { clase: "tm-tenue", texto: "Otras lecturas del bot:" }),
          alternativas.map((t) => el("button", { clase: "tm-chip", texto: t, alClick: () => guardarDominio(t) })))
      : null)
}

/* --- 4 · La ráfaga ---------------------------------------------------------- */

function tiraDeLaRafaga({ datos, acciones, portal, tir, disponibles }) {
  const marcas = marcasDeLaTira(portal, datos.acta.frame_cruce)
  return el("nav", { clase: "tm-tira", "aria-label": "Ráfaga" },
    disponibles.map((frame) => {
      const url = acciones.urlDelFrame(frame)
      return el("button", {
        clase: `tm-cuadro tm-cuadro-${colorDelFrame(tir, frame)}`,
        title: `frame ${frame} · TIR ${formatoTir(tir[frame])} · clic para usarlo`,
        alClick: () => {
          mesa.capa = { tipo: "frame", frame }
          pintarMesa()
        }
      },
        url ? el("img", { src: url, alt: "", loading: "lazy", decoding: "async" }) : el("span", { clase: "tm-hueco" }),
        el("span", { clase: "tm-marcas" }, (marcas[frame] || []).map((m) => el("b", { texto: m }))),
        el("span", { texto: String(frame) }))
    }))
}

/* --- barra y ventanas ----------------------------------------------------- */

function barraDeAcciones({ datos }, cambios, aprobable) {
  const primera = datos.k === 1
  return el("footer", { clase: "tm-barra" },
    el("button", {
      clase: "tm-boton tm-anular",
      texto: "Anular ▾",
      disabled: !primera || mesa.escribiendo,
      title: primera ? "Anular el caso con un motivo del portal"
        : "El caso ya emitió actas: para no multar a este vehículo, Siguiente",
      alClick: () => {
        mesa.capa = { tipo: "anular" }
        pintarMesa()
      }
    }),
    el("button", { clase: "tm-boton", texto: "Siguiente · dejar para después", disabled: mesa.escribiendo,
                   alClick: () => mesa.acciones.siguiente() }),
    el("span", { clase: "tm-espacio" }),
    mesa.error ? el("span", { clase: "tm-error", texto: mesa.error }) : null,
    el("span", { clase: aprobable.ok ? "tm-tenue" : "tm-alerta",
                 texto: aprobable.ok ? textoDeCambios(cambios) : aprobable.motivo }),
    el("button", { clase: "tm-boton tm-aprobar", texto: textoDelBotonAprobar(datos.k, datos.total),
                   disabled: !aprobable.ok, alClick: alAprobarEnLaMesa }))
}

function capaDeLaMesa(ctx) {
  const capa = mesa.capa
  if (!capa) return null
  const cerrar = () => {
    mesa.capa = null
    pintarMesa()
  }
  let contenido = null
  if (capa.tipo === "frame") contenido = ventanaDeFrame(ctx, capa.frame, cerrar)
  if (capa.tipo === "anular") contenido = menuDeAnulacion(ctx, cerrar)
  if (capa.tipo === "confirmar") contenido = confirmacionDeAnulacion(ctx, capa, cerrar)
  return el("div", { clase: "tm-capa", alClick: (e) => { if (e.target === e.currentTarget) cerrar() } }, contenido)
}

function ventanaDeFrame({ datos, acciones, tir, vehiculo }, frame, cerrar) {
  const url = acciones.urlDelFrame(frame)
  const usar = (campo) => {
    mesa.capa = null
    escribirFrameDeLaMesa(campo, frame)
  }
  return el("div", { clase: "tm-ventana" },
    url ? fotoConDibujo({ url, natural: datos.natural, caja: cajaEn(vehiculo, frame),
                          linea: datos.camara.linea, salida: datos.camara.salida }) : null,
    el("div", { clase: "tm-ventana-lado" },
      el("div", {}, el("b", { texto: `Frame ${frame}` }), " · ",
        el("span", { clase: `tm-tir tm-tir-${colorDelFrame(tir, frame)}`, texto: `TIR ${formatoTir(tir[frame])}` })),
      el("span", { clase: "tm-tenue", texto: "Usar como:" }),
      CAMPOS_DE_FRAME.map((campo) => el("button", { clase: "tm-boton", texto: NOMBRE_DE_CAMPO[campo],
                                                    alClick: () => usar(campo) })),
      el("button", { clase: "tm-boton", texto: "Cerrar", alClick: cerrar })))
}

function menuDeAnulacion({ datos }, cerrar) {
  return el("div", { clase: "tm-ventana tm-menu" },
    el("b", { texto: "Anular con el motivo:" }),
    el("div", { clase: "tm-motivos" },
      datos.motivos.map(({ clave, texto }) => el("button", {
        clase: "tm-boton tm-motivo",
        texto,
        alClick: () => {
          mesa.capa = { tipo: "confirmar", clave, texto, padron: true, tipoOficial: TIPOS_DE_OFICIAL[0] }
          pintarMesa()
        }
      }))),
    el("button", { clase: "tm-boton", texto: "Cancelar", alClick: cerrar }))
}

/**
 * Anular cierra el expediente sin vuelta: por eso pide un segundo clic. Con
 * Vehículos Oficiales ofrece sumar el dominio al padrón, mostrando cuál entra.
 */
function confirmacionDeAnulacion({ datos, portal }, capa, cerrar) {
  const oficial = capa.clave === "VEHICULO_OFICIAL"
  const dominio = normalizarDominio(portal.dominio)
  const partes = [el("b", { texto: `Anular por ${capa.texto}` })]
  if (oficial && dominio) {
    partes.push(
      el("label", { clase: "tm-padron" },
        el("input", { type: "checkbox", checked: capa.padron,
                      alChange: (e) => { capa.padron = e.target.checked } }),
        el("span", {}, "Sumar ", el("b", { texto: dominio }),
          " al padrón de oficiales. La próxima vez el bot lo anula solo.")),
      el("span", { clase: "tm-tenue", texto: "¿Qué vehículo es?" }),
      el("div", { clase: "tm-chips" },
        TIPOS_DE_OFICIAL.map((t) => el("button", {
          clase: `tm-chip${capa.tipoOficial === t ? " tm-elegido" : ""}`,
          texto: t,
          alClick: () => {
            capa.tipoOficial = t
            pintarMesa()
          }
        }))))
  }
  partes.push(el("div", { clase: "tm-botones" },
    el("button", {
      clase: "tm-boton tm-anular-fuerte",
      texto: "Anular",
      alClick: () => {
        const padron = oficial && dominio && capa.padron
          ? { dominio, nota: notaDelPadron(capa.tipoOficial, datos.camara.clave, new Date().toISOString().slice(0, 10)) }
          : null
        mesa.acciones.anular(capa.clave, padron)
      }
    }),
    el("button", { clase: "tm-boton", texto: "Cancelar", alClick: cerrar })))
  return el("div", { clase: "tm-ventana tm-confirmar" }, partes)
}

/* --- lo que hacen los botones --------------------------------------------- */

/** Escribe un frame en el portal y vuelve a pintar con lo que quedó. */
async function escribirFrameDeLaMesa(campo, frame) {
  if (!mesa || mesa.escribiendo || frame === null || frame === undefined) return
  mesa.escribiendo = true
  mesa.error = null
  pintarMesa()
  try {
    const r = await mesa.acciones.escribirFrame(campo, frame)
    if (mesa && !r.ok) mesa.error = r.motivo
  } catch (e) {
    if (mesa) mesa.error = `No pude escribir ${campo}: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

async function guardarDominio(texto) {
  if (!mesa || mesa.escribiendo) return
  const limpio = normalizarDominio(texto)
  if (!limpio) {
    mesa.error = "El dominio no puede quedar vacío"
    pintarMesa()
    return
  }
  mesa.escribiendo = true
  pintarMesa()
  try {
    const r = await mesa.acciones.escribirDominio(limpio)
    if (!mesa) return
    mesa.error = r.ok ? null : r.motivo
    if (r.ok) mesa.editandoDominio = false
  } catch (e) {
    if (mesa) mesa.error = `No pude escribir el dominio: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

/** Abre el visor sobre el vehículo, y lo marcado se reproduce en el portal. */
async function recortarDeNuevo() {
  if (!mesa || mesa.escribiendo) return
  const { datos, acciones } = mesa
  const { natural } = datos
  const vehiculo = datos.acta.vehiculo || []
  const donde = datos.acta.recuadro_patente || {}
  const elegido = await abrirVisor({
    titulo: "Recortar la chapa de nuevo",
    instruccion: "Arrastrá un rectángulo sobre la chapa",
    textoGuardar: "✓ Usar este recorte",
    textoPrevia: "Así va a quedar en el acta:",
    frame: donde.frame ?? acciones.leerFormulario().foto1,
    frames: acciones.framesDisponibles(),
    url: (f) => acciones.urlDelFrame(f),
    natural,
    encuadre: (f) => {
      const caja = cajaEn(vehiculo, f)
      return caja ? regionDelVehiculo(caja, natural) : null
    },
    permitirCuadroEntero: true,
    vistaPrevia: (f, caja) => ({ url: acciones.urlDelFrame(f), region: acciones.regionDeRecorte(caja) })
  })
  if (!elegido || !mesa) return
  mesa.escribiendo = true
  pintarMesa()
  try {
    const r = await acciones.recortar(elegido.frame, elegido.caja)
    if (!mesa) return
    if (r.ok) {
      memoriaDeLaMesa.recorteNuevo = { frame: elegido.frame, caja: elegido.caja }
      mesa.error = null
    } else {
      mesa.error = `No pude recortar: ${r.motivo}`
    }
  } catch (e) {
    if (mesa) mesa.error = `No pude recortar: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

/** Deshace un recorte rehecho: vuelve a marcar en el portal la chapa del bot. */
async function volverAlRecorteDelBot() {
  if (!mesa || mesa.escribiendo) return
  const donde = mesa.datos.acta.recuadro_patente || {}
  if (donde.frame === null || donde.frame === undefined || !donde.caja) return
  mesa.escribiendo = true
  pintarMesa()
  try {
    const r = await mesa.acciones.recortar(donde.frame, donde.caja)
    if (!mesa) return
    if (r.ok) {
      memoriaDeLaMesa.recorteNuevo = null
      mesa.error = null
    } else {
      mesa.error = `No pude volver al recorte del bot: ${r.motivo}`
    }
  } catch (e) {
    if (mesa) mesa.error = `No pude volver al recorte del bot: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

/** Marca —o remarca— dónde está el semáforo de esta cámara. Una vez por cámara. */
async function marcarSemaforo() {
  if (!mesa || mesa.escribiendo) return
  const { datos, acciones } = mesa
  const elegido = await abrirVisor({
    titulo: "Marcar el semáforo de esta cámara",
    instruccion: "Arrastrá un rectángulo que abarque las tres luces",
    textoGuardar: "✓ Guardar para esta cámara",
    textoPrevia: "Así va a quedar el zoom:",
    frame: acciones.leerFormulario().foto1 ?? acciones.framesDisponibles()[0],
    frames: null,
    url: (f) => acciones.urlDelFrame(f),
    natural: datos.natural,
    encuadre: null,
    acercarConClic: true,
    vistaPrevia: (f, caja) => ({ url: acciones.urlDelFrame(f), region: regionDelSemaforo(caja, datos.natural) })
  })
  if (!elegido || !mesa) return
  mesa.escribiendo = true
  pintarMesa()
  try {
    const r = await acciones.guardarSemaforo(elegido.caja)
    if (!mesa) return
    if (r.ok) {
      datos.camara.zoom_semaforo = elegido.caja
      mesa.error = null
    } else {
      mesa.error = `No pude guardar el semáforo: ${r.motivo}`
    }
  } catch (e) {
    if (mesa) mesa.error = `No pude guardar el semáforo: ${e.message}`
  } finally {
    if (mesa) {
      mesa.escribiendo = false
      pintarMesa()
    }
  }
}

/**
 * Aprueba lo que está a la vista. Se vuelve a comprobar que se pueda —el botón
 * pudo quedar de una pintada vieja— y la decisión la ejecuta el asistente.
 */
function alAprobarEnLaMesa() {
  if (!mesa || mesa.escribiendo) return
  const portal = mesa.acciones.leerFormulario()
  const aprobable = puedeAprobar({ portal, hayRecorte: Boolean(mesa.acciones.leerRecorte()), escribiendo: false })
  if (!aprobable.ok) {
    mesa.error = aprobable.motivo
    pintarMesa()
    return
  }
  mesa.acciones.aprobar(cambiosDelActa(mesa.datos.acta, portal, memoriaDeLaMesa.recorteNuevo))
}
```

- [ ] **Step 2: Verificar en el banco, estado por estado**

Los datos del banco ya los armó la Tarea 6. Se sacan capturas a 1920x970, que es un monitor Full HD con la barra del navegador, y una a 1366x650:

```bash
CHROME="/c/Program Files/Google/Chrome/Application/chrome.exe"
BANCO="file:///D:/automatizacionMultas2026-mesa/extension/banco/mesa.html"
CAP="D:/automatizacionMultas2026-mesa/extension/banco/capturas"
foto() { "$CHROME" --headless=new --disable-gpu --hide-scrollbars --allow-file-access-from-files \
  --window-size=$2 --virtual-time-budget=4000 --screenshot="$CAP/$1.png" "$BANCO$3"; }
foto mesa 1920,970 ""
foto mesa-chica 1366,650 ""
foto cambiada 1920,970 "?cambio=foto1:17,dominio:MTJ118"
foto frame 1920,970 "?capa=frame:20"
foto anular 1920,970 "?capa=anular"
foto oficial 1920,970 "?capa=oficial"
foto editando 1920,970 "?editando=1"
foto segunda 1920,970 "?k=2&total=3&mensaje=El%20portal%20contest%C3%B3%20algo%20raro"
foto sin-camara 1920,970 "?sinCamara=1"
```

Qué tiene que mostrar cada captura. Se miran todas con la herramienta de lectura de imágenes:
- `mesa`: la opción A tal como la aprobó el dueño. Vehículo a la izquierda, foto1 y foto2 en el centro con el recuadro celeste (en foto2 sobre el auto del fondo, no sobre la moto), las líneas, el semáforo de cerca al lado de cada foto, el dominio `MTJ110` a la derecha con la chapa ampliada, la tira con F1, F2, ▶, ■ y cruce, y la barra con "Sin cambios…" y "✓ Aprobar" habilitado. Nada se sale de la pantalla ni hace falta desplazarse.
- `mesa-chica`: lo mismo, más chico, sin que nada se superponga.
- `cambiada`: foto1 en f17 con "cambiada · el bot había puesto f18 · ↺ volver a f18", el dominio con "corregido · el bot leyó MTJ110", y la barra con "Cambiaste: foto1 (f18 → f17) · dominio".
- `frame`: la ventana con el frame 20 grande y los cuatro botones "usar como".
- `anular`: el menú con los 14 motivos.
- `oficial`: la confirmación con la casilla del padrón marcada, "Sumar MTJ118…" o el dominio que corresponda, y "Policía" elegido.
- `editando`: el campo del dominio con el texto seleccionado, Guardar y Cancelar.
- `segunda`: "Acta 2 de 3", la franja roja con el mensaje, "Anular ▾" deshabilitado y el botón "✓ Aprobar y seguir con el acta 3 de 3".
- `sin-camara`: los huecos "Semáforo sin marcar en esta cámara · Marcar", sin líneas en las fotos.

Si algo no se ve como se describe, se corrige `mesa.js` o `mesa.css` y se vuelve a sacar esa captura antes de seguir.

- [ ] **Step 3: Probar a mano los arrastres y los clics** (lo hace el dueño, en el banco)

Se abre `extension/banco/mesa.html` con doble clic y se prueba: ◀ ▶, un clic en un cuadro de la tira, ✎ Corregir → tipear → Enter, ✂ Recortar de nuevo → arrastrar → Usar, Marcar → clic → arrastrar → Guardar, y Aprobar. La bitácora de abajo lista lo que la mesa le pidió al "portal". Este paso se anota como pendiente para el dueño: el agente no puede mover el mouse.

- [ ] **Step 4: Commit**

```bash
git add extension/mesa.js
git commit -m "feat: la mesa de revision, en el orden de la revision y todo con el mouse

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## Task 8: El asistente abre la mesa y ejecuta lo que decide la persona

**Files:**
- Modify: `extension/asistente.js`:
  - estado nuevo del módulo, `alAparecer`, el botón de calibrar en `pintar`, `actasDelCaso`, `prepararParaAprobar`, `cargarLaSiguiente`;
  - la cola de `aprobarSolo` pasa a `cerrarTrasAprobar`;
  - `MOTIVOS_DE_ANULACION` pasa a 14;
  - funciones nuevas de la mesa, el escuchador de clics y `module.exports`.
- Modify: `extension/manifest.json`
- Test: `extension/asistente.test.js`

**Interfaces:**
- Consumes:
  - `abrirMesa` y `cerrarMesa` (Tarea 7);
  - `leerFormulario`, `framesDisponibles`, `escribirFrame`, `escribirDominio`, `leerRecorte`, `hayAvisoDelPortal`, `proporcionDelPreview`, `regionDeRecorte`, `recortarPatente` y `miniaturaDelFrame` (`portal.js`);
  - `miniaturas`, `idEvento`, `elementosMiniatura` y `SERVICIO` (`contenido.js`);
  - `POST /camara/semaforo`, `/correccion` y `/oficiales` (Tareas 2 y 3).
- Produces:
  - `MESA_ENCENDIDA`, `motivosDelMenu()`, `destinoTrasAprobar({aviso, quedanActas})`, `esAvisoDeExito(aviso)`, `planDeAprobacion(estado)` y `mesaCorrespondeAlCaso(estado, idActual)`;
  - `aprobarDesdeLaMesa(cambios, {estadoActual, esperarAviso, cerrar})`, `anularDesdeLaMesa(clave, padron, {estadoActual})` y `siguienteDesdeLaMesa()`.

- [ ] **Step 1: Pruebas que fallan**

Sumar al `require` de `extension/asistente.test.js`: `motivosDelMenu`, `motivoConocido` (si no estaba), `destinoTrasAprobar`, `esAvisoDeExito`, `planDeAprobacion`, `mesaCorrespondeAlCaso`, `aprobarDesdeLaMesa` y `siguienteDesdeLaMesa`. Al FINAL del archivo, después de la definición de `MOTIVOS` y de `actaLlena`:

```js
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
```

- [ ] **Step 2: Verificar que fallan**

Run: `node --test extension/asistente.test.js`
Esperado: FAIL con `motivosDelMenu is not a function` y parecidos.

- [ ] **Step 3: Implementar en `extension/asistente.js`**

**3a.** Estado del módulo. Después de `let generacion = 0`:

```js
/**
 * Si la mesa de revisión se abre cuando el acta queda lista. Apagada, todo
 * funciona como antes de la mesa: el acta queda preparada en el portal, el panel
 * dice "Acta lista" y el aviso suena. Se cambia acá y se recarga la extensión,
 * igual que `APRUEBA_SOLO`.
 */
const MESA_ENCENDIDA = true

/** Lo que dijo `/camara` del caso en pantalla: su clave, su línea, su semáforo. */
let camaraDelCaso = null

/**
 * Si hay una aprobación de la mesa en curso. Es la guarda contra el doble clic:
 * dos clics son dos actas. También le dice al escuchador que no cargue él la
 * acta siguiente, porque de eso se ocupa `aprobarDesdeLaMesa` después de cerrar
 * el aviso del portal.
 */
let aprobandoDesdeLaMesa = false
```

**3b.** En `alAparecer`, se limpia la mesa y se guarda la respuesta de `/camara`. Así queda la función:

```js
function alAparecer() {
  const mio = ++generacion
  // Nada del caso anterior sobrevive. El veredicto viejo en pantalla sería el de
  // otra ráfaga, un desenlace pendiente se anotaría contra la fila equivocada, y
  // el panel tiene que volver a estar plegado — el operador no miró estas fotos.
  estado = null
  desenlacePendiente = null
  esperandoFilaId = true
  completando = false
  esperandoCalibracion = false
  camaraDelCaso = null
  // La mesa es del caso anterior: mostrarla sobre estas fotos sería mostrar un
  // acta sobre otra ráfaga.
  if (typeof cerrarMesa === "function") cerrarMesa()
  const caja = document.getElementById("triage-asistente")
  if (caja) caja.classList.remove("triage-abierto")
  pintar()

  chequeoCamara = (async () => {
    const urls = miniaturas().map((m) => m.url)
    if (!urls.length) return
    const respuesta = await consultarCamara(urls[0])
    if (mio !== generacion) return
    camaraDelCaso = respuesta
    const decision = arranque(respuesta)
    if (decision.accion !== "calibrar") return
    esperandoCalibracion = true
    // El panel se abre solo: acá no hay veredicto que pueda anclar el criterio,
    // hay una tarea que el operador tiene que hacer para que el análisis exista.
    estado = { sinCalibrar: true, clave: decision.clave, url: urls[0] }
    abrirPanel()
  })()
  return chequeoCamara
}
```

En `pintar()`, dentro del escuchador de `calibrarAhora`, después de `if (!guardada) {...}` y antes de `caja.classList.remove(...)`:

```js
      // La cámara recién calibrada ya tiene línea: la mesa la dibuja.
      camaraDelCaso = await consultarCamara(estado.url)
```

**3c.** `actasDelCaso`. El acta única lleva también lo que la mesa necesita:

```js
function actasDelCaso(veredicto) {
  if (!veredicto) return []
  if (veredicto.actas && veredicto.actas.length) return veredicto.actas
  return [
    {
      formulario: veredicto.formulario || {},
      recuadro_patente: veredicto.recuadro_patente || {},
      // Lo que la mesa de revisión muestra de cada acta. Con varias, cada una ya
      // lo trae desde el servicio.
      vehiculo: veredicto.vehiculo || [],
      patente: veredicto.patente,
      patente_score: veredicto.patente_score,
      lecturas_patente: veredicto.lecturas_patente || [],
      frame_cruce: veredicto.frame_cruce,
      tir: veredicto.tir,
      pasado_foto1: veredicto.pasado_foto1
    }
  ]
}
```

**3d.** `prepararParaAprobar` guarda la fila y el caso, y abre la mesa:

```js
function prepararParaAprobar() {
  const actas = actasDelCaso(estado && estado.veredicto)
  estado = {
    ...estado,
    actasCargadas: 1,
    // Se guardan AHORA, antes de cualquier clic. El escuchador borra `fila_id` al
    // anotar el primero, y la mesa tiene que poder anotar las correcciones de la
    // segunda acta; y el caso, para no abrirse nunca sobre otra ráfaga.
    filaDeLaMesa: estado && estado.fila_id,
    eventoDeLaMesa: idEvento(miniaturas().map((m) => m.url))
  }
  sumarAlResultado(
    actas.length > 1
      ? `Acta 1 de ${actas.length} lista. Revisala y apretá "Aprobar y Generar ` +
          `otra": cargo la siguiente.`
      : "Acta lista. Revisala y apretá Aprobar."
  )
  pintar()
  abrirMesaDelActa()
}
```

**3e.** `cargarLaSiguiente`: al final, después del `pintar()`:

```js
  abrirMesaDelActa(r.ok ? null :
    "No pude cargar esta acta sola: completala a mano en el portal o apretá Siguiente.")
```

**3f.** La cola compartida. Se reemplaza el bloque final de `aprobarSolo`, desde el comentario `// ACEPTAR Y, SI NO PASÓ NADA, SIGUIENTE.` hasta el `return true` inclusive, por:

```js
  await cerrarTrasAprobar({ idDelCaso, repetida: repetidaPorElPortal, porPersona: false })
  return true
}

/**
 * El final de toda aprobación: si el portal contestó "repetida", anular por
 * Secuencia Repetida; y comprobar que el caso haya avanzado.
 *
 * El aviso que sale al aprobar no siempre es el de "se generó correctamente": el
 * portal tiene su propia detección de duplicados y contesta "infracción
 * repetida", y ahí el caso NO avanza. `Siguiente` solo lo devolvería a la cola, y
 * mañana volvería a chocar contra el mismo duplicado; anularlo por "Secuencia
 * Repetida" lo cierra, que es lo que haría una persona leyendo ese aviso.
 *
 * Lo comparten el bot (`aprobarSolo`) y la persona (`aprobarDesdeLaMesa`), para
 * que los dos caminos no se separen. Difieren en UNA cosa, a propósito: si el
 * portal no avanzó, el bot aprieta Siguiente —el caso vuelve a la cola y la cola
 * sigue andando— y la persona NO: una aprobación suya que no prosperó tiene que
 * verla, y la mesa vuelve a abrirse con lo que dijo el portal.
 */
async function cerrarTrasAprobar({ idDelCaso, repetida, porPersona }) {
  if (repetida) {
    sumarAlResultado("El portal dice que la secuencia ya está cargada. La anulo por repetida.")
    pintar()
    if (!(await anularPorRepetida())) {
      sumarAlResultado(porPersona ? "No pude anularla." : "No pude anularla. Le doy Siguiente.")
      pintar()
    }
  }
  // La comprobación corre TAMBIÉN después de anular, a propósito: que el botón
  // Aceptar se haya apretado no prueba que el portal haya avanzado.
  if (await elCasoAvanzo(idDelCaso)) return { avanzo: true }
  if (porPersona) return { avanzo: false }
  sumarAlResultado("El portal no pasó al caso siguiente. Le doy Siguiente.")
  pintar()
  await apretarSiguiente(false)
  return { avanzo: false }
}
```

**3g.** Los 14 motivos. Se reemplazan `MOTIVOS_DE_ANULACION` y su comentario de encabezado, que se conserva, y se agrega el menú:

```js
const MOTIVOS_DE_ANULACION = {
  SIN_MOVIMIENTO: { codigo: "100", raiz: /sin\s*movimiento/i, texto: "Sin Movimiento" },
  GIRO_PERMITIDO: { codigo: "101", raiz: /giro/i, texto: "Giro Permitido" },
  SEMAFORO_VERDE: { codigo: "102", raiz: /verde/i, texto: "Semáforo en verde" },
  REPETIDA: { codigo: "103", raiz: /repetid/i, texto: "Secuencia Repetida" },
  SIN_DOMINIO: { codigo: "233", raiz: /sin\s*dominio|obstru/i, texto: "Sin dominio u obstruido" },
  INVASION_SENDA: { codigo: "234", raiz: /senda/i, texto: "Invasión de Senda Peatonal" },
  DOMINIO_EXTRANJERO: { codigo: "235", raiz: /extranjer/i, texto: "Dominio Extranjero" },
  // `oficial` y no `veh[ií]culo`: el combo tiene tambien un `242 Vehículos
  // adelantados`, y la raiz es lo que confirma que el codigo dice lo que
  // esperamos antes de mandarlo. Un motivo equivocado queda escrito en el
  // expediente.
  VEHICULO_OFICIAL: { codigo: "236", raiz: /oficial/i, texto: "Vehículos Oficiales" },
  MOTOS: { codigo: "237", raiz: /moto/i, texto: "Motos" },
  FUERA_DE_HORARIO: { codigo: "238", raiz: /horario/i, texto: "Fuera de horario" },
  CONDICION_CLIMATICA: { codigo: "239", raiz: /clim/i, texto: "Condición climática" },
  FUERA_DE_FOCO: { codigo: "240", raiz: /foco/i, texto: "Fuera de foco" },
  PODA_PENDIENTE: { codigo: "241", raiz: /poda/i, texto: "Poda pendiente" },
  VEHICULOS_ADELANTADOS: { codigo: "242", raiz: /adelantad/i, texto: "Vehículos adelantados" }
}

/**
 * El orden del menú Anular de la mesa: primero los que una persona usa al
 * revisar un acta preparada —el oficial, la chapa tapada, la moto—, después el
 * resto en el orden del portal.
 */
const MENU_DE_ANULACION = [
  "VEHICULO_OFICIAL", "SIN_DOMINIO", "MOTOS", "SEMAFORO_VERDE", "FUERA_DE_FOCO",
  "VEHICULOS_ADELANTADOS", "SIN_MOVIMIENTO", "GIRO_PERMITIDO", "REPETIDA",
  "DOMINIO_EXTRANJERO", "INVASION_SENDA", "CONDICION_CLIMATICA", "FUERA_DE_HORARIO",
  "PODA_PENDIENTE"
]

function motivosDelMenu() {
  return MENU_DE_ANULACION.map((clave) => ({ clave, texto: MOTIVOS_DE_ANULACION[clave].texto }))
}
```

**3h.** Las funciones de la mesa, antes del bloque `// Para poder testear las funciones puras…`:

```js
/* ---------------------------------------------------------------------------
 * La mesa de revisión: la abre el asistente cuando el acta queda preparada, y
 * ejecuta lo que la persona decide en ella. Ver extension/mesa.js.
 * ------------------------------------------------------------------------- */

/** Si la mesa corresponde a la ráfaga que está en pantalla ahora. */
function mesaCorrespondeAlCaso(estadoActual, idActual) {
  return Boolean(estadoActual && estadoActual.eventoDeLaMesa &&
    estadoActual.eventoDeLaMesa === idActual)
}

/** El tamaño original de los frames: de la primera miniatura que ya cargó. */
function naturalDeLaRafaga() {
  const img = elementosMiniatura().find((i) => i.naturalWidth > 0)
  return img ? { ancho: img.naturalWidth, alto: img.naturalHeight } : { ancho: 2560, alto: 1440 }
}

/**
 * Abre la mesa sobre la acta que toca, con un mensaje arriba si lo hay.
 *
 * NUNCA sobre otro caso: si el portal ya pasó a otra ráfaga, no se abre. Y si
 * revienta, el acta sigue preparada en el portal como antes de la mesa: el panel
 * lo dice y nada se aprueba por eso.
 */
function abrirMesaDelActa(mensaje = null) {
  if (!MESA_ENCENDIDA || typeof abrirMesa !== "function") return
  const idActual = idEvento(miniaturas().map((m) => m.url))
  if (!mesaCorrespondeAlCaso(estado, idActual)) return
  const actas = actasDelCaso(estado.veredicto)
  const k = estado.actasCargadas || 1
  if (!actas[k - 1]) return
  try {
    abrirMesa({
      clave: `${idActual}#${k}`,
      veredicto: estado.veredicto,
      acta: actas[k - 1],
      k,
      total: actas.length,
      camara: camaraDelCaso || {},
      natural: naturalDeLaRafaga(),
      motivos: motivosDelMenu(),
      mensaje
    }, accionesDeLaMesa())
  } catch (e) {
    console.warn("triage: no pude abrir la mesa de revisión", e)
    sumarAlResultado(`(No pude abrir la mesa de revisión: ${e.message}. Revisá en el portal.)`)
    pintar()
  }
}

/** Lo que la mesa puede hacer, atado al portal real y al servicio. */
function accionesDeLaMesa() {
  return {
    leerFormulario,
    framesDisponibles,
    urlDelFrame: (frame) => {
      const img = miniaturaDelFrame(frame)
      return img ? img.src : null
    },
    leerRecorte,
    escribirFrame: (campo, frame) => escribirFrame(campo, frame),
    escribirDominio: (texto) => escribirDominio(texto),
    regionDeRecorte: (caja) => regionDeRecorte(caja, proporcionDelPreview(), naturalDeLaRafaga()),
    recortar: (frame, caja) => recortarPatente(frame, caja),
    guardarSemaforo: guardarZoomSemaforo,
    hayAvisoDelPortal,
    aprobar: (cambios) => aprobarDesdeLaMesa(cambios),
    anular: (clave, padron) => anularDesdeLaMesa(clave, padron),
    siguiente: siguienteDesdeLaMesa
  }
}

/** Guarda en el servicio dónde está el semáforo de esta cámara. */
async function guardarZoomSemaforo(caja) {
  const urls = miniaturas().map((m) => m.url)
  if (!urls.length) return { ok: false, motivo: "no encontré las fotos del caso" }
  try {
    const r = await fetch(`${SERVICIO}/camara/semaforo`, {
      method: "POST",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ url: urls[0], x1: caja[0], y1: caja[1], x2: caja[2], y2: caja[3] })
    })
    if (!r.ok) return { ok: false, motivo: `el servicio respondió ${r.status}` }
    if (camaraDelCaso) camaraDelCaso.zoom_semaforo = caja
    return { ok: true, motivo: null }
  } catch (e) {
    return { ok: false, motivo: `no pude hablar con el servicio (${e.message})` }
  }
}

/** Lo que la persona cambió, contra su caso. Con `keepalive`: el portal navega. */
function enviarCorrecciones(fila_id, acta, cambios) {
  fetch(`${SERVICIO}/correccion`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ fila_id, acta, cambios }),
    keepalive: true
  }).catch((e) => console.warn("triage: no pude anotar las correcciones", e))
}

/** Un dominio al padrón de oficiales, decidido por una persona mirando la foto. */
function enviarAlPadron(dominio, nota) {
  fetch(`${SERVICIO}/oficiales`, {
    method: "POST",
    headers: { "content-type": "application/json" },
    body: JSON.stringify({ dominio, nota }),
    keepalive: true
  }).catch((e) => console.warn("triage: no pude sumar el dominio al padrón", e))
}

/** Si el aviso del portal es el de acta generada. */
function esAvisoDeExito(aviso) {
  return /correctamente/i.test(aviso || "")
}

/**
 * Qué hacer después de que una persona aprobó desde la mesa, según lo que
 * contestó el portal.
 *
 * - Última acta: "repetida" anula como lo haría el bot; si no, se comprueba que
 *   el caso haya avanzado (`COMPROBAR`), que es lo único que prueba que prosperó.
 * - Con actas por delante el caso no avanza —sigue la misma ráfaga—, así que se
 *   mira el aviso: éxito o nada, la acta siguiente; cualquier otra cosa, incluida
 *   "repetida", se le MUESTRA a la persona, que decide.
 */
function destinoTrasAprobar({ aviso, quedanActas }) {
  const texto = aviso || ""
  if (quedanActas) {
    if (esSecuenciaRepetida(texto)) return "MOSTRAR"
    if (texto && !esAvisoDeExito(texto)) return "MOSTRAR"
    return "SIGUIENTE_ACTA"
  }
  return esSecuenciaRepetida(texto) ? "ANULAR_REPETIDA" : "COMPROBAR"
}

/** Qué botón apretar, contra qué fila anotar, y qué acta sigue. Puro. */
function planDeAprobacion(estadoActual) {
  const actas = actasDelCaso(estadoActual && estadoActual.veredicto)
  const k = (estadoActual && estadoActual.actasCargadas) || 1
  if (!actas[k - 1]) return null
  const quedanActas = k < actas.length
  return {
    idBoton: quedanActas ? ID_APROBAR_Y_GENERAR_OTRA : ID_APROBAR,
    quedanActas,
    acta: k - 1,
    siguiente: quedanActas ? actas[k] : null,
    fila: (estadoActual && estadoActual.filaDeLaMesa) || null
  }
}

/**
 * Aprueba el acta que está en la mesa: LA DECISIÓN DE UNA PERSONA.
 *
 * Aprieta el botón del portal con un clic directo —no por `apretarSolo`—, así que
 * el escuchador lo anota como `APROBADO` a secas. Después cierra el aviso del
 * portal, que antes cerraba la persona a mano, y sigue según `destinoTrasAprobar`.
 *
 * Una sola a la vez: `aprobandoDesdeLaMesa` es lo que impide que un doble clic
 * emita dos actas. `esperarAviso` y `cerrar` se inyectan para las pruebas.
 */
async function aprobarDesdeLaMesa(cambios = [], {
  estadoActual = estado, esperarAviso = aceptarAviso, cerrar = cerrarTrasAprobar
} = {}) {
  if (aprobandoDesdeLaMesa) return false
  const plan = planDeAprobacion(estadoActual)
  if (!plan) return false
  const boton = document.querySelector(`#${plan.idBoton}`)
  if (!boton) {
    abrirMesaDelActa("No encontré el botón de aprobar del portal. Aprobá desde el portal.")
    return false
  }
  aprobandoDesdeLaMesa = true
  try {
    if (plan.fila && cambios.length) enviarCorrecciones(plan.fila, plan.acta, cambios)
    const idDelCaso = idEvento(miniaturas().map((m) => m.url))
    cerrarMesa()
    boton.click()
    const aviso = await esperarAviso()
    const destino = destinoTrasAprobar({ aviso, quedanActas: plan.quedanActas })
    if (destino === "SIGUIENTE_ACTA") {
      await cargarLaSiguiente(plan.siguiente)
    } else if (destino === "MOSTRAR") {
      abrirMesaDelActa(`El portal contestó "${aviso}". Revisá si el acta se emitió antes de seguir.`)
    } else {
      const { avanzo } = await cerrar({ idDelCaso, repetida: destino === "ANULAR_REPETIDA", porPersona: true })
      if (!avanzo) {
        abrirMesaDelActa(aviso
          ? `El portal contestó "${aviso}" y no pasó al caso siguiente.`
          : "El portal no pasó al caso siguiente. Revisalo antes de seguir.")
      }
    }
    return true
  } finally {
    aprobandoDesdeLaMesa = false
  }
}

/**
 * Anula el caso con el motivo que eligió la persona.
 *
 * `anularPorMotivo` es el mismo que usa el bot: busca el motivo por código, lo
 * confirma por texto y no improvisa. Lo que cambia es cómo se anota: `RECHAZADO`
 * a secas, recién cuando el portal pasó al caso siguiente, como `anularSolo`. Y
 * si la persona lo pidió, el dominio entra al padrón, también recién ahí.
 */
async function anularDesdeLaMesa(clave, padron, { estadoActual = estado } = {}) {
  if (!motivoConocido(clave)) {
    abrirMesaDelActa(`No conozco el motivo ${clave}. Anulá desde el portal.`)
    return false
  }
  const fila = (estadoActual && estadoActual.filaDeLaMesa) || null
  const acta = ((estadoActual && estadoActual.actasCargadas) || 1) - 1
  const idDelCaso = idEvento(miniaturas().map((m) => m.url))
  cerrarMesa()
  if (!(await anularPorMotivo(clave))) {
    abrirMesaDelActa("No pude anular: el portal no mostró ese motivo en su lista. Anulá desde el portal.")
    return false
  }
  if (!(await elCasoAvanzo(idDelCaso))) {
    abrirMesaDelActa("Apreté Aceptar pero el portal no pasó al caso siguiente. Revisalo en el portal.")
    return false
  }
  if (fila) {
    enviarDecision(fila, nombreDelDesenlace("RECHAZADO", { porElBot: false }))
    enviarCorrecciones(fila, acta, [{ campo: "anulacion", bot: null, final: clave }])
  }
  if (padron) enviarAlPadron(padron.dominio, padron.nota)
  return true
}

/**
 * Devuelve el caso a la cola. Clic directo, no por `apretarSolo`: el escuchador
 * lo anota como `SALTEADO` de una persona, no del bot.
 */
function siguienteDesdeLaMesa() {
  const boton = document.querySelector(`#${ID_SIGUIENTE}`)
  if (!boton) {
    abrirMesaDelActa("No encontré el botón Siguiente del portal.")
    return false
  }
  cerrarMesa()
  boton.click()
  return true
}
```

**3i.** En el escuchador de clics, al final del archivo, la línea que calcula `siguiente`:

```js
      // Si el clic vino de la mesa, la acta siguiente la carga ella, DESPUÉS de
      // cerrar el aviso del portal. Cargarla acá la escribiría con el aviso encima.
      const siguiente = aprobandoDesdeLaMesa ? null : actaTrasElClic(estado, boton.id)
```

**3j.** Sumar al `module.exports`: `MESA_ENCENDIDA`, `motivosDelMenu`, `destinoTrasAprobar`, `esAvisoDeExito`, `planDeAprobacion`, `mesaCorrespondeAlCaso`, `aprobarDesdeLaMesa`, `anularDesdeLaMesa` y `siguienteDesdeLaMesa`.

**3k.** `extension/manifest.json`, dentro de `content_scripts`:

```json
      "js": [
        "portal.js",
        "contenido.js",
        "mesa_modelo.js",
        "mesa_vista.js",
        "mesa.js",
        "asistente.js"
      ],
      "css": [
        "estilos.css",
        "mesa.css"
      ],
```

- [ ] **Step 4: Verificar**

Run: `node --test extension/asistente.test.js extension/portal.test.js extension/mesa.test.js`
Esperado: todo PASS. Las pruebas viejas de `MOTIVOS_DE_ANULACION`, `opcionDeMotivo` y `anularPorMotivo` siguen verdes: las tres claves que ya existían conservan su código y su raíz.

- [ ] **Step 5: Commit**

```bash
git add extension/asistente.js extension/asistente.test.js extension/manifest.json
git commit -m "feat: la mesa de revision se abre cuando el acta queda lista, y aprobar, anular y saltear quedan como decision de una persona

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

---

## Task 9: README, verificación completa y entrega

**Files:**
- Modify: `extension/README.md`

- [ ] **Step 1: La sección del README**

En `extension/README.md`, después de la sección "## Hace todo solo":

```markdown
## La mesa de revisión

Cuando el bot deja un acta preparada, suena el aviso y aparece **la mesa**: una
pantalla sobre el portal con todo lo que hay que mirar, en el orden en que se
revisa.

1. **Vehículo**, ampliado: ¿oficial?, ¿remolcado?, ¿es el que cruzó?
2. **Fotos del acta**: foto1 y foto2 con el infractor recuadrado en celeste, la
   línea de detención y la salida, el TIR de cada una y el semáforo de cerca.
3. **Dominio**: la chapa ampliada al lado de lo que está tipeado, y el recorte que
   va al acta.
4. **Ráfaga**: todos los frames, con F1, F2, el video (▶ ■) y el cruce marcados.

**Todo con el mouse.** ◀ ▶ corre una foto un frame. Un clic en la tira abre ese
frame y deja usarlo como foto1, foto2, inicio o fin del video. ✎ Corregir edita
el dominio. ✂ Recortar de nuevo marca la chapa en otra parte. Cada cambio se
escribe en el portal al instante, muestra lo que había puesto el bot y se deshace
con ↺.

**✓ Aprobar** aprieta el Aprobar del portal y cierra solo el aviso de "se generó
correctamente". La multa la emite ese clic, anotado como `APROBADO`. **Anular ▾**
ofrece los motivos del portal y pide confirmar. Con *Vehículos Oficiales* ofrece
además sumar la patente al padrón, para que la próxima vez el bot la anule solo.
**Ver el portal** esconde la mesa para trabajar a mano; **Volver a la revisión** la
trae de nuevo.

**El semáforo se marca una vez por cámara.** La primera vez que aparece un acta de
una cámara, donde iría el zoom hay un botón **Marcar**: un clic cerca del semáforo
para acercar, un rectángulo alrededor de las tres luces y listo. No es
obligatorio, y nadie lee la lámpara: la mesa solo la amplía para que la mires vos.

Lo que cambiás queda anotado (`/metricas` → `revision_humana`). Es la primera
medición de cuántas actas del bot necesitaban arreglo, y en qué.

**Se apaga** con `MESA_ENCENDIDA = false` en `asistente.js` y recargando la
extensión. Todo vuelve a funcionar como antes.

**Banco de pruebas:** `uv run python scripts/banco_mesa.py datos/casos/<caso>
--clave <cámara>` arma `extension/banco/datos/`, y `extension/banco/mesa.html`
muestra la mesa con ese caso sin tocar el portal.
```

- [ ] **Step 2: Verificación completa**

```bash
$PY -m pytest -q
node --test extension/asistente.test.js extension/portal.test.js extension/mesa.test.js
```

Esperado: `565 passed, 5 skipped` y todo el JS en PASS. Se vuelve a sacar la captura `mesa` del banco (Tarea 7, Step 2) y se mira una vez más.

- [ ] **Step 3: Commit**

```bash
git add extension/README.md
git commit -m "docs: la mesa de revision en el README de la extension

Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
```

- [ ] **Step 4: Entrega (con el dueño, no solo)**

La integración usa `superpowers:finishing-a-development-branch`. Lo que cambia en vivo, y cuándo:

1. Llevar `feat/mesa-de-revision` a `feat/servicio-triage-local` en `D:\automatizacionMultas2026`. Hasta que el dueño recargue la extensión y reinicie el servicio, no cambia nada de lo que está corriendo.
2. **El dueño** reinicia el servicio (`uv run python -m triage`) y recarga la extensión en `chrome://extensions`, en ese orden. Si recarga la extensión con el servicio viejo, la mesa se arma igual pero sin recuadros ni TIR por frame, y lo dice.
3. **Primera acta del día:** la mesa aparece con el aviso. Si algo sale mal, está "Ver el portal" para trabajar a mano, y `MESA_ENCENDIDA = false` la apaga.
4. **Al final del primer día**, se comprueba en el registro:

```bash
cd D:/automatizacionMultas2026
uv run python -c "
import sqlite3
c = sqlite3.connect('datos/registro.db')
print(c.execute(\"select decision_humana, count(*) from eventos where decision='INFRACCION' and momento >= date('now') group by 1\").fetchall())
print(c.execute('select campo, count(*) from correcciones group by 1').fetchall())
"
```

Las aprobaciones tienen que figurar como `APROBADO` (no `APROBADO_BOT`), y las correcciones que se hayan hecho tienen que aparecer por campo.
