# Plantillas parciales — NO USAR TODAVÍA

Alfabeto incompleto: solo `2 4 5 6 7`. Faltan `0 1 3 8 9` y `punto`.

Están en este subdirectorio a propósito: `cargar_plantillas()` hace `glob("*.png")`
sobre `plantillas/`, así que no las levanta desde acá. Mover a `plantillas/` recién
cuando el alfabeto esté completo.

**Por qué un alfabeto parcial es peligroso:** `clasificar()` devuelve el símbolo más
parecido de los que existan. Con estas cinco, un `3` se matchearía contra el `5` o el
`2` y `leer_tir` devolvería un número equivocado con confianza alta. Es peor que
fallar limpio: un TIR mal leído puede convertir un cruce en amarillo en una multa.

Extraídas de las bandas de fondo oscuro de 113 imágenes reales (Florencio Varela,
sobre todo), agrupando 186 glifos en 52 clases por similitud de forma.
