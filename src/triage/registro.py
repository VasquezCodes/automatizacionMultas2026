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

# `SALTEADO` no es una decision: es la ausencia de una, y por eso queda fuera de
# la comparacion contra el motor.
SALTEADO = "SALTEADO"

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

    def registrar_veredicto(
        self, evento_id: str, veredicto: Veredicto, ciego: bool
    ) -> int:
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
        equivalente = {"INFRACCION": "APROBADO", "NO_INFRACCION": "RECHAZADO"}
        with self._conexion() as con:
            filas = con.execute(
                "SELECT decision, decision_humana FROM eventos "
                "WHERE ciego = 1 AND decision_humana IS NOT NULL "
                "AND decision_humana != ?",
                (SALTEADO,),
            ).fetchall()
            total = con.execute("SELECT COUNT(*) AS n FROM eventos").fetchone()["n"]
            abstenciones = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision = 'REVISION'"
            ).fetchone()["n"]
            salteados = con.execute(
                "SELECT COUNT(*) AS n FROM eventos WHERE decision_humana = ?",
                (SALTEADO,),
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
            "salteados": salteados,
            "tasa_abstencion": abstenciones / total if total else 0.0,
        }
