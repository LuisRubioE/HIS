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
  #3 D, #4 F, #5 A, #6 B): Jerusalem, Antioch, Artoquids, Fatimids,
  Byzantium, Seljuks of Rum. Más el moderador, opcional.
* Un turno de CASTLE es un año; el turno 1 es 1110. Cada año: Año Nuevo y
  seis turnos, cada uno con fase de jugador e interinato; el interinato lleva
  su evento estacional (1 Recruit, 2 Popularity and Strife, 3 Trade,
  4 Administration, 5 Harvest, 6 Year End).
* No hay final fijo: gana quien tenga más de 20 VP y el máximo al cerrar un
  turno de jugador (Guidebook 1.2). El tope de CASTLE (41 años, 1110 a 1150,
  la última década con cartas) es solo un techo; una partida media dura unos 25.
* Mano: 3 Main Event + 3 Response en el Año Nuevo (6 en la tabla).
* Sin fase de Diplomacia: las relaciones se mueven en juego
  (`Variant.no_phase`); el panel común no se abre.
* Colores: los de los marcadores de control de TTS (02 Factions). Byzantium y
  Seljuk reutilizan los códigos de PIP, repintados bajo `.gtype-cos`.
* Estado: `game_variables.cos` (calendario, orden, potencia dominante, CP,
  VP por categoría, fichas de consejo). Código: `castle/games/cos/setup.py`.
* La página muestra el año, el orden de turno y la estación en curso.

## 2. Las cartas (CoS 2, hecho)

* Catálogo: `castle/games/cos/cards.csv`, 494 cartas sacadas de las hojas de
  impresión (`CoS Cards Large/Small v20261101.pdf`) por zonas de la carta
  (título, valor, cuerpo, rareza; el reverso dice el mazo). Se carga solo al
  crear la primera partida CoS si CASTLE no tiene ninguna carta de CoS; un
  catálogo importado o editado por un admin se respeta.
* Mazos: `main` (119 Main Event; el valor son CP y el reverso lo muestra),
  `response` (65; valor negativo = su coste), `levant`, `eastern`, `southern`,
  `western` (nobles), `title` (50) y `faction` (54 reales y oficios).
* Cada potencia mayor tiene desde el principio, como cartas de casa, su Head,
  Heir, Regent, Marshall, Chancellor y Treasurer. Los 9 Head y 9 Regent
  sobrantes, de las potencias menores, quedan en el mazo `faction`.
