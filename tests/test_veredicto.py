from triage.camaras import ConfigCamara, LineaDetencion, RepositorioCamaras
from triage.dominio import Decision
from triage.veredicto import analizar_rafaga

BASE = "https://s.example.net/media/DATA/rawson/11/202606/W15"


def test_multicarril_va_a_revision_sin_descargar(tmp_path):
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg", f"{BASE}_002B.jpg"],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    assert "carril" in v.motivo.lower()


def test_camara_sin_calibrar_va_a_revision(tmp_path):
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg", f"{BASE}_002A.jpg"],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    assert "calibr" in v.motivo.lower()


def test_rafaga_vacia_va_a_revision(tmp_path):
    v = analizar_rafaga(
        urls=[],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        api_key="x",
    )
    assert v.decision is Decision.REVISION


def test_error_de_descarga_va_a_revision(tmp_path):
    repo = RepositorioCamaras(tmp_path / "c.json")
    repo.guardar(
        ConfigCamara(
            clave="rawson/11/A",
            linea=LineaDetencion(0, 800, 2560, 800),
            margen_acta=3,
            margen_video=5,
        )
    )
    v = analizar_rafaga(
        urls=[f"{BASE}_001A.jpg?se=2020-01-01T00%3A00%3A00Z"],
        repo_camaras=repo,
        api_key="x",
    )
    assert v.decision is Decision.REVISION
    # La camara de esa URL no esta calibrada, asi que sale por ahi antes de
    # intentar la descarga. Lo que se verifica es que NINGUN camino devuelva
    # algo que no sea REVISION.
    assert v.motivo


def _lectura(indice, tir, instante, recuperado=False):
    from triage.overlay.serie import LecturaFrame

    return LecturaFrame(indice=indice, tir=tir, instante=instante, recuperado=recuperado)


def test_incoherencia_entre_timestamp_y_tir_va_a_revision():
    """La diferencia timestamp - TIR es una constante del evento: si varia, hay error."""
    from triage.veredicto import _incoherencia

    # frame 0 -> 5.0 - 2.0 = 3.0 ; frame 1 -> 6.0 - 2.5 = 3.5  -> incoherente
    lecturas = [_lectura(0, 2.0, 5.0), _lectura(1, 2.5, 6.0)]
    assert "desfasaje" in _incoherencia(lecturas)


def test_coherencia_correcta_no_bloquea():
    from triage.veredicto import _incoherencia

    lecturas = [_lectura(0, 2.0, 5.0), _lectura(1, 2.5, 5.5)]   # constante 3.0
    assert _incoherencia(lecturas) is None


def test_sin_fechas_legibles_la_guarda_calla():
    """Sin al menos dos frames con timestamp propio, la guarda no concluye nada."""
    from triage.veredicto import _incoherencia

    lecturas = [_lectura(0, 2.0, None), _lectura(1, 2.5, None)]
    assert _incoherencia(lecturas) is None


def test_los_recuperados_no_cuentan_para_la_guarda():
    """En un frame recuperado el TIR se despejo de la constante: la cumple por
    construccion y no aporta evidencia de coherencia."""
    from triage.veredicto import _incoherencia

    # El unico frame con lectura propia es el 0; el 1 tiene un desfasaje distinto
    # pero fue recuperado, asi que no deberia disparar la guarda.
    lecturas = [_lectura(0, 2.0, 5.0), _lectura(1, 9.9, 99.0, recuperado=True)]
    assert _incoherencia(lecturas) is None


def test_orden_por_indice_y_por_timestamp_deben_coincidir():
    """Dos fuentes independientes del mismo orden: si discrepan, la rafaga es dudosa.

    El indice de rafaga viene en la URL y el timestamp en el overlay. Cruzarlos
    detecta lo que ninguna de las dos detecta sola: frames de eventos distintos
    mezclados en una misma rafaga.
    """
    from triage.veredicto import _orden_discrepante

    # El frame 1 es posterior por indice pero anterior por reloj.
    lecturas = [_lectura(0, 2.0, 105.0), _lectura(1, 2.5, 100.0)]
    problema = _orden_discrepante(lecturas)
    assert problema is not None
    assert "timestamp" in problema


def test_orden_coincidente_no_bloquea():
    from triage.veredicto import _orden_discrepante

    lecturas = [_lectura(0, 2.0, 100.0), _lectura(1, 2.5, 100.5)]
    assert _orden_discrepante(lecturas) is None


def test_sin_timestamps_no_se_juzga_el_orden():
    """La guarda solo habla cuando tiene dos frames con timestamp propio."""
    from triage.veredicto import _orden_discrepante

    assert _orden_discrepante([_lectura(0, 2.0, None), _lectura(1, 2.5, None)]) is None
    assert _orden_discrepante([_lectura(0, 2.0, 100.0)]) is None


def test_los_recuperados_no_juzgan_el_orden():
    """Su instante salio de la constante: seguirian el orden por construccion."""
    from triage.veredicto import _orden_discrepante

    lecturas = [_lectura(0, 2.0, 105.0), _lectura(1, 2.5, 100.0, recuperado=True)]
    assert _orden_discrepante(lecturas) is None


def test_tir_del_cruce_mayor_que_la_fase_roja_va_a_revision():
    """El TIR del CRUCE no puede superar la duracion del rojo de esa esquina."""
    from triage.veredicto import _tir_del_cruce_imposible

    problema = _tir_del_cruce_imposible(91.0, {"rojo": 88})
    assert problema is not None
    assert "91" in problema and "88" in problema


def test_solo_se_juzga_el_frame_del_cruce_no_la_rafaga_entera():
    """El caso que rompio: la rafaga sigue disparando despues del cruce.

    Medido sobre los 382 casos del 19/08: en `pocito/A`, con rojo real de 75 s, las
    rafagas rechazadas iban de TIR 71 a 79. El cruce caia dentro del rojo y los
    frames del final se pasaban, asi que el caso entero se abortaba por frames que
    no sostienen ninguna afirmacion del acta.

    El sesgo no era aleatorio: se comia los cruces al final del rojo, o sea el que
    se adelanta al verde.
    """
    from triage.veredicto import _tir_del_cruce_imposible

    # Cruce a los 73 s de un rojo de 75: es infraccion, aunque la rafaga siga
    # hasta TIR 79.
    assert _tir_del_cruce_imposible(73.0, {"rojo": 75}) is None
    # Y el borde: 72.2 con rojo 72 es un caso REAL de `pocito/B` que se aprobo.
    # Se sigue rechazando, pero ahora solo cuando el que se pasa es el cruce.
    assert _tir_del_cruce_imposible(72.2, {"rojo": 72}) is not None


def test_sin_duracion_de_rojo_acordada_no_se_juzga_el_tir():
    """Si la camara no tiene un rojo confirmado, la guarda no concluye nada."""
    from triage.veredicto import _tir_del_cruce_imposible

    assert _tir_del_cruce_imposible(91.0, {}) is None
    assert _tir_del_cruce_imposible(91.0, {"amarillo": 3}) is None


def test_consenso_de_fases_exige_mayoria_amplia(monkeypatch):
    """Con lecturas repartidas no se fija ningun valor.

    Es el caso real de una camara donde `88` se lee `68` o `86` en la mitad de los
    frames: fijar el ganador por mayoria simple daria `68`, y entonces todo TIR
    entre 68 y 88 seria rechazado como imposible siendo valido.
    """
    import numpy as np

    import triage.veredicto as v

    repartidas = iter([{"rojo": 68}, {"rojo": 86}, {"rojo": 88}, {"rojo": 68}])
    monkeypatch.setattr(v, "leer_fases", lambda img: next(repartidas))
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(4)}
    assert v.fases_consensuadas(imagenes) == {}


def test_consenso_de_fases_acepta_lo_unanime(monkeypatch):
    import numpy as np

    import triage.veredicto as v

    monkeypatch.setattr(v, "leer_fases", lambda img: {"rojo": 75, "verde": 27})
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(4)}
    assert v.fases_consensuadas(imagenes) == {"rojo": 75, "verde": 27}


def test_una_duracion_de_rojo_absurda_no_dispara_la_guarda():
    """Leer `ROJO: 0 seg.` es un error de lectura, no una esquina rarisima.

    La `O` de `ROJO` se lee como cero bastante seguido. Sin este piso, un rojo de
    0 segundos hacia que TODO frame lo superara y la rafaga entera se fuera a
    revision: paso en tres rafagas reales de la misma camara.
    """
    from triage.veredicto import _tir_del_cruce_imposible

    assert _tir_del_cruce_imposible(19.2, {"rojo": 0}) is None
    assert _tir_del_cruce_imposible(19.2, {"rojo": 75}) is None
    # Con un rojo plausible y un TIR que si lo supera, la guarda habla.
    assert _tir_del_cruce_imposible(91.0, {"rojo": 75}) is not None


