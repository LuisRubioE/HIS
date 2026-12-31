# CASTLE IE: diseño de la aplicación de reglas de Imperial Elegy

Documento de diseño, 21 de diciembre de 2026. **No se escribe código de esta obra hasta que el responsable del
proyecto apruebe este documento** y resuelva las decisiones que cada fase necesita (sección 8).

Anexo: `docs/CASTLE_IE_REGLAS_CATALOGO.md`, el catálogo de investigación (en inglés): la secuencia de juego
completa, 257 reglas catalogadas una a una con su estado en el código, 45 ambigüedades del reglamento y las 15
clases de error de la primera versión de TM. Los identificadores que cita este documento (A-2, H-17, K-1...) y
los números de ambigüedad del catálogo (1 a 45) se convierten aquí en IE-R1 a IE-R45 (sección 8).

---

## 1. Objetivo y alcance

Que el servidor de CASTLE haga cumplir el reglamento de IE como ya lo hace con TM, pero **mejor que la primera
versión de TM**, que salió con demasiados errores: reglas que solo vivían en el menú, planes automáticos que
violaban las propias reglas del servidor, rechazos que caían sobre el jugador equivocado, excepciones de cartas
no modeladas, estado que quedaba colgado entre turnos y fugas de información oculta. Este diseño pone primero
los cimientos que faltaron en TM (la secuencia de juego, el libro de CP, un validador único, las relaciones entre
potencias y el registro de decisiones) y después las reglas, fase a fase, cada una con su criterio de salida.

**Dentro**: el turno de paz completo (Preparación, Diplomacia, Acción, Final), las guerras (la secuencia de
guerra de 12.17.2), la Tensión Mundial, la Tabla de Crisis, la Gran Guerra y la puntuación.

**Fuera, salvo que se pida**: los bots (34.0); los escenarios cortos hasta tener su despliegue (2.4, 20.11).

**Principio rector**: ninguna partida de IE en curso cambia de comportamiento sin que su moderador lo decida
(sección 6).

## 2. Lo que hay hoy (verificado en el código el 21 de diciembre)

CASTLE ya automatiza **la contabilidad de los bordes** del turno de IE:

- **Preparación**: tamaños de mano (`hand_sizes.py`), descarte por estabilidad (`games/ie/prep.py`), la Dual
  Monarchy a Austria en el turno 2.
- **Diplomacia**: robos de cartas pactados, ejecutados al cerrar la fase (`games/ie/deals.py`, §47 de
  `CASTLE_FASE2_DISENO.md`); las dos Home Cards con descarte secreto de la no usada.
- **Fase Final**: Militarism, degradación de fuertes, mano de obra, treguas, guerras de independencia, Tensión
  −1 (`games/ie/end_phase.py`); Industrialización (`industrialize.py`); Resolución de Alianzas
  (`alliances.py`); Objetivos Nacionales en los turnos 1, 3 y 5.
- **Combate**: batalla terrestre completa (`battle.py`) y naval completa (`naval.py`, `naval_db.py`), ambas
  iniciadas a mano con un botón.
- **Varios**: pistas de llaves y Proyección de Poder sincronizadas en cada escritura (`ie_tracks.py`), efectos
  duraderos de eventos (`effects.py`), el pase bloqueado con Home Card, carta obligatoria o más cartas que el
  límite (`deck_engine.py`, `_pass_blockers`), y un botón manual «detonar la Gran Guerra».

Lo que **no** existe (comprobado):

- **No hay orden de impulsos ni libro de CP**: no aparece ninguna variable `ie_impulse` ni `ie_cp` en el
  servidor. Los jugadores juegan cartas en paralelo y la cifra de CP no se apunta en ninguna parte.
- **El mapa es un tablero libre**: los jugadores mueven fichas y marcadores, el navegador guarda `ie_markers`
  entero con un PATCH y el servidor no juzga el movimiento. Las escrituras de `ie_*` ni siquiera dejan línea en
  el diario (`routers/games.py`, el filtro de `_SILENT_VARS`), así que hoy el diario de IE no cuenta los
  movimientos del mapa.
- **No existen como acciones del servidor**: el reclutamiento, el movimiento, la influencia, la pacificación,
  los fuertes, las alianzas con menores, el MPIT ni la declaración de guerra.
- **Ni rastro de**: la secuencia de guerra, la línea de suministro (LoC), el desplazamiento, Italia, la Tabla de
  Crisis ni casi nada de la Gran Guerra.

Recuento del catálogo: 56 reglas hechas, 43 a medias y 157 sin hacer.

## 3. Lo que falta antes de escribir código (fase IE-0)

Las fuentes que el texto del reglamento no trae y sin las cuales no se puede hacer cumplir nada sin inventar:

| Falta | Para qué | Quién |
|---|---|---|
| ~~Los textos de las cartas~~ **ya disponibles** | Era el riesgo mayor (lección 6 de TM). Comprobado el 21 de diciembre: el catálogo cargado en staging (`GET /api/castle/cards/export?game_type=ie`, con sesión iniciada desde el 21 de diciembre) trae el **texto completo** de las 171 cartas: 112 de acción, 49 de NG y 10 de la GW. Falta **clasificarlas** (tipo, «retirar», respuesta, combate, reglas que doblan), que es trabajo mío en IE-0 | Nadie: está. Solo confirmar que el catálogo de producción es el mismo |
| ~~La Tabla de Crisis~~ **ya disponible** (incidentes, filas por evento detonante, pasos 1 y 2, resultados `**`, tabla de estados balcánicos) | Sin ella no hay Crisis ni estallido automático de la Gran Guerra (P-3) | Nadie: sacada del módulo Vassal oficial en IE-0 (`games/ie/tables.py CRISIS_TABLE`, 21 de diciembre) |
| ~~Las hojas de jugador~~ **ya disponibles**: tablas de mano de obra, efectos de la estabilidad, umbrales de victoria automática, bono de llaves coloniales | Todo en el código | Nadie: del módulo Vassal en IE-0 (`tables.py AUTO_VICTORY_KEYS` y las pistas de las hojas) |
| ~~Los umbrales de los Flashpoints~~ **ya disponibles** y su carta extra | Para calcular la dominación (K-7), que hoy se mueve a mano | Nadie: del módulo Vassal en IE-0 (`tables.py FLASHPOINTS`) |
| **Los despliegues de los escenarios** 1870 y 1880 | Para los escenarios cortos y el noveno NG de Austria | El responsable, si se quieren |

Y dos comprobaciones mías dentro de IE-0:

- **El tamaño de los mazos de NG**: resuelto. El reglamento dice ocho por jugador (2.4) y los datos de staging
  tienen exactamente 8 por potencia y 9 para Austria (su carta de escenario). El «10-card» de un comentario de
  `deck_engine.py` es solo un comentario equivocado; se corrige en IE-0.
- **La auditoría del tablero** (`ie-board.json`) contra el mapa impreso, antes de hacer cumplir movimiento o
  LoC (lección 12 de TM): conexiones y su tipo, puertos, bases navales, pertenencia a Flashpoints, espacios
  propios y de nacionalidad, los espacios triangulares de 3.4.4 y los indicadores de 3.4.7.

## 4. Principios (las lecciones de TM convertidas en reglas de construcción)

Cada principio responde a una clase de error documentada de TM (catálogo, sección 4).

| # | Principio | Lección de TM que evita |
|---|---|---|
| P1 | **Un solo validador por acción**, usado para construir el menú (`why_not`) y para aceptar el POST. Una prueba recorre el menú: toda opción ofrecida se acepta y toda rechazada se rechaza con el mismo motivo | 1: la regla vivía en el menú y no en el servidor |
| P2 | **Los planes automáticos del servidor pasan por el mismo validador** (pérdidas sugeridas, retiradas, desplazamientos, menores que defienden solas, Italia), y una prueba invariante comprueba que una respuesta automática siempre se acepta. A una potencia sin jugador responde el servidor en el acto | 2: el plan por defecto del Invierno de TM violaba 18.5 y la partida se atascaba |
| P3 | **Una consecuencia forzosa nunca se rechaza**: una pérdida, una eliminación, un desplazamiento o un paso de la Fase Final se aplica siempre; si choca con un límite físico (fichas, 4.2; apilamiento en puerto, 5.5.4), queda un aviso en el diario. Solo se validan las **elecciones** | 3: una pérdida imposible de representar paró un turno entero |
| P4 | **Se valida en el primer paso en que decide quien elige**, y el plan validado viaja por la secuencia (objetivos de guerra en 13.0, apoyo y élite por batalla, unirse a la guerra en 14.0) | 4: rechazos tardíos que caían sobre quien respondía después |
| P5 | **Una sola función de relaciones** `relations(state, a, b, context)`: amiga, enemiga, neutral o rebelde amiga, para 4.9.4, 8.1.2, 13.1.1 y 21.2, 15.4, 21.5 y 32.3. Va con una **tabla de pruebas exhaustiva por pares**: jugadores; menores con y sin marcador de alianza o de diplomacia; Italia; EE. UU. y la CSA; rebeldes y guerras de independencia; treguas; espacios ocupados | 5: la tabla de diplomacia de TM no conocía a los Beltranejos ni a Cataluña |
| P6 | **Primero el registro de excepciones de las cartas**, luego las comprobaciones. Cada regla del catálogo lista las cartas que la doblan; cada comprobación consulta las «excepciones en vigor» (se amplía `games/ie/effects.py`); cada carta muestra ⚙ auto / ⚙ parcial, como en TM. Lo no modelado, en «avisa» | 6: cartas que permitían lo que el servidor rechazaba |
| P7 | **Cada elección se pide en su último momento legal**, dentro del segmento de la secuencia en que es legal. Las ventanas de respuesta, por jugador (sostener, preguntar, nunca), con «nunca» por defecto para que la partida asíncrona no se pare | 7: Militarism elegido antes de tiempo (ya corregido en IE, §34) y ventanas que preguntaban a todos |
| P8 | **Una lista de limpieza por frontera** (fin de impulso, de guerra, de la Fase de Acción, de turno, de turno de la GW, fin de partida), aplicada por **una sola función** en todos los caminos: el normal, el avance del moderador, el fin de guerra y el fin de partida. Cada camino tiene su prueba | 8: marcadores que salían en el orden equivocado o no salían |
| P9 | **Toda comprobación tiene salida para el moderador**: lo hace a mano y queda en el diario como hecho a mano (G4); puede **responder por** cualquier jugador pendiente y deshacer con el deshacer ya construido | 9 |
| P10 | **Cada regla empieza en «avisa»** (G3) y pasa a «exige» solo con evidencia de partidas reales, regla por regla, con una lista de promociones y su evidencia. Interruptor por partida: apagada, avisa, exige | 10: falsos positivos (Navarra en París) |
| P11 | **Pruebas de propiedades** sobre tableros aleatorios de IE: cero pérdidas, fuerzas vacías, sin espacio de retirada, un lado sin jugador, todos pasan, presupuesto 0 | 11: errores 500 en casos vacíos |
| P12 | **El tablero, auditado antes de usarlo** (sección 3) | 12 |
| P13 | **Para cada secreto, una prueba de limpieza** sobre el estado público y el diario (catálogo S-1 a S-9): manos, Home Card elegida, NG, ofertas de Modernización, orden secreto de la GW, cartas de combate de la GW boca abajo. Las ventanas y la barra de «a quién se espera» nunca revelan una mano | 13: el Witchcraft de TM delataba si la carta seguía en el mazo |
| P14 | **Registro de decisiones** (sección 8): cada ambigüedad tiene un identificador, la decisión del responsable, la fecha y el código que la aplica; las pruebas citan el identificador | 14: decisiones enterradas en el código |
| P15 | **La secuencia y el libro de CP, primero** (fase IE-1). Toda acción posterior gasta de él | 15: en TM los impulsos se añadieron tarde y a trozos |

## 5. Arquitectura

### 5.1 La secuencia de juego como máquina de estados

`game_variables.ie_seq`, modificado solo por funciones de transición con nombre (`games/ie/sequence.py`, puro;
`sequence_db.py`, la base). Forma:

```
ie_seq = {
  "v": 1,
  "turn": 3,
  "phase": "prep" | "diplomacy" | "action" | "end"
           | "gw_outbreak" | "gw_planning" | "gw_maneuver" | "gw_winter",
  "impulse": {                       # solo en "action" y "gw_maneuver"
    "order": ["ge","uk","fr","au","ru","ot"],
    "active": "fr",
    "passes_in_row": 2,
    "card": {"instance_id": 123, "use": "cp" | "event" | "mandatory", "cp": 3},
    "cp": {"total": 3, "spent": 1, "chain": [ ... ]},
    "once": {"influence_place": false, "influence_remove": false, "pacified": ["morocco"]}
  },
  "war": null | { "step": "aim" | "alliance" | "shift" | "budget" | "maneuver" | "victory" | "demob",
                  "attacker": "ge", "defender": "au", "primaries": {...}, "aim": "...", "targets": [...],
                  "sides": {...}, "initiative": [...], "budgets": {...}, "resume_after": "ge" },
  "gw": null | { "gw_turn": 2, "order": [...], "budgets": {...}, "bonus_impulses": {...} },
  "pending": [ {"who": "au", "what": "war_join", "since": "..."} ]
}
```

- **Cada estado pendiente nombra a quién se espera** (`pending`). De ahí salen la barra de espera, los relojes
  (sección 11) y la invariante de la auditoría: nunca hay un estado sin nadie a quien esperar y sin transición
  posible.
- **La guerra es un estado anidado** dentro de la Fase de Acción (12.17.2). Al terminar, la secuencia vuelve al
  impulso que toque según la decisión IE-R19.
- **La Gran Guerra** sustituye a las fases del turno: el Estallido una vez, y después Planificación, Maniobra e
  Invierno hasta seis veces (24.1).
- El avance de turno manual que ya existe (`advance_turn_manually`) **pasa a ser una transición** más: ejecuta
  la limpieza de la frontera (P8) y los pasos automáticos que nadie lanzó, como ya hace hoy con la Fase Final.

### 5.2 El libro de CP

- **Jugar una carta por CP abre el libro del impulso** con su valor. Una carta obligatoria aplica primero el
  evento y luego abre el libro (9.1.4).
- **Cada acción gasta del libro** su coste de la tabla 12.1, con las rebajas de cartas en vigor (P6).
  - Las acciones «una vez por impulso» (12.5, 12.6 y 12.11 por espacio) se marcan en `once`.
  - El CP Chain (12.14) añade cartas al libro, con el tope de dos cartas y el de 4 CP en una sola acción
    (decisión IE-R8).
  - La Industrialización (12.13) es una acción que consume una carta entera, una por turno.
- **«Terminar impulso»** es explícito, como en TM. Los CP sin gastar se pierden, y el diálogo lo advierte.
- **En guerra**, el libro es el presupuesto de guerra (14.3), con 1 CP por impulso de maniobra (15.0). En la
  Gran Guerra, el presupuesto de 26.2, con la acción extra de una carta de la GW (27.1).

### 5.3 Las acciones: un validador único

`games/ie/actions.py`: un registro `ACTIONS = {kind: Action(cost, why_not, apply, phases)}`.

- **`why_not(state, faction, args)`** devuelve una lista de problemas. Cada problema lleva la regla, la gravedad
  y el texto: `{rule: "12.2", severity: "hard" | "soft", msg}`.
  - *Hard* es lo físicamente imposible: no tienes esa ficha, no es tu impulso. Se rechaza siempre.
  - *Soft* es una regla del reglamento: se avisa o se exige según el modo de la regla en esa partida (P10).
- **`GET /games/{id}/ie/actions`** devuelve el menú del impulso: las acciones posibles, sus argumentos válidos y,
  para las imposibles, el porqué.
- **`POST /games/{id}/ie/action {kind, args}`** vuelve a llamar a `why_not` y aplica. Ninguna acción escribe
  `ie_markers` desde el navegador: el servidor mueve las fichas y deja una línea en el diario.
- Las acciones son órdenes registradas (`commands.py`). Por eso **el deshacer del moderador las cubre sin trabajo
  extra**. Una prueba comprueba que cada tipo de acción deja receta y se deshace.

### 5.4 Relaciones, control y LoC: funciones puras

- `games/ie/relations.py`: amigo, enemigo, neutral o rebelde amigo, según el contexto (paz, guerra, GW). Es la
  base de P5.
- `games/ie/control.py`: el control, la ocupación de 15.3 y la dominación de Flashpoints (K-7).
- `games/ie/loc.py`: la línea de suministro de 5.6.
  - Una cadena de conexiones terrestres y cajas navales hasta una fuente de suministro.
  - En paz, solo por espacios propios; en guerra, por espacios amigos.
  - Nunca por espacios neutrales ni por cajas con enemigos.

Las tres son puras sobre `(board, markers, seq)`. Llevan tablas de pruebas exhaustivas y los ejemplos del
reglamento como pruebas de aceptación.

### 5.5 El registro de excepciones de las cartas

`games/ie/cards.py`, a imagen del `REGISTRY` de TM (§17 de `CASTLE_FASE2_DISENO.md`). Para cada carta:

- su tipo: obligatoria, respuesta, combate, Home Card, «retirar» o efecto permanente;
- las reglas que dobla, con los identificadores del catálogo;
- su estado: auto, parcial o a mano.

`effects.py` ya guarda los efectos duraderos. Se amplía para responder «¿qué excepciones están en vigor para
esta potencia, en esta fase?».

### 5.6 Los modos de las reglas, por partida

`game_variables.ie_rules = {"order": "warn", "cp": "warn", "recruit": "off", ...}`, por **grupos de reglas**
(uno por fase de este plan) y no regla a regla, para que el panel del moderador sea manejable.

- **Partidas nuevas**: el grupo de cada fase entregada arranca en «avisa». **Desde el 23 de diciembre de 2026**,
  `order`, `cp`, `influence`, `build`, `move` y `war` arrancan en «exige», y las lecturas solo avisan (sección «De
  asistido a exige», al final).
- **Partidas en curso**: todo apagado, salvo que su moderador lo encienda (sección 6).
- Se cambian con el mismo patrón que `tm_rules`: solo el moderador, y queda en el diario.

### 5.7 El mapa: de tablero libre a acciones

**Es la decisión de interfaz más delicada**, y la quiero explícita:

- **El moderador conserva el tablero libre** siempre: arrastrar cualquier ficha, sin comprobación, marcado «a
  mano».
- **El jugador, con un grupo de reglas encendido**, deja de arrastrar lo que ese grupo cubre y lo hace con
  acciones. Por ejemplo, con «recruit» en marcha, reclutar es un formulario del panel del espacio: elegir el tipo,
  ver el coste y confirmar.
  - Ejemplos de lo que pasa a acción: «Recruit 2 steps here (2 CP)», «Naval move this stack», «Redeploy», «March»
    (en guerra).
  - Con el grupo apagado, el arrastre libre sigue como hoy.
- **Descarto adivinar acciones a partir de la diferencia de dos `ie_markers`**: es frágil, ambiguo (¿un
  redespliegue o tres marchas?) y fue exactamente lo que TM dejó atrás con `POST /tm/move`.

### 5.8 Lo que nunca cambia

- **Los dados verificables**, como hasta ahora.
- **La huella de estado y la repetición**: toda acción nueva debe repetirse idéntica desde el registro de
  órdenes (`replay`).
- **La información oculta**: la Home Card elegida, los NG y las manos no salen del servidor hacia otros
  jugadores (P13).

## 6. Las partidas en curso

1. Ninguna partida de IE en curso cambia sola. La máquina de secuencia (`ie_seq`) **solo se crea en las partidas
   nuevas**, igual que la puerta de negociación de TM (`tm_negotiation_gate`).
2. El moderador de una partida en curso puede encenderla **al empezar una Fase de Acción**. El servidor crea
   `ie_seq` en ese momento con el orden de turno y sin CP gastados.
3. **Los casos grabados** (`tests/replay_cases/ie_scripted_3turns.json`) deben repetirse idénticos sin
   regenerarse. Los casos nuevos de cada fase se añaden aparte.
4. **Las partidas de TM no se tocan**: todo lo nuevo vive en `games/ie/` y en rutas `/ie/`.

## 7. Fases de entrega

Cada fase tiene: lo que entra, las decisiones que necesita antes de empezar, sus pruebas y su **criterio de
salida**. Una fase no empieza hasta que la anterior cumple su criterio. Tamaños relativos: M (como un PR grande
de TM), L (varios PR), XL (un bloque de semanas).

### IE-0: fuentes, datos y decisiones (M, sin código de juego)

- **Entra**:
  - la **clasificación** de las 171 cartas en el repositorio (`backend/app/castle/games/ie/cards.py` y un
    `tests/data_ie_catalog.json` como el de TM): tipo, CP, obligatoria, «retirar», respuesta o combate, a quién
    pertenece y las reglas del catálogo que dobla. **Sin el texto de las cartas**, como en TM: el texto sigue en el
    catálogo de la base de datos, y el repositorio es público;
  - la Tabla de Crisis, las hojas de jugador y los umbrales de Flashpoints, como datos;
  - el recuento de los mazos de NG;
  - la auditoría del tablero con su informe;
  - el registro de decisiones (sección 8) resuelto para IE-1 a IE-3.
- **Pruebas**: integridad de los datos (cada carta citada por una regla existe; las conexiones son simétricas; la
  conectividad marítima de 3.2.9; las restricciones de entrada de 12.3).
- **Salida**: datos en el repositorio con sus pruebas, y el responsable firma las decisiones de IE-1 a IE-3.
- **Avance del 21 de diciembre de 2026** (primer paso, solo datos y sus pruebas):
  - `tests/data_ie_catalog.json`: las 171 cartas del catálogo de staging (número, título, tipo, mazo, CP, turno
    de entrada, si se retira, dueño y si es obligatoria), sin texto. IE-101 lleva los valores impresos en la carta.
  - `games/ie/cards.py`: el registro de las 171 cartas en códigos: tipo, quién la juega, requisito, momento, si
    se retira, qué toca y qué reglas del catálogo dobla. Trae el requisito impreso que le falta al catálogo en
    IE-049, 087, 088, 089, 102, 105, 108 e IE-112, y el efecto real de IE-101 (la Tensión sube 1).
  - `games/ie/tables.py`: la Tabla de Crisis, los umbrales de los Flashpoints, las pistas de las hojas de
    potencia (estabilidad, mano de obra, victoria automática, bono de llaves coloniales), la tabla de alianzas
    de menores, las tablas de Italia y la Voluntad Nacional. Lo que el código ya tenía no se copia: se cita, y
    una prueba comprueba que coincide con lo impreso. IE-R47, IE-R48 e IE-R49 quedan señaladas en el código y
    con el comportamiento de hoy.
  - El comentario de `deck_engine.py` ya dice 8 cartas de NG por potencia y 9 para Austria.
  - `tests/test_ie_data.py`: cada carta tiene su entrada y cada entrada su carta; los recuentos (112, 49 y 10);
    cada carta que cita el código de IE existe; cada regla que dobla una carta existe en el catálogo; la forma
    de las tablas y su acuerdo con las constantes del código, el tablero y su despliegue inicial.
  - Con duda, para la mesa: quién puede jugar IE-040, IE-042 e IE-090, que benefician a una potencia nombrada
    sin decir quién las juega (el registro dice «cualquiera»), además de las preguntas abiertas de IE-R45.
  - **Falta para cerrar IE-0**: la auditoría del tablero contra el mapa impreso, y que el responsable firme las
    decisiones IE-R de IE-1 a IE-3.

### IE-1: secuencia, impulsos y libro de CP (L)

