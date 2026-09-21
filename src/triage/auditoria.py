"""La auditoría diaria: lo que se revisa DESPUÉS de aprobar.

POR QUÉ EXISTE

El bot aprueba solo, y hasta el 21/09 nadie miraba lo que aprobaba: los errores
los encontraba el cliente, días después, por WhatsApp. Ese día se revisaron a mano
las 182 actas aprobadas y aparecieron una `foto1` en amarillo, dos vehículos
oficiales y cuatro patentes multadas dos veces por el mismo cruce. Cada una tuvo
su arreglo, pero el punto no es ése: es que un error nuevo, de una clase que
todavía no se conoce, tiene que saltar ESE MISMO DÍA y delante del operador.

Acá vive la parte pura —qué cuenta como sospechoso—, que se testea sin imágenes.
La que lee fotos y arma las hojas está en `scripts/auditar_dia.py`.

NO DECIDE NADA. Marca para mirar. Los lectores con que relee el TIR también se
equivocan, así que cada aviso se confirma con los ojos sobre la hoja que el
script deja al lado.
"""

from collections import defaultdict

from triage.registro import fase_de

# Cuánto puede diferir el TIR del cruce del intervalo que marcan las fotos sin que
# sea un reloj corrido. Un reloj corrido se va de a 10 s.
HOLGURA_DEL_RELOJ = 0.5

CAMPOS_AL_FRENTE = ("foto1", "fotoVideoDesde")


def tir_sospechoso(tir_cruce: float | None, leidos: dict[str, float | None]) -> list[str]:
    """Qué hay de raro entre el TIR que dijo el motor y el que muestran las fotos.

    `leidos` es lo que un lector independiente leyó en cada frame del acta, por
    campo; `None` donde no pudo. Dos clases de aviso:

    - AMARILLO: `foto1` o el inicio del video muestran 0.0. Es el error que ve el
      cliente, y se avisa aunque todo lo demás cierre.
    - RELOJ: el TIR del cruce no cae entre el de `foto1` y el de `foto2`. El cruce
      ocurre entre esas dos fotos, así que si el número del motor queda afuera el
      reloj de la ráfaga estaba corrido. Así se vieron los tres casos del 21/09:
      10.4 contra 0.0 y 1.4, 11.2 contra 1.0 y 2.4, 3.6 contra 13.2 y 29.0.
    """
    avisos = []
    for campo in CAMPOS_AL_FRENTE:
        if leidos.get(campo) == 0:
            avisos.append(f"AMARILLO: {campo} muestra TIR 0.0")
    if tir_cruce is None:
        return avisos
    # El cruce ocurre DESPUES del inicio del video y de foto1, y ANTES de foto2 y
    # del fin del video. Se miran los cuatro y no solo los dos del medio: hay
    # camaras donde un lector no lee foto1 ni foto2 y si el fin del video, y asi
    # se vio el amarillo del 21/09.
    for campo in ("fotoVideoDesde", "foto1"):
        leido = leidos.get(campo)
        if leido is not None and tir_cruce < leido - HOLGURA_DEL_RELOJ:
            avisos.append(f"RELOJ: el motor dijo TIR {tir_cruce} en el cruce y {campo}, "
                          f"que es anterior, muestra {leido}")
    for campo in ("foto2", "fotoVideoHasta"):
        leido = leidos.get(campo)
        if leido is not None and tir_cruce > leido + HOLGURA_DEL_RELOJ:
            avisos.append(f"RELOJ: el motor dijo TIR {tir_cruce} en el cruce y {campo}, "
                          f"que es posterior, muestra {leido}")
    return avisos


def duplicadas(aprobadas: list[tuple[str, list[str]]]) -> dict[tuple[str, str], list[str]]:
    """Las patentes con más de un acta aprobada en la MISMA fase roja.

    `aprobadas` son pares `(evento_id, patentes con acta)`. Devuelve
    `{(fase, patente): [evento_id, ...]}` sólo para las repetidas. El reincidente
    —misma patente en OTRA fase— no aparece: ésa es otra infracción.
    """
    por_fase: dict[tuple[str, str], list[str]] = defaultdict(list)
    for evento_id, patentes in aprobadas:
        fase = fase_de(evento_id)
        if fase is None:
            continue
        for patente in set(p for p in patentes if p):
            por_fase[(fase, patente)].append(evento_id)
    return {k: v for k, v in por_fase.items() if len(set(v)) > 1}
