"""Reconocimiento de vehiculos de emergencia por su rotulacion.

Una ambulancia no se multa NUNCA, vaya o no a un llamado. Como el sistema no
puede saber lo segundo, la regla operativa es la primera: si el vehiculo dice que
es una ambulancia, el caso no se resuelve solo.

El texto viene del mismo OCR que lee el overlay, sobre el recorte del vehiculo.
Medido sobre la rafaga 000019, donde el pipeline marcaba INFRACCION a una
ambulancia del Ministerio de Salud: `AMBULANCIA` se leyo exacto en cinco frames y
`MINISTERIO DE SALUD` en tres, y en los frames mas lejanos degrado a `AUBULANCIA`
y `MINSTERIODE`. De ahi sale la tolerancia a errores: el reconocedor se come y
cambia letras, y exigir la palabra perfecta desperdicia frames legibles.
"""

from triage.emergencia import VOCABULARIO_POR_DEFECTO, coincidencias, hay_emergencia


def test_reconoce_la_palabra_exacta():
    assert "AMBULANCIA" in coincidencias(["BUENOS", "AIRES", "AMBULANCIA"])


def test_reconoce_la_palabra_con_una_letra_cambiada():
    """`AUBULANCIA` es una lectura real del frame 13 de la rafaga 000019."""
    assert "AMBULANCIA" in coincidencias(["BUENOS", "ARES", "AUBULANCIA"])


def test_reconoce_la_palabra_con_letras_faltantes():
    """Los ejemplos que aparecen cuando el vehiculo se aleja y pierde pixeles."""
    for leido in ("ABULANCIA", "AULANCIA", "AMBULANCA"):
        assert "AMBULANCIA" in coincidencias([leido]), leido


def test_reconoce_la_frase_aunque_el_ocr_la_parta_en_pedazos():
    """El detector de texto corta por renglon y parte las frases en varias cajas.

    Es una lectura real del frame 8 de la 000019: `BUENOS` y `AIRES` salieron como
    dos cajas distintas. Por eso la comparacion se hace tambien contra el texto
    concatenado y sin espacios, donde la frase vuelve a estar entera.
    """
    assert "BUENOS AIRES" in coincidencias(["BUENOS", "AIRES", "AMBULANCIA"])
    assert "MINISTERIO" in coincidencias(["MINSTERIODE", "SALUD"])


def test_no_confunde_un_traslado_privado_con_una_ambulancia():
    """El falso positivo esta en la MISMA foto que el verdadero.

    Junto a la ambulancia de la 000019 hay una camioneta de `Kundalini Servicios
    de Salud`, un traslado privado que NO esta exento. Si el vocabulario tuviera
    `SALUD` suelta, ese vehiculo daria positivo y se estaria descartando una
    infraccion valida. Por eso los terminos son frases distintivas y no palabras
    sueltas de uso comun.
    """
    kundalini = ["KUNDALINI", "Servicios de Salud", "UNIDAD DE TRASLADO",
                 "MANTENGA DISTANCIA PRUDENCIAL", "AH 657 FV"]

    assert coincidencias(kundalini) == set()


def test_un_vehiculo_cualquiera_no_coincide_con_nada():
    assert coincidencias(["LUK108", "GOL", "VOLKSWAGEN", "1139225609"]) == set()


def test_hacen_falta_dos_frames_para_marcar_el_caso():
    """Una lectura suelta puede ser ruido; el vehiculo se ve en varios frames.

    Sobre la 000019 habia cinco frames con la palabra leida exacta, asi que exigir
    dos no cuesta cobertura y descarta el acierto casual sobre un frame borroso.
    """
    un_frame = {8: ["AMBULANCIA"], 9: ["GOL"], 10: ["LUK108"]}
    dos_frames = {8: ["AMBULANCIA"], 9: ["AUBULANCIA"], 10: ["LUK108"]}

    assert hay_emergencia(un_frame).terminos == set()
    assert hay_emergencia(dos_frames).terminos == {"AMBULANCIA"}
    assert hay_emergencia(dos_frames).frames == [8, 9]


def test_una_palabra_corta_tiene_que_ser_el_token_entero():
    """`911` dentro de un telefono no es el 911.

    Los terminos cortos no admiten error ni coincidencia parcial: `1139225609` es
    el telefono de una empresa y contiene digitos sueltos, no una fuerza.
    """
    assert coincidencias(["911"]) == {"911"}
    assert "911" not in coincidencias(["Tel 49112345"])


def test_el_vocabulario_trae_las_fuerzas_que_cruzan_en_rojo():
    assert "AMBULANCIA" in VOCABULARIO_POR_DEFECTO
    assert "POLICIA" in VOCABULARIO_POR_DEFECTO
    assert "BOMBEROS" in VOCABULARIO_POR_DEFECTO
    assert "MINISTERIO" in VOCABULARIO_POR_DEFECTO
    assert "BUENOS AIRES" in VOCABULARIO_POR_DEFECTO
    assert "SALUD" not in VOCABULARIO_POR_DEFECTO, "sola matchea traslados privados"


def test_buenos_aires_tambien_marca_colectivos_y_eso_es_a_proposito():
    """El costo conocido de tener `BUENOS AIRES` en el vocabulario.

    Cubre a la policia bonaerense y a los vehiculos del gobierno provincial, que
    es para lo que se agrego, pero tambien a los colectivos: en la misma foto de
    la ambulancia hay uno que dice `MicroOmnibus Buenos Aires` en el lateral.

    Ese colectivo se va a REVISION, no a descarte, asi que no se pierde ninguna
    infraccion; cuesta una mirada humana. El termino vive en el archivo de
    vocabulario justamente para poder sacarlo cuando el modo sombra diga cuantas
    revisiones de mas genera.
    """
    colectivo = ["MicroOmnibus", "Buenos Aires", "365"]

    assert "BUENOS AIRES" in coincidencias(colectivo)


# --- vehiculos oficiales municipales ----------------------------------------


def test_guardia_y_comunal_marcan_vehiculos_oficiales():
    """Los dos tienen siete letras: entran por el camino difuso, con tolerancia."""
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    assert coincidencias(["GUARDIA", "URBANA"], v) == {"GUARDIA"}
    assert coincidencias(["DIRECCION", "COMUNAL"], v) == {"COMUNAL"}
    # Una letra mal leida no los pierde: es el caso normal del OCR sobre chapa.
    assert coincidencias(["GUARDlA"], v) == {"GUARDIA"}
    assert coincidencias(["CQMUNAL"], v) == {"COMUNAL"}


def test_los_terminos_nuevos_no_marcan_cualquier_cosa():
    """Con una letra de tolerancia el riesgo es marcar de mas.

    `GUARDERIA` esta a dos letras de `GUARDIA` y no tiene que entrar: seria una
    revision de mas sobre cada transporte escolar.
    """
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    assert coincidencias(["GUARDERIA", "INFANTIL"], v) == set()
    assert coincidencias(["REMIS", "PARTICULAR"], v) == set()