- **Entra**:
  - `ie_seq`, con sus fases y transiciones;
  - el orden de impulsos de 4.3 (A-2);
  - jugar por CP o por evento, y la obligatoria con evento y CP (A-3, A-7);
  - el pase y el pase consecutivo que cierra la fase (A-4, A-5), y la carta guardada (A-6);
  - el libro de CP, que en esta fase solo **anota** el gasto que el jugador declara en una línea;
  - el CP Chain (C-2) y la carta de Industrialización (C-3);
  - la elección de Home Card antes de la Acción (A-14, B-6);
  - la obligatoria descartada que se dispara (A-10);
  - el Impulsive Ruler (A-11), si los textos lo permiten;
  - `ie_waiting` (quién debe actuar) y los relojes de IE (sección 11);
  - el menú del impulso;
  - el esqueleto del bot de auditoría (sección 9).
- **Decisiones**: IE-R19, IE-R20 e IE-R21.
- **Pruebas**: transiciones y limpieza por frontera; el pase consecutivo; la obligatoria; una partida completa
  de tres turnos por el bot sin ningún atasco; un caso grabado nuevo; navegador.
- **Salida**: dos partidas reales de staging, de un turno cada una, en «avisa», con los avisos revisados.
- **Avance del 21 de diciembre de 2026** (todo lo que entra, en código y pruebas; falta la salida en staging):
  - `games/ie/sequence.py` (puro): las fases y sus transiciones, el orden de 4.3, jugar por CP o por evento (la
    obligatoria, evento y después CP), el pase de un impulso y el pase hasta el final de la fase, los pases
    consecutivos que la cierran, la carta guardada, el libro de CP, el CP Chain, la Industrialización, la guerra
    declarada (IE-R19), las obligatorias descartadas y a quién se espera. La limpieza de cada frontera (impulso,
    guerra, Fase de Acción, turno) está en una sola función (P8). Cada regla devuelve un problema «duro» o
    «blando»; los blandos avisan o rechazan según los modos de la partida (`ie_rules`: orden y CP, cada uno
    apagado, avisa o impide; y la carta guardada, extra o contada) y nunca rechazan al moderador.
  - `games/ie/sequence_db.py` y los ganchos de `deck_engine.py`: jugar, pasar, reanudar, descartar y avanzar el
    turno consultan y mueven la secuencia; el cierre de la Diplomacia abre la Fase de Acción. Una obligatoria
    descartada se dispara (A-10) y queda pendiente hasta que su dueño la resuelve. El Impulsive Ruler (IE-105)
    roba su carta (A-11). La Home Card se elige antes del primer impulso (A-14, B-6), sin decir cuál.
  - `games/ie/actions.py` y `routers/ie_sequence.py`: el menú del impulso y sus acciones con un solo validador
    (P1): `GET /ie/seq`, `GET /ie/impulse/menu`, `POST /ie/action` y, para el moderador, `POST /ie/seq/switch`.
    El libro de CP solo **anota** lo que el jugador declara, con el coste de la tabla 12.1; nada se comprueba en
    el mapa hasta IE-2. `PATCH /variables` no puede tocar `ie_seq` ni `ie_rules`.
  - `waits.WAITING["ie"]`: los relojes del moderador ya saben a quién espera IE (sección 11), solo en las
    partidas con la secuencia.
  - La página: un panel «Sequence of play» en la pestaña de la mano (`ie-impulse.js`) con la fase, de quién es
    el impulso, los CP que quedan y el menú en botones; lo que no se puede ahora va plegado con su porqué. El
    moderador cambia allí los modos o apaga la secuencia. Cada paso deja una línea en el diario.
  - **Las partidas en curso no cambian** (sección 6): solo las partidas nuevas nacen con `ie_seq`, en «avisa».
    **Y en producción tampoco las nuevas, de momento** (por prudencia, 21 de diciembre, mientras haya partidas
    de IE en juego): allí una partida nueva nace sin la secuencia y su moderador la enciende con el botón, hasta
    que la salida de IE-1 se cumpla en staging y el despliegue ponga `CASTLE_IE_SEQ_NEW_GAMES=on`
    (`sequence_db.new_games_on`). En staging, en las pruebas y en local las nuevas nacen con ella.
    Sin `ie_seq` cada gancho vuelve sin hacer nada, y el caso grabado `ie_scripted_3turns.json` se repite
    idéntico. El moderador de una partida en curso la puede encender en una Fase de Acción en la que nadie ha
    pasado todavía.
  - Pruebas: `tests/test_ie_sequence.py` (transiciones y limpieza por frontera, pases consecutivos, guerra,
    carta guardada, CP Chain, Industrialización), `tests/test_ie_impulses.py` (por la API: orden, avisos e
    impedir, moderador, obligatoria, Home Card, menú coherente con la acción, partidas antiguas intactas,
    relojes), `tests/test_ie_audit.py` (el bot de auditoría, `tests/ie_audit.py`, juega tres turnos en «impide»
    sin atascos, fugas ni rechazos incoherentes; con el catálogo real, tres partidas de tres turnos limpias) y el
    caso grabado nuevo `ie_seq_3turns.json` (`make_cases ie --ie-seq`, 247 órdenes; el guion se niega a grabar si el bot encuentra algo).
  - Lecturas que quedan abiertas, con el comportamiento elegido y su interruptor: IE-R19 e IE-R20 (sección 8);
    el tope de 4 CP del CP Chain cuenta la acción entera y solo avisa (IE-R8); una carta de respuesta o de
    combate jugada **por su evento** fuera de turno no es un impulso (por sus CP sí lo es, como cualquier carta); IE-105 sigue sin dejar pasar con ella en la mano, como hoy.
  - El bot encontró con el catálogo real un fallo que **ya existía** y que IE-1 no toca (son partidas sin la
    secuencia también): con New Administration (IE-022) jugada y su segunda elección pendiente, la elección de
    NG de un turno 1, 3 o 5 se toma como esa segunda elección y no cuenta para el turno (hay que robar otra vez);
    y en el turno 1, sin NG en la mano que devolver, no se puede elegir y el turno no avanza. **Arreglado el 22
    de diciembre** (ver «IE-022» más abajo).
  - **Falta**: la salida, dos partidas reales de staging de un turno en «avisa» con los avisos revisados.
    La lista para la mesa está justo abajo.
  - **Lista para las dos partidas de prueba de staging** (la salida de IE-1; 23 de diciembre):
    - *Qué encender.* Una partida nueva de IE en staging: nace con la secuencia, los grupos de reglas en
      «avisa», `ie_auto` completo (`end`, `move`, `war`, `gw`) y la puerta de «Listo» de la Diplomacia. El
      moderador no cambia nada al empezar. La segunda partida, igual, con otro moderador y otros jugadores si es
      posible. Cada partida juega **un turno entero**: Diplomacia, Acción y Fase Final hasta el avance de turno.
    - *Qué mirar durante el turno.*
      1. Diplomacia: el panel muestra la negociación, cada jugador dice «Listo» y los anuncios empiezan en orden
         con todos menos uno listos. Los robos acordados se hacen al cerrar la fase.
      2. La barra de arriba nombra siempre a quien tiene que actuar. Los relojes del moderador (⏱, solo el
         moderador los ve) cargan la espera a esa persona, y el tiempo de negociación aparece al lado.
      3. Fase de Acción: el orden de impulsos, la carta por CP o por evento, los pases y el pase que cierra la fase,
         la Home Card antes del primer impulso, y los menús del mapa (lo que no se puede, plegado con su porqué).
      4. Cada acción deja **una** línea legible en el diario, y ninguna línea ni panel revela una mano ajena.
      5. Fase Final: los Militarismos, sus elecciones (puertos, ejércitos de más, Metternich en el turno 1) y el
         avance del moderador.
    - *Qué reportar* (una nota por partida, con el número de partida):
      1. Cada aviso de la lista de Problemas, marcado como acertado o falso positivo, con la regla que cita.
      2. Cada vez que la barra o los relojes esperaban a quien no tocaba, con la fase y la hora.
      3. Cada rechazo que la mesa no entendió y cada cosa que hubo que hacer a mano, con el porqué.
      4. Cualquier error del servidor (un mensaje «Something went wrong» o una pantalla que no carga).
      5. El tiempo de Diplomacia que mostró el reloj, para la pregunta de los diez minutos (B-8).
    - *Criterio de salida.* Ningún error del servidor, ninguna espera mal atribuida sin explicar, y menos del 5 %
      de falsos positivos por grupo de reglas (sección 12, riesgo 4). Un grupo por encima se apaga en staging hasta
      corregirlo.
  - **Avance del 22 de diciembre de 2026** (agente C, la Diplomacia y los relojes):
    - *La puerta de «Listo» (sección 11, 11.1).* `games/ie/negotiation.py` usa la de TM
      (`games/tm/negotiation.py`) con sus propias claves (`ie_negotiation_gate`, `ie_negotiation`). Solo existe
      en las partidas con la secuencia. Está encendida en las nuevas (`sequence_db.new_game`) y al encender la
      secuencia (si los anuncios ya empezaron, ese turno no se para). La partida de staging que ya tenía la
      secuencia no la tiene, y su moderador la enciende desde el panel de Diplomacia. Las rutas de ese panel
      (`routers/diplomacy.py`: `/negotiation`, `/ready`, el freno de los anuncios) ya sirven a IE. El
      moderador nunca queda frenado. Las potencias sin jugador no cuentan.
    - *Los relojes.* Mientras se negocia, la mesa espera a los jugadores que no han dicho «Listo»; después, a
      quien anuncia. `games/ie/wait_who.py` añade lo que `ie_seq` no ve: una batalla terrestre o naval abierta
      espera al lado al que le toca (la declaración, las pérdidas, la retirada, el avance), no a la potencia del
      impulso de guerra. Una potencia sin jugador (Italia, una menor, un asiento vacío) es del moderador. La Gran
      Guerra detonada y no arrancada (sin «gw» en `ie_auto`) espera al moderador. Los relojes de IE se ven en la
      página para las partidas con la secuencia.
    - *B-8.* Junto a los relojes, el moderador ve el tiempo de negociación del turno y la sugerencia del autor
      (10 minutos), sin cortar nada. Sale de las filas de los relojes y de la línea del diario que cierra la
      negociación; no es estado de la partida.
    - *P11.* `tests/test_ie_properties.py`: bucles con semilla, porque el entorno no tiene `hypothesis`. Cubre
      cero pérdidas, fuerzas vacías, retiradas sin espacio, pérdidas navales, tableros aleatorios con peticiones
      legales e ilegales de jugadores fuera de turno, un lado sin jugador, todos pasan y una guerra con
      presupuesto 0. Ninguna respuesta 500, y las invariantes del bot se cumplen. La prueba encontró que el plan
      de pérdidas navales del servidor podía ser rechazado por la propia comprobación (un acorazado menor antes
      que una escuadra jugadora completa). `naval.auto_plan` ahora busca el primer reparto que la comprobación
      acepta. Si ninguno cumple las dos reglas de 19.6, el plan del servidor deja de exigir la mayoría en
      acorazados y nunca deja de tomar la pérdida (P3; pregunta 109).
    - *9.4, casos grabados por fase.* `make_cases --ie-seq --ie-case war|naval|italy|crisis|gw`:
      `ie_seq_war.json`, `ie_seq_naval.json`, `ie_seq_italy.json`, `ie_seq_crisis.json` y `ie_seq_gw.json`.
      `ie_scripted_3turns.json` y `ie_seq_3turns.json` no cambian y se repiten idénticos.
    - *Pruebas.* `tests/test_ie_diplomacy_clock.py` (la puerta, el moderador, la partida sin puerta y la partida
      sin secuencia intactas, el tiempo de B-8, a quién espera cada etapa) y `tests/test_ie_properties.py`. El
      bot de auditoría juega la puerta, prueba un anuncio antes de tiempo y comprueba a quién espera cada batalla.
      En el navegador, `checkIeReadyGate` y `checkIeClocks` en `e2e/castle/smoke.test.js`. En las pruebas
      (`conftest.py`, variable `CASTLE_IE_READY_GATE=off`) una partida nace sin la puerta, para las pruebas
      que cierran la Diplomacia directamente; `new_game("ie", ie_ready_gate=True)` la deja encendida.
    - *Preguntas abiertas:* 107 a 109 en `docs/CASTLE_IE_PREGUNTAS_MESA.md`.

### IE-2: las acciones de CP en paz que son comprobaciones puras (L)

- **Entra**, como acciones del servidor con sus formularios:
  - reclutamiento (E-1 a E-5) y flotas y reparación (E-8);
  - fuertes (E-9), las EF (D-9, E-10) y el límite de fichas (E-7);
  - colocar y quitar influencia y diplomacia (F-1, F-3 a F-5; la LoC de F-2 llega en IE-3);
  - el MPIT (G-6), alianza con un menor y quitarla (G-9, G-10);
  - las acciones especiales de Austria (G-14);
  - el apilamiento como aviso (D-11, D-13) y las bases navales (D-8).
  - Todo gasta del libro de CP, que desde aquí deja de ser declarado y pasa a ser calculado.
- **Decisiones**: IE-R8, IE-R9, IE-R12 e IE-R13.
- **Pruebas**:
  - por acción, coherencia entre menú y servidor (P1);
  - excepciones de cartas, por carta;
  - el bot juega cartas por CP con acciones reales.
- **Salida**: el bot completa 20 partidas de 3 turnos sin atascos ni aceptar nada ilegal; una partida de
  staging en «avisa».
- **Avance del 22 de diciembre de 2026, parte b: la influencia** (F-1, F-3 a F-5, G-6, G-9, G-10, G-14):
  - `games/ie/influence.py`: diez acciones reales del servidor, cada una con su `why_not` y su `apply` en la
    tabla `ACTIONS` de `actions.py` (P1): colocar influencia (12.5, 12.5.1, 12.5.2) y diplomacia (12.5.3),
    quitar influencia y diplomacia (12.6), el MPIT (12.7: 1 a 4 CP a un marcador de cualquier potencia, en
    cualquier dirección, sin límite por impulso), la alianza con un menor (12.8) y quitarla (12.9: 4 CP, 3 con
    supremacía naval según IE-R13), y las tres acciones especiales de Austria (33.4, impresas en su hoja):
    Grant Rights, Expand Citizenship (un dado, 3 o más, +1 de dificultad por nacionalidad con ciudadanía, −1
    de estabilidad antes de tirar para +2; dado verificable) e Incorporate (control de un menor aliado con una
    nacionalidad con ciudadanía plena).
  - **El libro de CP deja de ser declarado** para estas acciones: cada una gasta del impulso abierto lo que
    cuesta (una línea del libro y una línea del diario, `ie_influence`). Donde el mapa está en uso el menú ya
    no ofrece declarar esos gastos a mano; declararlos avisa. Sin el mapa, las acciones no se pueden y el
    gasto se declara como antes.
  - **IE-R9** aplicado: una colocación por impulso (influencia o diplomacia) y una retirada (influencia o
    diplomacia), en `ie_seq.impulse.once`. **IE-R13** aplicado como propuesta: los puertos del propio menor
    (el espacio de su marcador de alianza primero), una caja naval adyacente donde el jugador activo tenga más
    unidades navales que el aliado del menor; basta un puerto.
  - **La LoC de F-2 no entra** (es IE-3): `influence.loc_problems` es el punto de enganche, marcado, que hoy
    no comprueba nada.
  - El tablero queda exactamente como lo deja `ie-map.js` a mano: `<potencia>_infl` y `<potencia>_dipl` sin
    `face` en su cara delantera y `face: 1` en la de control o aliado; el MPIT en `mpit.<potencia>.<n>` con la
    cara «+10» por encima de 10; los derechos y la ciudadanía en `pd.austria.citizenship.<nacionalidad>`.
  - Nuevo grupo de reglas **`influence`** (apagado, avisa o impide), en «avisa» por defecto. No entra en
    `DEFAULT_RULES`, para que las partidas nuevas guarden lo mismo que antes; `mode()` lo lee como «avisa».
    El moderador lo cambia en el panel de la secuencia. El moderador nunca es rechazado por una regla blanda.
  - La página: `ie-influence.js`. Al pulsar un espacio del mapa, una casilla del MPIT o una nacionalidad de la
    hoja de Austria, su panel lista las acciones de influencia de ese sitio con su coste y, si no se puede, el
    porqué (`GET /ie/place/menu`, el mismo juez que el POST); en «avisa» el aviso se ve. El menú del impulso
    agrupa estas acciones en una fila por tipo con un desplegable de destinos.
  - Pruebas: `tests/test_ie_influence.py` (el tablero como lo deja el mapa, el MPIT y su cara +10, la
    supremacía naval, Austria con su dado y la estabilidad, IE-R9, avisa e impide, el moderador, las reglas de
    12.5 y 12.6 con la Conferencia de Berlín, coherencia menú, panel y servidor, el gasto declarado, partidas
    sin secuencia o sin mapa). El bot de auditoría usa las acciones en «impide» y sondea las rechazadas; el
    caso grabado `ie_seq_3turns.json` se repite idéntico. Navegador: `checkIeInfluence` en `e2e/castle`.
  - **Lecturas mías, a confirmar con la mesa** (marcadas READING en el código):
    1. «África» de 12.5.2 y de la Conferencia de Berlín (no quitar influencia) es el submapa de África.
    2. «La unidad de otro jugador» de 12.6 es cualquier unidad (ejército, EC, EF, naval) de un jugador que no
       sea el que actúa.
    3. La Guerra Civil Americana está en curso mientras haya un marcador de control de la CSA en el mapa; fuera
       de ella, la diplomacia en The South avisa.
    4. Incorporate: marcadores de control austriacos en todos los espacios del menor, y su marcador de aliado
       sale del mapa; las fichas del menor no se tocan. Hungarian Obstinacy no impide Incorporate.
    5. Quitar la alianza propia con 12.9 avisa (la regla habla de la de otro jugador); quitar la propia
       influencia o diplomacia con 12.6 no avisa.
    6. El MPIT: una acción, un marcador; tope físico de 20 (la cara «+10» en la casilla 10).
    7. La supremacía naval cuenta solo las unidades en la caja, del jugador y del aliado (no las de sus
       menores aliados).
    8. Colocar diplomacia en un menor aliado de otro jugador avisa (12.8: un jugador por menor).
  - ~~**Falta**: que el jugador deje de arrastrar estos marcadores a mano con el grupo encendido (5.7; hoy el
    tablero libre sigue para todos); la Unstable Situation (N-3) tras perder estabilidad en Expand Citizenship
    se tira a mano (el diario lo recuerda); los CP gratis del MPIT de la Tercera República (33.3) y de Italia
    (22.2); el Metternich's Legacy (B-7).~~ **Cerrado el 22 de diciembre** (ver el avance de abajo, «los restos
    de la paz»), salvo los CP gratis de Italia (22.2): su texto no está en los datos (pregunta 91). N-3 y B-7 ya
    los hacía IE-6.
- **Avance del 22 de diciembre de 2026** (parte a, **construir**: reclutamiento, flotas, fuertes y EF; la
  influencia, la diplomacia, el MPIT y las alianzas con menores son la parte b, en paralelo):
  - `games/ie/build.py` (nuevo): cuatro acciones reales del servidor, registradas en `actions.ACTIONS` con un
    solo validador cada una (P1), que cambian el mapa y gastan del libro de CP (ya **calculado**: la línea del
    libro la escribe el servidor con el coste de la tabla 12.1):
    - `recruit`: un ejército (1 CP por paso; lleno, 2) en una clave territorial propia y controlada; un paso de
      vuelta sobre un ejército reducido; un ejército de reserva a la casilla de reserva; un Cuerpo de Élite (2 CP)
      con un ejército propio (E-1 a E-5). La ficha la elige el servidor: el número más bajo libre del tipo que pide
      el espacio (indios en India y Bengala, árabes en las claves árabes, el 1.er ejército británico primero).
    - `fleet`: escuadra (2 CP; reducida, 1) o dreadnought (3; reducido, 2) en una clave territorial propia con
      puerto del mapa principal; reparación (1 CP) en un puerto propio, nunca en una casilla naval (E-8).
    - `fort`: nivel 1 o 2 (1 o 2 CP) solo donde el jugador **controla** (IE-R12), en el mapa principal, uno por
      espacio, tres por jugador; mejora de 1 a 2 (+1 CP); el nivel 3, solo por Impregnable, a mano (E-9).
    - `ef`: construir (2 CP) o mover (1 CP, sin LoC) a un espacio propio o de un menor aliado, o a uno sin control
      con influencia propia (D-9); reconstruir la EF colonial de élite en una clave colonial controlada y los
      zuavos en Argelia (1 CP, E-10).
    - Con todas: el límite de fichas (E-7: sin ficha en la reserva es **duro**, también para el moderador; las
      fichas de Naval Arms Race y el tope alemán de 2, aviso), el apilamiento (D-11, D-13) y las bases navales
      (D-8) como avisos, la mano de obra (E-2) y las reservas (E-3).
  - Un grupo de reglas nuevo, `build` (apagado, avisa o impide; «avisa» por defecto), en `sequence.GROUPS`. El
    gasto por encima de los CP del impulso y los límites del CP Chain siguen siendo del grupo `cp`; IE-R8 sigue
    solo avisando. Sin impulso propio abierto es duro. El moderador nunca recibe un rechazo blando.
  - El control y la tierra hasta la capital se leen con un ayudante local (los marcadores de control, como
    `ie-map.js`, y `ie_tracks.land_reach`), hasta que IE-3 (`relations.py`, `loc.py`) lo sustituya. **La LoC del
    Cuerpo de Élite no se comprueba** hasta entonces.
  - El mapa, a la manera de TM: `GET /ie/place-options?place=` da, para un espacio, una casilla naval o la
    casilla de reserva, todo lo que la potencia podría construir allí con su coste y, si no puede, por qué (el
    mismo veredicto que el POST). `ie-build.js` (nuevo) lo pinta en el panel del espacio de `ie-map.js` (un
    hueco y una llamada); un clic lo hace: la ficha aparece en el mapa exactamente como puesta a mano
    (`{kind:'piece', type, space, face?}`, cara 1 si reducida), se gastan los CP y queda una línea
    en el diario (`ie_recruit`, `ie_fleet`, `ie_fort` o `ie_ef`). El menú del impulso (`ie-impulse.js`) ofrece lo mismo agrupado por acción, con
    un desplegable de qué y dónde.
  - El menú ya no ofrece **declarar** reclutamiento, flota, fuerte ni EF (son acciones propias); el POST
    `spend` con esas acciones se sigue aceptando igual, así que `ie_seq_3turns.json` se repite idéntico.
  - Pruebas: `tests/test_ie_build.py` (11: reclutar desde el mapa con la ficha igual que a mano, el libro y una
    línea de diario; menú, panel y POST con el mismo porqué en «impide»; avisa, impide, apagado y el moderador;
    sin impulso; fuertes e IE-R12; flotas y reparación; límite de fichas y NAR; apilamiento y bases navales;
    reservas y CE; EF, movimiento y zuavos; partida sin secuencia intacta). El bot de auditoría construye (desde el
    menú o desde el panel de un espacio, con `build` en «impide»), prueba que lo rechazado sigue rechazado con el
    mismo porqué y vigila que ninguna ficha supere el límite de la mezcla; con el catálogo real, tres partidas de
    tres turnos limpias. Una comprobación en el navegador (`e2e/castle/smoke.test.js`): clic en Berlín, reclutar,
    la ficha y los CP por la API.
  - **Preguntas abiertas** (con la lectura elegida, siempre blanda):
    - ¿el Reclutamiento tiene un tope por acción? Hoy cada ejército, paso o CE es una acción con su línea;
    - la EF se **construye** donde se puede **mover** (12.10 solo describe el destino del movimiento);
    - Naval Arms Race: el descuento de 1 CP es solo para quien la jugó (la segunda potencia que elige no se
      registra: paga entero, se corrige a mano) y nunca baja de 1 CP;
    - la EF colonial de élite: CASTLE no sabe si estuvo en juego; se reconstruye desde la reserva;
    - las reservas del OT se cuentan con su mano de obra turca (las árabes no se distinguen);
    - el ejército de la Commonwealth: solo se avisa de que es de la GG, no de dónde se levanta;
    - las claves de unificación alemana cuentan como «propias» de Alemania cuando las controla.

