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


def test_una_sola_lectura_ya_marca_y_dos_dan_los_frames():
    """UNA lectura alcanza para marcar. El resguardo se mudo al desenlace.

    Exigia dos frames, con el argumento de que una lectura suelta puede ser un
    acierto casual sobre un frame borroso. El argumento es cierto, pero puesto aca
    hacia que una ambulancia leida en un solo frame saliera MULTADA — paso dos
    veces con la UCEMED de patente AE363EG, el 26/08 y el 30/08.

    Ahora una lectura marca y manda el caso a una persona; hacen falta dos para
    CERRAR el expediente. Eso vive en `FRAMES_PARA_ANULAR`, en `veredicto.py`,
    porque los dos errores no cuestan lo mismo y no pueden compartir umbral.
    """
    un_frame = {8: ["AMBULANCIA"], 9: ["GOL"], 10: ["LUK108"]}
    dos_frames = {8: ["AMBULANCIA"], 9: ["AUBULANCIA"], 10: ["LUK108"]}

    assert hay_emergencia(un_frame).terminos == {"AMBULANCIA"}
    assert hay_emergencia(un_frame).frames == [8], "un solo frame, y queda anotado"
    assert hay_emergencia(dos_frames).terminos == {"AMBULANCIA"}
    assert hay_emergencia(dos_frames).frames == [8, 9]
    # El umbral sigue existiendo y se puede pedir explicitamente.
    assert hay_emergencia(un_frame, minimo=2).terminos == set()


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
    # Pertenencia y no igualdad: el vocabulario crece, y un termino mas especifico
    # que tambien matchee -`GUARDIA URBANA` sobre "GUARDIA URBANA"- es un acierto,
    # no una regresion. Lo que este test cuida es que los de siete letras entren.
    assert "GUARDIA" in coincidencias(["GUARDIA", "URBANA"], v)
    assert "COMUNAL" in coincidencias(["DIRECCION", "COMUNAL"], v)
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


def test_bomberos_se_marcan_por_toda_su_rotulacion():
    """Sumado el 17/09 tras multar a una unidad de bomberos.

    `BOMBEROS` ya estaba; lo nuevo cubre la rotulacion donde esa palabra sale mal
    leida o no esta: la frase larga tolera tres letras, y `AUTOBOMBA` o el
    servicio forestal no dicen `BOMBEROS`.
    """
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    assert coincidencias(["AUTOBOMBA", "12"], v)
    assert coincidencias(["BOMBFRQS VOLUNTARIOS", "DE MORON"], v)
    assert coincidencias(["BOMBERO"], v)
    assert coincidencias(["CUARTEL DE BOMBEROS"], v)
    assert coincidencias(["BRIGADA FORESTAL"], v)
    assert coincidencias(["SERVICIO NACIONAL DE", "MANEJO DEL FUEGO"], v)
    assert coincidencias(["COMBATE DE INCENDIOS FORESTALES"], v)


def test_una_ambulancia_rotulada_PARAMEDIC_queda_marcada():
    """Caso #18521 del 08/09, camara BA2: salio con acta la patente AB922JH.

    La unidad dice `paramedic` y un numero de movil, y ninguna de las dos estaba
    en el vocabulario. `EMERGENCIA` no la salvo porque el OCR no leyo esa palabra.
    """
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    assert coincidencias(["paramedic", "110"], v)
    assert coincidencias(["PARAMEDICOS"], v)
    assert coincidencias(["PARAMEDICO"], v)


def test_la_camioneta_municipal_de_florencio_varela_queda_marcada():
    """Caso `1F120260913094528_T001` del 13/09: salio con acta AF850AE.

    Lo que el OCR leyo sobre `foto1`, tal cual: `Urgencias9` -el 911 cortado-,
    `0800-999-1234` y `MFlorencio Varela`. `911` suelto exige el token exacto y
    `URGENCIAS9` no lo es. La frase tolera dos letras y entra; la linea del
    municipio es un numero de 11 cifras que no se parece a ningun otro.
    """
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    leido = ["Urgencias9", "0800-999-1234", "MFlorencio Varela", "40",
             "AF850-AE", "acionspiu", "A", "3A·0283A"]
    assert coincidencias(leido, v)
    assert coincidencias(["Urgencias 911"], v)
    assert coincidencias(["0800-999-1234"], v)


