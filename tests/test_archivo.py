"""Que queda guardado de un caso, y por que.

El registro guarda el veredicto y la decision del operador pero no las imagenes.
La rafaga vive en URLs con token que vencen en horas, asi que un caso dudoso que
aparece un mes despues no se puede revisar si no se guardo en el momento.

Importa sobre todo para lo que NO se mira: cuando el motor descarta un caso no
queda ningun rastro visual de que habia ahi, y los errores caros de este sistema
son de ese lado.
"""

import json

import numpy as np

from triage.archivo import guardar_caso, hoja_de_contacto, nombre_seguro
from triage.veredicto import Formulario, Veredicto
from triage.dominio import Decision


def test_el_evento_id_es_una_ruta_y_no_sirve_de_nombre_de_carpeta():
    """`FOTOS/fv/3/191/W15..._025B.jpg` tiene barras: crearia subcarpetas."""
    nombre = nombre_seguro("FOTOS/florencio_varela/3/191/W15_025B.jpg")
    assert "/" not in nombre and "\\" not in nombre
    assert nombre.endswith("W15_025B.jpg".replace(".", "."))


def test_la_hoja_de_contacto_entra_toda_en_una_imagen():
    imagenes = {i: np.zeros((100, 200, 3), np.uint8) for i in range(7)}
    hoja = hoja_de_contacto(imagenes)
    assert hoja is not None
    # Cada frame se lleva a 320 de ancho -160 de alto, con este aspecto- y van de
    # a cinco por fila. Siete frames son dos filas: la ultima se completa en negro
    # para que la grilla no quede dentada.
    assert hoja.shape[:2] == (160 * 2, 320 * 5)


def test_se_guarda_el_veredicto_y_los_frames_del_acta(tmp_path):
    imagenes = {i: np.zeros((100, 200, 3), np.uint8) for i in range(4)}
    crudos = {i: b"\xff\xd8\xff-jpeg-" + bytes([i]) for i in range(4)}
    v = Veredicto(
        decision=Decision.INFRACCION,
        motivo="cruzó con el rojo iniciado",
        formulario=Formulario(foto1=1, foto2=3, fotoVideoDesde=0,
                              fotoVideoHasta=3, camara="A"),
    )
    carpeta = guardar_caso(tmp_path, "FOTOS/x/3/191/W15_025B.jpg", crudos, imagenes, v)

    guardado = json.loads((carpeta / "veredicto.json").read_text(encoding="utf-8"))
    assert guardado["motivo"] == "cruzó con el rojo iniciado"
    # Los frames del acta van con los bytes ORIGINALES: recomprimir un JPEG le mete
    # artefactos justo donde despues se discute si la patente decia B u 8.
    assert (carpeta / "foto1_01.jpg").read_bytes() == crudos[1]
    assert (carpeta / "rafaga.jpg").exists(), "la hoja de contacto es lo que se mira"


def test_un_caso_descartado_tambien_se_guarda(tmp_path):
    """Es el que mas importa: nadie lo mira, y si estaba mal nadie se entera."""
    imagenes = {i: np.zeros((60, 120, 3), np.uint8) for i in range(3)}
    v = Veredicto(decision=Decision.NO_INFRACCION, motivo="cruzó en amarillo")
    carpeta = guardar_caso(tmp_path, "evento-sin-evidencia", {}, imagenes, v)
    assert (carpeta / "rafaga.jpg").exists()
    assert json.loads((carpeta / "veredicto.json").read_text(encoding="utf-8"))[
        "decision"] == "NO_INFRACCION"


def test_un_caso_descartado_no_guarda_los_frames_en_resolucion_completa(tmp_path):
    """A 800 casos por dia, guardarlos siempre son 3.4 GB diarios contra 1.6.

    Y para un descarte no hacen falta: lo que se mira es si habia un vehiculo
    cruzando, y eso la hoja de contacto lo muestra.
    """
    imagenes = {i: np.zeros((60, 120, 3), np.uint8) for i in range(3)}
    crudos = {i: b"\xff\xd8\xff-jpeg" for i in range(3)}
    v = Veredicto(
        decision=Decision.NO_INFRACCION,
        motivo="cruzó en amarillo",
        formulario=Formulario(foto1=1, foto2=2, fotoVideoDesde=0, fotoVideoHasta=2),
    )
    carpeta = guardar_caso(tmp_path, "evt-descartado", crudos, imagenes, v)
    assert not list(carpeta.glob("foto1_*.jpg"))
    assert (carpeta / "rafaga.jpg").exists()
    assert (carpeta / "veredicto.json").exists()


def test_los_casos_viejos_se_borran(tmp_path):
    """A 1.6 GB por dia, sin limpieza el disco se llena en semanas."""
    import os
    import time

    from triage.archivo import limpiar_viejos

    viejo = tmp_path / "caso-viejo"
    nuevo = tmp_path / "caso-nuevo"
    for c in (viejo, nuevo):
        c.mkdir()
        (c / "veredicto.json").write_text("{}", encoding="utf-8")
    hace_40_dias = time.time() - 40 * 86400
    os.utime(viejo, (hace_40_dias, hace_40_dias))

    assert limpiar_viejos(tmp_path, dias=30) == 1
    assert not viejo.exists()
    assert nuevo.exists()