def test_una_revision_conserva_los_frames_que_el_motor_ya_calculo():
    """Una revision no significa que el motor no sepa nada.

    Cuando sale por vehiculo de emergencia o por patente no reconocida, el cruce
    ya se encontro y los cuatro frames ya se eligieron. Tirarlos obligaria al
    operador a tipear a mano algo que estaba calculado.
    """
    from triage.dominio import CalidadFoto1, Decision, Evidencia
    from triage.veredicto import Veredicto, con_formulario

    ev = Evidencia(foto1=4, foto2=9, video_desde=3, video_hasta=11,
                   calidad_foto1=CalidadFoto1.COMPLETO)
    revision = Veredicto(decision=Decision.REVISION, motivo="posible ambulancia")

    salida = con_formulario(revision, ev, camara="A")

    assert salida.decision is Decision.REVISION, "no cambia el veredicto"
    assert salida.motivo == "posible ambulancia"
    assert salida.formulario.foto1 == 4
    assert salida.formulario.foto2 == 9
    assert salida.formulario.fotoVideoDesde == 3
    assert salida.formulario.fotoVideoHasta == 11
    assert salida.formulario.camara == "A"
    assert salida.formulario.dominio is None, "sin patente leida no se inventa una"


# --- Las fases son constantes de la esquina y se guardan por camara ---------


def test_hacen_falta_dos_rafagas_para_fijar_una_fase(monkeypatch):
    """Una sola rafaga no alcanza, por mas unanime que sea.

    Antes la primera que juntara mayoria fijaba el valor para siempre. Medido
    sobre los 382 casos archivados el 19/08: en `pocito/A`, cuyo rojo real son
    75 s, quedo fijado `71` y 19 rafagas se rechazaron enteras contra ese numero.
    El error no es aleatorio dentro de una rafaga -el mismo frame borroso se lee
    mal igual en todos los intentos-, asi que la mayoria interna no lo detecta.
    Dos rafagas son dos escenas distintas: que coincidan significa algo.
    """
    import numpy as np

    import triage.veredicto as V

    veces = []

    def falsas(imagen):
        veces.append(1)
        return {"rojo": 88}

    monkeypatch.setattr(V, "leer_fases", falsas)
    V.olvidar_fases("esquina-y")
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}

    assert V.fases_consensuadas(imagenes, "esquina-y") == {}, "la primera se abstiene"
    assert V.fases_consensuadas(imagenes, "esquina-y") == {"rojo": 88}, "la segunda corrobora"
    assert len(veces) == 6, "voto en las dos primeras rafagas"

    # Y de ahi en mas no vuelve a votar: son seis pasadas del detector de texto,
    # 1.8s de los 9.1 que costaba leer una rafaga de 22 frames.
    assert V.fases_consensuadas(imagenes, "esquina-y") == {"rojo": 88}
    assert len(veces) == 6, "volvio a votar con el valor ya confirmado"
    V.olvidar_fases("esquina-y")


def test_dos_rafagas_que_discrepan_no_fijan_nada(monkeypatch):
    """Corroborar es coincidir. Dos lecturas distintas no confirman ninguna."""
    import numpy as np

    import triage.veredicto as V

    V.olvidar_fases("esquina-z")
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}

    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 71})
    assert V.fases_consensuadas(imagenes, "esquina-z") == {}
    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 75})
    assert V.fases_consensuadas(imagenes, "esquina-z") == {}, "discrepan: nada fijado"
    # La tercera coincide con la segunda y recien ahi se fija.
    assert V.fases_consensuadas(imagenes, "esquina-z") == {"rojo": 75}
    V.olvidar_fases("esquina-z")


def test_una_rafaga_que_se_abstiene_no_fija_nada(monkeypatch):
    """Guardar la abstencion dejaria a la camara sin cota de rojo para siempre.

    La proxima rafaga puede leerlas bien, y entonces conviene que lo intente.
    """
    import numpy as np

    import triage.veredicto as V

    ruidosas = iter([{"rojo": 88}, {"rojo": 68}, {"rojo": 86}])
    monkeypatch.setattr(V, "leer_fases", lambda imagen: next(ruidosas))
    V.olvidar_fases("esquina-ruidosa")
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}

    assert V.fases_consensuadas(imagenes, "esquina-ruidosa") == {}

    # Dos rafagas unanimes despues, el valor queda fijado.
    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 88})
    assert V.fases_consensuadas(imagenes, "esquina-ruidosa") == {}
    assert V.fases_consensuadas(imagenes, "esquina-ruidosa") == {"rojo": 88}
    V.olvidar_fases("esquina-ruidosa")


# --- el TIR no retrocede ----------------------------------------------------


def test_el_tir_no_puede_retroceder_a_lo_largo_de_la_rafaga():
    """El caso real que costo un acta.

    Rafaga `812...20260816153056`: el frame 1 salio con TIR 9.2 mientras el 0 tenia
    0.0 y el 6 tenia 0.2. Nueve segundos de rojo entre frames separados por
    decimas. Ese valor fue tomado como el arranque del rojo, el cruce del frame 1
    conto como "en rojo" con el semaforo todavia en amarillo, y salio una multa que
    no correspondia.
    """
    from triage.veredicto import _tir_retrocede

    lecturas = [
        _lectura(0, 0.0, 100.0),
        _lectura(1, 9.2, 100.2),      # el intruso
        _lectura(2, 0.0, 100.4),
        _lectura(6, 0.2, 101.2),
    ]
    problema = _tir_retrocede(lecturas)
    assert problema is not None
    assert "frame 1" in problema and "9.2" in problema


def test_una_rafaga_normal_no_dispara_la_guarda_de_monotonia():
    """Arranca en amarillo -TIR clavado en 0.0- y despues sube. Es lo normal."""
    from triage.veredicto import _tir_retrocede

    lecturas = [
        _lectura(0, 0.0, 100.0),
        _lectura(1, 0.0, 100.2),
        _lectura(2, 0.0, 100.4),
        _lectura(3, 0.2, 100.6),
        _lectura(4, 0.4, 100.8),
        _lectura(5, 2.0, 102.4),
    ]
    assert _tir_retrocede(lecturas) is None


def test_la_monotonia_se_mide_por_indice_no_por_orden_de_llegada():
    """Las lecturas pueden venir en cualquier orden; el invariante es por indice."""
    from triage.veredicto import _tir_retrocede

    assert _tir_retrocede([_lectura(5, 2.0, 102.0), _lectura(1, 0.2, 100.2)]) is None
    assert _tir_retrocede([_lectura(5, 0.2, 102.0), _lectura(1, 2.0, 100.2)]) is not None


def test_la_monotonia_tolera_el_redondeo_pero_no_una_decima():
    """El contador se lee con una decima: cualquier retroceso real es de 0.1."""
    from triage.veredicto import _tir_retrocede

    assert _tir_retrocede([_lectura(0, 2.0, 100.0), _lectura(1, 2.0, 100.2)]) is None
    assert _tir_retrocede([_lectura(0, 2.0, 100.0), _lectura(1, 1.9, 100.2)]) is not None


# --- multas repetidas -------------------------------------------------------
#
# Dos caminos llevan a multar dos veces por un mismo cruce: las camaras A y B de
# una esquina capturan al mismo vehiculo en el mismo cruce -dos eventos, una
# infraccion-, y la cola devuelve los casos salteados, asi que un caso vuelve.


def _infraccion(patente="AB123CD", actas=()):
    from triage.dominio import Decision
    from triage.veredicto import Acta, Formulario, Veredicto

    return Veredicto(
        decision=Decision.INFRACCION,
        motivo="cruzo con el rojo iniciado",
        patente=patente,
        formulario=Formulario(dominio=patente),
        actas=[Acta(patente=p, formulario=Formulario(dominio=p)) for p in actas],
    )


def test_una_patente_ya_multada_baja_el_caso_a_revision():
    from triage.dominio import Decision
    from triage.veredicto import _repetida

    v = _repetida(_infraccion("AB123CD"), lambda: {"AB123CD", "ZZ999XX"})
    assert v.decision is Decision.REVISION
    assert "AB123CD" in v.motivo


