# Extensión: lector de overlay (escalón 1)

Muestra, por cada frame de la ráfaga que tenés en pantalla, si el semáforo ya
estaba en rojo y hacía cuánto. **No decide ni completa nada**: la elección de
foto1 y foto2 sigue siendo tuya. Sirve para no equivocarse de fase, que es el
error caro — un cruce en amarillo convertido en multa.

## Instalar

1. Levantá el servicio local:

   ```bash
   uv run python -m triage
   ```

   No hace falta el token de PlateRecognizer para esto; el escalón 1 no lee
   patentes. Comprobá que anda en <http://127.0.0.1:8000/salud>. Si en
   `proveedores_ocr` aparece `DmlExecutionProvider`, está usando la GPU
   (~0,3 s por frame); si sólo aparece `CPUExecutionProvider`, funciona igual
   pero unas 15 veces más lento.

2. En Chrome: `chrome://extensions` → activá **Modo de desarrollador** → **Cargar
   descomprimida** → elegí esta carpeta.

3. Entrá al portal como siempre. Abajo a la derecha aparece **Leer ráfaga**.

No hay login: la extensión corre dentro de tu sesión del navegador y las URLs de
las miniaturas ya traen su propio token de acceso.

## Por qué es a pedido y no automático

El sitio carga las miniaturas de a poco. Disparando solo, la lectura saldría con
la ráfaga a medio cargar y mostraría una tira incompleta, que es peor que no
mostrar nada. El botón también deja claro cuándo el bot opinó y cuándo no.

## Qué significa cada cosa

| Columna | Qué es |
|---------|--------|
| índice | el número de frame, el mismo que usan los desplegables del formulario |
| TIR | segundos transcurridos desde que arrancó el rojo, leídos del overlay |
| fase | `ROJO` si el TIR es mayor que cero; `amarillo` si vale 0.0 |

Si abajo dice **"N frame(s) sin determinar"**, esos frames no se pudieron leer ni
despejar por aritmética. No es que estén en amarillo: es que no se sabe. Revisalos
a ojo.

## Límites conocidos

- Sólo lee el overlay. No detecta el vehículo ni dónde cruza la línea; eso es el
  escalón 2 y vive en el endpoint `/analizar`.
- Si la ráfaga mezcla dos carriles, lo dice y se saltea, como quedó acordado.
