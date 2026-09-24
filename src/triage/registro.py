"""Persistencia de veredictos y decisiones humanas.

Es el dataset que el proyecto construye hacia adelante, y la base para decidir
si automatizar. El muestreo ciego es la única medición no contaminada por
anclaje, así que tiene que estar operativo desde el primer día.
"""

import hashlib
import json
import re
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

from triage.veredicto import Veredicto

VERSION_CODIGO = "0.1.0"

# `SALTEADO` no es una decision: es la ausencia de una, y por eso queda fuera de
# la comparacion contra el motor.
# La aprobacion de una persona.
APROBADO = "APROBADO"

SALTEADO = "SALTEADO"

# El salteo que hace el asistente solo, sin que nadie mire el caso. Se guarda
# distinto del salteo de una persona a proposito: un salteo humano dice algo -que
# el caso no era obvio tampoco para ella- y este no dice nada del caso, solo dice
# que el motor no lo llamo infraccion. Contarlos juntos inflaria una cifra que se
# lee como criterio humano.
SALTEADO_BOT = "SALTEADO_BOT"

# La aprobacion que hace el asistente solo. Se guarda distinta de la humana por el
# mismo motivo que el salteo, y por uno mas grave: si se contaran juntas, la tasa
# de coincidencia daria perfecta para siempre -el motor estaria comparandose
# consigo mismo- y esa cifra es la que se lee para decidir si el sistema anda.
APROBADO_BOT = "APROBADO_BOT"

# La aprobacion PARCIAL: el asistente emitio algunas actas de la rafaga y cerro el
# caso dejando algun vehiculo SIN multar -patente ilegible, o el TIR del cruce sin
# determinar-.
#
# Tiene su propio valor porque es la unica forma de contar multas que se dejan de
# emitir. El caso queda cerrado y no vuelve a aparecer, asi que ese vehiculo no lo
# va a mirar nadie: sin separar esta cifra de APROBADO_BOT, un caso que emitio 2 de
# 3 actas se ve identico a uno que emitio las 3 y la perdida es invisible.
APROBADO_PARCIAL_BOT = "APROBADO_PARCIAL_BOT"

# El bot anulo el caso solo. `RECHAZADO` a secas es lo que ya anota el portal
# cuando una persona aprieta Anular (`DESENLACES` en `asistente.js`), asi que el
# nombre sale de `nombreDelDesenlace` sin tocar nada. Se separa del humano por lo
# mismo que APROBADO_BOT: no es la opinion de una persona sobre el veredicto, es
# el propio veredicto ejecutado, y contarlo como coincidencia mide al motor
# contra si mismo.
RECHAZADO_BOT = "RECHAZADO_BOT"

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
"""

# Una fila por caso, no por análisis. El índice viejo no era único y no se puede
# convertir en su lugar: `CREATE UNIQUE INDEX IF NOT EXISTS` con el mismo nombre
# ve que el nombre existe y no hace nada, dejando la base sin la restricción y al
# UPSERT sin a qué agarrarse. Por eso se tira el viejo y se crea otro con nombre
# propio.
INDICE_UNICO = """
DROP INDEX IF EXISTS idx_eventos_evento_id;
CREATE UNIQUE INDEX IF NOT EXISTS idx_eventos_evento_id_unico
    ON eventos(evento_id);