def test_una_patente_nueva_no_se_toca():
    from triage.dominio import Decision
    from triage.veredicto import _repetida

    v = _repetida(_infraccion("AB123CD"), lambda: {"ZZ999XX"})
    assert v.decision is Decision.INFRACCION


def test_va_a_REVISION_y_no_a_NO_INFRACCION():
    """Puede ser legitima: el mismo vehiculo cruzando en rojo otra vez, mas tarde.

    Lo que no se puede es emitirla sola. Descartarla seria perder una infraccion
    real; emitirla, cobrarle dos veces a una persona.
    """
    from triage.dominio import Decision
    from triage.veredicto import _repetida

    v = _repetida(_infraccion("AB123CD"), lambda: {"AB123CD"})
    assert v.decision is Decision.REVISION
    assert v.decision is not Decision.NO_INFRACCION
    assert "a mano" in v.motivo


def test_con_varias_actas_alcanza_una_repetida_para_frenar_el_caso():
    """Emitir las demas y callar la repetida cerraria el caso con la duda adentro."""
    from triage.dominio import Decision
    from triage.veredicto import _repetida

    v = _repetida(_infraccion("AB123CD", actas=("AB123CD", "EF456GH")),
                  lambda: {"EF456GH"})
    assert v.decision is Decision.REVISION
    assert "EF456GH" in v.motivo


def test_sin_consulta_de_patentes_no_cambia_nada():
    """El guard es opcional: sin registro detras, el analisis sigue igual."""
    from triage.dominio import Decision
    from triage.veredicto import _repetida

    assert _repetida(_infraccion(), None).decision is Decision.INFRACCION


def test_si_la_consulta_falla_el_analisis_sigue():
    """Un problema de disco no puede tumbar un veredicto ya calculado."""
    from triage.dominio import Decision
    from triage.veredicto import _repetida

    def revienta():
        raise RuntimeError("la base esta bloqueada")

    assert _repetida(_infraccion(), revienta).decision is Decision.INFRACCION


def test_lo_que_no_es_infraccion_no_se_mira():
    from triage.dominio import Decision
    from triage.veredicto import Veredicto, _repetida

    v = Veredicto(decision=Decision.REVISION, motivo="patente ilegible",
                  patente="AB123CD")
    assert _repetida(v, lambda: {"AB123CD"}).motivo == "patente ilegible"


def test_acta_de_deja_en_el_veredicto_lo_que_contesto_la_api(monkeypatch):
    """EL ESLABON QUE NO ESTABA CUBIERTO.

    Todo lo demas se testeaba inyectando el JSON a mano, asi que se podia vaciar
    `lecturas_a_json(dominio.lecturas)` a `[]` en `_acta_de` y la suite entera
    seguia verde: las lecturas se capturaban, se empaquetaban, y no llegaban al
    veredicto que se archiva.
    """
    import triage.veredicto as V
    from triage.dominio import CalidadFoto1, Decision, Evidencia
    from triage.evidencia import ResultadoEvidencia
    from triage.lector_dominio import Dominio, LecturaDeChapa
    from triage.patente import Candidato, Deteccion

    det = Deteccion(texto="AF123CH", score=0.96, formato_valido=True, dscore=0.8,
                    region="ar", region_score=0.9,
                    candidatos=(Candidato("AF123CH", 0.96, True),
                                Candidato("AF123CN", 0.71, True)))
    dominio = Dominio(texto="AF123CH", score=0.96, confiable=True, frame=4,
                      lecturas=(LecturaDeChapa(4, "AF123CH", 0.96, True, (det,)),))

    monkeypatch.setattr(V, "seleccionar_evidencia", lambda **kw: ResultadoEvidencia(
        Decision.INFRACCION, "cruzo con el rojo iniciado",
        Evidencia(foto1=4, foto2=8, video_desde=3, video_hasta=9,
                  calidad_foto1=CalidadFoto1.COMPLETO)))
    monkeypatch.setattr(V, "leer_dominio", lambda *a, **kw: dominio)
    monkeypatch.setattr(V, "_recuadro_de_chapa", lambda *a, **kw: {"frame": 4, "caja": [1, 2, 3, 4]})
    monkeypatch.setattr(V, "detector_del_entorno", lambda: object())
    monkeypatch.setattr(V, "detectar_emergencia", lambda *a, **kw: None)
    monkeypatch.setattr(V, "cargar_vocabulario", lambda ruta: ())

    class _Url:
        camara = "pocito/3/812/B"

    from types import SimpleNamespace
    from triage.dominio import Cruce

    elegido = SimpleNamespace(
        traza=None, cruce=Cruce(c_inicio=4, c_fin=5, c_previo=3, c_mitad=3),
        visibilidad=None, salida_confirmada=True,
        # Que parte del vehiculo se estimo sobre la senda, por frame. `foto1` es
        # el 4 (ver el `seleccionar_evidencia` falso de arriba).
        pasada={3: 0.1, 4: 0.3, 5: 1.0},
    )
    veredicto = V._acta_de(
        elegido, frames=[], tir_por_indice={4: 1.2}, fases={},
        config=_config_minima(), imagenes={},
        frames_url=[_Url()],
        repo_camaras=SimpleNamespace(ruta=__import__("pathlib").Path("datos/camaras.json")),
        api_key="x", tamano=(1440, 2560),
    )

    assert veredicto.decision is Decision.INFRACCION
    assert veredicto.patente == "AF123CH"
    # La fraccion del vehiculo sobre la senda en `foto1` se archiva con el caso:
    # es lo que permite ajustar el umbral de "medio vehiculo" con actas reales.
    assert veredicto.pasado_foto1 == 0.3
    assert len(veredicto.lecturas_patente) == 1, "la respuesta de la API no llego"
    lectura = veredicto.lecturas_patente[0]
    assert lectura["frame"] == 4
    assert [c["texto"] for c in lectura["detecciones"][0]["candidatos"]] == [
        "AF123CH", "AF123CN",
    ]


def _config_minima():
    """La config de camara que `_acta_de` toca antes de elegir la evidencia."""
    from types import SimpleNamespace

    return SimpleNamespace(margen_acta=0, margen_video=0,
                           margen_lampara=0.0, margen_fin_rojo=2.0,
                           correr_al_margen=False, foto1_estricta=False)


def test_acta_de_archiva_por_que_no_se_vio_la_salida(monkeypatch):
    """`sin_salida` viaja al JSON del caso: con eso se recalibran las salidas."""
    import triage.veredicto as V
    from types import SimpleNamespace
    from triage.cruce import SinSalida
    from triage.dominio import CalidadFoto1, Cruce, Decision, Evidencia
    from triage.evidencia import ResultadoEvidencia

    recibido = {}

    def falso(**kw):
        recibido.update(kw)
        return ResultadoEvidencia(
            Decision.REVISION, "cruzó ... pero " + kw["sin_salida"],
            Evidencia(foto1=4, foto2=None, video_desde=3, video_hasta=None,
                      calidad_foto1=CalidadFoto1.COMPLETO))
    monkeypatch.setattr(V, "seleccionar_evidencia", falso)

    class _Url:
        camara = "pocito/3/812/B"

    elegido = SimpleNamespace(
        traza=None, cruce=Cruce(c_inicio=5, c_fin=24, c_previo=4, c_mitad=4),
        visibilidad=None, salida_confirmada=False, pasada={},
        sin_salida=SinSalida(frame=24, llego_al_final=True, hasta_la_salida=35.0),
    )
    veredicto = V._acta_de(
        elegido, frames=[], tir_por_indice={5: 1.2}, fases={},
        config=_config_minima(), imagenes={}, frames_url=[_Url()],
        repo_camaras=SimpleNamespace(ruta=__import__("pathlib").Path("datos/camaras.json")),
        api_key="x", tamano=(1440, 2560),
    )
    assert "terminó" in recibido["sin_salida"] and "35 px" in recibido["sin_salida"]
    assert veredicto.decision is Decision.REVISION
    assert veredicto.sin_salida == {"frame": 24, "llego_al_final": True, "hasta_la_salida": 35.0}


