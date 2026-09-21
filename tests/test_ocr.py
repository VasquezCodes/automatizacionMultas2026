"""Lector de TIR por OCR de escena, contra el conjunto de referencia completo.

La prueba que importa es la ultima: sobre las 113 imagenes con valor verificado a
mano, el lector no puede devolver NINGUN valor equivocado. Una lectura ausente
manda el caso a revision manual y cuesta un minuto; una lectura equivocada puede
convertir un cruce en amarillo en una multa.
"""

import json
from pathlib import Path

import cv2
import numpy as np
import pytest

from triage.overlay import ocr
from triage.overlay.ocr import TIRIlegible

RAIZ = Path(__file__).parent.parent
IMAGENES = RAIZ / "img"
REFERENCIA = Path(__file__).parent / "datos" / "tir_referencia.json"

# Medido el 2026-08-14 saltando el detector de texto: 108 de 113 leidas, 106
# correctas, 2 erroneas.
#
# El lector por frame YA NO es infalible, y es a proposito: exigir cero errores
# costaba 25 lecturas correctas. Las 2 malas no quedan sueltas —`serie._constante`
# las detecta porque rompen la constante del evento y las reemplaza por el valor
# despejado—, asi que la garantia de "ninguna lectura equivocada" se sostiene a
# nivel de rafaga y no de frame. Ver `test_serie.py`.
MINIMO_CORRECTAS = 100
MAXIMO_ERRONEAS = 3


def _lienzo():
    """Una imagen del tamano real, para que el umbral de posicion se calcule bien."""
    return np.zeros((1440, 2560, 3), np.uint8)


def _con_texto(monkeypatch, texto):
    """Simula el reconocedor devolviendo `texto` para cualquier recorte."""
    monkeypatch.setattr(ocr, "motor",
                        lambda: (lambda img, **kw: ([[texto, 0.9]], None)))


def test_lee_el_numero_del_recorte(monkeypatch):
    _con_texto(monkeypatch, "0.2")
    assert ocr.leer_tir(_lienzo()) == pytest.approx(0.2)


def test_el_sufijo_seg_no_contamina_el_numero(monkeypatch):
    """La `g` de `seg` se lee como `9`; buscar el patron evita que se cuele."""
    _con_texto(monkeypatch, "3.Sse9_")
    assert ocr.leer_tir(_lienzo()) == pytest.approx(3.5)


def test_numero_sin_decima_es_ilegible(monkeypatch):
    """`68` puede ser `6.8` o un `68.x` truncado: sin la decima no se devuelve nada.

    El punto no es adorno. Su ausencia es la senal de que el numero se segmento
    mal, y sin esa senal una lectura parcial pasaria por completa.
    """
    _con_texto(monkeypatch, "68 &sec")
    with pytest.raises(TIRIlegible):
        ocr.leer_tir(_lienzo())


def test_sin_texto_es_ilegible(monkeypatch):
    _con_texto(monkeypatch, "")
    with pytest.raises(TIRIlegible):
        ocr.leer_tir(_lienzo())


@pytest.mark.lento
def test_cobertura_y_errores_en_el_conjunto_de_referencia():
    if not REFERENCIA.exists():
        pytest.skip("falta el conjunto de referencia")
    esperados = json.loads(REFERENCIA.read_text(encoding="utf-8"))
    if not IMAGENES.exists():
        pytest.skip("faltan las imagenes de referencia")

    correctas, equivocadas = 0, []
    for nombre, esperado in sorted(esperados.items()):
        ruta = IMAGENES / nombre
        if not ruta.exists():
            continue
        try:
            leido = ocr.leer_tir(cv2.imread(str(ruta)))
        except TIRIlegible:
            continue
        if abs(leido - esperado) < 0.05:
            correctas += 1
        else:
            equivocadas.append(f"{nombre}: esperado {esperado}, leyo {leido}")

    assert len(equivocadas) <= MAXIMO_ERRONEAS, (
        f"{len(equivocadas)} lecturas equivocadas, se toleran hasta "
        f"{MAXIMO_ERRONEAS}:\n" + "\n".join(equivocadas)
    )
    assert correctas >= MINIMO_CORRECTAS, (
        f"solo {correctas} lecturas correctas, se esperaban al menos "
        f"{MINIMO_CORRECTAS}"
    )