### IE-3: relaciones, control, LoC y desplazamiento (L, puro)

- **Entra**:
  - `relations`, `control` y `loc` (K-1 a K-3, K-5, K-7, K-11);
  - el desplazamiento de 5.7, automático con elección cuando la hay (D-14), y el de LoC rota en paz (D-15);
  - la LoC de la influencia (F-2);
  - la dominación de Flashpoints calculada (K-7), si hay umbrales.
- **Decisiones**: IE-R10, IE-R28 e IE-R29.
- **Pruebas**: las tablas por pares (P5); la LoC en tableros diseñados a mano; los ejemplos del reglamento.
- **Salida**: cero discrepancias entre la LoC del servidor y la que trazan a mano dos jugadores de IE en 10
  posiciones reales de staging.
- **Avance del 22 de diciembre de 2026** (lo que entra, en funciones puras con sus pruebas; falta la salida en
  staging y que la mesa conteste las lecturas abiertas):
  - `games/ie/control.py`: el control de cada espacio como lo leen ya la página y `hand_sizes` (colores y
    marcadores, 4.7 y 4.7.1), con tres añadidos: Sinaí y el Gran Mar de Arena siguen a Egipto, Bengasi a Trípoli
    y los Dardanelos a Estambul (K-11, 3.4.4, 3.4.1); las menores italianas pasan a ser Italia al unificarse; y
    un marcador de independencia nombra a la potencia (Serbia), no al pueblo («serbian»). Distingue el control
    «diplomático» (`owner`) del control «para todo lo demás» (`controller`): nadie controla un espacio con
    rebeldes o un marcador de WoI (4.7, 21.1), ni un espacio controlado con un marcador de pacificación (12.11:
    «debe pacificarse para contar como controlado a todos los demás efectos»). La ocupación de 15.3 sale de los
    marcadores «occupied». La dominación de los Flashpoints (K-7) con los umbrales de `tables.FLASHPOINTS`: los
    espacios de las menores aliadas cuentan (3.3, 4.7.3), un empate no da a nadie (3.3.2), el de Italia
    desaparece con la unificación (3.3.3) y el de Suez es de quien controla Egipto, o de quien está aliado con
    Egipto. `flashpoint_moves` dice dónde debería estar cada marcador; nada lo mueve todavía. Con el despliegue
    impreso el cálculo coincide con los marcadores (los Balcanes del otomano; el Cáucaso no es de Rusia porque
    Daguestán empieza con pacificación).
  - `games/ie/relations.py`: una sola función, `Relations.relation(a, b)` → amigo, enemigo, neutral o él mismo
    (P5). En paz solo son amigos un jugador y sus menores aliadas (y dos menores del mismo aliado); una alianza
    del track no hace amigos en paz (4.9.4 habla de guerra y GW). En guerra, los dos bandos, y las menores
    aliadas de cada beligerante luchan en su bando; quien no está en la guerra es neutral para los que sí. En
    la GW, la TA contra la TE según el track (alineados y comprometidos por igual), la caja Neutral fuera e Italia
    con su marcador. Los rebeldes, enemigos de todos, salvo en una guerra de liberación los de los espacios que
    se liberan (13.1.1, 21.2), y siempre en la GW (21.5). EE. UU. y la CSA, enemigos mientras la CSA tiene la
    South. `space_relation` aplica 4.9.4 a los espacios (controlados u ocupados), `war_barred` las barreras de
    8.1.2, 13.4 y 13.5 (truces) a una declaración de guerra. Las guerras salen de `ie_seq.war`: hoy solo trae el
    atacante, así que **una guerra sin bandos cuenta como ninguna** (`unsided`) hasta que IE-5 escriba
    `sides` (`{"attacker": [...], "defender": [...]}`, o `defender`, con `aim` y `targets` para la liberación).
  - `games/ie/loc.py`: la LoC de 5.6 (K-1, K-2) como un recorrido por conexiones terrestres y cajas navales
    desde las fuentes de suministro; en paz por espacios propios (para la influencia, también por los de las
    menores aliadas, 12.5.1), en guerra por espacios amigos, nunca por neutrales ni no controlados; las cajas
    siempre, salvo en guerra con unidades enemigas; el paso Mar Negro–Mediterráneo Oriental por el espacio de
    los Dardanelos y el de Suez solo construido el canal. Fuentes: cada llave propia que traza a otra llave
    propia; las de una menor, cada llave propia y las de su jugador aliado (5.6.1); Italia unificada como un
    jugador. Encima: `broken` (las pilas con LoC rota, base de K-3 en IE-5), `displacement` y
    `land_destinations` / `naval_destinations` (5.7, D-14: el espacio amigo controlado con LoC más cercano,
    con la elección cuando hay empate; los ejércitos nunca a una base naval; sin destino, nada se mueve y lo
    decide el moderador, P3), `peace_displacements` (D-15, 5.6.3 y 21.1: los ejércitos de LoC rota en paz, con
    sus EC), `port_destinations` (20.4, IE-R29), `blockaded` (17.1) y `apply`, que mueve una propuesta en una
    copia de los marcadores. **La aplicación en la base no entra**: nada mueve fichas solo todavía.
  - Para IE-2b (la acción de influencia, F-2): `loc.influence_ok(gv, power, space)` → `(True, cómo)` o
    `(False, por qué)`, solo la mitad de LoC de 12.5.1; para un menú, `loc.influence_spaces(gv, power)`.
  - Lectura pública: `GET /games/{id}/ie/loc?power=` (los Flashpoints; con `power`, sus fuentes, los espacios y
    cajas de su LoC, sus pilas rotas, lo que desplazaría en paz y dónde puede poner influencia). El bot de
    auditoría la consulta cada turno.
  - Lecturas con interruptor (`loc.READINGS`; una partida puede cambiarlas en `ie_rules["loc"]`), **ninguna
    firmada**, para la mesa:
    - IE-R10: influencia por LoC completa, cajas navales incluidas (la propuesta); apagado, solo por tierra.
    - IE-R28: las llaves de origen coloniales (India, Canadá...) son fuentes, porque son llaves de origen aunque
      no territoriales (la lectura literal); y un jugador con una sola llave de origen no tiene fuente (literal:
      «a al menos otra»). Los dos son interruptores.
    - IE-R29 (20.4): el «puerto amigo más cercano» en paz es uno propio o uno no controlado con influencia
      propia (20.4 lo dice); el de una menor aliada, solo con el interruptor.
    - Nueva: ¿el espacio de la propia unidad cuenta en la cadena? Se lee que no («free»): un ejército que pacifica
      un espacio no controlado con su influencia (12.11) no tiene la LoC rota. «strict» lo exige.
    - Nueva: ¿la LoC cruza los Dardanelos sin controlarlos (el permiso de 3.4.1 es para mover)? Se lee que no;
      «open» lo permite. Y Suez: en guerra, cerrado si un enemigo tiene Egipto; la negativa del dueño en paz no
      se modela. Dinamarca (3.4.2) no cierra la LoC.
    - Nueva: el «más cercano» de 5.7 se cuenta en conexiones por todo el mapa (tierra, puerto–caja, caja–caja),
      sea de quien sea lo de en medio.
    - Nueva: las menores aliadas de un beligerante entran en su guerra; una menor solo con marcador de
      diplomacia queda neutral.
  - Pruebas: `tests/test_ie_control.py` (los ejemplos de 4.7.1 y 4.7.3, la nota de 21.1, K-11, la
    pacificación, la ocupación, las unificaciones y los Flashpoints, el despliegue impreso incluido),
    `tests/test_ie_relations.py` (las tablas por pares en paz, en guerra y en la GW, simétricas; la liberación;
    la guerra civil americana; las barreras de declarar), `tests/test_ie_loc.py` (tableros dibujados a mano,
    cada lectura en sus dos sentidos, y el tablero impreso: conexo, todo ejército con LoC en el despliegue,
    ningún jugador bloqueado) y `tests/test_ie_loc_route.py`.

### IE-4: movimiento en paz y pacificación (L)

- **Entra**:
  - movimiento a espacios propios o con influencia propia (D-1);
  - el redespliegue (D-2) y el movimiento naval con sus NMP (D-3);
  - las entradas restringidas: Atlántico Sur, Índico, Dardanelos, Suez y Dinamarca, con sus permisos (D-4 a D-7,
    como el permiso de paso de los estrechos en TM);
  - el sobreapilamiento (D-12) y los rebeldes que detienen (D-16);
  - la pacificación con su tirada y su marcador (F-6).
- **Decisiones**: IE-R11.
- **Salida**: como IE-2, con el movimiento en «avisa» durante al menos dos partidas reales.
- **Avance del 22 de diciembre de 2026** (todo lo que entra, en código y pruebas; falta la salida en staging):
  - `games/ie/move.py` (nuevo): tres acciones reales del servidor, registradas en `actions.ACTIONS` con un solo
    validador cada una (P1), que mueven las fichas y gastan del libro de CP (líneas `redeploy`, `naval_move` y
    `pacification`, ya **calculadas**):
    - `redeploy` (12.15, D-2): las unidades de tierra elegidas de un espacio a otro, a cualquier distancia por
      tierra a través de espacios propios o sin control con influencia propia (D-1, 4.9.1), nunca por el de un
      menor aliado en paz; un espacio con rebeldes detiene el movimiento (puede ser el destino, no un paso; D-16).
      Los CE, las EF coloniales de élite y los zuavos pueden ir también por mar, a reunirse con un ejército amigo.
      Sin ninguna ruta terrestre (una isla) es **duro**.
    - `naval_move` (12.3, D-3): las unidades navales elegidas y **una** de tierra, con 1 NMP: salir de un puerto
      cuesta 1; las aguas europeas, 1 por cualquier distancia (salida del puerto incluida, 1.1); entrar o salir de una casilla no europea, 1 por
      casilla; entrar a un puerto, 0. Las entradas restringidas (D-4) salen de las conexiones del tablero: el
      Atlántico Sur desde el Atlántico Norte o el Mediterráneo Occidental, el Índico desde el Mediterráneo
      Oriental solo por Suez construido (si no, **duro**).
    - `pacify` (12.11, F-6): 1 CP, con un ejército o una EF propia en el espacio; tirada verificable
      `dice(2, why="IE 12.11 pacification of …")` (se ve en la bandeja de dados) + el marcador (+1 con una unidad
      naval propia en una casilla adyacente, +1 con la EF colonial de élite o los zuavos) contra 10 (11 los Bóers,
      12 el Cementerio de Imperios). Éxito: se quitan el marcador y la ficha de Bóers/Cementerio, y la influencia
      propia pasa a su cara de control (una nueva si no había). Fallo: el marcador sube 1 (tope 6). Una vez por
      espacio y por impulso.
    - El marcador de pacificación: se pone a 0 (2 en una base naval) cuando unidades de tierra entran a un espacio
      sin control que no lo tiene, y se quita cuando sale la última; también al construir, mover o reconstruir una
      EF (`build.py` llama al mismo ayudante).
    - El apilamiento (D-11/D-12, reutiliza `build.stacking_problems`), los puertos (D-13), las bases navales
      (D-8), el CE que acaba sin ejército o queda solo (D-10) y el ejército sin LoC al llegar (5.6.3, con
      `loc.py`) son avisos.
  - `games/ie/passage.py` (nuevo), a la manera del permiso de paso de TM: el **Dardanelos** se pide al que
    controla Estambul (3.4.1), que concede o niega; la concesión vale para el turno. **Suez** (3.4.3) y los
    **estrechos daneses** (3.4.2) están abiertos salvo que su dueño los niegue a una potencia; la negativa sigue
    hasta que la levanta (o el dueño cambia); la danesa solo muerde mientras Dinamarca está en guerra. Rutas:
    `GET/POST /games/{id}/ie/passage` (`ask`, `answer`, `withdraw`, `deny`, `lift`), una línea `ie_passage`
    cada una.
  - Un grupo de reglas nuevo, `move` (apagado, avisa o impide; «avisa» por defecto), en `sequence.GROUPS`. Duro:
    la unidad no está ahí, el lugar no es del tablero, Suez sin construir, sin ruta terrestre. El moderador nunca
    recibe un rechazo blando y conserva el arrastre libre de todas las fichas.
  - **Una acción, muchas pilas**: el redespliegue mueve «todas las unidades de tierra» y el movimiento naval da
    1 NMP a todas las navales, así que la pila siguiente movida justo después, en el mismo impulso, entra en la
    misma acción sin más CP, salvo que una de sus unidades ya se haya movido en ella (o, en el mar, la única
    unidad de tierra ya esté usada): entonces es una acción nueva, 1 CP. Cualquier otra acción en medio la cierra.
  - Donde el mapa está en uso, el menú del impulso ya no ofrece declarar `redeploy`, `naval_move` ni
    `pacification` (se siguen aceptando, para que las partidas grabadas se reproduzcan igual).
  - El mapa, a la manera de TM: `GET /ie/move/place?place=` da las unidades propias del lugar, los modos y la
    pacificación con su veredicto; `GET /ie/move/targets?kind=&from=&picks=&to=` da cada destino con el
    veredicto del POST y su coste. `ie-move.js` (nuevo) lo pinta en el panel del espacio (un hueco, una llamada
    y una línea en el clic de `ie-map.js`): se marcan las unidades, «Redeploy» o «Naval move», los destinos se
    iluminan; un clic en uno pide una sola confirmación (gasta CP y no se deshace) y mueve; un lugar no
    iluminado se rechaza **antes** de enviar nada, con la razón. Encima del mapa, un cuadro «Straits and canals»
    con las peticiones y negativas. El diario: `ie_move`, `ie_pacify` (Resumen) e `ie_passage`.
  - Pruebas: `tests/test_ie_move.py` (tablas de legalidad, NMP, rebeldes, aliados, apilamiento y CE, permisos
    del Dardanelos, Suez y Dinamarca, P1 entre destinos y POST, avisa/impide/apagado, moderador, la tirada en la
    bandeja, el marcador que entra y sale, una partida sin secuencia intacta); el bot de auditoría redespliega,
    mueve por mar, prueba destinos rechazados (misma razón) y pacifica, sin hallazgos; la prueba de navegador
    `checkIeMove` (rota una vez a propósito para verla fallar).
  - **Lecturas tomadas (por confirmar; las de los NMP y la unidad de tierra en el mar, resueltas por el reglamento 1.1)**: los NMP se suman tal cual (salir del puerto y una travesía europea
    son 2: una flota en puerto llega a su casilla y los puertos de esa casilla); entrar a un puerto termina el
    movimiento (si no, los dos puertos de Egipto serían un canal propio que esquiva una negativa de Suez); a un
    espacio con rebeldes se entra si es propio o sin control, nunca de otra potencia; el permiso del Dardanelos
    dura el turno; la negativa de Suez sigue hasta levantarla; la unidad de tierra puede acabar en una casilla
    naval (no se comprueba); pacificar sin influencia propia avisa; con rebeldes presentes avisa (12.12.1).
  - **Abierto**: IE-R11 (pacificar donde otro jugador tiene influencia: sigue sin propuesta; avisa y, en el
    éxito, la influencia del otro se queda, para la mesa); Continental Focus/Power (2 CP por pacificación),
    Rapid Deployment y Joint Naval Ops del Reino Unido, Divide and Conquer, Quagmire e Indian Ocean Arms Trade,
    a mano; las guerras con bandos (para Dinamarca en guerra y el movimiento en guerra) llegan con IE-5.

### IE-5: la guerra (XL, en tres partes)

- **5a. Declaración y preparación**:
  - declarar con las restricciones de 12.17.1 (H-1, H-2);
  - objetivo y metas (H-3 a H-9);
  - pedir ayuda y aliados (H-10, H-13, H-14);
  - rendición inicial y carta del defensor (H-11, H-12);
  - desplazamientos de alianza (G-3, G-4, G-5);
  - iniciativa y presupuestos (H-15, H-16);
  - las penalizaciones por negarse (G-11, G-12).
- **5b. Maniobra**:
  - las acciones de guerra (H-17 a H-29): marchar, ferrocarril, desplegar la reserva, movimiento naval con su
    parada, batalla (con los módulos de batalla que ya existen), operaciones navales conjuntas;
  - la batalla naval que **empieza sola** al entrar en una caja con enemigos (J-10), y la 19.11 (J-9);
  - la acción extra de la victoria decisiva (I-13);
  - rebeldes y enemigo en el mismo espacio (I-16);
  - asalto anfibio (I-18, I-19);
  - el fuerte de Estambul en los Dardanelos (I-20);
  - el fin de la guerra (H-30, H-31).
- **5c. Paz**:
  - tipos de victoria y opciones de tratado (H-32 a H-39);
  - desmovilización y bloqueo (H-40, H-41);
  - las características nacionales de fin de guerra (H-42, H-43, N-4);
  - el intercambio de treguas (G-13).
- **Decisiones**: IE-R1 a IE-R6, IE-R17, IE-R19, IE-R23 a IE-R27 e IE-R34 a IE-R36.
- **Pruebas**:
  - la máquina de guerra, paso a paso;
  - el bot declara guerras y las lleva hasta la paz;
  - casos grabados con una guerra terrestre, una naval y una con Italia;
  - el ejemplo del asalto anfibio.
- **Salida**: tres guerras reales de staging completas sin intervención «a mano» del moderador, salvo las
  previstas.
- **Avance del 22 de diciembre de 2026** (5b, la maniobra; falta unirla con 5a y 5c y la salida en staging):
  - **Qué entró.** Con la guerra en `ie_seq["war"]` y su etapa `"maneuver"` (el contrato con 5a: `initiative`,
    `turn_of`, `budget`, `passed`; 5b añade `impulse`, `knocked_out`, `jno`, `offer` y escribe `result` y la etapa
    `"ended"`), cada potencia, en el orden de iniciativa, toma una acción de guerra por 1 PC de su presupuesto de
    guerra (15.0, H-17) o pasa (sólo con presupuesto de 2 o menos); quien no tiene presupuesto pasa sola y, si
    todas pasan seguidas, la guerra termina. Las acciones son acciones reales del servidor (`POST /ie/action`), con
    su validador (P1) y una línea de diario cada una: `war_march` (15.2.4, H-23: dos espacios por conexiones
    despejadas o uno por difíciles o severas; nunca a unidades enemigas, a un fuerte enemigo ni a un espacio
    neutral; los rebeldes detienen; las menores aliadas mueven con la potencia, H-27; ocupación al terminar sola en
    un espacio enemigo, H-26), `war_rail` (15.2.5, H-24: la mitad de la industria redondeada hacia arriba, Italia
    cuenta 1; sólo por espacios amigos; nunca por conexión severa; un CE con su ejército no cuenta; varias pilas en
    la misma acción hasta agotarla), `war_deploy` (15.2.3, H-22: de la caja de reserva a un espacio propio,
    controlado u ocupado, del mapa principal con LdC sólo por tierra; entre 1 y 3), `war_naval` (15.2.1, H-20: el
    movimiento naval de IE-4 que se detiene al entrar en una caja con enemigos; una base naval enemiga vacía se ocupa,
    sus FE solas se eliminan, y los barcos siguen a una caja adyacente), `war_battle` (15.2.6, H-25, con la batalla
    terrestre que ya existía: desde un espacio adyacente, contra rebeldes en el mismo espacio, o asalto anfibio
    desde una caja, I-18, con −1 al atacante y a lo más 2 ejércitos; en un puerto vacío los ejércitos simplemente
    desembarcan y ocupan; desde el Mediterráneo Oriental a Estambul se rechaza: primero los Dardanelos, I-19; el
    fuerte de Estambul cuenta en los Dardanelos mientras el Imperio Otomano controla ambos, I-20; con rebeldes y
    enemigo en el espacio se combate primero al enemigo y no hay ocupación mientras queden rebeldes hostiles, I-16),
    `war_jno` (15.2.2, H-21), `war_pass`, `war_done` (termina la acción en curso) y `war_end` (15.5, 15.6, H-30,
    H-31: capital de un beligerante principal ocupada, todos pasaron, rendición, paz negociada o blanca ofrecida por
    un beligerante principal y aceptada por el otro; escribe `war["result"]` con el ganador, los espacios ocupados,
    los noqueados y los PC perdidos de los marcadores de operaciones conjuntas). La victoria decisiva del atacante
    deja a las unidades que avanzaron una batalla gratis o un espacio más (I-13), una vez por impulso. Una batalla
    cancelada antes de los dados no gasta el impulso. La capital ocupada de un jugador no principal lo deja fuera
    de la guerra (H-31) y sus aliados en su territorio se desplazan (5.7) cuando hay un solo destino.
  - **Lo automático** (detrás de `SEQ.auto(gv, "war")`): la batalla naval que empieza al entrar en una caja con
    enemigos o con puertos que pueden interceptar (J-10), los barcos enemigos desplazados de un puerto al que se
    marcha, que atacan en la caja sin poder evitar la batalla (J-9), y el fin de la guerra por capital o por pases.
    Sin `"war"` en `ie_auto` las acciones funcionan igual y el diario dice qué toca hacer en la mesa (la batalla, el
    desplazamiento, `war_end`). Las partidas sin secuencia, y las guerras que no están en su maniobra (la guerra de
    IE-1, «a mano»), no cambian.
  - **Reglas**: grupo nuevo `"war"` (off / warn / enforce, «warn» por defecto, fuera de `DEFAULT_RULES`). Duras: no
    hay guerra en maniobra, una batalla se está resolviendo, no es una potencia de la guerra, las unidades no están.
    Al moderador nunca se le rechaza una regla blanda.
  - **Archivos**: `backend/app/castle/games/ie/war_moves.py` (todo lo de la maniobra), `routers/ie_war_moves.py`
    (`GET /ie/war`, `/ie/war/place`, `/ie/war/targets`, sólo lectura), `frontend/castle/static/js/ie-war-moves.js`
    (en el panel del lugar: estado de la guerra, marchar, ferrocarril, movimiento naval con los destinos iluminados
    desde el servidor, las batallas desde ahí y la reserva). Cambios pequeños en archivos compartidos: `sequence.py`
    (grupo `"war"` y a quién se espera en la maniobra), `actions.py` (las acciones y el menú), `deck_engine.py`
    (`ie_land_battle_start(..., war=...)`, el −1 anfibio, el fuerte de Estambul, la defensa sin rebeldes y el aviso
    al terminar o cancelar), `naval_db.start(..., no_avoid=...)`, `main.py`, `ie-map.js`, `castle-api.js`,
    `castle-app.js`, `ie-journal.js`, `ie-impulse.js`; `e2e/castle/serve.py` siembra una partida con la guerra en
    maniobra.
  - **Pruebas**: `tests/test_ie_war_moves.py` (27: cada acción, los destinos del mapa contra el POST, warn / enforce /
    moderador, J-9, J-10, I-13, I-16, I-18 a I-20, H-30, H-31, la partida sin `"war"` automático, la partida sin
    secuencia, los dados con «IE»); el bot de auditoría juega una guerra en maniobra hasta el final (`war_only`) y
    prueba lo que el mapa rechaza; una revisión de humo del navegador marcha desde el mapa.
  - **Lecturas blandas y preguntas abiertas** (marcadas READING en el código):
    - las operaciones navales conjuntas: sólo se lleva la cuenta del marcador (1 PC) y la operación la juega la
      mesa; el catálogo no da la mecánica;
    - la rendición se acepta como se hace («el defensor puede rechazar» no dice qué se rechaza);
    - los impulsos de Italia los toma el beligerante principal de su lado (IE-R2 sigue abierta);
    - pasar con presupuesto alto sin acción legal (IE-R24); atravesar un espacio enemigo vacío no lo ocupa y las
      unidades de un espacio marchan juntas a un mismo lugar (IE-R25);
    - las conexiones entre mapas y el Transiberiano cuentan como lentas para marchar; el ferrocarril no va por las
      de entre mapas y sí por el Transiberiano;
    - un espacio sin control se entra con influencia propia o rebelión, como en paz; si no, es neutral;
    - los barcos desplazados (J-9) van a la primera caja del puerto;
    - «las unidades que avanzaron» (I-13) son las del atacante en el espacio tras la batalla;
    - 5a debe llamar `war_moves.maneuver_begins` al poner la etapa `"maneuver"` (H-18: la primera batalla naval
      donde ya hay barcos enemigos en la misma caja; el despliegue rápido británico queda a la mesa);
    - los marcadores del presupuesto de guerra del tablero no se mueven; los botones libres de batalla del panel
      siguen sin gastar el presupuesto; las pérdidas por LdC rota en guerra (K-3) no están.