def test_el_limitador_es_uno_solo_para_toda_la_rafaga(monkeypatch):
    """UN LIMITADOR POR RAFAGA, NO POR VEHICULO.

    `_acta_de` corre una vez por infractor, asi que un limitador creado adentro
    dejaria pasar 8 llamadas por segundo POR VEHICULO: con tres autos serian 24 y
    el limite del plan se pasaria justo en los casos con mas llamadas en vuelo.

    Arma DOS infractores con el mismo patron que hace correr `_acta_de` de verdad
    en `test_acta_de_deja_en_el_veredicto_lo_que_contesto_la_api`, pero a traves
    de `_varias_actas` -que es quien arma `comunes` UNA sola vez en `_analizar` y
    se lo pasa a cada llamada- espiando que `limitador` le llega a `leer_dominio`
    en cada una.
    """
    import triage.veredicto as V
    from triage.dominio import CalidadFoto1, Cruce, Decision, Evidencia
    from triage.evidencia import ResultadoEvidencia
    from triage.lector_dominio import Dominio

    vistos = []
    monkeypatch.setattr(
        V, "leer_dominio",
        lambda *a, limitador=None, **k: vistos.append(limitador) or Dominio(texto=None),
    )
    monkeypatch.setattr(V, "seleccionar_evidencia", lambda **kw: ResultadoEvidencia(
        Decision.INFRACCION, "cruzo con el rojo iniciado",
        Evidencia(foto1=4, foto2=8, video_desde=3, video_hasta=9,
                  calidad_foto1=CalidadFoto1.COMPLETO)))
    monkeypatch.setattr(V, "_recuadro_de_chapa", lambda *a, **kw: {"frame": 4, "caja": [1, 2, 3, 4]})
    monkeypatch.setattr(V, "detector_del_entorno", lambda: object())
    monkeypatch.setattr(V, "detectar_emergencia", lambda *a, **kw: None)
    monkeypatch.setattr(V, "cargar_vocabulario", lambda ruta: ())

    class _Url:
        camara = "pocito/3/812/B"

    from pathlib import Path
    from types import SimpleNamespace

    # Dos infractores, misma rafaga: dos llamadas a `_acta_de`.
    culpables = [
        SimpleNamespace(traza=None, cruce=Cruce(c_inicio=4, c_fin=5, c_previo=3, c_mitad=3),
                        visibilidad=None, salida_confirmada=True, pasada={}),
        SimpleNamespace(traza=None, cruce=Cruce(c_inicio=9, c_fin=10, c_previo=8, c_mitad=8),
                        visibilidad=None, salida_confirmada=True, pasada={}),
    ]
    comunes = dict(
        frames=[], tir_por_indice={4: 1.2, 9: 2.0}, fases={},
        config=_config_minima(), imagenes={},
        frames_url=[_Url()],
        repo_camaras=SimpleNamespace(ruta=Path("datos/camaras.json")),
        api_key="x", tamano=(1440, 2560),
        limitador=object(),
    )
    V._varias_actas(culpables, comunes)

    assert len(vistos) == 2
    assert vistos[0] is vistos[1] is not None, "el mismo objeto para los dos"


def test_analizar_construye_un_limitador_de_verdad(monkeypatch):
    """LA LINEA QUE PUEDE BORRARSE SIN QUE NADIE SE ENTERE.

    El test de arriba prueba el TRANSPORTE con un `comunes` armado a mano. Este
    prueba el SITIO DE CONSTRUCCION, que es lo que falla en silencio: sin la linea
    de `_analizar`, `_acta_de` toma su default `None`, `leer_patente` trata `None`
    como "sin limite", y se vuelve a las rafagas sin limitar del 20/08 —40% de
    429— sin que ningun test se ponga rojo.
    """
    import numpy as np
    import triage.veredicto as V
    from pathlib import Path
    from types import SimpleNamespace

    from triage.cuota import Limitador

    vistos = []

    def espiar(_elegido, **comunes):
        vistos.append(comunes.get("limitador"))
        return V.Veredicto(decision=V.Decision.REVISION, motivo="espiado")

    monkeypatch.setattr(V, "_acta_de", espiar)
    # Ninguna de estas piezas pesadas -deteccion, seguimiento, cruces- importa
    # para lo que se mide aca: solo hace falta que `_analizar` llegue a armar
    # `comunes` y a llamar a `_acta_de`, sin infractores de por medio.
    monkeypatch.setattr(V, "leer_rafaga", lambda imagenes, clave: [])
    monkeypatch.setattr(V, "ordenar_temporalmente", lambda lecturas: [])
    monkeypatch.setattr(V, "fases_consensuadas", lambda *a, **kw: {})
    monkeypatch.setattr(V, "detectar_cajas", lambda imagenes: {})
    monkeypatch.setattr(V, "asociar", lambda cajas, instantes=None: [])
    monkeypatch.setattr(V, "analizar_cruces", lambda **kw: [])
    monkeypatch.setattr(V, "contar_mano_contraria", lambda *a, **kw: 0)

    imagenes = {1: np.zeros((10, 10, 3), np.uint8)}
    config = SimpleNamespace(linea=None, tramos_salida=None)
    repo = SimpleNamespace(ruta=Path("datos/camaras.json"))

    V._analizar(imagenes, [], config, repo, "x", clave="FOTOS/sf/3/F14/A")

    assert vistos, "`_acta_de` ni siquiera se llamo: el armado de la rafaga no sirve"
    assert isinstance(vistos[0], Limitador)


# --- las fases aprendidas sobreviven al reinicio del servicio -----------------
#
# EL CASO QUE LO DESTAPO: `san_francisco/F14/A`, rafaga del 17/08. El overlay dice
# `ROJO: 63 seg.` y el acta salio con `foto2` en TIR 66.0 y el fin del video en
# 67.0, las dos con el semaforo YA EN VERDE. El techo existe y funciona; lo que
# fallo es que nunca llego a activarse.
#
# El motivo: una fase se da por buena recien cuando DOS rafagas distintas leen lo
# mismo, y eso vivia solo en memoria. Esa camara tiene una sola rafaga archivada,
# asi que nunca hubo segunda. Y peor: cada reinicio del servicio borraba lo
# aprendido de TODAS las camaras, con lo que la cuenta volvia a empezar de cero
# una y otra vez.


def _reiniciar_el_servicio():
    """Simula arrancar de nuevo: se pierde la memoria, queda lo que esta en disco."""
    import triage.veredicto as V

    V._fases_por_camara.clear()
    V._candidatas_por_camara.clear()
    V._origen_de_las_fases = None


def test_lo_aprendido_sobrevive_al_reinicio(monkeypatch, tmp_path):
    """Sin esto, cada reinicio dejaba a las 65 camaras otra vez sin techo."""
    import numpy as np

    import triage.veredicto as V

    ruta = tmp_path / "fases_camaras.json"
    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 63})
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}
    _reiniciar_el_servicio()

    assert V.fases_consensuadas(imagenes, "sf/F14/A", ruta) == {}, "la primera se abstiene"
    assert V.fases_consensuadas(imagenes, "sf/F14/A", ruta) == {"rojo": 63}

    _reiniciar_el_servicio()
    assert V.fases_consensuadas(imagenes, "sf/F14/A", ruta) == {"rojo": 63}, (
        "el techo tiene que estar puesto desde la primera rafaga despues del reinicio"
    )


def test_la_corroboracion_se_acumula_entre_reinicios(monkeypatch, tmp_path):
    """La rafaga 1 y la 2 pueden caer en corridas distintas del servicio.

    Es lo normal, no la excepcion: `san_francisco` tiene una veintena de camaras
    con una a cuatro rafagas cada una. Si la candidata no se guarda, ninguna llega
    nunca a la segunda.
    """
    import numpy as np

    import triage.veredicto as V

    ruta = tmp_path / "fases_camaras.json"
    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 63})
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}

    _reiniciar_el_servicio()
    assert V.fases_consensuadas(imagenes, "sf/F14/A", ruta) == {}
    _reiniciar_el_servicio()   # el servicio se cayo entre una rafaga y la otra
    assert V.fases_consensuadas(imagenes, "sf/F14/A", ruta) == {"rojo": 63}, (
        "la candidata de la corrida anterior tiene que seguir ahi"
    )


def test_dos_rafagas_que_discrepan_no_fijan_nada_tampoco_en_disco(monkeypatch, tmp_path):
    """Persistir no puede aflojar la regla: corroborar sigue siendo coincidir."""
    import numpy as np

    import triage.veredicto as V

    ruta = tmp_path / "fases_camaras.json"
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}
    _reiniciar_el_servicio()

    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 71})
    assert V.fases_consensuadas(imagenes, "sf/F06/B", ruta) == {}
    _reiniciar_el_servicio()
    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 75})
    assert V.fases_consensuadas(imagenes, "sf/F06/B", ruta) == {}, "discrepan"
    _reiniciar_el_servicio()
    assert V.fases_consensuadas(imagenes, "sf/F06/B", ruta) == {"rojo": 75}, "ahora si"


