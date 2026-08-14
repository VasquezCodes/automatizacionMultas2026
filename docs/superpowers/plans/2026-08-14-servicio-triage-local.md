# Servicio local de triage — Plan de implementación

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Un servicio local que, dada la lista de URLs de una ráfaga, devuelve un veredicto de infracción con los cuatro frames de evidencia y la patente.

**Architecture:** Servicio Python con FastAPI en `localhost`. No sabe nada del sitio web: recibe URLs, descarga, analiza y responde. La lógica legalmente crítica —selección de evidencia— es una función pura sobre enteros, testeada sin imágenes. La visión (lectura de TIR por template matching, detección de cruce con YOLO+ByteTrack) alimenta esa función con los números que necesita.

**Tech Stack:** Python 3.11+, uv, pytest, OpenCV, NumPy, Ultralytics YOLO11, supervision, FastAPI, httpx, Pydantic, SQLite (stdlib).

**Spec:** `docs/superpowers/specs/2026-08-14-triage-multas-rojo-design.md`

## Global Constraints

- **Invariante duro:** los cuatro frames de evidencia (`foto1`, `foto2`, `fotoVideoDesde`, `fotoVideoHasta`) deben tener TIR > 0. Se verifica antes de emitir. Si alguno falla → `REVISION`.
- **Todo error termina en `REVISION`.** Nunca en un veredicto por defecto. Ninguna excepción se traga en silencio.
- **El TIR es la fuente primaria.** Prohibido decidir por color del semáforo — ya se midió y falla por blooming y submuestreo de croma.
- **El veredicto usa `C_inicio`** (el frente del vehículo pasa la línea), no `C_fin`. Favorece al conductor en casos marginales.
- **Se guardan bytes, nunca URLs.** Los SAS tokens vencen en horas.
- **La lectura de patente NO está sujeta al invariante de rojo.** Puede usar cualquier frame.
- Español para nombres de dominio (`veredicto`, `rafaga`, `cruce`), inglés para términos técnicos estándar.

---

## Estructura de archivos

| Archivo | Responsabilidad |
|---|---|
| `src/triage/dominio.py` | Tipos del dominio: enums, `Frame`, `Cruce`, `Visibilidad`, `Veredicto` |
| `src/triage/evidencia.py` | Selección de los cuatro frames. Función pura. **Núcleo legal.** |
| `src/triage/rafaga.py` | Parseo de URLs: índice de frame, letra de cámara, descarte multi-carril |
| `src/triage/descarga.py` | Descarga de frames, distinción de SAS vencido vs. inexistente |
| `src/triage/overlay/localizar.py` | Encontrar el bloque de texto del TIR en la imagen |
| `src/triage/overlay/digitos.py` | Template matching de dígitos |
| `src/triage/overlay/lector.py` | API pública: imagen → TIR |
| `src/triage/camaras.py` | Config por cámara en JSON, lookup y calibración |
| `src/triage/vehiculos.py` | YOLO + ByteTrack → trazas de vehículos |
| `src/triage/cruce.py` | Trazas + línea → `C_inicio`, `C_fin`, `V_completo`, `V_parcial` |
| `src/triage/patente.py` | Cliente de PlateRecognizer |
| `src/triage/veredicto.py` | Orquestación: ensambla todo y aplica el invariante |
| `src/triage/registro.py` | Persistencia SQLite de eventos y decisiones |
| `src/triage/api.py` | Endpoint FastAPI |

---

## Task 1: Fixtures de una ráfaga real

**Esta tarea no escribe código.** Ya no es un portón: un técnico de la cámara confirmó
que TIR es *time in red*, así que la hipótesis central del diseño está validada por la
fuente. Lo que queda es (a) juntar los frames que van a servir de verdad de referencia
para los tests del lector de TIR, y (b) una verificación menor —que el contador valga 0.0
durante el amarillo, que es lo que hace posible el balde de descarte.

Las tareas 2 a 6 y 9 a 15 no dependen de esta. Las tareas 7 y 8 —lectura de overlay— sí:
sus tests se validan contra el manifest que sale de acá.

**Files:**
- Create: `fixtures/rafaga-01/` (frames descargados)
- Create: `fixtures/rafaga-01/manifest.json`
- Create: `docs/superpowers/specs/2026-08-14-validacion-tir.md`

- [ ] **Step 1: Descargar una ráfaga completa**

Abrir un evento en el sitio y guardar todos los frames. La extensión existente ya tiene el atajo: `Alt+D` guarda la imagen activa en `dataset/`. Recorrer la ráfaga frame por frame guardando cada uno.

Copiar los archivos a `fixtures/rafaga-01/` conservando el nombre original.

- [ ] **Step 2: Tabular a mano**

Abrir cada frame y anotar en una tabla:

| Frame | TIR leído | ¿Semáforo? | ¿El vehículo pasó la línea? |
|---|---|---|---|

- [ ] **Step 3: Verificar el comportamiento en amarillo**

Lo único que queda por comprobar: **que el TIR valga 0.0 en los frames en amarillo**. De
eso depende poder distinguir un cruce en amarillo de uno en rojo, que es el balde de
descarte entero.

- Si arranca en 0.0, se mantiene unos frames y después sube → todo en orden.
- Si nunca vale 0.0 y arranca directamente en un valor positivo, puede ser simplemente
  que esta ráfaga empiece con el rojo ya iniciado. Repetir con otra ráfaga antes de
  sacar conclusiones.
- Si el TIR es constante a lo largo de toda la ráfaga → DETENER y volver a diseño, aunque
  el técnico haya confirmado la semántica: significaría que el valor es del evento y no
  del frame, y la regla de decisión no se puede aplicar.

- [ ] **Step 4: Relevar los datos que el spec dejó abiertos**

Anotar en el documento de validación:

- Resolución de las imágenes (¿coincide entre cámaras distintas?)
- Estructura de la URL: ¿identifica localidad y cámara en la ruta?
- ¿El nombre de archivo trae un recuadro tipo `X1229_Y1191_W819_H409`? Si lo trae, verificar contra la imagen si marca al vehículo infractor. **Si lo marca, la detección de patente se resuelve sin YOLO.**
- Coordenadas aproximadas del bloque de overlay superior izquierdo.

- [ ] **Step 5: Escribir el manifest**

```json
{
  "rafaga": "rafaga-01",
  "resolucion": [2560, 1440],
  "camara": "A",
  "frames": [
    { "archivo": "...f00.jpg", "indice": 0, "tir": 0.0, "semaforo": "AMARILLO", "cruzo": false },
    { "archivo": "...f01.jpg", "indice": 1, "tir": 0.0, "semaforo": "AMARILLO", "cruzo": false }
  ]
}
```

Este manifest es la fuente de verdad de los tests del lector de TIR. Los valores los puso un humano mirando las imágenes.

- [ ] **Step 6: Registrar el resultado**

Escribir `docs/superpowers/specs/2026-08-14-validacion-tir.md` con la tabla, el desenlace y los datos relevados. Si el desenlace fue el 3, detener el plan y volver a brainstorming.

---

## Task 2: Bootstrap del proyecto

**Files:**
- Create: `pyproject.toml`, `.gitignore`, `src/triage/__init__.py`, `tests/__init__.py`, `tests/test_bootstrap.py`

**Interfaces:**
- Produces: paquete `triage` importable, `pytest` funcionando.

- [ ] **Step 1: Verificar el repo**

Ya es un repositorio git con remoto en `https://github.com/VasquezCodes/automatizacionMultas2026.git`, rama `master`. No hace falta `git init`.

```bash
git -C /d/automatizacionMultas2026 status --short
```

- [ ] **Step 2: Instalar uv y crear el entorno**

```bash
powershell -c "irm https://astral.sh/uv/install.ps1 | iex"
uv python install 3.11
uv venv
```

- [ ] **Step 3: Escribir pyproject.toml**

```toml
[project]
name = "triage-multas"
version = "0.1.0"
requires-python = ">=3.11"
dependencies = [
    "opencv-python-headless>=4.10",
    "numpy>=1.26",
    "httpx>=0.27",
    "pydantic>=2.7",
    "fastapi>=0.110",
    "uvicorn>=0.29",
    "ultralytics>=8.3",
    "supervision>=0.22",
]

[project.optional-dependencies]
dev = ["pytest>=8.0", "pytest-cov>=5.0"]

[tool.pytest.ini_options]
testpaths = ["tests"]
pythonpath = ["src"]
```

- [ ] **Step 4: Escribir .gitignore**

```
.venv/
__pycache__/
*.pyc
fixtures/**/*.jpg
registro.db
*.pt
```

Los frames no se versionan: pesan y tienen patentes. El manifest sí.

- [ ] **Step 5: Test de humo**

```python
# tests/test_bootstrap.py
def test_paquete_importable():
    import triage
    assert triage is not None
```

- [ ] **Step 6: Instalar y correr**

```bash
uv pip install -e ".[dev]"
uv run pytest tests/test_bootstrap.py -v
```

Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add pyproject.toml .gitignore src/ tests/
git commit -m "chore: bootstrap del proyecto Python"
```

---

## Task 3: Tipos del dominio

**Files:**
- Create: `src/triage/dominio.py`, `tests/test_dominio.py`

**Interfaces:**
- Produces:
  - `Decision` (StrEnum): `INFRACCION`, `NO_INFRACCION`, `REVISION`
  - `EstadoSemaforo` (StrEnum): `ROJO`, `AMARILLO`, `ND`
  - `CalidadFoto1` (StrEnum): `COMPLETO`, `PARCIAL`
  - `Frame(indice: int, tir: float)`
  - `Cruce(c_inicio: int, c_fin: int)`
  - `Visibilidad(v_completo: int | None, v_parcial: int | None)`
  - `Evidencia(foto1, foto2, video_desde, video_hasta, calidad_foto1)`

- [ ] **Step 1: Escribir el test**

```python
# tests/test_dominio.py
from triage.dominio import Decision, Frame, Cruce, Visibilidad


def test_frame_es_inmutable():
    f = Frame(indice=3, tir=1.4)
    assert f.indice == 3
    assert f.tir == 1.4


def test_cruce_rechaza_fin_anterior_a_inicio():
    import pytest
    with pytest.raises(ValueError):
        Cruce(c_inicio=5, c_fin=3)


def test_visibilidad_admite_ambos_none():
    v = Visibilidad(v_completo=None, v_parcial=None)
    assert v.v_completo is None


def test_decision_tiene_los_tres_valores():
    assert {d.value for d in Decision} == {"INFRACCION", "NO_INFRACCION", "REVISION"}
```

- [ ] **Step 2: Correr y verificar que falla**

Run: `uv run pytest tests/test_dominio.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'triage.dominio'`

- [ ] **Step 3: Implementar**

```python
# src/triage/dominio.py
from dataclasses import dataclass
from enum import StrEnum


class Decision(StrEnum):
    INFRACCION = "INFRACCION"
    NO_INFRACCION = "NO_INFRACCION"
    REVISION = "REVISION"


class EstadoSemaforo(StrEnum):
    ROJO = "ROJO"
    AMARILLO = "AMARILLO"
    ND = "ND"


class CalidadFoto1(StrEnum):
    COMPLETO = "COMPLETO"
    PARCIAL = "PARCIAL"


@dataclass(frozen=True)
class Frame:
    """Un frame de la ráfaga con su TIR leído del overlay."""
    indice: int
    tir: float


@dataclass(frozen=True)
class Cruce:
    """Los dos umbrales del cruce.

    c_inicio: el frente del vehículo pasa la línea. Instante de la infracción.
    c_fin: el vehículo terminó de pasar la línea.
    """
    c_inicio: int
    c_fin: int

    def __post_init__(self) -> None:
        if self.c_fin < self.c_inicio:
            raise ValueError(
                f"c_fin ({self.c_fin}) no puede ser anterior a c_inicio ({self.c_inicio})"
            )


