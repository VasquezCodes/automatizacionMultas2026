# Patente: cuota nueva de PlateRecognizer y anulación por sin dominio — Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Usar el plan nuevo de PlateRecognizer (8 llamadas/seg, 50.000/mes) para leer todos los frames de la chapa y votar entre ellos, y cerrar con el motivo `233 Sin dominio u obstruido` la ráfaga en la que no se pudo leer ninguna patente.

**Architecture:** Un limitador de tasa creado una vez por ráfaga baja hasta cada POST; `leer_dominio` deja de cortar al primer acierto y lee todos los recortes en paralelo; `decidir` elige por apoyo entre frames en vez de por score de una sola lectura; una causa tipada (`Dominio.causa`) reemplaza el ramificar sobre prosa y habilita —sólo para dos de sus valores— un cuarto desenlace `Decision.ANULAR` que la extensión ejecuta con el código `233` del portal.

**Tech Stack:** Python 3.11+, httpx, pydantic v2, pytest. Extensión: JavaScript sin build, tests con `node --test`.

**Spec:** `docs/superpowers/specs/2026-08-22-patente-cuota-y-anulacion-design.md`

## Global Constraints

- **Anular es irreversible.** Sólo `Causa.SIN_CHAPA` y `Causa.SIN_LECTURA` lo habilitan. Toda otra causa va a `REVISION`. Ninguna falla nuestra —sin token, sin detector, 429, error de red, recorte fallido— puede cerrar un caso.
- **Nada de lo que toque la API puede tirar.** `patente.py` y `lector_dominio.py` parsean JSON de un tercero: una excepción ahí no se lleva puesta la patente, se lleva puesto el análisis del semáforo entero. Toda rama nueva devuelve un valor, nunca propaga.
- **No se amplía lo que se envía a leer.** Sigue yendo el recorte de la chapa ampliado a `ANCHO_MINIMO_ENVIADO = 320`, nunca la caja del vehículo. Ese camino produjo `KGY604` con 0.99 — la patente de otro auto.
- **Los parámetros nuevos son de entorno, no constantes:** `PLATE_RECOGNIZER_RPS` (default `8`), `PLATE_RECOGNIZER_FRAMES` (default `24`).
- **Firmas retrocompatibles.** `limitador` entra como keyword opcional con default `None` en `leer_patente` y `leer_dominio`: hay tests existentes que las llaman sin él y no deben tocarse.
- Los tests corren con `uv run pytest` desde `D:\automatizacionMultas2026`. Los de la extensión con `node --test extension/asistente.test.js`.
- Idioma del código y los comentarios: español, como todo el repo. Los comentarios explican **por qué**, no qué.

---

## File Structure

| Archivo | Responsabilidad |
|---|---|
| `src/triage/cuota.py` | **Nuevo.** El limitador de tasa y su lectura del entorno. Una sola responsabilidad: no pasarse de N llamadas por segundo. |
| `tests/test_cuota.py` | **Nuevo.** Limitador con reloj y `sleep` inyectados. |
| `src/triage/patente.py` | Cliente HTTP. Gana `sin_cuota` en el resultado y el `esperar()` antes de cada POST. |
| `src/triage/lector_dominio.py` | La cadena ubicar → leer → decidir. Gana `Causa`, la votación por apoyo, y la lectura en paralelo de todos los recortes. |
| `src/triage/dominio.py` | Los enums del dominio. Gana `Decision.ANULAR`. |
| `src/triage/veredicto.py` | Gana `Veredicto.motivo_anulacion` y las dos ramas que deciden anular: la de un vehículo (`_acta_de`) y la de la ráfaga (`_varias_actas`). |
| `src/triage/registro.py` | Gana `RECHAZADO_BOT` y su lugar en `metricas`. |
| `extension/asistente.js` | `desenlaceDelBot` devuelve `"ANULAR"`; `anularPorRepetida` se generaliza a `anularPorMotivo(clave)` con la tabla de motivos del portal. |

---

## Task 1: El limitador de tasa

**Files:**
- Create: `src/triage/cuota.py`
- Test: `tests/test_cuota.py`

**Interfaces:**
- Consumes: nada.
- Produces:
  - `class Limitador` con `__init__(self, por_segundo: float, reloj=time.monotonic, dormir=time.sleep)` y `esperar() -> None`.
  - `limitador_del_entorno() -> Limitador` — lee `PLATE_RECOGNIZER_RPS`, default `8.0`.

- [ ] **Step 1: Escribir los tests que fallan**

Crear `tests/test_cuota.py`:

```python
"""El limitador de llamadas a PlateRecognizer.

El plan nuevo permite 8 por segundo. Antes el control era el reintento del 429:
medido el 20/08, 24 de 60 llamadas volvieron 429 y el caso salia sin patente por
cuota, no por la imagen. Un reintento sabe que ya te pasaste; un limitador evita
pasarse.

Todo se testea con reloj y `sleep` inyectados: una suite que espera de verdad
tarda lo que el limitador limita, y ademas mide el reloj de la maquina en vez de
la logica.
"""

import threading

import pytest

from triage.cuota import Limitador


class RelojFalso:
    """Un reloj que no avanza solo, y un `sleep` que anota en vez de dormir."""

    def __init__(self):
        self.ahora = 0.0
        self.durmio = []

    def leer(self):
        return self.ahora

    def dormir(self, segundos):
        self.durmio.append(segundos)


def test_la_primera_llamada_no_espera():
    r = RelojFalso()
    Limitador(8, reloj=r.leer, dormir=r.dormir).esperar()
    assert r.durmio == [], "no hay nada por lo que esperar todavia"


def test_las_llamadas_siguientes_se_reparten_el_segundo():
    """A 8 por segundo, cada turno arranca 0.125 s despues del anterior."""
    r = RelojFalso()
    limitador = Limitador(8, reloj=r.leer, dormir=r.dormir)
    for _ in range(4):
        limitador.esperar()
    assert r.durmio == pytest.approx([0.125, 0.250, 0.375])


def test_el_tiempo_ya_transcurrido_se_descuenta():
    """Si el llamador tardo mas que el intervalo, no espera de nuevo.

    Es el caso normal: entre dos llamadas hay una request HTTP de por medio.
    Cobrar el intervalo entero ahi convertiria el limite en un piso.
    """
    r = RelojFalso()
    limitador = Limitador(8, reloj=r.leer, dormir=r.dormir)
    limitador.esperar()
    r.ahora = 5.0
    limitador.esperar()
    assert r.durmio == [], "ya paso mucho mas que el intervalo"


def test_dos_hilos_nunca_reciben_el_mismo_turno():
    """La propiedad que hace falta: el limitador se usa desde un pool de hilos.

    Sin candado, dos hilos leen el mismo `proximo` y salen juntos, y el limite
    se pasa justo cuando mas llamadas hay en vuelo.
    """
    r = RelojFalso()
    candado = threading.Lock()
    anotados = []

    def dormir(segundos):
        with candado:
            anotados.append(segundos)

    limitador = Limitador(8, reloj=r.leer, dormir=dormir)
    hilos = [threading.Thread(target=limitador.esperar) for _ in range(16)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    esperados = [0.125 * i for i in range(1, 16)]
    assert sorted(anotados) == pytest.approx(esperados), "un turno por hilo, sin repetir"


def test_sin_limite_no_espera_nunca():
    """`0` desactiva el limitador en vez de dividir por cero."""
    r = RelojFalso()
    limitador = Limitador(0, reloj=r.leer, dormir=r.dormir)
    for _ in range(5):
        limitador.esperar()
    assert r.durmio == []


def test_el_entorno_manda_y_tiene_default(monkeypatch):
    from triage.cuota import RPS_POR_DEFECTO, limitador_del_entorno

    monkeypatch.delenv("PLATE_RECOGNIZER_RPS", raising=False)
    assert limitador_del_entorno().por_segundo == RPS_POR_DEFECTO

    monkeypatch.setenv("PLATE_RECOGNIZER_RPS", "3")
    assert limitador_del_entorno().por_segundo == 3.0


def test_un_valor_ilegible_en_el_entorno_cae_al_default(monkeypatch):
    """Una variable mal tipeada no puede tumbar el analisis del semaforo."""
    from triage.cuota import RPS_POR_DEFECTO, limitador_del_entorno

    monkeypatch.setenv("PLATE_RECOGNIZER_RPS", "ocho")
    assert limitador_del_entorno().por_segundo == RPS_POR_DEFECTO
```

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `uv run pytest tests/test_cuota.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'triage.cuota'`

- [ ] **Step 3: Escribir la implementación mínima**

Crear `src/triage/cuota.py`:

```python
"""Cuantas llamadas por segundo se le pueden hacer a PlateRecognizer.

EL CONTROL ES DEL CLIENTE, NO DEL REINTENTO. El 429 se sigue reintentando, pero
deja de ser el mecanismo: se pide turno antes de llamar. Medido el 20/08 con el
plan viejo, de 60 llamadas 24 volvieron 429 —el 40%— y 8 de 26 casos terminaron
sin patente. Las llamadas salen en rafaga sobre los frames del mismo caso, asi
que el limite por segundo se pasa aunque el promedio este holgado.
"""

import os
import threading
import time

# El plan contratado el 22/08: 8 llamadas por segundo y 50.000 lecturas al mes.
RPS_POR_DEFECTO = 8.0


class Limitador:
    """Reparte turnos a `por_segundo` llamadas por segundo. Thread-safe.

    `esperar()` bloquea al llamador hasta que le toca. El reloj y el `sleep` se
    inyectan para poder testear sin esperar de verdad.

    `por_segundo = 0` lo desactiva: no espera nunca. Es lo que corresponde cuando
    no hay limite configurado, y evita tener que preguntar si el limitador existe
    en cada punto de llamada.
    """

    def __init__(self, por_segundo: float, reloj=time.monotonic, dormir=time.sleep):
        self.por_segundo = float(por_segundo)
        self._intervalo = 1.0 / self.por_segundo if self.por_segundo > 0 else 0.0
        self._reloj = reloj
        self._dormir = dormir
        self._candado = threading.Lock()
        self._proximo = 0.0

    def esperar(self) -> None:
        if not self._intervalo:
            return
        with self._candado:
            ahora = self._reloj()
            # El turno es el mas tardio entre "ya" y "cuando termina el anterior".
            # Si el llamador tardo mas que el intervalo -lo normal, hay una request
            # HTTP de por medio- el turno es ahora mismo y no se espera nada.
            turno = max(ahora, self._proximo)
            self._proximo = turno + self._intervalo
        # EL SLEEP VA AFUERA DEL CANDADO. Adentro, los hilos se serializarian
        # durmiendo de a uno y el limitador dejaria de ser un limite para pasar a
        # ser una cola: 16 hilos tardarian la suma de las 16 esperas.
        espera = turno - ahora
        if espera > 0:
            self._dormir(espera)


def limitador_del_entorno() -> Limitador:
    """El limitador configurado en `.env`, o el del plan contratado.

    Un valor ilegible cae al default en vez de tirar: esto se construye en el
    camino del analisis, y una variable mal tipeada no puede tumbar el veredicto
    del semaforo.
    """
    try:
        rps = float(os.environ.get("PLATE_RECOGNIZER_RPS", RPS_POR_DEFECTO))
    except ValueError:
        rps = RPS_POR_DEFECTO
    return Limitador(rps)
```

- [ ] **Step 4: Correr los tests y verificar que pasan**

Run: `uv run pytest tests/test_cuota.py -v`
Expected: PASS, 7 tests

- [ ] **Step 5: Commit**

```bash
git add src/triage/cuota.py tests/test_cuota.py
git commit -m "feat: limitador de llamadas por segundo para PlateRecognizer"
```

---

## Task 2: `leer_patente` pide turno y distingue "no llegamos a mirar"

**Files:**
- Modify: `src/triage/patente.py`
- Test: `tests/test_patente.py`

**Interfaces:**
- Consumes: `triage.cuota.Limitador` (Task 1).
- Produces:
  - `ResultadoPatente` gana el campo `sin_cuota: bool = False`, **último**, después de `detecciones` (hay tests que la construyen con cuatro posicionales).
  - `leer_patente(imagen_bytes, api_key, client, limitador=None) -> ResultadoPatente`.
  - `ESPERA_INICIAL` baja de `1.2` a `0.4`.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar al final de `tests/test_patente.py`:

```python
# --- la cuota: pedir turno, y no confundirla con "no se ve la patente" --------


def _cliente(respuestas):
    """Un cliente que contesta la lista `respuestas`, una por llamada."""
    pendientes = list(respuestas)

    def responder(_peticion):
        return pendientes.pop(0)

    return httpx.Client(transport=httpx.MockTransport(responder))


def test_se_pide_turno_antes_de_cada_POST():
    turnos = []

    class LimitadorFalso:
        def esperar(self):
            turnos.append(1)

    cuerpo = {"results": [{"plate": "ab123cd", "score": 0.95}]}
    leer_patente(
        b"jpg", api_key="x", client=_cliente([httpx.Response(200, json=cuerpo)]),
        limitador=LimitadorFalso(),
    )
    assert turnos == [1], "una llamada, un turno"


def test_cada_reintento_del_429_tambien_pide_turno(monkeypatch):
    """El reintento no puede saltearse el limite: es cuando mas cerca esta."""
    import triage.patente as P

    monkeypatch.setattr(P.time, "sleep", lambda _s: None)
    turnos = []

    class LimitadorFalso:
        def esperar(self):
            turnos.append(1)

    cuerpo = {"results": [{"plate": "ab123cd", "score": 0.95}]}
    leer_patente(
        b"jpg", api_key="x",
        client=_cliente([
            httpx.Response(429),
            httpx.Response(429),
            httpx.Response(200, json=cuerpo),
        ]),
        limitador=LimitadorFalso(),
    )
    assert turnos == [1, 1, 1], "un turno por intento, reintentos incluidos"


def test_sin_limitador_funciona_igual():
    """Los tests viejos y cualquier llamada suelta no tienen por que pasarlo."""
    cuerpo = {"results": [{"plate": "ab123cd", "score": 0.95}]}
    r = leer_patente(b"jpg", api_key="x",
                     client=_cliente([httpx.Response(200, json=cuerpo)]))
    assert r.texto == "AB123CD"
    assert r.sin_cuota is False


def test_el_429_agotado_se_marca_como_falta_de_cuota(monkeypatch):
    """LA DISTINCION QUE HABILITA ANULAR.

    Un 429 agotado devolvia exactamente lo mismo que "la API miro y no vio
    ninguna patente". Con la anulacion automatica encima, esa confusion cierra
    un caso escribiendo en el expediente que no se veia la chapa cuando lo que
    paso es que no llegamos a mirarla.
    """
    import triage.patente as P

    monkeypatch.setattr(P.time, "sleep", lambda _s: None)
    r = leer_patente(
        b"jpg", api_key="x",
        client=_cliente([httpx.Response(429)] * P.REINTENTOS_POR_LIMITE),
    )
    assert r.texto is None
    assert r.sin_cuota is True


def test_un_error_de_red_tambien_es_no_llegamos_a_mirar():
    """Mismo razonamiento que el 429: la API no dijo que no se ve la patente."""

    def explotar(_peticion):
        raise httpx.ConnectError("sin red")

    r = leer_patente(
        b"jpg", api_key="x",
        client=httpx.Client(transport=httpx.MockTransport(explotar)),
    )
    assert r.texto is None
    assert r.sin_cuota is True


def test_una_respuesta_vacia_de_verdad_no_se_marca_sin_cuota():
    """La API contesto 200 y no vio nada. Eso SI es una falla de la imagen."""
    r = leer_patente(b"jpg", api_key="x",
                     client=_cliente([httpx.Response(200, json={"results": []})]))
    assert r.texto is None
    assert r.sin_cuota is False


def test_un_error_del_servidor_tambien_es_no_llegamos_a_mirar():
    """Un 500 no es el limite de tasa, pero se marca igual.

    `sin_cuota` no significa "te quedaste sin cuota": significa NO LLEGAMOS A
    MIRAR, que es la unica pregunta que importa para decidir si se puede cerrar el
    caso. Con un 500 no llegamos.
    """
    r = leer_patente(b"jpg", api_key="x",
                     client=_cliente([httpx.Response(500)]))
    assert r.sin_cuota is True
```

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `uv run pytest tests/test_patente.py -v -k "cuota or turno or red or limitador or servidor"`
Expected: FAIL con `TypeError: leer_patente() got an unexpected keyword argument 'limitador'` y `AttributeError: 'ResultadoPatente' object has no attribute 'sin_cuota'`

- [ ] **Step 3: Escribir la implementación**

En `src/triage/patente.py`, agregar el campo a `ResultadoPatente`:

```python
@dataclass(frozen=True)
class ResultadoPatente:
    texto: str | None
    score: float
    formato_valido: bool
    # TODO lo que contestó la API, EN EL ORDEN EN QUE LO CONTESTÓ.
    #
    # El orden no es decorativo: la regla vieja se quedaba con el PRIMER resultado
    # de formato argentino, así que sin el orden original no se puede reconstruir
    # qué habría elegido. Y reconstruirlo es todo el punto de guardar esto —
    # decidir entre la regla vieja y la nueva con una medición y no con una
    # opinión.
    detecciones: tuple[Deteccion, ...] = ()
    # NO LLEGAMOS A MIRAR, que no es lo mismo que "no se ve la patente".
    #
    # Los dos casos devolvian un resultado vacio identico. Desde que una ráfaga
    # sin patente se ANULA —accion irreversible— la diferencia decide si el caso
    # se cierra o vuelve a la cola: un 429, un 500 o un error de red cerrarian el
    # expediente con la razon "no se veia la chapa" sin haberla mirado nunca.
    sin_cuota: bool = False
```