def test_un_archivo_ilegible_no_tumba_el_analisis(monkeypatch, tmp_path):
    """Perder la persistencia degrada el techo; tumbar un caso es mucho peor."""
    import numpy as np

    import triage.veredicto as V

    ruta = tmp_path / "fases_camaras.json"
    ruta.write_text("{ esto no es json", encoding="utf-8")
    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 63})
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}
    _reiniciar_el_servicio()

    assert V.fases_consensuadas(imagenes, "sf/F14/A", ruta) == {}
    assert V.fases_consensuadas(imagenes, "sf/F14/A", ruta) == {"rojo": 63}


def test_sin_ruta_no_se_escribe_nada(monkeypatch, tmp_path):
    """El comportamiento viejo sigue disponible: sin archivo, todo en memoria."""
    import numpy as np

    import triage.veredicto as V

    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 63})
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}
    _reiniciar_el_servicio()

    V.fases_consensuadas(imagenes, "sf/F99/A")
    V.fases_consensuadas(imagenes, "sf/F99/A")
    assert list(tmp_path.iterdir()) == []


def test_la_ruta_sale_de_donde_vive_la_config_de_camaras():
    """Mismo criterio que el vocabulario de emergencia: al lado de camaras.json."""
    from pathlib import Path
    from types import SimpleNamespace

    import triage.veredicto as V

    repo = SimpleNamespace(ruta=Path("datos/camaras.json"))
    assert V.ruta_de_fases(repo) == Path("datos/fases_camaras.json")
    assert V.ruta_de_fases(None) is None, "sin repo no se persiste"


def test_despues_del_reinicio_no_vuelve_a_votar(monkeypatch, tmp_path):
    """Leer el disco ANTES de votar, no despues.

    Sin la lectura temprana el resultado sale igual -el valor esta en disco y se
    carga mas abajo- pero se paga una votacion entera al pedo en cada rafaga: seis
    pasadas del detector de texto, 1.8 s de los 9.1 que cuesta leer una rafaga.
    Que el valor final coincida es justo lo que hace que este bug pase inadvertido.
    """
    import numpy as np

    import triage.veredicto as V

    ruta = tmp_path / "fases_camaras.json"
    veces = []
    monkeypatch.setattr(V, "leer_fases",
                        lambda imagen: (veces.append(1), {"rojo": 63})[1])
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}
    _reiniciar_el_servicio()

    V.fases_consensuadas(imagenes, "sf/F14/A", ruta)
    V.fases_consensuadas(imagenes, "sf/F14/A", ruta)
    votos_hasta_confirmar = len(veces)

    _reiniciar_el_servicio()
    assert V.fases_consensuadas(imagenes, "sf/F14/A", ruta) == {"rojo": 63}
    assert len(veces) == votos_hasta_confirmar, (
        "volvio a votar sobre una camara que ya estaba confirmada en disco"
    )


def test_el_analisis_le_pasa_la_ruta_de_verdad(monkeypatch, tmp_path):
    """EL ESLABON QUE NO ESTABA CUBIERTO.

    Todo lo de arriba le pasa la ruta a mano. Se podia sacar el argumento de la
    unica llamada real -en `_analizar`- y la suite entera seguia verde: las fases
    se persistian en los tests y en produccion no, que es donde importa.
    """
    from pathlib import Path
    from types import SimpleNamespace

    import triage.veredicto as V

    recibido = {}

    def espia(imagenes, camara=None, ruta=None):
        recibido["camara"], recibido["ruta"] = camara, ruta
        return {}

    monkeypatch.setattr(V, "fases_consensuadas", espia)
    monkeypatch.setattr(V, "leer_rafaga", lambda imagenes, clave: [])
    monkeypatch.setattr(V, "ordenar_temporalmente", lambda lecturas: [])
    repo = SimpleNamespace(ruta=tmp_path / "camaras.json")

    try:
        V._analizar({}, [], None, repo, "", clave="FOTOS/sf/3/F14/A")
    except Exception:
        pass   # lo que pase despues no importa: lo que se mide es la llamada

    assert recibido["camara"] == "FOTOS/sf/3/F14/A"
    assert recibido["ruta"] == Path(tmp_path / "fases_camaras.json"), (
        "el analisis real no esta persistiendo las fases"
    )


def test_el_veredicto_lleva_cuantos_venian_de_mano_contraria(tmp_path):
    """El contador viaja en el veredicto, y arranca en cero.

    Es la alarma de cámara mal calibrada: si la polilínea de salida quedara
    marcada del lado equivocado, el filtro de sentido rechazaría a TODOS los que
    circulan bien y las infracciones desaparecerían en el balde de descarte. Sin
    el número anotado por ráfaga, eso no se ve desde ningún lado.
    """
    v = analizar_rafaga(
        urls=[],
        repo_camaras=RepositorioCamaras(tmp_path / "c.json"),
        api_key="x",
    )
    assert v.mano_contraria == 0


# --- anular la rafaga que no tiene dominio -----------------------------------


def test_la_decision_de_anular_existe_y_es_distinta_de_revision():
    from triage.dominio import Decision

    assert Decision.ANULAR.value == "ANULAR"
    assert Decision.ANULAR is not Decision.REVISION


def test_solo_las_causas_de_imagen_anulan():
    """La tabla completa, en un solo lugar, sobre la funcion que decide.

    Anular cierra un expediente sin vuelta. Que la tabla este escrita a mano en el
    test es el punto: si alguien cambia el conjunto, esto lo dice.
    """
    from triage.lector_dominio import Causa
    from triage.veredicto import decision_por_causa
    from triage.dominio import Decision

    anulan = {Causa.SIN_CHAPA, Causa.SIN_LECTURA}
    for causa in Causa:
        if causa is Causa.OK:
            continue
        esperada = Decision.ANULAR if causa in anulan else Decision.REVISION
        assert decision_por_causa(causa) is esperada, causa


def test_un_429_nunca_cierra_un_caso():
    """El modo de falla mas caro de esta funcionalidad, con nombre y apellido."""
    from triage.lector_dominio import Causa
    from triage.veredicto import decision_por_causa
    from triage.dominio import Decision

    assert decision_por_causa(Causa.SIN_CUOTA) is Decision.REVISION


# --- el techo de fin de rojo -----------------------------------------------
#
# Sin techo, `foto2` y el fin del video pueden caer despues de que el rojo
# termino: el acta documenta el despeje con el semaforo ya en verde. Visto el
# 23/08 en `rawson/3/W22/A` (rojo 73 s, foto2 en TIR 75 y video hasta TIR 76) y en
# `rawson/3/W21/B` (rojo 45 s, foto2 en TIR 47).


def test_un_rojo_confirmado_absurdo_no_es_un_techo():
    """`456` no es una fase roja: es `45` con un caracter de mas.

    Ya habia piso —una fase de 4 s no existe— pero no habia techo, asi que un
    valor disparatado pasaba el filtro y se convertia en un limite que ningun
    frame alcanza. El guardian quedaba puesto y era inerte, que es peor que no
    tenerlo: no se ve que falta.

    Medido sobre las 120 camaras calibradas: 6 tenian un rojo confirmado fuera de
    rango (456, 631, 686, 738 y dos de 4).
    """
    from triage.veredicto import techo_de_rojo

    assert techo_de_rojo({"rojo": 456}) is None
    assert techo_de_rojo({"rojo": 738}) is None
    assert techo_de_rojo({"rojo": 4}) is None
    assert techo_de_rojo({"rojo": 73}) == 73


def test_sin_confirmado_usable_el_techo_cae_a_lo_que_leyo_la_rafaga():
    """La ráfaga sabe cuanto dura su rojo aunque nadie lo haya corroborado.

    Confirmar exige que DOS rafagas lean lo mismo, y mientras tanto el techo
    quedaba apagado: 61 de 120 camaras estaban asi. Pero la ráfaga que se esta
    analizando leyo `73` en la mayoria de sus frames, y para ELEGIR LOS FRAMES DEL
    ACTA eso alcanza: si el valor saliera bajo, el peor caso es que el caso vaya a
    revision, no que se emita un acta en verde.

    Para RECHAZAR el caso entero se sigue exigiendo la confirmacion de dos
    rafagas: ahi un valor bajo mata infracciones validas en silencio, que es la
    falla medida en `pocito` -quedo fijado 71 contra un rojo real de 75 y se
    rechazaron 19 rafagas-.
    """
    from triage.veredicto import techo_de_rojo

    assert techo_de_rojo({}, {"rojo": 73}) == 73
    assert techo_de_rojo({"rojo": 456}, {"rojo": 45}) == 45, (
        "un confirmado absurdo tampoco tapa a la lectura de la rafaga"
    )
    assert techo_de_rojo({}, {"rojo": 3}) is None, "la candidata tambien se valida"
    assert techo_de_rojo({"rojo": 88}, {"rojo": 45}) == 88, "manda el confirmado"