- **Avance del 22 de diciembre de 2026** (partes **5a** y **5c**: la declaración, la preparación y la paz; la
  maniobra, 5b, va aparte; todo en código y pruebas, solo en partidas con `ie_seq`; falta la salida en staging):
  - `games/ie/war.py` (nuevo, puro) y `games/ie/war_db.py` (nuevo, la base de datos). La guerra vive en
    `ie_seq["war"]` con la forma acordada con 5b: `attacker`, `n`, `id`, `defender`, `aim`, `targets`,
    `beneficiary`, `stage` (`declared` → `preparation` → `maneuver` → `ended` → `peace` → `over`), `step`,
    `primary`, `sides`, `cards`, `initiative`, `turn_of`, `budget`, `passed`, `att_spaces` (lo que el atacante
    controlaba al declarar, para la victoria defensiva) y `result`. `war.current(gv)` la lee; `war.staged(w)`
    dice si la lleva el servidor. Al llegar a `over` se archiva un resumen en `ie_seq["wars_done"]` y se cierra
    con el `war_over` de siempre (IE-R19: sigue la potencia después del atacante). `war_moves.current` (5b) es el
    mismo `war.current`, una sola fuente.
  - **Declarar** (H-1 a H-9, G-1, G-13): una acción nueva, `war_declare` (`defender`, `aim`, `targets`,
    `beneficiary`), con un solo validador para el panel y el POST (P1). Gasta los CP que le quedan al impulso como
    la línea `declare_war` del libro (IE-1); una guerra ya declarada solo en el libro la completa su atacante sin
    gastar otra vez. Comprueba: la Tensión Mundial 3 o más, los Estados Unidos y los Confederados (12.17.1), la
    misma alianza, los menores propios y de la alianza y las treguas (`relations.war_barred`, 13.4, 13.5); el
    objetivo y una o dos metas: liberación (del bando defensor, en rebelión o casa original del atacante, nunca un
    espacio de casa doble), unificación (Alemania: espacios alemanes; Austria-Hungría: nacionalidades con
    ciudadanía plena), conquista (una clave como mucho, nunca capital ni subcapital) y la unificación italiana
    (13.2.1: con marcador propio de diplomacia o de aliado en Cerdeña-Piamonte o las Dos Sicilias, que es la
    beneficiaria y entra en el bando atacante). La conquista sube la Tensión 1 y cuesta tanta estabilidad como
    la Tensión nueva (13.3; la Crisis al llegar a 5 es a mano). Pone un marcador de objetivo en cada meta.
    Grupo de reglas nuevo `war` («avisa» por defecto, **no** está en `DEFAULT_RULES`); duro: el defensor o el
    objetivo desconocidos, una meta fuera del mapa, otra guerra en curso.
  - **Las decisiones** son elecciones del patrón de IE-6 (`what: "choice"`, ids `war<n>.<k>.<tipo>`), que se
    contestan con `end_choice` (end_db las pasa a war_db); las que llevan carta dicen `card: true` y la respuesta
    lleva `card` (el id de una carta de la mano del que elige, que sale de la mano boca arriba; nunca un evento
    obligatorio). `war_defend` (el jugador atacado: pelear con carta o rendirse; el aliado del menor atacado:
    defenderlo o abandonarlo), `war_aid` (13.4.2: primero el que tiene el marcador de diplomacia, luego la tabla
    de alianzas de menores, con tirada entre los dos de una casilla; fuera el atacante, su alianza, quien tiene
    tregua con él y quien no juega), `war_call` y `war_join` (14.0: el primario llama a cada miembro de su
    alianza y a Italia), `war_shift` (8.2, los dos neutrales), `war_victory` (el moderador, cuando el mapa da
    las dos victorias), `war_treaty`, `war_confed` (33.1) y `war_blockade` (17.1). Los desplazamientos de la
    paz usan el tipo `displace` de IE-6.
  - **Penalizaciones** (G-11, G-12): abandonar al menor, −1 de estabilidad y un paso en la pista de alianzas
    lejos del atacante; negarse a la llamada, alineado +5 de influencia neutral, comprometido −1 de estabilidad y
    +10; nada con tregua (y entonces la elección solo ofrece negarse). Para Italia, cada negativa a ayudarla le
    da +10 de influencia neutral (13.4.1).
  - **Iniciativa y presupuestos** (H-15, H-16): por CP de la carta, de mayor a menor (IE-R23); en empate
    Alemania primero, luego la industria mayor, luego un dado; Italia siempre la última. Presupuesto: CP de la
    carta + industria; Italia 2; Francia del Segundo Imperio +1. Con eso la guerra pasa a `maneuver` con
    `turn_of` = el primero de la iniciativa y `passed = []`, y la espera de la mesa dice «turno de guerra de …».
  - **La paz** (5c), desde `ended`: la victoria sale de `result` (`by`: `surrender`, `capital`, `passes`,
    `white`, `negotiated`; o `type` y `winner` tal cual); con `passes`, normal si el bando atacante ocupa todas
    las metas (IE-R4), defensiva si el defensor ocupa un espacio de `att_spaces` o bloquea al atacante; las dos,
    elige el moderador. Mayor 2 opciones (+1/−1 de estabilidad entre jugadores, 16.1.1), normal y defensiva 1,
    blanca 0. Opciones: cesión territorial (obligatoria en liberación y unificación italiana; todas las metas,
    IE-R6), realineamiento, reparaciones (solo el atacante, IE-R3; con un espacio de casa del perdedor ocupado),
    defensa justa (solo el defensor), cesión colonial; cada tipo una vez. Dos opciones contra el primario:
    condiciones duras (8.3). Francia perdedora: Tercera República (IE-R36). La Segunda Roma (33.5) y la Confederación
    Alemana (33.1). Desmovilización: bloqueo, las reservas marcadas `reserve` vuelven a casa, fuera los marcadores
    de ocupación, de objetivo y de operación naval conjunta, desplazamientos; el redespliegue y el movimiento
    naval gratis, a mano. Treguas entre los dos bandos (2 turnos, 1 tras una paz blanca; aviso si se acaban).
  - **Partidas ya empezadas**: todo lo automático va detrás de `SEQ.auto(gv, "war")`. Una partida sin `war` en
    `ie_auto` (la de staging) no ve ningún cambio solo: declara como antes desde el libro y su guerra se juega a
    mano; si se usa el panel, cada paso espera a que el moderador pulse «Carry the war on» (`war_step`). Con
    `war` en `ie_auto`, el menú ya no ofrece la línea `declare_war` (se sigue aceptando). `war_over` sigue siendo la
    salida a mano del moderador (archiva la guerra como `by_hand` y quita sus elecciones).
  - **La unión con 5b**: al entrar en `maneuver`, war_db llama a `war_moves.maneuver_begins` (15.1, H-18). La
    maniobra es de 5b (`war_step` la rechaza ahí; el moderador la termina con `war_end`). Tras cada acción de guerra
    de 5b (`actions.py` las envuelve), si la guerra quedó en `ended` la paz sigue sola con `war` en `ie_auto`; sin
    él, el moderador pulsa «Carry the war on». La paz lee el `result` de 5b (`how`, `by`, `winner`, `knocked_out`).
    Las pruebas de 5b que miraban la etapa `ended` aceptan ahora `ended`, `peace` u `over`.
  - Interfaz: `ie-war.js` (nuevo), dentro del panel de la secuencia: la guerra (bandos, etapa, cartas, iniciativa
    y presupuestos, victoria), las decisiones con sus respuestas completas del servidor (las cartas solo las ve
    su dueño y el moderador, P13) y el formulario de declarar (defensor, objetivo y metas con el veredicto de
    `GET /ie/war/declare-targets`). Rutas: `GET /games/{id}/ie/war/panel` y
    `GET /games/{id}/ie/war/declare-targets` (`routers/ie_war.py`; `GET /ie/war` y `/ie/war/targets` son de 5b). Diario: `ie_war_declare` (se come la línea de CP), `ie_war_choice`, `ie_war_step`,
    `ie_war_over` (Resumen) e `ie_war_warning`.
  - Pruebas: `tests/test_ie_war.py` (23: la declaración y sus metas, cada paso de 5a, las penalizaciones, la
    iniciativa, la paz de cada tipo, las treguas y la reserva, P1 entre panel y POST, avisa/impide/moderador,
    sin `war` en `ie_auto` nada se mueve solo, la guerra del libro igual que antes); el bot de auditoría declara
    guerras desde el panel, prueba metas rechazadas y cartas que no están en la mano, contesta las decisiones,
    pasa la maniobra al camino de 5b (`war_step`) y lleva la paz hasta `over`, sin hallazgos; las pruebas de
    navegador `checkIeWarDeclare` y `checkIeWarAnswer` (rotas una vez a propósito para verlas fallar).
  - **Lecturas tomadas (por confirmar)**: «se aleja» al abandonar (G-11) es un paso en la pista lejos del
    atacante; un atacante neutral empuja al defensor que está en una casilla hacia comprometido (IE-R17,
    literal); solo el primario defensor se desplaza (la excepción del Equilibrio de Poder, 14.2.1, y los que se
    unen, a mano); el defensor puede pelear sin carta (su presupuesto es su industria); las dos metas de la
    unificación italiana son adyacentes entre sí; «en rebelión» es con rebeldes o un marcador de WoI; Italia la
    lleva el primario de su bando (IE-R2); el bloqueo de 17.1 lo decide el primario contrario.
  - **Abierto** (para el responsable): las reservas vuelven a casa en la desmovilización solo si la unidad lleva
    `reserve: true`, y 5b todavía no lo marca al desplegar: hoy es a mano; la paz negociada de 5b no nombra ganador
    (0 opciones salvo que el resultado diga `winner` y `options`); si los que se unen a la guerra también se desplazan en la pista (8.2,
    14.2); la iniciativa con tres o más potencias (IE-R23) más allá del orden por CP; la paz negociada (sus
    opciones las dice el moderador); la cesión de un espacio sin ocupar (IE-R6: lectura `cession_unoccupied`
    de `war.READINGS`, hoy «all»); las reparaciones al defensor (IE-R3); la tirada de unificación de Italia (22.1.5), a mano.
- **Avance del 22 de diciembre de 2026** (los cabos sueltos de la guerra; solo en partidas con `ie_seq`; lo
  automático, detrás de `SEQ.auto(gv, "war")`):
  - **Qué entró.** Un módulo nuevo, `games/ie/war_loose.py`, con seis cabos:
    1. **Los botones libres de batalla del panel** (`POST /ie/land-battle`, `/ie/naval-battle`) mientras una guerra
       del servidor está en su maniobra. La batalla terrestre de un beligerante **es** la acción `war_battle` (15.2.6,
       H-25): pasa por su validador (su turno, su presupuesto, a quién puede atacar) y se juega como esa acción (gasta
       el PC de guerra, queda en el impulso, una línea `ie_war_battle`), o se rechaza con la razón según el modo del
       grupo `war`. La naval es parte de un movimiento naval (15.2.1): se acepta donde se detuvo un movimiento naval
       de guerra de esa potencia (J-10), en una caja donde ya había unidades opuestas al empezar la maniobra (15.1) o
       donde atacan los barcos desplazados de un puerto (19.11; 5b ahora lo anota en `war["j9"]` cuando la mesa los
       mueve); si no, o contra quien no es enemigo en esta guerra, es un problema blando del grupo `war`. El moderador
       nunca se rechaza (sigue siendo la batalla libre de antes, sin gastar presupuesto). Fuera de la maniobra y sin
       secuencia, igual que antes.
    2. **K-3** (5.6.2): al empezar el impulso de guerra de una potencia (5b cuenta los impulsos en
       `war["impulse_no"]`), cada pila suya sin LdC (`loc.broken`) pierde un paso: con `war` en `ie_auto` lo aplica
       el servidor (el ejército más fuerte primero, `battle.auto_plan`; un ejército reducido se elimina y se lleva su
       CE, 18.6.2); sin él, una línea `ie_war_loc` dice qué pilas reduce la mesa. El −1 en batalla y el apoyo que no
       puede dar siguen a mano.
    3. **Las reservas a casa**: `war_deploy` marca `reserve: true` en cada ejército que despliega, y la
       desmovilización de 5c (17.0, H-40) ya los devolvía a su caja de reserva.
    4. **Los marcadores del presupuesto y de la iniciativa** (14.3): con `war` en `ie_auto`, `<potencia>_wb` va a la
       casilla de su tablero de jugador con el número de su presupuesto (la primera pista de industria, estabilidad,
       mano de obra, claves coloniales y territoriales con ese número; la que ya ocupa, si la tiene; fuera del mapa con
       0) y `<potencia>_initiative` a la Pista de Iniciativa en su lugar del orden (Italia cuenta un lugar). Llevan
       `ie_war` y salen al terminar la maniobra. Uno que ya puso la mesa se toma, nunca se duplica; nada en la Gran
       Guerra ni en el tablero de la Gran Guerra (`gw.*`, de IE-7).
    5. **Los movimientos de paz de un beligerante** durante la maniobra de su guerra (15.2, H-19): el grupo «Move» del
       panel del lugar se muestra rechazado con la razón (marchar, ferrocarril y movimiento naval están en el espacio
       de la guerra, encima); el problema del POST es ahora del grupo `war` (H-19) y no del `move`. En «warn» el POST
       sigue aceptando con el aviso; el panel no lo ofrece. Las potencias fuera de la guerra y el moderador, igual.
    6. **La paz negociada** (15.5; H-32: «negotiated (binding)»): `war_end` con `how: "negotiated"` lleva sus
       términos: `winner` (el bando que toma opciones de tratado, o ninguno), `options` (0 a 2) y `terms` (el resto,
       en palabras, 300 caracteres). El otro beligerante principal acepta la oferta tal cual (otros términos son una
       contraoferta). `_finish` los escribe en `war["result"]`; la victoria de 5c da esas opciones y lleva los
       términos en su línea del diario y en la elección del tratado. Una paz negociada sin términos sigue dando 0.
  - **Archivos**: `games/ie/war_loose.py` (nuevo); cambios pequeños en `war_moves.py` (el contador de impulsos en
    `advance`, la marca `reserve`, `war["j9"]`, los términos en `_end` y `_finish`, el gancho `_loose` tras cada acción,
    al terminar una batalla terrestre y al empezar la maniobra), `war.py` (las opciones y los términos de la paz
    negociada), `war_db.py` (`negotiate` en el panel de la guerra), `move.py` (H-19 en `_common` y en `place_info`),
    `routers/gameplay.py` (las dos rutas de batalla libre llaman a `war_loose` primero), `ie-move.js` (el grupo
    rechazado), `ie-war.js` (el formulario de la paz negociada), `ie-journal.js` (`ie_war_loc`).
  - **Pruebas**: `tests/test_ie_war_loose.py` (15: la batalla libre como acción de guerra, fuera de turno en «enforce»
    y «warn», el moderador, fuera de la maniobra y sin secuencia; la naval libre tras un movimiento naval y en la caja
    de 15.1; K-3 con y sin `war` automático; las reservas a casa; los marcadores, con el tablero de la Gran Guerra
    intacto y sin `war` automático; el grupo «Move» rechazado y el POST con la misma razón; los términos de la paz
    negociada, la contraoferta y el tratado que abre). El bot de auditoría usa a veces el botón libre de batalla
    (comprueba que gaste el presupuesto), prueba una batalla naval libre sin movimiento detrás y una paz negociada con
    3 opciones (rechazadas) y que el marcador de presupuesto esté en su número; además ahora contesta el avance de
    18.7.1 cuando varias unidades pueden avanzar. Navegador: en `checkIeWar` el grupo «Move» rechazado con H-19, los
    marcadores tras la marcha y una paz negociada ofrecida con sus términos desde el panel (rotas una vez a propósito).
  - **Preguntas abiertas** (70 a 74 en `CASTLE_IE_PREGUNTAS_MESA.md`): el momento y el alcance de K-3; la pista del
    marcador de presupuesto; qué ata una paz negociada; dónde cabe una batalla naval en la maniobra; el grupo «Build»
    durante la guerra (H-19 dice que no hay reclutamiento ni reacondicionamiento; ~~aún no se oculta~~: desde el
    22 de diciembre no se ofrece, ver IE-6, «los restos de la paz»).

- **Avance del 22 de diciembre de 2026** (lo que quedaba de la guerra; solo en partidas con `ie_seq`; lo automático,
  detrás de `SEQ.auto(gv, "war")`, y de `"gw"` en la Gran Guerra):
  - **Qué entró.** Un módulo nuevo, `games/ie/war_left.py`, con ganchos pequeños en la batalla terrestre:
    1. **K-3 en batalla** (5.6.2): en la maniobra de una guerra del servidor (o en el Paso de Maniobra de la GW), el
       bando cuya fuerza principal tiene un ejército sin LdC (`loc.broken`) lleva «Broken LoC (5.6.2)» −1 entre sus
       modificadores, y los ejércitos sin LdC salen de las opciones de apoyo (la declaración que los nombra se
       rechaza, como cualquier apoyo imposible). Ya no se teclea.
    2. **Ejército Profesional** (33.2; I-3) no entra aquí: es una característica nacional. La prueba del ejemplo
       anfibio teclea su +1 como modificador extra, salvo que la batalla ya lo muestre.
    3. **19.11 tras una batalla terrestre**: si el atacante gana y sus unidades entran en un puerto donde hay barcos
       del defensor, con `war` automático los barcos se desplazan (tras un asalto anfibio a la caja de la que vino;
       si no, a la primera caja del puerto) y empiezan allí la batalla naval sin poder evitarla; sin él, queda en
       `war["j9"]` y en el diario que los mueve la mesa.
    4. **Las trincheras en batalla** (28.1, 28.1.3), en la Gran Guerra con `gw` automático: una pérdida más para el
       atacante de un espacio con trincheras (la línea del resultado lo dice) y el apoyo desde un espacio con
       marcador de batalla de trinchera, a la mitad.
    5. **La iniciativa con tres o más potencias** (14.3, H-15) ya estaba en `war.py` (`_maneuver`: PC, Alemania
       primero en el empate, industria, dados que se repiten mientras haya empate, Italia al final); entra una prueba
       con cuatro potencias e Italia y otra del turno que salta a quien no tiene presupuesto o quedó fuera.
    6. **El asalto anfibio** (19.10, 19.10.1, I-19) ya estaba en `war_moves._battle` (dos ejércitos, el doble de
       barcos, puerto vacío, el −1); faltaba el 19.11 de arriba.
  - **Archivos**: `games/ie/war_left.py` (nuevo); ganchos de una o dos líneas en `deck_engine.py`
    (`_ie_battle_view`, `_ie_battle_roll`) y en `war_moves.after_land_battle`; `war_loose.py` cambia el texto de su
    línea de K-3.
  - **Pruebas**: `tests/test_ie_war_leftovers.py` (18 en total, con las de IE-7), con los ejemplos del reglamento como pruebas de aceptación
    (sección 9.5): el asalto anfibio de 19.10 con sus dados (4 contra 2, una pérdida cada uno, Francia a París, los
    barcos franceses al Atlántico Norte y su batalla naval), Verdún de 28.1 (9 contra 8, Machine Guns, +5 decisiva,
    Hydraulic Recoil, Alemania 2 pérdidas y Francia 3; el apoyo británico rechazado por los dos espacios), la mano de
    obra de Francia en 20.5 y el ejemplo balcánico de 23.3.3 (abajo, IE-7). K-3 con y sin `war` automático; la vista
    de la batalla intacta sin secuencia; el asalto con pocos barcos rechazado en «enforce» y sin `war` automático la
    línea para la mesa.
  - **Preguntas abiertas** (98 a 100, 105 y 106 en `CASTLE_IE_PREGUNTAS_MESA.md`): el alcance del −1 de K-3; dónde vale
    el Ejército Profesional (para quien lo automatice); la pérdida de trinchera en la batalla dentro de un espacio; la caja de los barcos
    desplazados; el final del ejemplo de Verdún (el texto que tenemos se corta).
- **Avance del 28 de diciembre de 2026 (lo que la guerra y la Fase Final dejaban a mano)**:
  - **El interruptor**: `hand`, un nombre más de `ie_auto`, que se suma a `war`, `end` y `move` (`SEQ.hand(gv, "war")`). Las
    partidas nuevas nacen con él. Una partida empezada, y los siete casos grabados, siguen exactamente igual hasta que su
    moderador lo marque en el panel de impulsos. Los datos nuevos del estado son opcionales al leerlos.
  - **La paz** (`games/ie/war_settle.py` y los pasos nuevos `award`, `free` e `india` de `war.Engine`): quién se desplaza
    (14.2.1, Balance of Power), los términos duros en la misma casilla (8.3), la LoC y la ocupación de un tratado, la tirada
    de unificación de Italia (22.1.5), la ficha de la alianza cuando no queda ninguna (4.2, se pregunta), ceder una ganancia
    a un aliado (16.2.5, se pregunta), los movimientos gratis de 17.0 (en orden, desde el mapa, a 0 PA, con «Done with my free
    moves»), los ejércitos indios (33.2) y las opciones de tratado nombradas en una paz negociada (16.1.4), vinculantes.
  - **La Maniobra** (`games/ie/war_extra.py`): todas las batallas navales de apertura (15.1), Rapid Deployment (33.2), la
    operación naval conjunta (15.2.2), la retirada de los aliados de una potencia vencida (15.6), la casilla de los barcos
    desplazados (19.11) y la rendición que el defensor puede rechazar (15.5). El servidor lleva la flota de una potencia que
    nadie juega.
  - **La Fase Final**: el paso de ejército del Militarismo (20.1, `games/ie/militarism.py`) se pregunta y se coloca; la bandera
    de una menor nueva la elige quien pierde el espacio (4.7.1); el desplazamiento sin LoC (5.7) tiene destino o elimina.
  - **El mapa**: el paso por los estrechos cuando nadie controla Estambul, la influencia ajena al pacificar (IE-R11), las
    reservas árabes (33.6) y Ankara como capital (33.5).
  - **Ya estaba hecho**, y solo lo negaban los comentarios: Impregnable, Quagmire, Divide and Conquer, Indian Ocean Arms Trade,
    el descuento de la segunda potencia de Naval Arms Race, los PC gratis del MPIT y Unstable Situation.
  - **Sin Paso de Alianzas** cuando el aliado abandona a la potencia atacada o nadie la ayuda (13.4.1, 13.4.2): la guerra pasa
    a la iniciativa y los presupuestos (14.3). Aux Armes, Citoyens! sigue dejando entrar a los neutrales.
  - **La página**: las opciones del tratado en la oferta de paz (`ie-war.js`), la línea de los movimientos gratis en el panel
    del lugar (`ie-move.js`), la casilla del interruptor (`ie-impulse.js`); las demás elecciones usan los formularios de siempre.
  - **Pruebas**: `tests/test_ie_byhand_b.py` (20, con una partida sin el interruptor); el bot (`tests/ie_audit.py`) juega
    los movimientos gratis, la operación conjunta y el paso de ejército; la prueba de navegador hace la paz negociada, el
    movimiento gratis y el paso de ejército desde la página.
  - **Preguntas**: 173 a 193 en `CASTLE_IE_PREGUNTAS_MESA.md`.

