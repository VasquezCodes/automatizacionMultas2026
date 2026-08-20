"""La comparacion entre las dos reglas de seleccion de patente.

Se testea un script, cosa que en este repo no es la norma, y el motivo es que este
script no reporta un dato: reporta un ARGUMENTO. Si la comparacion esta mal, la
cuenta sale confiadamente equivocada y decide un cambio de criterio sobre un numero
falso. Ya pasó una vez en este proyecto —"8 de 10 aciertos" que sobre las 113
imagenes de referencia eran 57%— y la leccion fue exactamente esa.

LA VERSION ANTERIOR DE ESTE SCRIPT MENTIA, y estos tests son lo que quedo de
haberlo descubierto. Comparaba lectura por FRAME y daba por cargada cualquier
lectura con formato argentino, ignorando que la patente del acta la elige
`lector_dominio.decidir` entre hasta cinco frames y que despues
`patente_local.resolver` le exige `SCORE_MINIMO` y desempate de letras ambiguas.
Con eso, las columnas de costo eran numeros inventados.
"""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from medir_seleccion_patente import (  # noqa: E402
    chapas_del_caso,
    margen_de_la_chapa,
    medir,
    patente_del_acta,
    regla_nueva,
    regla_vieja,
)

RESPUESTA_REAL = json.loads(
    (Path(__file__).parent / "datos" / "platerecognizer_812B_chapa_chilena.json")
    .read_text(encoding="utf-8")
)


def deteccion(texto, score, valido, candidatos=()):
    return {
        "texto": texto,
        "score": score,
        "formato_valido": valido,
        "candidatos": [
            {"texto": t, "score": s, "formato_valido": v} for t, s, v in candidatos
        ],
    }


def lectura(frame, *detecciones, **extra):
    return {"frame": frame, "detecciones": list(detecciones), **extra}


# --- las dos reglas, que es lo unico replicado a mano -------------------------


def test_la_regla_vieja_toma_el_primero_con_formato_y_no_el_mejor():
    detecciones = [
        deteccion("XX99YY9", 0.95, False),
        deteccion("AF123CH", 0.71, True),
        deteccion("EFG456", 0.80, True),
    ]
    assert regla_vieja(detecciones)["texto"] == "AF123CH", "el primero, no el mejor"
    assert regla_nueva(detecciones)["texto"] == "XX99YY9", "el mejor score"


def test_la_regla_vieja_sin_ningun_formato_valido_cae_al_de_mayor_score():
    """Tambien hay que replicar la rama de escape, o la cuenta se corre."""
    detecciones = [deteccion("XX99YY9", 0.40, False), deteccion("ZZ11ZZ1", 0.90, False)]
    assert regla_vieja(detecciones)["texto"] == "ZZ11ZZ1"


# --- la cadena real, que se llama y no se reimplementa ------------------------


def test_no_alcanza_con_el_formato_para_que_una_patente_se_cargue():
    """EL DEFECTO QUE TENIA ESTE SCRIPT, ahora convertido en test.

    `AF123CH` tiene formato argentino perfecto y 0.71 de confianza. La version
    anterior la contaba como cargada y anotaba esta chapa en la columna "lo que
    CUESTA el cambio". Pero `resolver` la rechaza por estar debajo de
    `SCORE_MINIMO` (0.75), asi que con la regla vieja este caso TAMBIEN salia a
    revision y el cambio no costo nada aca.
    """
    chapa = [lectura(4, deteccion("XX99YY9", 0.95, False), deteccion("AF123CH", 0.71, True))]
    assert patente_del_acta(chapa, regla_vieja) is None, "0.71 < SCORE_MINIMO"
    assert patente_del_acta(chapa, regla_nueva) is None
    assert patente_del_acta(chapa, regla_vieja) == patente_del_acta(chapa, regla_nueva)


def test_una_discrepancia_de_verdad_si_se_cuenta():
    """Con la confianza por encima del piso, la regla vieja SI cargaba y la nueva no."""
    chapa = [lectura(4, deteccion("XX99YY9", 0.99, False), deteccion("AF123CH", 0.95, True))]
    assert patente_del_acta(chapa, regla_vieja) == "AF123CH"
    assert patente_del_acta(chapa, regla_nueva) is None, "el mejor no tiene formato AR"