def test_una_camara_con_el_rojo_confirmado_absurdo_vuelve_a_votar(monkeypatch):
    """Un valor imposible no puede congelar la camara para siempre.

    `fases_consensuadas` corta y devuelve lo confirmado sin releer la rafaga, que
    es lo correcto cuando el valor sirve: son seis pasadas del detector de texto.
    Pero con un valor absurdo eso deja a la camara sin salida — el techo no se
    puede usar Y la candidata nunca se refresca, asi que tampoco hay a que caer.

    Medido el 23/08: `rawson/3/W21/B` tenia `rojo: 456` confirmado mientras sus
    frames leian `45`. Con esto la camara vuelve a votar y se corrige sola.
    """
    import numpy as np

    import triage.veredicto as V

    monkeypatch.setattr(V, "leer_fases", lambda _img: {"rojo": 45})
    V.olvidar_fases("esquina-rota")
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}

    # Se planta a mano el valor absurdo, como quedo en el archivo real.
    V._fases_por_camara["esquina-rota"] = {"rojo": 456}

    V.fases_consensuadas(imagenes, "esquina-rota")
    assert V.fases_de_la_rafaga("esquina-rota") == {"rojo": 45}, (
        "tiene que volver a leer la rafaga en vez de devolver el absurdo"
    )
    V.fases_consensuadas(imagenes, "esquina-rota")
    assert V.techo_de_rojo(
        V._fases_por_camara.get("esquina-rota", {}),
        V.fases_de_la_rafaga("esquina-rota"),
    ) == 45, "dos rafagas de acuerdo corrigen el valor"
    V.olvidar_fases("esquina-rota")


# --- vehiculos oficiales: se anulan, no se revisan --------------------------


def test_un_vehiculo_oficial_cierra_el_caso_con_su_propio_motivo():
    """Por decision del dueno del sistema: un oficial detectado se anula.

    Antes iba a REVISION. El razonamiento de entonces era que si el OCR leia
    `AMBULANCIA` donde no la habia, un cierre automatico tiraba una infraccion
    valida sin que nadie se enterara. Se acepto el intercambio a cambio de no
    revisar a mano 55 casos: el portal tiene el motivo `236 Vehiculos Oficiales`
    y es el que corresponde.

    EL COSTO ESTA MEDIDO Y ES DELIBERADO. `BUENOS AIRES` disparo en 16 de esos 55
    casos y el vocabulario documenta que tambien marca colectivos; `GUARDIA` entra
    por camino difuso y puede pescar un `COMUNA`. Esos casos ahora se cierran
    solos. Si aparecen colectivos anulados, la perilla es sacar el termino del
    vocabulario, que es un archivo de datos.
    """
    from triage.emergencia import Emergencia
    from triage.veredicto import MOTIVO_VEHICULO_OFICIAL, veredicto_por_emergencia
    from triage.dominio import Decision

    v = veredicto_por_emergencia(Emergencia(terminos={"POLICIA"}, frames=[3, 4]))
    assert v.decision is Decision.ANULAR
    assert v.motivo_anulacion == MOTIVO_VEHICULO_OFICIAL
    assert "POLICIA" in v.motivo, "el motivo tiene que decir que se leyo"


def test_un_parecido_solo_revisa_aunque_se_repita_en_muchos_frames():
    """Una palabra cortada nunca cierra un expediente: la decide una persona."""
    from triage.emergencia import Emergencia
    from triage.veredicto import veredicto_por_emergencia

    v = veredicto_por_emergencia(Emergencia(
        terminos=set(), frames=[], parecidos={"AMBULANCIA"}, frames_parecidos=[3, 4, 5, 6],
    ))
    assert v.decision is Decision.REVISION
    assert v.motivo_anulacion is None
    assert "parecido" in v.motivo


def test_una_coincidencia_en_dos_frames_sigue_anulando_con_parecidos_al_lado():
    from triage.emergencia import Emergencia
    from triage.veredicto import MOTIVO_VEHICULO_OFICIAL, veredicto_por_emergencia

    v = veredicto_por_emergencia(Emergencia(
        terminos={"POLICIA"}, frames=[3, 4], parecidos={"GENDARMERIA"}, frames_parecidos=[5],
    ))
    assert v.decision is Decision.ANULAR
    assert v.motivo_anulacion == MOTIVO_VEHICULO_OFICIAL
    assert "POLICIA" in v.motivo and "GENDARMERIA" in v.motivo


def test_dos_anulaciones_por_motivos_distintos_no_cierran_el_caso():
    """El expediente se cierra con UN motivo, y tiene que ser cierto para todos.

    La rafaga compuesta copia los campos de la primera acta, asi que una mezcla
    —uno sin dominio legible y otro oficial— cerraba el caso con el motivo del
    primero y dejaba escrita una razon falsa para el otro. Anular mal es peor que
    no anular: va a revision y decide una persona.
    """
    from triage.veredicto import MOTIVO_SIN_DOMINIO, MOTIVO_VEHICULO_OFICIAL, anulacion_comun

    assert anulacion_comun([MOTIVO_SIN_DOMINIO, MOTIVO_SIN_DOMINIO]) == MOTIVO_SIN_DOMINIO
    assert anulacion_comun([MOTIVO_VEHICULO_OFICIAL]) == MOTIVO_VEHICULO_OFICIAL
    assert anulacion_comun([MOTIVO_SIN_DOMINIO, MOTIVO_VEHICULO_OFICIAL]) is None
    assert anulacion_comun([]) is None
    assert anulacion_comun([None, MOTIVO_SIN_DOMINIO]) is None


def test_las_fases_se_votan_sobre_frames_repartidos_no_sobre_los_primeros(monkeypatch):
    """Seis frames del mismo arranque son una sola condicion de luz y fondo.

    `fases_consensuadas` votaba sobre `sorted(imagenes)[:6]`. En una rafaga de 97
    frames eso es una muestra del 6% tomada toda del principio: si ahi el numero
    sale mal un par de veces, la fase se abstiene y el techo de fin de rojo queda
    apagado PARA SIEMPRE en esa camara.

    Medido el 26/08 sobre `datos/fases_camaras.json`: 7 de 127 camaras no tenian
    rojo ni como candidata, entre ellas `rawson/3/W11/B`, cuya rafaga produjo un
    acta con `foto2` en TIR 88.0 contra un rojo de 82 s —seis segundos en verde—.
    En esa misma rafaga, los cuatro frames archivados (17, 18, 95 y 97, repartidos)
    leen `82, 882, 82, 82`: tres de cuatro, que si pasa el umbral del 60%.

    Repartir no cuesta nada: son las mismas seis pasadas del detector de texto.
    """
    import numpy as np

    import triage.veredicto as V

    # Los primeros seis frames se leen mal; el resto de la rafaga se lee bien.
    def falsas(imagen):
        return {"rojo": int(imagen[0][0])}

    monkeypatch.setattr(V, "leer_fases", falsas)
    V.olvidar_fases("esquina-larga")
    imagenes = {
        i: np.full((4, 4), 800 if i < 6 else 82, np.uint16) for i in range(40)
    }

    V.fases_consensuadas(imagenes, "esquina-larga")
    assert V.fases_de_la_rafaga("esquina-larga").get("rojo") == 82, (
        "con la muestra repartida gana el valor que lee la mayoria de la rafaga"
    )
    V.olvidar_fases("esquina-larga")