def test_urgencias_a_secas_no_marca_servicios_privados():
    """`URGENCIAS` sola la llevan destapaciones, cerrajeros y odontologos."""
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    for privado in (
        ["URGENCIAS 24 HS", "DESTAPACIONES"],
        ["URGENCIAS", "PLOMERIA Y GAS"],
        ["URGENCIAS ODONTOLOGICAS"],
        ["0800-222-1234", "SEGUROS"],
    ):
        assert coincidencias(privado, v) == set(), privado


def test_un_numero_corto_pegado_a_una_palabra_cuenta():
    """El OCR devuelve dos renglones pegados: `Seguridad911`. Es el 911 igual."""
    assert "911" in coincidencias(["Seguridad911"])
    assert "911" in coincidencias(["911Emergencias"])
    assert "911" in coincidencias(["Llame al", "911"])


def test_un_numero_corto_dentro_de_un_telefono_o_una_patente_no_cuenta():
    """`4291-1234` es un teléfono y `AB911CD` una chapa: ninguno es el 911."""
    assert coincidencias(["4291-1234"]) == set()
    assert coincidencias(["0800-911-2000"]) == set()
    assert coincidencias(["AB911CD"]) == set()
    assert coincidencias(["ABC911"]) == set()
    assert coincidencias(["AB-911-CD"]) == set()


def test_una_sigla_corta_sigue_exigiendo_el_token_entero():
    assert coincidencias(["SAMEDI"]) == set()
    assert coincidencias(["SAME"]) == {"SAME"}


# --- vocabulario ampliado el 17/09 ---------------------------------------------
#
# A pedido del operador, tras tres oficiales con acta en dos dias. Se investigo
# que rotulos llevan las fuerzas de las provincias donde hay camaras: San Juan
# (Pocito y Rawson son la mitad de los casos), Cordoba, Buenos Aires, Misiones,
# Corrientes, Rio Negro, Santa Fe, Neuquen, Salta, Entre Rios.


def test_el_vocabulario_ampliado_marca_a_las_fuerzas_investigadas():
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    for oficial in (
        ["FENIX SALUD", "107"],                  # ambulancias del 107 en San Juan
        ["PREVENCION URBANA"],                   # San Francisco, Cordoba
        ["COMANDO DE PATRULLAS"],                # Florencio Varela
        ["FUERZA BARRIAL", "DE APROXIMACION"],   # Florencio Varela
        ["GUARDIA COMUNITARIA"],
        ["PREVENCION CIUDADANA"],
        ["CONTROL URBANO"],
        ["SEGURIDAD VIAL"],
        ["AGENTES DE TRANSITO"],
        ["CONTROL DE TRANSITO"],
        ["PATRULLA MUNICIPAL"],
        ["GUARDIA MUNICIPAL"],
        ["INSPECCION MUNICIPAL"],
        ["COMISARIA 3RA"],
        ["PODER JUDICIAL"],
        ["FISCALIA"],
        ["JUZGADO DE PAZ"],
        ["EJERCITO ARGENTINO"],
        ["ARMADA ARGENTINA"],
        ["FUERZA AEREA ARGENTINA"],
        ["AMBULANCE"],                           # espejado en el capo, en ingles
        ["UTIM"],
        ["TERAPIA INTENSIVA MOVIL"],
        ["UNIDAD CORONARIA"],
        ["SIES 107"],                            # Santa Fe
        ["SIEN"],                                # Neuquen
        ["SIARME"],                              # Rio Negro
        ["SAMEC"],                               # Salta
        ["UCEMED"],                              # San Francisco, ya multada una vez
        ["Seguridad9"],                          # el 911 cortado, como Urgencias9
    ):
        assert coincidencias(oficial, v), oficial


def test_el_vocabulario_ampliado_no_marca_privados():
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    for privado in (
        ["EJERCITO DE SALVACION"],
        ["TRANSPORTES FENIX"],
        ["FENIX SEGUROS"],
        ["PATRULLA PERRUNA", "ANIMACIONES"],
        ["MERCADO MUNICIPAL", "VERDULERIA"],
        ["DESPACHANTE DE ADUANA"],
        ["CONSTRUCTORA", "OBRAS PUBLICAS Y PRIVADAS"],
        ["INSPECCION TECNICA VEHICULAR"],
        ["ARCA CONTINENTAL"],
        ["PREVENCION SALUD", "PREPAGA"],
        ["CENTRO MEDICO", "TURNOS"],
        ["AGUA VITAL"],
    ):
        assert coincidencias(privado, v) == set(), privado


