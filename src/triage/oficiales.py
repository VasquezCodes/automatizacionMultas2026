"""El padrón de dominios oficiales: patentes que no se multan nunca.

POR QUÉ

A un vehículo oficial —policía, bomberos, ambulancia, municipal, un ministerio—
no se lo multa, y el caso se anula con el motivo `236 Vehículos Oficiales`. El
lector de inscripciones (`emergencia.py`) lo frena cuando su rotulación se lee.
Cuando no se lee, no hay texto que valga: el 21/09 se multó en `rawson/W13/B` a
una camioneta del Ministerio de Ambiente cuya leyenda mide 10 px, y ampliada diez
veces el OCR seguía leyendo solo `MF`. El cliente se quejó, como se había quejado
el 17 y el 18/09 por bomberos, policía y un municipal.

Una patente, en cambio, se lee siempre: la de esa camioneta salió con 0.999. Y
los vehículos oficiales son pocos y pasan todos los días por las mismas esquinas,
así que una lista chica cubre mucho.

CÓMO SE ALIMENTA

A mano, y a propósito. Cada queja del cliente y cada flota que el municipio
informe se agrega con:

    uv run python -m triage.oficiales agregar AG132MI --nota "camioneta MF, queja 21/09"

NO se alimenta sola desde las anulaciones por rotulación. Una lectura de texto
equivocada —un particular al lado de un patrullero, un colectivo que dice BUENOS
AIRES— metería para siempre la patente de un vehículo que sí se multa, y sus
infracciones se anularían en silencio, que es el error que nadie ve.

Es un archivo de datos (`datos/dominios_oficiales.json`), no código: se edita sin
tocar nada más, y el servicio lo relee en cada caso.
"""

import argparse
import json
import re
import sys
from datetime import date
from pathlib import Path

NOMBRE_DEL_ARCHIVO = "dominios_oficiales.json"


def normalizar(dominio: str | None) -> str:
    """El dominio como se compara: mayúsculas, sin espacios ni guiones."""
    return re.sub(r"[^A-Z0-9]", "", (dominio or "").upper())


class PadronOficiales:
    def __init__(self, ruta: Path) -> None:
        self.ruta = Path(ruta)

    def _leer(self) -> dict:
        if not self.ruta.exists():
            return {}
        return json.loads(self.ruta.read_text(encoding="utf-8"))

    def contiene(self, dominio: str | None) -> dict | None:
        """La ficha del dominio si está en el padrón, o `None`."""
        clave = normalizar(dominio)
        return self._leer().get(clave) if clave else None

    def agregar(self, dominio: str, nota: str, fuente: str = "manual",
                hoy: str | None = None) -> dict:
        clave = normalizar(dominio)
        if not clave:
            raise ValueError("el dominio está vacío")
        todos = self._leer()
        previa = todos.get(clave, {})
        todos[clave] = {
            "nota": nota,
            "fuente": fuente,
            # La primera fecha se conserva: dice desde cuándo se lo conoce.
            "desde": previa.get("desde") or hoy or date.today().isoformat(),
        }
        self.ruta.parent.mkdir(parents=True, exist_ok=True)
        self.ruta.write_text(
            json.dumps(todos, ensure_ascii=False, indent=2, sort_keys=True),
            encoding="utf-8",
        )
        return todos[clave]

    def todos(self) -> dict:
        return self._leer()


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="Padrón de dominios oficiales")
    sub = ap.add_subparsers(dest="accion", required=True)
    agregar = sub.add_parser("agregar", help="suma un dominio que no se multa")
    agregar.add_argument("dominio")
    agregar.add_argument("--nota", required=True, help="qué vehículo es y de dónde salió el dato")
    agregar.add_argument("--fuente", default="manual")
    listar = sub.add_parser("listar", help="muestra el padrón")
    for p in (agregar, listar):
        p.add_argument("--ruta", default=str(Path("datos") / NOMBRE_DEL_ARCHIVO))
    args = ap.parse_args(argv)

    padron = PadronOficiales(Path(args.ruta))
    if args.accion == "agregar":
        ficha = padron.agregar(args.dominio, nota=args.nota, fuente=args.fuente)
        print(f"{normalizar(args.dominio)}: {ficha['nota']} (desde {ficha['desde']})")
    else:
        for dominio, ficha in sorted(padron.todos().items()):
            print(f"{dominio}  {ficha.get('desde', '')}  {ficha.get('nota', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