"""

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


def es_ciego(evento_id: str, cada: int = 10) -> bool:
    """Muestreo determinístico: el mismo evento siempre cae igual.

    Determinístico y no aleatorio para que reabrir un evento no cambie si estaba
    tapado o no.
    """
    digest = hashlib.sha256(evento_id.encode("utf-8")).digest()
    return (int.from_bytes(digest[:4], "big") % cada) == 0


def _colapsar_duplicados(con: sqlite3.Connection) -> None:
    """Deja una sola fila por evento en una base vieja, antes del índice único.

    Hasta esta versión cada análisis insertaba una fila, así que las bases que ya
    están en uso traen duplicados y el índice único no se podría crear sobre
    ellas. Levantar una excepción ahí dejaría al operador sin servicio, que es
    justo lo que el proyecto no quiere.

    Sobrevive la fila más reciente, que es la del código más nuevo, y hereda la
    `decision_humana` que se hubiera anotado en cualquiera de las otras: la
    decisión se registró contra la fila que existía en ese momento, no
    necesariamente la última, y es el dato que no se puede reconstruir.
    """
    hay_duplicados = con.execute(
        "SELECT 1 FROM eventos GROUP BY evento_id HAVING COUNT(*) > 1 LIMIT 1"
    ).fetchone()
    if hay_duplicados is None:
        return

    con.execute(
        """
        UPDATE eventos SET decision_humana = COALESCE(decision_humana, (
            SELECT vieja.decision_humana FROM eventos AS vieja
            WHERE vieja.evento_id = eventos.evento_id
              AND vieja.decision_humana IS NOT NULL
            ORDER BY vieja.id DESC LIMIT 1
        ))
        WHERE id IN (SELECT MAX(id) FROM eventos GROUP BY evento_id)
        """
    )
    con.execute(
        "DELETE FROM eventos "
        "WHERE id NOT IN (SELECT MAX(id) FROM eventos GROUP BY evento_id)"
    )


# De dónde sale la FASE ROJA de un evento. La ruta trae la localidad, el número de
# la esquina y una carpeta `<esquina><AAAAMMDDhhmmss>_T<nnn>`. El sello de catorce
# cifras es el de la fase: la cámara dispara un evento por cada vehículo que
# detecta (`_T001`, `_T003`...) y todos los de la misma fase lo comparten, igual
# que los dos carriles de la esquina, que sólo difieren en el sufijo del archivo.
FASE_DEL_EVENTO = re.compile(
    r"/FOTOS/(?P<localidad>[^/]+)/\d+/(?P<esquina>[^/]+)/(?P=esquina)(?P<sello>\d{14})_T\d+"
)


def fase_de(evento_id: str) -> str | None:
    """La fase roja a la que pertenece un evento, o `None` si el id no se entiende."""
    m = FASE_DEL_EVENTO.search(evento_id or "")
    return f"{m['localidad']}/{m['esquina']}/{m['sello']}" if m else None


class Registro:
    def __init__(self, ruta: Path) -> None:
        self.ruta = Path(ruta)
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        with self._conexion() as con:
            con.executescript(ESQUEMA)
            _colapsar_duplicados(con)
            con.executescript(INDICE_UNICO)
            # TODAS las patentes con acta del veredicto, no sólo la primera. Se
            # agrega con ALTER porque las bases ya creadas no la tienen.
            columnas = {f["name"] for f in con.execute("PRAGMA table_info(eventos)")}
            if "patentes_json" not in columnas:
                con.execute("ALTER TABLE eventos ADD COLUMN patentes_json TEXT")
            # Las bases viejas no la tienen; `IF NOT EXISTS` la crea sin tocar nada.
            con.executescript(ESQUEMA_CORRECCIONES)

    def _conexion(self) -> sqlite3.Connection:
        con = sqlite3.connect(self.ruta)
        con.row_factory = sqlite3.Row
        return con

    def registrar_veredicto(
        self, evento_id: str, veredicto: Veredicto, ciego: bool
    ) -> int:
        """Guarda el veredicto del evento. Una fila por caso, no por análisis.

        Volver a analizar el mismo evento —un F5, una vuelta atrás, reabrirlo, o
        recargar después de calibrar la cámara, que es la única forma de
        re-analizar— actualiza la fila en vez de agregar otra. Con una fila por
        carga de página, `total` y `tasa_abstencion` se calculaban sobre visitas
        y no sobre casos, y el flujo de calibración perezosa generaba duplicados
        por diseño.

        `decision_humana` queda fuera del UPDATE a propósito: puede haberse
        anotado antes de este reanálisis y es lo que sostiene la medición del
        modo ciego. `ciego` sí se actualiza, pero no cambia: sale de un hash del
        `evento_id`, así que el mismo evento siempre cae del mismo lado.
        """
        with self._conexion() as con:
            con.execute(
                """
                INSERT INTO eventos (
                    evento_id, momento, version_codigo, ciego, decision, motivo,
                    frame_cruce, tir, semaforo, coincide, patente, patente_score,
                    patente_valida, calidad_foto1, formulario_json, patentes_json
                ) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
                ON CONFLICT(evento_id) DO UPDATE SET
                    momento         = excluded.momento,
                    version_codigo  = excluded.version_codigo,
                    ciego           = excluded.ciego,
                    decision        = excluded.decision,
                    motivo          = excluded.motivo,
                    frame_cruce     = excluded.frame_cruce,
                    tir             = excluded.tir,
                    semaforo        = excluded.semaforo,
                    coincide        = excluded.coincide,
                    patente         = excluded.patente,
                    patente_score   = excluded.patente_score,
                    patente_valida  = excluded.patente_valida,
                    calidad_foto1   = excluded.calidad_foto1,
                    formulario_json = excluded.formulario_json,
                    patentes_json   = excluded.patentes_json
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
                    json.dumps(
                        [a.patente for a in veredicto.actas if a.patente]
                        or ([veredicto.patente] if veredicto.patente else [])
                    ),
                ),
            )
            # `lastrowid` no sirve acá: en el camino del UPDATE no apunta a la
            # fila del evento. La identidad de la fila es el `evento_id`.
            fila = con.execute(
                "SELECT id FROM eventos WHERE evento_id = ?", (evento_id,)
            ).fetchone()
            return int(fila["id"])

    # Cuantas multas hacia atras se miran para detectar una repetida. UNA.
    #
    # Estuvo en veinte y el operador lo bajo, con razon: un mismo vehiculo puede
    # infringir varias veces, y una ventana ancha se traga esas infracciones
    # legitimas. La ventana no esta para detectar reincidentes sino para atajar el
    # duplicado inmediato, que es lo unico que se puede afirmar sin mirar el caso:
    # el mismo cruce visto por la otra camara de la esquina, servido a continuacion.
    #
    # El costo de que sea uno: si la cola mete cualquier otro caso entre los dos
    # eventos del mismo cruce, el duplicado pasa. Se elige igual, porque el error
    # en la otra direccion -frenar una infraccion real por parecerse a una vieja-
    # es el que pierde multas, y de eso hubo demasiado hoy.
    ULTIMAS_MULTAS = 1

    def patentes_multadas(self, cuantas: int = ULTIMAS_MULTAS) -> set[str]:
        """Las patentes de las ultimas multas emitidas.

        POR QUE HACE FALTA

        Dos caminos llevan a multar dos veces por un mismo cruce, y ninguno es
        raro:

        - Las camaras `A` y `B` de una esquina miran la misma calzada y capturan al
          mismo vehiculo en el mismo cruce. Son dos eventos distintos, con dos
          `evento_id` distintos, y una sola infraccion.
        - La cola devuelve los casos que el asistente saltea, asi que un caso vuelve
          a aparecer. Medido el 20/08: de 205 analisis de ese dia, la enorme mayoria
          eran re-analisis de casos ya vistos.

        Se mira la PATENTE y no el `evento_id` justamente por el primero: el mismo
        vehiculo bajo otro id es el caso que un guard por evento no ve.

        Solo cuentan las aprobadas -las que emitieron un acta-. Un caso salteado no
        multo a nadie y no tiene por que bloquear al siguiente.
        """
        with self._conexion() as con:
            filas = con.execute(
                "SELECT patente FROM eventos "
                "WHERE patente IS NOT NULL AND patente != '' "
                "AND decision_humana IN (?, ?, ?) "
                "ORDER BY id DESC LIMIT ?",
                (APROBADO, APROBADO_BOT, APROBADO_PARCIAL_BOT, int(cuantas)),
            ).fetchall()
        return {f["patente"] for f in filas}

    def patentes_multadas_en_la_fase(self, evento_id: str) -> set[str]:
        """Las patentes que ya tienen un acta emitida en la MISMA fase roja.

        POR QUÉ HACE FALTA, MEDIDO EL 21/09

        De 182 actas aprobadas ese día, cuatro patentes salieron multadas DOS
        veces por el mismo cruce: `AD424EV` en `813…182538_T001` y `_T003`,
        `DSK481`, `AH996IV` y `AB310QZ`. La cámara dispara un evento por cada
        vehículo que detecta dentro de la misma fase roja, y la ráfaga de cada
        evento muestra a TODOS los que cruzaron: multando a todos en cada evento,
        el segundo repite al primero.

        `patentes_multadas` no las veía por dos motivos. Mira sólo la última
        multa, y entre dos eventos de la misma fase la cola mete otros casos —en
        dos de los cuatro pasó una hora—. Y la busca por `id`, que no es el
        orden de aprobación: un evento reanalizado conserva su fila vieja.

        Acá el criterio es exacto y no una ventana: misma localidad, misma
        esquina y mismo sello de fase. En una fase un vehículo cruza una vez, así
        que no se traga al reincidente, que cae en OTRA fase. Incluye al propio
        evento a propósito: una aprobación parcial lo devuelve a la cola con
        actas ya emitidas, y al reanalizarlo no hay que volver a emitirlas.
        """
        fase = fase_de(evento_id)
        if fase is None:
            return set()
        localidad, esquina, sello = fase.split("/")
        with self._conexion() as con:
            filas = con.execute(
                "SELECT evento_id, patente, patentes_json FROM eventos "
                "WHERE decision_humana IN (?, ?, ?) AND evento_id LIKE ?",
                (APROBADO, APROBADO_BOT, APROBADO_PARCIAL_BOT,
                 f"%/FOTOS/{localidad}/%/{esquina}/{esquina}{sello}_T%"),
            ).fetchall()
        patentes: set[str] = set()
        for f in filas:
            if fase_de(f["evento_id"]) != fase:
                continue
            todas = json.loads(f["patentes_json"]) if f["patentes_json"] else []
            patentes.update(p for p in (todas or [f["patente"]]) if p)
        return patentes

    def registrar_decision(self, fila_id: int, decision_humana: str) -> None:
        with self._conexion() as con:
            con.execute(
                "UPDATE eventos SET decision_humana = ? WHERE id = ?",
                (decision_humana, fila_id),
            )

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

    def obtener(self, fila_id: int) -> dict:
        with self._conexion() as con:
            fila = con.execute(
                "SELECT * FROM eventos WHERE id = ?", (fila_id,)
            ).fetchone()
        return dict(fila) if fila else {}

    def metricas(self) -> dict:
        """Las dos preguntas del spec: falsos negativos y tasa de abstención.

        Los salteados quedan afuera de la comparación. El humano no decidió, así
        que no hay contra qué comparar; meterlos contaría cada salteo como un
        error del motor. Se cuentan aparte porque dicen algo distinto y también
        útil: que el caso no era obvio tampoco para la persona.
        """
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
            total = con.execute("SELECT COUNT(*) AS n FROM eventos").fetchone()["n"]
            abstenciones = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision = 'REVISION'"
            ).fetchone()["n"]
            salteados = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision_humana = ?",
                (SALTEADO,),
            ).fetchone()["n"]
            salteados_bot = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision_humana = ?",
                (SALTEADO_BOT,),
            ).fetchone()["n"]
            aprobados_bot = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision_humana = ?",
                (APROBADO_BOT,),
            ).fetchone()["n"]
            aprobados_parciales = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision_humana = ?",
                (APROBADO_PARCIAL_BOT,),
            ).fetchone()["n"]
            rechazados_bot = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision_humana = ?",
                (RECHAZADO_BOT,),
            ).fetchone()["n"]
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

        coincidencias = sum(
            1 for f in filas if equivalente.get(f["decision"]) == f["decision_humana"]
        )
        # LOS DOS CAMINOS POR LOS QUE EL MOTOR DICE "NO SE MULTA".
        #
        # `ANULAR` es el segundo, y el irreversible. En un caso ciego el bot no
        # actua y decide el operador: si el motor iba a anular y la persona
        # aprobo, eso es exactamente un falso negativo. Contando solo
        # NO_INFRACCION, esos casos no aparecian en la cifra con la que el
        # proyecto condiciona empezar a saltear casos.
        falsos_negativos = sum(
            1
            for f in filas
            if f["decision"] in ("NO_INFRACCION", "ANULAR")
            and f["decision_humana"] == "APROBADO"
        )
        return {
            "total": total,
            "ciegos": len(filas),
            "coincidencias": coincidencias,
            "falsos_negativos": falsos_negativos,
            "salteados": salteados,
            # Aparte de los humanos a proposito: un salteo del bot no dice nada
            # del caso, solo que el motor no lo llamo infraccion. Es tambien la
            # cifra que mide cuanto trabajo se esta salteando sin que nadie mire.
            "salteados_bot": salteados_bot,
            # Multas emitidas sin que nadie las mirara. Es la cifra que dice
            # cuanta exposicion tiene el sistema: cada una es un acta contra una
            # persona real que salio del motor y de nadie mas.
            "aprobados_bot": aprobados_bot,
            # Casos que emitieron actas y cerraron dejando algun vehiculo sin
            # multar. Es la cuenta de multas que se dejan de emitir: el caso no
            # vuelve a aparecer, asi que a ese vehiculo no lo mira nadie. Si este
            # numero crece, se esta perdiendo trabajo que el motor casi resolvio.
            "aprobados_parciales": aprobados_parciales,
            # Expedientes que el bot cerro solo, sin vuelta. `RECHAZADO_BOT` esta
            # excluido de la comparacion, asi que sin este contador no habia
            # ninguna cifra que los mostrara. Es el numero que hace visible una
            # falla global -un detector caido anula la cola entera- antes de que
            # se coma el dia de trabajo.
            "rechazados_bot": rechazados_bot,
            # Cuantas actas del bot tuvo que arreglar una persona, y en que. Es el
            # dato que haria falta para discutir con numeros si algun tipo de caso
            # puede volver a aprobarse solo.
            "revision_humana": {
                "casos_aprobados": casos_aprobados,
                "casos_con_cambios": casos_con_cambios,
                "cambios_por_campo": cambios_por_campo,
                "anulaciones_por_motivo": anulaciones_por_motivo,
            },
            "tasa_abstencion": abstenciones / total if total else 0.0,
        }