def test_una_discrepancia_en_un_frame_PERDEDOR_no_cambia_el_acta():
    """La unidad es la chapa, no el frame.

    `decidir` se queda con la mejor lectura entre los frames. Que las dos reglas
    difieran en un frame que igual perdia no cambia ninguna acta, y contarlo
    inflaba la cuenta de discrepancias.
    """
    chapa = [
        # Frame perdedor: las reglas eligen distinto, pero 0.60 no le gana a nadie.
        lectura(3, deteccion("ZZ11ZZ1", 0.60, False), deteccion("EFG456", 0.55, True)),
        # Frame ganador: las dos reglas eligen lo mismo.
        lectura(7, deteccion("AF123CH", 0.96, True)),
    ]
    assert patente_del_acta(chapa, regla_vieja) == "AF123CH"
    assert patente_del_acta(chapa, regla_nueva) == "AF123CH"


def test_sobre_la_chapa_chilena_real_las_dos_reglas_COINCIDEN_y_las_dos_la_cargan():
    """EL HALLAZGO INCOMODO, escrito como test para que no se pierda.

    En la chapa que motivo el cambio, la API contesto UNA deteccion con forma
    argentina (`PXG275`, 0.765). Las dos reglas eligen lo mismo, y las dos la
    cargan: 0.765 pasa `SCORE_MINIMO` (0.75) y `PXG275` no tiene letras ambiguas.

    O sea que ni el cambio de regla ni la suba del piso atajan este caso. Si
    alguien mira la cuenta y ve pocas discrepancias, tiene que poder saber que eso
    no significa que el problema no existiera.
    """
    reales = [(c["plate"].upper(), c["score"], True)
              for c in RESPUESTA_REAL["results"][0]["candidates"]]
    chapa = [lectura(4, deteccion("PXG275", 0.765, True, reales))]
    assert patente_del_acta(chapa, regla_vieja) == "PXG275"
    assert patente_del_acta(chapa, regla_nueva) == "PXG275"


def test_una_chapa_sin_ninguna_lectura_no_carga_nada():
    assert patente_del_acta([lectura(4)], regla_nueva) is None
    assert patente_del_acta([], regla_nueva) is None


# --- agrupar por vehiculo -----------------------------------------------------


def test_el_caso_normal_es_una_sola_chapa():
    veredicto = {"lecturas_patente": [lectura(1), lectura(2)]}
    assert [len(c) for c in chapas_del_caso(veredicto)] == [2]


def test_con_varias_actas_cada_vehiculo_es_una_chapa_y_ninguno_se_cuenta_dos_veces():
    """LA REGRESION DEL DOBLE CONTEO.

    Los campos de arriba del veredicto son una copia de la primera acta, para que
    todo lo que ya lee un veredicto siga funcionando. Si `lecturas_patente` se
    copiara igual, sumar arriba + cada acta contaria dos veces al primer vehiculo.
    Arriba van SOLO las de los que no llegaron a acta, etiquetadas con `vehiculo`.
    """
    veredicto = {
        "lecturas_patente": [lectura(5, vehiculo=12), lectura(6, vehiculo=12),
                             lectura(8, vehiculo=20)],
        "actas": [{"lecturas_patente": [lectura(1)]},
                  {"lecturas_patente": [lectura(3)]}],
    }
    chapas = list(chapas_del_caso(veredicto))
    assert [len(c) for c in chapas] == [2, 1, 1, 1], "dos sin acta y dos con acta"
    frames = sorted(l["frame"] for c in chapas for l in c)
    assert frames == [1, 3, 5, 6, 8], "ninguna lectura repetida"


def test_un_veredicto_sin_el_campo_no_rompe():
    """Los casos archivados antes del 20/08 no lo tienen."""
    assert list(chapas_del_caso({"decision": "REVISION"})) == []
    assert list(chapas_del_caso({"lecturas_patente": None, "actas": None})) == []


# --- el margen entre candidatos -----------------------------------------------


