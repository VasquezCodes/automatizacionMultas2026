# Extensión: asistente de triage

Analiza la ráfaga que tenés en pantalla y te dice si hubo infracción, con qué TIR
cruzó el vehículo, qué cuatro frames sirven de evidencia y qué patente leyó. Con
un botón completa el formulario del portal.

**Vos seguís decidiendo.** Nada se escribe sin tu clic, y el veredicto no se
muestra hasta que abrís el panel.

## Casos ciegos

Uno de cada diez casos sale **ciego**: el motor lo analiza y lo registra, pero no
te muestra nada y lo trabajás a mano. Es a propósito. Es la única medición de si
el motor acierta que no está contaminada por haberte mostrado antes su opinión, y
es lo que va a decidir si algún día se le puede confiar el balde de descarte.

## Instalar

1. Levantá el servicio local:

   ```bash
   uv run python -m triage
   ```

   El servicio lee el TIR del overlay localmente. Para leer patentes necesita dos
   servicios externos: PlateRecognizer (variable `PLATE_RECOGNIZER_TOKEN`) y un
   detector de Roboflow (`ROBOFLOW_API_KEY`, `ROBOFLOW_WORKSPACE`, `ROBOFLOW_WORKFLOW`).
   Las claves van en un archivo `.env` en la raíz del proyecto, que carga automáticamente
   al arrancar. Si faltan claves, el análisis devuelve REVISION con un motivo
   explicativo. Comprobá que anda en <http://127.0.0.1:8000/salud>. Si en
   `proveedores_ocr` aparece `DmlExecutionProvider`, está usando la GPU
   (~0,3 s por frame); si sólo aparece `CPUExecutionProvider`, funciona igual
   pero unas 15 veces más lento.

2. En Chrome: `chrome://extensions` → activá **Modo de desarrollador** → **Cargar
   descomprimida** → elegí esta carpeta.

3. Entrá al portal como siempre. Abajo a la derecha aparece **Leer ráfaga**.

No hay login: la extensión corre dentro de tu sesión del navegador y las URLs de
las miniaturas ya traen su propio token de acceso.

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

- El análisis tarda 20-30 segundos. Arranca solo apenas la ráfaga termina de
  cargar, para que esa espera transcurra mientras mirás las fotos.
- Si un frame que el motor eligió no aparece entre las opciones del desplegable,
  ese campo queda sin tocar y el panel te lo dice. No elige uno parecido.
- La patente se carga sólo si supera el piso de confianza; si viene por debajo del
  objetivo, se muestra igual pero marcada.
