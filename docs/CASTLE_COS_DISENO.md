# Castles of Sand en CASTLE (beta)

Juego de Daniel Hartsig, en desarrollo. CASTLE lo aloja como alojó la primera
versión de PIP: el tablero, las cartas y las tablas completas, movidos a mano,
sin hacer cumplir las reglas. La excepción es la tabla de relaciones, que el
autor señala como lo que CASTLE puede hacer mejor: sus efectos se calculan.

Fuentes (decisiones del 2 de diciembre de 2026):

* Reglas: `CoS Guidebook Rules v20261101.odt` (el PDF está truncado).
* Escenario: la guía de 2019, escenario 1110.
* Solo la versión de 6 jugadores: las seis potencias con tablero.
* Imágenes: la carpeta TTS (mapa, tableros, fichas, dados).

## 1. El tipo de juego (CoS 1, hecho)

* Código `cos`, nombre "Castles of Sand", beta.
* Potencias y orden de turno inicial (guía 2019, Player Order: #1 E, #2 C,
  #3 D, #4 F, #5 A, #6 B): Jerusalem, Antioch, Artoquids, Egypt (Fatimids),
  Byzantium, Seljuks of Rum. Más el moderador, opcional.
* Un turno de CASTLE es un año; el turno 1 es 1110. Cada año: Año Nuevo y
  seis turnos, cada uno con fase de jugador e interinato; el interinato lleva
  su evento estacional (1 Recruit, 2 Popularity and Strife, 3 Trade,
  4 Administration, 5 Harvest, 6 Year End).
* No hay final fijo: gana quien tenga más de 20 VP y el máximo al cerrar un
  turno de jugador (Guidebook 1.2). El tope de CASTLE (30 años) es solo un
  techo; una partida media dura unos 25.
* Mano: 3 Main Event + 3 Response en el Año Nuevo (6 en la tabla).
* Sin fase de Diplomacia: las relaciones se mueven en juego
  (`Variant.no_phase`); el panel común no se abre.
* Colores: los de los marcadores de control de TTS (02 Factions). Byzantium y
  Seljuk reutilizan los códigos de PIP, repintados bajo `.gtype-cos`.
* Estado: `game_variables.cos` (calendario, orden, potencia dominante, CP,
  VP por categoría, fichas de consejo). Código: `castle/games/cos/setup.py`.
* La página muestra el año, el orden de turno y la estación en curso.

## 2. Pendiente

* CoS 2: catálogo de cartas desde los PDF (texto e imágenes recortadas),
  mazos Main Event, Response, nobles por región, títulos, reales y oficios.
* CoS 3: el mapa con sus lugares nombrados y colocación libre (movimiento por
  áreas y conexiones más adelante, solo informativo), fichas de TTS,
  tableros de facción y de acuerdos como paneles, despliegue inicial de 1110.
* CoS 4: la tabla de relaciones con sus efectos calculados por pareja,
  rivalidades y la tirada de fin de año (2d6) por el servidor; pujas de
  iniciativa, Main Event boca abajo y tácticas de batalla en secreto; dados
  propios con las caras de TTS.
