"""El limitador de llamadas a PlateRecognizer.

El plan nuevo permite 8 por segundo. Antes el control era el reintento del 429:
medido el 20/08, 24 de 60 llamadas volvieron 429 y el caso salia sin patente por
cuota, no por la imagen. Un reintento sabe que ya te pasaste; un limitador evita
pasarse.

Todo se testea con reloj y `sleep` inyectados: una suite que espera de verdad
tarda lo que el limitador limita, y ademas mide el reloj de la maquina en vez de
la logica.
"""

import threading

import pytest

from triage.cuota import Limitador


class RelojFalso:
    """Un reloj que no avanza solo, y un `sleep` que anota en vez de dormir."""

    def __init__(self):
        self.ahora = 0.0
        self.durmio = []

    def leer(self):
        return self.ahora

    def dormir(self, segundos):
        self.durmio.append(segundos)


def test_la_primera_llamada_no_espera():
    r = RelojFalso()
    Limitador(8, reloj=r.leer, dormir=r.dormir).esperar()
    assert r.durmio == [], "no hay nada por lo que esperar todavia"


def test_las_llamadas_siguientes_se_reparten_el_segundo():
    """A 8 por segundo, cada turno arranca 0.125 s despues del anterior."""
    r = RelojFalso()
    limitador = Limitador(8, reloj=r.leer, dormir=r.dormir)
    for _ in range(4):
        limitador.esperar()
    assert r.durmio == pytest.approx([0.125, 0.250, 0.375])


def test_el_tiempo_ya_transcurrido_se_descuenta():
    """Si el llamador tardo mas que el intervalo, no espera de nuevo.

    Es el caso normal: entre dos llamadas hay una request HTTP de por medio.
    Cobrar el intervalo entero ahi convertiria el limite en un piso.
    """
    r = RelojFalso()
    limitador = Limitador(8, reloj=r.leer, dormir=r.dormir)
    limitador.esperar()
    r.ahora = 5.0
    limitador.esperar()
    assert r.durmio == [], "ya paso mucho mas que el intervalo"


def test_dos_hilos_nunca_reciben_el_mismo_turno():
    """La propiedad que hace falta: el limitador se usa desde un pool de hilos.

    Sin candado, dos hilos leen el mismo `proximo` y salen juntos, y el limite
    se pasa justo cuando mas llamadas hay en vuelo.
    """
    r = RelojFalso()
    candado = threading.Lock()
    anotados = []

    def dormir(segundos):
        with candado:
            anotados.append(segundos)

    limitador = Limitador(8, reloj=r.leer, dormir=dormir)
    hilos = [threading.Thread(target=limitador.esperar) for _ in range(16)]
    for h in hilos:
        h.start()
    for h in hilos:
        h.join()

    esperados = [0.125 * i for i in range(1, 16)]
    assert sorted(anotados) == pytest.approx(esperados), "un turno por hilo, sin repetir"


def test_sin_limite_no_espera_nunca():
    """`0` desactiva el limitador en vez de dividir por cero."""
    r = RelojFalso()
    limitador = Limitador(0, reloj=r.leer, dormir=r.dormir)
    for _ in range(5):
        limitador.esperar()
    assert r.durmio == []


def test_el_entorno_manda_y_tiene_default(monkeypatch):
    from triage.cuota import RPS_POR_DEFECTO, limitador_del_entorno

    monkeypatch.delenv("PLATE_RECOGNIZER_RPS", raising=False)
    assert limitador_del_entorno().por_segundo == RPS_POR_DEFECTO

    monkeypatch.setenv("PLATE_RECOGNIZER_RPS", "3")
    assert limitador_del_entorno().por_segundo == 3.0


def test_un_valor_ilegible_en_el_entorno_cae_al_default(monkeypatch):
    """Una variable mal tipeada no puede tumbar el analisis del semaforo."""
    from triage.cuota import RPS_POR_DEFECTO, limitador_del_entorno

    monkeypatch.setenv("PLATE_RECOGNIZER_RPS", "ocho")
    assert limitador_del_entorno().por_segundo == RPS_POR_DEFECTO


def test_un_rps_negativo_cae_al_default_en_vez_de_apagar_el_limitador(monkeypatch):
    """UN NEGATIVO APAGABA EL LIMITE EN SILENCIO.

    `Limitador` trata cualquier `por_segundo` no positivo como intervalo 0.0, o
    sea sin espera: un `-8` en el `.env` devolvia al regimen del 20/08, con 24 de
    60 llamadas en 429, y nada lo decia. Mismo razonamiento que `frames_a_leer`.
    """
    from triage.cuota import RPS_POR_DEFECTO, limitador_del_entorno

    monkeypatch.setenv("PLATE_RECOGNIZER_RPS", "-8")
    assert limitador_del_entorno().por_segundo == RPS_POR_DEFECTO


def test_el_cero_sigue_significando_sin_limite(monkeypatch):
    """El apagado documentado no se pierde: `0` es explicito y quiere decir eso."""
    from triage.cuota import limitador_del_entorno

    monkeypatch.setenv("PLATE_RECOGNIZER_RPS", "0")
    assert limitador_del_entorno().por_segundo == 0.0