def test_una_rafaga_con_dos_actas_guarda_la_evidencia_de_las_dos(tmp_path):
    """Cada acta es una multa contra una persona distinta.

    La evidencia de la segunda vale lo mismo que la de la primera, y sus frames
    son OTROS: guardarlos sin prefijo haria que el `foto1` de un vehiculo pisara
    el del otro.
    """
    from triage.veredicto import Acta

    imagenes = {i: np.zeros((100, 200, 3), np.uint8) for i in range(12)}
    crudos = {i: b"\xff\xd8\xff-jpeg-" + bytes([i]) for i in range(12)}
    v = Veredicto(
        decision=Decision.INFRACCION,
        motivo="cruzaron la senda en rojo 2 vehiculos",
        formulario=Formulario(foto1=1, foto2=3, fotoVideoDesde=0, fotoVideoHasta=3),
        actas=[
            Acta(formulario=Formulario(foto1=1, foto2=3, fotoVideoDesde=0,
                                       fotoVideoHasta=3)),
            Acta(formulario=Formulario(foto1=7, foto2=10, fotoVideoDesde=6,
                                       fotoVideoHasta=11)),
        ],
    )
    carpeta = guardar_caso(tmp_path, "FOTOS/x/3/191/W15_025B.jpg", crudos, imagenes, v)

    assert (carpeta / "acta1_foto1_01.jpg").read_bytes() == crudos[1]
    assert (carpeta / "acta2_foto1_07.jpg").read_bytes() == crudos[7]
    assert (carpeta / "acta2_video_hasta_11.jpg").read_bytes() == crudos[11]
    # Y el acta unica no cambia de nombre: sigue siendo `foto1_NN.jpg`.
    assert not (carpeta / "foto1_01.jpg").exists()


def test_el_caso_archivado_conserva_lo_que_contesto_la_api_de_patentes(tmp_path):
    """Si no llega hasta el JSON, no sirve de nada haberlo capturado.

    Es la razon de ser del campo: un caso archivado tiene que alcanzar, solo, para
    reconstruir que patente habria elegido cada regla de seleccion. Si la cadena
    se corta en cualquier eslabon —el modelo, el `model_dump`, el archivador— eso
    deja de ser cierto y nadie se entera hasta que hace falta.
    """
    from triage.lector_dominio import lecturas_a_json, lecturas_de
    from triage.patente import Candidato, Deteccion, ResultadoPatente

    det = Deteccion(texto="PXG275", score=0.765, formato_valido=True, dscore=0.595,
                    region="hk", region_score=0.125,
                    candidatos=(Candidato("PXG275", 0.765, True),
                                Candidato("PXG575", 0.737, True)))
    lecturas = lecturas_a_json(
        lecturas_de([(4, ResultadoPatente("PXG275", 0.765, True, (det,)))])
    )

    imagenes = {i: np.zeros((100, 200, 3), np.uint8) for i in range(4)}
    v = Veredicto(
        decision=Decision.REVISION,
        motivo="la chapa no se leyo con confianza",
        patente="PXG275",
        lecturas_patente=lecturas,
    )
    carpeta = guardar_caso(tmp_path, "evt-chapa-dudosa", {}, imagenes, v)

    guardado = json.loads((carpeta / "veredicto.json").read_text(encoding="utf-8"))
    candidatos = guardado["lecturas_patente"][0]["detecciones"][0]["candidatos"]
    assert [c["texto"] for c in candidatos] == ["PXG275", "PXG575"]
    assert guardado["lecturas_patente"][0]["frame"] == 4


def test_cada_acta_archiva_sus_propias_lecturas(tmp_path):
    """Dos infractores son dos chapas distintas: no comparten lecturas.

    Guardar solo las del primero haria imposible revisar por que se cargo la
    patente del segundo, que es una multa contra otra persona.
    """
    from triage.veredicto import Acta

    imagenes = {i: np.zeros((100, 200, 3), np.uint8) for i in range(4)}
    v = Veredicto(
        decision=Decision.INFRACCION,
        motivo="cruzaron dos en rojo",
        formulario=Formulario(dominio="AA111AA", foto1=1, foto2=2),
        actas=[
            Acta(formulario=Formulario(dominio="AA111AA"), patente="AA111AA",
                 lecturas_patente=[{"frame": 1, "elegido": "AA111AA"}]),
            Acta(formulario=Formulario(dominio="BB222BB"), patente="BB222BB",
                 lecturas_patente=[{"frame": 3, "elegido": "BB222BB"}]),
        ],
    )
    carpeta = guardar_caso(tmp_path, "evt-dos-actas", {}, imagenes, v)

    guardado = json.loads((carpeta / "veredicto.json").read_text(encoding="utf-8"))
    assert [a["lecturas_patente"][0]["elegido"] for a in guardado["actas"]] == [
        "AA111AA", "BB222BB",
    ]