def test_el_margen_se_mide_sobre_la_deteccion_QUE_SE_ELIGE():
    """Con dos chapas en el recorte, la duda que importa es la de la que se carga.

    Medirlo sobre la primera de la lista reportaba la incertidumbre de una patente
    que no es la que va al acta.
    """
    chapa = [lectura(
        4,
        # Primera en el orden de la API, pero NO es la que gana.
        deteccion("EFG456", 0.50, True, [("EFG456", 0.50, True), ("EFG455", 0.10, True)]),
        deteccion("AF123CH", 0.95, True, [("AF123CH", 0.95, True), ("AF123CN", 0.93, True)]),
    )]
    assert round(margen_de_la_chapa(chapa), 3) == 0.020, "el de la elegida, no 0.40"


def test_el_margen_sale_del_frame_ganador():
    chapa = [
        lectura(3, deteccion("EFG456", 0.55, True,
                             [("EFG456", 0.55, True), ("EFG455", 0.05, True)])),
        lectura(7, deteccion("AF123CH", 0.96, True,
                             [("AF123CH", 0.96, True), ("AF123CN", 0.94, True)])),
    ]
    assert round(margen_de_la_chapa(chapa), 3) == 0.020


def test_sin_dos_candidatos_no_hay_margen_que_medir():
    assert margen_de_la_chapa([lectura(4, deteccion("AF123CH", 0.9, True))]) is None
    assert margen_de_la_chapa([lectura(4)]) is None


# --- la cuenta entera ---------------------------------------------------------


def escribir_caso(raiz: Path, nombre: str, veredicto: dict) -> None:
    carpeta = raiz / nombre
    carpeta.mkdir(parents=True)
    (carpeta / "veredicto.json").write_text(
        json.dumps(veredicto, ensure_ascii=False), encoding="utf-8"
    )


def test_la_cuenta_separa_lo_que_el_cambio_CUESTA_de_lo_que_ES_GRAVE(tmp_path):
    """Las tres formas de diferir no son la misma cosa y no se pueden sumar.

    Que la regla nueva mande a revision algo que la vieja cargaba es el COSTO. Que
    las dos carguen patentes DISTINTAS es lo grave: ahi una de las dos esta
    multando a otra persona.
    """
    escribir_caso(tmp_path, "cuesta", {"lecturas_patente": [
        lectura(1, deteccion("XX99YY9", 0.99, False), deteccion("AF123CH", 0.95, True))]})
    escribir_caso(tmp_path, "distintas", {"lecturas_patente": [
        lectura(2, deteccion("EFG456", 0.96, True), deteccion("AF123CH", 0.99, True))]})
    escribir_caso(tmp_path, "coinciden", {"lecturas_patente": [
        lectura(3, deteccion("AF123CH", 0.99, True))]})
    escribir_caso(tmp_path, "bajo_el_piso", {"lecturas_patente": [
        lectura(4, deteccion("XX99YY9", 0.95, False), deteccion("AF123CH", 0.71, True))]})
    escribir_caso(tmp_path, "viejo", {"decision": "REVISION"})

    cuenta, discrepancias, _margenes = medir(tmp_path)
    assert cuenta["casos"] == 5
    assert cuenta["sin_el_campo"] == 1
    assert cuenta["chapas"] == 4
    assert cuenta["coinciden"] == 2, "la que coincide y la que cae bajo el piso"
    assert cuenta["difieren"] == 2
    assert cuenta["la_nueva_manda_a_revision"] == 1
    assert cuenta["cargan_patentes_distintas"] == 1
    assert len(discrepancias) == 2


def test_una_chapa_sin_respuesta_de_la_api_se_cuenta_aparte(tmp_path):
    """No es lo mismo que las reglas coincidan a que no haya nada que comparar."""
    escribir_caso(tmp_path, "muda", {"lecturas_patente": [lectura(1), lectura(2)]})
    cuenta, _d, _m = medir(tmp_path)
    assert cuenta["casos_con_lecturas"] == 1
    assert cuenta["chapas_sin_respuesta"] == 1
    assert cuenta["chapas"] == 0