# --- palabras cortadas: "parecido", que revisa y nunca cierra ------------------
#
# A pedido del operador el 17/09: "si se acerca algo, que salte la alerta". Con
# una letra mas de tolerancia disparaban 16 de 59 rotulos privados; la regla de
# cortada dispara 3 de 68 y recupera las lecturas que de verdad se pierden.


def test_una_palabra_cortada_es_un_parecido_y_no_una_coincidencia():
    from triage.emergencia import hay_emergencia, parecidos

    from pathlib import Path

    from triage.emergencia import cargar_vocabulario

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    assert "AMBULANCIA" in parecidos(["AMBULAN"])
    assert "POLICIA" in parecidos(["POLIC"])
    assert "GENDARMERIA" in parecidos(["GENDARM"], v)
    assert "PREFECTURA" in parecidos(["PREFECT"], v)
    assert "AMBULANCIA" in parecidos(["AUBULAN"]), "una letra mal, como siempre"

    # `AMBULAN` + `40` y no + la patente: pegada a `AF850AE` la ventana
    # `AMBULANA` queda a dos letras de `AMBULANCIA` y ya es coincidencia entera.
    marca = hay_emergencia({7: ["AMBULAN", "40"], 9: ["AMBULAN"]})
    assert marca, "alcanza para que lo mire una persona"
    assert marca.terminos == set() and marca.frames == []
    assert "AMBULANCIA" in marca.parecidos
    assert marca.frames_parecidos == [7, 9]


def test_un_parecido_no_se_busca_adentro_de_otra_palabra():
    from triage.emergencia import parecidos

    assert parecidos(["POLICARBONATOS"]) == set()
    assert parecidos(["AMBU"]) == set(), "cuatro letras no alcanzan"
    assert parecidos(["SAM"]) == set(), "los cortos no tienen cortada"


def test_una_coincidencia_entera_no_cuenta_ademas_como_parecido():
    from triage.emergencia import hay_emergencia

    marca = hay_emergencia({7: ["AMBULANCIA"]})
    assert marca.terminos == {"AMBULANCIA"}
    assert marca.parecidos == set()


def test_el_costo_medido_de_la_cortada_queda_escrito():
    """Tres rotulos privados disparan el parecido. Van a revision, no se cierran."""
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias, parecidos

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    for privado in (["URGENCIAS", "PLOMERIA Y GAS"], ["FISCAL", "CONTADOR"], ["EMERGE", "MODAS"]):
        assert parecidos(privado, v), privado
        assert coincidencias(privado, v) == set(), "parecido si, coincidencia no"


def test_el_motivo_del_parecido_dice_que_lo_decide_una_persona():
    from triage.emergencia import Emergencia, motivo

    texto = motivo(Emergencia(terminos=set(), frames=[], parecidos={"AMBULANCIA"},
                              frames_parecidos=[7]))
    assert "parecido" in texto and "AMBULANCIA" in texto and "persona" in texto


def test_lo_de_bomberos_no_marca_privados_parecidos():
    """Con la anulacion encendida, un falso positivo cierra una multa valida.

    Por eso NO estan `RESCATE` (grua de auxilio), `INCENDIO` (venta de
    matafuegos), `BOMBA` (bombas de agua), `CUARTEL` (la localidad de Cuartel V)
    ni `100`, el telefono de bomberos, que aparece en cualquier publicidad.
    """
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    for privado in (
        ["AUXILIO Y RESCATE", "GRUAS PEREZ"],
        ["EQUIPOS CONTRA INCENDIO", "MATAFUEGOS"],
        ["BOMBAS SUMERGIBLES", "SERVICE"],
        ["CORRALON CUARTEL V", "MORENO"],
        ["100% NATURAL", "SODA"],
        ["TRANSPORTES ROMERO"],
        ["NOMBRE Y APELLIDO"],
        ["BOMBONES", "GOLOSINAS"],
        ["FUEGO Y SABOR", "PARRILLA"],
        ["VOLUNTARIOS CARITAS"],
    ):
        assert coincidencias(privado, v) == set(), privado