@dataclass(frozen=True)
class Visibilidad:
    """Primeros frames en que el vehículo infractor es utilizable."""
    v_completo: int | None
    v_parcial: int | None


@dataclass(frozen=True)
class Evidencia:
    """Los cuatro frames que van al formulario."""
    foto1: int
    foto2: int
    video_desde: int
    video_hasta: int
    calidad_foto1: CalidadFoto1
```

- [ ] **Step 4: Correr y verificar que pasa**

Run: `uv run pytest tests/test_dominio.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/dominio.py tests/test_dominio.py
git commit -m "feat: tipos del dominio de triage"
```

---

## Task 4: Selección de evidencia — el núcleo legal

Es la pieza más importante del sistema y no necesita una sola imagen: es aritmética sobre enteros. Todos los casos límite del spec se cubren acá.

**Files:**
- Create: `src/triage/evidencia.py`, `tests/test_evidencia.py`

**Interfaces:**
- Consumes: `Frame`, `Cruce`, `Visibilidad`, `Evidencia`, `Decision`, `CalidadFoto1` de `triage.dominio`
- Produces: `ResultadoEvidencia(decision, motivo, evidencia)` y
  `seleccionar_evidencia(frames, cruce, visibilidad, margen_acta, margen_video) -> ResultadoEvidencia`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_evidencia.py
import pytest

from triage.dominio import CalidadFoto1, Cruce, Decision, Frame, Visibilidad
from triage.evidencia import seleccionar_evidencia


def rafaga(tirs: list[float]) -> list[Frame]:
    """Construye una ráfaga a partir de la lista de TIR por índice."""
    return [Frame(indice=i, tir=t) for i, t in enumerate(tirs)]


# Ráfaga tipo: 4 frames en amarillo (TIR 0.0), después el rojo arranca.
AMARILLO_LUEGO_ROJO = rafaga([0.0, 0.0, 0.0, 0.0, 0.2, 0.4, 0.6, 0.8, 1.0, 1.2, 1.4, 1.6])
# R = 4


def test_cruce_en_amarillo_no_es_infraccion():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=2, c_fin=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
    )
    assert r.decision is Decision.NO_INFRACCION
    assert "amarillo" in r.motivo.lower()
    assert r.evidencia is None


def test_caso_limpio_elige_los_cuatro_frames():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=2,
    )
    assert r.decision is Decision.INFRACCION
    # video_desde = R = 4 (solo restricción de rojo)
    assert r.evidencia.video_desde == 4
    # foto1 = max(R=4, v_completo=0) = 4, y 4 < c_fin=7
    assert r.evidencia.foto1 == 4
    # foto2 = c_fin + margen_acta = 9
    assert r.evidencia.foto2 == 9
    # video_hasta = foto2 + margen_video = 11
    assert r.evidencia.video_hasta == 11
    assert r.evidencia.calidad_foto1 is CalidadFoto1.COMPLETO


def test_vehiculo_que_aparece_despues_del_rojo_corre_foto1():
    """V manda sobre R cuando el auto entra en escena con el rojo ya puesto."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=8, c_fin=8),
        visibilidad=Visibilidad(v_completo=6, v_parcial=5),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.video_desde == 4   # el video sí puede arrancar en R
    assert r.evidencia.foto1 == 6         # el acta no: espera al vehículo
    assert r.evidencia.calidad_foto1 is CalidadFoto1.COMPLETO


def test_cae_a_parcial_cuando_el_completo_llega_tarde():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=6),
        visibilidad=Visibilidad(v_completo=9, v_parcial=5),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.foto1 == 5
    assert r.evidencia.calidad_foto1 is CalidadFoto1.PARCIAL


def test_sin_frame_valido_para_el_acta_va_a_revision():
    """Cruzó justo al arrancar el rojo: no hay frame con rojo y auto sin cruzar."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=4, c_fin=4),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION


def test_rafaga_sin_fase_roja_va_a_revision():
    r = seleccionar_evidencia(
        frames=rafaga([0.0, 0.0, 0.0]),
        cruce=Cruce(c_inicio=1, c_fin=2),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION
    assert "roj" in r.motivo.lower()


def test_vehiculo_que_no_cruza_no_es_infraccion():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=None,
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.NO_INFRACCION


def test_foto2_fuera_de_la_rafaga_va_a_revision():
    """La ráfaga termina antes de mostrar al vehículo despejando la intersección."""
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=10, c_fin=11),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=3,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION


def test_video_hasta_se_acota_al_ultimo_frame():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=2,
        margen_video=50,
    )
    assert r.decision is Decision.INFRACCION
    assert r.evidencia.video_hasta == 11  # último índice de la ráfaga


def test_invariante_de_rojo_se_verifica_en_los_cuatro():
    """Un TIR que vuelve a 0 en medio de la ráfaga invalida la evidencia."""
    frames = rafaga([0.0, 0.0, 0.5, 1.0, 0.0, 2.0, 2.5, 3.0])
    r = seleccionar_evidencia(
        frames=frames,
        cruce=Cruce(c_inicio=3, c_fin=3),
        visibilidad=Visibilidad(v_completo=0, v_parcial=0),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION
    assert "rojo" in r.motivo.lower()


def test_sin_visibilidad_alguna_va_a_revision():
    r = seleccionar_evidencia(
        frames=AMARILLO_LUEGO_ROJO,
        cruce=Cruce(c_inicio=6, c_fin=7),
        visibilidad=Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=1,
        margen_video=1,
    )
    assert r.decision is Decision.REVISION
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_evidencia.py -v`
Expected: FAIL con `ModuleNotFoundError: No module named 'triage.evidencia'`

- [ ] **Step 3: Implementar**