### IE-6: Fase Final, no jugadores y estabilidad (L)

- **Entra**:
  - la construcción de no jugadores (M-3, E-11);
  - los barcos a puerto (M-4);
  - el exceso de ejércitos con elección (M-5);
  - los ejércitos indios (M-12);
  - el desplazamiento de las independencias (L-1);
  - Italia y Polonia (L-4 a L-9);
  - la estabilidad automática (N-1 a N-4);
  - las características nacionales pendientes (R-1 a R-6, B-2, B-7).
- **Decisiones**: IE-R30 a IE-R33 e IE-R37.
- **Salida**: la Fase Final completa sin pasos «a mano» en dos partidas reales.
- **Avance del 22 de diciembre de 2026** (la Fase Final con la secuencia encendida; falta la salida en staging y
  la tarjeta de Italia):
  - **Solo en las partidas con `ie_seq`.** Sin la secuencia, `end_phase.run` hace lo mismo que antes (y el
    caso grabado `ie_scripted_3turns.json` se reproduce igual). Con ella, `deck_engine.ie_end_phase_steps` llama
    a `games/ie/end_steps.py` (puro) y a `games/ie/end_db.py` (la base), y **la Fase Final corre sola cuando la
    última potencia elige su Militarism** (P2), para que lo que haya que elegir se pregunte antes de avanzar el
    turno. En el orden del reglamento:
    - 20.2, los fuertes, como antes (`end_phase.degrade_forts`).
    - 20.3 (M-3, E-11, L-8, L-9), `games/ie/nonplayer.py`: Italia unificada reconstruye todo a plena fuerza,
      voltea lo reducido y redespliega (22.4: un ejército en Roma y los otros dos en los espacios italianos
      vecinos de un espacio de un jugador, uno en cada uno; sus barcos a Nápoles, o al Piamonte; las reservas a
      su caja). Cada menor independiente de la caja de construcción (la lista impresa en el mapa; los Estados
      Pontificios no están, 20.3 ej. 1) gana un paso: voltea su ejército reducido o pone uno reducido de la caja
      en el espacio que lleva su nombre (20.3 ej. 2); nunca un segundo ejército. Polonia, dos pasos, con tope en
      sus espacios polacos + 1 (22.5).
    - 20.4 (M-4): todos los barcos, y las tropas en el mar, al puerto amigo más cercano
      (`loc.port_destinations`, con la lectura de IE-R29). Uno: allí. Varios a la misma distancia: elige el
      dueño (una menor: un dado, P2). Ninguno: eliminados (los italianos, a la caja de construcción, 22.4).
    - 20.5 (M-5): el exceso de ejércitos sobre la mano de obra lo elige su dueño (por defecto, los reducidos y
      los de número más alto).
    - 20.8 (L-1, N-2, R-2): la independencia marca el control (4.7.1), quita 1 de estabilidad al perdedor y
      desplaza todas las unidades menos las de la nueva menor (`loc.displacement`: un destino, allí; varios,
      elige el dueño o un dado para una menor; ninguno, se queda para el moderador, P3). Si es la India (33.2.2):
      fuera el fuerte indio y todos los ejércitos indios menos uno, que elige el Reino Unido;
      `game_variables.ie_india_independent` guarda el turno.
    - 20.10, la tensión, como antes; y al final del turno (M-12, 33.2) los ejércitos indios fuera de Bengala y
      la India van al más cercano de los dos que controle el Reino Unido (empate: elige él; ninguno: se quedan).
  - La estabilidad (N-1 a N-4), `games/ie/stability.py`: la pista de 0 a 6 (nunca se sale); cuando el servidor
    baja la de Austria-Hungría (una independencia, o Expand Citizenship pagada con estabilidad, que antes decía
    «tirar a mano») tira la Unstable Situation (33.4, dado + 1 por nacionalidad con derechos; 6 o más, nada;
    si no, Austria elige descartar una carta al azar o tomar un marcador de −1 carta; sin cartas, el marcador),
    nunca en la GW. Francia con estabilidad 1 o menos pasa a la Tercera República (33.3; su marcador de gobierno
    se voltea), nunca en la GW.
  - Características nacionales: los zuavos vuelven gratis a Argelia al empezar cada Fase de Preparación si no
    están en el mapa y Argelia es francesa (B-2); el Metternich's Legacy (B-7) se abre al cerrar la Diplomacia
    del turno 1 como una elección de Austria: dos menores sin marcador de diplomacia de un rival, y su marcador
    pasa a «aliado» en el espacio de cada una. R-6 (Europeanization) ya lo cubrían el aviso de 12.13.1 (el
    otomano se industrializa con Modernization) y el 6 de su tirada; el regalo de cartas sigue a mano.
  - **Las elecciones, a la manera de TM**: cada una es una entrada `{"what": "choice", "who", "kind", "rule",
    "msg", "options", "pick", "default"}` en `ie_seq.pending`. La barra de arriba espera a quien nombra (el
    Metternich no frena los impulsos: espera solo donde se esperaría al moderador), el menú del impulso la ofrece
    (`end_choice`, con los valores por defecto), el POST la juzga (P1: opciones que no están, o la elección de
    otro, se rechazan), el moderador contesta por cualquiera (P9), **el turno no avanza** mientras haya una
    abierta y, si el turno avanza por otro camino, toma su valor por defecto y el diario lo dice (P3). El
    formulario, en `frontend/castle/static/js/ie-endphase.js`, colgado de `ie-impulse.js`.
  - Diario: una línea por paso (`ie_end_build`, `ie_end_port`, `ie_end_excess`, `ie_end_independence`,
    `ie_end_india`, `ie_end_stability`, `ie_end_choice`, `ie_end_metternich`, `ie_prep_zouaves`), con su texto
    escrito por el servidor; todas las tiradas con «why» que empieza por «IE» (salen en la bandeja de dados).
  - Pruebas: `tests/test_ie_end_seq.py` (22: cada paso en tableros hechos a mano, las elecciones y la espera por
    la API, los valores por defecto del avance, la partida sin secuencia); el bot de auditoría contesta las
    elecciones (primero una respuesta mala, que debe rechazarse) y sigue limpio; la prueba de navegador contesta
    el Metternich desde la página del moderador. `ie_seq_3turns.json` se regeneró (`make_cases ie --ie-seq
    --seed 1 --turns 3`, 280 órdenes): cambia legítimamente, porque la Fase Final ahora mueve fichas y abre
    elecciones que el bot contesta.
  - **Lecturas abiertas**, con su interruptor en `game_variables.ie_rules["end"]` (como `["loc"]`), sin firmar:
    - IE-R30 (varias banderas): no hay propuesta; elige el moderador (`several_flags: "moderator"`), o la
      primera bandera impresa (`"first"`). Solo cuentan las banderas con marcador de control de menor.
    - IE-R33 (redespliegue italiano con más de dos espacios): la lectura literal de 22.4, «si Italia tiene que
      elegir, se tira un dado» (`italy_redeploy: "die"`, un dado de tantas caras como espacios), o el moderador
      (`"moderator"`, una elección).
    - IE-R37: se aplica la propuesta («AU passes» es que la tirada tiene éxito).
    - Nuevas: Japón* en la caja de construcción solo cuando ya está en juego (una ficha suya en el tablero, 3.4.6);
      un ejército de menor que no está en la caja sale de las fichas sin usar; la Tercera República a 1 **o
      menos**; los zuavos vuelven si Argelia es francesa aunque tenga marcador de pacificación.
  - **No entra todavía**: la tarjeta de Italia y la unificación (L-4 a L-7, con IE-R32); ~~el tope de un ejército
    indio tras la independencia en `build.py` y que nadie pueda controlar la India~~ (hecho el 22 de diciembre,
    con aviso); los cambios de estabilidad
    de la guerra (N-2, IE-5) y los que se hacen a mano en el mapa (el servidor no los ve); ~~R-1 (la pacificación a
    2 CP), R-3 (la Ciudad de la Luz: el tope y la ocupación de París)~~ (hechos el 22 de diciembre; el tope de la
    Ciudad de la Luz no hace falta: la pista va de 0 a 4) y R-4 (el ferrocarril del TSRR, de IE-5; sus +2 llaves ya
    cuentan); A Compromise Needed (la Dual Monarchy en la mano en el turno 2).
- **Avance del 22 de diciembre de 2026, los restos de la paz** (5.7, 33.3, H-19 al construir, R-1 a R-3 y dos
  habilidades de NG; solo en partidas con `ie_seq`, y lo automático detrás de dos interruptores nuevos de
  `ie_auto`, «map» y «nat», que las partidas nuevas traen y las que ya tenían la secuencia no: estas juegan como
  antes hasta que su moderador los marque en el panel):
  - **El tablero libre (5.7)**, `games/ie/free_edit.py`: el PATCH de `game_variables.ie_markers` de un jugador
    (no del moderador) se compara con el tablero de antes; si pone, quita o gira un marcador de influencia
    (`<potencia>_infl`, también su cara de control), de diplomacia (también la de aliado), del MPIT o la
    ciudadanía de Austria, es un problema del grupo «influence» (12.5): «off», como antes; «warn», se guarda y una
    línea `ie_seq_warning` dice qué cambió; «enforce», 403 con la razón, y el mapa (`ie-map.js`) vuelve al
    tablero del servidor. Nada se adivina de la diferencia: no se convierte en acción ni gasta CP. Lectura: la
    potencia que resuelve un evento a mano queda fuera (pregunta 88).
  - **N-3**: ya lo hacía IE-6 (Expand Citizenship pagada con estabilidad tira la Unstable Situation con «end» en
    `ie_auto`); ahora el diario de la acción dice «rolled next» o «rolled by hand» según corresponda.
  - **La Tercera República (33.3)**, `games/ie/national.py`: con el marcador de gobierno en su cara de Tercera
    República, cada Resolución de Alianzas (la de la Fase Final o la de un evento) espera primero a Francia: una
    elección `nat_tr_cp` (+2 a un marcador del MPIT, o +1 y después otro +1; o no gastarlos), y la resolución
    sigue sola al contestar. Una vez por turno (el marcador pasa a su cara «usada» y `ie_tr_cp_turn` guarda el
    turno). Si el turno avanza con la elección abierta, toma su valor por defecto (no gastar). El panel de la
    resolución lo dice («waiting for France»). Los CP de Italia (22.2) siguen a mano (pregunta 91).
  - **H-19 al construir**: durante la maniobra de su guerra (la misma comprobación que `war_loose.panel_move`),
    el grupo «Build» del panel no ofrece a un beligerante reclutar ni reacondicionar (problema del grupo «war»);
    fuertes, FE y barcos nuevos solo avisan aunque «war» esté en «enforce» (pregunta 74 y 89). El moderador ve
    el panel como antes.
  - **Características nacionales** (con «nat»): la pacificación a 2 CP de Alemania hasta unificarse y de
    Austria-Hungría (R-1, `move.py`); el tope naval de Alemania deja de contar al unificarse (R-1, `build.py`);
    tras la independencia de la India, un ejército indio como máximo y la India sin control posible (R-2, avisos
    en `build.py`, `influence.py` y `move.py`); París ocupado por un enemigo quita 1 punto de la Ciudad de la Luz,
    una vez por ocupación, tras cada acción de guerra (R-3). Ya estaban: R-5 (cartas), R-6 (Europeanization), R-4
    (las llaves del TSRR), B-2 (los zuavos) y B-7 (Metternich).
  - **NG**: Napoleon's Legacy (IE-224) revelado baja en 2 la pérdida de estabilidad de Francia al declarar una
    guerra de conquista (`war_db.declare`, con «nat»; la revelación sigue siendo la del panel de NG). Eastern
    Ambitions (IE-238): una acción nueva, `ng_eastern`, solo en el menú y el panel de Rusia mientras tiene la
    carta oculta: 3 CP del impulso, la revela y pone el control ruso en Manchuria o Corea (pregunta 94).
  - **No se automatiza**: los CP gratis de Italia (22.2) y la tirada de unificación de Italia (22.1.5), cuyo
    texto (dados, resultados) no está en los datos (preguntas 91 y 92); el ferrocarril del TSRR (R-4, de IE-5).
  - Diario: `ie_nat_tr_cp`, `ie_nat_city_of_light`, `ie_nat_eastern` (y `ie_end_choice` para la elección).
  - Pruebas: `tests/test_ie_peace_leftovers.py` (18: el tablero libre en «warn», «enforce», para el moderador, sin
    «map» y sin secuencia; N-3 con y sin «end»; la Tercera República por la API, una vez por turno, sin «nat» y al
    avanzar el turno; H-19 en «enforce» y «warn» y para un no beligerante; R-1 a R-3; Napoleon's Legacy; Eastern
    Ambitions). El bot de auditoría prueba un arreglo a mano rechazado en «enforce» y contesta la elección de la
    Tercera República en el último turno; la prueba de navegador cambia a mano el control de Camerún desde el mapa
    con «influence» en «enforce», ve el 403 y el tablero del servidor de vuelta (rota una vez a propósito).
  - **Preguntas abiertas**: 88 a 97 en `CASTLE_IE_PREGUNTAS_MESA.md`.

### IE-7: Tensión Mundial, Crisis y Gran Guerra (XL; depende de la Tabla de Crisis)

- **Entra**:
  - la tirada de crisis y sus resultados (P-1 a P-5);
  - el Estallido completo (Q-1 a Q-7);
  - los turnos de la GW: Planificación, Maniobra con trincheras e Invierno con guerras coloniales (Q-8 a Q-31).
- **Decisiones**: IE-R7 e IE-R38 a IE-R42.
- **Recomendación**: **antes de empezar IE-7, revisar si compensa**. La Gran Guerra es la parte más larga,
  depende de datos que hoy no tenemos y quizá se juegue en pocas partidas. Puede bastar con automatizar la
  contabilidad (presupuestos, orden, trincheras como marcadores) y dejar el resto en «avisa».
- **Avance del 22 de diciembre de 2026** (la forma reducida que recomendaba esta sección: el servidor lleva la
  contabilidad y dice qué hace la mesa a mano; solo en partidas con `ie_seq`):
  - `games/ie/gw.py` (puro): la tirada de crisis (23.0 a 23.5) con la Tabla de Crisis de `tables.py`, la tabla
    de los Estados balcánicos y los resultados «†»; los bandos (25.2) según la pista de alianzas; el orden del
    turno (25.7, 26.3: alternando por alianza, primero la de Alemania; luego EE. UU. e Italia); los
    presupuestos (26.2: la industria, al menos 2; Italia 2, EE. UU. 4; el Segundo Imperio +1; los CP de
    bonificación); las trincheras (28.1: toda llave desde el turno 1 de la GW, nunca en rebelión) y los
    marcadores de batalla de trinchera con tres estados; la rendición (30.1); la Voluntad Nacional (25.6).
  - `games/ie/gw_db.py`: la secuencia propia de la GW en `ie_seq["gw"]` (la que ya leía `relations.py`), una
    máquina pequeña: Estallido → Planificación → Maniobra → Invierno → siguiente turno de la GW. Interruptor
    nuevo **`gw`** en `sequence.AUTO`: con él el servidor hace solo los pasos; sin él, el moderador empieza la
    secuencia («gw_start») y la lleva paso a paso («gw_step») desde el panel. Las partidas nuevas lo tienen;
    las que ya tenían la secuencia (la de staging no tiene `ie_auto`) no ven ningún cambio: probado.
  - **Automático** (con «gw»): la crisis que da Gran Guerra la detona (`ie_detonate_great_war`); la de
    International Conference pone la Tensión Mundial en 4 (siempre: es el resultado de la tirada). Del
    Estallido: los bandos, la ficha de EE. UU. a la casilla neutral (salvo la Guerra Civil americana), la
    tirada de Italia alineada (4 o más se une), la estabilidad 0 sube a 1, se quitan los marcadores de
    pacificación, el orden de cada alianza (elección secreta: se guarda en `extra_state` hasta que contestan
    las dos) y el orden final. De cada turno: una carta de GW a cada jugador sin una, los presupuestos con
    sus marcadores en la pista de la hoja de la GW, la cesión de 1 CP a un aliado con LoC (elección), la
    Maniobra con las acciones de guerra de IE-5b (marchar, ferrocarril, reservas, mover barcos, batalla, JNO,
    pasar), las acciones propias de la GW (27.5: reparar, leva con −1 de mano de obra, CE, reparar flota; las
    unidades se cambian a mano), el fin de la Maniobra (todos pasan o sin presupuesto), el −1 de estabilidad de
    EE. UU. por barcos enemigos en el Atlántico Norte, el orden y las elecciones de los neutrales (29.3:
    quedarse, unirse o dar 1 CP), y el paso al turno siguiente; las rendiciones (30.1) y la derrota de una
    alianza (31.0, O-5); el final tras el turno 5 deja la línea del ganador (O-6) antes de que el moderador
    confirme el fin.
  - **Avisa** (grupo de reglas nuevo **`gw`**, «avisa» por defecto, fuera de `DEFAULT_RULES`): la crisis con la
    Tensión por debajo de 5 o fuera de impulso; International Conference contra Impulsive Ruler; atacar una
    trinchera sin un ejército a pleno; un marcador de trinchera donde no hay trinchera; la leva sin mano de
    obra; una rendición que no cumple 30.1. Siempre **rechaza** (duro): «war_end» en la GW (31.0), más de 8
    marcadores de trinchera, y que un jugador pase con Exhaustion en la mano (el aviso diría en el diario lo
    que tiene en la mano, P13; el moderador sí puede).
  - **A mano**, con la lista de lo pendiente en el panel: descartar y reponer NG (25.1, 25.5: la puntuación ya
    la hace IE-8), las menores de la crisis (25.2.1), la alianza vacía (25.2.2), CE y reservas extra de la
    Voluntad Nacional, la regla especial del Reino Unido, las cartas de combate (26.1), Join Your Country's Army
    (33.2), los eventos de cartas de GW (27.1, 27.4), los efectos de las trincheras en la batalla (28.1.2 a
    28.1.4), los estados del marcador de trinchera (IE-R40), el bloqueo (29.1, IE-R7), las guerras coloniales
    (29.2: no tenemos la tabla; el moderador anota los CP de bonificación), las consecuencias de rendirse y los
    impulsos extra de la alianza menor (25.7.1: el moderador da un impulso desde el panel).
  - `routers/ie_gw.py`: `GET /games/{id}/ie/gw/panel` (antes de la GW, la crisis con la Tensión en 5; durante,
    la etapa, los bandos, el orden, los presupuestos, las trincheras, lo pendiente y las opciones de quien mira,
    cada una con el veredicto del POST, P1; de las cartas de GW solo las propias). Acciones nuevas en
    `actions.py`: `gw_crisis`, `gw_start`, `gw_step`, `gw_action`, `gw_trench`, `gw_surrender`, `gw_bonus`,
    `gw_impulse`; elecciones `gw_side`, `gw_will`, `gw_order`, `gw_give`, `gw_neutral` (con «end_choice»). En la
    GW, `act()` acepta estas, las de guerra de IE-5b durante la Maniobra y «end_choice». Diario: `ie_gw_crisis`,
    `ie_gw_step`, `ie_gw_choice`, `ie_gw_action`, `ie_gw_trench`, `ie_gw_surrender`, `ie_gw_over` (Resumen) e
    `ie_gw_warning`; los dados con «why» «IE 23…», «IE 25.3…», «IE 29.3…».
  - Página: `ie-gw.js` (panel en la pestaña de la mano, dentro del de la secuencia): la tirada de crisis, el
    resumen de la GW, la lista de lo que se hace a mano, los botones de las acciones y del moderador, y el
    marcador de trinchera; las elecciones salen en el formulario de siempre (`ie-endphase.js`) y los
    movimientos, en el mapa (`ie-war-moves.js`). Casilla «gw» en los controles del moderador.
  - Arreglo de paso en `deck_engine` (batallas terrestres): el avance (18.7.1) ya no se atasca si al atacante
    no le queda ejército (avanza un CE; si no queda nada, la batalla termina). Lo encontró el bot.
  - Pruebas: `tests/test_ie_gw.py` (17: crisis, Estallido solo y por el moderador, orden secreto, Maniobra con
    acciones de guerra y de la GW, un turno entero hasta el turno 1 de la GW, Exhaustion sin fuga, trincheras,
    rendición y derrota, panel y POST de acuerdo, partidas sin secuencia y sin `ie_auto` sin cambios); el bot de
    auditoría fuerza la GW y juega un turno entero sin hallazgos; prueba de navegador del panel con una
    elección del Estallido. Preguntas nuevas: 75 a 87 de `CASTLE_IE_PREGUNTAS_MESA.md`.