# --- el patrullero de iguazu/3/408/B, 22/08 --------------------------------
#
# Salio con acta. El detector CORRIO sobre su traza y no lo marco: la rotulacion
# va espejada en el capo -para que se lea en el retrovisor- y en diagonal sobre la
# puerta, y a la escala unica del recorte entero el OCR solo veia la patente.
#
# Medido sobre los dos frames archivados del vehiculo: la marca aparece recien al
# partir el recorte en bandas y mirarlas tambien espejadas. Con el recorte entero,
# a cualquier escala entre 2x y 6x, no aparece nunca.

CASO_PATRULLERO = (
    "datos/casos/gvialblobcontainer_FOTOS_iguazu_3_408_"
    "40820260822080403_T025_40820260822080403_T025_00B.jpg"
)
# Las cajas salen de correr el detector de vehiculos sobre esos dos frames y
# quedarse con la que contiene el `recuadro_patente` que el propio caso archivo.
PATRULLERO = {
    "acta2_foto1_28.jpg": (28, (369, 343, 641, 628)),
    "acta2_foto2_31.jpg": (31, (602, 492, 1074, 860)),
}


def test_marca_al_patrullero_con_la_rotulacion_espejada():
    """Un patrullero no se multa nunca, aunque lleve el rotulo al reves."""
    import pathlib

    import pytest

    base = pathlib.Path(CASO_PATRULLERO)
    if not base.exists():
        pytest.skip("falta el caso archivado del patrullero")

    import cv2

    from triage.asociacion import Deteccion, Traza
    from triage.emergencia import detectar

    imagenes, detecciones = {}, []
    for archivo, (frame, (x1, y1, x2, y2)) in PATRULLERO.items():
        imagenes[frame] = cv2.imread(str(base / archivo))
        detecciones.append(Deteccion(frame=frame, track_id=1, x1=x1, y1=y1,
                                     x2=x2, y2=y2, confianza=0.9))

    marca = detectar(imagenes, Traza(track_id=1, detecciones=detecciones))
    assert "POLICIA" in marca.terminos, (
        f"el patrullero tiene que quedar marcado; se leyó {marca.terminos}"
    )
    assert marca.frames == [28, 31], "los dos frames tienen que aportar"


def test_una_ambulancia_que_solo_dice_EMERGENCIAS_queda_marcada():
    """`EMERGENCIA` a secas se saco el 25/08 y se repone el 26/08. Aca esta el porque.

    Se saco por un falso positivo HIPOTETICO: `SALIDA DE EMERGENCIA`, la leyenda
    de todo colectivo. El corpus con el que lo probe lo escribi yo; nunca lo
    observe en los datos.

    El costo aparecio al dia siguiente. La ambulancia de UCEMED de
    `san_francisco/3/F21` del 26/08 lleva escrito `EMERGENCIAS` a secas —no
    "emergencias medicas"— y salio APROBADA con acta.

    Y la evidencia va en contra del miedo: en los 55 casos marcados hasta el
    26/08, `EMERGENCIA` disparo 4 veces y las cuatro eran ambulancias
    -F11, F16, F17 y F22, todas de San Francisco-. Los colectivos SI se estan
    marcando, pero por `BUENOS AIRES`, nunca por `EMERGENCIA`: el OCR no esta
    leyendo la leyenda de la salida de emergencia.

    Si algun dia aparece un colectivo anulado por este termino, el arreglo es
    sacarlo de `datos/vocabulario_emergencia.json`, que es un archivo de datos.
    """
    from pathlib import Path

    from triage.emergencia import cargar_vocabulario, coincidencias

    v = cargar_vocabulario(Path("datos/vocabulario_emergencia.json"))
    ucemed = ["UCEMED", "424000", "EMERGENCIAS", "AE 363 EG"]
    assert "EMERGENCIA" in coincidencias(ucemed, v)
    # El singular tambien, que es como lo rotulan otras: una letra de diferencia.
    assert "EMERGENCIA" in coincidencias(["EMERGENCIA MOVIL"], v)