Bajar la espera y reescribir `leer_patente`:

```python
REINTENTOS_POR_LIMITE = 3
# Baja de 1.2 a 0.4 desde que hay limitador: un 429 ahora significa que nos
# pasamos por poco, no que vamos al doble de lo permitido.
ESPERA_INICIAL = 0.4


def leer_patente(
    imagen_bytes: bytes, api_key: str, client: httpx.Client, limitador=None
) -> ResultadoPatente:
    sin_leer = ResultadoPatente(texto=None, score=0.0, formato_valido=False)
    no_miramos = ResultadoPatente(
        texto=None, score=0.0, formato_valido=False, sin_cuota=True
    )
    espera = ESPERA_INICIAL
    for intento in range(REINTENTOS_POR_LIMITE):
        # El turno se pide en CADA intento, reintentos incluidos: el reintento es
        # justo cuando el limite esta mas cerca.
        if limitador is not None:
            limitador.esperar()
        try:
            respuesta = client.post(
                ENDPOINT,
                headers={"Authorization": f"Token {api_key}"},
                files={"upload": ("frame.jpg", imagen_bytes, "image/jpeg")},
                data={"regions": "ar"},
                timeout=30.0,
            )
        except (httpx.HTTPError, ValueError):
            return no_miramos
        if respuesta.status_code == 429:
            # El ultimo intento no espera: no hay nada despues por lo que esperar.
            if intento == REINTENTOS_POR_LIMITE - 1:
                log.warning(
                    "PlateRecognizer sigue limitando despues de %s intentos: este "
                    "caso queda sin patente por cuota, no por la imagen",
                    REINTENTOS_POR_LIMITE,
                )
                return no_miramos
            log.info("PlateRecognizer contesto 429; reintento en %.1fs", espera)
            time.sleep(espera)
            espera *= 2
            continue
        if respuesta.status_code not in (200, 201):
            return no_miramos
        try:
            cuerpo = respuesta.json()
        except ValueError:
            # Contesto 200 con algo que no es JSON. Miramos y no entendimos: no
            # alcanza para afirmar que la chapa no se ve.
            return no_miramos
        # El cuerpo tiene que ser un objeto. Si la API contesta una lista, un
        # string o `null` —pasa cuando hay un proxy o una pagina de error de por
        # medio— `.get` tira `AttributeError`, que nadie atrapa.
        resultados = cuerpo.get("results") if isinstance(cuerpo, dict) else None
        return elegir_candidato(resultados)
    return no_miramos
```

- [ ] **Step 4: Correr toda la suite de patente**

Run: `uv run pytest tests/test_patente.py -v`
Expected: PASS, incluidos los tests viejos que no se tocaron

- [ ] **Step 5: Commit**

```bash
git add src/triage/patente.py tests/test_patente.py
git commit -m "feat: leer_patente pide turno al limitador y separa la falta de cuota de la imagen ilegible"
```

---

## Task 3: `Causa` y la votación por apoyo entre frames

**Files:**
- Modify: `src/triage/lector_dominio.py`
- Test: `tests/test_lector_dominio.py`

**Interfaces:**
- Consumes: `ResultadoPatente.sin_cuota` (Task 2).
- Produces:
  - `class Causa(StrEnum)` en `triage.lector_dominio` con: `OK`, `SIN_DETECTOR`, `SIN_TOKEN`, `SIN_RECORTE`, `SIN_CUOTA`, `SIN_CHAPA`, `SIN_LECTURA`, `LECTURA_FLOJA`, `DISCREPANCIA`.
  - `CAUSAS_QUE_ANULAN: frozenset[Causa]` = `{SIN_CHAPA, SIN_LECTURA}`.
  - `Dominio` gana `causa: Causa = Causa.OK`, **después** de `lecturas`.
  - `decidir(intentadas) -> Dominio` sin cambio de firma.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_lector_dominio.py`:

```python
# --- votacion por apoyo entre frames -----------------------------------------
#
# Antes decidia el score de UNA lectura y la discrepancia era binaria: dos textos
# distintos mandaban el caso a revision sin mirar cuantos frames respaldaban a
# cada uno. Con el plan nuevo se leen todos los recortes, asi que hay con que
# votar: cinco frames que dicen lo mismo y uno que dice otra cosa no es un
# empate.


def test_gana_el_texto_con_mas_apoyo_aunque_otro_tenga_mejor_score():
    """LO QUE COMPRA LA CUOTA NUEVA.

    Cinco frames leyeron `ADD123` y uno `AOD123` con score mas alto. Antes esto
    era "discrepan en una letra ambigua" y el caso salia a revision. El apoyo
    desempata lo que el formato no puede.
    """
    intentadas = [(i, lectura("ADD123", 0.91)) for i in range(1, 6)]
    intentadas.append((9, lectura("AOD123", 0.99)))
    d = decidir(intentadas)
    assert d.texto == "ADD123"
    assert d.confiable is True


def test_un_empate_de_apoyo_en_letra_ambigua_sigue_yendo_a_revision():
    """Sin apoyo que desempate, elegir por score seria inventar un criterio."""
    d = decidir([(3, lectura("ADD123", 0.96)), (5, lectura("AOD123", 0.95))])
    assert d.confiable is False
    assert d.texto is None
    assert d.causa is Causa.DISCREPANCIA


def test_el_frame_que_se_reporta_es_el_de_mejor_score_del_texto_ganador():
    """El acta recorta la chapa de ese frame: tiene que ser el que mejor se leyo."""
    d = decidir([
        (2, lectura("AB123CX", 0.91)),
        (8, lectura("AB123CX", 0.99)),
        (4, lectura("AB123CX", 0.93)),
    ])
    assert d.frame == 8


# --- la causa, tipada, que es sobre la que se decide anular -------------------


def test_una_lectura_que_se_carga_deja_causa_OK():
    assert decidir([(7, lectura("AB123CX", 0.97))]).causa is Causa.OK


def test_ninguna_lectura_con_formato_valido_es_SIN_LECTURA():
    d = decidir([(1, lectura("FLORENC", 0.8, valido=False))])
    assert d.causa is Causa.SIN_LECTURA


def test_un_score_flojo_es_LECTURA_FLOJA_y_no_anula():
    d = decidir([(4, lectura("IE842NH", 0.62))])
    assert d.causa is Causa.LECTURA_FLOJA
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_si_alguna_lectura_se_quedo_sin_cuota_la_causa_es_SIN_CUOTA():
    """LA GUARDA QUE IMPIDE CERRAR UN CASO QUE NO MIRAMOS.

    Basta una lectura que no llego a salir para que no conste que la chapa no se
    lee: puede haber sido justo el frame donde se veia.
    """
    d = decidir([
        (1, ResultadoPatente(None, 0.0, False, (), True)),
        (2, lectura("FLORENC", 0.8, valido=False)),
    ])
    assert d.causa is Causa.SIN_CUOTA
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_solo_dos_causas_habilitan_anular():
    """EL TEST QUE PROTEGE LA ACCION IRREVERSIBLE.

    Anular no se puede deshacer. Si manana alguien agrega una causa y la mete sin
    querer en el conjunto, esto lo frena: la lista de las que anulan se escribe
    aca, a mano, y tiene que coincidir.
    """
    assert CAUSAS_QUE_ANULAN == frozenset({Causa.SIN_CHAPA, Causa.SIN_LECTURA})
    nuestras = {Causa.SIN_DETECTOR, Causa.SIN_TOKEN, Causa.SIN_RECORTE,
                Causa.SIN_CUOTA}
    assert not (nuestras & CAUSAS_QUE_ANULAN), "una falla nuestra nunca cierra un caso"
```

Y agregar `Causa`, `CAUSAS_QUE_ANULAN` al import de arriba del archivo:

```python
from triage.lector_dominio import CAUSAS_QUE_ANULAN, Causa, decidir
```

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `uv run pytest tests/test_lector_dominio.py -v`
Expected: FAIL con `ImportError: cannot import name 'CAUSAS_QUE_ANULAN'`

- [ ] **Step 3: Escribir la implementación**

En `src/triage/lector_dominio.py`, agregar los imports que faltan arriba:

```python
from collections import Counter
from dataclasses import asdict, dataclass, replace
from enum import StrEnum
```

Agregar el enum, después de los imports:

```python
class Causa(StrEnum):
    """Por que no se cargo la patente. Tipada, porque de esto cuelga una accion
    irreversible.

    `Dominio.motivo` es la prosa que lee el operador y sigue existiendo. Lo que no
    se puede es RAMIFICAR sobre prosa: anular un caso segun si una frase contiene
    tal palabra es fragil por construccion, y lo que esta del otro lado es cerrar
    un expediente sin vuelta.
    """

    OK = "OK"                        # se leyo y se puede cargar
    SIN_DETECTOR = "SIN_DETECTOR"    # faltan las variables ROBOFLOW_*
    SIN_TOKEN = "SIN_TOKEN"          # falta PLATE_RECOGNIZER_TOKEN
    SIN_RECORTE = "SIN_RECORTE"      # la ventana quedo vacia o no se pudo codificar
    SIN_CUOTA = "SIN_CUOTA"          # 429, 500 o error de red en alguna lectura
    SIN_CHAPA = "SIN_CHAPA"          # el detector no la ubico en ningun frame
    SIN_LECTURA = "SIN_LECTURA"      # chapa ubicada, ninguna lectura con formato
    LECTURA_FLOJA = "LECTURA_FLOJA"  # formato valido, confianza insuficiente
    DISCREPANCIA = "DISCREPANCIA"    # dos textos empatados en apoyo