def test_una_sola_lectura_no_multa_pero_tampoco_anula():
    """DOS NIVELES, porque los dos errores no cuestan lo mismo.

    Con `FRAMES_MINIMOS = 2` una ambulancia leida en un solo frame salia MULTADA.
    Paso dos veces con la misma: la UCEMED de patente AE363EG, el 26/08 en
    `san_francisco/F21` y el 30/08 en `F24`. En la segunda el OCR leyo
    `EMERGENCIAS` perfecto en el frame 22 y el minimo de dos frames lo descarto.

    No se multa a un vehiculo oficial nunca, ni con una sola lectura. Pero CERRAR
    el expediente es irreversible y sigue pidiendo dos frames: una lectura suelta
    manda el caso a una persona, no lo archiva.
    """
    from triage.emergencia import Emergencia
    from triage.veredicto import MOTIVO_VEHICULO_OFICIAL, veredicto_por_emergencia
    from triage.dominio import Decision

    una = veredicto_por_emergencia(Emergencia(terminos={"EMERGENCIA"}, frames=[22]))
    assert una.decision is Decision.REVISION, "una lectura no multa"
    assert una.motivo_anulacion is None, "pero tampoco cierra el expediente"

    dos = veredicto_por_emergencia(Emergencia(terminos={"POLICIA"}, frames=[3, 4]))
    assert dos.decision is Decision.ANULAR
    assert dos.motivo_anulacion == MOTIVO_VEHICULO_OFICIAL


# --- dos actas mal emitidas el 17/09 ------------------------------------------


def test_la_chapa_de_un_vehiculo_que_sigue_en_su_lugar_no_es_la_del_que_cruzo():
    """`florencio_varela/182/B`: chapa leida en el 22 sobre una camioneta parada;
    el cruce en el 57 fue de otro. En el frame del despeje la camioneta sigue ahi."""
    from triage.asociacion import Deteccion, Traza
    from triage.veredicto import vehiculo_de_la_chapa_sigue_ahi

    parada = (1500, 1000, 1750, 1140)
    traza = Traza(track_id=1, detecciones=[
        Deteccion(frame=22, track_id=1, x1=1500, y1=1000, x2=1750, y2=1140, confianza=0.9),
        Deteccion(frame=57, track_id=1, x1=900, y1=400, x2=1000, y2=470, confianza=0.9),
    ])
    cajas = {61: [(1502, 1001, 1748, 1139, 0.9), (700, 300, 800, 360, 0.8)]}
    assert vehiculo_de_la_chapa_sigue_ahi(traza, 22, cajas, c_fin=61)


def test_un_vehiculo_que_cruzo_y_despejo_ya_no_esta_donde_se_le_leyo_la_chapa():
    from triage.asociacion import Deteccion, Traza
    from triage.veredicto import vehiculo_de_la_chapa_sigue_ahi

    traza = Traza(track_id=1, detecciones=[
        Deteccion(frame=10, track_id=1, x1=1500, y1=1000, x2=1750, y2=1140, confianza=0.9),
    ])
    cajas = {14: [(1400, 700, 1600, 820, 0.9)]}          # mas adelante, mas chico
    assert not vehiculo_de_la_chapa_sigue_ahi(traza, 10, cajas, c_fin=14)
    assert not vehiculo_de_la_chapa_sigue_ahi(traza, 10, {}, c_fin=14), "sin cajas no se afirma nada"
    assert not vehiculo_de_la_chapa_sigue_ahi(None, 10, cajas, c_fin=14)


def test_el_techo_de_respaldo_sale_del_otro_carril_de_la_esquina(monkeypatch):
    """`177/B` no lee nunca su bloque de fases; `177/A` tiene rojo 28 confirmado."""
    import triage.veredicto as V

    monkeypatch.setattr(V, "_fases_por_camara", {"FOTOS/fv/3/177/A": {"rojo": 28}})
    assert V.otro_lado("FOTOS/fv/3/177/B") == "FOTOS/fv/3/177/A"
    assert V.techo_del_otro_lado("FOTOS/fv/3/177/B") == 28
    assert V.techo_del_otro_lado("FOTOS/fv/3/177/A") is None, "el B no tiene nada"
    assert V.techo_del_otro_lado(None) is None
    monkeypatch.setattr(V, "_fases_por_camara", {"FOTOS/fv/3/177/A": {"rojo": 736}})
    assert V.techo_del_otro_lado("FOTOS/fv/3/177/B") is None, "un rojo absurdo no es techo"


# --- el padron de dominios oficiales ------------------------------------------


def _acta_con_dominio(monkeypatch, tmp_path, patente, traza=None):
    """Corre `_acta_de` de verdad con una infraccion limpia y esa patente leida."""
    import triage.veredicto as V
    from types import SimpleNamespace
    from triage.dominio import CalidadFoto1, Cruce, Decision, Evidencia
    from triage.evidencia import ResultadoEvidencia
    from triage.lector_dominio import Dominio

    monkeypatch.setattr(V, "seleccionar_evidencia", lambda **kw: ResultadoEvidencia(
        Decision.INFRACCION, "cruzo con el rojo iniciado",
        Evidencia(foto1=4, foto2=8, video_desde=3, video_hasta=9,
                  calidad_foto1=CalidadFoto1.COMPLETO)))
    monkeypatch.setattr(V, "leer_dominio", lambda *a, **kw: Dominio(
        texto=patente, score=0.99, confiable=True, frame=4))
    monkeypatch.setattr(V, "_recuadro_de_chapa", lambda *a, **kw: {"frame": 4, "caja": [1, 2, 3, 4]})
    monkeypatch.setattr(V, "detector_del_entorno", lambda: object())
    monkeypatch.setattr(V, "detectar_emergencia", lambda *a, **kw: None)
    monkeypatch.setattr(V, "cargar_vocabulario", lambda ruta: ())

    class _Url:
        camara = "rawson/3/W13/B"

    elegido = SimpleNamespace(
        traza=traza, cruce=Cruce(c_inicio=5, c_fin=6, c_previo=4, c_mitad=4),
        visibilidad=None, salida_confirmada=True, pasada={}, sin_salida=None,
    )
    return V._acta_de(
        elegido, frames=[], tir_por_indice={5: 55.0}, fases={},
        config=_config_minima(), imagenes={}, frames_url=[_Url()],
        repo_camaras=SimpleNamespace(ruta=tmp_path / "camaras.json"),
        api_key="x", tamano=(1440, 2560),
    )


def test_un_dominio_del_padron_de_oficiales_no_se_multa(monkeypatch, tmp_path):
    """La camioneta del 21/09: rotulacion ilegible, patente leida con 0.999."""
    from triage.dominio import Decision
    from triage.oficiales import PadronOficiales
    from triage.veredicto import MOTIVO_VEHICULO_OFICIAL

    PadronOficiales(tmp_path / "dominios_oficiales.json").agregar(
        "AG132MI", nota="Ministerio de Ambiente, queja del 21/09")
    veredicto = _acta_con_dominio(monkeypatch, tmp_path, "AG132MI")
    assert veredicto.decision is Decision.ANULAR
    assert veredicto.motivo_anulacion == MOTIVO_VEHICULO_OFICIAL
    assert "AG132MI" in veredicto.motivo and "padrón" in veredicto.motivo
    assert "Ministerio de Ambiente" in veredicto.motivo


def test_un_dominio_que_no_esta_en_el_padron_se_multa_como_siempre(monkeypatch, tmp_path):
    from triage.dominio import Decision
    from triage.oficiales import PadronOficiales

    PadronOficiales(tmp_path / "dominios_oficiales.json").agregar("AG132MI", nota="x")
    veredicto = _acta_con_dominio(monkeypatch, tmp_path, "AF123CH")
    assert veredicto.decision is Decision.INFRACCION
    assert veredicto.patente == "AF123CH"


# --- el TIR de los frames del acta, verificado por un segundo lector ------------
#
# El 21/09 salio un acta con foto1 en AMARILLO, TIR 0.0 a la vista, porque el motor
# creia que ese frame tenia TIR 10.0: el reloj de toda la rafaga quedo corrido
# 10 s. Ese mismo dia otras dos actas tenian el reloj corrido (11.2 por 1.2, 3.6
# por 13.6). Ninguna guarda lo veia, porque todas comparan lecturas del MISMO
# lector entre si y un error sistematico las cumple todas. Lo que lo ve es un
# testigo: otro lector, por otro camino, sobre los frames que van al acta.


def _verificar(asignados, testigo1, testigo2=None):
    """Corre la verificacion con lectores de mentira: {indice: valor leido}."""
    from triage.veredicto import _tir_del_acta_desmentido

    imagenes = {i: f"img{i}" for i in asignados}
    campos = dict(zip(("fotoVideoDesde", "foto1", "cruce", "foto2", "fotoVideoHasta"),
                      sorted(asignados)))
    return _tir_del_acta_desmentido(
        imagenes, asignados, campos,
        leer_por_etiqueta=lambda img: testigo1.get(int(img[3:])),
        leer_por_ventana=lambda img: (testigo2 or {}).get(int(img[3:])),
    )


