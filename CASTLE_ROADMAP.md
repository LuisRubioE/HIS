# CASTLE: hoja de ruta

Versión del 30 de diciembre de 2026. Sustituye a la anterior. El detalle técnico de cada juego está en `docs/`.

## Los tres niveles de un juego

| Nivel | Qué pone CASTLE | Qué hace falta aparte | Hoy |
|---|---|---|---|
| **1. Cartas y dados** | Mazos, manos, dados, diario y turnos. Sustituye a ACTS | Vassal para el mapa | *Virgin Queen* |
| **2. Mapa** | Lo anterior y el mapa con sus fichas. Se mueve a mano | Conocer las reglas y aplicarlas | *Primus Inter Pares* (alfa), *Castles of Sand* (beta) |
| **3. Reglas** | Lo anterior y las reglas: qué se puede hacer, qué cuesta, batallas, asedios, eventos, Invierno y victoria | Nada | *Tanto Monta* e *Imperial Elegy*, en staging |

*Here I Stand* todavía no está en CASTLE.

**Un juego está en el nivel 3 cuando:**

1. un jugador solo ve lo que puede hacer, y CASTLE hace lo que no se decide;
2. todas las cartas se resuelven solas o preguntan a quien decide;
3. no hay vías a mano, salvo las del moderador;
4. partidas enteras de bots terminan sin defectos, ha pasado una auditoría externa y una mesa de personas ha jugado una partida completa;
5. las dudas de reglas están escritas, con la lectura que se aplica.

## Orden de trabajo

### 1. Afinar los juegos de nivel 3 y preparar su paso a producción

- *Tanto Monta*: aplicar las respuestas del autor y lo que salga de las partidas en curso.
- *Imperial Elegy*: primera auditoría externa y primera partida completa entre personas.
- Paso a producción: ensayo con una copia de los datos (`docs/RELEASE_REHEARSAL.md`), plan de vuelta atrás y aviso a las mesas. La fecha la decide
  el responsable, cuando acaben las partidas importantes que hay en producción.

### 2. *Virgin Queen*, de nivel 1 a nivel 3

Va antes que *Here I Stand* por tres motivos:

- **Lo que añade ya está programado en *Tanto Monta*:** influencia sobre las potencias menores, bodas reales, espionaje, viajes oceánicos y piratería.
  Cambian las tablas y los detalles, no el mecanismo.
- **Ya está en CASTLE:** cartas, manos, diario y mesas que lo juegan y pueden probarlo.
- **Deja hecho el tronco común de la serie.** Movimiento, intercepción, batalla, asedio, flotas, Primavera e Invierno viven hoy dentro de *Tanto Monta*.
  Se sacan a `games/common` a medida que *Virgin Queen* los pida, sin cambiar lo que hace *Tanto Monta* (lo vigilan sus pruebas y sus partidas grabadas).

Lo nuevo de verdad: la religión, el mecenazgo y la rebelión holandesa. Hacen falta el reglamento, el mapa, las fichas y las cartas en su última versión.

### 3. *Here I Stand*, directamente a nivel 3

Con el tronco hecho, lo suyo es la Reforma: debates, traducciones, publicaciones, la excomunión y el matrimonio de Enrique VIII. Con él, la trilogía
queda completa en nivel 3.

### 4. *Foxes & Lions*, a nivel 2

En cuanto llegue el material. Es de la misma serie, así que el tronco común le servirá también para el nivel 3.

### 5. Un juego nuevo por anunciar, a nivel 2

Cuando llegue su material.

### 6. *Primus Inter Pares*, a nivel 3

Con su versión nueva, más madura.

### 7. Los siguientes al nivel 3

*Foxes & Lions*, el juego por anunciar y quizá *Castles of Sand*, que mientras tanto se queda en el nivel 2.

## La mesa

Se pueden hacer entre un juego y otro. En este orden:

1. **Orden en las partidas.** Una partida sin movimientos en dos meses sale de las listas. Nada se borra, y solo un administrador la revive. Las partidas
   acabadas tienen su propia sección, desde la que se ve su repetición. Antes de apartar una partida, aviso a su mesa.
2. **Chat aparte del diario.** El diario cuenta lo que pasó en la partida y el chat, lo que se dice. Dos pestañas, con sus avisos, y la opción de verlos
   juntos.
3. **Conversaciones de dos en dos**, abiertas solo cuando las reglas dejan negociar en secreto. Se cierran con la fase y quedan para leerlas. El moderador no
   las lee, pero ve que existen. La repetición las enseña solo si los dos quieren.
4. **Buscar mesa.** Quien abre una partida dice el juego, el idioma, el ritmo y los puestos libres, y los demás se apuntan. Es a la vez sala y emparejador:
   además de la lista, avisa a quien busca algo así.
5. **Quedar para jugar.** Una mesa ya formada elige un rato para jugar en directo: cada uno marca cuándo puede, en su hora, y CASTLE avisa.
6. **Impulso en borrador.** Preparar el impulso entero en una copia privada del mapa y lanzarlo de una vez. Se para si un dado o un rival lo cambia.

## Las partidas como historias

1. **La repetición, mejor:** línea de tiempo con los momentos importantes, saltar a una batalla o a un turno, velocidad, elegir de quién son los ojos.
2. **Una repetición que se pueda grabar:** pantalla limpia sin controles, cámara que sigue la acción, rótulos de época, música, y formatos horizontal y
   vertical, para contar la partida en un vídeo.
3. **Gran final:** al acabar, la curva de PV, la batalla decisiva, el turno en que cambió todo y los galardones de la mesa.
4. **La Gaceta:** al cerrar cada turno, una portada de periódico de la época con lo que pasó. Los titulares salen del diario con plantillas, así que
   nunca inventa nada ni cuenta un secreto. Se comparte como imagen.
5. **Logros**, al estilo de los de Twilight Struggle: comunes a todos los juegos, propios de cada uno, y algunos ocultos. Solo cuentan partidas acabadas.

Los cinco leen lo mismo, los momentos importantes de una partida, así que primero se hace esa pieza.

## Idiomas

- **Fase 1, hecha:** inglés, español y chino simplificado. Falta que alguien nativo revise el chino.
- **Fase 2:** francés, alemán, italiano, polaco, chino tradicional y griego. Empieza cuando la fase 1 se haya visto en uso.
- **Fase 3:** portugués, japonés, coreano, húngaro, ruso, sueco, vietnamita, turco y rumano. Candidatos: checo, neerlandés y ucraniano.

## Más adelante

- **Una sola web.** Con la serie completa en CASTLE y en producción: una portada, un perfil, unas estadísticas y una navegación. Hoy el sitio y CASTLE
  comparten la cuenta y poco más.
- **Voz en la mesa** durante las sesiones en directo. Es viable entre pocas personas, de navegador a navegador, con un servidor de apoyo de pago para las
  redes que lo impidan. Sin grabación.
- **Aplicación para Android y Apple.** Antes hace falta que cada uno pueda borrar su cuenta y denunciar o bloquear a otro.

## Descartado

- La memoria pública (lo que todos han visto, en un sitio): el diario y su buscador ya lo dan.
- El registro de acuerdos no vinculantes.