- **Avance del 22 de diciembre de 2026** (lo que la GW aún dejaba a mano y el reglamento hace mecánico; solo en
  partidas con `ie_seq`; lo automático, detrás de `SEQ.auto(gv, "gw")`; las reglas blandas, en el grupo `gw`, «warn»
  por defecto):
  - **Qué entró.** Un módulo nuevo, `games/ie/gw_left.py`, que llama `gw_db`:
    1. **Voluntad Nacional** (25.6, Q-6): el CE de cada potencia va a su caja de reserva, unido a un ejército de
       reserva; aumentar una pista que ya está en su tope pone un ejército de reserva de bonificación en esa caja
       (puede pasar del límite). El Reino Unido (25.6.1): su CE va a uno de sus ejércitos del mapa (elección
       `gw_ukec`), y cada «ejército de reserva» que gana espera en su caja de eventos bajo el contador de Join Your
       Country's Army. Sin `gw` automático, la lista de lo que hace la mesa, como antes.
    2. **Join Your Country's Army** (33.2, Q-29): en el Paso de Planificación del turno 1 de la GW esos ejércitos y
       el contador van a Londres, aunque el Reino Unido sea neutral.
    3. **Las cartas de combate de la GW** (26.1, Q-9; IE-303 e IE-304, por su `timing`): jugadas por su evento no se
       descartan; van boca abajo frente a la potencia contra la que se jugaron (la acción `gw_combat` del panel, o el
       servidor si la batalla en curso dice quién es). El Paso de Planificación las pone boca arriba en la mano de
       quien la tiene (el reparto no las cuenta como la carta de la GW), y puede darla a un aliado
       (`gw_combat_give`). Son públicas: el panel y la página las muestran.
    4. **Jugar una carta de la GW** en el Paso de Maniobra (27.1, 27.4; problemas blandos del grupo `gw`): un
       beligerante, con su propio impulso y una por impulso (las de combate y respuesta aparte); un neutral, solo por
       su evento y después de los beligerantes; una carta de combate boca arriba, solo por su evento (27.2). El
       moderador nunca se rechaza.
    5. **El ejemplo balcánico** (23.2, 23.3.2, 23.3.3): con las cartas que amenazan a un estado balcánico al azar
       (Balkan Wars, IE-053 e IE-100), con `gw` en `ie_auto` el servidor tira el estado amenazado en la tabla de Estados balcánicos (otra
       vez mientras no sea independiente) y calcula a qué alianza se une cada estado y cuáles necesitan un marcador de
       aliado nuevo; el respondedor «aliado de…» sale del estado amenazado. Los marcadores los pone la mesa. Sin
       `gw` automático, la tirada es la de antes (sin estado amenazado).
  - **Archivos**: `games/ie/gw_left.py` (nuevo); cambios pequeños en `gw_db.py` (la acción `gw_combat`, las
    elecciones nuevas, los pasos «will», «deal», «combat» y «jyca», la vista), `gw.py` (`roll_crisis`, `independent`,
    `balkan_sides`), `sequence_db.py` (`check_play` y `note_play` pasan a `gw_left` en la Gran Guerra) e `ie-gw.js`
    (la línea de las cartas de combate).
  - **Pruebas**: en `tests/test_ie_war_leftovers.py`: el ejemplo de 23.3.3 con sus dados (Serbia no es
    independiente, Bulgaria; Bosnia y Grecia amenazan; Rusia responde; Grecia necesita marcador nuevo) y la crisis
    bosnia; la Voluntad Nacional con el CE en la reserva, la reserva de bonificación, el CE británico, el ejército
    británico bajo JYCA y su llegada a Londres en el turno 1; lo mismo sin `gw` automático (solo la lista); la carta
    de combate jugada, colocada frente al enemigo (solo quien la jugó), pública, boca arriba y dada a un aliado; los
    avisos de 27.1 y 27.4, el rechazo en «enforce» y el moderador; una partida sin secuencia, igual que antes.
  - **Preguntas abiertas** (101 a 104 en `CASTLE_IE_PREGUNTAS_MESA.md`): el estado amenazado que se amenaza a sí mismo;
    la fuerza de la reserva de bonificación; cuándo juegan los neutrales; frente a quién va una carta de combate.
    Siguen abiertas sin decidir las 75 a 87 (IE-R40 incluida).

- **Avance del 28 de diciembre de 2026** (la Gran Guerra sin nada a mano; detrás de «gw» en `ie_auto`, y una partida
  sin él sigue igual):
  - **Cómo.** Lo que pide varias respuestas, dados y cambios del tablero es un procedimiento del motor de eventos
    (`gw_ask.py`): la máquina de `gw_db.py` espera a que acabe. Una alianza decide junta y un dado deshace el empate.
  - **Acciones de la GW** (27.5, `gw_build.py`): reparar, reclutar, cuerpo de élite y reparar flota dicen la unidad y el
    espacio, o CASTLE lo pregunta, y cambia fichas y mano de obra.
  - **Invierno** (`gw_col.py`): el bloqueo (29.1) baja el máximo de industria, que lleva el panel; las guerras coloniales
    (29.2) con todos sus modificadores, las bajas, los espacios, las estabilidades y el reparto de los CP.
    Desde el 31 de diciembre elige el líder de cada alianza, y un aliado puede pedir voz (`gw_ask.led`, `gw_say`).
  - **Orden** (`gw_order.py`): los impulsos extra (25.7.1) tienen su lugar en el orden, con sus fichas.
  - **Quién entra** (`gw_join.py`): la alianza vacía, lo que la crisis deja a elegir, los rebeldes (32.5), los neutrales con su
    movimiento y su despliegue gratis (29.3) y la declaración de guerra a un neutral (32.4). **Quién sale** (`gw_out.py`):
    unidades, fichas y menores de quien se rinde (30.1, 30.2). El Rapid Deployment británico, allí también.
  - **Trincheras y fuertes** (`gw_trench.py`): la batalla dentro del espacio, sus estados, entrar y salir, el espacio
    desocupado (28.1.1 a 28.1.5), el nivel que pierde el fuerte y quitarlo para no retirarse (28.2), el −1 de la mano de obra
    agotada (27.6) y México y Canadá antes de salir de América del Norte (32.1).
  - **Pruebas**: `tests/test_ie_byhand_a.py`; el bot juega Grandes Guerras completas. Preguntas 156 a 172.

### IE-8: puntos de victoria y fin de partida (M; depende de los textos de los NG)

- **Entra**:
  - la puntuación de los NG, por logro y por clasificación (O-3);
  - el recuento final con sus penalizaciones (O-4);
  - la victoria de la GW (O-5, O-6);
  - la victoria automática (O-7);
  - los empates (O-8).
- **Decisiones**: IE-R45 (las condiciones de cada NG, al clasificar las cartas).
- **Nota**: es independiente de IE-2 a IE-7. **Si la mesa de IE lo valora más**, puede adelantarse justo
  después de IE-1, en cuanto estén los textos de los NG.
- **Avance del 22 de diciembre de 2026** (todo lo que entra, en código y pruebas; solo en partidas con `ie_seq`):
  - `games/ie/victory.py` (puro): los **49 NG codificados**, cada uno con las palabras de su carta al lado
    (el texto entero sigue en `games/ie/catalog.json`). 24 de clasificación (European Keys, Flashpoints, Look
    to…, Stability, Scramble for Africa) con 3/2/1 y el salto de puestos de la carta en los empates; 25 de
    logro con sus PV impresos (3 o 4, sacados de las imágenes de las cartas: el catálogo guarda `ops_value` 0)
    y el escalón de «Gain 2 VPs» de las seis cartas de 4. Ninguno queda «a mano»; lo que no es puntuación
    (revelar Napoleon's Legacy, el Special de Eastern Ambitions) ~~sigue a mano~~: desde el 22 de diciembre el
    efecto de Napoleon's Legacy revelado y el Special de Eastern Ambitions los hace el servidor (ver IE-6, «los
    restos de la paz»); revelar Napoleon's Legacy sigue siendo del panel de NG. Las lecturas que las cartas
    dejan abiertas están en `victory.READINGS`, cada una con su interruptor (ver abajo).
  - El recuento (O-4): NG, la penalización de estabilidad (`tables.STABILITY_VP`), los PV especiales de las
    hojas (Alemania con 6 llaves coloniales +2; Rusia, The Second Rome: Estambul +2, «at the end of the game
    and/or the start of the GW»), los marcadores −1/−2 PV en la «VP & Event Holding Box» de cada potencia y
    Extreme Militarism (IE-110) −1 si no hay Gran Guerra. La victoria automática (O-7, con el +2 del
    Transiberiano para Rusia), los empates (O-8) y la victoria de la GW (O-5, O-6) como funciones puras; la
    página las muestra, pero **nada termina la partida solo**: lo sigue decidiendo el moderador.
  - `games/ie/victory_db.py`, `routers/ie_vp.py`: `GET /games/{id}/ie/vp` da por potencia el desglose
    calculado contra la pista de PV del mapa. Un jugador ve sus NG y los revelados; de los secretos de otro
    solo «N ocultos», sin sus PV (P13); el moderador los ve todos. `POST /games/{id}/ie/vp/apply` (solo el
    moderador) pone la pista en los PV calculados, y se niega mientras quede un NG secreto (la pista es
    pública y delataría el objetivo).
  - Los momentos en que puntúan las reglas: el estallido de la GW (25.5, tras revelar los NG) y el final del
    turno 7 (2.2.1, al confirmarse el final, tras revelarlos). Grupo de reglas nuevo **`vp`**, «avisa» por
    defecto (no entra en `DEFAULT_RULES`): en «avisa» deja una línea `ie_vp_scored` con los PV calculados y la
    diferencia con la pista y guarda el registro en `ie_vp_scored`; en «exige» además mueve los marcadores de
    PV; «apagado», nada. Sin `ie_seq` no pasa nada de esto (la pestaña ni aparece).
  - La página: pestaña «👑 VP» del mapa (`ie-vp.js`), como «Power Boards & VP» de TM: una tarjeta por
    potencia con cada NG (✔/✗, su valor, el porqué al pasar el ratón), las otras líneas, el total y la pista
    con la diferencia marcada (⚠); arriba, quién va delante, la victoria automática y, en la GW, quién ganaría.
    El moderador tiene el botón «Set the VP track to the computed VP».
  - Pruebas: `tests/test_ie_victory.py` (cada NG con tableros hechos a mano, positivo y negativo; los
    empates de clasificación; las lecturas; el recuento; victoria automática; GW; empates),
    `tests/test_ie_vp_route.py` (la ruta, sin fugas; aplicar; estallido en «avisa» y en «exige»; final del
    turno 7 tras la confirmación del moderador; partidas sin `ie_seq` intactas), el bot de auditoría (lee la
    vista cada turno buscando NG ajenos y prueba aplicar) y `e2e/castle/smoke.test.js` (`checkIeVp`).
  - **Preguntas abiertas (IE-R45)**, con la lectura elegida:
    1. Clasificación con 0 (ninguna alianza, ninguna llave): leído literalmente, seis potencias empatadas a 0
       serían todas primeras. Se lee que con 0 no se puntúa (`ranked_zero`), salvo Stability, que es un nivel.
    2. IE-240 Finish off the Turks: la segunda frase va en recuadro gris, como la alternativa de IE-229 e
       IE-230; se lee «una u otra» (`ng240`).
    3. IE-238 «keys in Asia»: el continente del espacio, como dice el catálogo; la carta impresa del módulo
       dice «on the Asia map» (`asia_keys`). Y «2 colonial keys» para Rusia, que cuenta todas sus llaves como
       territoriales: se lee «llaves del mapa de Asia que no son espacios propios» (`ru_colonial`).
    4. IE-249 Death Grip: las llaves propias perdidas son las que el Otomano no controla ahora (no se guarda
       la historia).
    5. La penalización de estabilidad y los PV especiales cuentan también en el estallido de la GW
       (`specials_at_gw`); la hoja rusa lo dice de Estambul, las reglas de las otras no están en el repositorio.
    6. ~~O-5 y O-6 leídos del resumen del catálogo~~ Resuelto (24 dic) por el texto de 2.2.2 y 2.2.3: sin
       neutrales, la alianza ganadora gana como equipo, sean cuales sean sus PV; con neutrales, sus miembros suman
       4 − turno de la GW (puede ser cero o negativo) y se compara el mejor de la alianza con el mejor neutral: si
       gana el primero, gana toda la alianza; si gana el neutral, gana él solo. Los eliminados pierden siempre. Tras
       el turno 5, el neutral con más PV y, sin neutrales, la estabilidad más alta.
    7. El texto del catálogo (el código) y las cartas impresas del módulo difieren en IE-205, IE-213, IE-221 e
       IE-238 (las impresas cuentan bases navales y Two Power Standard pide «la suma de los dos siguientes»):
       manda el catálogo, que parece la versión posterior; confirmar.
    8. ~~IE-222 no tiene imagen: se le dan 3 PV~~ Resuelto (22 dic): la carta impresa dice 3 PV.
    9. El tope de 3 NG puntuables y completar hasta 3 en el estallido (25.5) no se hacen solos: se puntúan los
       NG que haya en la mano.

## 8. Registro de decisiones (para el responsable)

Cada ambigüedad del catálogo (sección 3 del anexo) recibe un identificador `IE-R#`. Para cada una doy **mi
propuesta**, solo donde la tengo con fundamento; donde no, lo digo. Las he contrastado con el texto del
reglamento: las contradicciones #1 (19.1 contra la aclaración de 19.8) y #2 (15.4.1 contra 22.4) están ahí,
literales. La decisión firmada se apunta aquí con su fecha, y el código y las pruebas citan `IE-R#`.

| ID | Pregunta (resumen; el detalle en el catálogo) | Fase | Propuesta |
|---|---|---|---|
| IE-R1 | 19.1 deja seguir moviendo a quien gana tras ser interceptado; la aclaración de 19.8 dice que quien combatió en una caja europea no sigue | 5 | ~~Que mande 19.8~~ **Corregido (21 dic)**: las dos valen. 19.1 es la batalla de intercepción, a mitad de movimiento; 19.8, la batalla tras todo el movimiento. Quien gana una intercepción puede seguir |
| IE-R2 | Italia en guerra: ¿la controla el beligerante principal (15.4.1) o el primero en iniciativa (22.4)? | 5 | Sin propuesta firme: consultar a la mesa o al foro |
| IE-R3 | Reparaciones (16.2.3) cuando gana el defensor | 5 | ~~Simétrico~~ **Sin apoyo en el texto (21 dic)**: 16.2.3 obliga solo al atacante; hacerlo simétrico sería regla de la casa. Decide la mesa |
| IE-R4 | Victoria normal: «controlar» los objetivos durante la guerra | 5 | Léase «ocupar» (15.3) |
| IE-R5 | Victoria defensiva: ¿la ocupación debe durar hasta el final de la guerra? | 5 | Sí, al final de la guerra |
| IE-R6 | Cesión territorial tras tomar la capital: ¿da objetivos no ocupados? | 5 | Sin propuesta |
| IE-R7 | Bloqueo de la GW (29.1): ¿−1 al máximo de la pista o a la industria actual? | 7 | Al máximo, nunca por debajo de 3; la industria solo baja si queda por encima (pregunta 68) |
| IE-R8 | Tope de 4 CP del CP Chain: ¿incluye la carta jugada? ¿Una serie de movimientos navales es «una acción»? | 2 | Sin propuesta firme: es de las que más se juegan, conviene la respuesta de la mesa |
| IE-R9 | Una colocación por impulso: ¿de influencia o de diplomacia, una en total? ¿Quitar diplomacia es ilimitado? | 2 | **Decidido (22 dic, el responsable acepta la propuesta)**: una colocación por impulso en total, de influencia o de diplomacia, y una retirada por impulso, de influencia o de diplomacia (la ayuda de juego). Aplicado en `games/ie/influence.py` (IE-2b) |
| IE-R10 | La LoC de la influencia a un espacio no controlado: ¿adyacente o también por puerto? | 3 | Por LoC completa, cajas navales incluidas (5.6 las admite). **Aplicado así en IE-3 (22 dic), con interruptor** (`loc.READINGS["influence_by_sea"]`); sin firmar |
| IE-R11 | ¿Se puede pacificar donde otro jugador tiene influencia? | 4 | Sin propuesta |
| IE-R12 | Fuertes «solo en el mapa principal»: ¿en cualquier espacio o solo controlados? | 2 | **Decidido hasta nuevo aviso (22 dic)**: en espacios que el jugador **controla** (no solo «de origen»); es lectura, no texto |
| IE-R13 | Supremacía naval de 12.9.1: ¿qué puerto? | 2 | **Propuesta (22 dic), en consulta con la mesa**: el puerto del propio menor (el espacio con su marcador de alianza, 12.5.3); ese puerto debe tocar una caja naval donde el jugador activo tenga más unidades navales que el aliado del menor; si el menor tiene varios puertos, basta uno que cumpla. Se aplica así mientras la mesa no diga otra cosa (`influence.naval_supremacy`, IE-2b) |
| IE-R14 | Proyección de Poder con empate arriba | — | Ya decidido en CASTLE (`industrialize.py`): se registra tal cual |
| IE-R15 | Potencia de las EF contra una fuerza mixta | — | Ya decidido en CASTLE (`battle.py`): se registra |
| IE-R16 | El Transiberiano como conexión roja para el apoyo | — | Ya decidido en CASTLE (`battle.py`): se registra |
| IE-R17 | Desplazamiento de alianza cuando el atacante es neutral | 5 | Sin propuesta |
| IE-R18 | Resolución de alianzas con un solo tipo de influencia y empates bloqueados por 8.4 | — | Revisar lo que ya hace `alliances.py` y registrarlo |
| IE-R19 | Tras una guerra, ¿de quién es el siguiente impulso? | 1, 5 | Del jugador siguiente al que declaró, y la guerra rompe la serie de pases consecutivos. Es la lectura más razonable (12.17.2 no lo dice): **confirmar con la mesa**. Hecho así en IE-1 (`sequence.next_after_war`) |
| IE-R20 | La carta guardada, ¿cuenta en el reparto siguiente o es extra? | 1 | **Extra** (21 dic): no cuenta en el reparto siguiente. Es la mejor lectura de 12.0, 10.2 y 33.2 (British Banking), aunque ninguna lo diga con esas palabras; es lo que ya hacía CASTLE. Se guarda una carta como mucho (el Reino Unido, dos), y nunca una Home Card ni una obligatoria (avisa o impide al cerrar la Fase de Acción). El modo «contada» queda como interruptor de la partida (`ie_rules.saved_card`) |
| IE-R21 | Descarte de Preparación y Home Cards: ¿están en la mano durante la Preparación? | 1 | **Resuelto** (21 dic): según el reglamento no hay Home Card en la mano en el descarte de Preparación (se toman en la Diplomacia, 11.2; el descarte de 10.4 nunca toma una obligatoria). CASTLE reparte las dos Home Cards antes, pero las excluye del descarte de Preparación: el resultado es el mismo. Se mantiene el comportamiento de hoy |
| IE-R22 | IE-047 Dual Monarchy impide pasar (hoy en CASTLE; el reglamento no lo dice en 33.4) | — | **Resuelto**: el texto de la carta lo dice («Special: You cannot pass with this card in your hand»). CASTLE está bien |
| IE-R23 a IE-R27 | Iniciativa con tres o más; pasar con presupuesto alto sin acción legal; marchar a través; retirada con enemigos; pérdida por sobreapilamiento | 5 | Por decidir con la fase |
| IE-R28 a IE-R33 | Fuente de suministro; «puerto amigo más cercano»; varias banderas; bonos «una vez» (ya decidido: permanentes); el −2 de Italia; redespliegue italiano | 3, 6 | Por decidir con la fase; IE-R31 ya está decidido y se registra. **IE-R28 e IE-R29, en IE-3 (22 dic) con la lectura literal y su interruptor** (las llaves coloniales son fuentes; con una sola llave no hay fuente; el puerto de una menor aliada no es «amigo»); sin firmar |
| IE-R34 a IE-R37 | Seeking Aid; rendición y doble opción; «si Francia pierde una guerra»; Unstable Situation | 5, 6 | Por decidir con la fase |
| IE-R38 a IE-R42 | Acción extra de la GW; trincheras en el turno 0; estados de la trinchera; capital otomana tras Second Rome; orden de la GW con el Reino Unido neutral | 7 | Por decidir con la fase |
| IE-R43 | Tamaño de los mazos de NG | — | **Resuelto**: 8 por potencia y 9 Austria, en el reglamento y en los datos |
| IE-R44 | Erratas de referencias cruzadas | — | Solo documentación |
| IE-R45 | Ambigüedades que dependen del texto de las cartas | 0 | Los textos ya están: se listan al clasificar las cartas en IE-0. **Las de los NG, en IE-8 (22 dic)**: nueve lecturas con su interruptor en `victory.READINGS`, listadas en el avance de IE-8; sin firmar, salvo la sexta (2.2.2 y 2.2.3), que resuelve el texto del reglamento (24 dic) |

### 8.1 Contraste con el reglamento, las cartas y el módulo Vassal (21 de diciembre)

Contrasté IE-R1 a IE-R45 con el texto del reglamento, los textos de las cartas, las imágenes de las
cartas y las ayudas de juego del módulo Vassal oficial (versiones 1.0.0 y 1.1.0-b4). Resultado:
**14 resueltas** (R4, R18, R21, R22, R26, R32, R34, R35, R37, R39, R40, R42, R43, R44),
**22 con lectura probable** (R1, R5 a R17, R20, R23, R27 a R29, R33, R36, R41)
y **8 abiertas** (R2, R3, R19, R24, R25, R30, R31 ya decidida por el responsable, R38). R45 es mixta.
Cuatro propuestas de la tabla de arriba cambian (R1, R3, R9, R12; corregidas en la tabla).

Las tablas del juego (pistas de las hojas de potencia, Crisis, Flashpoint, alianzas de menores, tamaños
de mano) **coinciden** con `end_phase.py`, `battle.py` y `hand_sizes.py`, con estas excepciones:

| ID | Hallazgo | Qué hacer |
|---|---|---|
| IE-R46 | **Ejércitos indios con la India inestable**: 18.2.1 dice que les afecta *el modificador de estabilidad del Reino Unido*; 33.2.2 dice *−1 fijo*. El código sigue 18.2.1. Con estabilidad británica ≥ 3 da 0, con 0 da −2 | Decide la mesa; mi lectura: 33.2.2, la regla específica |
| IE-R47 | Estabilidad de la India: el reglamento usa un marcador de dos caras; el arte de la hoja británica muestra una pista 0 a 4 | El código sigue el marcador (el reglamento) |
| IE-R48 | Mano de obra por encima del tope: `end_phase.py` la recorta a 5 y el exceso se pierde | Confirmar con la mesa |
| IE-R49 | Dinamarca, tercera opción de alianza: «–» en el reglamento, «Alemania» en la ayuda de juego | Decide la mesa |
| IE-R50 | Mano de obra agotada (0): el −1 en batalla es solo en la GW (18.2.1, 27.6, ayuda); las hojas lo imprimen sin esa condición | El código debe aplicarlo solo en la GW; revisar en IE-5 |
| — | Datos: **IE-101** tenía en el catálogo el texto de otra carta (de otro juego) | **Corregido el 22 de diciembre** en `games/ie/catalog.json` (los textos ya están en el código) |
| — | Datos: a **IE-049, 087, 088, 089, 102, 105, 108 e IE-112** les faltaba en el catálogo el requisito de juego impreso en la carta | **Corregido el 22 de diciembre** en `games/ie/catalog.json` |
| — | No implementado: victoria automática por llaves y el +2 PV de Alemania con 6 o más llaves coloniales | Fase IE-6 |
| — | Erratas de las ayudas: la nota `**` de Crisis cita 22.3 (es 23.3); la ayuda cita [12.15] para CP Chain (es 12.14) | Solo documentación |
| — | IE-021 e IE-082 no tienen imagen en el módulo (la 21 duplica la 27): sus textos no se pudieron verificar | Pedir las imágenes |

El informe completo (citas literales, grado de certeza por decisión) se queda fuera del repositorio,
porque cita los textos de las cartas.

## 9. Cómo se demuestra cada fase

1. **Pruebas unitarias** de las funciones puras: secuencia, validador, relaciones, control, LoC y reglas de cada
   acción.
2. **Coherencia entre menú y servidor** (P1) para cada acción y cada fase.
3. **Bot de auditoría de IE** (`tests/ie_audit.py`, como `tm_audit.py`): partidas sintéticas completas por las
   vías del jugador. Invariantes:
   - nunca un estado sin nadie a quien esperar;
   - toda opción ofrecida se acepta;
   - nada ilegal se acepta en «exige»;
   - ninguna fuga de información (P13);
   - la repetición da la misma huella.

   Crece con cada fase: en IE-1 juega y pasa; en IE-2 recluta; en IE-5 declara guerras.
4. **Casos grabados por fase**, además de `ie_scripted_3turns.json`, que no se toca: una guerra, una batalla
   naval, la carta de Italia, una crisis y un turno de la GW.
5. **Los ejemplos del reglamento como pruebas de aceptación**:
   - ya hechos: 8.7, la batalla terrestre, la batalla naval y la Proyección de Poder del Reino Unido; desde el 22 de
     diciembre de 2026 también el asalto anfibio (19.10), Verdún (28.1, hasta las pérdidas: el texto que tenemos se
     corta), la mano de obra de Francia en 20.5 y el ejemplo balcánico de 23.3.3, en `tests/test_ie_war_leftovers.py`.
