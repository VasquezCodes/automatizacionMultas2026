"""Un solo hilo para toda la inferencia del proceso.

POR QUE

Los modelos de este proyecto —el OCR del overlay y el detector de vehiculos— son
sesiones de ONNX Runtime sobre DirectML, y ONNX Runtime es codigo nativo. Dos
cosas los tumban con SIGSEGV, y las dos son alcanzables en el servicio:

- Dos inferencias simultaneas sobre la misma sesion. Uvicorn atiende cada pedido
  en su propio hilo del pool, asi que dos casos analizandose a la vez ya bastan.
- Una sesion creada en un hilo y usada desde otro. Tambien pasa con uvicorn, sin
  nada raro: el primer pedido crea la sesion en el hilo que le toco y el segundo
  la usa desde otro. Se vio con el detector por DirectML, que se cayo en la
  primera rafaga.

Un candado por modelo resuelve lo primero y no lo segundo. Un hilo unico y
duradero resuelve los dos: todas las sesiones se crean y se usan siempre ahi.

QUE NO CUESTA

No cuesta paralelismo real. Dos analisis simultaneos se pelearian la misma GPU de
todos modos, y el trabajo pesado esta justamente adentro de estas llamadas.
"""

import threading
from concurrent.futures import ThreadPoolExecutor

_ejecutor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="inferencia")
_hilo = _ejecutor.submit(threading.current_thread).result()


def correr(fn, *args, **kwargs):
    """Ejecuta `fn` en el hilo de inferencia y devuelve su resultado.

    Si ya se esta corriendo ahi, llama directo. Sin eso, una inferencia que
    invocara a otra se quedaria esperando a un hilo ocupado consigo mismo, y el
    analisis colgaria para siempre en vez de fallar.
    """
    if threading.current_thread() is _hilo:
        return fn(*args, **kwargs)
    return _ejecutor.submit(fn, *args, **kwargs).result()
