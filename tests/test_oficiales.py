"""El padron de dominios oficiales: patentes que no se multan nunca.

El lector de inscripciones frena al vehiculo oficial cuando su rotulacion se lee.
Cuando no se lee no hay texto que valga: el 21/09 se multo en `rawson/W13/B` a una
camioneta del Ministerio de Ambiente cuya leyenda mide 10 px, y ampliada diez
veces el OCR seguia leyendo solo `MF`. Una patente, en cambio, se lee siempre.
"""

import json

from triage.oficiales import PadronOficiales, main


def test_un_dominio_agregado_queda_en_el_padron(tmp_path):
    padron = PadronOficiales(tmp_path / "dominios_oficiales.json")
    padron.agregar("AG132MI", nota="Ministerio de Ambiente, queja del 21/09", fuente="queja")
    ficha = PadronOficiales(tmp_path / "dominios_oficiales.json").contiene("AG132MI")
    assert ficha["nota"] == "Ministerio de Ambiente, queja del 21/09"
    assert ficha["fuente"] == "queja"
    assert ficha["desde"], "queda anotado desde cuando"


def test_el_dominio_se_compara_normalizado(tmp_path):
    padron = PadronOficiales(tmp_path / "p.json")
    padron.agregar(" ag 132-mi ", nota="x")
    assert padron.contiene("AG132MI") is not None
    assert padron.contiene("ag132mi") is not None
    assert list(json.loads((tmp_path / "p.json").read_text(encoding="utf-8"))) == ["AG132MI"]


def test_lo_que_no_esta_no_esta(tmp_path):
    padron = PadronOficiales(tmp_path / "no_existe.json")
    assert padron.contiene("AB123CD") is None
    assert padron.contiene(None) is None
    assert padron.contiene("") is None


def test_agregar_dos_veces_conserva_la_primera_fecha(tmp_path):
    padron = PadronOficiales(tmp_path / "p.json")
    padron.agregar("AG132MI", nota="primera", hoy="2026-09-21")
    padron.agregar("AG132MI", nota="segunda", hoy="2026-10-01")
    ficha = padron.contiene("AG132MI")
    assert ficha["desde"] == "2026-09-21"
    assert ficha["nota"] == "segunda"


def test_se_agrega_desde_la_linea_de_comandos(tmp_path, capsys):
    ruta = tmp_path / "p.json"
    assert main(["agregar", "AG132MI", "--nota", "camioneta MF", "--ruta", str(ruta)]) == 0
    assert PadronOficiales(ruta).contiene("AG132MI")["nota"] == "camioneta MF"
    assert main(["listar", "--ruta", str(ruta)]) == 0
    assert "AG132MI" in capsys.readouterr().out