6. **Pruebas de propiedades** (P11) sobre tableros aleatorios.
7. **Navegador real** con dos o más jugadores en cada fase. La batería de humo de `e2e/castle` gana un caso de
   IE con impulsos.
8. **Staging en «avisa»** antes de cualquier «exige», con la lista de avisos revisada con la mesa de IE.

## 10. Interfaz de IE

- **El menú del impulso**: el mismo patrón que TM (§18 de `CASTLE_FASE2_DISENO.md`). Lleva una barra fija de «tu
  impulso» con los CP que quedan y el botón «End impulse»; es la misma barra que propongo para TM.
- **Los formularios de acción** viven en el panel del espacio del mapa. Muestran el coste, el porqué cuando algo
  no se puede y el aviso cuando la regla está en «avisa».
- **El moderador** tiene el tablero libre, el panel de modos de reglas, «responder por» y los relojes.
- **El diario**: cada acción deja **una** línea legible. Así se acaba con el silencio actual de las escrituras
  del mapa de IE, uno de los defectos que encontró la auditoría del diario.
- **Avance del 22 de diciembre de 2026** (la página de IE con el aspecto de la de TM, «siguiendo todas las
  premisas de lo que tenemos ahora en TM, incluidos los últimos cambios visuales»). Solo presentación y una ruta
  de lectura; ninguna regla cambia y las partidas sin `ie_seq` se ven igual que una con la secuencia apagada:
  - **La página como una mesa** (`tm-shell.js`, ahora para TM e IE): el mapa primero con sus pestañas
    (`#ie-tabs`), la mano debajo como fila de cartas (`_tmHandDock`, sin imagen impresa: la cara dice el nombre),
    y la columna lateral con el panel del impulso de `ie-impulse.js` (en `#ie-impulse`) y el diario. «← Back to
    map» y Escape vuelven al mapa. La caja de detonar la Gran Guerra pasa debajo de la mano y los objetivos.
  - **La cabecera**: las seis potencias en el orden de 4.3 (`sequence.ORDER`) con el nombre del jugador, sus PV
    (leídos de la pista de PV del mapa; un clic abre su Player Display), las cartas en la mano, «(you)» y quién
    actúa ahora (de `GET /ie/seq`, `waiting.who`). Sin la secuencia, nadie aparece «actuando».
  - **La barra superior** (`ie-shell.js`): la fase, a quién se espera y para qué; al que le toca, los CP que le
    quedan, «Actions ↓» (lleva al panel del impulso) y «End impulse» (pide confirmación si quedan CP), o «Play a
    card ↓» antes de jugar. Todo sale del menú del servidor (P1). El aviso de «tu turno» (título, icono y
    notificación) es el de TM.
  - **El diario** (`ie-journal.js`, dibujado por `tm-journal.js` con un esquema por juego): Summary, Detailed y
    Everything; agrupado por turno, por fase (Prep, Diplomacy, Action, End) y, en la Fase de Acción, por impulso
    (la carta, los CP, «✔» al cerrarse con `ie_seq_impulse_end`). La línea de CP (`ie_seq_cp_spent`) se pliega en
    la línea de la acción que la escribe al lado, si su tipo nombra la clase de CP (`recruit` → `ie_recruit…`) o
    está en la lista `ABSORB` del archivo: las acciones del mapa de IE-2 deben añadirse allí, y al nivel Summary.
  - **La bandeja de dados**: `GET /games/{id}/last-roll` (TM e IE; la de TM, `/tm/last-roll`, sigue igual). En IE
    da los dados de las reglas (`why` que empieza por «IE») y los del lanzador libre (cualquier número de caras).
    Una tirada nueva rueda en grande unos segundos, también la propia del lanzador.
  - **La carta al pasar el ratón**: IE no tiene imágenes de cartas; se muestra su texto del catálogo (nombre,
    tipo, CP y texto) sobre su número o su nombre en el diario, en la mano y en las pilas.
  - Pruebas: `tests/test_ie_dice_tray.py`; `e2e/castle/smoke.test.js` (`checkIeShell`, jugador y moderador).
  - Pendiente: imágenes de las cartas de IE (no están en el repositorio); los tipos de línea de las acciones de
    IE-2 en `ie-journal.js` (nivel y plegado de CP).
- **Avance del 22 de diciembre de 2026, segunda vuelta de pulido** (la página de IE al nivel de la de TM; solo
  presentación y una ruta de lectura; ninguna regla cambia, nada se escribe solo, y las partidas sin `ie_seq` no
  ven nada nuevo):
  - **Un solo panel de acciones por lugar, como en TM.** Antes el panel de un espacio tenía tres ranuras,
    llenadas por tres módulos con tres peticiones (`ie-move.js` → `GET /ie/move/place`, `ie-build.js` →
    `GET /ie/place-options`, `ie-influence.js` → `GET /ie/place/menu`), cada una con su cabecera y su «N CP
    left». Ahora un clic hace **una** petición, `GET /games/{id}/ie/place/actions?place=` (módulo nuevo
    `games/ie/place_panel.py`: junta las tres respuestas tal cual, sin decidir nada; P1 intacto), y
    `ie-place.js` las dibuja bajo una sola cabecera «📋 Actions here» con los CP que quedan: los grupos
    🚶 Move, 🏗 Build, 🕊 Influence, cada acción con su coste; las permitidas con aviso («warn») van con borde
    discontinuo y sus avisos, una vez cada uno, bajo el grupo; un grupo sin nada posible dice «Not now: el
    motivo»; y todo lo rechazado queda plegado en «Not possible here (n)», agrupado, con su coste y su porqué.
    La lógica de cada parte sigue en su módulo (`buildPart`, `influencePart`, `movePart`: qué muestra y qué
    envía un clic); las tres rutas viejas siguen (el menú del impulso, el bot y las pruebas las usan). En
    pantalla completa el panel flota sobre el mapa, como el de TM (antes empujaba el mapa fuera de la pantalla).
  - **El diario, nivel Summary**: entra una línea por cada acción de IE-2 a IE-8 que el servidor escribe y que
    faltaba: construir (`ie_recruit`, `ie_fleet`, `ie_fort`, `ie_ef`), influencia (`ie_influence`), pasos de
    estrechos (`ie_passage`), la Fase Final sin secuencia (`ie_end_phase_steps`), el Militarismo
    (`ie_militarism`), el descarte de la Fase de Preparación (`ie_prep_discard`) y el encendido de la secuencia
    (`ie_seq_switch`). Lo de detalle (avisos, cadena de CP, pasos de batalla, Resolución de Alianzas) queda en
    Detailed, ahora listado. `tests/test_ie_journal_levels.py` lee el backend (con `ast`) y exige que cada tipo
    `ie_*` que escribe tenga su nivel en `ie-journal.js`, y que las acciones de IE-2 a IE-8 estén en Summary: una
    línea nueva sin nivel hace fallar la prueba.
  - **La carta al pasar el ratón y el desplazamiento** (el arreglo de TM del 17 de diciembre, `_tmCardHover`):
    un desplazamiento en otro sitio (el diario o la columna lateral que se refrescan, una lista) ya no esconde ni
    mueve la carta; solo el desplazamiento de lo que contiene la carta la esconde (ya no está bajo el ratón), y el
    siguiente movimiento del ratón la trae de vuelta.
  - **Lo que estaba roto o feo** (capturas como jugador y como moderador): los botones de cada ficha del panel
    salían uno debajo de otro a todo lo ancho (la rejilla `.tm-acts` del menú de TM se aplicaba también al
    panel); las filas de influencia del panel del impulso, en la columna estrecha, partían «MPIT» letra a letra;
    las casillas de CP de «Declare war» y «Other» no dejaban ver el número; la lista de las últimas tiradas
    (bandeja de dados) a veces no se cerraba con un clic fuera (el clic llegaba antes que el temporizador que lo
    escuchaba; arreglado en `tm-dice.js`, común a TM e IE).
  - Pruebas: `tests/test_ie_place_panel.py` (la ruta nueva es exactamente las tres juntas; sin la secuencia,
    `{"on": false}`), `tests/test_ie_journal_levels.py`; el bot `tests/ie_audit.py` lee el panel como la página
    (`panel_reads`) y comprueba cada parte contra su ruta; `e2e/castle/smoke.test.js`: `checkIePlacePanel` (un
    clic, una petición, un panel con sus grupos y los CP dichos una vez), el panel sin impulso propio («Not
    now», «Not possible here») en `checkIeInfluence`, y en `checkIeCardPictures` la carta que sigue visible al
    desplazarse otra lista y se esconde al desplazarse la suya.

## 11. Los relojes en IE

- `waits.WAITING["ie"] = ie_waiting`. Los relojes del moderador funcionan como en TM, en cuanto exista `ie_seq`
  (IE-1). Antes no hay a quién atribuir la espera, porque los jugadores juegan en paralelo.
- **La Diplomacia de IE** también anuncia en orden de turno (11.1). Lleva la **misma puerta de «Listo»** que
  TM: con todos menos uno listos, empiezan los anuncios.
- El autor del juego sugiere limitar la Diplomacia a 10 minutos (nota de 11.2, B-8). Propongo mostrar al
  moderador el tiempo de negociación transcurrido, sin cortarla.
- **Hecho el 22 de diciembre de 2026**: la puerta (`games/ie/negotiation.py`), el tiempo de negociación junto
  a los relojes y a quién espera cada etapa (`games/ie/wait_who.py`). Ver el avance de IE-1.

## 12. Riesgos

1. **Las excepciones de las cartas.** Los textos ya están, pero mientras no estén clasificados, cualquier
   comprobación de IE-2 en adelante puede rechazar jugadas legales que una carta permite. Mitigación: IE-0
   obligatoria, y todo en «avisa» hasta medirlo.
2. **El tamaño.** IE-5 e IE-7 son grandes. Mitigación: criterios de salida por fase, revisión antes de IE-7 y
   la posibilidad de parar en cualquier fase con lo hecho funcionando.
3. **Las partidas en curso.** Mitigación: nada cambia sin el moderador (sección 6), y la repetición de los casos
   grabados como prueba de regresión.
4. **La paciencia de la mesa con los avisos.** Si «avisa» llena el diario de falsos positivos, la mesa dejará de
   leerlo. Mitigación: los avisos van a la lista de Problemas de la partida y no a cada línea; y se apaga el
   grupo de reglas que dé más del 5 % de falsos positivos en staging.
5. **Las decisiones sin dueño.** Mitigación: ninguna fase empieza sin sus `IE-R#` firmadas.

## 13. Lo que necesito del responsable para empezar

1. **Aprobar este documento** (o corregirlo), en particular el orden de las fases, la decisión del mapa (5.7) y
   la regla de las partidas en curso (sección 6).
2. ~~Las fuentes de IE-0~~: **ya están** (22 de diciembre). La Tabla de Crisis, las hojas de jugador con los
   umbrales de victoria automática y los umbrales de Flashpoints salieron del módulo Vassal oficial en IE-0
   (`games/ie/tables.py`); esta lista se quedó sin actualizar.
3. **Las decisiones** `IE-R19` a `IE-R21` (para IE-1) y `IE-R8`, `IE-R9`, `IE-R12` e `IE-R13` (para IE-2).
4. **Qué partidas de IE están en curso** y si su moderador querrá encender la secuencia a mitad de partida.

## IE-022 New Administration y los Objetivos Nacionales (arreglado el 22 de diciembre)

La carta: «Draw three NG cards. Secretly select one and return the other two to your NG deck. Then if you
have 4 NG cards return one to the deck.» Dos fallos, también en producción hasta el próximo despliegue:

- **Qué robo se está eligiendo.** La elección miraba solo si quedaba pendiente el robo de New Administration.
  Si el jugador hacía antes el robo del turno (turnos 1, 3 y 5), su elección se tomaba como la de la carta: no
  contaba para el turno y, en el turno 1, sin NG en la mano que devolver, no se podía elegir y el turno no
  avanzaba. Ahora `ie_ng_select` lo lee de la última línea `ng_drawn` del jugador en el diario, que ya decía cuál
  era (`new_admin`); mientras haya tres esperando no se puede robar otra vez, así que esa línea es la suya. No se
  guarda nada nuevo en el estado: las partidas en curso se arreglan solas y los casos grabados se repiten
  idénticos. El formulario de «reanudar» deduce cuál es; si se equivoca, el servidor lo dice y el formulario
  pide entonces la carta a devolver.
- **Devolver una de la mano solo con cuatro.** El código pedía siempre devolver una. Ahora solo si al quedarse
  la nueva el jugador tendría 4 (2.4: se puntúan tres); con menos, devolver una se rechaza con su motivo. El
  formulario solo pide la carta a devolver cuando hace falta.
- El bot de auditoría (`tests/ie_audit.py`) ya no rodea el fallo: hace el robo del turno y luego, si queda, el de
  la carta. Pruebas: `tests/test_ie_new_administration.py`.

### Partidas ya empezadas (22 de diciembre de 2026)

Lo que IE-4 e IE-6 hacen solos va tras un interruptor por partida, `ie_auto` (`sequence.AUTO`):
`end` (la Fase Final sola tras el último Militarismo, sus elecciones, Unstable Situation,
Metternich's Legacy, los Zuavos) y `move` (el menú deja de ofrecer declarar movimientos; una
construcción que mete tropas en un espacio sin control pone su marcador de pacificación). Una
partida nueva, o cuyo moderador enciende la secuencia a partir de ahora, los tiene los dos; una
que ya tenía la secuencia (la de staging) no tiene ninguno y sigue como antes, hasta que su
moderador los marque en el panel de impulsos (reglas `{"auto": [...]}` en `/ie/seq/switch`).
Las acciones nuevas (mover desde el mapa, pacificar, estrechos, la pestaña de PV) están en todas,
pero solo hacen algo cuando alguien las usa. IE-8 en "warn" solo escribe en el diario.

## De asistido a exige (23 de diciembre de 2026)

El responsable pidió pasar IE de «asistido» (los grupos en «avisa») a «forzado», como TM. Esto cambia P10: ya no se
promueve regla por regla con evidencia de partidas, sino que se separan las reglas en dos clases y solo una se
rechaza.

- **Inequívoca**: el catálogo o el texto de la regla lo dicen sin duda. En «exige» se rechaza al jugador, nunca al
  moderador (P9).
- **Lectura**: la comprobación descansa en una pregunta abierta a la mesa (1 a 109), en una decisión IE-R sin firmar,
  en un comentario READING del código o en una interpretación nuestra. Ante la duda, es lectura. En «exige» **solo
  avisa**, como en «avisa»; en «apagado» no dice nada. En el código, `sequence.problem(..., reading=True)` (una
  clave `reading` en el problema) y `sequence.judge`, que no rechaza nunca una lectura.

Todo rechazo de una regla en «exige» termina con la salida (P9): «Enforced rule: if the table rules otherwise, the
moderator does it by hand». Los rechazos duros (lo que el servidor no sabe aplicar) ya decían qué hacer.

### Qué partidas cambian

- **Las nuevas**, y las que su moderador enciende a partir de ahora, guardan `order`, `cp`, `influence`, `build`,
  `move` y `war` en «exige» (`sequence.NEW_RULES`). `vp` queda como estaba (su «exige» mueve la pista de PV, otro
  significado) y `gw`, en «avisa» (demasiadas preguntas abiertas).
- **Las que ya están en juego no cambian**: conservan las reglas que guardaron. Una partida con secuencia y sin
  `ie_rules` sigue leyendo «avisa» (`DEFAULT_RULES` no cambia y sigue siendo el valor por omisión de la lectura). Una
  partida que se vuelve a encender conserva los grupos que tenía guardados.
- **Las partidas sin `ie_seq`** siguen exactamente igual. El caso grabado `ie_scripted_3turns.json` se repite
  idéntico, y los casos `ie_seq_*` no se regeneraron: el arnés de repetición parte de la foto de génesis.
- El moderador puede volver cualquier grupo a «avisa» desde el panel de impulsos, como siempre. El panel dice ahora
  en una línea cuántas reglas de cada grupo son lecturas (`GET /ie/seq` → `readings`).

### Cuántas son lecturas

Se cuentan los lugares de `games/ie/*.py` que construyen un problema blando. Una lectura «cuando…» cuenta como una.
`tests/test_ie_enforce_defaults.py` los vuelve a contar desde el código y falla si `sequence.READINGS` se desvía.

| Grupo | Reglas blandas | Lecturas | Se rechazan en «exige» |
|---|---|---|---|
| order | 16 | 0 | 16 |
| cp | 16 | 6 | 10 |
| influence | 27 | 8 | 19 |
| build | 34 | 9 (3 solo en un caso) | 25 |
| move | 18 | 8 | 10 |
| war | 75 | 31 (10 solo en un caso) | 44 |
| gw (sigue en «avisa») | 14 | 4 | (10 si el moderador lo pone en «exige») |

Una más, la India tras su independencia (33.2.2, pregunta 93), es una lectura de grupo variable (el del llamador).

### order: qué se rechaza

Todo el grupo es inequívoco:

- jugar o pasar fuera del propio impulso (4.3);
- un segundo impulso con uno en marcha (12.0);
- jugar en la Diplomacia o después de la Fase de Acción (12.0);
- la Home Card sin elegir (11.2);
- jugar mientras sigue una guerra (12.17.2);
- el evento pendiente de otro primero (9.1.4);
- la tirada de Crisis que no hace el jugador activo (4.9.3).

Las cartas guardadas de más y la Home Card que queda en la mano al acabar la Fase de Acción son consecuencias (P3):
quedan en el diario, nunca se rechazan.

### cp

| Se rechaza | Solo avisa (lectura) |
|---|---|
| gastar más CP de los que tiene el impulso (12.1) | el coste fuera del rango cuando la acción es reclutar o declarar la guerra (12.1: descuentos de cartas como Naval Arms Race, pregunta 6, y excepciones de las cartas al declarar) |
| el coste fuera del rango en las demás acciones (12.1) | el tope de 4 CP de la Cadena (IE-R8, pregunta 2) |
| CP de evento con una carta jugada por CP (9.0) | «los CP de la Cadena pagan una sola acción» (12.14, cómo se reparte en el tiempo) |
| la acción especial de Austria por otra potencia (33.4) | un impulso que gasta la Cadena no le añade cartas (12.14 no lo dice) |
| más de 3 cartas en la Cadena; la Cadena no paga la Industrialización (12.14) | la Cadena se gasta con una carta jugada por CP; la carta de este impulso ya fue a la Cadena (12.14, los dos sobre el orden) |
| una carta por turno en la Industrialización; la carta entera; el otomano por Modernization (12.13) | |

### influence

| Se rechaza | Solo avisa (lectura) |
|---|---|
| una colocación y una retirada por impulso (12.5 y 12.6, IE-R9, firmada) | la LoC de la influencia (IE-R10, IE-R28, IE-R29; preguntas 19 a 21) |
| influencia en un espacio controlado o con la de otro jugador (12.5.1) | una sola influencia en África hasta la Conferencia de Berlín (pregunta 11) |
| espacio fuera de juego (3.4.5) | diplomacia en una menor aliada de otro jugador (pregunta 18) |
| diplomacia fuera de una menor, fuera del espacio con su nombre, o en uno con la de otro jugador (12.5.3) | The South fuera de la Guerra Civil Americana (pregunta 13) |
| nunca en Qing; Italia unificada va por el MPIT (12.5.3, 22.0); Italia en el MPIT solo unificada (8.5) | no se quita influencia de un espacio con una unidad de otro jugador (pregunta 12) |
| la alianza con una menor ya aliada de otro jugador (12.8) | tras la Conferencia de Berlín no se quita influencia en África (pregunta 11) |
| Hungarian Obstinacy, Incorporate (33.4) | quitar la alianza propia con 12.9 (pregunta 15) |
| una acción que ya es propia (12.1: «take it from the menu or the map») | **la edición a mano de los marcadores de influencia por un jugador (5.7, pregunta 88)** |

### build

| Se rechaza | Solo avisa (lectura) |
|---|---|
| reclutar fuera de una llave territorial propia y controlada, una llave colonial sin conexión con la capital (12.2, 3.2.1) | fuera de los espacios de casa o por encima de la mano de obra, para Rusia con Conquest of Central Asia en vigor (la extensión de la carta es nuestra) |
| ejércitos en bases navales (3.2.8); el apilamiento (5.5.1); un puerto con más de 4 unidades (5.5.4) | el tope de reservas, para el Imperio otomano (pregunta 8) |
| los ejércitos indios y de la Commonwealth (33.2); los ejércitos árabes y turcos (33.6) | flotas en una llave árabe (12.4 con 33.6) |
| la mano de obra (7.2) y el tope de reservas (7.3) para las demás potencias | la FE construida donde se podría mover; la FE movida a un espacio sin control o de una menor (pregunta 5, «amigo», P5) |
| el CE con un ejército propio; el segundo CE otomano con The Young Turks (12.2, 4.2) | el tope naval alemán (Continental Focus, pregunta 96) |
| puertos, mapa principal, acorazados y fichas de Naval Arms Race (12.4, 4.2); reacondicionar en un puerto propio de casa (12.4) | el fuerte en un espacio no controlado (IE-R12, pregunta 10) |
| fuertes: solo en el mapa principal, uno por espacio, 3 por jugador, nivel 3 solo con Impregnable (12.12) | «hay una guerra en marcha: no se construye» (15.2, preguntas 74 y 89) |
| mover una FE a un espacio que tiene otro jugador (12.10) | el tope de un ejército indio tras la independencia (33.2.2, pregunta 93) |
| los Zuavos y la FE colonial de élite (33.3, 5.1.5) | |
| reclutar o reacondicionar un beligerante en su maniobra (H-19, grupo `war`) | fuertes, FE y barcos nuevos de un beligerante en su maniobra (preguntas 74 y 89) |

### move

| Se rechaza | Solo avisa (lectura) |
|---|---|
| ejércitos en bases navales (3.2.8); el apilamiento y el puerto (5.5.1, 5.5.4) | el ejército que quedaría sin LoC (5.6.3; preguntas 22 y 23) |
| el CE que termina sin ejército (5.1.3) | el CE que queda solo y se elimina (5.1.3: es una consecuencia, P3) |
| redespliegue por tierra sin camino propio, o por mar sin un ejército amigo al que unirse (12.15) | «hay una guerra en marcha» (15.2, pregunta 74) |
| la entrada en un espacio (4.9.1) | estrechos y canales: los Dardanelos, Suez y Dinamarca (D-5 a D-7, pregunta 29) |
| una unidad terrestre por movimiento naval (12.3) | la distancia en NMP (preguntas 26 y 27) |
| pacificar un espacio de otro o dos veces por impulso (12.11) | pacificar sin influencia propia o con rebeldes (pregunta 31); donde otro tiene influencia (IE-R11, pregunta 30) |
| un beligerante en su maniobra que mueve en paz (H-19, grupo `war`) | |

### war