def test_el_acta_con_foto1_en_amarillo_no_sale():
    """El caso real: el motor asigno 10.0 al frame 0 y la foto dice 0.0."""
    motivo = _verificar({0: 10.0, 1: 10.2, 2: 10.4, 7: 11.4, 12: 12.4},
                        testigo1={}, testigo2={1: 0.2, 7: 1.4})
    assert motivo is not None
    assert "10.2" in motivo and "0.2" in motivo and "frame 1" in motivo


def test_cuando_el_testigo_coincide_el_acta_sale():
    assert _verificar({5: 1.0, 6: 1.2, 7: 1.4, 9: 1.8, 14: 2.8},
                      testigo1={6: 1.2, 9: 1.8}) is None


def test_si_un_testigo_discrepa_y_el_otro_le_da_la_razon_al_motor_el_acta_sale():
    """Dos contra uno: el lector por etiqueta tambien se equivoca alguna vez."""
    assert _verificar({5: 64.3, 6: 64.5, 7: 64.7, 9: 65.1, 14: 66.1},
                      testigo1={6: 4.5}, testigo2={6: 64.5}) is None


def test_si_los_dos_testigos_desmienten_al_motor_no_sale():
    motivo = _verificar({5: 3.2, 6: 3.4, 7: 3.6, 9: 4.0, 14: 5.0},
                        testigo1={7: 13.6}, testigo2={7: 13.6})
    assert motivo is not None and "13.6" in motivo and "3.6" in motivo


def test_sin_ningun_frame_legible_para_los_testigos_el_acta_sale_igual():
    """No poder verificar no es un desmentido.

    Medido sobre 75 rafagas locales: en 7 -las de `191/A`, `186/B` y `FV1/A`-
    ningun testigo lee ningun frame. Frenarlas costaba el 9% de las multas buenas
    sin haber encontrado nada malo en ninguna.
    """
    assert _verificar({5: 1.0, 6: 1.2, 7: 1.4, 9: 1.8, 14: 2.8}, testigo1={}) is None


def test_un_reloj_corrido_es_de_TODA_la_rafaga_y_un_frame_confirmado_lo_descarta():
    """Las dos falsas alarmas medidas: el testigo leyo `11.0` por `1.0` en `177/A`
    -el borde de un edificio entre `TIR:` y el numero- y `12.0` por `17.0` en
    `FV6/B`. Un reloj corrido corre TODOS los frames igual, asi que si otro frame
    del acta coincide con su testigo, el reloj esta bien y el que erro es el
    testigo."""
    assert _verificar({13: 0.6, 14: 0.8, 15: 1.0, 20: 2.0, 25: 3.0},
                      testigo1={14: 0.8, 15: 11.0, 20: 2.0}) is None


def test_una_decima_de_diferencia_no_es_un_reloj_corrido():
    """En `BA1/A` el overlay dice 15.9 y el despeje por timestamp da 16.0."""
    assert _verificar({20: 14.0, 21: 15.0, 23: 16.0, 25: 17.0, 27: 30.0},
                      testigo1={23: 15.9, 27: 29.9}) is None


def test_un_cero_a_la_vista_en_foto1_frena_el_acta_aunque_otro_frame_coincida():
    """El error que ve el cliente: la primera foto en amarillo."""
    motivo = _verificar({5: 1.0, 6: 1.2, 7: 1.4, 9: 1.8, 14: 2.8},
                        testigo1={6: 0.0, 9: 1.8})
    assert motivo is not None and "0.0" in motivo and "foto1" in motivo


def test_sin_imagenes_no_hay_nada_que_verificar():
    from triage.veredicto import _tir_del_acta_desmentido

    assert _tir_del_acta_desmentido({}, {5: 1.0}, {"foto1": 5}) is None


# --- un 0.0 a la vista no convive con un reloj que dice que ya era rojo --------


def test_un_frame_que_muestra_cero_desmiente_un_reloj_corrido():
    """El frame 0 se leyo 0.0 de verdad y, segun el reloj, el rojo llevaba 10 s."""
    from triage.overlay.serie import LecturaFrame
    from triage.veredicto import _cero_desmentido

    lecturas = [
        LecturaFrame(0, 0.0, 35248.0, recuperado=False),     # amarillo, leido
        LecturaFrame(1, 10.2, 35248.2, recuperado=True),     # reloj corrido +10
        LecturaFrame(2, 10.4, 35248.4, recuperado=False),
        LecturaFrame(7, 11.4, 35249.4, recuperado=False),
    ]
    motivo = _cero_desmentido(lecturas)
    assert motivo is not None and "frame 0" in motivo


def test_los_ceros_del_amarillo_de_verdad_no_desmienten_nada():
    from triage.overlay.serie import LecturaFrame
    from triage.veredicto import _cero_desmentido

    lecturas = [
        LecturaFrame(0, 0.0, 35247.6, recuperado=False),
        LecturaFrame(1, 0.0, 35247.8, recuperado=False),
        LecturaFrame(2, 0.0, 35248.0, recuperado=False),     # justo en el arranque
        LecturaFrame(3, 0.2, 35248.2, recuperado=False),
        LecturaFrame(4, 0.4, 35248.4, recuperado=False),
    ]
    assert _cero_desmentido(lecturas) is None
    assert _cero_desmentido([]) is None


# --- lo que necesita la mesa de revision -------------------------------------


def test_acta_de_lleva_la_caja_del_vehiculo_en_cada_frame(monkeypatch, tmp_path):
    """La mesa de revision recuadra al infractor en cada foto con esto.

    Sin el recuadro no se sabe de quien es el acta cuando la foto2 muestra en
    primer plano a otro vehiculo: paso el 24/09 en `florencio_varela/186/B`, con
    una moto adelante y el auto multado al fondo.
    """
    from triage.asociacion import Deteccion, Traza

    traza = Traza(track_id=7, detecciones=[
        Deteccion(frame=5, track_id=7, x1=100.4, y1=200.6, x2=300.0, y2=400.0, confianza=0.9),
        Deteccion(frame=4, track_id=7, x1=90.0, y1=250.0, x2=290.0, y2=460.0, confianza=0.9),
    ])
    veredicto = _acta_con_dominio(monkeypatch, tmp_path, "AB123CD", traza=traza)
    assert veredicto.vehiculo == [
        {"frame": 4, "caja": [90, 250, 290, 460]},
        {"frame": 5, "caja": [100, 201, 300, 400]},
    ]


def test_sin_traza_el_vehiculo_viaja_vacio(monkeypatch, tmp_path):
    veredicto = _acta_con_dominio(monkeypatch, tmp_path, "AB123CD")
    assert veredicto.vehiculo == []


def test_analizar_deja_el_tir_de_cada_frame(monkeypatch):
    """La tira de la mesa pinta cada frame en rojo o en amarillo con esto."""
    import numpy as np
    import triage.veredicto as V
    from pathlib import Path
    from types import SimpleNamespace

    lecturas = [
        _lectura(3, 0.0, None),
        _lectura(4, 0.46, None),
        _lectura(5, 1.0, None, recuperado=True),
    ]
    monkeypatch.setattr(V, "leer_rafaga", lambda imagenes, clave: lecturas)
    monkeypatch.setattr(V, "ordenar_temporalmente", lambda l: l)
    monkeypatch.setattr(V, "fases_consensuadas", lambda *a, **kw: {})
    monkeypatch.setattr(V, "detectar_cajas", lambda imagenes: {})
    monkeypatch.setattr(V, "asociar", lambda cajas, instantes=None: [])
    monkeypatch.setattr(V, "analizar_cruces", lambda **kw: [])
    monkeypatch.setattr(V, "contar_mano_contraria", lambda *a, **kw: 0)
    monkeypatch.setattr(V, "_acta_de", lambda elegido, **comunes: V.Veredicto(
        decision=V.Decision.NO_INFRACCION, motivo="nadie cruzo"))

    v = V._analizar(
        {3: np.zeros((10, 10, 3), np.uint8)}, [],
        SimpleNamespace(linea=None, tramos_salida=None),
        SimpleNamespace(ruta=Path("datos/camaras.json")), "x", clave="FOTOS/sf/3/F14/A",
    )
    assert v.tir_por_frame == [
        {"frame": 3, "tir": 0.0},
        {"frame": 4, "tir": 0.5},
        {"frame": 5, "tir": 1.0},
    ]