# LAS UNICAS DOS CAUSAS QUE HABILITAN ANULAR LA RAFAGA.
#
# Se escribe como conjunto explicito y no como "todo lo que no sea OK" a proposito:
# con la forma negativa, una causa agregada manana empezaria a cerrar expedientes
# sin que nadie lo haya decidido. Las dos que estan son las unicas donde la API
# efectivamente MIRO la imagen y lo que hay para decir es que la chapa no se lee.
CAUSAS_QUE_ANULAN = frozenset({Causa.SIN_CHAPA, Causa.SIN_LECTURA})
```

Agregar el campo a `Dominio`, al final de la clase:

```python
    lecturas: tuple[LecturaDeChapa, ...] = ()
    # Por que no se cargo, para que se pueda decidir sobre eso. Ver `Causa`.
    causa: Causa = Causa.OK
```

Reemplazar `decidir` entera:

```python
def decidir(intentadas: list[tuple[int, ResultadoPatente]]) -> Dominio:
    """Que patente sale de varias lecturas de la misma chapa, en frames distintos.

    VOTA POR APOYO, no por score de una sola lectura. Cada frame es una imagen
    distinta del mismo objeto, asi que cuantos frames leyeron lo mismo es
    evidencia de otra clase que cuanta confianza declaro el lector en uno.

    Antes decidia el score y la discrepancia era binaria: dos textos distintos
    mandaban el caso a revision sin mirar el respaldo de cada uno. Con el plan
    nuevo se leen todos los recortes, asi que cinco frames que dicen `ADD123`
    contra uno que dice `AOD123` dejan de ser un empate.

    El score no desaparece: desempata entre textos con el mismo apoyo, y sigue
    siendo la condicion de confianza que aplica `patente_local.resolver`.

    Una lectura sin formato valido no cuenta como desacuerdo: es ausencia de
    evidencia, no evidencia en contra. Tratarla como contradiccion tiraba lecturas
    correctas.
    """
    validas = [(f, l) for f, l in intentadas if l.formato_valido and l.texto]
    if not validas:
        # SIN_CUOTA GANA. Basta una lectura que no llego a salir para que no conste
        # que la chapa no se lee: pudo ser justo el frame donde se veia, y de esta
        # causa cuelga cerrar el expediente o devolverlo a la cola.
        if any(l.sin_cuota for _f, l in intentadas):
            return Dominio(
                texto=None,
                motivo=(
                    "no se pudo leer la chapa: alguna de las llamadas a "
                    "PlateRecognizer no llego a salir (limite de tasa o red)"
                ),
                causa=Causa.SIN_CUOTA,
            )
        return Dominio(
            texto=None,
            motivo="no se leyo ninguna patente con formato argentino en la chapa",
            causa=Causa.SIN_LECTURA,
        )

    apoyos = Counter(l.texto for _f, l in validas)
    # El mejor frame de cada texto: el de mayor score. Es el que va al acta, porque
    # de ahi se recorta la chapa.
    mejor_de = {}
    for f, l in validas:
        if l.texto not in mejor_de or l.score > mejor_de[l.texto][1]:
            mejor_de[l.texto] = (f, l.score)

    orden = sorted(apoyos, key=lambda t: (apoyos[t], mejor_de[t][1]), reverse=True)
    ganador = orden[0]
    frame, score = mejor_de[ganador]

    # La segunda opinion sobre una letra ambigua sale del APOYO MEDIDO y no de
    # "otra lectura cualquiera": si dos frames leyeron lo mismo, eso ES la
    # confirmacion independiente que pide `resolver`.
    segunda = None
    if tiene_ambiguos(ganador):
        if apoyos[ganador] >= 2:
            segunda = ganador
        elif len(orden) > 1:
            segunda = orden[1]

    final = resolver(principal=ganador, segunda=segunda, score=score)

    if final.texto:
        return Dominio(
            texto=final.texto, score=score, confiable=True, frame=frame,
            causa=Causa.OK,
        )
    if segunda and segunda != ganador:
        # Los dos textos tienen el mismo apoyo y una de las lecturas esta mal.
        # Elegir la de mayor score seria inventar un criterio, asi que van las dos
        # a la vista.
        return Dominio(
            texto=None,
            score=score,
            motivo=(
                f"un frame leyo {ganador} y otro {segunda}: discrepan en una "
                f"letra que el formato no desempata"
            ),
            frame=frame,
            causa=Causa.DISCREPANCIA,
        )
    return Dominio(
        texto=ganador,
        score=score,
        motivo=(
            f"la mejor lectura de la chapa fue {ganador} con "
            f"{score:.2f} de confianza, por debajo de lo que se exige "
            f"para cargarla sola ({SCORE_OBJETIVO:.2f})"
        ),
        frame=frame,
        causa=Causa.LECTURA_FLOJA,
    )
```

Borrar el `from dataclasses import replace` que hoy está adentro de `leer_dominio` (ya está arriba).

- [ ] **Step 4: Correr toda la suite del lector**

Run: `uv run pytest tests/test_lector_dominio.py -v`
Expected: PASS, incluidos los seis tests viejos de `decidir` que no se tocaron

- [ ] **Step 5: Commit**

```bash
git add src/triage/lector_dominio.py tests/test_lector_dominio.py
git commit -m "feat: decidir vota por apoyo entre frames y devuelve una causa tipada"
```

---

## Task 4: leer todos los recortes, en paralelo, con turno

**Files:**
- Modify: `src/triage/lector_dominio.py`
- Modify: `src/triage/veredicto.py` (sacar el chequeo del token, que se muda)
- Test: `tests/test_lector_dominio.py`

**Interfaces:**
- Consumes: `Causa`, `CAUSAS_QUE_ANULAN` (Task 3); `Limitador` (Task 1).
- Produces:
  - `leer_dominio(imagenes, traza, api_key, detector, client, preferido=None, limitador=None) -> Dominio`.
  - `FRAMES_POR_DEFECTO = 24` y `frames_a_leer() -> int` (lee `PLATE_RECOGNIZER_FRAMES`).
  - `INTENTOS` desaparece; quien lo importe debe usar `frames_a_leer()`.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_lector_dominio.py`:

```python
# --- se leen todos los recortes, no los primeros cinco -----------------------


def _chapa():
    import numpy as np

    return np.full((30, 90, 3), 200, np.uint8)


def _monta_cadena(monkeypatch, cuantos_frames):
    import triage.lector_dominio as LD
    from triage.chapa import Ubicacion

    frames = list(range(cuantos_frames))
    monkeypatch.setattr(LD, "ubicar",
                        lambda *a, **k: Ubicacion(ventana="V", frames=frames))
    monkeypatch.setattr(LD, "recortes",
                        lambda *a, **k: [(f, _chapa()) for f in frames])
    return LD


def test_se_leen_todos_los_recortes_y_no_se_corta_al_primer_acierto(monkeypatch):
    """CORTAR DEJABA LA CUOTA SIN USAR.

    Con 50.000 lecturas al mes, parar en la primera lectura buena no ahorra nada
    que importe y tira la votacion: la segunda opinion sobre una letra ambigua
    sale de cuantos frames coinciden.
    """
    import httpx

    LD = _monta_cadena(monkeypatch, 9)
    llamadas = []
    cuerpo = {"results": [{"plate": "ab123cx", "score": 0.99}]}

    def responder(_p):
        llamadas.append(1)
        return httpx.Response(200, json=cuerpo)

    d = LD.leer_dominio(
        imagenes={}, traza=None, api_key="x", detector=object(),
        client=httpx.Client(transport=httpx.MockTransport(responder)),
    )
    assert len(llamadas) == 9, "una llamada por recorte, sin cortar"
    assert len(d.lecturas) == 9
    assert d.texto == "AB123CX"


def test_hay_un_techo_configurable_para_una_rafaga_patologica(monkeypatch):
    import httpx

    monkeypatch.setenv("PLATE_RECOGNIZER_FRAMES", "4")
    LD = _monta_cadena(monkeypatch, 30)
    llamadas = []

    def responder(_p):
        llamadas.append(1)
        return httpx.Response(200, json={"results": []})

    LD.leer_dominio(
        imagenes={}, traza=None, api_key="x", detector=object(),
        client=httpx.Client(transport=httpx.MockTransport(responder)),
    )
    assert len(llamadas) == 4


def test_las_lecturas_conservan_el_orden_de_los_frames(monkeypatch):
    """Se leen en paralelo, pero el registro se archiva en orden de frame.

    Sin esto, dos corridas del mismo caso archivan listas distintas y comparar
    casos archivados deja de ser posible.
    """
    import httpx

    LD = _monta_cadena(monkeypatch, 6)
    LD_client = httpx.Client(
        transport=httpx.MockTransport(lambda _p: httpx.Response(200, json={"results": []}))
    )
    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(),
                        client=LD_client)
    assert [l.frame for l in d.lecturas] == [0, 1, 2, 3, 4, 5]


def test_se_pide_turno_una_vez_por_recorte(monkeypatch):
    import threading

    import httpx

    LD = _monta_cadena(monkeypatch, 7)
    candado = threading.Lock()
    turnos = []

    class LimitadorFalso:
        def esperar(self):
            with candado:
                turnos.append(1)

    LD.leer_dominio(
        imagenes={}, traza=None, api_key="x", detector=object(),
        client=httpx.Client(
            transport=httpx.MockTransport(lambda _p: httpx.Response(200, json={"results": []}))
        ),
        limitador=LimitadorFalso(),
    )
    assert len(turnos) == 7


# --- las causas de las ramas tempranas ---------------------------------------


def test_sin_detector_la_causa_no_anula():
    from triage.chapa import Detector

    d = leer_dominio_sin(detector=Detector("", "", ""))
    assert d.causa is Causa.SIN_DETECTOR
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_sin_token_la_causa_no_anula():
    d = leer_dominio_sin(api_key="")
    assert d.causa is Causa.SIN_TOKEN
    assert d.causa not in CAUSAS_QUE_ANULAN


def test_chapa_no_ubicada_es_SIN_CHAPA_y_si_anula(monkeypatch):
    """La API ni llego a correr, pero el detector MIRO todos los frames y no vio
    chapa. Eso es una afirmacion sobre la imagen, no sobre nuestra infraestructura."""
    import triage.lector_dominio as LD

    monkeypatch.setattr(LD, "ubicar", lambda *a, **k: None)
    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(),
                        client=None)
    assert d.causa is Causa.SIN_CHAPA
    assert d.causa in CAUSAS_QUE_ANULAN


def test_ventana_vacia_es_SIN_RECORTE_y_no_anula(monkeypatch):
    import triage.lector_dominio as LD
    from triage.chapa import Ubicacion

    monkeypatch.setattr(LD, "ubicar", lambda *a, **k: Ubicacion(ventana="V", frames=[1]))
    monkeypatch.setattr(LD, "recortes", lambda *a, **k: [])
    d = LD.leer_dominio(imagenes={}, traza=None, api_key="x", detector=object(),
                        client=None)
    assert d.causa is Causa.SIN_RECORTE
    assert d.causa not in CAUSAS_QUE_ANULAN
```

Agregar este ayudante arriba de esos últimos tests:

```python
def leer_dominio_sin(api_key="x", detector=object()):
    """`leer_dominio` cortando antes de tocar la red, para las ramas tempranas."""
    from triage.lector_dominio import leer_dominio

    return leer_dominio(imagenes={}, traza=None, api_key=api_key,
                        detector=detector, client=None)
```

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `uv run pytest tests/test_lector_dominio.py -v -k "recortes or techo or turno or causa or SIN_"`
Expected: FAIL — `leer_dominio` no acepta `limitador`, corta en 5, y no devuelve causas

- [ ] **Step 3: Escribir la implementación**

En `src/triage/lector_dominio.py`, agregar el import y reemplazar `INTENTOS`:

```python
import os
from concurrent.futures import ThreadPoolExecutor
```

```python
# CUANTOS RECORTES SE LEEN. Era 5, y ademas se cortaba al primer acierto.
#
# Con 50.000 lecturas al mes ese ahorro no compra nada y cuesta la votacion: la
# confirmacion de una letra ambigua sale de cuantos frames coinciden, asi que
# cortar apenas una lectura alcanza es quedarse sin el dato con el que se decide.
#
# El techo existe solo para acotar una rafaga patologica, no como politica: a ~20
# recortes por vehiculo la cuota da para unos 2.500 vehiculos mensuales.
FRAMES_POR_DEFECTO = 24

# Cuantas lecturas pueden estar en vuelo a la vez. No acelera mas alla del limite
# de tasa -el limitador serializa a 8 por segundo igual-; lo que evita es abrir 24
# sockets para que 16 se queden esperando turno.
HILOS_MAXIMOS = 8


def frames_a_leer() -> int:
    try:
        return int(os.environ.get("PLATE_RECOGNIZER_FRAMES", FRAMES_POR_DEFECTO))
    except ValueError:
        return FRAMES_POR_DEFECTO
```

Reemplazar `leer_dominio`:

```python
def leer_dominio(
    imagenes, traza, api_key: str, detector: Detector, client,
    preferido=None, limitador=None,
) -> Dominio:
    """Ubica la chapa del infractor, la lee en TODOS sus frames y decide.

    `preferido` es normalmente `foto1`, el frame del acta. Desempata entre los
    frames donde el detector vio la chapa; no manda sobre ellos.

    Las lecturas salen en paralelo porque el plan permite 8 por segundo y son
    independientes entre si: cada una es una imagen distinta de la misma chapa. El
    limitador es el que las espacia; el pool solo evita que se hagan de a una.

    Que falle la lectura nunca tumba el analisis del semaforo: el caso sale a
    revision —o se anula, segun la causa— y el operador ve el motivo.
    """
    if not detector:
        return Dominio(
            texto=None,
            motivo=(
                "falta configurar el detector de chapas (variables ROBOFLOW_*): sin "
                "el, la patente saldria de leer el frame entero y puede ser la del "
                "vehiculo de al lado"
            ),
            causa=Causa.SIN_DETECTOR,
        )
    if not api_key:
        # El chequeo vivia en `veredicto.py`. Se muda aca porque es la misma
        # condicion que la del detector —falta una credencial nuestra— y tenerlas
        # juntas es lo que hace que las dos produzcan una causa que no anula.
        return Dominio(
            texto=None,
            motivo=(
                "falta el token de PlateRecognizer (variable "
                "PLATE_RECOGNIZER_TOKEN): el overlay se leyó bien, pero no se "
                "puede reconocer la patente"
            ),
            causa=Causa.SIN_TOKEN,
        )

    ubicacion = ubicar(imagenes, traza, detector, client)
    if ubicacion is None:
        return Dominio(
            texto=None,
            motivo="el detector no ubico la chapa en ningun frame del vehiculo",
            causa=Causa.SIN_CHAPA,
        )

    trozos = recortes(
        imagenes, traza, ubicacion.ventana, ubicacion.frames, preferido
    )
    if not trozos:
        return Dominio(texto=None, motivo="la ventana de la chapa quedo vacia",
                       causa=Causa.SIN_RECORTE)

    elegidos = []
    for frame, trozo in trozos[: frames_a_leer()]:
        ok, buf = cv2.imencode(".jpg", ampliar(trozo))
        if ok:
            elegidos.append((frame, buf.tobytes()))

    if not elegidos:
        return Dominio(
            texto=None,
            motivo="no se pudo codificar el recorte de la chapa",
            ventana=ubicacion.ventana,
            causa=Causa.SIN_RECORTE,
        )

    def leer(par):
        frame, jpg = par
        return frame, leer_patente(
            jpg, api_key=api_key, client=client, limitador=limitador
        )

    # `map` conserva el orden de entrada, asi que las lecturas se archivan en orden
    # de frame aunque terminen desordenadas. Dos corridas del mismo caso tienen que
    # producir el mismo registro.
    #
    # El pool se capa en HILOS_MAXIMOS: el limitador ya serializa a 8 por segundo,
    # asi que mas hilos que eso no acelera nada y abre sockets de mas.
    hilos = min(len(elegidos), HILOS_MAXIMOS)
    with ThreadPoolExecutor(max_workers=hilos) as pool:
        intentadas = list(pool.map(leer, elegidos))

    return replace(
        decidir(intentadas),
        ventana=ubicacion.ventana,
        lecturas=lecturas_de(intentadas),
    )
```

En `src/triage/veredicto.py`, borrar el bloque que chequea el token (hoy en las líneas ~1025-1033), el que empieza con:

```python
    if not api_key:
        return con_formulario(
            _revision(
                "falta el token de PlateRecognizer (variable "
```

Se borra entero: la condición ahora la cubre `leer_dominio` con `Causa.SIN_TOKEN`, y el `if not dominio.confiable` de más abajo produce el mismo `REVISION` con el mismo texto y el mismo formulario.

- [ ] **Step 4: Escribir el test del cableado del limitador**

Éste es el punto que hace que el límite sea de la RÁFAGA. Agregar a `tests/test_veredicto.py`:

```python
def test_el_limitador_es_uno_solo_para_toda_la_rafaga(monkeypatch):
    """UN LIMITADOR POR RAFAGA, NO POR VEHICULO.

    `_acta_de` corre una vez por infractor, asi que un limitador creado adentro
    dejaria pasar 8 llamadas por segundo POR VEHICULO: con tres autos serian 24 y
    el limite del plan se pasaria justo en los casos con mas llamadas en vuelo.
    """
    import triage.veredicto as V

    vistos = []
    monkeypatch.setattr(
        V, "leer_dominio",
        lambda *a, limitador=None, **k: vistos.append(limitador) or V.Dominio(texto=None),
    )
    # Dos infractores, misma rafaga: dos llamadas a `leer_dominio`.
    # (Armar `comunes` con el ayudante que ya usa el resto de este archivo.)
    ...
    assert len(vistos) == 2
    assert vistos[0] is vistos[1] is not None, "el mismo objeto para los dos"
```

**Cómo completarlo:** este archivo ya tiene ayudantes para armar una ráfaga con
varios infractores — los usa `tests/test_multiples_cruces.py`. Reusar ese armado en
lugar de construir uno nuevo. Si resulta más simple, verificar la misma propiedad
sobre `_varias_actas` directamente: monkeypatchear `V._acta_de` para que anote el
`comunes["limitador"]` que recibe y comprobar que las dos llamadas ven el mismo
objeto.

- [ ] **Step 5: Correr el test y verificar que falla**

Run: `uv run pytest tests/test_veredicto.py -v -k limitador`
Expected: FAIL — `leer_dominio` recibe `limitador=None`

- [ ] **Step 6: Cablear el limitador desde `_analizar`**

En `src/triage/veredicto.py`, importar:

```python
from triage.cuota import limitador_del_entorno
```

En `_analizar`, al armar `comunes` (hoy alrededor de la línea 775), agregar la entrada:

```python
    comunes = dict(
        frames=frames,
        tir_por_indice=tir_por_indice,
        fases=fases,
        config=config,
        imagenes=imagenes,
        frames_url=frames_url,
        repo_camaras=repo_camaras,
        api_key=api_key,
        tamano=(ancho, alto),
        # UNO POR RAFAGA. `_acta_de` corre una vez por infractor, asi que crearlo
        # adentro dejaria pasar 8 llamadas por segundo POR VEHICULO: tres autos
        # harian 24 y el limite se pasaria justo cuando mas llamadas hay en vuelo.
        # Viaja por `comunes` porque es el unico camino que llega a los dos
        # llamadores de `_acta_de`: el de un infractor y el de varios.
        limitador=limitador_del_entorno(),
    )
```

En la firma de `_acta_de`, agregar el parámetro keyword-only al final:

```python
def _acta_de(
    elegido,
    *,
    frames,
    tir_por_indice,
    fases,
    config,
    imagenes,
    frames_url,
    repo_camaras,
    api_key,
    tamano,
    limitador=None,
) -> Veredicto:
```

Y pasarlo en la llamada a `leer_dominio`:

```python
        dominio = leer_dominio(
            imagenes,
            traza_del_caso,
            api_key=api_key,
            detector=detector_del_entorno(),
            client=client,
            preferido=ev.foto1,
            limitador=limitador,
        )
```

- [ ] **Step 7: Correr la suite entera**

Run: `uv run pytest tests/test_lector_dominio.py tests/test_veredicto.py tests/test_multiples_cruces.py -v`
Expected: PASS

- [ ] **Step 8: Commit**

```bash
git add src/triage/lector_dominio.py src/triage/veredicto.py tests/test_lector_dominio.py tests/test_veredicto.py
git commit -m "feat: se leen todos los recortes de la chapa en paralelo, con un limitador por rafaga"
```

---

## Task 5: `Decision.ANULAR` y el veredicto de un vehículo

**Files:**
- Modify: `src/triage/dominio.py`
- Modify: `src/triage/veredicto.py`
- Test: `tests/test_veredicto.py`

**Interfaces:**
- Consumes: `Causa`, `CAUSAS_QUE_ANULAN` (Task 3).
- Produces:
  - `Decision.ANULAR = "ANULAR"`.
  - `Veredicto.motivo_anulacion: str | None = None`.
  - `MOTIVO_SIN_DOMINIO = "SIN_DOMINIO"` en `triage.veredicto`.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_veredicto.py`:

```python
# --- anular la rafaga que no tiene dominio -----------------------------------


def test_la_decision_de_anular_existe_y_es_distinta_de_revision():
    from triage.dominio import Decision

    assert Decision.ANULAR.value == "ANULAR"
    assert Decision.ANULAR is not Decision.REVISION


def test_solo_las_causas_de_imagen_anulan():
    """La tabla completa, en un solo lugar, sobre la funcion que decide.

    Anular cierra un expediente sin vuelta. Que la tabla este escrita a mano en el
    test es el punto: si alguien cambia el conjunto, esto lo dice.
    """
    from triage.lector_dominio import Causa
    from triage.veredicto import decision_por_causa
    from triage.dominio import Decision

    anulan = {Causa.SIN_CHAPA, Causa.SIN_LECTURA}
    for causa in Causa:
        if causa is Causa.OK:
            continue
        esperada = Decision.ANULAR if causa in anulan else Decision.REVISION
        assert decision_por_causa(causa) is esperada, causa


def test_un_429_nunca_cierra_un_caso():
    """El modo de falla mas caro de esta funcionalidad, con nombre y apellido."""
    from triage.lector_dominio import Causa
    from triage.veredicto import decision_por_causa
    from triage.dominio import Decision

    assert decision_por_causa(Causa.SIN_CUOTA) is Decision.REVISION
```

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `uv run pytest tests/test_veredicto.py -v -k "anular or causa or 429"`
Expected: FAIL con `AttributeError: ANULAR` e `ImportError: cannot import name 'decision_por_causa'`

- [ ] **Step 3: Escribir la implementación**

En `src/triage/dominio.py`:

```python
class Decision(StrEnum):
    INFRACCION = "INFRACCION"
    NO_INFRACCION = "NO_INFRACCION"
    REVISION = "REVISION"
    # El unico desenlace que CIERRA un caso sin que lo mire una persona. Los otros
    # tres son reversibles: `Siguiente` devuelve el caso a la cola. Este aprieta
    # `Anular` en el portal, que no se deshace, asi que tiene valor propio en vez
    # de viajar escondido dentro de REVISION.
    ANULAR = "ANULAR"
```

En `src/triage/veredicto.py`, agregar el import y la función de decisión:

```python
from triage.lector_dominio import (
    CAUSAS_QUE_ANULAN, Causa, leer_dominio, lecturas_a_json,
)
```

```python
# La clave del motivo con la que viaja la anulacion. Es una clave del MOTOR, no el
# codigo del portal: el codigo (`233`) es del portal y puede renumerarse, y quien
# lo traduce es la extension, que es la que tiene el combo a la vista.
MOTIVO_SIN_DOMINIO = "SIN_DOMINIO"


def decision_por_causa(causa: Causa) -> Decision:
    """Que desenlace corresponde a cada causa de que la patente no se cargue.

    Solo las dos causas donde la API MIRO la imagen y no encontro chapa legible
    cierran el caso. Todo lo demas —sin token, sin detector, 429, error de red,
    recorte fallido, lectura floja, discrepancia— vuelve a la cola.

    Cerrar un caso por una falla nuestra escribiria en el expediente que no se veia
    la patente cuando lo que paso es que no llegamos a mirarla.
    """
    return Decision.ANULAR if causa in CAUSAS_QUE_ANULAN else Decision.REVISION
```

Agregar el campo a `Veredicto`, junto a `motivo`:

```python
    motivo: str
    # La clave del motivo de anulacion cuando `decision` es ANULAR. `None` en todo
    # otro caso. La extension la traduce al codigo del combo del portal.
    motivo_anulacion: str | None = None
```

En `_acta_de`, reemplazar la rama de la patente no confiable:

```python
    if not dominio.confiable:
        decision = decision_por_causa(dominio.causa)
        veredicto = veredicto.model_copy(
            update={
                "decision": decision,
                "motivo": dominio.motivo,
                "motivo_anulacion": (
                    MOTIVO_SIN_DOMINIO if decision is Decision.ANULAR else None
                ),
            }
        )
```

- [ ] **Step 4: Correr la suite**

Run: `uv run pytest tests/test_veredicto.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/triage/dominio.py src/triage/veredicto.py tests/test_veredicto.py
git commit -m "feat: Decision.ANULAR y la tabla de que causa cierra un caso"
```

---

## Task 6: la anulación es de la ráfaga, no del vehículo

**Files:**
- Modify: `src/triage/veredicto.py` (`_varias_actas`)
- Test: `tests/test_multiples_cruces.py`

**Interfaces:**
- Consumes: `Decision.ANULAR`, `MOTIVO_SIN_DOMINIO` (Task 5).
- Produces: `_varias_actas` devuelve `Decision.ANULAR` sólo cuando ninguna acta salió, todos los infractores fallaron con causa que anula, y `sin_juzgar == 0`.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_multiples_cruces.py`:

```python
# --- anular la rafaga entera, y solo cuando corresponde ----------------------
#
# Anular es irreversible y es del CASO, no del vehiculo. Emitir una multa y anular
# el mismo caso son cosas incompatibles: si aunque sea un acta salio, el caso se
# cierra con `Siguiente` como hasta ahora.

from triage.dominio import Decision
from triage.veredicto import MOTIVO_SIN_DOMINIO, Veredicto, _varias_actas


def _acta_falsa(decision, motivo="", motivo_anulacion=None):
    return Veredicto(decision=decision, motivo=motivo,
                     motivo_anulacion=motivo_anulacion)


def _comunes_que_devuelven(veredictos, monkeypatch):
    """Monkeypatchea `_acta_de` para que devuelva `veredictos` en orden."""
    import triage.veredicto as V

    pendientes = list(veredictos)
    monkeypatch.setattr(V, "_acta_de", lambda _c, **k: pendientes.pop(0))


def test_ninguna_acta_y_todos_sin_chapa_anula_la_rafaga(monkeypatch):
    _comunes_que_devuelven([
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
    ], monkeypatch)
    v = _varias_actas([object(), object()], comunes={})
    assert v.decision is Decision.ANULAR
    assert v.motivo_anulacion == MOTIVO_SIN_DOMINIO


def test_un_acta_emitida_impide_anular(monkeypatch):
    """EL BORDE QUE MAS CUESTA SI SALE MAL: anular tira una multa legitima."""
    _comunes_que_devuelven([
        _acta_falsa(Decision.INFRACCION, "cruzo en rojo"),
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
    ], monkeypatch)
    v = _varias_actas([object(), object()], comunes={})
    assert v.decision is not Decision.ANULAR


def test_un_fallo_por_causa_nuestra_impide_anular(monkeypatch):
    """Basta un vehiculo que no llegamos a mirar para que el caso vuelva a la cola."""
    _comunes_que_devuelven([
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
        _acta_falsa(Decision.REVISION, "429 agotado"),
    ], monkeypatch)
    v = _varias_actas([object(), object()], comunes={})
    assert v.decision is Decision.REVISION


def test_un_vehiculo_sin_TIR_impide_anular(monkeypatch):
    """No consta que cruzara en rojo, asi que no consta que no haya nada que multar."""
    _comunes_que_devuelven([
        _acta_falsa(Decision.ANULAR, "no se ubico la chapa", MOTIVO_SIN_DOMINIO),
    ], monkeypatch)
    v = _varias_actas([object()], comunes={}, sin_juzgar=1)
    assert v.decision is not Decision.ANULAR
```

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `uv run pytest tests/test_multiples_cruces.py -v -k "anular or acta_emitida or nuestra or sin_TIR"`
Expected: FAIL — `_varias_actas` nunca devuelve `ANULAR`

- [ ] **Step 3: Escribir la implementación**

En `_varias_actas`, justo después de calcular `salieron` y antes de la deduplicación por patente repetida, agregar:

```python
    # LA ANULACION ES DE LA RAFAGA, NO DEL VEHICULO.
    #
    # Tres condiciones, y hacen falta las tres:
    #
    # - Ninguna acta salio. Emitir una multa y anular el mismo caso son cosas
    #   incompatibles: si aunque sea una salio, el caso se cierra con `Siguiente`
    #   y las que faltan quedan contadas en `sin_acta`, como hasta ahora.
    # - TODOS los que cruzaron en rojo fallaron con una causa que anula. Basta uno
    #   que fallo por algo nuestro -429, sin token- para que no conste que no habia
    #   nada que multar.
    # - Nadie quedo sin juzgar. Un vehiculo cuyo TIR no se pudo leer no consta que
    #   cruzara en rojo, asi que tampoco consta que el caso este cerrado.
    if (
        not salieron
        and armadas
        and sin_juzgar == 0
        and all(a.decision is Decision.ANULAR for _c, a in armadas)
    ):
        return armadas[0][1].model_copy(
            update={
                "motivo": (
                    f"ninguno de los {len(armadas)} vehiculos que cruzaron en rojo "
                    f"tiene la patente legible: " + "; ".join(fallidas)
                ),
                "sin_acta": len(armadas),
            }
        )
```

- [ ] **Step 4: Correr la suite entera de cruces múltiples**

Run: `uv run pytest tests/test_multiples_cruces.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/triage/veredicto.py tests/test_multiples_cruces.py
git commit -m "feat: la rafaga se anula solo si ninguna acta salio y todos fallaron por la chapa"
```

---

## Task 7: el registro cuenta las anulaciones del bot

**Files:**
- Modify: `src/triage/registro.py`
- Test: `tests/test_registro.py`

**Interfaces:**
- Consumes: `Decision.ANULAR` (Task 5).
- Produces: `RECHAZADO_BOT = "RECHAZADO_BOT"` en `triage.registro`; `metricas()` mapea `"ANULAR"` → `"RECHAZADO"` y excluye `RECHAZADO_BOT` de la comparación.

**Por qué `RECHAZADO` y no un nombre nuevo:** `extension/asistente.js:1145` ya mapea `anularFotoBtn → "RECHAZADO"`. Cuando una persona anula un caso, el registro lo anota así hoy. La anulación del bot es la misma acción sobre el mismo botón, así que reusa el vocabulario en vez de inventar uno paralelo. `RECHAZADO_BOT` es exactamente lo que produce `nombreDelDesenlace("RECHAZADO", {porElBot: true})` sin tocar esa función.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `tests/test_registro.py`. `Registro.registrar_veredicto(evento_id, veredicto: Veredicto, ciego)` toma un `Veredicto` de verdad, y `metricas()` devuelve `ciegos` (los que entraron en la comparación) y `coincidencias`:

```python
# --- las anulaciones del bot -------------------------------------------------


def test_anular_equivale_a_que_una_persona_rechace(tmp_path):
    """El equivalente humano de ANULAR es RECHAZADO, el mismo de NO_INFRACCION.

    Que dos decisiones del motor mapeen al mismo desenlace humano es correcto: las
    dos significan que no se emite multa, y el portal no distingue cual de las dos
    fue. Sin el mapa, toda anulacion del motor contaria como desacuerdo con el
    operador aunque los dos hayan hecho exactamente lo mismo.
    """
    from triage.dominio import Decision
    from triage.registro import Registro
    from triage.veredicto import Veredicto

    repo = Registro(tmp_path / "r.db")
    v = Veredicto(decision=Decision.ANULAR, motivo="sin dominio",
                  motivo_anulacion="SIN_DOMINIO")
    fila = repo.registrar_veredicto(evento_id="e1", veredicto=v, ciego=True)
    repo.registrar_decision(fila, "RECHAZADO")
    assert repo.metricas()["coincidencias"] == 1


def test_lo_que_anulo_el_bot_no_cuenta_como_coincidencia(tmp_path):
    """MISMO MOTIVO QUE APROBADO_BOT: no es la opinion de una persona.

    Contar la decision que el propio bot ejecuto como si un operador la hubiera
    confirmado mide al motor contra si mismo, que es la direccion en la que los
    numeros de este proyecto ya mintieron una vez.
    """
    from triage.dominio import Decision
    from triage.registro import RECHAZADO_BOT, Registro
    from triage.veredicto import Veredicto

    repo = Registro(tmp_path / "r.db")
    v = Veredicto(decision=Decision.ANULAR, motivo="sin dominio",
                  motivo_anulacion="SIN_DOMINIO")
    fila = repo.registrar_veredicto(evento_id="e2", veredicto=v, ciego=True)
    repo.registrar_decision(fila, RECHAZADO_BOT)
    assert repo.metricas()["ciegos"] == 0, "no entra en la comparacion"
```

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `uv run pytest tests/test_registro.py -v -k "anul or rechac or bot"`
Expected: FAIL con `ImportError: cannot import name 'RECHAZADO_BOT'`

- [ ] **Step 3: Escribir la implementación**

En `src/triage/registro.py`, junto a `APROBADO_BOT` y `SALTEADO_BOT`:

```python
# El bot anulo el caso solo. `RECHAZADO` a secas es lo que ya anota el portal
# cuando una persona aprieta Anular (`DESENLACES` en `asistente.js`), asi que el
# nombre sale de `nombreDelDesenlace` sin tocar nada. Se separa del humano por lo
# mismo que APROBADO_BOT: no es la opinion de una persona sobre el veredicto, es
# el propio veredicto ejecutado, y contarlo como coincidencia mide al motor
# contra si mismo.
RECHAZADO_BOT = "RECHAZADO_BOT"
```

En `metricas`, extender el mapa y la exclusión:

```python
        equivalente = {
            "INFRACCION": "APROBADO",
            "NO_INFRACCION": "RECHAZADO",
            # No se emite multa, igual que NO_INFRACCION. El portal no distingue
            # cual de las dos decisiones del motor lo cerro.
            "ANULAR": "RECHAZADO",
        }
        with self._conexion() as con:
            filas = con.execute(
                "SELECT decision, decision_humana FROM eventos "
                "WHERE ciego = 1 AND decision_humana IS NOT NULL "
                "AND decision_humana NOT IN (?, ?, ?, ?, ?)",
                (SALTEADO, SALTEADO_BOT, APROBADO_BOT, APROBADO_PARCIAL_BOT,
                 RECHAZADO_BOT),
            ).fetchall()
```

- [ ] **Step 4: Correr la suite del registro**

Run: `uv run pytest tests/test_registro.py -v`
Expected: PASS

- [ ] **Step 5: Commit**

```bash
git add src/triage/registro.py tests/test_registro.py
git commit -m "feat: el registro cuenta las anulaciones y separa las del bot"
```

---

## Task 8: la extensión aprieta Anular con el motivo 233

**Files:**
- Modify: `extension/asistente.js`
- Test: `extension/asistente.test.js`

**Interfaces:**
- Consumes: `veredicto.decision === "ANULAR"` y `veredicto.motivo_anulacion === "SIN_DOMINIO"` (Task 5).
- Produces:
  - `MOTIVOS_DE_ANULACION` — tabla `clave → {codigo, raiz}`.
  - `anularPorMotivo(clave, intentos = 30) -> Promise<boolean>`.
  - `anularPorRepetida()` se conserva como envoltorio (`anularPorMotivo("REPETIDA")`) porque ya tiene tests y llamadores.
  - `desenlaceDelBot` devuelve `"ANULAR"`.
  - Los tres nombres nuevos se agregan al `module.exports`.

- [ ] **Step 1: Escribir los tests que fallan**

Agregar a `extension/asistente.test.js`:

Los ayudantes ya existen en el archivo y **`MOTIVOS` ya trae el `["233", "Sin dominio u obstruido"]` copiado del portal** (línea ~654). Se reusan tal cual: `portalDeAnulacion({pares, demoraEnAbrir, conAceptar})` devuelve `{doc, apretados, select, marco}`, y `conDocAsync(doc, fn)` corre algo async con ese `document`.

```js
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
```

Agregar `anularPorMotivo`, `opcionDeMotivo` y `MOTIVOS_DE_ANULACION` al `require` del principio del archivo.

- [ ] **Step 2: Correr los tests y verificar que fallan**

Run: `node --test extension/asistente.test.js`
Expected: FAIL — `anularPorMotivo is not a function`

- [ ] **Step 3: Escribir la implementación**

En `extension/asistente.js`, reemplazar la constante del motivo por la tabla:

```js
/** El botón que anula el caso. */
const ID_ANULAR = "anularFotoBtn"

/**
 * Los motivos de anulación del portal que el bot sabe usar.
 *
 * `codigo` es lo que viaja al servidor; `raiz` es la parte estable del texto que
 * el operador lee. Se busca por código y SE CONFIRMA POR TEXTO: si el portal
 * renumera los motivos, anular con el código equivocado archiva el caso con una
 * razón falsa y eso queda escrito en el expediente. Recién si el código no dice lo
 * que esperamos se cae al texto.
 *
 * Las raíces son cortas a propósito. El portal dice "infracción repetida" en el
 * aviso y "Secuencia Repetida" en la lista, y la redacción del medio no es algo
 * sobre lo que valga la pena apostar.
 *
 * Combo real del portal, leído el 22/08: 100 Sin Movimiento, 101 Giro Permitido,
 * 102 Semáforo en verde, 103 Secuencia Repetida, 233 Sin dominio u obstruido,
 * 234 Invasión de Senda Peatonal, 235 Dominio Extranjero, 236 Vehículos
 * Oficiales, 237 Motos, 238 Fuera de horario, 239 Condición climática, 240 Fuera
 * de foco, 241 Poda pendiente, 242 Vehículos adelantados.
 */
const MOTIVOS_DE_ANULACION = {
  REPETIDA: { codigo: "103", raiz: /repetid/i },
  SIN_DOMINIO: { codigo: "233", raiz: /sin\s*dominio|obstru/i },
}
```

Generalizar el buscador de opción:

```js
/**
 * La opción del combo que corresponde a `clave`, o `null`.
 *
 * Por VALOR primero y confirmando por TEXTO, por lo que dice
 * `MOTIVOS_DE_ANULACION`.
 */
function opcionDeMotivo(select, clave) {
  const motivo = MOTIVOS_DE_ANULACION[clave]
  if (!motivo) return null
  const opciones = Array.from(select.options || [])
  const porCodigo = opciones.find((o) => o.value === motivo.codigo)
  if (porCodigo && motivo.raiz.test(porCodigo.textContent)) return porCodigo
  return opciones.find((o) => motivo.raiz.test(o.textContent)) || null
}
```

Renombrar `anularPorRepetida` a `anularPorMotivo(clave, intentos = 30)`, cambiando la única línea que elige el motivo:

```js
      const motivo = select && opcionDeMotivo(select, clave)
```

y dejar el envoltorio:

```js
/** Anula por secuencia repetida. Lo aprieta el flujo del aviso del portal. */
async function anularPorRepetida(intentos = 30) {
  return anularPorMotivo("REPETIDA", intentos)
}
```

En `desenlaceDelBot`, agregar la rama antes del `return` final:

```js
  // ANULAR NO ENTRA EN `SE_SALTEAN_SOLAS`. Saltear difiere; anular cierra. Es el
  // único desenlace del bot que no se puede deshacer, así que se nombra aparte en
  // vez de compartir el conjunto con los reversibles.
  if (decision === "ANULAR") return "ANULAR"
  return SE_SALTEAN_SOLAS.has(decision) ? "SALTEAR" : null
```

En `decidirSolo`, agregar el despacho:

```js
    if (que === "APROBAR") await aprobarSolo()
    else if (que === "SALTEAR") await saltearSolo()
    else if (que === "ANULAR") await anularSolo()
```

Y la función que lo ejecuta, más el ayudante que la anota:

```js
/**
 * Anota un desenlace que el bot produjo sin apretar un botón de `DESENLACES`.
 *
 * El registro normal cuelga del interceptor de clics: aprieta `#aprobarBtn`, el
 * interceptor lo traduce por `DESENLACES` y `nombreDelDesenlace` le pone el
 * sufijo `_BOT`. La anulación no puede usar ese camino: el clic en `#anularFotoBtn`
 * ocurre ANTES de saber si el motivo estaba en el combo, así que anotar ahí
 * registraría `RECHAZADO_BOT` en un caso que después terminó en `Siguiente`.
 * Se anota acá, cuando ya salió.
 */
function anotarComoBot(desenlace) {
  decidiendoSolo = true
  try {
    registrarDesenlace(desenlace)
  } finally {
    decidiendoSolo = false
  }
}

/**
 * Anula el caso con el motivo que dio el motor, y saltea si no pudo.
 *
 * `anularPorMotivo` devuelve `false` cuando falta el botón, el diálogo o la
 * opción. Ahí NO se improvisa: se cae en `Siguiente`, que devuelve el caso a la
 * cola. Que la anulación no salga es recuperable; anular con el motivo equivocado
 * no.
 *
 * `RECHAZADO` y no un nombre nuevo: es lo que `DESENLACES` ya anota cuando una
 * persona aprieta ese mismo botón. `anotarComoBot` le pone el `_BOT`.
 */
async function anularSolo() {
  const clave = (estado && estado.veredicto && estado.veredicto.motivo_anulacion) || null
  const anulo = clave ? await anularPorMotivo(clave) : false
  if (anulo) {
    anotarComoBot("RECHAZADO")
    return
  }
  sumarAlResultado("No pude anularla por sin dominio. Le doy Siguiente.")
  pintar()
  await saltearSolo()
}
```

Agregar al `module.exports`: `MOTIVOS_DE_ANULACION`, `opcionDeMotivo`, `anularPorMotivo`.

- [ ] **Step 4: Correr los tests de la extensión**

Run: `node --test extension/asistente.test.js`
Expected: PASS, incluidos los tests viejos de `anularPorRepetida`

- [ ] **Step 5: Correr TODA la suite, Python y extension**

Run: `uv run pytest -q` y `node --test extension/asistente.test.js`
Expected: PASS las dos

- [ ] **Step 6: Commit**

```bash
git add extension/asistente.js extension/asistente.test.js
git commit -m "feat: el bot anula con el motivo 233 cuando el motor no pudo leer ninguna patente"
```

---

## Verificación final

- [ ] `uv run pytest -q` — verde
- [ ] `node --test extension/asistente.test.js` — verde
- [ ] `grep -rn "INTENTOS" src/ tests/` — no queda ninguna referencia a la constante borrada
- [ ] Ninguna causa distinta de `SIN_CHAPA` y `SIN_LECTURA` produce `Decision.ANULAR` (lo cubre `test_solo_las_causas_de_imagen_anulan`)