| Se rechaza | Solo avisa (lectura) |
|---|---|
| los objetivos de 13.0 a 13.3.1 (cuántos, del defensor, alemanes, de nacionalidad con ciudadanía plena, italianos, la capital, una llave en la conquista) | el objetivo de liberación «ni en rebelión ni casa original» (13.1; las excepciones de las cartas no están modeladas); el espacio de casa doble (13.1) |
| nunca contra EE. UU. ni la CSA (12.17.1); unificación solo de Alemania y Austria; los requisitos de Italia (13.2, 13.2.1) | los dos objetivos italianos adyacentes (pregunta 55) |
| declarar con CP o Home Card con la Tensión Mundial en 3 o más (12.17.1) | lo mismo cuando la carta del impulso se jugó como evento (el evento puede autorizarlo) |
| contra uno mismo (12.17); contra un aliado propio o una menor con la diplomacia propia (13.4); con una tregua en vigor (13.5) | contra la misma alianza, o contra un aliado o una menor con la diplomacia de un miembro (8.1.2: quién cuenta en cada alianza) |
| impulso de guerra fuera de turno con dos potencias (15.0) | fuera de turno con tres o más potencias (IE-R23, pregunta 57); quién juega por Italia (IE-R2, pregunta 48) |
| una acción con otra en marcha; sin presupuesto; la potencia fuera de la guerra (15.0, 14.3, 15.6) | pasar con presupuesto mayor que 2 (IE-R24, pregunta 52) |
| las bases navales, el apilamiento, el CE que termina sin ejército | el CE que queda solo (5.1.3, P3) |
| marchar más lejos de lo que permite el camino (15.2.4) | lo mismo cuando el destino está a 1 o 2 espacios y lo que falla es «despejado» (nuestra lectura); conexiones transmapa y del Transiberiano, entrada sin control (preguntas 62 y 63) |
| el ferrocarril con más ejércitos de los permitidos (15.2.5) | lo mismo para Rusia (el Transiberiano, pregunta 62); «sin ruta de ferrocarril» (pregunta 62); no mover dos veces una unidad en una acción |
| despliegue de reservas: cuántas, dónde, solo en el mapa principal (15.2.3) | el despliegue a un espacio sin LoC solo terrestre (15.2.3) |
| el movimiento naval desde una base; el puerto atacado; un puerto con más de 4 (15.2.1, 5.5.4) | los NMP y los estrechos en guerra (preguntas 26, 27 y 29) |
| el asalto anfibio (19.10); rebeldes y enemigos juntos (21.4); atacar a quien no es enemigo o un fuerte no enemigo (15.2.6) | el extra de la victoria decisiva (18.8, pregunta 65), en todas sus formas |
| la paz y la rendición: la capital ocupada, todos pasan, solo un beligerante principal, al inicio o al final (15.5) | la batalla naval libre (pregunta 73); la carta del defensor para el presupuesto (13.7, H-12, pregunta 54) |
| un beligerante en su maniobra que mueve en paz, recluta o reacondiciona (H-19, pregunta 74) | fuertes, FE y barcos nuevos en su maniobra (pregunta 89) |

### gw (sigue en «avisa»)

Ya marcadas como lecturas, por si el moderador lo pone en «exige»:

- el marcador de batalla de trinchera (IE-R40, pregunta 83);
- la rendición otomana (IE-R41, pregunta 84);
- la carta de combate frente a quién va (pregunta 104);
- los neutrales después de los beligerantes (27.4, pregunta 103).

La Crisis por debajo de 5 es inequívoca.

### Lo que sigue a mano

- (Los eventos y las respuestas ya no: véanse «Los eventos y las respuestas» y su avance del 28 de diciembre. La
  excepción de `free_edit.py` solo vale en partidas sin los eventos automáticos.)
- Las unidades, las pistas y el control movidos a mano: el tablero libre de siempre, sin juicio. (Desde el 30 de
  diciembre, solo el moderador: véase «Nada a mano para los jugadores», al final.)
- Las guerras coloniales (29.2), el bloqueo (29.1), las filas de la Crisis que la tabla deja a la mesa y todo lo
  que en este documento ya figura como «a mano».

### Avance del 23 de diciembre de 2026

- **Entra:**
  - las lecturas (`sequence.problem(reading=True)`, `ENFORCED_TAIL`, `notes`);
  - `NEW_RULES`, guardadas por `sequence_db.new_game` y al encender la secuencia;
  - `READINGS` en `GET /ie/seq` y la línea del panel del moderador (`ie-impulse.js`);
  - el panel de lugar y el menú siguen mostrando lo rechazado con su motivo, que ahora incluye la salida;
  - los cierres de la Fase de Acción anotan sus consecuencias también en «exige».
- **Archivos:**
  - `games/ie/sequence.py`, `sequence_db.py`;
  - las ayudas `_soft` y `_p` de `build.py`, `move.py`, `influence.py`, `war_moves.py`, `gw_db.py` y `gw_left.py`;
  - `war.py`, `war_db.py`, `war_loose.py`, `national.py`, `free_edit.py`;
  - `routers/ie_sequence.py` y `static/js/ie-impulse.js`.
- **Pruebas:**
  - `tests/test_ie_enforce_defaults.py`;
  - los módulos de prueba que suponían «avisa» lo declaran (`IE_RULES = IE_WARN`, que `conftest.py` aplica al
    crear la partida);
  - el bot de auditoría sondea una lectura (la edición a mano: aceptada, con su aviso en el diario, y el moderador
    deja el tablero como estaba; un rechazo sería un hallazgo READING) y deja de sondear el fuera de turno en guerras
    de tres o más;
  - la prueba de humo comprueba en la partida nueva que la carta de Alemania fuera de su impulso se rechaza con la
    salida, igual en el menú que en el servidor.
- **Preguntas nuevas:** 110 (en `CASTLE_IE_PREGUNTAS_MESA.md`).

### La mano ofrece solo lo jugable (24 de diciembre de 2026)

- Donde el grupo `order` está en «impide», la mano de un jugador muestra solo las jugadas que el servidor aceptaría
  ahora: por CP, por evento o ninguna; en este último caso la carta sale apagada y dice por qué. En «avisa» u «off» no
  cambia nada, y el moderador conserva todos los botones.
- Los botones y la jugada usan **el mismo juicio** (`sequence_db._verdict`; `hand_options` para la mano, `check_play`
  para la jugada). Una prueba compara una respuesta con la otra (`tests/test_ie_hand_options.py`).
- Las cartas de respuesta y de combate conservan siempre su evento: el servidor no conoce su momento (A-12, A-13).
- Give, Show y Discard siguen en la mano, a diferencia de TM: IE no tiene todavía otro sitio para ellos. (Desde el 30 de
  diciembre, con todo automático, solo Show.)
- **Corregido de paso:** una carta solo de respuesta o de combate (New Rifles y otras) jugada por sus CP en el propio
  impulso se anotaba como respuesta: ni ocupaba el impulso ni daba los CP. 9.1.2 y 9.1.3 hablan de sus eventos.

### Lo que encontraron las partidas de prueba: cartas y secuencia (24 de diciembre de 2026)

Un agente jugó las cartas con el catálogo real. Corregido (una prueba por cada punto en `tests/test_ie_play_findings.py`):

- **Pase automático (12.0):** no llega mientras queda por robar la carta de un evento que roba; se mira al cerrar el
  impulso. Quien CASTLE pasó por tener la mano vacía vuelve a jugar si recibe una carta. Quien pasó por sí mismo, no.
- **Tensión Mundial en 5 (23.0):** la barra espera la tirada de Crisis; el impulso y el turno no se cierran sin ella
  («impide») o dejan aviso («avisa»).
- **IE-021 e IE-027** en Industrialización tienen éxito sin tirar. IE-027 delante de otra potencia sigue a mano.
- **IE-069, IE-070, IE-079 e IE-231** salen del juego, o no entran, cuando su texto lo dice. **IE-082** retira a Bismarck
  al acabar el turno donde la Fase Final es automática; en las demás partidas lo recuerda el diario.
- **IE-006** deja jugar en el acto la carta recuperada; **IE-002** no.
- **IE-016:** sus CP no reclutan ejércitos nuevos. **IE-049:** Baviera bajo Austria cuenta como aliada en los objetivos.
- **«Playable by»:** el evento que no es de esa potencia solo se juega por sus CP.
- **Mano inicial del Reino Unido:** 4 cartas (33.2.2), no 3. Solo partidas nuevas.
- **Preguntas nuevas:** 112 y 113.

## La guerra, las batallas navales y la Gran Guerra tras las partidas de prueba (24 de diciembre de 2026)

Lo que hallaron los jugadores de prueba, contrastado con el reglamento. Pruebas: `tests/test_ie_war_findings.py`.
Lo automático va detrás de `ie_auto` («war» o «gw»); lo que rechaza al jugador solo avisa en «avisa», y al moderador
nunca se le rechaza.

- **El fin de la guerra (15.5, 16.0)**: una guerra que acaba en una batalla terrestre sigue sola a su paz, y el
  impulso no se cierra (problema blando del grupo `order`) mientras su guerra esté en curso (12.17.2).
- **El turno de la GW (27.7)**: quedarse sin cartas no es pasar y ningún jugador avanza el turno; lo hace el Paso
  de Invierno. Nadie roba cartas GW por su cuenta (26.0) y quien se rindió no recibe carta (30.1).
- **Trincheras (28.1)**: ganar en un espacio con trincheras no obliga a retirarse, no quita el fuerte y no da la
  batalla extra de 18.8: queda el marcador (28.1.1, 28.1.4). La batalla dentro de un mismo espacio (28.1.2) no la
  juega el servidor (desde el 28 de diciembre sí, con el nivel del fuerte de 28.2: ver el avance de IE-7).
- **Estabilidad en la GW (30.0)**: el servidor resta o devuelve los niveles por llaves perdidas o recuperadas,
  derrotas decisivas de dos o más unidades y acorazados perdidos; sin «gw» en `ie_auto`, una línea lo recuerda. Una
  partida que ya estaba en la GW parte de las llaves que tenga perdidas en ese momento, sin cambios.
- **Fin de la GW (31.0, 2.2.2)**: también cuando a una alianza le queda una sola potencia y no hay neutrales.
- **Bandos**: el jugador que ayuda a un menor atacado es el beligerante principal (13.3); solo apoyan los ejércitos
  amigos (18.3); el ejército vencido se retira también a espacios de un aliado (18.7); los aliados de la guerra
  interceptan y prestan sus puertos, y cuenta quien ocupa el puerto (19.2). El ejército de un menor en rebelión es
  enemigo de los beligerantes (21.2).
- **Tratados**: a un aliado eliminado solo se le piden los objetivos que son suyos (16.1.6), y una llave colonial es
  la que no tiene camino por tierra a su capital (16.2.5).
- **La declaración por evento (14.3)**: la carta da a la guerra sus CP impresos y declarar no le cuesta CP.
- **Movimiento naval (15.2.1, 19.1, 19.2)**: no se atraviesa sin parar una caja donde se pueda interceptar; si no
  hay batalla se sigue con el mismo movimiento; tras una batalla evitada no se sigue.
- **Alemania (33.1)**: su primer Desplegar Reservas de la guerra, o del turno 0 de la GW, es gratis.
- **Batallas en paz (12.16)**: con la secuencia encendida, fuera de una guerra y de la GW, solo se ataca a rebeldes,
  por tierra y en el propio impulso. Una guerra llevada a mano (solo en el libro de CP) queda libre. El CP no se cobra
  solo.


## Lo que encontraron las partidas de prueba: la página (24 de diciembre de 2026)

Pruebas: `tests/test_ie_page_findings.py`. Lo que rechaza al jugador solo avisa en «avisa», y al moderador nunca.

- **Carta propia (11.2)**: con las dos aún en la mano no se juega ninguna, tampoco la que es de respuesta.
- **Descarte por estabilidad (10.4)**: solo hasta que acaba la Diplomacia (problema blando del grupo `order`).
- **Fase Final**: el Militarismo (20.1, solo con los fuertes propios) y el objetivo nacional se eligen en el panel de
  la secuencia, que es adonde lleva «Mostrar».
- **Cartas de respuesta y de combate**: siguen disponibles, pero ya no son el botón principal fuera de su momento.
- **Botones de batalla libre**: desactivados, con el motivo que da el servidor (12.16, 15.2.6).
- **Nombres**: la barra, los dados y el diario dicen el nombre impreso de casillas y unidades, no su clave interna.

## Los eventos y las respuestas (27 de diciembre de 2026)

Sustituye a lo que decía «Lo que sigue a mano» sobre los eventos y las respuestas.

### El motor de eventos (`events.py`)

- Cada carta es una función sobre `Ev` (`events_cards.py`; Italia en `events_italy.py`; el mazo de la Gran Guerra en
  `events_gw.py`). Lee el mapa, tira, pregunta y cambia el tablero solo con las primitivas de `Ev`.
- Una pregunta detiene la función hasta que alguien contesta, quizá horas después. Cada primitiva guarda su resultado en
  la historia del evento; al seguir, la función corre otra vez desde el principio y lo ya hecho se devuelve sin
  repetirse. Por eso todo lo que decide el curso de un evento pasa por una primitiva.
- El estado vive en `ie_event`: una pila (un evento que provoca otro lo resuelve antes de seguir) y una cola (los
  descartes simultáneos, 9.1.4). La cola es privada: puede nombrar una carta jugada boca abajo.
- Las preguntas son las de siempre (`end_db`, clase `ev_…`): mismo formulario, misma espera en la barra de arriba, mismo
  moderador contestando por otro y mismos valores por omisión al avanzar el turno.
- Si CASTLE cambia una carta mientras su evento está abierto, la historia no casa: el resto queda para el moderador y el
  diario lo dice.
- Los PA de un evento llevan escrito para qué sirven; `actions` rechaza el gasto en otra cosa.
- La mano, el menú y la jugada se juzgan en un solo sitio (`sequence_db.play_problems`).

### Las ventanas de respuesta (`responses.py`)

- Momentos: pérdida de estabilidad, tirada de Crisis, tirada de pacificación, comienzo del impulso de otro, declaración de
  guerra, Paso de Alianzas, Paso de Maniobra, derrota de Francia, batalla naval, batalla terrestre, dados ya tirados
  (IE-305) y retirada (IE-306).
- Lo que espera detrás sigue solo cuando todos han contestado: el evento, la acción que el jugador ordenó o el paso
  siguiente de la guerra o de la batalla.
- `ie_resp` no sale nunca del servidor. La espera pública dice «Possible responses are awaited» sin nombres; los relojes y
  los avisos van a quien toca, en privado (`waits.private_now`).
- Modos: `ask` (por omisión), `always`, `never`; y silencio por carta, para el turno o para siempre.

### Preguntas con página propia

El empate de la Resolución de alianzas (8.6) y los objetivos de New Administration (IE-022) se contestan fuera de las
preguntas del evento. `wait_who.asked_apart` dice a quién se espera, y el empate se contesta también en la secuencia de
juego. Lo encontraron las partidas de prueba: la mesa parecía esperar al jugador del impulso.

### Lo que sigue a mano

- De la Gran Guerra, nada desde el 28 de diciembre (ver el avance de IE-7).
- Un evento abierto mientras CASTLE cambia esa misma carta: se detiene, el diario lo dice y el moderador lo completa.

### Avance del 28 de diciembre de 2026

Con `events` en `ie_auto`; las demás partidas siguen igual.

- **Objetivos nacionales (`goals.py`).** Al estallar la Gran Guerra, cada potencia con menos de tres roba tres y guarda uno,
  en privado (25.5). Después se revelan y se puntúa. El tope de tres vale en todo robo (20.11). Francia puede revelar
  Napoleon's Legacy en la propia declaración de guerra.
- **Victoria.** La pista de PV se mueve sola cuando las reglas puntúan, repone el marcador que falte y retira el duplicado. El
  diario nombra al ganador, y la victoria automática (2.2.4) se comprueba tras cada acción.
- **Efectos que duran (`card_rules.py`).** La Guerra Civil estadounidense, los bóxers, el ejército ruso de Asia Central,
  Impulsive Ruler por sus PA y Japón antes de Meiji son preguntas que hacen los módulos de construcción, movimiento,
  influencia y guerra. Los marcadores de Yihad se ofrecen en la ventana de cada batalla (`jihad.py`).
- **Panel de efectos.** `effects.in_force` añade lo que dura y no es un interruptor. Ya no queda ningún efecto como simple
  recordatorio.
- **Marcadores oficiales que no están en el tablero** (Suez, India, Ciudad de la Luz, industria, alianza, MPIT de Italia):
  vuelven a su sitio y el evento sigue.
- **Estado nuevo, opcional al leerlo:** `ie_goals_due` y, en la paz de una guerra, `peace.asia`.
- **Pruebas:** `test_ie_byhand_c.py`. Preguntas a la mesa: 145 a 155.

### Partidas ya empezadas

`events` y `responses` son dos nombres más de `ie_auto`. Las partidas que no los tienen siguen igual, y los siete casos
grabados se repiten idénticos. El moderador los enciende por separado; los eventos ya jugados no se tocan. Las claves nuevas
(`ie_event`, `ie_resp`, `gw.blockaded`…) son opcionales y solo se escriben con los interruptores encendidos.

### Pruebas

- `test_ie_events.py` juega cada carta del mazo con el tablero inicial y con uno más poblado, contesta al azar y comprueba
  que el tablero queda sano; `test_ie_events_cards.py`, `test_ie_events_gw.py` y `test_ie_responses.py`, lo que dice cada
  carta y lo que la mesa puede ver.
- `ie_audit.py` contesta ventanas y eventos, busca fugas de información y sabe jugar la Gran Guerra (`--gw`, `--war-rate`,
  `--seconds`).

### Nada a mano para los jugadores (30 de diciembre de 2026)

El dueño preguntó si IE quedaba del todo automatizado y si ya estaban cerradas las vías para hacerlo a mano. No lo estaban:
con todo en «impide», un jugador podía quitar un ejército ajeno arrastrándolo, sumarse PA de Industrialización, gastar una
Cadena de PA o empezar la Gran Guerra con un botón. Ahora, como en TM:

- **Cuándo.** `sequence.closed`: la secuencia encendida, el mapa en uso, **todos** los automatismos de `ie_auto`, entre ellos
  el nuevo `board`, y el grupo `order` en «impide». También durante la Gran Guerra. Si falta algo, algo se hace aún a mano y
  la partida queda abierta como antes.
- **Qué se rechaza a un jugador (403).** Editar el tablero o cualquier variable, los PV y las cartas por repartir (`PATCH
  /variables`; lo que la página devuelve sin cambiar pasa); robar, dar, descartar, recuperar o devolver cartas; mover una
  carta de la mesa; escribir líneas en el diario; las cadenas, los PA y la ficha automática de Industrialización; la
  tecnología de combate y los efectos duraderos; los botones de la Fase Final y de la Resolución de Alianzas; empezar la Gran
  Guerra; poner un marcador de trincheras; y sumar «otros modificadores» a una batalla, porque el servidor ya los conoce
  todos (cartas de combate, Yihad, línea de comunicación cortada, desembarco, mano de obra agotada).
- **Qué sigue igual.** Las acciones, enseñar cartas, los regalos de cartas acordados en la Diplomacia (11.1), el descarte de
  la Preparación (10.4), el Militarismo y los dados sueltos.
- **El moderador conserva todo**, desde su asiento. En el de una potencia ve lo que ve ese jugador, y además las correcciones
  de esa potencia (sus PA, sus cartas). El botón de la Gran Guerra pasa a su asiento.
- **La página** esconde esos controles (`ie-map.js`, `ieClosed`). El jugador lee sus PA de Industrialización y su cadena.
- **Partidas empezadas.** Las que ya tenían la secuencia no tienen `board`: siguen abiertas hasta que su moderador lo marque.
  Encender la secuencia lo enciende con todo lo demás.

**Lo que faltaba para poder cerrarlo.** Al quitar «otros modificadores» se vio que la mesa corregía aún a mano cinco
características nacionales. Con `nat` en `ie_auto` ya las aplica el servidor (`national.py`, `test_ie_national_left.py`):

- **Ejército profesional (33.2):** +1 del 1.er ejército británico en la fuerza principal, antes de la Gran Guerra.
- **Mantener el statu quo (33.2, 8.1.1):** el Reino Unido, atacado y beligerante principal, puede llamar también a los
  jugadores neutrales. Estos rehúsan sin coste. Al que tiene una tregua con el atacante no se le pregunta.
- **Árbitro de Italia (33.4):** hasta que Italia se unifique, Austria puede liberar espacios italianos sin rebelión.
- **Tierra quemada (33.5):** la primera clave que Rusia pierde en la Gran Guerra no le cuesta estabilidad.
- **Autonomía local (33.6):** perder Tunisia o Tripoli en la Gran Guerra no le cuesta estabilidad al otomano.

En las dos últimas, recuperar lo que no costó nada tampoco da estabilidad (pregunta 194 de la mesa).

Pruebas: `test_ie_closed.py`, y el probador `ie_audit.py` intenta esas vías en cada turno. Cierra la pregunta 88 de la mesa.

## Reglamento 1.1 (marzo de 2026)

CASTLE se programó con el reglamento de noviembre de 2025. Desde el 31 de diciembre de 2026 aplica el 1.1, **también en las
partidas empezadas**, por decisión del responsable del proyecto: no hay interruptor. Una partida guardada carga igual y las
preguntas que ya estaban abiertas se contestan como antes. El texto del reglamento no está en el repositorio.

| Regla | Qué hace CASTLE ahora | Dónde |
|---|---|---|
| 12.2, 12.4, 12.8, 22.5 | un jugador construye también las unidades de sus potencias menores aliadas, en sus casillas natales; un CE por menor; Polonia, con su límite | `build.py` |
| 12.3 | salir de un puerto a aguas europeas va incluido en el único NMP; una unidad de tierra viaja sin escolta; en paz termina el impulso en un puerto propio | `move.py`, `war_moves.py` |
| 12.10 | una EF va también a una casilla natal o con marcador propio, aunque haya rebeldes | `build.py` |
| 12.13.1 | el evento obligatorio que se da al otomano lo lleva a cabo él | `events_cards.py`, `sequence_db.py` |
| 12.17 | la declaración de guerra se lleva todos los PA de la carta: no se declara con parte ya gastada | `war_db.py` |
| 13.2.1 | con marcador en uno de los dos estados italianos se puede nombrar a cualquiera de los dos; el atacante se alía con él | `war.py` |
| 13.4.4 | China atacada en una guerra de conquista: su ejército, a plena fuerza, en la llave atacada; quien la ayuda gana un marcador de +1 carta | `war.py` |
| 13.4.5 | dos menores atacadas a la vez, una con aliado: ese jugador se alía también con la otra | `war.py` |
| 14.1 | dos jugadores atacados a la vez acuerdan quién es el defensor principal; si no, decide el atacante | `war.py` |
| 15.6 | la potencia fuera de combate es neutral hasta el final de la guerra; sus unidades de tierra esperan en una casilla natal suya, sin límite de apilamiento | `war_extra.py`, `relations.py` |
| 16.1.4, 16.2 | una opción de tratado como máximo sobre cada enemigo no principal; en una paz negociada, con su consentimiento | `war.py`, `war_extra.py` |
| 16.2.4 | la defensa justa puede liberar una casilla | `war.py` |
| 18.1 | una sola carta de combate por bando y batalla (la Yihad es un marcador y va aparte) | `responses.py` |
| 19.61, 19.8 | una unidad de tierra sorprendida sola en el mar se elimina; tras una victoria decisiva se sigue solo por aguas europeas | `war_moves.py` |
| 22.3.1 | Italia y el otomano aliados: Italia pasa a neutral y no ataca | `events_italy.py` |
| 27.2 | el evento de una carta de la Gran Guerra ocurre después de la acción del impulso | `gw_left.py` |
| 32.1 | EE. UU. entra con cuatro unidades navales (dos si no se ha jugado Dreadnought) | `events_gw.py` |
| 33.2.2 | India o Bengala ocupada: India inestable; las dos, independiente | `national.py` |
| 33.4 | las unidades de una menor incorporada a Austria se eliminan | `nonplayer.py` |

**Pendiente del autor:** el modificador de −1 de los ejércitos indios (33.2.2).

Pruebas: `test_ie_v11.py`, y las de `test_ie_events_gw.py`, `test_ie_move.py` y `test_ie_byhand_b.py`.
