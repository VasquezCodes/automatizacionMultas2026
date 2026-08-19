# Extensión: asistente de triage

Analiza la ráfaga que tenés en pantalla y te dice si hubo infracción, con qué TIR
cruzó el vehículo, qué cuatro frames sirven de evidencia y qué patente leyó, y
completa el formulario del portal.

**Vos seguís decidiendo.** El veredicto no se muestra hasta que abrís el panel, y
aprobar, anular o saltear lo hacés vos.

## Casos ciegos

Uno de cada diez casos sale **ciego**: el motor lo analiza y lo registra, pero no
te muestra nada y lo trabajás a mano. Es a propósito. Es la única medición de si
el motor acierta que no está contaminada por haberte mostrado antes su opinión, y
es lo que va a decidir si algún día se le puede confiar el balde de descarte.

## Dos paneles: uno automático, otro a pedido

La extensión corre dos herramientas:

- **Escalón 1 (contenido.js)**: Lee el TIR del overlay, por frame, **a pedido**. Cuando
  apretás el botón "Leer ráfaga" muestra una tira de datos sin decidir nada. Es lo
  que describe la tabla de "Qué significa cada cosa".
- **Escalón 2 (asistente.js)**: Detecta el vehículo, encuentra dónde cruza, lee la
  patente y emite un veredicto. **Arranca automático** apenas la ráfaga termina de
  cargar y muestra el resultado en un panel plegado. Es lo que describe la introducción.

Ambos paneles conviven en la misma pantalla. Mientras mirás las fotos, el asistente
trabaja en segundo plano; cuando abrís el panel ves si se anima a decidir. El botón
de TIR está disponible si necesitás más contexto.

## Cámaras nuevas: se calibran solas, cuando aparecen

Cada cámara necesita que alguien marque una vez por dónde pasa su línea de
detención y por dónde se despeja la bocacalle. Son 20-100 cámaras y no hace falta
sentarse a marcarlas todas: **la primera vez que aparece una, el panel se abre
solo y te la pide**.

Marcás dos clics para la línea de detención, dos o más para la salida —encadenada,
para que el que cruza en rojo y dobla también la atraviese—, guardás, y el
análisis arranca solo con el panel plegado como siempre.

Se pregunta **antes** de analizar, no después: analizar primero sería gastar 20-30
segundos y cuota de dos APIs para terminar diciendo "cámara sin calibrar". Si
cancelás, el pedido queda en pantalla — sin línea no hay análisis.

## Instalar

1. Levantá el servicio local:

   ```bash
   uv run python -m triage
   ```

   El servicio lee el TIR del overlay localmente, sin APIs externas. Para leer
   patentes necesita PlateRecognizer (variable `PLATE_RECOGNIZER_TOKEN`). La clave
   va en un archivo `.env` en la raíz del proyecto, que carga automáticamente al
   arrancar. Sin la clave, el análisis devuelve REVISION con el motivo: "falta el
   token de PlateRecognizer". Comprobá que anda en <http://127.0.0.1:8000/salud>.
   Si en `proveedores_ocr` aparece `DmlExecutionProvider`, está usando la GPU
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

## El formulario se completa solo

Apenas hay veredicto, el asistente escribe los seis campos. No hace falta apretar
nada; el botón queda igual, por si hay que reintentar.

**Vos seguís decidiendo.** Aprobar, anular o saltear lo hace una persona, y un
formulario lleno no aprueba nada por sí solo.

Esto cambió sobre la marcha: antes no se escribía nada sin un clic, para que el
formulario ya cargado no anclara el criterio antes de mirar las fotos. Se cambió a
pedido, para que el caso quede listo sin intervención. El sesgo sigue existiendo y
por eso importa el punto siguiente.

Un caso **ciego** no se toca: ni se muestra ni se completa. Es la única medición
de si el motor acierta que no está contaminada por haberle mostrado antes su
opinión, y llenarle el formulario la contaminaría igual.

## Límites conocidos

- El análisis tarda 20-30 segundos. Arranca solo apenas la ráfaga termina de
  cargar, para que esa espera transcurra mientras mirás las fotos.
- Si un frame que el motor eligió no aparece entre las opciones del desplegable,
  ese campo queda sin tocar y el panel te lo dice. No elige uno parecido.
- Cambiar la cámara hace que el portal vuelva a cargar los desplegables de
  frames. Si esa recarga no llega a ocurrir, los cuatro frames quedan sin
  escribir y el panel los lista como faltantes: escribirlos ahí sería llenar
  campos que el portal borra un instante después. Cargá esos cuatro a mano.
- El campo `dominio` también se reporta cuando queda vacío, que es lo que pasa
  en toda revisión sin patente reconocida.
- La patente sale de la **chapa recortada**, no del frame entero. El motor ubica
  la chapa del infractor con el detector, la recorta y la lee en hasta cinco
  frames distintos. Sin esa ubicación previa, la lectura puede ser la patente del
  vehículo de al lado con confianza alta — pasó, con 0.99.
- Se devuelve **incluso cuando el motor no la da por buena**. Para cargarse sola
  tiene que cumplir tres cosas: formato argentino (`AA123BB`, `AAA123`,
  `123AAA`), confianza suficiente, y ninguna letra ambigua (`D`, `O`, `Q`) sin
  confirmar desde otro frame. Si falla alguna, el caso va a REVISION con el
  motivo puntual y el panel muestra la lectura marcada con *"el motor no la da
  por confiable — verificá contra la foto"*. Se ofrece igual porque corregir un
  carácter es más rápido que tipear la patente entera, pero nunca se muestra como
  si estuviera confirmada.
- Si dos frames leen distinto en una letra ambigua, **no se carga ninguna de las
  dos**: el motivo las muestra a ambas para que elijas mirando la foto. Elegir la
  de mayor score sería inventar un criterio.
- La confianza es una advertencia **aparte**: si el score es menor a 0.9 el panel
  lo dice en su propio renglón. Las dos marcas pueden aparecer juntas.
- Para ubicar la chapa hace falta el detector configurado (variables
  `ROBOFLOW_*`). Sin él el caso sale a REVISION sin patente: leer el frame entero
  sería volver al modo de falla que esto evita.