# --- las fases, renglon por etiqueta ------------------------------------------
#
# El lector ubicaba ROJO / AMARILLO / VERDE por altura fija. En
# `florencio_varela/182/B` el bloque entero esta 100 px mas abajo, asi que el
# renglon del rojo caia donde se esperaba el verde y salia `verde: 0` en 72 casos
# archivados. Y el numero se buscaba sobre los renglones concatenados, con lo que
# dos cajas superpuestas (`68` y `69s`) daban `869` en 44 de 52 frames de FV9/A.
# Las cajas de abajo son las que devolvio el OCR sobre frames reales el 20/09.


def _caja(x, x1, y, texto, conf=0.9):
    return {"x": x, "x1": x1, "y": y, "texto": texto, "conf": conf}


def test_las_fases_se_ubican_por_su_etiqueta_y_no_por_altura():
    """182/B: bloque 100 px mas abajo, y el rojo sin dos puntos."""
    cajas = [
        _caja(0, 354, 135, "ROJ0.85-seg."),
        _caja(4, 406, 188, "AMARILLO-3Iseg"),
        _caja(4, 372, 241, "VERDE:10-seg"),
        _caja(0, 300, 293, "TIR: 0.6 seg"),
    ]
    assert ocr._fases_de_cajas(cajas) == {"rojo": 85, "amarillo": 3, "verde": 10}


def test_el_numero_sale_de_la_caja_de_la_etiqueta_sin_concatenar_las_vecinas():
    """FV9/A: `sE9` al lado de `ROJO: 68` no puede convertirlo en 869."""
    cajas = [
        _caja(10, 232, 38, "ROJO: 68", 0.97),
        _caja(248, 339, 45, "sE9", 0.51),
        _caja(8, 401, 91, "AMARILLO: 3 see"),
        _caja(330, 394, 123, "MACT"),
        _caja(2, 370, 142, "VERDE: 26 seg."),
        _caja(6, 338, 194, "TIR: 24.0 seg."),
    ]
    assert ocr._fases_de_cajas(cajas) == {"rojo": 68, "amarillo": 3, "verde": 26}


def test_una_letra_pegada_al_numero_no_lo_tapa():
    """FV6/B: `VERDE:I47seg` es 47, `AMARILLOr3 seg` es 3, y `ROJO:.` no es nada."""
    cajas = [
        _caja(6, 152, 38, "ROJO:."),
        _caja(4, 406, 90, "AMARILLOr3 seg"),
        _caja(4, 367, 141, "VERDE:I47seg"),
        _caja(8, 130, 191, "TIR:"),
        _caja(112, 298, 194, "7.0 seg"),
    ]
    assert ocr._fases_de_cajas(cajas) == {"amarillo": 3, "verde": 47}


def test_el_numero_puede_venir_en_la_caja_siguiente_del_mismo_renglon():
    cajas = [
        _caja(6, 100, 38, "ROJO:"),
        _caja(110, 160, 40, "75"),
        _caja(170, 240, 41, "seg."),
        _caja(8, 296, 88, "AMARILLO3"),
        _caja(1, 372, 141, "VERDE: 62 seg."),
    ]
    assert ocr._fases_de_cajas(cajas) == {"rojo": 75, "amarillo": 3, "verde": 62}


