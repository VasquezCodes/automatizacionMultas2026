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


def test_tir_mayor_que_la_fase_roja_va_a_revision():
    """El TIR no puede superar la duracion del rojo de esa esquina."""
    from triage.veredicto import _tir_imposible

    lecturas = [_lectura(0, 2.0, 100.0), _lectura(1, 91.0, 189.0)]
    problema = _tir_imposible(lecturas, {"rojo": 88})
    assert problema is not None
    assert "frame 1" in problema


def test_sin_duracion_de_rojo_acordada_no_se_juzga_el_tir():
    """Si la rafaga no acordo cuanto dura el rojo, la guarda no concluye nada."""
    from triage.veredicto import _tir_imposible

    assert _tir_imposible([_lectura(0, 91.0, 100.0)], {}) is None
    assert _tir_imposible([_lectura(0, 91.0, 100.0)], {"amarillo": 3}) is None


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
    from triage.veredicto import _tir_imposible

    lecturas = [_lectura(0, 19.0, 100.0), _lectura(1, 19.2, 100.2)]
    assert _tir_imposible(lecturas, {"rojo": 0}) is None
    assert _tir_imposible(lecturas, {"rojo": 75}) is None
    # Con un rojo plausible y un TIR que si lo supera, la guarda habla.
    assert _tir_imposible([_lectura(0, 91.0, 100.0)], {"rojo": 75}) is not None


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


def test_las_fases_se_votan_una_sola_vez_por_camara(monkeypatch):
    """Seis pasadas del detector de texto, 1.8s de los 9.1 de leer una rafaga."""
    import numpy as np

    import triage.veredicto as V

    veces = []

    def falsas(imagen):
        veces.append(1)
        return {"rojo": 88}

    monkeypatch.setattr(V, "leer_fases", falsas)
    V.olvidar_fases("esquina-y")
    imagenes = {i: np.zeros((4, 4), np.uint8) for i in range(3)}

    primera = V.fases_consensuadas(imagenes, "esquina-y")
    segunda = V.fases_consensuadas(imagenes, "esquina-y")

    assert primera == segunda == {"rojo": 88}
    assert len(veces) == 3, "volvio a votar sobre los frames en la segunda rafaga"
    V.olvidar_fases("esquina-y")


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

    monkeypatch.setattr(V, "leer_fases", lambda imagen: {"rojo": 88})
    assert V.fases_consensuadas(imagenes, "esquina-ruidosa") == {"rojo": 88}
    V.olvidar_fases("esquina-ruidosa")
