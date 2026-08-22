"""Cuantas llamadas por segundo se le pueden hacer a PlateRecognizer.

EL CONTROL ES DEL CLIENTE, NO DEL REINTENTO. El 429 se sigue reintentando, pero
deja de ser el mecanismo: se pide turno antes de llamar. Medido el 20/08 con el
plan viejo, de 60 llamadas 24 volvieron 429 —el 40%— y 8 de 26 casos terminaron
sin patente. Las llamadas salen en rafaga sobre los frames del mismo caso, asi
que el limite por segundo se pasa aunque el promedio este holgado.
"""

import os
import threading
import time

# El plan contratado el 22/08: 8 llamadas por segundo y 50.000 lecturas al mes.
RPS_POR_DEFECTO = 8.0


class Limitador:
    """Reparte turnos a `por_segundo` llamadas por segundo. Thread-safe.

    `esperar()` bloquea al llamador hasta que le toca. El reloj y el `sleep` se
    inyectan para poder testear sin esperar de verdad.

    `por_segundo = 0` lo desactiva: no espera nunca. Es lo que corresponde cuando
    no hay limite configurado, y evita tener que preguntar si el limitador existe
    en cada punto de llamada.
    """

    def __init__(self, por_segundo: float, reloj=time.monotonic, dormir=time.sleep):
        self.por_segundo = float(por_segundo)
        self._intervalo = 1.0 / self.por_segundo if self.por_segundo > 0 else 0.0
        self._reloj = reloj
        self._dormir = dormir
        self._candado = threading.Lock()
        self._proximo = 0.0

    def esperar(self) -> None:
        if not self._intervalo:
            return
        with self._candado:
            ahora = self._reloj()
            # El turno es el mas tardio entre "ya" y "cuando termina el anterior".
            # Si el llamador tardo mas que el intervalo -lo normal, hay una request
            # HTTP de por medio- el turno es ahora mismo y no se espera nada.
            turno = max(ahora, self._proximo)
            self._proximo = turno + self._intervalo
        # EL SLEEP VA AFUERA DEL CANDADO. Adentro, los hilos se serializarian
        # durmiendo de a uno y el limitador dejaria de ser un limite para pasar a
        # ser una cola: 16 hilos tardarian la suma de las 16 esperas.
        espera = turno - ahora
        if espera > 0:
            self._dormir(espera)


def limitador_del_entorno() -> Limitador:
    """El limitador configurado en `.env`, o el del plan contratado.

    Un valor ilegible cae al default en vez de tirar: esto se construye en el
    camino del analisis, y una variable mal tipeada no puede tumbar el veredicto
    del semaforo.
    """
    try:
        rps = float(os.environ.get("PLATE_RECOGNIZER_RPS", RPS_POR_DEFECTO))
    except ValueError:
        return Limitador(RPS_POR_DEFECTO)
    # Un negativo tampoco se respeta, y por un motivo peor que el del ilegible:
    # `Limitador` trata todo lo no positivo como intervalo 0.0, asi que un `-8`
    # APAGA el limite en silencio y devuelve al regimen medido el 20/08 -24 de 60
    # llamadas en 429- sin que nada lo diga. El `0` en cambio si se respeta: es el
    # apagado documentado de `Limitador`, y ahi la config esta pidiendo lo que
    # quiere decir.
    return Limitador(rps if rps >= 0 else RPS_POR_DEFECTO)
