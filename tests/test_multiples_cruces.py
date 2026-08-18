"""Contar vehiculos que CRUZARON no es contar vehiculos que INFRINGIERON.

La rafaga arranca antes del rojo, capturando la aproximacion durante el
amarillo. Que un auto cruce legal en amarillo y otro cruce en rojo cinco
segundos despues es lo normal, no la excepcion.

Contandolos juntos, esa rafaga salia a revision manual diciendo "cada uno
necesita su propia acta" cuando hay una sola acta que emitir. Medido sobre las
20 rafagas del dataset del 14/08: 6 salian a revision por multiples vehiculos y
2 de ellas tenian una sola infraccion, con el otro vehiculo cruzando en
amarillo. Las 4 restantes tienen dos infractores de verdad.
"""

from triage.veredicto import cruzo_en_rojo


def test_el_que_cruzo_con_el_rojo_iniciado_infringe():
    assert cruzo_en_rojo(7, {5: 0.0, 6: 0.0, 7: 0.4}) is True


def test_el_que_cruzo_en_amarillo_no_infringe():
    """TIR 0.0 es el contador clavado mientras no hay rojo."""
    assert cruzo_en_rojo(5, {5: 0.0, 6: 0.0, 7: 0.4}) is False


def test_un_frame_sin_TIR_determinado_cuenta_como_candidato():
    """Callarse no es absolver.

    Si no se pudo leer el TIR del frame donde cruzo, no hay con que afirmar que
    fue en amarillo. Descartarlo dejaria pasar como unico infractor a otro
    vehiculo y se emitiria un acta sin que nadie mire la duda; conservarlo manda
    el caso a una persona, que es la direccion segura.
    """
    assert cruzo_en_rojo(9, {5: 0.0, 7: 0.4}) is True