* La línea de rareza queda al final de la descripción ("Rarity: 1110,
  Unique, Mandatory"). "Mandatory" solo se anota: el tipo `mandatory` de
  CASTLE lleva reglas de Here I Stand (CP propios) que no son las de CoS.
* Las únicas de cada década entran en el año que la abre (1120 = año 11).
* Escenario 1110 (guía 2019, 8), hecho por el servidor al crear la partida:
  1. Fuera de juego las cartas de 1095, salvo Holy Lance, True Cross, Treaty
     of Devol y Genoese Assistance Available, y las que un set debe elegir.
  2. En juego: Treaty of Devol (Bizancio), Holy Lance (Antioquía; la guía
     dice "Holy Spear"), True Cross (Jerusalén), Genoese Assistance (Trípoli,
     sin dueño).
  3. Cada set recibe sus dos cartas y se queda una; la otra vuelve boca abajo
     a su mazo, entre las 30 primeras (panel en la página, ruta
     `POST /cos/keep-offer`). Cuando un nombre se repite por décadas se usa la
     de 1110.
  4. La mitad de las raras de cada mazo al descarte.
  5. Las únicas que quedan (las de 1110 no ofrecidas) se barajan en las 30
     primeras de su mazo, sin repartir una a cada jugador (Daniel, 4 de
     diciembre, sección 15, pregunta 40).
  6. El primer Año Nuevo: cada jugador roba hasta 3 Main Event y 3 Response.
* Año Nuevo en cada avance de turno: el robo hasta 3 + 3 y, si el año abre
  década, las únicas nuevas (una a cada uno, el resto en las 30 primeras).
* Los descartes no vuelven al mazo cada año como en los otros juegos: un mazo
  vacío se rehace con su propio descarte. El orden de los mazos se conserva
  (no se rebaraja en cada avance).
* Discrepancias con la guía de 2019, a confirmar con Daniel:
  * "Sack" (la segunda carta de Jerusalén) se llama ahora Fear of Reprisal
    (resuelto, sección 15).
  * "Byzantines Debase Coinage" es de 1095 en 2026; se ofrece a Bizancio
    igualmente, porque la guía la nombra.

## 3. Los tableros (CoS 3, hecho)

* Ocho pestañas: el mapa, los seis tableros de facción y el Agreement Board,
  con las imágenes de TTS (v20261101) en WebP. El mapa tiene dos tamaños; el
  grande se carga al acercarse. Arrastrar desplaza, la rueda acerca.
* Definición: `frontend/castle/static/data/cos-board.json` (tableros, lugares,
  catálogo de fichas). El servidor la lee también (`games/cos/board.py`).
  Unidades: puntos; el mapa mide 2016 x 3168, un tablero de facción 593 x 607.
* Lugares: 242 nombres sacados del PDF del mapa (pdftotext -bbox), con su
  nombre moderno, posición y tipo (82 grandes, 160 pequeños). Comprobados
  sobre la imagen. Se buscan por cualquiera de los dos nombres. "ERDEK +
  CYZIUS" y "CAUNOS + HEGIA" son un solo lugar cada uno.
* Fichas: 907, en 15 grupos. Las 700 de unidades y nobles de TTS (hojas A1,
  B1, B2, C1 y la milicia) no traen nombre: se llaman por su archivo (A1-001).
  Las de dos caras (fortificación, castillo, demolición, brecha, +1/-1, comercio
  interrumpido, ingenieros) se voltean. Control, barrios italianos y "no trade"
  no tienen imagen en TTS: la página los dibuja.
* Colocación libre: se elige una ficha en la paleta y se pulsa el tablero; en
  un lugar nombrado queda sobre él, en abanico junto a las que ya están. Una
  ficha se arrastra para moverla; pulsada, se puede voltear, duplicar, subir
  encima, mandar a otro tablero o quitar.
* Estado: `game_variables.cos_board` (`{seq, pieces: [{id, p, b, x, y, f}]}`).
  Cambia solo por operaciones que aplica el servidor una a una
  (`POST /cos/board`: add, move, flip, remove, top), con la fila de la partida
  bloqueada; dos jugadores moviendo a la vez no se pisan, y una operación sobre
  una ficha que ya no está se rechaza sola. El guardado general de variables
  no puede tocarlo. El diario dice qué se movió y adónde (el lugar más cercano).
* Tesorería por potencia en `cos.treasury`, editable en su tablero
  (`POST /cos/treasury`). Bajo cada tablero, la página 2 del PDF: la situación
  de la potencia en 1110.
* Despliegue de 1110 hecho por el servidor al crear la partida: año y turno,
  política de Bagdad (Central), fervor religioso (latino War!, suní 2.ª
  casilla, chií centro), barrios italianos y tesorerías (Bizancio y Fatimíes
  100, Selyúcidas 80, Antioquía, Jerusalén y Artóquidas 60). Lo que la guía no
  identifica con una ficha concreta (unidades, nobles, devastación a repartir,
  el Rey de Noruega, mercenarios) queda en una lista bajo el mapa.
* Discrepancias con la guía de 2019, a confirmar con Daniel:
  * Gibelet y Arsuf (2 + 1 barrios genoveses) no están en el mapa de 2026.
  * Los marcadores de control y de barrio italiano están en las hojas de 2023
    (`CoS Chit A`), no en TTS.

## 4. Las relaciones (CoS 4a, hecho)

* Valores de 1110: la hoja RELATIONS BOARD de "Relations Board for Play
  20261101.xlsx" (`scripts/cos/cos_relations.py` la vuelca a
  `games/cos/relations_1110.json`): 300 valores, 7 treguas y 8 lazos (7
  alianzas y Het'umids vasallo de Bizancio).
* Filas: las 15 potencias que cambian relaciones (6 mayores y 9 menores).
  Columnas: todos, también los califas, el Pontífice, los nizaríes, las órdenes,
  los italianos y las religiones. Entre dos potencias la relación es un solo
  número, igual desde los dos lados. Las órdenes no tienen relación hasta que
  entran en juego.
* Lo que el servidor calcula (`games/cos/relations.py`), con las fórmulas de la
  hoja MAJOR POWER RELATIONS donde coinciden con el Guidebook:
  * por pareja: amigo o enemigo, agresión permitida, tregua posible, comercio,
    alianza, reacciones (mayor hacia menor) y notas (mercenarios, rutas de
    peregrinación, excomunión, Defensor de la Fe);
  * los límites: rivalidades (Hospitalarios, Templarios y el lado musulmán;
    chiíes y suníes; Génova, Pisa y Venecia; armenios y griegos), la relación
    con una religión como tope de la de su jefe y sus órdenes, las religiones
    menores en 0 como máximo; una casilla por encima de su límite se marca;
  * la cuenta de relaciones positivas (los VP políticos);
  * al subir una relación, sus rivales positivas bajan a 0; a −2 se rompe la
    alianza o el vasallaje.
* Resolver las relaciones (Daniel, 24 dic. 2026): en cada interinato, después
  del Bureaucratic Upkeep, un botón y el servidor. Cada pareja tiene un solo
  chequeo con un modificador neto (+1 por cada chequeo para mejorar, −1 por
  cada uno para empeorar, 0 los neutrales) y se tira una vez con 2d6 +
  relación + modificador: 13 o más +2, 9 a 12 +1, 2 a 4 −1, 1 o menos −2, y
  desde 0 solo con total par. Una vez por interinato (409 si se repite).
  * Al cerrar el interinato del turno 6 CASTLE pone los chequeos para empeorar
    de cada mayor con su califa y de cada señor con su vasallo mayor: se tiran
    en el interinato siguiente.
  * Partidas anteriores: los tres tipos de chequeo del 18 de diciembre se suman
    en uno; la que ya tiró su fin de año no lo vuelve a tirar.
  * Las treguas son temporizadores que bajan en cada interinato; ya no
    «expiran» (Daniel, 24 dic.).
* Rutas: `POST /cos/relations` (set, check, uncheck, truce, bond),
  `POST /cos/relations/resolve` (antes `year-end`, que sigue valiendo),
  `GET /cos/relations/board`,
  `GET /cos/relations/effects`. El guardado general de variables no toca
  `cos_rel`.
* Página: la tabla en colores bajo los tableros, con marcas de tregua (T, t),
  alianza (A), vasallaje (V, ♛ el señor) y chequeos (▲▼); pulsar una casilla
  muestra lo que significa y los controles.
* A confirmar con Daniel:
  * "Neutral es pegajoso": se lee como "desde 0 solo se sale con total par".
  * Las treguas de 1110 empiezan con 0 años: expiran al final de 1110 y se van
    al final de 1111.
  * En la hoja, algunas celdas espejo apuntan a filas equivocadas y AH8/AI8
    comparan con el texto "+ +": se siguió el Guidebook.

## 5. El año (CoS 4b, hecho)

* El servidor lleva el año (`games/cos/year.py`, `POST /cos/year`), por etapas:
  1. `bid`: cada jugador puja CP en secreto (puede cambiarla hasta que estén
     todas); al llegar la última se revelan juntas y se pagan.
  2. `order`: de la puja más alta a la más baja (empate: el que va antes en el
     orden), cada uno se queda o cambia de puesto con uno que aún no eligió. El
     empate se mira otra vez tras cada cambio, y el último se queda donde está.
  3. `main`: cada uno pone un Main Event boca abajo y suma sus CP (se puede
     cambiar hasta que estén todos; los CP siguen a la carta).
  4. `player`, turnos 1 a 6: el dominante (el n.º del turno en el orden) revela
     su carta, que va al descarte (las únicas, fuera de juego; las que su
     texto deja en la mesa, a Active Events) y puede neutralizarse (sección 11);
     luego el jugador activo convoca un consejo (2 CP por ficha de consejo
     gastada, contando la suya, que va sobre una potencia menor) y pulsa «Next», o
     pasa, y el turno de acción gira; cuando pasa el dominante gana 5 CP y
     empieza el interinato.
  5. `interim`: el evento de la estación, a mano; cualquiera lo cierra y pasa
     al turno siguiente. Tras el sexto, `year_end`: el siguiente turno de
     CASTLE es el Año Nuevo (robo y nuevas pujas).
* Secreto de verdad: las pujas y la carta boca abajo están en
  `game_variables.cos_secret`, que el servidor no envía nunca con la partida;
  cada potencia lee lo suyo en `GET /cos/year/mine`. El diario dice que alguien
  pujó, no cuánto. La carta boca abajo sigue en la mano (el número de cartas
  no delata nada).
* Una potencia sin jugador puja 0, se queda en su puesto y no pone carta.
* También: refrescar una ficha de consejo (15 CP) y cambiar los CP a mano
  con su motivo (cartas de respuesta, robos, emergencias).
* El guardado general de variables no puede tocar `cos` ni `cos_secret`.
* Fuera por ahora: las reglas opcionales (iniciativa alternativa, puja por el
  jugador que decide, "Pass Time") y los turnos de proxy.

## 6. Dados y batallas (CoS 4c, hecho)

* Los dados propios, tirados por el servidor (`POST /cos/dice`,
  `games/cos/battle.py`), con las caras de TTS (07 Dice):
  * combate, d10: espada, calavera, 2 en blanco, V, G, G, H, P, M;
  * ventaja ("Siege Dice Dark"), d10: E x2, E+W x2, escudo x3, espada+escudo
    x2, escudo+escudo x1 (la página cuenta espadas, escudos y E);
  * evento de movimiento, d20 por terreno (llanura, desierto, montaña, agua),
    con los símbolos de la Movement Event Key y el resto en blanco;
  * pip, d6: 3 en blanco, dos 1, un 2 que explota (se vuelve a tirar y suma);
  * d10 de 0 a 9 y 2d6.
  El diario dice qué se tiró, para qué y el resultado.
* Batallas (Prepare Engagement; Battle Board v20250405): se abre una con el
  lugar, atacantes, defensores y si hay fortificación. En cada uno de los tres
  enfrentamientos cada potencia con pila elige en secreto táctica (Feint,
  Skirmish, Vanguard Strike, Full Deployment, Fighting Retreat), unidades
  comprometidas, noble y una nota; se puede cambiar hasta que estén todas y se
  revelan juntas. Solo se impone que el Skirmish compromete 1 unidad; las demás
  restricciones del tablero se avisan junto a la revelación (Feint o Skirmish
  con fortificación, nada de Feint tras FD, tras FD ambos FD o FR…).
  Secreto como las pujas (`cos_secret.tactics`, `GET /cos/battle/mine`).
* Los dados de cada enfrentamiento los tira el servidor (CoS 10, sección 12).
* A confirmar con Daniel:
  * El dado de combate de TTS tiene 2 caras en blanco; el texto de reglas
    habla de 3 en blanco y la cuenta da 11 caras.
  * El Battle Board es de 2025 (v20250405); las reglas, de 2026.

## 7. Los VP y la victoria (CoS 5, hecho)

* Las pistas de VP de cada tablero de facción, transcritas en
  `games/cos/vp.py`: campaña (títulos), cívica (bonos de ruta), política
  (relaciones positivas), religiosa (lugares de mayoría de su religión) y misión
  (0 a 5). Cada potencia tiene sus propios umbrales.
* La política la cuenta el servidor desde la tabla de relaciones: cada relación
  positiva cuenta una vez, con potencias y religiones (como el `countif` de la
  hoja). Es el único recuento con el que las seis potencias caen en la casilla
  que su tablero marca para 1110 (3, 7, 9, 5, 5 y 1). Corregido el resumen, que
  dejaba fuera las religiones.
* Los demás recuentos se ponen a mano; 1110 arranca en las casillas marcadas
  (en un rango, su valor más bajo, que puntúa igual). La política de facción se
  elige y se muestra con su texto; sus VP van a mano a misión.
* Victoria: una casilla WIN gana en el acto; si no, más de 20 VP y el máximo, en
  solitario. Se comprueba al cerrar cada interinato (Interim 3, Advance Player
  Turn) y se anuncia en el diario; la partida no se cierra sola.
* Main Event: Jerusalén y Antioquía (Feudal Economy) ingresan la mitad de sus
  CP, redondeando hacia abajo; Fatimíes y Bizancio (Bureaucratic
  Administration), el doble.
* Treguas de 1110 con los años de los tableros: Antioch–Byzantium 6,
  Antioch–Het'umids 6, Byzantium–Seljuks 3, Damascus–Jerusalem 6,
  Danishmends–Seljuks 3, Het'umids–Seljuks 3, Mosul–Seljuks 6.
* A confirmar con Daniel:
  * 1.2 dice "at year's end"; el Interim dice que se comprueba en cada
    avance de turno de jugador. Se sigue el Interim.
  * Las pistas cívicas de Fatimíes y Bizancio repiten 15 y 25 (11-15/15-20,
    21-25/25-30): se toma la casilla de la derecha.
  * La pista de campaña selyúcida salta de 0 a 2 títulos.
  * Cómo se redondea la mitad de un Main Event impar.
  * Los números en gris de los tableros (CP 11 y tesorería 17 de Jerusalén):
    valen los tableros (resuelto, sección 15).

## 8. Velocidad de movimiento oculta (CoS 6, hecho)
Guidebook, Move Focus 1 (Speed), Move All Convoys y Holy War Movement.
`castle/games/cos/move.py`, rutas `POST /cos/move` y `GET /cos/move/mine`,
panel `cos-move.js`.
* Dados: 1d10 por tierra; 2d10 sin infantería y con 5 econ o menos; 3d10 por
  agua; 2d10 una Guerra Santa por tierra; convoyes 1d10 por tierra y 3d10 por
  agua. La marcha forzada (con la prueba de estrategia superada, que se tira
  aparte) suma un dado y solo por tierra; Foraging deja la mitad.
* "La tirada la hace el siguiente jugador en el orden de turno, que la oculta
  hasta que la pila agota su movimiento." La tira el servidor; el guardián es
  la siguiente potencia con jugador en el orden del año, que no sea del mismo
  usuario que mueve, y la ve en su panel con lo que queda. Si no hay ninguno, la
  guarda el servidor. Quien mueve no la ve.
* Quien mueve gasta PM cruce a cruce (1, 2, 3 o 6, o la cifra que haga falta).
  Si alcanza, el paso se da; al llegar a 0, o si un cruce cuesta más de lo que
  queda, el movimiento termina y la tirada se revela en el diario. También
  puede terminarlo a voluntad.
* Dividir: la pila nueva conserva lo que quedaba. Fusionar: se queda la menor
  de las dos, y la absorbida se revela cuando termine la otra. Embarcar o
  desembarcar en un puerto amigo o neutral: la mitad de lo que queda, y luego
  por 3 (a agua) o entre 3 (a tierra).
* Estado: `game_variables.cos_move` (público) y `cos_secret.moves` (oculto
  hasta revelar). El PATCH de variables no los toca. La auditoría de dados
  solo publica las tiradas de una serie cuya semilla ya se reveló.
* Decisiones propias, a confirmar con Daniel:
  * Un cruce que no se puede pagar termina el movimiento (como si el guardián
    dijera "ya no"), en lugar de dejar probar otro más barato, que filtraría
    información.
  * Las mitades y los tercios se redondean hacia abajo.

## 9. Proxies, Ruling Player y reglas opcionales del Año Nuevo (CoS 7, hecho)
`castle/games/cos/year.py`, `decks.flip_top`; panel del año.
* Proxy (Guidebook 2.2): una potencia sin jugador. Si es la activa, el servidor
  pasa por ella. Si es la dominante, pasa la primera vez que le llega la ficha
  (los demás juegan) y la segunda se abre el interinato. En su turno, el
  Evento Principal es la carta superior del mazo de Main Events, que voltea
  cualquier jugador (el panel nombra al Ruling Player) y queda descartada, o
  fuera de juego si es única. Un proxy no gana los 5 CP del pase.
* Ficha de Ruling Player (Guidebook 3.3): al fijarse el orden, al primer
  jugador; tras cada decisión única su portador la pasa al siguiente jugador en
  el orden.
* Reglas opcionales, por partida y elegibles hasta la primera puja del año:
  * Iniciativa opción 1: del menor postor al mayor, quedarse o tomar cualquier
    puesto, y los demás se recorren. Opción 2: del menor postor al mayor,
    quedarse o intercambiar con cualquier potencia, aunque ya haya elegido.
    Los empates favorecen al más alto en el orden de turno (Guidebook 3), que
    cuenta como el mayor postor: elige antes en la regla normal y después en
    las opciones.
  * Puja por el Ruling Player: una segunda puja secreta; gana la más alta y se
    pagan ambas. Si nadie puja, la ficha va al primer jugador.
  * Pass Time: si todos los jugadores pujan 0, un dado pip explosivo por
    jugador; un total menor o igual que el número de jugadores es una pausa
    corta (1 año), si no, larga (5 años). El panel muestra la lista de la
    regla para hacerla a mano y la cierra cualquier jugador; el año termina.
    No se aplica en el primer Año Nuevo del escenario. Al terminar el turno
    de CASTLE, el marcador avanza 1 año tras una pausa corta y 5 tras una
    larga («Move the turn tracker up 5 years»): las cartas de los años
    saltados entran en los mazos y, si se cruza una década (de 1117 a 1122),
    sus únicas se reparten en ese Año Nuevo.
* A confirmar con Daniel: si Pass Time puede saltar en el primer Año Nuevo; si
  un proxy dominante gana los 5 CP; el sentido del desempate en las opciones de
  iniciativa.

## 10. El interinato (CoS 8, hecho)
* Bureaucratic Upkeep: al abrirse cada interinato, cada jugador (no los
  proxies) gana 5 CP, y durante el interinato refrescar una ficha de consejo
  cuesta 5 CP en lugar de 15.
* La lista de pasos del interinato (los comunes, los de la estación y el avance
  de turno) aparece en el panel; cualquiera de la partida marca un paso como
  hecho, todos lo ven y queda en el diario.
* Off-board Support (Year End): el servidor tira (2d6−8)×10 para Bizancio y los
  Fatimíes y (1d6−3)×10 para las demás (Guidebook v20261201), y lo aplica
  a su tesorería; una tesorería no baja de 0 y lo que se queda debiendo se
  indica (la regla permite pagarlo licenciando unidades, 5 econ cada una). Una
  vez por año.
* Construction (paso 3 de cada interinato; `games/cos/construction.py`): un
  botón en el panel de control del mapa quita una ficha de obra y una de
  demolición de cada lugar que no esté asediado, y añade una brecha por cada
  ficha de demolición retirada. Las fichas llevan número (Construction Tile
  1 a 4; Demolition 1 y, volteada, 2; Breach Tile 1 = 1 o 2, Breach Tile 3 =
  3 o 4): quitar una ficha rebaja la de arriba en uno. Un lugar está asediado
  si tiene la ficha Invested o los jugadores lo marcan. Repair Defenses
  (una ficha de obra encima de cada brecha) no se distingue en el mapa de
  una obra: los jugadores marcan esos lugares y entonces se va también una
  brecha. CASTLE anuncia las obras terminadas (Public Works: el +1 pasa a
  contar como Developed por sí solo; un arrasamiento: poner unrest y quitar
  las brechas) y no aplica más efectos. Una vez por interinato y solo en el
  interinato.

## 11. Neutralizar un evento (CoS 9, hecho)
Reescrito el 31 de diciembre de 2026 con la regla que dictó Daniel (sección 16).
* Al revelar un evento no obligatorio, CASTLE pregunta primero a cada jugador que
  tenga 20 CP si lo neutraliza (`cos.event.ask`). El jugador activo no actúa ni pasa
  hasta que contesten; quien baje de 20 CP deja de contar, y el moderador puede
  seguir sin una respuesta (`go_on`). A quien no puede pagar no se le pregunta.
* Si el evento no puede resolverse porque no se dan sus condiciones, lo neutraliza el
  jugador dominante, también si es obligatorio: con 20 CP o dejando que cada uno de
  los demás gane 5 CP. Las dos fichas de consejo ya no son una opción. CASTLE no sabe
  si las condiciones se dan: lo decide la mesa. El evento de un proxy le toca al
  jugador rector.
* Una carta de respuesta también puede neutralizarse por 20 CP (`cos.responses`); a
  quien puede pagar le sale la pregunta, y nadie espera por ella.
* La carta neutralizada va al descarte, aunque sea única («Discard deck: neutralized
  and unplayable events»), y pierde su temporizador.

## 12. El combate unidad por unidad (CoS 10, hecho)
Guidebook 11.3 y 12 (Inflict Damage); Battle Board v20250405.
* En su elección secreta cada potencia lista sus unidades comprometidas, una
  fila por tipo: cuántas, fuerza (G, M, P, H), veterana, caballería montada
  (de proyectiles o pesada) y buff o debuff de cartas; más sus dados de ventaja
  (noble, fortificación, puerto; el panel calcula los de fortificación), los
  que regala al rival un noble con habilidad negativa, qué cancelan primero
  sus escudos y si lleva ficha de Foraging. Todo se revela junto.
* Al revelar, el servidor aplica el Battle Board: Skirmish mejora; Vanguard
  Strike mejora en el 1.er enfrentamiento contra FD, FR o una pila con
  Foraging; Full Deployment empeora en el 1.er contra VS, F o FR; en F y FR la
  caballería de proyectiles mejora y da 1 dado; en VS y FD la pesada da 1
  dado. Fighting Retreat para y gana si el rival está fortificado o en el 1.er
  contra FD: no se tira.
* "Tirar el enfrentamiento": un dado de combate por unidad. Ruta sobre G, M,
  P o H hasta su fuerza; destrozo con V si es veterana y con espada si es P o
  H; calavera, ruta propia si no es veterana. Dados de ventaja: cada espada,
  una ruta; cada escudo cancela una ruta o convierte un destrozo en ruta, en
  el orden elegido. Las rutas por encima de una por unidad comprometida se
  vuelven destrozos. Una vez por enfrentamiento; queda en el historial y en el
  diario.
* A mano: repartir las rutas, elegir cada destrozo (rutar, destrozar una
  rutada, robar econ, rutar la reserva o intentar una captura), quién gana,
  la ruptura y la persecución, y las reglas opcionales de unidades.
* Decisiones propias, a confirmar con Daniel:
  * Las cuentas se hacen por parejas (Pair Off, G 11.2; ver la sección 15,
    pregunta 25).
  * Los dados de fortificación cuentan las unidades defensoras que indica el
    jugador; la regla no aclara si son las comprometidas o todas.

## 13. El control leído del mapa (CoS 11, hecho)
Guidebook 2.3 (DV), 2.8 (Ownership/Control, Control Blocks, Area Control);
Interim Turn 3 (Local Trade) y Turn 5 (Harvest).
* Digitalizado del mapa v20261101 (PDF vectorial): el bloque de control de
  cada una de las 242 localizaciones (bandera, religión y cultura impresas, y
  dónde está el bloque), el DV de los 82 centros regionales, el terreno y las
  capitales de las seis potencias. Las banderas se identificaron contra las
  fichas de facción del módulo TTS y las religiones con la clave de las
  reglas; todo revisado a la vista. Cuatro bloques no traen letra de cultura
  (Jericó, Nablus, Al Qusayr, Hadrianópolis de Pisidia).
* Las áreas: un centro regional es un área por sí mismo; las localizaciones
  menores comparten área con las de su grupo de bloques (impresos en orden
  alfabético). Contrastado con la hoja de diseño de 2020: 180 de 210 dueños
  coinciden; el resto son cambios del mapa de 2026 (casi todos «sin control»).
* El control es lo impreso salvo que un marcador lo tape: ctl-<potencia> o
  Uncontrolled en la casilla política, rel-<religión> (fichas nuevas en el
  catálogo) en la de religión, culture-<cultura> en la de cultura. Un
  marcador puesto sobre la localización también cuenta; manda el de arriba.
  El panel «Map control» cambia el control poniendo el marcador en el bloque.
* Cuenta por potencia: localizaciones, centros regionales, áreas con mayoría,
  capital y localizaciones de su religión (contraste: suníes 63, chiíes 30 y
  latinas 11 caen en las casillas que marca 1110; los ortodoxos, 58, quedan
  una casilla por debajo: el VP religioso cuenta también patriarcas y sigue a
  mano).
* Local Trade: capital, su DV +1 (regla 2.3.4: la capital gana +1 DV); cada
  centro propio no sitiado, la capital también, 2; −1 por barrio italiano,
  devastación y disturbio en cualquier localización propia; +1 si Public Works (antes «Developed»).
  Asedio y Developed los marca el jugador (no están en el mapa). Se cobra al
  tesoro una vez al año. Contrastado con las Finanzas impresas en gris en los
  seis tableros de facción (Capital DV, Unbesieged RC ×2, Dev/Unr/IT Qtr ×−1):
  los seis totales coinciden (Jerusalén 9, Antioquía 14, Artóquidas 8,
  Fatimíes 25, Bizancio 56, Selyúcidas 22), y también el número de centros de
  cada potencia (4, 6, 2, 10, 27, 9).
* Harvest: las fichas Bumper crop (buena) y Failed harvest (mala) del mapa
  cuentan en el área de la localización más cercana y se cancelan 1 a 1; un
  área con buena cosecha da 1 econ por localización propia no sitiada a su
  potencia mayor; las áreas sin mala cosecha pierden su depleción. Resolver la
  cosecha paga, retira fichas y depleción, una vez al año; lo de repartir o
  quitar 2 devastaciones y 2 disturbios queda como aviso al ruling player.
* Fuera por ahora: áreas costeras y ríos (se cuentan por puertos conectados,
  que el mapa no dice), tierras de título y pistas de religión.
* Decisiones propias, a confirmar con Daniel:
  * Una capital sitiada sigue ganando su DV +1, pero no los 2 de centro; los
    otros centros sitiados no ganan nada.
  * El total de Local Trade no baja de 0.

## 14. Un año completo y el despliegue de 1110 (MVP, hecho)
* Ensayo automático (`tests/test_cos_rehearsal.py`): seis jugadores por la API,
  de las pujas de 1110 a las de 1111: cartas del set, pujas, orden, Main
  Events, seis turnos (revelar, consejo, pasar), interinatos con sus pasos,
  Local Trade, cosecha, apoyo exterior, relaciones de fin de año, fin del turno
  de CASTLE y Año Nuevo con las manos a 3 + 3.
* Arreglado lo que el ensayo encontró:
  * Al quedarse una de las dos cartas del set, la otra vuelve al mazo y la mano
    se rellena (antes quedaba en 2 Main Events).
  * Las cartas de casa de CoS (la corte: Head, Heir, Regent y oficios) ya no
    impiden pasar.
  * El turno de CASTLE (el año) solo termina en «year_end»: «End the year» y
    «End Turn →» están desactivados durante el año, y el servidor lo rechaza.
* Despliegue de 1110, además de lo de la sección 3:
  * Los PC impresos en cada tablero (la guía de 2019 no da ninguno): Bizancio
    5, Selyúcidas 13, Antioquía 11, Artóquidas 11, Jerusalén 11, Fatimíes 2.
  * Las bonificaciones de ruta exactas de las Finanzas (16, 0, 3, 5, 1, 28).
  * La brecha de Baalbek (asedio de Damasco) y los objetivos de la Guerra
    Santa: Crusade 1 en Beirut, Crusade 1 Secondary en Sidón.
  * Las treguas, alianzas y el vasallo impresos en los tableros coinciden con
    la hoja de relaciones (7 treguas, 4 alianzas de potencias mayores y
    Het'umids vasallo de Bizancio).
* Ensayo por la página (Playwright, fuera del repositorio): seis sesiones de
  navegador pulsan los botones reales durante un año completo, unos 120 clics
  en minuto y medio, sin errores. Encontró y quedó arreglado:
  * Se podía pujar sin haber elegido entre las dos cartas del set, y la
    potencia jugaba el año con una carta de más: el servidor rechaza la puja
    hasta elegir, y el panel de la puja lo recuerda.
  * La confirmación de «End the year» decía «Pass your turn?».
* Un fallo intermitente del despliegue de cartas (1 de cada 13): «Exodus»
  existe en 1095 y en 1110; el paso 1 perdonaba las cartas ofrecidas por su
  nombre, así que el Exodus de 1095 se salvaba, quedaba en el mazo y a veces
  se repartía como carta única (a Bizancio, en vez de su única de 1110). Ahora
  la copia de 1095 sale de juego cuando el set ofrece la de 1110.
* Lo demás es una lista de 12 puntos bajo el mapa que cualquiera marca al
  colocarlo (queda en el diario): devastación, depleción y disturbios a
  repartir, las unidades que la guía no identifica, nobles, el asedio de
  Damasco, el Rey de Noruega, los mercenarios por área (la lista completa),
  el econ de nobles y embajadas, y los barrios que no están en el mapa.
* A confirmar con Daniel:
  * Tesorerías y embajadas: valen los tableros (18, 30, 17, 10, 95 y 100;
    5 econ por embajada). Resuelto, sección 15.
  * Cuál es el Noble board de 1110 (no está en el material) y qué unidades son
    las «1 units» de Kara Hisar, Kastamone, Laodicea y Sidón.
  * La guía se contradice: el punto 8 deja fuera de juego todas las cartas de
    1095 salvo cuatro, y el 8.5 reparte «the unique 1095, 1100 and 1110
    cards». CASTLE sigue el punto 8 (las únicas de 1095 no se reparten).
  * Las fichas de consejo gastadas no se recuperan solas en el Año Nuevo (solo
    pagando PC); «refresh all campaign tokens» del paso del tiempo, ¿se
    refiere a la ficha de consejo «campaign»?

### Varios años seguidos (MVP 4, hecho)
* Ensayo automático (`tests/test_cos_years.py`): seis jugadores por la API
  desde 1110 hasta pasar 1120 y una victoria, unos 14 años. Cada año cambia:
  pujas que mueven el orden, intercambios de puesto, un evento neutralizado,
  fichas de consejo gastadas y refrescadas, Local Trade, cosecha, apoyo
  exterior y relaciones de fin de año; un año todos pujan 0 y pasa el tiempo.
  Comprueba cada Año Nuevo las manos y los CP, el reparto de las únicas de
  1120, que el mazo de Main Events se agota y se rehace con su descarte, y la
  victoria al avanzar el turno de jugador. Una prueba aparte fuerza la pausa
  larga que cruza 1120.
* Encontró un fallo: la pausa larga avanzaba un año en vez de cinco. Corregido.
* La victoria se anuncia y la partida no se cierra (decisión del usuario, por
  ahora): un aviso arriba del panel del año para todos, la línea del diario y
  una notificación push («🏆 [JERUSALEM] wins: …»). El Guidebook dice «wins and
  the game ends»; cerrarla queda para cuando el grupo lo confirme.

### Proteger una partida larga en staging (hecho)
* Partida congelada (`tests/replay_cases/cos_midyear_battle.json`, generada
  con `tests/make_cos_case.py`): empieza en una instantánea de 1111 con una
  batalla abierta y dos tácticas secretas, y sigue 133 órdenes hasta las
  pujas de 1112. Se reproduce en cada ejecución de las pruebas: comprobado que
  atrapa un cambio que no sabe leer el estado antiguo (la orden falla) y un
  cambio silencioso de reglas (nombra la parte que diverge, `cos_battle`).
* Ensayo de copia y restauración (`tests/test_cos_restore.py`), con la copia
  cifrada de la aplicación: la partida a mitad de batalla vuelve exacta (la
  misma huella del estado, las tácticas secretas, la semilla y su contador),
  la tirada siguiente da los mismos dados y la cadena de órdenes sigue sin
  romperse. Encontró que la restauración fallaba en SQLite (desarrollo, no
  Railway): leía el esquema con una segunda conexión mientras la primera
  borraba. Ahora lo lee con la suya.
* Los backups de Railway para la base de staging los comprueba el usuario.

### Las cuentas largas del año (hecho)
CASTLE no sabe qué es cada ficha de unidad (son imágenes sin dueño ni tipo),
así que cada potencia dice lo que tiene y CASTLE tira, suma, cobra o abona en
la tesorería y lo deja en el diario (`games/cos/upkeep.py`, `POST /cos/upkeep`,
panel «Upkeep» de la página).
* Desgaste (Replenish Stockpiles, Foraging): 1 dado de ventaja por cada 4
  unidades, redondeando hacia arriba; tres casillas para las condiciones
  hostiles del Guidebook. Con una, E y E+W cuentan como espadas; con más de
  una, también los escudos. Cada espada: 1 unidad o 2 econ, a elección del
  dueño, que lo aplica en el mapa. Sin límite de usos (sirve también tras un
  movimiento o una marcha forzada fallida).
* Salarios (interinato 4): ejército y armas de asedio ×1, naval ×5, depósitos
  y embajadas propias ×5. El jugador dice qué deja sin pagar y cuánto pagan
  las pilas de su bagaje o del lugar (solo unidades: depósitos y embajadas los
  paga la tesorería, G); el resto sale de la tesorería, que no puede quedar en
  negativo. Muestra cuántos se disuelven. Una vez al año por potencia.
* Comercio exterior (interinato 3): importaciones ×1, exportaciones ×2,
  peregrinaciones ×3, más las bonificaciones de ruta. Una vez al año.
* «Una vez al año» se guarda como `cos.upkeep.{wages,foreign}[potencia] = turno`,
  escrito solo al usarse: las partidas en curso no cambian y la partida
  congelada sigue reproduciéndose igual.

## 15. Las respuestas de Daniel (3 y 4 de diciembre de 2026)
Daniel Hartsig respondió las preguntas 1 a 41 por WhatsApp (su «41» es nuestra
42). Base: D = lo dice Daniel; G = Guidebook v20261101 revisado el 4 de
diciembre (rules2026); T = tableros de facción del 4 de diciembre; I =
lectura nuestra. «Cambio» = CASTLE hacía otra cosa y ya hace lo de Daniel.

| # | Pregunta | Respuesta | Base | Estado |
| --- | --- | --- | --- | --- |
| 1 | Dado de combate | El de TTS, dos caras en blanco | D | Ya así |
| 2 | Guía de escenarios | Ignorar la de 2019; la vigente es Scenarios v20261101 (incompleta: ante la duda, TTS). Cada potencia recibe dos cartas para elegir una | D | Ya así |
| 3 | «Sack» de Jerusalén | Ahora se llama Fear of Reprisal: Jerusalén elige entre ella y Holy Sepulcher Keys Returned | D | Cambio |
| 4 | Byzantines Debase Coinage | Bizancio la puede elegir en 1110 | D | Ya así |
| 5 | Holy Spear | Es la Holy Lance | D | Ya así |
| 6 | Barrios italianos | Existen («districts» en TTS); Daniel mandó la foto de las fichas: bandera de la ciudad con cruz y un edificio | D | Fichas nuevas `iq-*.webp` a imagen de las de TTS (colores por confirmar, pregunta 51) |
| 7 | Neutral «pegajoso» | El total final (dados más modificadores) | D | Ya así |
| 8 | Duración de treguas | Un temporizador que baja en cada interinato («advance timers»); al acabarse, la tregua se va. Los 6 y 3 de los tableros son turnos. Pass Time corto: seis veces; largo: se quitan treguas y alianzas | D | Cambio |
| 9 | Chequeos de fin de año | Sí | D | Ya así |
| 10 | Celdas espejo | La suposición es probablemente correcta | D | Ya así |
| 11 | AH8/AI8 | Deben buscar cualquier número mayor que 0 | D | Ya así |
| 12 | Battle Board y Feint | Vigente; «Seljuk» es solo Rum; los Danishmends también fintan; los Artoquids «quizá» | D | Ya así (Artoquids sin decidir) |
| 13 | CP de los tableros | Sí | D | Ya así |
| 14 | Cuándo se gana | Al final del año: fin de año, paso 5, tras las relaciones. El reglamento precisa que una casilla WIN gana en el acto; solo «más de 20 PV y el máximo» espera al fin de año | D, G | Cambio: WIN al terminar cualquier interinato, 20 PV solo en el de fin de año |
| 15 | VP políticos | Toda relación positiva | D | Ya así |
| 16 | Pistas cívicas; pista selyúcida | 16 a 20 y 26 a 30 (cajas de cinco); la primera casilla selyúcida es 0 a 1 (en la pista de títulos, como ya hacía CASTLE) | D, T | Ya así |
| 17 | Mitad de Feudal Economy | Redondeo hacia arriba | D | Ya así |
| 18, 34 | Tesorerías | Las de los tableros (entonces 100, 95, 18, 30, 17 y 10; desde v20261201, 80 y 20: abajo) | D, T | Cambio |
| 19 | Velocidad oculta | El movimiento termina | D | Ya así |
| 20 | Pass Time el primer año | Los tableros dan CP: sin excepción | D | Cambio |
| 21 | Proxies y los 5 CP | No son potencias | D | Ya así |
| 22 | Empates | Elige antes el más alto en el orden | D | Ya así |
| 23 | CP para neutralizar | Los de Command Points: «20 CP: nullify a Main Event card you played». Desde el 31 de diciembre, los de cualquier jugador (sección 11) | D, G | Cambio |
| 24 | Deuda | La tesorería queda en 0 y la potencia sufre CIVIL WAR (también Off-board Support y un Local Trade negativo) | D | Cambio |
| 25, 41 | Pair Off | Parejas independientes; varias pilas contra una suman su daño | D | Ya así |
| 26 | Dados de fortificación | Se llaman dados de ventaja; solo cuentan las unidades comprometidas; sin exclusión de guarnición ni mínimo de ciudad; tope = DV del lugar (los puertos también por unidad comprometida, G) | D, G | Cambio |
| 27 | Capital como centro regional | Cuenta si lo es | D | Ya así |
| 28 | Capitales | Siempre ganan | D | Ya así |
| 29 | «Developed» | Un marcador +1 sobre el DV del lugar: CASTLE lo ve en el mapa (sin fichas de obra encima) | D, G | Cambio |
| 30 | Local Trade bajo cero | Puede bajar de 0 | D | Cambio |
| 31 | Patriarcas | Cuentan para el VP religioso; Daniel pide los recuentos por religión (abajo) | D | A mano (los patriarcas) |
| 32 | Culturas E y S | E = egipcia; la E de Kahta (al este de Mansur) es errata; la S solo está en Buissera | D | Cambio (nombre) |
| 33 | Fichas de cosecha | Dentro de las áreas; los centros regionales son áreas | D | Ya así |
| 35 | Embajadas | 5 econ, como los tableros | D, T | Cambio |
| 36, 37 | Nobles y unidades de 1110 | De los tableros y del montaje de TTS; la guía nueva quita las «1 units» | D | Hecho (sección 16) |
| 38 | CP iniciales | Los de los tableros | D | Ya así |
| 39 | Fichas de consejo | Solo los CP las refrescan, salvo Pass Time, que refresca todas gratis | D | Cambio |
| 40 | Mazos de 1110 | Comunes, infrecuentes y la mitad de las raras (la otra mitad al descarte); se apartan las 30 de arriba, se barajan con las de 1095 que quedan y todas las de 1110, y vuelven arriba; sin carta única repartida a cada jugador | D | Cambio |

Recuentos por religión del mapa de 1110 (para la pregunta 31): localidades
impresas, más los patriarcas del recuadro «Religious Centers» del mapa.

| Religión | Localidades | Patriarcas | Total | Casilla marcada en el tablero |
| --- | --- | --- | --- | --- |
| Latina | 11 | 1 (Jerusalén) | 12 | 10 a 14 (Jerusalén, Antioquía): cuadra |
| Ortodoxa | 58 | 4 (Constantinopla, Éfeso, Nicea, Antioquía) | 62 | 65 a 69 (Bizancio): no cuadra |
| Suní | 63 | 5 (Iconio, Justinianópolis, Myra, Al Raqqah, Mardin) | 68 | 60 a 64 (selyúcidas, Artoquids): no cuadra |
| Chií | 30 | 3 (Alepo, Damasco, El Cairo) | 33 | 30 a 34 (fatimíes): cuadra |
| Armenia | 19 | 1 (Adana) | 20 | (sin potencia) |
| Menores | 61 | 1 (Alejandría) | 62 | (sin potencia) |

Lo que CASTLE añadió al revisar los tableros nuevos (no lo preguntamos): las
economías Feudal (Jerusalén, Antioquía) y Nomad (selyúcidas) cobran la mitad
del comercio, local y exterior, redondeando hacia arriba, y la cosecha no les
da econ; las feudales solo mantienen mercenarios, unidades navales, embajadas
y depósitos (el panel lo recuerda). Una pérdida de Local Trade no se divide
(lectura nuestra). La aclimatación al desierto (fatimíes) y a la montaña
(Artoquids) quita el desgaste de ese terreno: el panel lo recuerda.

Preguntas nuevas para Daniel (enviadas el 4 de diciembre con la respuesta):
* 43. Robo del Año Nuevo: «players without Main Event cards draw Main Event
  cards and Response Cards until they have 3 of each». ¿Solo roba quien no
  tiene ningún Main Event, o todos completan 3 + 3? CASTLE completa 3 + 3 a
  todos. En el primer año de una década, tras el robo, cada uno recibe una
  única y puede quedarse con 4.
* 44. Desgaste: con más de una condición hostil, «shields also count as
  swords». ¿Una cara con dos símbolos (sword+shield, shield+shield) cuenta
  dos espadas? CASTLE cuenta cada símbolo. Y con una condición, ¿la cara E+W
  es una espada? CASTLE la cuenta como una.
* 45. Salarios: «1/2 of unpaid units are DISBANDED». Con un número impar sin
  pagar, ¿se redondea hacia arriba o hacia abajo? CASTLE muestra las dos
  cifras y lo deja al jugador.
* 46. Treguas: el reglamento del 4 de diciembre aún dice en el fin de año
  «Remove one +1 token from each existing Truce and Loan token... expiring
  box», y el Treaty pone cinco fichas +1. CASTLE sigue la respuesta 8 (baja en
  cada interinato). ¿Se quita ese paso del fin de año? ¿Una tregua nueva dura
  5 turnos? ¿Los préstamos también bajan por interinato?
* 47. «Developed»: la ficha +1 tiene un +2 al dorso. ¿Un +2 da +2 econ?
  CASTLE cuenta cualquier ficha +1 como Developed (+1).
* 48. Economías Feudal y Nomad: ¿la mitad se aplica a un Local Trade negativo?
  Contestada: sí, y el DV de la capital y su +1 no se dividen (v20261201).
* 49. ¿Qué cultura lleva Kahta, y qué es la S de Buissera?
* 50. Pass Time no tiene fin de año: ¿se comprueba la victoria al acabar el
  periodo de paz, o en el siguiente fin de año? CASTLE espera al siguiente.
* 51. Barrios italianos: en la foto de TTS deducimos Génova = blanca con cruz
  roja, Pisa = roja con cruz blanca y Venecia = marrón con cruz roja.
  ¿Correcto? ¿Y para qué sirve la ficha sin edificio?

### Las respuestas del 24 de diciembre de 2026 y el reglamento v20270101
Lo de Daniel:
* Relaciones: una sola resolución por pareja y por interinato (sección 4).
* Unrest, Devastation y Depletion, del tamaño de los marcadores de control.
* Topes de piezas: los de TTS. 20 de Unrest, Devastation y Depletion por
  jugador (120 de cada uno); religiones: armenia 35, latina 35, ortodoxa 85,
  chií 55, suní 85, menores sin tope. Nobles y unidades, una vez.
* Marcadores de pila: 9 copias por número; la novena señala, en el tablero de
  nobles, al noble que tiene ese título.
* Huecos de nobles: Bizancio 15, Antioquía 7, Fatimíes 10, selyúcidas 10,
  Artoquids 6, Jerusalén 6, y 6 por potencia menor (3, o 6 si se juega como
  mayor). El tablero común de las menores queda solo en las partidas que ya lo
  usaban, y un noble en un hueco que ya no existe se puede mover y quitar.

Del reglamento y los tableros de diciembre (v20261201, igual en v20270101),
que hasta ahora CASTLE solo tenía en parte:
* Local Trade de las economías Feudal y Nomad: el DV de la capital y su +1
  enteros; el resto a la mitad, hacia arriba, también si es negativo.
* Foreign Trade: entero para todas.
* Salarios de las feudales: solo mercenarios, barcos, depósitos y embajadas.
  Los barcos, por los tableros: el reglamento no los nombra.
* Off-board Support con d6 (sección 10). Developed se llama Public Works.
* Split Damage (12.2.3): una pila contra dos o tres reparte sus resultados.
* 1110: tesorerías 80 (Bizancio, Fatimíes) y 20 (las demás); CP 5, 12, 11, 10,
  12 y 2 (Bizancio, selyúcidas, Antioquía, Artoquids, Jerusalén, Fatimíes), y
  los números nuevos de Unrest, Devastation y Depletion.
* Los 51 marcadores de control de las ocho menores que faltaban, del montaje de
  TTS: el despliegue de 1110 pone 999 piezas.

Las reglas valen también para las partidas en curso; tesorerías, CP y
despliegue, solo para las nuevas.

Contestado por Daniel el 27 de diciembre de 2026, sin cambios en CASTLE, que ya
lo tenía así: Egipto tiene 7 números de pila (63 marcadores); los marcadores de
pila son de 9 menores, no de 12; los Danishmends tienen 9 copias de cada número
(las de TTS estaban incompletas y las ha corregido); los barcos se pagan como
dicen los tableros, y ha actualizado el reglamento.

## 16. Las cartas de los nobles y las tres fichas de jugador (30 dic 2026, hecho)

Pedido por Daniel Hartsig. Motor en `castle/games/cos/noble_cards.py`, página
en `cos-nobles.js` (panel) y `cos-map.js` (huecos).

* Cada tablero de nobles lo ve todo el mundo, observadores incluidos: seis
  potencias mayores, nueve menores y los Guerreros santos (`nobles-holy`).
* En un hueco van cartas reales: el noble, su carta de facción (Royal u Office,
  una sola: la nueva devuelve la anterior a la mano), títulos y eventos. Están
  en estado `on_noble`; un evento sigue `in_play`, con su temporizador en Ongoing
  Events. Los totales P, S y T se leen de las cartas; los de un evento, de su
  línea «While assigned» cuando solo trae valores. Lo condicional, a mano.
* Séquito (unidades y personalidades) a la izquierda del hueco y bagaje (econ)
  a la derecha; el panel cuenta ambos.
* Disolver: el noble se baraja en su mazo, facción y títulos vuelven a la mano y
  lo demás se descarta. Sus fichas quedan en el hueco, para colocarlas a mano.
* Mano abierta (`npp_hand`) de cada potencia sin jugador: Head y Regent de las
  menores, las seis de facción de una mayor sin jugador, y los títulos que
  roben o reciban. Cualquiera juega por ellas; si entra un jugador, son suyas.
  Las partidas en curso las reciben solas en la siguiente jugada.
* Desde la mano: «Play on a noble…», con el pago opcional de sus CP.
* 1110: 36 nobles y 138 fichas del montaje de TTS (`setup_1110_nobles.json`,
  extraído con `scripts/cos/cos_tts_nobles.py`). El econ es el de la guía: 3 por
  noble, 25 el rey de Noruega, 8 el noble italiano de Trípoli (su carta). TTS dice
  lo mismo: sus fichas tienen dos caras (1 y 3, 5 y 10) y cuenta la de arriba. La
  quinta infantería pesada bizantina de Anatolia es la ficha `b1-122-5`. En una partida en curso sin nobles, un botón.
* Turn order enseña quién tiene cada ficha y qué la mueve. Ruling Player y Acting
  Player (antes «active player») tienen botón de pasar; Dominant Player avanza
  al terminar el interinato. Las tres empiezan en el primero del orden al
  resolverse las pujas (el Ruling, en quien gane su puja opcional). El moderador
  puede pasar por un jugador y mover una ficha a mano (`action: token`).

Contestado por Daniel la misma noche:

* «Next» pasa la ficha del Ruling Player y la del Acting Player al siguiente; «PASS»,
  junto al Dominant Player, acaba la Fase de Acción y abre el interinato. «Next» del
  dominante no es pasar (`year.next_`). PASS espera a que tenga la ficha de Acting.
* Al disolver un noble, unos eventos se llevan sus tropas y su econ y otros no: se
  quedan en el hueco, como ya hacía CASTLE.
* Los totales de un noble se escriben «P5  S4  T2», con el número pegado a la letra.
* Una localización lleva como mucho un marcador de Depletion, Devastation o Unrest, y
  de Trade Disrupted / No Trade solo se usa «No Trade». Las otras caras salen de la
  paleta (`old` en `cos-board.json`); una partida que las tenga las conserva.

Contestado por Daniel el 31 de diciembre: «TTS is correct».

* Las infanterías pesadas bizantinas de Anatolia son seis: cuatro con los nobles y dos
  en la reserva (`b1-122-6`).
* Al comprobarlo apareció que el despliegue de 1110 dejaba fuera 33 unidades de la
  reserva del mapa: el comparador de imágenes de `cos_tts_setup.py` no reconocía copias
  que sí están en las hojas, y TTS tiene de diez fichas más copias que ellas. Las copias
  están ahora en `scripts/cos/cos_copies.py`, vistas una a una. El despliegue pone 1032
  piezas. Solo en las partidas nuevas; en una en curso, las que falten están en la paleta.

Los siete hallazgos de Daniel jugando en CASTLE (31 de diciembre, hecho):

1. El marcador ortodoxo de Usak sobraba: el mapa ya lo trae impreso. Era el único caso
   (comprobado con todos los lugares) y `cos_tts_setup.py` descarta ahora cualquier
   marcador de religión que repita la impresa. El despliegue pone 1031 piezas.
2. «Genoese Assistance Available», en juego desde 1110, empieza con 3 turnos
   (`decks.TIMERS`).
3. Tras cada intercambio de puesto se vuelve a mirar quién elige: entre pujas iguales
   manda el orden ya cambiado (`year._pick_order`).
4. Quien elige el último se queda donde está y CASTLE no le pregunta. Con las reglas
   opcionales 1 y 2 sí elige, porque ahí tiene qué elegir.
5. Neutralizar: sección 11.
6. Las cartas cuyo texto las deja en la mesa (Ongoing Events, asignadas a un noble o con
   fichas encima) van a Active Events al revelarse o jugarse, con su temporizador
   (`decks.stays`); antes iban al descarte o fuera de juego. Desde allí, «Put on a
   noble…» las pone sobre un noble. Las que condicionan quedarse (COS-050, 051, 074,
   253) también van, y se descartan a mano si no procede.
7. Un consejo cuesta 2 CP por ficha gastada, contando la suya: 2, 4, 6 y 8. La ficha se
   pone sobre una potencia menor con relaciones neutrales o mejores, que no sea vasalla
   de otra ni tenga ya una ficha de consejo (`cos.council_on`), o sobre ninguna. La ficha
   de jugador activo no se mueve hasta «Next», y hay un consejo por vez. Al recuperar la
   ficha, la potencia menor queda libre. En el tablero de relaciones la fila se llama
   «Actions».

Los números de piezas y el temporizador de los genoveses valen para partidas nuevas; lo
demás, también para las que están en curso.

## 17. Pendiente
* Las respuestas de Daniel a las preguntas 43 a 51.
* A confirmar con Daniel: 52, si el consejo cuesta siempre 2 CP o 2 por ficha gastada
  (como está: 2, 4, 6, 8; así lo dice el reglamento v20270101); 53, si basta cualquier
  ficha de consejo para cerrar una potencia menor (como está, según su mensaje) o solo
  una del mismo tipo (como dice el reglamento). Y el reglamento puesto al día.
* Calcular las políticas de facción que dependen solo de relaciones (Latin
  Bastion, Defend the Faith, parte de King of the Latins e Independent
  Principality), cuando Daniel confirme cómo se cuentan.