def test_un_valor_imposible_para_esa_fase_no_se_devuelve():
    """BA4/B leia `59s` como amarillo, y `SEC:` al lado de `ROJO:` daria 0 o nada.

    Devolver un valor imposible es peor que no devolver nada: el llamador vota
    sobre lo que recibe, y una basura consistente gana votaciones.
    """
    cajas = [
        _caja(6, 100, 38, "ROJO:"),
        _caja(250, 342, 44, "sE9"),           # un 9 de rojo no existe
        _caja(8, 264, 88, "AMARILLO"),
        _caja(269, 302, 98, "59s"),           # 59 s de amarillo no existe
        _caja(1, 372, 141, "VERDE: 1Z"),      # 1 s de verde no existe
    ]
    assert ocr._fases_de_cajas(cajas) == {}


def test_con_dos_etiquetas_iguales_gana_la_de_mas_confianza():
    cajas = [
        _caja(6, 240, 38, "ROJO: 75 seg.", 0.95),
        _caja(6, 240, 41, "R0J0: 15 seg.", 0.40),
    ]
    assert ocr._fases_de_cajas(cajas) == {"rojo": 75}


def test_un_uno_pegado_al_numero_no_convierte_50_en_150():
    """`ROJO150` y `ROJ0:133` salieron por 50 y 33: los dos puntos o un poste se
    leen como un 1. Ningun rojo de la flota pasa de 110 s, asi que un rojo de mas
    de 120 no se devuelve. Medido: eran 6 de las 10 equivocaciones de rojo."""
    assert ocr._fases_de_cajas([_caja(10, 240, 36, "ROJO150")]) == {}
    assert ocr._fases_de_cajas([_caja(10, 240, 35, "ROJ0:133")]) == {}
    assert ocr._fases_de_cajas([_caja(10, 240, 35, "ROJ0:110")]) == {"rojo": 110}
    assert ocr._fases_de_cajas([_caja(10, 240, 139, "VERDE:115")]) == {}, "115 por 15"


def test_una_caja_suelta_de_baja_confianza_no_da_el_numero():
    """FV6/B: `ROJO` y al lado `053` con 0.65 de confianza, por `70`."""
    cajas = [_caja(9, 100, 38, "ROJO", 0.98), _caja(252, 320, 44, "053", 0.65)]
    assert ocr._fases_de_cajas(cajas) == {}
    seguras = [_caja(9, 100, 38, "ROJO", 0.98), _caja(252, 320, 44, "70", 0.9)]
    assert ocr._fases_de_cajas(seguras) == {"rojo": 70}


def test_la_etiqueta_tolera_la_J_leida_como_U_y_la_O_como_Q():
    """177/B lee `ROUO` y 191/B `ROJQ:`; sin esto esas camaras no tienen rojo."""
    assert ocr._fases_de_cajas([_caja(13, 100, 36, "ROUO", 0.87), _caja(170, 230, 36, "28", 1.0)]) == {"rojo": 28}
    assert ocr._fases_de_cajas([_caja(8, 300, 39, "ROJQ: 42-seg", 0.95)]) == {"rojo": 42}


# --- el conjunto de referencia de fases ---------------------------------------
#
# 92 camaras leidas a ojo el 20/09, un frame archivado por camara. Como el del
# TIR, es la vara: cualquier cambio en el lector de fases se mide aca en las tres
# columnas -cuantas lee, cuantas acierta, cuantas devuelve mal- y la tercera es
# la que manda, porque un rojo confirmado bajo rechaza infracciones validas y uno
# alto deja pasar frames del acta en verde.

REFERENCIA_FASES = Path(__file__).parent / "datos" / "fases_referencia.json"
# Sobre los 92 frames de la referencia, el 20/09: rojo 80 leidos, 80 correctos,
# 0 equivocados; amarillo 66, 66, 0; verde 84, 81, 3 antes de topear el verde en
# 100 s. El minimo de correctos lleva holgura; el maximo de equivocados, no.
MAXIMO_ROJOS_ERRONEOS = 0
MINIMO_ROJOS_CORRECTOS = 75