```python
# src/triage/evidencia.py
"""Selección de los cuatro frames de evidencia.

Función pura sobre enteros. Es la pieza legalmente crítica del sistema y por eso
está separada de toda la visión: se testea completa sin una sola imagen.

Regla (ver spec §6):

    veredicto:  C_inicio < R  →  NO_INFRACCION (cruzó en amarillo)
                C_inicio ≥ R  →  INFRACCION

    video_desde = R                     ← solo restricción de rojo
    foto1       = max(R, V_completo)    si existe y < C_fin
                = max(R, V_parcial)     si no
                = REVISION              si tampoco
    foto2       = C_fin + margen_acta
    video_hasta = foto2 + margen_video, acotado al último frame
"""

from dataclasses import dataclass

from triage.dominio import (
    CalidadFoto1,
    Cruce,
    Decision,
    Evidencia,
    Frame,
    Visibilidad,
)


@dataclass(frozen=True)
class ResultadoEvidencia:
    decision: Decision
    motivo: str
    evidencia: Evidencia | None = None


def _primer_frame_rojo(frames: list[Frame]) -> int | None:
    """R: el primer frame con la fase roja ya iniciada."""
    rojos = [f.indice for f in frames if f.tir > 0]
    return min(rojos) if rojos else None


def _piso_acta(
    r: int, visibilidad: Visibilidad, c_fin: int
) -> tuple[int, CalidadFoto1] | None:
    """El frame más atrás que sirve para el acta: rojo + vehículo utilizable.

    Prefiere el vehículo entero en cuadro; cae a parcial si el completo llega
    demasiado tarde. Devuelve None si ninguno de los dos sirve.
    """
    candidatos = [
        (visibilidad.v_completo, CalidadFoto1.COMPLETO),
        (visibilidad.v_parcial, CalidadFoto1.PARCIAL),
    ]
    for v, calidad in candidatos:
        if v is None:
            continue
        piso = max(r, v)
        if piso < c_fin:
            return piso, calidad
    return None


def seleccionar_evidencia(
    frames: list[Frame],
    cruce: Cruce | None,
    visibilidad: Visibilidad,
    margen_acta: int,
    margen_video: int,
) -> ResultadoEvidencia:
    if not frames:
        return ResultadoEvidencia(Decision.REVISION, "ráfaga vacía")

    tir_por_indice = {f.indice: f.tir for f in frames}
    ultimo = max(tir_por_indice)

    r = _primer_frame_rojo(frames)
    if r is None:
        return ResultadoEvidencia(
            Decision.REVISION, "la ráfaga no contiene ningún frame con la fase roja iniciada"
        )

    if cruce is None:
        return ResultadoEvidencia(
            Decision.NO_INFRACCION, "el vehículo no cruza la línea de detención"
        )

    if cruce.c_inicio < r:
        return ResultadoEvidencia(
            Decision.NO_INFRACCION,
            f"cruzó en amarillo: el frente pasó la línea en el frame {cruce.c_inicio}, "
            f"antes de que arrancara el rojo (frame {r})",
        )

    piso = _piso_acta(r, visibilidad, cruce.c_fin)
    if piso is None:
        return ResultadoEvidencia(
            Decision.REVISION,
            "no existe ningún frame con el rojo iniciado y el vehículo visible "
            "antes de que termine de cruzar",
        )
    foto1, calidad = piso

    foto2 = cruce.c_fin + margen_acta
    if foto2 > ultimo:
        return ResultadoEvidencia(
            Decision.REVISION,
            f"la ráfaga termina en el frame {ultimo}, antes de mostrar al vehículo "
            f"habiendo despejado la intersección (haría falta el frame {foto2})",
        )

    video_desde = r
    video_hasta = min(foto2 + margen_video, ultimo)

    seleccionados = {
        "foto1": foto1,
        "foto2": foto2,
        "fotoVideoDesde": video_desde,
        "fotoVideoHasta": video_hasta,
    }
    sin_rojo = [
        f"{campo} (frame {idx}, TIR {tir_por_indice.get(idx)})"
        for campo, idx in seleccionados.items()
        if tir_por_indice.get(idx, 0.0) <= 0
    ]
    if sin_rojo:
        return ResultadoEvidencia(
            Decision.REVISION,
            "violación del invariante de rojo en: " + ", ".join(sin_rojo),
        )

    return ResultadoEvidencia(
        Decision.INFRACCION,
        f"cruzó con el rojo iniciado hace {tir_por_indice[cruce.c_inicio]:.1f}s",
        Evidencia(
            foto1=foto1,
            foto2=foto2,
            video_desde=video_desde,
            video_hasta=video_hasta,
            calidad_foto1=calidad,
        ),
    )
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_evidencia.py -v`
Expected: PASS (11 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/evidencia.py tests/test_evidencia.py
git commit -m "feat: selección de evidencia bajo invariante de rojo"
```

---

## Task 5: Parseo de ráfaga y descarte multi-carril

**Files:**
- Create: `src/triage/rafaga.py`, `tests/test_rafaga.py`

**Interfaces:**
- Produces:
  - `FrameURL(url: str, indice: int, camara: str | None)`
  - `parsear_frame(url: str) -> FrameURL | None`
  - `parsear_rafaga(urls: list[str]) -> list[FrameURL]` — ordenada por índice
  - `es_multicarril(frames: list[FrameURL]) -> bool`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_rafaga.py
from triage.rafaga import es_multicarril, parsear_frame, parsear_rafaga

BASE = "https://storage.example.net/media/DATA/rawson/11/202606/W15"


def test_extrae_indice_y_camara():
    f = parsear_frame(f"{BASE}_025B.jpg?sig=abc&se=2026-01-01T00%3A00%3A00Z")
    assert f.indice == 25
    assert f.camara == "B"


def test_extrae_indice_sin_camara():
    f = parsear_frame(f"{BASE}_012.jpg")
    assert f.indice == 12
    assert f.camara is None


def test_url_sin_patron_devuelve_none():
    assert parsear_frame("https://storage.example.net/logo.png") is None


def test_rafaga_queda_ordenada_por_indice():
    urls = [f"{BASE}_003A.jpg", f"{BASE}_001A.jpg", f"{BASE}_002A.jpg"]
    assert [f.indice for f in parsear_rafaga(urls)] == [1, 2, 3]


def test_rafaga_descarta_urls_no_parseables():
    urls = [f"{BASE}_001A.jpg", "https://storage.example.net/logo.png"]
    assert len(parsear_rafaga(urls)) == 1


def test_detecta_multicarril():
    frames = parsear_rafaga([f"{BASE}_001A.jpg", f"{BASE}_002B.jpg"])
    assert es_multicarril(frames) is True


def test_un_solo_carril_no_es_multicarril():
    frames = parsear_rafaga([f"{BASE}_001A.jpg", f"{BASE}_002A.jpg"])
    assert es_multicarril(frames) is False


def test_sin_letra_de_camara_no_es_multicarril():
    frames = parsear_rafaga([f"{BASE}_001.jpg", f"{BASE}_002.jpg"])
    assert es_multicarril(frames) is False
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_rafaga.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/rafaga.py
"""Parseo de las URLs de una ráfaga.

El índice de frame y la letra de carril vienen en el nombre del archivo
(`..._025B.jpg`). El descarte multi-carril sale de acá sin tocar una imagen.
"""

import re
from dataclasses import dataclass

PATRON_FRAME = re.compile(r"_(\d+)([A-Z])?\.jpg(?:\?|$)", re.IGNORECASE)


@dataclass(frozen=True)
class FrameURL:
    url: str
    indice: int
    camara: str | None


def parsear_frame(url: str) -> FrameURL | None:
    m = PATRON_FRAME.search(url)
    if m is None:
        return None
    camara = m.group(2).upper() if m.group(2) else None
    return FrameURL(url=url, indice=int(m.group(1)), camara=camara)


def parsear_rafaga(urls: list[str]) -> list[FrameURL]:
    frames = [f for f in (parsear_frame(u) for u in urls) if f is not None]
    return sorted(frames, key=lambda f: f.indice)


def es_multicarril(frames: list[FrameURL]) -> bool:
    """True si la ráfaga mezcla frames de más de un carril.

    Estos casos van directo a revisión manual: el spec los excluye del análisis.
    """
    camaras = {f.camara for f in frames if f.camara is not None}
    return len(camaras) > 1
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_rafaga.py -v`
Expected: PASS (8 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/rafaga.py tests/test_rafaga.py
git commit -m "feat: parseo de ráfaga y descarte multi-carril"
```

---

## Task 6: Descarga de frames

**Files:**
- Create: `src/triage/descarga.py`, `tests/test_descarga.py`

**Interfaces:**
- Produces:
  - `SASVencido(Exception)`, `FrameNoDisponible(Exception)`
  - `sas_vencido(url: str, ahora: datetime | None = None) -> bool`
  - `descargar(url: str, client: httpx.Client) -> bytes`
  - `descargar_rafaga(frames: list[FrameURL]) -> dict[int, bytes]`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_descarga.py
from datetime import UTC, datetime

import httpx
import pytest

from triage.descarga import (
    FrameNoDisponible,
    SASVencido,
    descargar,
    sas_vencido,
)

URL_VENCIDA = "https://s.example.net/x_001A.jpg?se=2020-01-01T00%3A00%3A00Z&sig=abc"
URL_VIGENTE = "https://s.example.net/x_001A.jpg?se=2030-01-01T00%3A00%3A00Z&sig=abc"


def test_detecta_sas_vencido():
    assert sas_vencido(URL_VENCIDA) is True


def test_detecta_sas_vigente():
    assert sas_vencido(URL_VIGENTE) is False


def test_url_sin_se_no_se_considera_vencida():
    assert sas_vencido("https://s.example.net/x_001A.jpg") is False


def test_descarga_falla_temprano_si_el_sas_vencio():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(200)))
    with pytest.raises(SASVencido):
        descargar(URL_VENCIDA, client)


def test_descarga_devuelve_bytes():
    def handler(request):
        return httpx.Response(200, content=b"\xff\xd8\xff-jpeg")

    client = httpx.Client(transport=httpx.MockTransport(handler))
    assert descargar(URL_VIGENTE, client) == b"\xff\xd8\xff-jpeg"


def test_404_con_sas_vigente_es_frame_no_disponible():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(404)))
    with pytest.raises(FrameNoDisponible):
        descargar(URL_VIGENTE, client)
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_descarga.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/descarga.py
"""Descarga de frames desde Azure Blob Storage.

Los SAS tokens vencen en horas. Un 404 puede significar "el token venció" o
"la imagen no existe" —cosas opuestas— y se distinguen mirando el parámetro
`se=` de la query string ANTES de pedir.
"""

from datetime import UTC, datetime
from urllib.parse import parse_qs, urlparse

import httpx

from triage.rafaga import FrameURL


class SASVencido(Exception):
    """El token de acceso expiró. La URL hay que volver a pedirla al sitio."""


class FrameNoDisponible(Exception):
    """El servidor no devolvió la imagen y el token estaba vigente."""


def sas_vencido(url: str, ahora: datetime | None = None) -> bool:
    valores = parse_qs(urlparse(url).query).get("se")
    if not valores:
        return False
    try:
        expira = datetime.fromisoformat(valores[0].replace("Z", "+00:00"))
    except ValueError:
        return False
    return expira <= (ahora or datetime.now(UTC))


def descargar(url: str, client: httpx.Client) -> bytes:
    if sas_vencido(url):
        raise SASVencido(f"el SAS token venció: {urlparse(url).path}")
    try:
        respuesta = client.get(url, timeout=30.0)
    except httpx.HTTPError as e:
        raise FrameNoDisponible(f"error de red bajando {urlparse(url).path}") from e
    if respuesta.status_code != 200:
        raise FrameNoDisponible(
            f"HTTP {respuesta.status_code} bajando {urlparse(url).path}"
        )
    return respuesta.content


def descargar_rafaga(frames: list[FrameURL]) -> dict[int, bytes]:
    """Descarga toda la ráfaga de una. No se encolan URLs para después."""
    with httpx.Client() as client:
        return {f.indice: descargar(f.url, client) for f in frames}
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_descarga.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/descarga.py tests/test_descarga.py
git commit -m "feat: descarga de frames con manejo de SAS vencido"
```

---

## Task 7: Localización del bloque de overlay

El spec no asume coordenadas fijas globales: el lector busca el bloque anclándose al literal `TIR:`, y cachea el resultado por cámara.

**Files:**
- Create: `src/triage/overlay/__init__.py`, `src/triage/overlay/localizar.py`, `tests/test_localizar.py`

**Interfaces:**
- Consumes: fixtures de Task 1
- Produces:
  - `RegionTIR(x: int, y: int, ancho: int, alto: int)`
  - `binarizar(imagen: np.ndarray) -> np.ndarray`
  - `localizar_region_tir(imagen: np.ndarray) -> RegionTIR | None`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_localizar.py
import cv2
import numpy as np
import pytest

from triage.overlay.localizar import RegionTIR, binarizar, localizar_region_tir


def imagen_con_texto(texto: str, tamano=(1440, 2560)) -> np.ndarray:
    """Imagen sintética con overlay blanco sobre fondo oscuro."""
    img = np.full((*tamano, 3), 40, dtype=np.uint8)
    cv2.putText(img, texto, (60, 120), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (255, 255, 255), 4)
    return img


def test_binarizar_separa_el_texto_del_fondo():
    img = imagen_con_texto("TIR: 0.8 seg.")
    b = binarizar(img)
    assert b.dtype == np.uint8
    assert set(np.unique(b)) <= {0, 255}
    # el texto es una minoría de los píxeles
    assert 0 < (b == 255).mean() < 0.2


def test_localiza_la_region_del_tir():
    img = imagen_con_texto("TIR: 0.8 seg.")
    region = localizar_region_tir(img)
    assert region is not None
    # cae en el cuadrante superior izquierdo
    assert region.x < img.shape[1] // 2
    assert region.y < img.shape[0] // 2
    assert region.ancho > 0 and region.alto > 0


def test_devuelve_none_si_no_hay_overlay():
    img = np.full((1440, 2560, 3), 40, dtype=np.uint8)
    assert localizar_region_tir(img) is None


@pytest.mark.fixtures_reales
def test_localiza_sobre_frames_reales(frames_reales):
    """Requiere las fixtures de la Task 1."""
    for imagen in frames_reales:
        assert localizar_region_tir(imagen) is not None
```

- [ ] **Step 2: Escribir el fixture de pytest**

```python
# tests/conftest.py
import json
from pathlib import Path

import cv2
import pytest

FIXTURES = Path(__file__).parent.parent / "fixtures"


def pytest_configure(config):
    config.addinivalue_line(
        "markers", "fixtures_reales: requiere las fixtures de la Task 1"
    )


@pytest.fixture
def manifest_rafaga():
    ruta = FIXTURES / "rafaga-01" / "manifest.json"
    if not ruta.exists():
        pytest.skip("faltan las fixtures de la Task 1 (validación de TIR)")
    return json.loads(ruta.read_text(encoding="utf-8"))


@pytest.fixture
def frames_reales(manifest_rafaga):
    imagenes = []
    for entrada in manifest_rafaga["frames"]:
        ruta = FIXTURES / "rafaga-01" / entrada["archivo"]
        if not ruta.exists():
            pytest.skip(f"falta el frame {entrada['archivo']}")
        imagenes.append(cv2.imread(str(ruta)))
    return imagenes
```

- [ ] **Step 3: Correr y verificar que fallan**

Run: `uv run pytest tests/test_localizar.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 4: Implementar**

```python
# src/triage/overlay/localizar.py
"""Localización del bloque de overlay superior izquierdo.

No se asume que el ROI caiga siempre en los mismos píxeles: distintas cámaras
pueden tener distinta resolución. Se busca el texto dentro de una banda del
cuadrante superior izquierdo y se devuelve su caja.
"""

from dataclasses import dataclass

import cv2
import numpy as np

# El overlay vive en el cuadrante superior izquierdo. Se acota la búsqueda para
# no confundirlo con texto quemado en otras zonas de la imagen.
FRACCION_ANCHO = 0.45
FRACCION_ALTO = 0.35
UMBRAL_BLANCO = 200


def binarizar(imagen: np.ndarray) -> np.ndarray:
    """Deja en blanco solo los píxeles del texto del overlay.

    El overlay es blanco puro con contorno negro. Un umbral fijo alto lo separa
    del resto de la escena sin depender de la exposición.
    """
    gris = cv2.cvtColor(imagen, cv2.COLOR_BGR2GRAY)
    _, binaria = cv2.threshold(gris, UMBRAL_BLANCO, 255, cv2.THRESH_BINARY)
    return binaria


@dataclass(frozen=True)
class RegionTIR:
    x: int
    y: int
    ancho: int
    alto: int

    def recortar(self, imagen: np.ndarray) -> np.ndarray:
        return imagen[self.y : self.y + self.alto, self.x : self.x + self.ancho]


def localizar_region_tir(imagen: np.ndarray) -> RegionTIR | None:
    """Devuelve la caja de la última línea de texto del bloque superior izquierdo.

    El bloque tiene cuatro líneas (ROJO, AMARILLO, VERDE, TIR) y la del TIR es la
    de más abajo. Se agrupan las componentes conexas por fila y se toma la última.
    """
    alto, ancho = imagen.shape[:2]
    banda = imagen[: int(alto * FRACCION_ALTO), : int(ancho * FRACCION_ANCHO)]
    binaria = binarizar(banda)

    # Dilatar horizontalmente une los caracteres de una misma línea.
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (max(ancho // 60, 5), 3))
    unida = cv2.dilate(binaria, kernel, iterations=2)

    contornos, _ = cv2.findContours(unida, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
    cajas = [cv2.boundingRect(c) for c in contornos]
    lineas = [(x, y, w, h) for (x, y, w, h) in cajas if w > h and w > ancho * 0.03]
    if not lineas:
        return None

    x, y, w, h = max(lineas, key=lambda caja: caja[1])
    return RegionTIR(x=x, y=y, ancho=w, alto=h)
```

- [ ] **Step 5: Correr y verificar que pasan**

Run: `uv run pytest tests/test_localizar.py -v`
Expected: PASS (los sintéticos pasan; el de fixtures reales se saltea si falta la Task 1)

- [ ] **Step 6: Commit**

```bash
git add src/triage/overlay/ tests/test_localizar.py tests/conftest.py
git commit -m "feat: localización del bloque de overlay"
```

---

## Task 8: Lectura del TIR por template matching

**Files:**
- Create: `src/triage/overlay/digitos.py`, `src/triage/overlay/lector.py`, `tests/test_lector_tir.py`
- Create: `plantillas/` (imágenes de dígitos extraídas de los fixtures)

**Interfaces:**
- Consumes: `RegionTIR`, `binarizar` de `triage.overlay.localizar`
- Produces:
  - `cargar_plantillas(directorio: Path) -> dict[str, np.ndarray]`
  - `segmentar_caracteres(binaria: np.ndarray) -> list[np.ndarray]`
  - `clasificar(glifo, plantillas) -> tuple[str, float]`
  - `TIRIlegible(Exception)`
  - `leer_tir(imagen: np.ndarray, plantillas) -> float`

- [ ] **Step 1: Extraer las plantillas de dígitos**

Script único, no parte del paquete:

```python
# scripts/extraer_plantillas.py
"""Recorta los glifos de dígitos de un frame real y los guarda como plantillas.

Uso: uv run python scripts/extraer_plantillas.py fixtures/rafaga-01/<archivo>.jpg
Después hay que renombrar a mano cada recorte con el dígito que representa.
"""

import sys
from pathlib import Path

import cv2

from triage.overlay.digitos import segmentar_caracteres
from triage.overlay.localizar import binarizar, localizar_region_tir

imagen = cv2.imread(sys.argv[1])
region = localizar_region_tir(imagen)
assert region is not None, "no se encontró el bloque de overlay"

salida = Path("plantillas/_sin_clasificar")
salida.mkdir(parents=True, exist_ok=True)
for i, glifo in enumerate(segmentar_caracteres(binarizar(region.recortar(imagen)))):
    cv2.imwrite(str(salida / f"glifo_{i:02d}.png"), glifo)
print(f"{i + 1} glifos en {salida}. Renombrarlos a 0.png, 1.png, ... y moverlos a plantillas/")
```

Correrlo sobre varios frames hasta cubrir los diez dígitos y el punto decimal.

- [ ] **Step 2: Escribir los tests**

```python
# tests/test_lector_tir.py
import numpy as np
import pytest

from triage.overlay.digitos import segmentar_caracteres
from triage.overlay.lector import TIRIlegible, leer_tir


def franja(anchos_y_huecos: list[tuple[int, bool]], alto=20) -> np.ndarray:
    """Construye una binaria con columnas de tinta y de fondo."""
    columnas = []
    for ancho, es_tinta in anchos_y_huecos:
        columnas.append(np.full((alto, ancho), 255 if es_tinta else 0, dtype=np.uint8))
    return np.hstack(columnas)


def test_segmenta_por_columnas_vacias():
    img = franja([(2, False), (6, True), (3, False), (6, True), (2, False)])
    assert len(segmentar_caracteres(img)) == 2


def test_no_segmenta_una_franja_vacia():
    img = franja([(20, False)])
    assert segmentar_caracteres(img) == []


def test_tir_ilegible_si_no_hay_plantillas():
    img = np.zeros((40, 200, 3), dtype=np.uint8)
    with pytest.raises(TIRIlegible):
        leer_tir(img, plantillas={})


@pytest.mark.fixtures_reales
def test_lee_el_tir_de_todos_los_frames_reales(frames_reales, manifest_rafaga, plantillas):
    """El manifest lo llenó un humano en la Task 1. Es la verdad de referencia."""
    esperados = [e["tir"] for e in manifest_rafaga["frames"]]
    for imagen, esperado in zip(frames_reales, esperados, strict=True):
        assert leer_tir(imagen, plantillas) == pytest.approx(esperado, abs=0.05)
```

Agregar a `tests/conftest.py`:

```python
@pytest.fixture
def plantillas():
    from triage.overlay.digitos import cargar_plantillas

    directorio = Path(__file__).parent.parent / "plantillas"
    if not directorio.exists() or not any(directorio.glob("*.png")):
        pytest.skip("faltan las plantillas de dígitos (Task 8, step 1)")
    return cargar_plantillas(directorio)
```

- [ ] **Step 3: Correr y verificar que fallan**

Run: `uv run pytest tests/test_lector_tir.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 4: Implementar la segmentación y clasificación**

```python
# src/triage/overlay/digitos.py
"""Template matching de dígitos.

Fuente monoespaciada, tamaño fijo, alto contraste. Determinístico, que en
contexto legal vale más que un modelo probabilístico. Sin OCR genérico.
"""

from pathlib import Path

import cv2
import numpy as np

ALTO_NORMALIZADO = 32
CONFIANZA_MINIMA = 0.6


def cargar_plantillas(directorio: Path) -> dict[str, np.ndarray]:
    """Carga `0.png`..`9.png` y `punto.png` desde el directorio de plantillas."""
    plantillas: dict[str, np.ndarray] = {}
    for ruta in sorted(directorio.glob("*.png")):
        simbolo = "." if ruta.stem == "punto" else ruta.stem
        glifo = cv2.imread(str(ruta), cv2.IMREAD_GRAYSCALE)
        plantillas[simbolo] = _normalizar(glifo)
    return plantillas


def _normalizar(glifo: np.ndarray) -> np.ndarray:
    """Lleva el glifo a alto fijo conservando la relación de aspecto."""
    alto, ancho = glifo.shape[:2]
    if alto == 0 or ancho == 0:
        return np.zeros((ALTO_NORMALIZADO, 1), dtype=np.uint8)
    nuevo_ancho = max(int(ancho * ALTO_NORMALIZADO / alto), 1)
    return cv2.resize(glifo, (nuevo_ancho, ALTO_NORMALIZADO), interpolation=cv2.INTER_NEAREST)


def segmentar_caracteres(binaria: np.ndarray) -> list[np.ndarray]:
    """Corta la franja en glifos usando las columnas sin tinta como separadores."""
    if binaria.size == 0:
        return []
    tinta_por_columna = (binaria == 255).sum(axis=0)
    glifos: list[np.ndarray] = []
    inicio: int | None = None
    for x, tinta in enumerate(tinta_por_columna):
        if tinta > 0 and inicio is None:
            inicio = x
        elif tinta == 0 and inicio is not None:
            glifos.append(binaria[:, inicio:x])
            inicio = None
    if inicio is not None:
        glifos.append(binaria[:, inicio:])
    return glifos


def clasificar(glifo: np.ndarray, plantillas: dict[str, np.ndarray]) -> tuple[str, float]:
    """Devuelve el símbolo más parecido y su confianza."""
    candidato = _normalizar(glifo)
    mejor, mejor_score = "", 0.0
    for simbolo, plantilla in plantillas.items():
        ancho = max(candidato.shape[1], plantilla.shape[1])
        a = cv2.resize(candidato, (ancho, ALTO_NORMALIZADO), interpolation=cv2.INTER_NEAREST)
        b = cv2.resize(plantilla, (ancho, ALTO_NORMALIZADO), interpolation=cv2.INTER_NEAREST)
        score = float(cv2.matchTemplate(a, b, cv2.TM_CCOEFF_NORMED).max())
        if score > mejor_score:
            mejor, mejor_score = simbolo, score
    return mejor, mejor_score
```

- [ ] **Step 5: Implementar el lector**

```python
# src/triage/overlay/lector.py
"""API pública de lectura del overlay: imagen → TIR."""

import re

import numpy as np

from triage.overlay.digitos import (
    CONFIANZA_MINIMA,
    clasificar,
    segmentar_caracteres,
)
from triage.overlay.localizar import binarizar, localizar_region_tir

NUMERO = re.compile(r"\d+\.?\d*")


class TIRIlegible(Exception):
    """No se pudo leer el TIR de este frame. El caso va a REVISION."""


def leer_tir(imagen: np.ndarray, plantillas: dict[str, np.ndarray]) -> float:
    if not plantillas:
        raise TIRIlegible("no hay plantillas de dígitos cargadas")

    region = localizar_region_tir(imagen)
    if region is None:
        raise TIRIlegible("no se encontró el bloque de overlay")

    glifos = segmentar_caracteres(binarizar(region.recortar(imagen)))
    if not glifos:
        raise TIRIlegible("la región del TIR no contiene caracteres")

    simbolos: list[str] = []
    for glifo in glifos:
        simbolo, confianza = clasificar(glifo, plantillas)
        # Las letras de "TIR:" y "seg." no están en las plantillas y salen con
        # confianza baja: se descartan, y los dígitos quedan.
        simbolos.append(simbolo if confianza >= CONFIANZA_MINIMA else " ")

    m = NUMERO.search("".join(simbolos))
    if m is None:
        raise TIRIlegible(f"no se reconoció un número en '{''.join(simbolos)}'")
    return float(m.group())
```

- [ ] **Step 6: Correr y verificar que pasan**

Run: `uv run pytest tests/test_lector_tir.py -v`
Expected: PASS. El test contra frames reales es el que importa: valida contra el manifest que llenó un humano.

- [ ] **Step 7: Commit**

```bash
git add src/triage/overlay/ tests/ scripts/ plantillas/
git commit -m "feat: lectura de TIR por template matching"
```

---

## Task 9: Configuración por cámara

**Files:**
- Create: `src/triage/camaras.py`, `tests/test_camaras.py`

**Interfaces:**
- Produces:
  - `LineaDetencion(x1, y1, x2, y2)` con `.lado(punto) -> float`
  - `ConfigCamara(clave, linea, tolerancia_px, margen_acta, margen_video)`
  - `CamaraNoCalibrada(Exception)`
  - `RepositorioCamaras(ruta)` con `.obtener(clave)`, `.guardar(config)`
  - `clave_camara(url: str) -> str`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_camaras.py
import pytest

from triage.camaras import (
    CamaraNoCalibrada,
    ConfigCamara,
    LineaDetencion,
    RepositorioCamaras,
    clave_camara,
)


def test_clave_sale_de_la_ruta_de_la_url():
    url = "https://s.example.net/media/DATA/rawson/11/202606/W15_025B.jpg?sig=x"
    assert clave_camara(url) == "rawson/11/B"


def test_clave_sin_carril_omite_la_letra():
    url = "https://s.example.net/media/DATA/rawson/11/202606/W15_025.jpg"
    assert clave_camara(url) == "rawson/11"


def test_lado_de_la_linea_cambia_de_signo():
    linea = LineaDetencion(x1=0, y1=100, x2=200, y2=100)
    assert linea.lado((50, 50)) < 0     # arriba
    assert linea.lado((50, 150)) > 0    # abajo


def test_repositorio_devuelve_lo_guardado(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    config = ConfigCamara(
        clave="rawson/11/B",
        linea=LineaDetencion(0, 100, 200, 100),
        tolerancia_px=15,
        margen_acta=3,
        margen_video=5,
    )
    repo.guardar(config)
    assert RepositorioCamaras(tmp_path / "camaras.json").obtener("rawson/11/B") == config


def test_camara_desconocida_levanta_excepcion(tmp_path):
    repo = RepositorioCamaras(tmp_path / "camaras.json")
    with pytest.raises(CamaraNoCalibrada):
        repo.obtener("rawson/99/A")
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_camaras.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/camaras.py
"""Config por cámara: la línea de detención y los márgenes.

Calibración perezosa: cuando aparece una cámara desconocida se levanta
CamaraNoCalibrada y la extensión pide los dos clics en el momento.
"""

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path
from urllib.parse import urlparse

from triage.rafaga import parsear_frame

RUTA_CAMARA = re.compile(r"/DATA/([^/]+)/([^/]+)/")


class CamaraNoCalibrada(Exception):
    """No hay línea de detención para esta cámara. Requiere dos clics del operador."""


def clave_camara(url: str) -> str:
    """Identidad de la cámara: localidad, número y carril.

    Sale de la ruta de la URL, que es exacto y gratis. Si la ruta no matchea,
    cae al host como último recurso.
    """
    m = RUTA_CAMARA.search(urlparse(url).path)
    base = f"{m.group(1)}/{m.group(2)}" if m else urlparse(url).netloc
    frame = parsear_frame(url)
    return f"{base}/{frame.camara}" if frame and frame.camara else base


@dataclass(frozen=True)
class LineaDetencion:
    x1: int
    y1: int
    x2: int
    y2: int

    def lado(self, punto: tuple[float, float]) -> float:
        """Producto cruz: el signo dice de qué lado de la línea cae el punto.

        El valor absoluto crece con la distancia, así que sirve también para la
        franja de tolerancia.
        """
        x, y = punto
        return (self.x2 - self.x1) * (y - self.y1) - (self.y2 - self.y1) * (x - self.x1)


@dataclass(frozen=True)
class ConfigCamara:
    clave: str
    linea: LineaDetencion
    tolerancia_px: int = 15
    margen_acta: int = 3
    margen_video: int = 5


class RepositorioCamaras:
    def __init__(self, ruta: Path) -> None:
        self.ruta = Path(ruta)

    def _leer(self) -> dict:
        if not self.ruta.exists():
            return {}
        return json.loads(self.ruta.read_text(encoding="utf-8"))

    def obtener(self, clave: str) -> ConfigCamara:
        datos = self._leer().get(clave)
        if datos is None:
            raise CamaraNoCalibrada(f"la cámara '{clave}' no tiene línea de detención")
        return ConfigCamara(
            clave=clave,
            linea=LineaDetencion(**datos["linea"]),
            tolerancia_px=datos["tolerancia_px"],
            margen_acta=datos["margen_acta"],
            margen_video=datos["margen_video"],
        )

    def guardar(self, config: ConfigCamara) -> None:
        todas = self._leer()
        entrada = asdict(config)
        entrada.pop("clave")
        todas[config.clave] = entrada
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(json.dumps(todas, indent=2), encoding="utf-8")
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_camaras.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/camaras.py tests/test_camaras.py
git commit -m "feat: configuración y calibración por cámara"
```

---

## Task 10: Detección de vehículos y trazas

**Files:**
- Create: `src/triage/vehiculos.py`, `tests/test_vehiculos.py`

**Interfaces:**
- Produces:
  - `Deteccion(frame, track_id, x1, y1, x2, y2, confianza)` con `.frente()`, `.centro_inferior()`, `.toca_borde(ancho, alto)`
  - `Traza(track_id, detecciones)` 
  - `detectar_trazas(imagenes: dict[int, np.ndarray]) -> list[Traza]`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_vehiculos.py
from triage.vehiculos import Deteccion, Traza


def det(frame: int, y1: float, y2: float, x1=100.0, x2=200.0) -> Deteccion:
    return Deteccion(frame=frame, track_id=1, x1=x1, y1=y1, x2=x2, y2=y2, confianza=0.9)


def test_frente_es_el_borde_superior_en_vista_trasera():
    """El vehículo se aleja de la cámara: su frente es el borde lejano."""
    d = det(frame=0, y1=300.0, y2=500.0)
    assert d.frente() == (150.0, 300.0)


def test_centro_inferior_es_la_cola():
    d = det(frame=0, y1=300.0, y2=500.0)
    assert d.centro_inferior() == (150.0, 500.0)


def test_detecta_caja_tocando_el_borde():
    d = det(frame=0, y1=0.0, y2=200.0)
    assert d.toca_borde(ancho=2560, alto=1440) is True


def test_caja_interior_no_toca_el_borde():
    d = det(frame=0, y1=300.0, y2=500.0)
    assert d.toca_borde(ancho=2560, alto=1440) is False


def test_traza_ordena_las_detecciones_por_frame():
    t = Traza(track_id=1, detecciones=[det(5, 300, 500), det(2, 400, 600)])
    assert [d.frame for d in t.detecciones] == [2, 5]


def test_traza_expone_primer_y_ultimo_frame():
    t = Traza(track_id=1, detecciones=[det(2, 400, 600), det(5, 300, 500)])
    assert t.primer_frame == 2
    assert t.ultimo_frame == 5
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_vehiculos.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/vehiculos.py
"""Detección y seguimiento de vehículos con YOLO + ByteTrack.

Geometría de vista trasera: el vehículo entra cerca de la cámara y se aleja al
cruzar. Por eso el FRENTE del vehículo es el borde SUPERIOR de la caja, no el
inferior. Usar el ancla por defecto de supervision (centro-inferior) mediría la
cola y correría el veredicto sistemáticamente hacia "hay infracción".
"""

from dataclasses import dataclass, field
from functools import cache

import numpy as np

# COCO: 2=car, 3=motorcycle, 5=bus, 7=truck
CLASES_VEHICULO = (2, 3, 5, 7)
CONFIANZA_MINIMA = 0.4
MARGEN_BORDE_PX = 4


@dataclass(frozen=True)
class Deteccion:
    frame: int
    track_id: int
    x1: float
    y1: float
    x2: float
    y2: float
    confianza: float

    def frente(self) -> tuple[float, float]:
        """Punto que cruza primero la línea, en vista trasera: borde superior."""
        return ((self.x1 + self.x2) / 2, self.y1)

    def centro_inferior(self) -> tuple[float, float]:
        """La cola del vehículo: el último punto en cruzar."""
        return ((self.x1 + self.x2) / 2, self.y2)

    def toca_borde(self, ancho: int, alto: int) -> bool:
        return (
            self.x1 <= MARGEN_BORDE_PX
            or self.y1 <= MARGEN_BORDE_PX
            or self.x2 >= ancho - MARGEN_BORDE_PX
            or self.y2 >= alto - MARGEN_BORDE_PX
        )

    def area(self) -> float:
        return (self.x2 - self.x1) * (self.y2 - self.y1)


@dataclass
class Traza:
    track_id: int
    detecciones: list[Deteccion] = field(default_factory=list)

    def __post_init__(self) -> None:
        self.detecciones.sort(key=lambda d: d.frame)

    @property
    def primer_frame(self) -> int:
        return self.detecciones[0].frame

    @property
    def ultimo_frame(self) -> int:
        return self.detecciones[-1].frame

    def en_frame(self, indice: int) -> Deteccion | None:
        return next((d for d in self.detecciones if d.frame == indice), None)


@cache
def _modelo():
    from ultralytics import YOLO

    return YOLO("yolo11n.pt")


def detectar_trazas(imagenes: dict[int, np.ndarray]) -> list[Traza]:
    """Corre YOLO+ByteTrack sobre la ráfaga ordenada y agrupa por track_id."""
    import supervision as sv

    tracker = sv.ByteTrack()
    por_track: dict[int, list[Deteccion]] = {}

    for indice in sorted(imagenes):
        resultado = _modelo()(imagenes[indice], verbose=False)[0]
        detecciones = sv.Detections.from_ultralytics(resultado)
        detecciones = detecciones[
            np.isin(detecciones.class_id, CLASES_VEHICULO)
            & (detecciones.confidence > CONFIANZA_MINIMA)
        ]
        seguidas = tracker.update_with_detections(detecciones)
        for (x1, y1, x2, y2), track_id, confianza in zip(
            seguidas.xyxy, seguidas.tracker_id, seguidas.confidence, strict=True
        ):
            por_track.setdefault(int(track_id), []).append(
                Deteccion(
                    frame=indice,
                    track_id=int(track_id),
                    x1=float(x1),
                    y1=float(y1),
                    x2=float(x2),
                    y2=float(y2),
                    confianza=float(confianza),
                )
            )

    return [Traza(track_id=tid, detecciones=dets) for tid, dets in por_track.items()]
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_vehiculos.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/vehiculos.py tests/test_vehiculos.py
git commit -m "feat: detección y seguimiento de vehículos"
```

---

## Task 11: Detección del cruce

**Files:**
- Create: `src/triage/cruce.py`, `tests/test_cruce.py`

**Interfaces:**
- Consumes: `Traza`, `Deteccion`, `LineaDetencion`, `Cruce`, `Visibilidad`
- Produces:
  - `CruceMarginal(Exception)`
  - `analizar_cruce(trazas, linea, tolerancia_px, tamano) -> tuple[Cruce, Visibilidad] | None`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_cruce.py
import pytest

from triage.camaras import LineaDetencion
from triage.cruce import CruceMarginal, analizar_cruce
from triage.vehiculos import Deteccion, Traza

LINEA = LineaDetencion(x1=0, y1=800, x2=2560, y2=800)
TAMANO = (2560, 1440)


def traza_avanzando(posiciones: list[tuple[int, float, float]], track_id=1) -> Traza:
    """posiciones: (frame, y1, y2). El vehículo se aleja: y decrece."""
    return Traza(
        track_id=track_id,
        detecciones=[
            Deteccion(frame=f, track_id=track_id, x1=1000.0, y1=y1, x2=1300.0, y2=y2, confianza=0.9)
            for f, y1, y2 in posiciones
        ],
    )


def test_detecta_los_dos_umbrales_del_cruce():
    # y1 es el frente. Cruza 800 en el frame 2; la cola (y2) cruza en el 4.
    t = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 900.0, 1100.0),
        (2, 700.0, 900.0),
        (3, 600.0, 820.0),
        (4, 500.0, 700.0),
        (5, 400.0, 600.0),
    ])
    cruce, _ = analizar_cruce([t], LINEA, tolerancia_px=5, tamano=TAMANO)
    assert cruce.c_inicio == 2
    assert cruce.c_fin == 4


def test_visibilidad_distingue_completo_de_parcial():
    # En el frame 0 la caja toca el borde inferior (y2 = 1440).
    t = traza_avanzando([
        (0, 1200.0, 1440.0),
        (1, 900.0, 1100.0),
        (2, 700.0, 900.0),
        (3, 500.0, 700.0),
    ])
    _, visibilidad = analizar_cruce([t], LINEA, tolerancia_px=5, tamano=TAMANO)
    assert visibilidad.v_parcial == 0
    assert visibilidad.v_completo == 1


def test_vehiculo_que_nunca_cruza_devuelve_none():
    t = traza_avanzando([(0, 1000.0, 1200.0), (1, 950.0, 1150.0)])
    assert analizar_cruce([t], LINEA, tolerancia_px=5, tamano=TAMANO) is None


def test_cruce_dentro_de_la_tolerancia_es_marginal():
    """Si el frente queda pegado a la línea, la calibración no alcanza para decidir."""
    t = traza_avanzando([
        (0, 900.0, 1100.0),
        (1, 802.0, 1000.0),
        (2, 798.0, 950.0),
        (3, 700.0, 900.0),
    ])
    with pytest.raises(CruceMarginal):
        analizar_cruce([t], LINEA, tolerancia_px=50, tamano=TAMANO)


def test_elige_la_traza_que_efectivamente_cruza():
    quieta = traza_avanzando([(0, 1000.0, 1200.0), (1, 1000.0, 1200.0)], track_id=2)
    cruzando = traza_avanzando([
        (0, 1000.0, 1200.0),
        (1, 700.0, 900.0),
        (2, 500.0, 700.0),
    ], track_id=1)
    cruce, _ = analizar_cruce([quieta, cruzando], LINEA, tolerancia_px=5, tamano=TAMANO)
    assert cruce.c_inicio == 1


def test_sin_trazas_devuelve_none():
    assert analizar_cruce([], LINEA, tolerancia_px=5, tamano=TAMANO) is None
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_cruce.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/cruce.py
"""Determinación de C_inicio, C_fin y la visibilidad del vehículo infractor.

C_inicio usa el FRENTE del vehículo (borde superior de la caja en vista trasera).
Es el criterio legal y el que favorece al conductor en los casos marginales.

La franja de tolerancia convierte el error de calibración en abstención en vez de
en veredicto equivocado: si el cruce ocurre pegado a la línea, el caso va a
REVISION en lugar de resolverse mal.
"""

from triage.camaras import LineaDetencion
from triage.dominio import Cruce, Visibilidad
from triage.vehiculos import Deteccion, Traza


class CruceMarginal(Exception):
    """El cruce ocurrió dentro de la franja de tolerancia. Va a REVISION."""


def _cruzo(linea: LineaDetencion, punto: tuple[float, float], referencia: float) -> bool:
    """True si el punto está del lado opuesto a la referencia inicial."""
    return (linea.lado(punto) * referencia) < 0


def _primer_frame_cruzando(
    traza: Traza, linea: LineaDetencion, extremo: str
) -> int | None:
    detecciones = traza.detecciones
    if not detecciones:
        return None
    punto = getattr(detecciones[0], extremo)()
    referencia = linea.lado(punto)
    if referencia == 0:
        return detecciones[0].frame
    for d in detecciones:
        if _cruzo(linea, getattr(d, extremo)(), referencia):
            return d.frame
    return None


def _distancia_minima_al_cruzar(
    traza: Traza, linea: LineaDetencion, c_inicio: int
) -> float:
    """Cuán cerca de la línea pasó el frente en los frames alrededor del cruce."""
    cercanos = [d for d in traza.detecciones if abs(d.frame - c_inicio) <= 1]
    return min(abs(linea.lado(d.frente())) for d in cercanos)


def analizar_cruce(
    trazas: list[Traza],
    linea: LineaDetencion,
    tolerancia_px: int,
    tamano: tuple[int, int],
) -> tuple[Cruce, Visibilidad] | None:
    """Devuelve el cruce y la visibilidad del infractor, o None si nadie cruzó."""
    ancho, alto = tamano

    candidatas = [
        (t, c) for t in trazas if (c := _primer_frame_cruzando(t, linea, "frente")) is not None
    ]
    if not candidatas:
        return None

    # El infractor es el primero en cruzar.
    traza, c_inicio = min(candidatas, key=lambda par: par[1])

    # La longitud de la línea normaliza el producto cruz a píxeles.
    largo = ((linea.x2 - linea.x1) ** 2 + (linea.y2 - linea.y1) ** 2) ** 0.5 or 1.0
    if _distancia_minima_al_cruzar(traza, linea, c_inicio) / largo < tolerancia_px:
        raise CruceMarginal(
            f"el frente del vehículo pasó a menos de {tolerancia_px}px de la línea "
            f"en el frame {c_inicio}"
        )

    c_fin = _primer_frame_cruzando(traza, linea, "centro_inferior") or c_inicio

    visibles = [d for d in traza.detecciones if d.frame <= c_fin]
    completos = [d for d in visibles if not d.toca_borde(ancho, alto)]

    return (
        Cruce(c_inicio=c_inicio, c_fin=c_fin),
        Visibilidad(
            v_completo=min((d.frame for d in completos), default=None),
            v_parcial=min((d.frame for d in visibles), default=None),
        ),
    )
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_cruce.py -v`
Expected: PASS (6 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/cruce.py tests/test_cruce.py
git commit -m "feat: detección de cruce con franja de tolerancia"
```

---

## Task 12: Cliente de PlateRecognizer

Reutiliza la API que ya funciona en la extensión (`multas-copilot/src/background/index.ts`), incluido el filtro de formato argentino.

**Files:**
- Create: `src/triage/patente.py`, `tests/test_patente.py`

**Interfaces:**
- Produces:
  - `PATRONES_AR`, `formato_valido(texto: str) -> bool`, `normalizar(texto: str) -> str`
  - `ResultadoPatente(texto: str | None, score: float, formato_valido: bool)`
  - `elegir_candidato(resultados: list[dict]) -> ResultadoPatente`
  - `leer_patente(imagen_bytes, api_key, client) -> ResultadoPatente`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_patente.py
import httpx

from triage.patente import elegir_candidato, formato_valido, leer_patente, normalizar


def test_acepta_formato_mercosur():
    assert formato_valido("AB123CD") is True


def test_acepta_formato_legacy():
    assert formato_valido("ABC123") is True


def test_acepta_formato_moto():
    assert formato_valido("123ABC") is True


def test_rechaza_basura():
    assert formato_valido("A1B2C3D4") is False


def test_normaliza_separadores_y_minusculas():
    assert normalizar("ab 123-cd") == "AB123CD"


def test_prefiere_el_candidato_con_formato_valido_sobre_el_de_mayor_score():
    resultados = [
        {"plate": "xx99yy9", "score": 0.95},
        {"plate": "ab123cd", "score": 0.71},
    ]
    elegido = elegir_candidato(resultados)
    assert elegido.texto == "AB123CD"
    assert elegido.formato_valido is True


def test_sin_candidato_valido_marca_formato_invalido():
    elegido = elegir_candidato([{"plate": "xx99yy9", "score": 0.95}])
    assert elegido.formato_valido is False


def test_sin_resultados_devuelve_texto_none():
    elegido = elegir_candidato([])
    assert elegido.texto is None


def test_error_de_api_no_rompe_devuelve_vacio():
    client = httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500)))
    resultado = leer_patente(b"jpeg", api_key="x", client=client)
    assert resultado.texto is None
    assert resultado.formato_valido is False
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_patente.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/patente.py
"""Cliente de PlateRecognizer con filtro de formato argentino.

Portado de la extensión existente. La lectura de patente NO está sujeta al
invariante de rojo: identifica al vehículo, no prueba la infracción.

Que falle la patente nunca tumba el análisis del semáforo: devuelve vacío y el
caso va a REVISION.
"""

import re
from dataclasses import dataclass

import httpx

ENDPOINT = "https://api.platerecognizer.com/v1/plate-reader/"

PATRONES_AR = (
    re.compile(r"^[A-Z]{2}\d{3}[A-Z]{2}$"),  # Mercosur: AA123BB
    re.compile(r"^[A-Z]{3}\d{3}$"),          # Legacy: AAA123
    re.compile(r"^\d{3}[A-Z]{3}$"),          # Moto/legacy: 123AAA
)


def normalizar(texto: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "", texto).upper()


def formato_valido(texto: str) -> bool:
    limpio = normalizar(texto)
    return any(p.match(limpio) for p in PATRONES_AR)


@dataclass(frozen=True)
class ResultadoPatente:
    texto: str | None
    score: float
    formato_valido: bool


def elegir_candidato(resultados: list[dict]) -> ResultadoPatente:
    """Prefiere el primer candidato con formato argentino válido.

    Si ninguno matchea, devuelve el de mayor score marcado como inválido: el
    caso va a REVISION en vez de cargarse una patente inventada.
    """
    if not resultados:
        return ResultadoPatente(texto=None, score=0.0, formato_valido=False)
    for candidato in resultados:
        if formato_valido(candidato.get("plate", "")):
            return ResultadoPatente(
                texto=normalizar(candidato["plate"]),
                score=float(candidato.get("score", 0.0)),
                formato_valido=True,
            )
    mejor = max(resultados, key=lambda c: c.get("score", 0.0))
    return ResultadoPatente(
        texto=normalizar(mejor.get("plate", "")),
        score=float(mejor.get("score", 0.0)),
        formato_valido=False,
    )


def leer_patente(
    imagen_bytes: bytes, api_key: str, client: httpx.Client
) -> ResultadoPatente:
    try:
        respuesta = client.post(
            ENDPOINT,
            headers={"Authorization": f"Token {api_key}"},
            files={"upload": ("frame.jpg", imagen_bytes, "image/jpeg")},
            data={"regions": "ar"},
            timeout=30.0,
        )
        if respuesta.status_code not in (200, 201):
            return ResultadoPatente(texto=None, score=0.0, formato_valido=False)
        return elegir_candidato(respuesta.json().get("results", []))
    except (httpx.HTTPError, ValueError):
        return ResultadoPatente(texto=None, score=0.0, formato_valido=False)
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_patente.py -v`
Expected: PASS (9 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/patente.py tests/test_patente.py
git commit -m "feat: cliente de PlateRecognizer con filtro argentino"
```

---

## Task 13: Orquestación del veredicto

Junta todo. Es donde vive la regla global "todo error termina en REVISION".

**Files:**
- Create: `src/triage/veredicto.py`, `tests/test_veredicto.py`

**Interfaces:**
- Consumes: todos los módulos anteriores
- Produces:
  - `Veredicto` (Pydantic): `decision`, `motivo`, `frame_cruce`, `tir`, `semaforo`, `coincide`, `patente`, `patente_score`, `patente_valida`, `formulario`, `calidad_foto1`
  - `analizar_rafaga(urls, repo_camaras, plantillas, api_key) -> Veredicto`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_veredicto.py
from triage.camaras import ConfigCamara, LineaDetencion, RepositorioCamaras
from triage.dominio import Decision
from triage.veredicto import analizar_rafaga

BASE = "https://s.example.net/media/DATA/rawson/11/202606/W15"


def test_multicarril_va_a_revision_sin_descargar(tmp_path):
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg", f"{BASE}_002B.jpg"],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        plantillas={},
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    assert "carril" in v.motivo.lower()


def test_camara_sin_calibrar_va_a_revision(tmp_path):
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg", f"{BASE}_002A.jpg"],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        plantillas={},
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    assert "calibr" in v.motivo.lower()


def test_rafaga_vacia_va_a_revision(tmp_path):
    v = analizar_rafaga(
        urls=[],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        plantillas={},
        api_key="x",
    )
    assert v.decision is Decision.REVISION


def test_error_de_descarga_va_a_revision(tmp_path):
    repo = RepositorioCamaras(tmp_path / "c.json")
    repo.guardar(
        ConfigCamara(
            clave="rawson/11/A",
            linea=LineaDetencion(0, 800, 2560, 800),
            tolerancia_px=15,
            margen_acta=3,
            margen_video=5,
        )
    )
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg?se=2020-01-01T00%3A00%3A00Z"],
        repo_camaras=repo,
        plantillas={},
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    assert "sas" in v.motivo.lower() or "venc" in v.motivo.lower()
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_veredicto.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/veredicto.py
"""Orquestación: de una lista de URLs a un veredicto.

Regla global: TODO error termina en REVISION. Nunca en un veredicto por defecto.
"""

import cv2
import httpx
import numpy as np
from pydantic import BaseModel

from triage.camaras import CamaraNoCalibrada, RepositorioCamaras, clave_camara
from triage.cruce import CruceMarginal, analizar_cruce
from triage.descarga import FrameNoDisponible, SASVencido, descargar_rafaga
from triage.dominio import Decision, EstadoSemaforo, Frame, Visibilidad
from triage.evidencia import seleccionar_evidencia
from triage.overlay.lector import TIRIlegible, leer_tir
from triage.patente import leer_patente
from triage.rafaga import es_multicarril, parsear_rafaga
from triage.vehiculos import detectar_trazas


class Formulario(BaseModel):
    dominio: str | None = None
    camara: str | None = None
    foto1: int | None = None
    foto2: int | None = None
    fotoVideoDesde: int | None = None
    fotoVideoHasta: int | None = None


class Veredicto(BaseModel):
    decision: Decision
    motivo: str
    frame_cruce: int | None = None
    tir: float | None = None
    semaforo: EstadoSemaforo = EstadoSemaforo.ND
    coincide: bool | None = None
    patente: str | None = None
    patente_score: float = 0.0
    patente_valida: bool = False
    calidad_foto1: str | None = None
    formulario: Formulario = Formulario()


def _revision(motivo: str) -> Veredicto:
    return Veredicto(decision=Decision.REVISION, motivo=motivo)


def analizar_rafaga(
    urls: list[str],
    repo_camaras: RepositorioCamaras,
    plantillas: dict[str, np.ndarray],
    api_key: str,
) -> Veredicto:
    frames_url = parsear_rafaga(urls)
    if not frames_url:
        return _revision("la ráfaga no contiene frames reconocibles")

    if es_multicarril(frames_url):
        return _revision("la ráfaga mezcla frames de más de un carril")

    clave = clave_camara(frames_url[0].url)
    try:
        config = repo_camaras.obtener(clave)
    except CamaraNoCalibrada as e:
        return _revision(str(e))

    try:
        crudos = descargar_rafaga(frames_url)
    except SASVencido as e:
        return _revision(f"no se pudieron descargar los frames: {e}")
    except FrameNoDisponible as e:
        return _revision(f"no se pudieron descargar los frames: {e}")

    imagenes = {
        i: cv2.imdecode(np.frombuffer(b, np.uint8), cv2.IMREAD_COLOR)
        for i, b in crudos.items()
    }
    if any(img is None for img in imagenes.values()):
        return _revision("algún frame no se pudo decodificar")

    try:
        frames = [Frame(indice=i, tir=leer_tir(imagenes[i], plantillas)) for i in sorted(imagenes)]
    except TIRIlegible as e:
        return _revision(f"TIR ilegible: {e}")

    alto, ancho = next(iter(imagenes.values())).shape[:2]
    try:
        resultado_cruce = analizar_cruce(
            trazas=detectar_trazas(imagenes),
            linea=config.linea,
            tolerancia_px=config.tolerancia_px,
            tamano=(ancho, alto),
        )
    except CruceMarginal as e:
        return _revision(str(e))

    cruce, visibilidad = resultado_cruce if resultado_cruce else (None, None)
    resultado = seleccionar_evidencia(
        frames=frames,
        cruce=cruce,
        visibilidad=visibilidad or Visibilidad(v_completo=None, v_parcial=None),
        margen_acta=config.margen_acta,
        margen_video=config.margen_video,
    )

    veredicto = Veredicto(decision=resultado.decision, motivo=resultado.motivo)
    if resultado.decision is not Decision.INFRACCION or resultado.evidencia is None:
        return veredicto

    tir_por_indice = {f.indice: f.tir for f in frames}
    ev = resultado.evidencia

    with httpx.Client() as client:
        patente = leer_patente(crudos[ev.foto1], api_key=api_key, client=client)
    if not patente.formato_valido:
        veredicto = veredicto.model_copy(
            update={
                "decision": Decision.REVISION,
                "motivo": "no se reconoció una patente con formato argentino válido",
            }
        )

    return veredicto.model_copy(
        update={
            "frame_cruce": cruce.c_inicio,
            "tir": tir_por_indice[cruce.c_inicio],
            "patente": patente.texto,
            "patente_score": patente.score,
            "patente_valida": patente.formato_valido,
            "calidad_foto1": ev.calidad_foto1.value,
            "formulario": Formulario(
                dominio=patente.texto,
                camara=frames_url[0].camara,
                foto1=ev.foto1,
                foto2=ev.foto2,
                fotoVideoDesde=ev.video_desde,
                fotoVideoHasta=ev.video_hasta,
            ),
        }
    )
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_veredicto.py -v`
Expected: PASS (4 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/veredicto.py tests/test_veredicto.py
git commit -m "feat: orquestación del veredicto"
```

---

## Task 14: Registro SQLite

**Files:**
- Create: `src/triage/registro.py`, `tests/test_registro.py`

**Interfaces:**
- Produces:
  - `Registro(ruta)` con `.registrar_veredicto(evento_id, veredicto, ciego) -> int`,
    `.registrar_decision(fila_id, decision_humana)`, `.obtener(fila_id)`, `.metricas()`
  - `es_ciego(evento_id: str, cada: int = 10) -> bool`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_registro.py
from triage.dominio import Decision
from triage.registro import Registro, es_ciego
from triage.veredicto import Formulario, Veredicto


def veredicto_ok() -> Veredicto:
    return Veredicto(
        decision=Decision.INFRACCION,
        motivo="cruzó con el rojo iniciado hace 1.4s",
        frame_cruce=12,
        tir=1.4,
        patente="AB123CD",
        patente_score=0.94,
        patente_valida=True,
        formulario=Formulario(dominio="AB123CD", foto1=4, foto2=9,
                              fotoVideoDesde=4, fotoVideoHasta=11),
    )


def test_guarda_y_recupera_un_veredicto(tmp_path):
    r = Registro(tmp_path / "registro.db")
    fila = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=False)
    guardado = r.obtener(fila)
    assert guardado["evento_id"] == "evt-1"
    assert guardado["decision"] == "INFRACCION"
    assert guardado["tir"] == 1.4


def test_registra_la_decision_humana(tmp_path):
    r = Registro(tmp_path / "registro.db")
    fila = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    r.registrar_decision(fila, "RECHAZADO")
    assert r.obtener(fila)["decision_humana"] == "RECHAZADO"


def test_metricas_cuentan_solo_los_ciegos(tmp_path):
    r = Registro(tmp_path / "registro.db")
    f1 = r.registrar_veredicto("evt-1", veredicto_ok(), ciego=True)
    r.registrar_decision(f1, "APROBADO")
    f2 = r.registrar_veredicto("evt-2", veredicto_ok(), ciego=True)
    r.registrar_decision(f2, "RECHAZADO")
    f3 = r.registrar_veredicto("evt-3", veredicto_ok(), ciego=False)
    r.registrar_decision(f3, "RECHAZADO")

    m = r.metricas()
    assert m["ciegos"] == 2
    assert m["coincidencias"] == 1


def test_muestreo_ciego_es_estable_para_el_mismo_evento():
    assert es_ciego("evt-1") == es_ciego("evt-1")


def test_muestreo_ciego_toma_aproximadamente_uno_de_cada_diez():
    ciegos = sum(es_ciego(f"evt-{i}") for i in range(1000))
    assert 60 <= ciegos <= 140
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_registro.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/registro.py
"""Persistencia de veredictos y decisiones humanas.

Es el dataset que el proyecto construye hacia adelante, y la base para decidir
si automatizar. El muestreo ciego es la única medición no contaminada por
anclaje, así que tiene que estar operativo desde el primer día.
"""

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from triage.veredicto import Veredicto

VERSION_CODIGO = "0.1.0"

ESQUEMA = """
CREATE TABLE IF NOT EXISTS eventos (
    id                INTEGER PRIMARY KEY AUTOINCREMENT,
    evento_id         TEXT NOT NULL,
    momento           TEXT NOT NULL,
    version_codigo    TEXT NOT NULL,
    ciego             INTEGER NOT NULL,
    decision          TEXT NOT NULL,
    motivo            TEXT NOT NULL,
    frame_cruce       INTEGER,
    tir               REAL,
    semaforo          TEXT,
    coincide          INTEGER,
    patente           TEXT,
    patente_score     REAL,
    patente_valida    INTEGER,
    calidad_foto1     TEXT,
    formulario_json   TEXT NOT NULL,
    decision_humana   TEXT
);
CREATE INDEX IF NOT EXISTS idx_eventos_evento_id ON eventos(evento_id);
"""


def es_ciego(evento_id: str, cada: int = 10) -> bool:
    """Muestreo determinístico: el mismo evento siempre cae igual.

    Determinístico y no aleatorio para que reabrir un evento no cambie si estaba
    tapado o no.
    """
    digest = hashlib.sha256(evento_id.encode("utf-8")).digest()
    return (int.from_bytes(digest[:4], "big") % cada) == 0


class Registro:
    def __init__(self, ruta: Path) -> None:
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with self._conexion() as con:
            con.executescript(ESQUEMA)

    def _conexion(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.ruta)
        con.row_factory = sqlite3.Row
        return con

    def registrar_veredicto(self, evento_id: str, veredicto: Veredicto, ciego: bool) -> int:
        with self._conexion() as con:
            cursor = con.execute(
                """
                INSERT INTO eventos (
                    evento_id, momento, version_codigo, ciego, decision, motivo,
                    frame_cruce, tir, semaforo, coincide, patente, patente_score,
                    patente_valida, calidad_foto1, formulario_json
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                """,
                (
                    evento_id,
                    datetime.now(UTC).isoformat(),
                    VERSION_CODIGO,
                    int(ciego),
                    veredicto.decision.value,
                    veredicto.motivo,
                    veredicto.frame_cruce,
                    veredicto.tir,
                    veredicto.semaforo.value,
                    None if veredicto.coincide is None else int(veredicto.coincide),
                    veredicto.patente,
                    veredicto.patente_score,
                    int(veredicto.patente_valida),
                    veredicto.calidad_foto1,
                    json.dumps(veredicto.formulario.model_dump()),
                ),
            )
            return int(cursor.lastrowid)

    def registrar_decision(self, fila_id: int, decision_humana: str) -> None:
        with self._conexion() as con:
            con.execute(
                "UPDATE eventos SET decision_humana = ? WHERE id = ?",
                (decision_humana, fila_id),
            )

    def obtener(self, fila_id: int) -> dict:
        with self._conexion() as con:
            fila = con.execute("SELECT * FROM eventos WHERE id = ?", (fila_id,)).fetchone()
        return dict(fila) if fila else {}

    def metricas(self) -> dict:
        """Las dos preguntas del spec: falsos negativos y tasa de abstención."""
        equivalente = {"INFRACCION": "APROBADO", "NO_INFRACCION": "RECHAZADO"}
        with self._conexion() as con:
            filas = con.execute(
                "SELECT decision, decision_humana FROM eventos "
                "WHERE ciego = 1 AND decision_humana IS NOT NULL"
            ).fetchall()
            total = con.execute("SELECT COUNT(*) AS n FROM eventos").fetchone()["n"]
            abstenciones = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision = 'REVISION'"
            ).fetchone()["n"]

        coincidencias = sum(
            1 for f in filas if equivalente.get(f["decision"]) == f["decision_humana"]
        )
        falsos_negativos = sum(
            1
            for f in filas
            if f["decision"] == "NO_INFRACCION" and f["decision_humana"] == "APROBADO"
        )
        return {
            "total": total,
            "ciegos": len(filas),
            "coincidencias": coincidencias,
            "falsos_negativos": falsos_negativos,
            "tasa_abstencion": abstenciones / total if total else 0.0,
        }
```

- [ ] **Step 4: Correr y verificar que pasan**

Run: `uv run pytest tests/test_registro.py -v`
Expected: PASS (5 tests)

- [ ] **Step 5: Commit**

```bash
git add src/triage/registro.py tests/test_registro.py
git commit -m "feat: registro SQLite con muestreo ciego"
```

---

## Task 15: API FastAPI

**Files:**
- Create: `src/triage/api.py`, `tests/test_api.py`

**Interfaces:**
- Consumes: `analizar_rafaga`, `Registro`, `es_ciego`, `RepositorioCamaras`
- Produces: endpoints `GET /salud`, `POST /analizar`, `POST /decision`, `POST /calibrar`, `GET /metricas`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_api.py
from fastapi.testclient import TestClient

from triage.api import crear_app


def cliente(tmp_path) -> TestClient:
    return TestClient(crear_app(directorio_datos=tmp_path, api_key="x"))


def test_salud_responde(tmp_path):
    r = cliente(tmp_path).get("/salud")
    assert r.status_code == 200
    assert r.json()["estado"] == "ok"


def test_analizar_multicarril_devuelve_revision(tmp_path):
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    r = cliente(tmp_path).post(
        "/analizar",
        json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg", f"{base}_002B.jpg"]},
    )
    assert r.status_code == 200
    assert r.json()["veredicto"]["decision"] == "REVISION"
    assert "fila_id" in r.json()


def test_analizar_informa_si_el_evento_es_ciego(tmp_path):
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    r = cliente(tmp_path).post(
        "/analizar", json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg"]}
    )
    assert isinstance(r.json()["ciego"], bool)


def test_registrar_decision_humana(tmp_path):
    c = cliente(tmp_path)
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    fila = c.post(
        "/analizar", json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg"]}
    ).json()["fila_id"]
    r = c.post("/decision", json={"fila_id": fila, "decision_humana": "RECHAZADO"})
    assert r.status_code == 200


def test_calibrar_guarda_la_linea(tmp_path):
    c = cliente(tmp_path)
    r = c.post(
        "/calibrar",
        json={"clave": "rawson/11/A", "x1": 0, "y1": 800, "x2": 2560, "y2": 800},
    )
    assert r.status_code == 200
    assert (tmp_path / "camaras.json").exists()


def test_metricas_responde(tmp_path):
    r = cliente(tmp_path).get("/metricas")
    assert r.status_code == 200
    assert "tasa_abstencion" in r.json()
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_api.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/api.py
"""Endpoint local. No sabe nada del sitio web: recibe URLs, devuelve veredictos."""

from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from triage.camaras import ConfigCamara, LineaDetencion, RepositorioCamaras
from triage.overlay.digitos import cargar_plantillas
from triage.registro import Registro, es_ciego
from triage.veredicto import analizar_rafaga


class PedidoAnalisis(BaseModel):
    evento_id: str
    urls: list[str]


class PedidoDecision(BaseModel):
    fila_id: int
    decision_humana: str


class PedidoCalibracion(BaseModel):
    clave: str
    x1: int
    y1: int
    x2: int
    y2: int
    tolerancia_px: int = 15
    margen_acta: int = 3
    margen_video: int = 5


def crear_app(directorio_datos: Path, api_key: str, directorio_plantillas: Path | None = None) -> FastAPI:
    app = FastAPI(title="Triage de multas — servicio local")

    # La extensión corre en el contexto del sitio, así que necesita CORS.
    app.add_middleware(
        CORSMiddleware,
        allow_origins=["https://sitve.com", "https://vial-argentina.com.ar"],
        allow_methods=["*"],
        allow_headers=["*"],
    )

    repo = RepositorioCamaras(Path(directorio_datos) / "camaras.json")
    registro = Registro(Path(directorio_datos) / "registro.db")
    ruta_plantillas = Path(directorio_plantillas or "plantillas")
    plantillas = cargar_plantillas(ruta_plantillas) if ruta_plantillas.exists() else {}

    @app.get("/salud")
    def salud() -> dict:
        return {"estado": "ok", "plantillas": len(plantillas)}

    @app.post("/analizar")
    def analizar(pedido: PedidoAnalisis) -> dict:
        veredicto = analizar_rafaga(
            urls=pedido.urls,
            repo_camaras=repo,
            plantillas=plantillas,
            api_key=api_key,
        )
        ciego = es_ciego(pedido.evento_id)
        fila_id = registro.registrar_veredicto(pedido.evento_id, veredicto, ciego)
        return {
            "fila_id": fila_id,
            "ciego": ciego,
            "veredicto": veredicto.model_dump(mode="json"),
        }

    @app.post("/decision")
    def decision(pedido: PedidoDecision) -> dict:
        registro.registrar_decision(pedido.fila_id, pedido.decision_humana)
        return {"estado": "ok"}

    @app.post("/calibrar")
    def calibrar(pedido: PedidoCalibracion) -> dict:
        repo.guardar(
            ConfigCamara(
                clave=pedido.clave,
                linea=LineaDetencion(pedido.x1, pedido.y1, pedido.x2, pedido.y2),
                tolerancia_px=pedido.tolerancia_px,
                margen_acta=pedido.margen_acta,
                margen_video=pedido.margen_video,
            )
        )
        return {"estado": "ok", "clave": pedido.clave}

    @app.get("/metricas")
    def metricas() -> dict:
        return registro.metricas()

    return app
```

- [ ] **Step 4: Agregar el punto de entrada**

```python
# src/triage/__main__.py
"""Uso: uv run python -m triage"""

import os
from pathlib import Path

import uvicorn

from triage.api import crear_app

app = crear_app(
    directorio_datos=Path(os.environ.get("TRIAGE_DATOS", "datos")),
    api_key=os.environ["PLATE_RECOGNIZER_TOKEN"],
)

if __name__ == "__main__":
    uvicorn.run(app, host="127.0.0.1", port=8000)
```

El token va por variable de entorno, nunca hardcodeado. El de la extensión está commiteado en su repo y conviene rotarlo.

- [ ] **Step 5: Agregar la dependencia de tests y correr**

```bash
uv pip install httpx  # ya está; TestClient lo usa
uv run pytest tests/ -v
```

Expected: PASS — toda la suite.

- [ ] **Step 6: Commit**

```bash
git add src/triage/api.py src/triage/__main__.py tests/test_api.py
git commit -m "feat: endpoint local del servicio de triage"
```

---

## Task 16: Endpoint del escalón 1 — solo overlay

El escalón 1 muestra la tira de frames con su TIR y bloquea los que están en amarillo,
pero **no corre detección de vehículos**. Necesita su propio endpoint: barato, rápido y
sin dependencia de calibración.

**Files:**
- Create: `src/triage/overlay_rafaga.py`, `tests/test_overlay_rafaga.py`
- Modify: `src/triage/api.py` (agregar `POST /rafaga`)

**Interfaces:**
- Consumes: `parsear_rafaga`, `es_multicarril`, `descargar_rafaga`, `leer_tir`
- Produces:
  - `FrameOverlay(indice, tir, en_rojo, apto_para_acta)`
  - `LecturaRafaga(multicarril, primer_frame_rojo, frames, error)`
  - `leer_overlay_rafaga(urls, plantillas) -> LecturaRafaga`

- [ ] **Step 1: Escribir los tests**

```python
# tests/test_overlay_rafaga.py
from triage.overlay_rafaga import leer_overlay_rafaga

BASE = "https://s.example.net/media/DATA/rawson/11/202606/W15"


def test_multicarril_se_reporta_sin_descargar():
    r = leer_overlay_rafaga([f"{BASE}_001A.jpg", f"{BASE}_002B.jpg"], plantillas={})
    assert r.multicarril is True
    assert r.frames == []


def test_rafaga_vacia_reporta_error():
    r = leer_overlay_rafaga([], plantillas={})
    assert r.error is not None
    assert r.frames == []


def test_sin_plantillas_reporta_error():
    r = leer_overlay_rafaga([f"{BASE}_001A.jpg"], plantillas={})
    assert r.error is not None
```

- [ ] **Step 2: Correr y verificar que fallan**

Run: `uv run pytest tests/test_overlay_rafaga.py -v`
Expected: FAIL con `ModuleNotFoundError`

- [ ] **Step 3: Implementar**

```python
# src/triage/overlay_rafaga.py
"""Lectura de overlay de una ráfaga completa, sin detección de vehículos.

Es lo que consume el escalón 1: la tira de frames con su TIR, para que el
operador elija foto1 y foto2 a mano sin poder equivocarse de fase.
"""

import cv2
import numpy as np
from pydantic import BaseModel

from triage.descarga import FrameNoDisponible, SASVencido, descargar_rafaga
from triage.overlay.lector import TIRIlegible, leer_tir
from triage.rafaga import es_multicarril, parsear_rafaga


class FrameOverlay(BaseModel):
    indice: int
    tir: float
    en_rojo: bool
    apto_para_acta: bool


class LecturaRafaga(BaseModel):
    multicarril: bool = False
    primer_frame_rojo: int | None = None
    frames: list[FrameOverlay] = []
    error: str | None = None


def leer_overlay_rafaga(
    urls: list[str], plantillas: dict[str, np.ndarray]
) -> LecturaRafaga:
    frames_url = parsear_rafaga(urls)
    if not frames_url:
        return LecturaRafaga(error="la ráfaga no contiene frames reconocibles")

    if es_multicarril(frames_url):
        return LecturaRafaga(multicarril=True)

    if not plantillas:
        return LecturaRafaga(error="no hay plantillas de dígitos cargadas")

    try:
        crudos = descargar_rafaga(frames_url)
    except (SASVencido, FrameNoDisponible) as e:
        return LecturaRafaga(error=f"no se pudieron descargar los frames: {e}")

    lecturas: list[FrameOverlay] = []
    for indice in sorted(crudos):
        imagen = cv2.imdecode(np.frombuffer(crudos[indice], np.uint8), cv2.IMREAD_COLOR)
        if imagen is None:
            return LecturaRafaga(error=f"el frame {indice} no se pudo decodificar")
        try:
            tir = leer_tir(imagen, plantillas)
        except TIRIlegible as e:
            return LecturaRafaga(error=f"TIR ilegible en el frame {indice}: {e}")
        lecturas.append(
            FrameOverlay(indice=indice, tir=tir, en_rojo=tir > 0, apto_para_acta=tir > 0)
        )

    rojos = [f.indice for f in lecturas if f.en_rojo]
    return LecturaRafaga(
        primer_frame_rojo=min(rojos) if rojos else None,
        frames=lecturas,
    )
```

- [ ] **Step 4: Agregar el endpoint**

En `src/triage/api.py`, dentro de `crear_app`:

```python
    @app.post("/rafaga")
    def rafaga(pedido: PedidoAnalisis) -> dict:
        """Escalón 1: tira de frames con TIR, sin detección de vehículos."""
        return leer_overlay_rafaga(pedido.urls, plantillas).model_dump(mode="json")
```

Y el import correspondiente:

```python
from triage.overlay_rafaga import leer_overlay_rafaga
```

- [ ] **Step 5: Agregar el test del endpoint**

```python
# agregar a tests/test_api.py
def test_rafaga_devuelve_la_tira(tmp_path):
    base = "https://s.example.net/media/DATA/rawson/11/202606/W15"
    r = cliente(tmp_path).post(
        "/rafaga", json={"evento_id": "evt-1", "urls": [f"{base}_001A.jpg", f"{base}_002B.jpg"]}
    )
    assert r.status_code == 200
    assert r.json()["multicarril"] is True
```

- [ ] **Step 6: Correr y verificar que pasan**

Run: `uv run pytest tests/test_overlay_rafaga.py tests/test_api.py -v`
Expected: PASS

- [ ] **Step 7: Commit**

```bash
git add src/triage/overlay_rafaga.py src/triage/api.py tests/
git commit -m "feat: endpoint de lectura de overlay para el escalón 1"
```

---

## Verificación final

- [ ] **Correr la suite completa con cobertura**

```bash
uv run pytest tests/ --cov=triage --cov-report=term-missing
```

- [ ] **Levantar el servicio y probarlo a mano**

```bash
export PLATE_RECOGNIZER_TOKEN=...
uv run python -m triage
curl http://127.0.0.1:8000/salud
```

- [ ] **Correr el pipeline completo sobre la ráfaga de fixtures**

Calibrar la cámara de la fixture con `POST /calibrar`, después `POST /analizar` con sus URLs, y comparar el veredicto contra lo que dice el manifest que hizo el humano en la Task 1. **Esta es la única prueba que vale de verdad.**

---

## Qué queda fuera de este plan

- **La extensión** (tira de frames, veredicto en pantalla, llenado del formulario, muestreo ciego en la UI). Es el Plan 2 y depende de que este servicio funcione.
- **Verificación cruzada del semáforo por posición de lámpara.** Fase 6 del spec, opcional y desactivada por defecto.
- **Persistencia de los bytes de los frames** para backtesting. El spec la pide; conviene agregarla cuando haya volumen real que justifique el espacio en disco.
