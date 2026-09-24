# Extensión: asistente de triage

Analiza la ráfaga que tenés en pantalla y te dice si hubo infracción, con qué TIR
cruzó el vehículo, qué cuatro frames sirven de evidencia y qué patente leyó, y
completa el formulario del portal.

**Vos seguís decidiendo.** El veredicto no se muestra hasta que abrís el panel, y
aprobar, anular o saltear lo hacés vos.

## Hace todo solo

Apenas la ráfaga termina de cargar, el asistente analiza, completa los seis campos
y recorta la patente. Después decide:

- **INFRACCIÓN** → con `APRUEBA_SOLO` encendida en `asistente.js`, aprieta
  **Aprobar** y emite el acta. **Hoy está apagada** (desde el 22/09): el acta
  queda cargada y recortada, el panel dice "Acta lista", y aprobar lo hacés vos.
  Tu clic se anota como `APROBADO` a secas, y con eso el registro mide cuántas
  veces coincidís con el veredicto. Si el caso tiene más de un acta, después de
  cada "Aprobar y Generar otra" el asistente carga la siguiente y vuelve a
  esperar. Cuando el acta queda lista **suena un aviso**, para que lo oigas
  desde otra ventana; el volumen se ajusta en `VOLUMEN_DEL_AVISO` de
  `asistente.js`. Si el navegador tiene el audio bloqueado, el panel lo dice y
  el aviso suena con tu próximo clic en la página.
- **ANULAR** → aprieta **Anular** con el motivo del portal. Cierra el expediente y
  no se deshace; sigue siendo automático con la llave apagada.
- **REVISIÓN** o **NO INFRACCIÓN** → aprieta **Siguiente**, que no rechaza:
  devuelve el caso a la cola, así que un caso mal salteado vuelve a aparecer.

Sólo intervenís cuando aparece una cámara nueva y hay que marcarle la línea.

Lo único que el asistente exige para aprobar es que el acta esté **completa**: los
seis campos escritos y la patente recortada. No es una salvaguarda de criterio
—ese ya está delegado— sino de correctitud: aprobar con un campo vacío emite un
acta rota, y el portal revienta al enviar sin recorte.

### Lo que esto significa

**El sistema emite multas sin que nadie las mire.** Un falso positivo ya no cuesta
trabajo de más: cuesta un acta contra alguien que no cruzó en rojo, o —si la
patente salió mal— contra alguien que no estaba ahí.

Se decidió así a sabiendas, con el dato de que sobre los casos medidos el motor
acertó las 3 infracciones de 3. Es una muestra chica.

En `/metricas`, `aprobados_bot` es la cifra que dice cuánta exposición hay: cada
una es un acta que salió del motor y de nadie más. Las decisiones del bot se
guardan aparte de las humanas — si se contaran juntas, la tasa de coincidencia
daría perfecta para siempre, porque el motor estaría comparándose consigo mismo.

### Lo que se perdió al automatizar esto

El muestreo ciego —1 de cada 10 casos que el motor analizaba sin mostrarte nada—
está **apagado**. Era la única medición del acierto del motor no contaminada por
haberte mostrado antes su opinión.

Con el salteo automático encima, hoy **no hay ningún mecanismo que pueda revelar
un falso negativo**: una infracción real que el motor descarte se va sin que nadie
se entere. Lo que queda es el archivo de casos, y es una red pasiva: sólo sirve si
alguien la mira.

Se vuelve a encender con `TRIAGE_CIEGO_CADA=10` antes de levantar el servicio.

## La mesa de revisión

Cuando el bot deja un acta preparada, suena el aviso y aparece **la mesa**: una
pantalla sobre el portal con todo lo que hay que mirar, en el orden en que se
revisa.

1. **Vehículo**, ampliado: ¿oficial?, ¿remolcado?, ¿es el que cruzó?
2. **Fotos del acta**: foto1 y foto2 con el infractor recuadrado en celeste, la
   línea de detención y la salida, el TIR de cada una y el semáforo de cerca.
3. **Dominio**: la chapa ampliada al lado de lo que está tipeado, y el recorte que
   va al acta.
4. **Ráfaga**: todos los frames, con F1, F2, el video (▶ ■) y el cruce marcados.

**Todo con el mouse.** ◀ ▶ corre una foto un frame. Un clic en la tira abre ese
frame y deja usarlo como foto1, foto2, inicio o fin del video. ✎ Corregir edita
el dominio. ✂ Recortar de nuevo marca la chapa en otra parte. Cada cambio se
escribe en el portal al instante, muestra lo que había puesto el bot y se deshace
con ↺.

**✓ Aprobar** aprieta el Aprobar del portal y cierra solo el aviso de "se generó
correctamente". La multa la emite ese clic, anotado como `APROBADO`. **Anular ▾**
ofrece los motivos del portal y pide confirmar. Con *Vehículos Oficiales* ofrece
además sumar la patente al padrón, para que la próxima vez el bot la anule solo.
**Ver el portal** esconde la mesa para trabajar a mano; **Volver a la revisión** la
trae de nuevo. Si decidís en el portal (aprobar, saltear o anular con sus botones),
la mesa de esa acta se cierra.

**Nunca dos actas por el mismo cruce.** Si el portal dijo que generó el acta, o no
dijo nada, pero no pasó al caso siguiente, la mesa vuelve **sin Aprobar ni
Anular**: el acta puede haber salido, y se sigue desde el portal. Solo un error del
portal deja reintentar. Tampoco se aprueba una acta cuyo recorte no salió: el
portal puede estar mostrando la chapa del vehículo anterior, y Aprobar espera a que
la recortes de nuevo.

Anular en un caso con varias actas anula **el caso entero**, y la confirmación lo
dice. Si el servicio no guarda una corrección o una patente del padrón, la próxima
mesa lo avisa arriba.

**El semáforo se marca una vez por cámara.** La primera vez que aparece un acta de
una cámara, donde iría el zoom hay un botón **Marcar**: un clic cerca del semáforo
para acercar, un rectángulo alrededor de las tres luces y listo. No es
obligatorio, y nadie lee la lámpara: la mesa solo la amplía para que la mires vos.

Lo que cambiás queda anotado (`/metricas` → `revision_humana`). Es la primera
medición de cuántas actas del bot necesitaban arreglo, y en qué.

**Se apaga** con `MESA_ENCENDIDA = false` en `asistente.js` y recargando la
extensión. Todo vuelve a funcionar como antes.

**Banco de pruebas:** `uv run python scripts/banco_mesa.py datos/casos/<caso>
--clave <cámara>` arma `extension/banco/datos/`, y `extension/banco/mesa.html`
muestra la mesa con ese caso sin tocar el portal.

## Todo queda archivado

Cada caso analizado deja en `datos/casos/<evento>/`:

- `veredicto.json` con la decisión, el motivo, los TIR y lo que escribió.
- Los cuatro frames del acta, con los bytes originales.
- `patente_NN.jpg`, el recorte de la chapa.
- `rafaga.jpg`, una hoja de contacto con todos los frames numerados.

Se archiva **todo caso**, también los que descarta y los que ni se pudieron bajar.
Son justamente esos los que después no se pueden revisar: la ráfaga vive en URLs
con token que vencen en horas.

Los cuatro frames en resolución completa se guardan **sólo en las infracciones**: a
800 casos por día, guardarlos siempre son 3,4 GB diarios contra 1,6. Para juzgar un
descarte alcanza la hoja de contacto.

Los casos de más de **30 días se borran** al arrancar el servicio.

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