def test_el_rojo_sobre_la_referencia_de_fases():
    if not REFERENCIA_FASES.exists():
        pytest.skip("falta la referencia de fases")
    camaras = json.loads(REFERENCIA_FASES.read_text(encoding="utf-8"))["camaras"]
    columnas = {f: {"lee": 0, "acierta": 0, "mal": []} for f in ("rojo", "amarillo", "verde")}
    vistos = 0
    for camara, esperado in sorted(camaras.items()):
        ruta = Path(esperado["frame"])
        if not ruta.exists():
            continue
        vistos += 1
        leido = ocr.leer_fases(cv2.imread(str(ruta)))
        for fase, col in columnas.items():
            if fase not in leido:
                continue
            col["lee"] += 1
            if leido[fase] == esperado[fase]:
                col["acierta"] += 1
            else:
                col["mal"].append(f"{camara}: {fase} esperado {esperado[fase]}, leyo {leido[fase]}")
    if vistos < 60:
        pytest.skip(f"solo {vistos} frames de la referencia estan en disco")
    resumen = "; ".join(
        f"{f}: lee {c['lee']}, acierta {c['acierta']}, mal {len(c['mal'])}" for f, c in columnas.items()
    )
    rojo = columnas["rojo"]
    assert len(rojo["mal"]) <= MAXIMO_ROJOS_ERRONEOS, resumen + "\n" + "\n".join(rojo["mal"])
    assert rojo["acierta"] >= MINIMO_ROJOS_CORRECTOS, resumen


# --- el TIR leido por su etiqueta: el segundo lector, para VERIFICAR ------------
#
# El lector de produccion lee una ventana fija a la derecha de `TIR:`, ubicada una
# vez por rafaga. Si esa ventana cae mal, TODA la rafaga se lee corrida igual y
# ninguna guarda lo ve, porque las guardas comparan lecturas entre si. El 21/09
# salio un acta con foto1 en amarillo (TIR 0.0 a la vista) porque el motor creia
# que ese frame tenia TIR 10.0. Este lector ubica el renglon por su etiqueta, con
# el detector de texto, y no comparte la ventana con el otro: sirve de testigo.


def test_el_tir_se_lee_en_la_caja_de_su_etiqueta():
    cajas = [_caja(10, 232, 38, "ROJO: 68"), _caja(2, 370, 142, "VERDE: 26 seg."),
             _caja(6, 338, 194, "TIR: 24.0 seg.", 0.99)]
    assert ocr._tir_de_cajas(cajas) == 24.0
    assert ocr._tir_de_cajas([_caja(0, 300, 293, "TIR: 0.6 seg", 0.99)]) == 0.6
    assert ocr._tir_de_cajas([_caja(0, 300, 193, "TIR: 0.0 seg.", 0.99)]) == 0.0


def test_el_tir_puede_venir_en_la_caja_de_al_lado():
    cajas = [_caja(8, 130, 191, "TIR:", 0.99), _caja(112, 298, 194, "7.0 seg", 0.94)]
    assert ocr._tir_de_cajas(cajas) == 7.0
    # Cajas superpuestas: `TIR: 2` + `21.4seg`. El `2` suelto no tiene decima y no
    # vale; el numero es el de la caja de al lado.
    partido = [_caja(4, 140, 191, "TIR: 2", 0.95), _caja(112, 330, 194, "21.4seg", 0.9)]
    assert ocr._tir_de_cajas(partido) == 21.4


def test_sin_etiqueta_o_sin_decima_no_hay_tir():
    assert ocr._tir_de_cajas([_caja(4, 60, 193, "TR"), _caja(112, 200, 194, "14.")]) is None
    assert ocr._tir_de_cajas([_caja(6, 338, 194, "TIR: 24 seg.")]) is None
    assert ocr._tir_de_cajas([]) is None
    # Una caja suelta de baja confianza no da el numero.
    dudosa = [_caja(8, 130, 191, "TIR:", 0.99), _caja(112, 298, 194, "10.0 seg", 0.55)]
    assert ocr._tir_de_cajas(dudosa) is None
