# CASTLE Fase 2: hacer cumplir las reglas en la fase de Acción

Documento de diseño. Estado: **aprobada, con las decisiones del responsable del proyecto del 19 de noviembre** (sección 9). Base: `develop` con la Fase 1 completa. Continúa `docs/CASTLE_FASE1_DISENO.md`.

## 1. Objetivo

La Fase 0 graba cada partida y la Fase 1 separó de la base de datos las reglas de las fases del turno (Diplomacia, Primavera, mecánica de cartas, Invierno). Lo que queda sin reglas es el corazón del juego: **la fase de Acción**. Hoy, mover, combatir, asediar o cambiar el control de un espacio son ediciones libres del mapa que el navegador guarda tal cual.

La Fase 2 hace que el servidor **conozca y aplique** esas reglas, poco a poco y sin quitarle a la mesa su flexibilidad:

1. **Cerrar primero los huecos de integridad**: todo el azar en el servidor y todo valor que el servidor usa, calculado por el servidor.
2. **Acciones del servidor en lugar de ediciones libres**: mover, combatir, asediar y cambiar el control son peticiones que el servidor valida y aplica, con sus dados.
3. **Siempre con una salida «a mano»** para el moderador y, según el juego, para el jugador: lo que el servidor no sabe resolver (un evento de carta que rompe la regla, una errata, un caso no previsto) se hace a mano y queda en el diario como tal, igual que las tiradas del Invierno de TM.

Lo que la Fase 2 **no** hace: no convierte CASTLE en un motor que juega solo, no cambia la manera de jugar de forma asíncrona sin una decisión explícita (sección 9) y no cambia dónde se guardan los datos.

## 2. Lo que hay hoy (verificado en el código, 19 de noviembre de 2026)

### 2.1 Lo que el servidor ya hace en la fase de Acción

| Juego | Qué | Dónde |
|---|---|---|
| Todos | Jugar, descartar y pasar una carta, con sus comprobaciones y su destino; límite de administración al pasar; pase automático con la mano vacía | `deck_engine.play_card`, `end_turn`, `games/common/cards.py` |
| Todos | Dados genéricos con el generador verificable; diario | `POST /games/{id}/dice`, `/message` |
| Todos | Tras guardar el mapa: valores derivados (PV de TM y PIP, tamaños de mano de TM e IE), fusión a tres vías, defensa contra el borrado del mapa, cerrojo por partida | `derived.py`, `merge3.py`, `games.py` (`_refuse_map_wipe`), `locking.py` |
| TM | Tirada de combate (batalla, asalto, intercepción, evitar batalla) con las reglas de dados (13.2, 13.3, 14, 15.1) | `POST /tm/combat`, `tm_combat_roll` |
| TM | Cartas de respuesta (Brujería), sucesiones y efectos de eventos, límite de 2 cartas de casa por turno | `deck_engine.py` |
| TM | Vigilantes del mapa: rendiciones, tratados, victoria automática | `tm_watch_power_status`, `tm_watch_treaties`, `tm_watch_autowin` |
| PIP | Un evento no ocurre dos veces por turno; cartas alineadas; Court Intrigues; Caballería | `deck_engine.py`, `games.py` |
| IE | Cadenas de CP (máximo 2 cartas), pista de Industrialización, detonación de la Gran Guerra, Objetivos Nacionales | `gameplay.py`, `deck_engine.py` |

Además, el servidor ya tiene, por la Primavera de TM, piezas que sirven para la Acción: amistad y guerra entre potencias, límite de formación según los líderes, la búsqueda de caminos por espacios amigos y la copia del servidor de las reservas de fichas (`games/tm/spring.py`: `_friendly`, `_at_war`, `formation_limit`, `destinations`, `_solve`, `_remake`).

### 2.2 Lo que solo existe en el navegador

| Juego | Regla | Dónde | Tipo |
|---|---|---|---|
| TM | Destinos de un movimiento | `tm-map.js` `neighbours`, barra de movimiento | Sugerencia (hay «a cualquier otro sitio») |
| TM | Retorno de las cajas de guerra (20.9), unidades de tierra que no acaban en el mar, Naos construidas, bloqueo de asentamientos | `finishMove` | **Único sitio** |
| TM | Reservas de fichas al mover o cambiar fuerzas | `solve`, `remake`, `shiftUnits` | **Único sitio** en la Acción |
| TM | Resolución de una menor (influencia, modificadores, empates) con dados del servidor | `resolveMinor` | **Único sitio** |
| TM | Bodas y muertes de la Tabla de Bodas; PV de Cartografía | `weddingRoll`, `deathRoll`, `marry`, acción `cart` | **Único sitio** |
| TM | Nao construida al azar | `tm-map.js:799` | **`Math.random` del navegador** |
| IE | Los ejércitos no entran en bases navales (3.2.8); colocación en pistas y focos de tensión | `moveTo`, `allowedAt` | **Único sitio** |
| IE | Llaves territoriales y coloniales (3.2.1) y proyección de poder (3.3.1): el navegador mueve los marcadores de pista **que el servidor lee para el tamaño de mano** | `keyCounts`, `syncKeyTracks`, `powerProjection`, `syncDerived` | **Único sitio, y alimenta un valor del servidor** |
| IE | Descarte de estabilidad de la Fase de Preparación (10.4), una vez por fase | `prepDiscard` | **Único sitio** |
| PIP | Solo barcos y líderes navales en el mar; ajuste de fichas al dividir | `_pipExecuteMove`, `_pipCounterFit` | **Único sitio** |
| PIP | Resolución de una menor | `_pipMinorDoResolve` | **Único sitio, con `Math.random` del navegador** |
| PIP | Condiciones, destino y efectos de las cartas especiales (Roland, Hospital, Fuego griego, Lanfranco, Simonía…) | `PIP_SPECIAL_CARDS` | **Único sitio** |
| PIP | Comercio, religión al cambiar el control, cisma, excomunión, prisioneros, reformas, abadías, pista normanda | `castle-app.js` | **Único sitio** |

### 2.3 Lo que es libre por completo

En los tres juegos, añadir, quitar, voltear y mover fichas a cualquier sitio, decidir quién controla un espacio, aplicar las bajas y las retiradas tras una batalla, y los asedios, el combate naval y la piratería (de los que no hay código). En TM, además, el combate se tira en el servidor pero **con las fuerzas que manda el cliente**, sin comprobarlas con el mapa, y sus bajas y cambios de control se aplican a mano. En IE y PIP no hay ningún combate en el servidor.

### 2.4 Lo que no existe en ningún sitio

- **Un registro de CP disponibles** por impulso: jugar una carta por CP solo escribe `ops_used` en el diario; ninguna acción consume CP. Lo más parecido son las cadenas de IE, que reciben un número de CP **que manda el cliente**, sin relación con la carta jugada.
- **Un orden de impulsos en la fase de Acción**: hoy los jugadores juegan en paralelo y cada uno pasa cuando quiere. Los órdenes de impulsos existen solo en la Diplomacia, las Headlines, la Primavera y los Edictos.
- **El texto de las reglas** de TM e IE en el repositorio: hay ayudas de juego en imagen y los datos del tablero (espacios, conexiones, mares, catálogo de fichas, líderes con sus valores), y la ayuda de PIP en texto. El catálogo de cartas se importa por CSV y no está versionado.

## 3. Principios

| # | Decisión | Motivo |
|---|---|---|
| G1 | **Integridad antes que comodidad**: el primer trabajo es que el azar y los valores que el servidor usa no salgan del navegador | Es lo que ya causó incidentes (PV de TM en noviembre, mapa borrado de PIP) y lo que da sentido al azar verificable de la Fase 0 |
| G2 | **Una acción del servidor por cada cosa que hace un jugador** (mover, combatir, asediar, controlar), con sus reglas en `castle/games/<juego>/action/` y el marco de la Fase 1 (núcleo funcional o puerto) | Las acciones quedan validadas, con sus dados, en el diario y reproducibles; el navegador las pide en lugar de editar el mapa |
| G3 | **Dos grados por regla: «avisa» y «exige»**. Con «avisa», el servidor acepta pero marca en el diario que la jugada no cumple la regla; con «exige», la rechaza con el motivo. Cada regla empieza en «avisa» y pasa a «exige» cuando los datos de partidas reales confirmen que no da falsos positivos | Evita bloquear partidas por un error del código o por un evento de carta no previsto; la grabación de la Fase 0 dice qué avisos saltan en partidas reales |
| G4 | **Siempre una salida «a mano»**: el moderador puede hacer cualquier cambio como edición libre, y queda en el diario como hecha a mano | Los juegos tienen cientos de cartas que rompen reglas; ningún motor las cubre todas a la primera |
| G5 | **Una sola fuente de verdad** para cada regla: en el servidor. Si el navegador necesita la misma cuenta para mostrarla, su copia se comprueba contra la del servidor en las pruebas (como los PV y los tamaños de mano) | Las copias que divergen fueron la causa de los PV que saltaban de 17 a 18 |
| G6 | **El reproductor sigue siendo la red**: cada regla nueva se ejecuta contra los casos congelados y las partidas grabadas en modo regresión; lo que cambia es exactamente lo que la regla debe cambiar, y se explica en el commit | Es el método de la Fase 1, ahora para cambios de comportamiento intencionados |
| G7 | **TM como piloto, luego IE y PIP**, y dentro de cada juego, de lo más mecánico a lo más interpretativo | TM es el juego con más reglas ya en el servidor y más partidas; el piloto valida el marco antes de extenderlo |

## 4. El modelo de una acción

```
POST /games/{id}/<juego>/action/{kind}       (mover, combatir, asediar, controlar…)
  → carga el estado (adaptador de la Fase 1)
  → rules.validate(estado, acción)           → [] | [problemas]
  → según el grado de cada regla: rechazar ("exige") o seguir anotando ("avisa")
  → rules.apply(estado, acción, rng)         → nuevo estado + eventos del diario
  → guardar, derivados, vigilantes (como hoy)
```

- **Las decisiones de los jugadores son parte de la acción**, no ediciones posteriores: qué unidades mueven, qué bajas se eligen, hacia dónde se retira. Cuando hay que preguntar a otro jugador (bajas del defensor, retirada), la acción queda **pendiente** de su respuesta, como hoy los rescates o las tiradas del Invierno con elección.
- **El mapa sigue guardándose en `game_variables`** (`tm_markers`, `ie_markers`, `pip_markers`): no cambia el almacenamiento (decisión E7 de la Fase 1).
- **La edición libre del mapa sigue existiendo** para el moderador y para lo que aún no tenga acción; cuando una regla pasa a «exige», la edición libre que la saltaría queda solo para el moderador.

## 5. Las partidas en curso y los jugadores

- **Una regla nueva rige desde que se publica**; lo jugado antes no se revisa. Las partidas en curso siguen jugándose; si una regla en «exige» bloquea algo que la mesa necesita, el moderador lo hace a mano.
- **Antes de publicar cada paso, el ensayo de lanzamiento** (`docs/RELEASE_REHEARSAL.md`) sobre una copia de producción dice, partida por partida, qué cambiaría.
- **Los avisos se ven en el diario** («movimiento fuera de las reglas: …») y en el panel de Problemas del administrador, para que la mesa los discuta.
- **El navegador deja de ofrecer «a cualquier otro sitio»** a los jugadores solo cuando la regla correspondiente pasa a «exige».

## 6. Plan de entrega

| PR | Contenido | Criterio de aceptación |
|---|---|---|
| 1 | **Todo el azar en el servidor**: la resolución de las menores de PIP (hoy con `Math.random` del navegador), la Nao al azar de TM y cualquier otro azar del navegador que aparezca | Ningún `Math.random` decide nada en el juego; las tiradas salen del generador verificable y se reproducen |
| 2 | **Valores que el servidor usa, calculados por el servidor**: las pistas de llaves y la proyección de poder de IE (que hoy mueve el navegador y el servidor lee para el tamaño de mano), con la misma comprobación de equivalencia que los PV | El servidor ignora esos marcadores enviados por el navegador; equivalencia comprobada en posiciones aleatorias |
| 3 | **Resoluciones del navegador al servidor**: menores de TM y PIP, bodas y muertes de TM, Cartografía, descarte de estabilidad de IE (10.4) | Misma salida que el navegador en partidas reales y aleatorias; el navegador solo muestra |
| 4 | **Combate de TM desde el mapa**: las fuerzas se leen de `tm_markers` en el espacio (no del cliente), y las bajas, la retirada y el control se aplican por el servidor con las elecciones de los jugadores | Casos congelados con batallas; las batallas de partidas grabadas dan el mismo resultado de dados |
| 5 | **Movimiento de TM**: validación de destinos, reservas de fichas, retorno de cajas de guerra, unidades en el mar, en «avisa» | Avisos medidos en partidas reales antes de pasar a «exige» |
| 6 | **Asedios, combate naval y piratería de TM** (no existen hoy en ningún sitio) | Reglas escritas desde el reglamento con pruebas por caso |
| 7 | **IE**: movimiento (bases navales, colocación) y combate | Igual que 4 y 5 |
| 8 | **PIP**: movimiento, combate (no existe hoy), cartas especiales al servidor | Igual que 4 y 5 |
| 9 | **CP e impulsos** (solo si se decide, sección 9): registro de CP disponibles por carta jugada, consumidos por las acciones | Según la decisión |

Los PR 1 a 3 cierran huecos de integridad y no cambian la forma de jugar; son los primeros porque protegen las partidas de torneo desde ya. Del 4 en adelante cambian lo que el jugador hace, y cada uno pasa primero por «avisa».

## 7. Cómo se demuestra cada paso

1. **Antes de tocar una regla**, se amplía el guion de partidas (`tests/make_cases.py`) para que la ejercite y se congela un caso con el código anterior.
2. **Para una separación** (PR 1 a 3, cuando el resultado no debe cambiar): diario y huellas de estado idénticos al código anterior, más pruebas diferenciales sobre posiciones aleatorias, como en la Fase 1.
3. **Para una regla nueva** (PR 4 en adelante): pruebas por caso desde el reglamento; reproducción en modo regresión de todas las partidas grabadas, que dice exactamente qué jugadas habría cambiado la regla; y esa lista se revisa con alguien que conozca el juego antes de pasar a «exige».

## 8. Riesgos

1. **Las reglas son muchas y las cartas las rompen.** Por eso «avisa» antes de «exige» y la salida a mano siempre.
2. **Texto de las reglas.** Para TM e IE solo hay ayudas en imagen y datos del tablero; escribir combate naval, asedios o piratería sin el texto exacto es adivinar. Hace falta acceso al reglamento (sección 9).
3. **Jugar en paralelo frente a impulsos.** Hacer cumplir el orden de impulsos haría más lenta una partida asíncrona; no hacerlo deja el registro de CP a medias. Es una decisión de diseño del juego, no técnica.
4. **Dos copias de una regla** (servidor y navegador) que divergen. Mitigación: G5, con pruebas de equivalencia.
5. **La Fase 0 y la Fase 1 aún no están en producción**, y no se publicarán hasta que el responsable lo indique (sección 9): los avisos de G3 se miden en las partidas de staging.

## 9. Decisiones del responsable del proyecto (19 de noviembre de 2026)

1. **Estado de cada juego, más que prioridad.**
   - **TM** es el más maduro: el que antes puede llegar a hacer cumplir todas (o casi todas) sus reglas. Sigue siendo el piloto.
   - **IE** también puede llegar a hacerlas cumplir del todo o casi, aunque el responsable no lo ha jugado.
   - **PIP** es un juego propio, aún en alfa, y va a cambiar: sus reglas se automatizan con cautela, sabiendo que cambiarán.
   - **VQ** se usa en un torneo de seis partidas que terminará, y pasará a Rally the Troops de forma oficial: **no se invierte en automatizarlo**.
2. **Grados**: primero **avisar** de que algo es ilegal sin bloquearlo; más adelante, **rechazarlo**. El **moderador** puede siempre mover cosas a mano.
3. **Impulsos**: la fase de Acción va, en general, **en orden de impulsos**; pero hay **cartas de respuesta y de combate que se juegan fuera del propio impulso**, y alguna carta de respuesta puede **cambiar el orden o saltarse a un poder**. El PR 9 (CP e impulsos) tendrá que modelar el impulso en curso, las ventanas de respuesta fuera de turno y los saltos.
4. **Reglamentos**: el de TM está en el Drive del responsable (`TM_Rules_Final_Low-Res.pdf`, con el libro de escenarios, la ayuda de batallas terrestres y las hojas de referencia). El de IE no se ha encontrado todavía (en el Drive solo están las hojas de cartas de IE); pendiente de localizar.
5. **Producción**: **no se publica nada** salvo errores graves hasta que el responsable lo indique. Mientras, los avisos de G3 se miden en staging.

## 10. Estado

**PR 1 hecho (19 de noviembre): todo el azar en el servidor.**

- **TM, Nao construida al azar**: cuando hay varias libres, la elige un dado del servidor con tantas caras como Naos libres (con una sola, no se tira). La tirada va al diario con su motivo.
- **PIP, resolución de una menor**: los dados de cada potencia los tira el servidor, por el mismo camino que ya usaba TM para sus menores; la página aplica esos dados. La lógica de quién gana sigue en el navegador hasta el PR 3.
- Se quita `_pipRndDie`, que no usaba nadie.
- **Una prueba impide que vuelva**: falla si el código de las páginas usa `Math.random` para cualquier cosa que no sea el identificador de una petición.
- Comprobado en un navegador real: los dos flujos, con la tirada del servidor en el diario y el resultado aplicado igual al que vio el jugador; las pruebas de humo de los cuatro juegos, en verde.

**PR 2 hecho (19 de noviembre): las pistas de llaves y la proyección de poder de IE, del servidor.**

- `castle/ie_tracks.py` cuenta las llaves territoriales y coloniales (3.2.1) y la proyección de poder (3.3.1) desde el mapa, igual que lo hacía la página, y después de cada escritura pone en su sitio los marcadores de llaves de cada jugador y el de proyección de poder de todos (antes solo lo movía el navegador del propio jugador). Va antes que los tamaños de mano, que leen la pista de llaves coloniales. El diario lo dice («From the map: …»).
- **Comprobado contra el navegador**: 400 tableros aleatorios generados y contados por `ie-map.js` en una página real, 2 400 comprobaciones (cada tablero, cada jugador): **ninguna diferencia** entre el servidor y la página. 120 de esos tableros quedan como prueba permanente (`tests/data_ie_tracks_browser.json`). La disposición impresa de 1850 no necesita ninguna corrección.
- **Caso congelado de IE regenerado** (`ie_scripted_3turns.json`, mismos 175 comandos): el guion cambia el control por la API, sin la sincronización del navegador, y ahora el servidor mueve las pistas. El diario, comparado con el código anterior, es idéntico salvo tres líneas nuevas que mueven las llaves territoriales de Austria y Rusia; ningún tamaño de mano cambia.
- **Corregido después (20 de noviembre), con el reglamento de IE (v1.1) en la mano**, en el servidor y en la página a la vez:
  - **3.3.1**: el tope de la proyección de poder (el doble de las unidades navales) **cuenta también las de las menores aliadas**. Una menor es aliada de un jugador cuando su marcador de diplomacia está por la cara de aliado (12.8) en un espacio de esa menor. Las unidades reducidas cuentan (12.4).
  - **33.6**: para OT, Túnez y Trípoli **no dan proyección de poder** (como ya no contaban como llaves) si no llega a ellos por tierra. En la disposición inicial no llega: OT deja de contar el Mediterráneo Occidental hasta que tenga ese enlace (su valor inicial es 0 de todos modos, porque empieza sin barcos en el mapa).
  - Comprobado de nuevo contra la página con las reglas nuevas: 600 tableros, 3 600 comprobaciones, **ninguna diferencia** (con menores aliadas en 312 casos y Túnez o Trípoli sin enlace en 1 061); la prueba permanente se regeneró. Ningún caso congelado cambia.
  - **Supuesto (el responsable del proyecto no juega IE y deja la decisión aquí; pendiente de confirmar con quien lo juegue)**: los **puertos** de una menor aliada **no** dan proyección de poder al jugador. 4.7.3 dice que el jugador no controla esos espacios y solo los cuenta para *dominar* flashpoints contando espacios; la proyección de poder se construye con puertos que el jugador controla (3.3.1) y se domina comparando valores.
  - Sin contar: la alineación de Italia unificada, Japón o EE. UU. en la pista de alianzas no se trata como alianza de menor.


**PR 3 hecho (20 de noviembre): las resoluciones del navegador, al servidor.**

- **TM, estado diplomático de una menor (21.6, 21.7), hecho.** `castle/games/tm/minors.py` decide quién tira (los de Activar y luego el de Desactivar, en el orden de la menor, que es también el del empate; con un evento de un jugador, salvo para el Papado, solo los de su nivel de influencia o más, y si está solo arriba gana sin tirar), suma dado, influencia y modificador, y aplica el resultado: la menor resuelta en el turno con su influencia, su aliado (o el aliado del Papado y el nuevo Papa) y sus espacios en el mapa pasan al nuevo aliado o vuelven a la menor. La Curia Romana devuelve los marcadores a sus casillas iniciales y no la deja resuelta. Quien le declaró la guerra sigue sin marcador (9.4).
  - Una sola acción del servidor (`POST /games/{id}/tm/minors/resolve`): valida (ya resuelta, Papa o Curia fuera del Papado, evento sin jugador, modificadores), tira los dados con el generador verificable, guarda y escribe **una** línea en el diario con el detalle de cada tirada. Antes la página hacía hasta cuatro escrituras sueltas (el Papa, las menores, el aliado del Papado o la menor otra vez, los marcadores del mapa) y hasta tres líneas de diario; si una fallaba a medias, la partida quedaba a medio resolver. ahora la página elige el modo y los modificadores, enseña el resultado y recarga.
  - **Comprobado contra la página**: el traspaso de espacios del servidor, frente a `setMinorControl` de `tm-map.js` en una página real, en 500 tableros aleatorios (marcadores de control añadidos al azar, las seis menores, aliados de antes y de después al azar): **ninguna diferencia** en los 532 espacios traspasados. La decisión del ganador es una traducción directa, con pruebas por caso (empate, Desactivar gana, modificadores, victoria directa, evento por nivel, Papado, Curia, guerra declarada).
  - Comprobado en un navegador real: Venecia (todos), Nápoles (evento de España, gana directo) y Papado (nuevo Papa con empate a tres), con el aviso, el mapa, el botón desactivado y el diario correctos. La partida se reproduce idéntica con el comando nuevo (prueba en `test_replay.py`).
- **TM, bodas reales (19), Tabla de Muertes y Cartografía (16.6), hecho.** `castle/games/tm/weddings.py` decide, con los dados del servidor, la tirada de boda (2D6 + el modificador de la dote: +4 para el heredero Juan con 1 PC, la dote menos uno para los demás; 9 o más los casa, 1 PV para España y alianza dinástica con la casa del pretendiente; si no, la dote se queda), la boda inmediata de Isabel y Alfonso con la Paz de Alcaçovas, la Tabla de Muertes (un dado por cada miembro en riesgo, una vez por turno; una boda aplazada pierde su dote si muere uno de los dos), Francia aislada (las tres alianzas dinásticas a la vez, 1 PV a España una vez por turno) y el PV de Cartografía (solo quien exploró la zona, uno por jugador y zona, dos marcadores en las zonas 1 a 4, A y B, uno en las 5 a 8). Dos acciones del servidor (`POST /games/{id}/tm/weddings` y `/tm/cartography`), cada una con una sola escritura y una línea de diario. La dote sigue siendo una edición de la página (es el gasto de PC de Promover el matrimonio).
  - **Comprobado contra la página**: las reglas de estado (quién vive, el pretendiente de cada hija o hijo, los matrimonios vigentes, las alianzas dinásticas, el modificador de la dote) en 3 000 estados aleatorios leídos por la propia `wedFrom` de la página: **ninguna diferencia**. 300 quedan como prueba permanente (`tests/data_tm_weddings_browser.json`). En un navegador real: una boda lograda, una aplazada, la Tabla de Muertes con la dote perdida, el botón desactivado después y el PV de Cartografía, con los PV recontados. La partida se reproduce idéntica (prueba en `test_replay.py`).
  - **Encontrado y corregido en las dos partes**: si una edición libre dejaba a una hija «casada» con alguien que no es pretendiente, la página contaba una alianza dinástica con una casa inexistente (y podía dar por aislada a Francia con dos alianzas reales). Ahora solo un pretendiente puede ser cónyuge, en la página y en el servidor.
- **PIP, estado diplomático de una menor, hecho.** `castle/games/pip/minors.py` decide quién tira (las cinco potencias, o con un resolutor las que igualan o superan su influencia con los modificadores; solo arriba, gana sin tirar), suma dado, influencia, modificadores y el +1 de Polonia para quien controla Hungría, desempata (Activar y luego Desactivar, en el orden de la menor) y aplica: control al ganador de Activar o a nadie, la menor resuelta en el turno, y la religión del nuevo controlador (la de Bizancio es ortodoxa tras el Cisma; sin controlador conserva la suya; los Fatimíes siempre musulmanes). Una acción del servidor (`POST /games/{id}/pip/minors/resolve`) que guarda, reparte la carta natal de la menor en la misma transacción y escribe una línea de diario. Antes eran dos escrituras del tablero, otra llamada para la carta natal y dos mensajes.
  - **Comprobado contra el código anterior de la página**: el `_pipMinorDoResolve` de antes, ejecutado con los mismos dados en 4 000 estados aleatorios (1 230 con cambio de religión, 361 victorias directas, 585 empates, 338 con el +1 por Hungría): **ninguna diferencia** en control, resuelta ni religión, y el texto del diario **idéntico carácter por carácter** (antes en dos mensajes, ahora en una línea). 300 casos quedan como prueba permanente (`tests/data_pip_minors_old_page.json`).
  - **Una carrera cerrada**: la página manda la resolución por la misma cola que sus guardados, así que un cambio de influencia aún en camino llega antes al servidor; comprobado en un navegador real (tres clics de influencia y resolver al instante: el servidor resolvió con la influencia nueva). La partida se reproduce idéntica (prueba en `test_replay.py`).
- **IE, descarte de la Fase de Preparación por estabilidad (10.4), hecho.** Antes eran tres escrituras sueltas de la página (el descarte al azar, el marcador de estabilidad o la India, y la nota de «hecho este turno»); si fallaba una a medias, la carta se perdía para nada. Ahora es una acción del servidor (`POST /games/{id}/ie/prep-discard`, `castle/games/ie/prep.py`) que hace las tres cosas en la misma transacción y escribe una línea de diario.
  - **Cambio de comportamiento, a propósito**: la página descartaba la carta aunque la estabilidad ya estuviera en 6, o la India ya estable, sin ganar nada. El servidor lo rechaza antes de tocar la carta, y la página ya no ofrece el botón en esos casos.
  - Comprobado con pruebas por caso, por la ruta (una carta menos, el marcador sube, el segundo intento se rechaza sin perder carta, el moderador no puede), en un navegador real y en la reproducción.
- **Balance del PR 3**: ninguna resolución de las que existían solo en la página decide ya en el navegador. Las páginas eligen (el modo, el resolutor, los modificadores) y muestran; el servidor tira, decide, guarda una vez y escribe una línea. Dos defectos encontrados por el camino y corregidos (el cónyuge que no es pretendiente en TM; la carrera entre un cambio de influencia y la resolución en PIP) y uno evitado (la carta perdida en IE).

## 11. PR 4a: el movimiento hacia el enemigo y la batalla campal en TM (diseño, 20 de noviembre)

**Fuente**: el reglamento impreso de GMT (`TM_Rules_Final_Low-Res.pdf`), 3.1, 6.1, 9.2, 11, 13 a 14.1, comparado con el manuscrito de 2022; y los textos de las 21 cartas de respuesta y de combate (n.º 42 a 62), leídos de sus imágenes. Donde el impreso cambia el manuscrito, manda el impreso: Torrential Rains en lugar de «Storm» (13.1 paso 4), intercepción hacia un espacio fortificado vacío (13.2), artillería y caballería cuentan en el límite de cuatro (13.4 y 14.1), la unidad que sobrevive a una eliminación mutua (14 paso 8).

**Decisiones del responsable (20 de noviembre)**: ventanas de cartas con la opción A (cada jugador con derecho contesta «paso» o juega; solo los que la regla o la carta permiten en cada ventana); orden de impulsos fijo (Musulmán, Portugal, España, Francia, 3.1); bajas automáticas si solo hay una elección posible, si no se espera sin límite y el moderador puede elegir por el jugador; por omisión lucha todo, y las cartas pueden cambiarlo; asedio y asalto quedan para el PR 4b.

**El detonante es cualquier movimiento terrestre**, no solo el que entra donde hay enemigos: la intercepción (13.2) se da también hacia un espacio vacío si hay una pila enemiga en guerra adyacente al destino. El servidor recibe el movimiento; si nadie puede interceptar ni hay enemigos en el destino, lo aplica sin más; si no, abre la secuencia.

**La secuencia** (una acción pendiente en `game_variables.tm_engagement`, con cada paso en el diario):

| # | Paso (regla) | Quién actúa | Ventana de cartas |
|---|---|---|---|
| 1 | Declarar formación y destino; 1 o 2 CP (13.1) | el que mueve | |
| 2 | Torrential Rains (13.1 paso 4; carta 59) | los demás jugadores | sí |
| 3 | Intercepciones, en orden de impulsos, una pila cada vez; tras una con éxito ya no intenta otra potencia (13.2) | los jugadores con pila en guerra adyacente que puede interceptar | tras un fallo: Ambush (48), cualquier jugador |
| 4 | La formación entra en el destino; si hubo intercepción, a la batalla | | |
| 5 | Evitar batalla, por potencia con unidades en el destino, en orden de impulsos; automático si todas ya perdieron una batalla en el impulso (13.3) | cada potencia defensora | tras un fallo: Organized Retreat (54), cualquier jugador; tras un éxito: Cavalry Pursuit (50, opción 2), el que mueve si tiene caballería |
| 6 | Replegarse a la fortificación, sin dados: espacio fortificado, controlado por el defensor o su aliado, 4 unidades o menos (artillería y caballería cuentan); todas juntas (13.4) | quien controla el espacio | |
| 7 | Respuestas antes de la batalla: Nobles Return Home (53), Mercenary Militias (61) (14 paso 1) | cualquier jugador, en orden de impulsos | sí |
| 8 | Carga de caballería (14 pasos 2 y 3) | atacante, luego defensor | |
| 9 | Cartas de combate del atacante (14 paso 4) | el atacante | sí; cada carta jugada abre la cancelación (Ambush opción 2, Witchcraft), cualquier jugador |
| 10 | Cartas de combate del defensor (14 paso 5) | cada jugador con unidades defensoras | ídem |
| 11 | Tirada (14 paso 6), con la misma fórmula de hoy | | después: Leadership (51), los dos bandos; Cavalry Pursuit (50, opción 1), el vencedor con caballería superviviente |
| 12 | Vencedor (empate: el defensor) y bajas (14 pasos 7 y 8): la primera, caballería si cargó; de las demás, la mitad (a la baja) regulares o caballería si se puede; repartidas entre potencias aliadas; automáticas si solo hay una elección | cada bando | |
| 13 | Captura de líderes de un bando eliminado (14 paso 9) | | |
| 14 | Retirada (14.1): hasta 4 unidades a la fortificación si el que la controla perdió; el resto a un único espacio adyacente legal; el atacante vuelve por donde vino; sin espacio legal, eliminadas y líderes capturados | el perdedor | |
| 15 | Si fue en un espacio fortificado y ganó el atacante: ¿asedio? (14 paso 11). En el 4a solo se anota; el asedio es del 4b | | |

**Efectos de las cartas en el 4a**: automáticos los que solo cambian números o un resultado (Ambush, Organized Retreat, Arquebusiers, Favorable Terrain, Fierce Defense, Surprise Attack, Leadership, Cavalry Pursuit); los que hacen elegir unidades (Heavy Cavalry, Nobles Return Home, Mercenary Militias) los aplica el jugador eligiendo las unidades en el diálogo; Torrential Rains se anota (los CP no se llevan hasta el PR 9; un movimiento de un espacio sigue siendo legal bajo la carta). Cualquier carta no prevista: «otro efecto», con ajuste a mano y nota en el diario.

**Fuera del 4a**: asedio, asalto, fuerzas de socorro y romper un asedio (4b); combate naval y piratería (PR 6); las guerras exteriores (20.9).

**PR 4a, paso 1 hecho (20 de noviembre): todo movimiento de TM pasa por el servidor.** Decisión del responsable: cualquier movimiento, no solo el terrestre. `castle/games/tm/moves.py` hace lo que hacía `finishMove` de la página (vuelta de las cajas de guerra 20.9, cajas que no admiten unidades, unidades de tierra que no acaban en el mar, la caja de Naos construidas, una Nao en un asentamiento de su dueño 18.7, y el reparto de fichas con el solucionador del mapa) y `POST /games/{id}/tm/move` lo guarda con una línea de diario. La página manda el movimiento tras cualquier guardado pendiente y recarga; sus comprobaciones quedan solo para mostrar destinos y repartos.
- **Comprobado contra el código de la página**: su propio `finishMove`, en una página real, en 4 500 tableros y movimientos aleatorios (2 103 movimientos hechos, con divisiones y uniones de fichas, y el resto rechazados por 23 motivos distintos): **ninguna diferencia** en el mapa resultante, la línea de diario ni el texto del rechazo. 200 casos quedan como prueba permanente (`tests/data_tm_moves_page.json`). En un navegador real: un movimiento hecho y uno rechazado; la reproducción, idéntica.
- **Encontrado de paso**: las pruebas leen la base de datos de `CASTLE_TEST_DATABASE_URL`, no de `DATABASE_URL`; varias pasadas «en Postgres» de este PR corrieron en realidad sobre SQLite. Repetida la batería completa en Postgres de verdad: todo en verde.
- Siguiente: la secuencia de 13.1 sobre esta acción (intercepción, evitar batalla, replegarse, batalla campal).

**PR 4a, paso 2 hecho (21 de noviembre): la secuencia de 13.1 hasta la batalla, en el servidor y apagada por omisión.** `castle/games/tm/engagement.py` (reglas) y `engagement_db.py` (puerto). Un movimiento terrestre de un espacio por una conexión abre la secuencia si en el destino hay enemigos o al lado hay una pila que puede interceptar; si no, el movimiento se hace sin más. Pasos: Torrential Rains (los demás jugadores), intercepciones en orden de impulsos (13.2 impreso, con Ambush tras un fallo, cualquier jugador), entrada (captura de un líder enemigo solo en un espacio no fortificado, con el PV de la primera captura), evitar batalla (13.3, con Organized Retreat y, si el que mueve tiene caballería, Cavalry Pursuit con sus pérdidas), replegarse a la fortificación (13.4; asedio si el que mueve tiene más unidades, guardado en `tm_sieges` para el 4b; si no, vuelve o sigue). Si quedan enemigos fuera, se detiene en «battle», que es el paso 3. Las pérdidas se aplican solas cuando solo hay una forma de tomarlas. Una secuencia a la vez; mientras tanto no se acepta otro movimiento; el moderador puede contestar por un jugador y cerrarla.
- **Apagada por omisión** (`game_variables.tm_rules.engagement`) hasta que la batalla y la interfaz estén hechas: ninguna partida de staging cambia todavía.
- 14 pruebas sobre el mapa real con dados fijos: intercepción con éxito, fallida, con Ambush; orden de impulsos y una sola potencia; nunca a través de un paso; evitar batalla, Organized Retreat, Cavalry Pursuit con pérdidas automáticas; líder solo capturado; replegarse con asedio y sin él; más de cuatro luchan fuera; Torrential Rains solo para los demás; una a la vez y el cierre del moderador; y las rutas, sobre la posición de 1470 (Portugal de Trujillo a Sevilla).
- **Supuestos anotados**: la excepción de 13.3 (evitar batalla automático si toda la pila ya perdió una batalla en el impulso) no se aplica aún, porque el impulso no se lleva hasta el PR 9; los independientes (21.8) no abren la secuencia todavía.

**PR 4a, paso 3 hecho (21 de noviembre): la batalla campal (14 y 14.1 impresos), aún apagada por omisión.** `castle/games/tm/battle.py`, a continuación de la secuencia: respuestas que cambian las unidades (Nobles Return Home, Mercenary Militias, cualquier jugador), carga de caballería (atacante y defensor), cartas de combate del atacante y de cada jugador defensor con su ventana de cancelación (Ambush, Witchcraft, cualquier otro jugador), la tirada con la fórmula ya comprobada contra el reglamento y los efectos de las cartas (Arquebusiers, Favorable Terrain, Fierce Defense, Heavy Cavalry, Surprise Attack), Leadership, vencedor (el empate es del defensor), bajas con las restricciones del paso 8 (la primera de caballería si cargó, la mitad regulares o caballería, repartidas entre aliados con un dado para la impar; solas si solo hay una forma), eliminación mutua (conserva una unidad quien tiró más dados), captura de líderes con el PV de la primera, Cavalry Pursuit del vencedor, retirada (hasta cuatro a la fortificación propia; el resto a un solo espacio legal, el atacante por donde vino; sin espacio legal, eliminadas y líderes capturados) y la comprobación de asedio del paso 11.
- 15 pruebas de la batalla sobre el mapa real con dados fijos (una por regla o carta) y una prueba de reproducción de una batalla completa por las rutas, desde la posición de 1470: idéntica.
- **Una regla que las pruebas hicieron visible**: un atacante que pierde vuelve al espacio del que vino solo si ese espacio es suyo o de un aliado (14.1, «no puede retirarse a un espacio controlado por otra potencia»); si vino de un espacio enemigo, sus unidades quedan eliminadas. Es lo que dice el reglamento, y conviene que la mesa lo sepa.
- Siguiente: la interfaz (paso 4) y encender la secuencia.

**PR 4a, paso 4 hecho (21 de noviembre): la interfaz.** Sobre el mapa de TM, un panel muestra el movimiento que se está resolviendo, el paso con su regla, a quién espera y, a quien le toca, los controles de ese paso (pasar o jugar la carta de la ventana, interceptar y con qué, evitar batalla y adónde, replegarse, cargar, cartas de combate, elegir bajas, retirarse). Todos los jugadores con derecho a una ventana ven los mismos botones de carta, la tengan o no: la mano no se delata; el servidor rechaza la carta que no se tiene. El moderador contesta por quien toque, cierra la secuencia y tiene el interruptor por partida («El servidor resuelve los movimientos hacia el enemigo… · beta»). Cada paso tiene su línea en el diario.
- Comprobado en un navegador real: con el interruptor encendido, Portugal de Trujillo a Sevilla con los botones del propio panel, de principio a fin (Torrential Rains, evitar batalla, la ventana anterior a la batalla, cargas, cartas de combate, la tirada, Leadership, bajas elegidas y automáticas), sin errores en la página.
- **El interruptor sigue apagado por omisión**: el responsable decide cuándo encenderlo, partida por partida o para todas.

**Encendido para todas las partidas de TM (21 de noviembre, decisión del responsable).** La secuencia de 13.1-14 rige en toda partida de TM salvo que su moderador la apague (`game_variables.tm_rules.engagement = false`, la casilla sobre el mapa). Por ahora solo en staging: producción no cambia hasta que se despliegue; **al desplegar, este valor por omisión irá con el resto**, y hay que decidirlo entonces. Comprobado en una partida nueva sin tocar nada: la casilla aparece marcada y un movimiento hacia el enemigo abre la secuencia.

**Ventanas de cartas con ajuste privado (21 de noviembre; aprobado por el responsable para después del 4a).** `castle/games/tm/windows.py`. Cada jugador decide en privado, por grupo de ventanas (Torrential Rains; Ambush; Organized Retreat; Cavalry Pursuit; antes de la batalla; sus cartas de combate; cancelar una carta de combate; Leadership), si se le pregunta: «solo si tengo una carta que sirva» (por omisión), «siempre» (para farolear: una pausa no dice nada de su mano) o «nunca». Una ventana espera solo a quien quiere que se le pregunte; si nadie, se cierra al momento. Mientras una ventana está abierta, el estado público no dice a quién espera (`schemas._scrub_game_variables`; también las respuestas de las rutas); cada jugador sabe solo si le preguntan a él (`GET …/tm/engagement/mine`), y el moderador ve a quién. Las decisiones propias de un jugador (interceptar, evitar batalla, cargar, las bajas, la retirada) siguen preguntándose siempre y son públicas.
- Los ajustes son privados (`tm_window_cfg`, en el registro de claves privadas y fuera de toda respuesta).
- Comprobado con tres navegadores a la vez (España, Portugal y el moderador): España, que pidió que se le preguntara antes de cada batalla, tiene los botones; Portugal solo ve «esperando una posible carta (no se muestra quién)»; el moderador ve que se espera a España; el estado público no lo dice.
- **Defecto encontrado y corregido de paso**: tras «quedarse a luchar» en vez de replegarse a la fortificación, la secuencia quedaba en «batalla» sin esperar a nadie (la partida se habría quedado parada hasta que el moderador la cerrara). Ahora la batalla se abre al momento; tiene su prueba.

## 12. PR 4b: asedio y asalto en TM

**Decisiones del responsable (23 de noviembre)**: el bloqueo naval como dice el reglamento (no como la ayuda de juego); «impulso anterior» y «un asalto por impulso» medidos con las cartas jugadas y los pases del sitiador en el turno, hasta que el PR 9 lleve el impulso, y empezando en «avisa»; la línea de comunicación (12.1) empieza también en «avisa». Orden: 4b-1 el asedio, 4b-2 el asalto, 4b-3 las fuerzas de socorro.

**4b-1 hecho (23 de noviembre): la vida del asedio.** `castle/games/tm/sieges.py`.
- **Empieza** al replegarse los defensores (13.4, 14.1; ya en el 4a) y, nuevo, al entrar en una fortificación **vacía** del enemigo o independiente (15.1: también hay que sitiarla en un impulso antes de asaltarla en otro). Cada asedio guarda quién sitia, desde qué turno y en qué impulso del sitiador.
- **Se recuenta tras cada escritura** (como los PV). Termina: tomado (el espacio pasa al sitiador), levantado (no queda sitiador) o **roto** (15.3: los sitiadores ya no superan a los de dentro; caballería y artillería cuentan). Al romperse, el sitiador se retira a un espacio adyacente legal: solo si hay uno, sin preguntar; sin ninguno, eliminados y líderes capturados; con varios, elige él (aviso y botón sobre el mapa). Quién está dentro se calcula cada vez a partir del espacio, no de lo guardado al empezar.
- **Los sitiados no pueden moverse** (15): por ahora, aviso en el diario si lo hacen.
- **Invierno**: la sección 18 no habla de asedios; lo que dice (18.5) es que las unidades en una fortificación que su potencia no controla vuelven a casa, así que el asedio termina. Excepciones donde pueden quedarse: Canarias (18.5, 21.8), y L'Aquila, Atella y Otranto tras sus eventos (21.7, 20.2); ahí el asedio se mantiene y el recuento lo acaba si se van.
- **Encontrado en el navegador y corregido**: un asedio empezado sobre una fortificación vacía nunca se rompía si un evento metía defensores, porque «los de dentro» eran los guardados al empezar (nadie). Tiene su prueba.
- Comprobado: 8 pruebas sobre el mapa real (entre ellas la ruta) y, en un navegador real, el ciclo completo en Gibraltar: empieza vacío, un evento mete tres castellanos, se rompe, Portugal elige entre Ceuta y Jerez y se retira.

**4b-2 hecho (23 de noviembre): el asalto (15.1).** `castle/games/tm/assault.py`. El detonante es el botón «Asaltar (1 CP)» de cada asedio, para el sitiador (y el moderador), con un diálogo para elegir la formación.
- **Requisitos, uno a uno, cada uno con sus pruebas** (donde se cumple y donde no): asedio de esta potencia (se rechaza sin él); no en el impulso en que empezó el asedio (cartas jugadas o pases del sitiador desde entonces, o turno nuevo); un asalto por espacio y por impulso; línea de comunicación (12.1: desde un espacio fortificado o estratégico de origen, propio o de un aliado, controlado y libre de enemigos, revuelta y peste, también el de salida; zonas de mar solo con barco amigo, entrando por puerto amigo; los puertos propios de Canarias); bloqueo naval como el reglamento (ningún barco del que controla en una zona de mar adyacente; con escuadras en el puerto, el asaltante necesita más en zonas adyacentes; los corsarios no cuentan); una sola formación. Salvo «hay asedio» y «hay con qué asaltar», todos **avisan** en el diario.
- **Excepciones**: Gibraltar entre Castilla y los nazaríes sin guerra (sin requisito naval, 20.1); los Beltranejos tras Alcaçovas (asaltan al llegar y pueden repetir, 20.4); los moriscos tras la rendición nazarí (pueden asaltar espacios no sitiados al empezar el impulso, 20.1).
- **La secuencia**: Torrential Rains (lo prohíbe), Nobles Return Home y Mercenary Militias, cartas de combate (Arquebusiers +2 dados, del defensor cuentan como de regulares; Fierce Defense un dado más por unidad que aporta; Surprise Attack) con su ventana de cancelación, la tirada con la fórmula ya comprobada (solo el defensor impacta con un 4), Leadership y Master of Siege Artillery (3 dados que impactan con 3-6), bajas (una unidad por impacto, sin las restricciones de la batalla campal; las del defensor repartidas entre aliados), y el resultado: con éxito, control al asaltante, líderes sitiados capturados (con el PV de la primera captura; Bencomo, Maximiliano y Borgia se retiran), barcos y líderes navales del defensor al marcador de turnos, y Sack (el servidor tira los dados; las robadas de cartas y el recurso, a mano); sin éxito, el asedio sigue o se rompe (el recuento), y si no queda ninguna unidad atacante, sus líderes se desplazan (12.5).
- **Encontrado por las pruebas y corregido**: la línea de comunicación aceptaba como punto de partida un espacio en revuelta; 12.1 lo exige libre también. Y una prueba mía estaba mal planteada: olvidaba que la línea puede pasar por espacios de un aliado (los Beltranejos).
- Comprobado: 14 pruebas sobre el mapa real y, en un navegador real, un asalto a Gibraltar con el botón y el diálogo de la página: aviso de «mismo impulso» en el diario, toma del espacio, control a Portugal y el asedio cerrado por el recuento.

**4b-3 hecho (23 de noviembre): las fuerzas de socorro (15.2) y los dos asaltos inmediatos.** Con esto el PR 4b queda completo.
- **El detonante del socorro** es el mismo movimiento de 4a: una formación entra en un espacio fortificado donde su propia potencia (o un aliado) está sitiada. Antes de las cartas, el servidor pregunta al que mueve qué unidades de dentro se suman a la batalla (por defecto, todas). Las que se quedan esperan aparte durante la batalla: no tiran ni sufren bajas, y vuelven dentro al terminar.
- **Las bajas**: con socorro no rigen la mitad de regulares y caballería ni el reparto entre potencias (14 paso 8, en la versión impresa). El jugador las reparte a su gusto entre los sitiados y el socorro.
- **Los tres desenlaces de 15.2**: si gana el socorro, los sitiadores se retiran y el recuento levanta el asedio. Si pierde con los mismos impactos, el jugador elige quién entra, hasta cuatro dentro en total, contando los que se quedaron, y el resto se retira (14.1). Si pierde con menos impactos, los que estaban dentro vuelven a entrar («deben», en la versión impresa, con sus líderes) y el resto se retira. Un socorro aniquilado no se retira, y sus líderes caen prisioneros.
- **Los asaltos inmediatos**: un botón «Carta: asalto inmediato» en cada asedio, para cualquier jugador (no delata la mano; el servidor rechaza una carta que no se tiene). Asalta siempre el sitiador: con la formación que elija si es él quien juega la carta, y con todas sus unidades sitiadoras si la juega otro.
  - *Master of Siege Artillery*, segunda opción: dispensa «no en el mismo impulso» y da un dado más al atacante. Su condición, «un espacio sitiado en este mismo impulso», avisa sin rechazar, porque el impulso se mide de forma aproximada.
  - *Sabotaged Port Entrance*: solo en un puerto (si no, se rechaza). Dispensa el bloqueo naval, el bloqueo en el puerto y «no en el mismo impulso», y vale aunque el sitiador no sea la potencia activa.
  - El diario dice quién jugó la carta y qué requisitos dispensó.
- **Encontrado en el navegador y corregido**: con un socorro aniquilado, el diario decía «Portugal se retira» sin nadie que retirar; ya no lo dice. Y la fila del asedio, en plena batalla de socorro, contaba al socorro como si estuviera dentro; ahora dice que hay una batalla en curso.
- **Simplificaciones que quedan**: los robos de Sack, a mano; la excepción de 13.3 que evita la batalla automáticamente, hasta que el PR 9 lleve el impulso; los independientes (21.8), Maximiliano y los guanches, sin cubrir.
- Comprobado: 6 pruebas de socorro y 6 de asaltos inmediatos (entre ellas la ruta) sobre el mapa real. En un navegador real, en Gibraltar: la pregunta del socorro, la batalla hasta su desenlace (socorro vencido, asedio que sigue), el diálogo de la carta y el rechazo de una carta que no se tiene. Las dos suites completas (SQLite y Postgres) y la prueba de humo, en verde.

## 13. PR 5: el movimiento de TM en «avisa» (24 de noviembre)

**Lo que ya estaba desde el 4a**: todo movimiento pasa por el servidor (`POST /games/{id}/tm/move`), que ya rechazaba lo que rechazaba la página (las reservas de fichas, el regreso de las cajas de guerra exterior, unidades de tierra en el mar, las cajas que no admiten unidades). El PR 5 añade la **validación de destinos** del reglamento impreso, toda en **«avisa»** (G3): el movimiento se hace igual, y el diario y la lista de Problemas de la partida dicen qué regla rompe.

**Cuándo se comprueba** (`castle/games/tm/movecheck.py`): solo los movimientos de un jugador con sus propias piezas entre espacios y zonas de mar del mapa principal, y solo fuera del Despliegue de primavera (que tiene su propia ruta, ya validada) y del Invierno (las unidades vuelven a casa a mano). El moderador moviendo piezas de otro es «a mano» (G4) y no se comprueba. Las cajas, los asentamientos y el mapa de exploración, tampoco.

**Qué comprueba, del reglamento impreso**:
- **Movimiento terrestre (13, 13.1)**: destino adyacente (por un paso cuesta 2 CP: se anota, no es aviso); una sola formación (5.1: cuatro sin líder, el mando de uno más una caballería, o la suma de los dos mejores más una caballería, sin sumar Fernando y el Gran Capitán; la artillería y los líderes no cuentan; dos potencias mayores solo con un líder que mande a las dos); el control del destino (propio, independiente, o de alguien con quien se está en guerra o aliado); las unidades que ya hay (solo aliados, solo enemigos, el bando del controlador enemigo, o un asedio en el que se toma partido por un lado contra el otro; los independientes nunca impiden la entrada); líderes solos nunca hacia el enemigo; nadie entra en un espacio con Peste (y al salir de uno, se recuerdan los dados, que el servidor aún no tira); el sitiador no se mueve en el impulso en que puso el asedio (el impulso medido como en el 4b).
- **El estrecho de Gibraltar (2.4, 20.1)**: los dos pasos solo con un extremo propio o amigo (de sur a norte, conexión normal para el musulmán que tiene Gibraltar); Castilla y los nazaríes combaten en Gibraltar sin guerra, entrando desde Jerez y Sohail (o por mar); las unidades aragonesas y norteafricanas no entran mientras no haya guerra.
- **Transporte naval (16.3)**: cuando el destino no es adyacente pero los dos son puertos, se busca un camino por zonas de mar con un barco del jugador en cada una; cinco unidades como máximo (la artillería y la caballería cuentan); nunca a un puerto con barcos enemigos; el traslado especial castellano a Canarias (4 CP) sin barcos. Se anota el coste (una zona más el puerto).
- **Movimiento naval (16.1)**: a una zona o un puerto adyacente; los estrechos de Gibraltar y de Mesina solo si uno mismo o un aliado controla la llave (el permiso del controlador no lo puede saber el servidor, y el aviso lo dice); a un puerto de otro jugador solo para atacar barcos enemigos allí; los líderes navales con un barco de su potencia, y nunca se quedan solos cuando se va el último.

**Encontrado por el camino y corregido (afecta también al 4a)**: la tabla diplomática del servidor solo conoce cinco potencias mayores, así que para el servidor **los Beltranejos y Cataluña no estaban en guerra con nadie**: una formación beltraneja que entraba en tropas castellanas no abría la batalla. El reglamento (20.4, 20.8, 9.4) los deja «bloqueados en su guerra inicial» con Castilla y con Aragón, sin paz posible; ahora el servidor lo sabe, en la misma regla que usan el despliegue de primavera, la batalla y el PR 5. Y a los guanches se les ataca sin declaración de guerra, como a los independientes (9.4, 21.8). De paso, la formación del asalto (4b-2) usa ya la misma cuenta de 5.1 (antes no contaba la caballería extra).

**Cómo se mide antes de pasar a «exige»**: cada aviso queda en el diario («⚠ outside the rules: …») y en la lista de Problemas de la partida y del administrador, con un tipo nuevo, «Outside the rules», que se puede filtrar; los avisos del asalto van ahí también. Ahí se verán los falsos positivos de las partidas reales de staging.
- **Barrido de la disposición inicial**: cada pila, un paso a cada vecino (245 movimientos). Antes de la corrección de las guerras bloqueadas, 82 avisos; después, 12, todos legítimos (hacia nazaríes, Navarra, Nápoles o el Norte de África, con quienes no hay guerra al empezar; y los norteafricanos hacia Gibraltar).

**Fuera del PR 5**: los Naos y el mapa de exploración (dos Naos como máximo, zonas por turno y Overseas Voyages); la formación que perdió una batalla (o un combate naval) antes en el impulso, hasta que el PR 9 lleve el impulso; los CP; tirar los dados de la Peste al salir.

- Comprobado: 28 pruebas, una o más por regla, donde se cumple y donde no, sobre el mapa real (entre ellas la ruta: el movimiento se hace, el diario lo marca, Problemas lo cuenta, el moderador no). En un navegador real, un jugador mueve de Sevilla a Talavera: la unidad llega, el diario dice «Talavera is not adjacent to Seville (13.1)» y la ventana de Problemas lo cuenta. Las dos suites completas (SQLite y Postgres) y la prueba de humo, en verde.

## 14. PR 6: combate naval y piratería de TM

Por tamaño, en tres pasos como el PR 4: **6a** el movimiento naval hacia el enemigo (16.1, 16.2), **6b** la piratería en el mapa principal (16.4), **6c** la piratería en el mapa de exploración (16.5).

**6a hecho (24 de noviembre): el movimiento naval hacia el enemigo.** `castle/games/tm/naval.py`, en la misma ranura que la secuencia terrestre (`tm_engagement`, una a la vez), con pasos `n_…`.
- **El detonante** es el mismo movimiento de siempre (`POST /tm/move`): barcos (no un líder solo, no una Nao) hacia un lugar adyacente con barcos enemigos, o hacia una zona de mar donde el que mueve llega «en vertical» (sin barcos suyos allí) y hay barcos enemigos al lado que pueden interceptar. Lo demás es un movimiento normal, con los avisos del PR 5.
- **La secuencia del reglamento impreso (16.1, pasos 3 a 9)**: Torrential Rains (lo prohíbe; los barcos se quedan); las intercepciones en orden de impulso, desde puertos y zonas adyacentes sin barcos del que mueve, nunca hacia una zona con barcos hostiles al interceptor ya allí, ni cruzando un estrecho cerrado para él (2D6 + la batalla del mejor líder naval, 9 o más; cuando una potencia acierta, ninguna otra lo intenta; las que aciertan se juntan); Sea Fog la hace fallar y ya no hay más intercepciones en esa zona; sin intercepción, evitar el combate (todos los barcos de ese jugador juntos, a un puerto suyo o a una zona sin enemigos suyos; 9 o más), y Sea Fog lo hace salir bien tras un fallo; varias potencias enemigas: el que mueve elige a cuál combate primero, y sigue hasta perder o haber combatido con cada una (las pilas aliadas no se suman).
- **El combate (16.2)**: 2 dados por escuadra, 1 por corsario, la batalla del mejor líder naval; el defensor 1 más en un puerto (2 en Ragusa); impactan 5 y 6. Cartas: Arquebusiers (3 dados; la única de combate que sirve en el mar), Witchcraft contra ella, Admiralty en sus dos opciones (antes de tirar, para el nazarí: 4 dados y los de Kemal Reis si está en el mapa, cuyo préstamo para el resto del turno queda a mano; después de tirar: 5 dados para cualquiera de los lados). Gana quien más impactos, el empate para el defensor. Bajas: una escuadra cada dos impactos, después los corsarios del musulmán uno por impacto, el impacto impar solo cuenta contra el perdedor; si los dos quedan aniquilados, conserva uno el que tiró más dados (el defensor si igual). Las bajas, y los líderes navales de un lado aniquilado, al Turn Track. Retirada: en un puerto el atacante siempre se retira a una zona de ese puerto sin barcos enemigos; en una zona, el perdedor, a un puerto suyo o a una zona sin enemigos suyos; sin sitio, al Turn Track. Con varias opciones elige el jugador; con una, se hace sola.
- **La «guerra en el mar»** entre Portugal y España tras Alcaçovas (20.4) se lee de su ficha en el mapa.
- **Datos corregidos**: los cinco líderes navales no tenían en el tablero ni batalla ni piratería. Leídos de las fichas: Bernat 1, León de los Mares 2, Casanove 2 (piratería 1), Kemal Reis 2 (piratería 1; 20.9 lo confirma: «the counter with the Battle Rating of 2»), Barbarroja 1 (piratería 2). En `tm-board.json` y en el generador (`scripts/tm/tm_build_board.py`).
- **Un caso congelado cambia, a propósito** (G6): en `tm_full_4turns` los bots dejaron a Bernat y a Kemal Reis en mazmorras (cosa que las reglas no permiten: los líderes navales van al Turn Track, y 9.3 habla solo de líderes de ejército). La lista de cautivos de la diplomacia guarda la batalla de cada uno, que ahora es 1 y 2 en vez de 0. Comprobado antes de regenerar: de los 311 comandos, todos se reproducen; la única parte del estado que cambia es `gv.tm_dipl`; el diario y las tiradas, idénticos.
- **Fuera del 6a**: Boarding and Capture (a mano), el préstamo de barcos, los barcos independientes salvo en su puerto, Sea Fog antes de tirar para evitar el combate (solo después de un fallo).
- Comprobado: 24 pruebas sobre el mapa real con dados fijos (las bajas caso por caso; cuándo se abre; combate en zona y en puerto; el impar; los dos aniquilados; Arquebusiers; Admiralty; varios enemigos; intercepción y Sea Fog; evitar el combate y Sea Fog; Torrential Rains; la guerra en el mar; la ruta). En un navegador real: un ataque castellano a la costa portuguesa resuelto con los botones del panel (intercepción y evitar rechazados, combate, la escuadra perdida al Turn Track, la retirada elegida).

**Correcciones tras el 6a (24 de noviembre), encontradas en staging y en su revisión**:
- **Sevilla, puerto fluvial (16.8)**: el tablero lo marcaba (`riverPort: jerez`), pero nada lo leía, y el servidor ofreció a España interceptar desde Sevilla hacia el golfo de Cádiz sin controlar Jerez (lo vio el responsable en staging). Ahora Sevilla solo llega al golfo para quien controla Jerez o es aliado de quien lo controla (el permiso no lo puede saber el servidor: se da por concedido, como en los estrechos), en el movimiento naval, la intercepción, evitar el combate, la retirada, el transporte naval (también el castellano a Canarias) y los avisos del PR 5; y el asalto a Sevilla avisa si el sitiado controla Jerez. Tres pruebas del PR 5 daban por puerto a Sevilla sin Jerez: corregidas.
- **Las potencias menores no atascan la partida (21.1, 21.3)**: la secuencia terrestre (y la naval) podía quedar esperando la respuesta de una menor (Navarra tras una declaración de guerra, por ejemplo), que no tiene jugador. Ahora una menor aliada responde por medio de su aliado; una inactiva o un independiente «simplemente defiende»: no evita la batalla, se queda fuera, no carga, no juega cartas, y sus bajas y su retirada son la primera opción legal.
- **Ragusa (21.8)**: su escuadra es independiente; ahora se le puede atacar en su puerto (2 dados de defensa). El corsario de Djerba sigue a mano.
- **El mensaje de «secuencia abierta»** dice ahora cuál es y a quién espera.

**6b hecho (24 de noviembre): la piratería en el mapa principal (16.4).** `castle/games/tm/piracy.py`, en la misma ranura (`tm_engagement`), con pasos `p_…`. Lo aprobado por el responsable: el servidor tira, calcula y aplica todo; el atacado reparte sus recompensas en un diálogo que solo admite repartos legales.
- **El detonante**: el botón «☠ Piracy…» del panel del mapa (`POST /tm/piracy`): la zona y el objetivo (un jugador). Se rechaza solo lo imposible (sin barcos propios en la zona, o sin puerto del objetivo en ella). **Avisan** (G3): no estar en guerra (salvo los corsarios del musulmán, o Francia con Casanove y escuadras), repetir en la zona en el turno, un tercer jugador en la zona, una cuarta piratería en el turno, Sevilla sin Jerez (16.8). El servidor coloca el marcador de piratería en la zona, salvo si es por Barbary Pirates of Tlemcen o Algiers Regency (casilla en el diálogo); el Invierno ya los retira (18.9). Torrential Rains la prohíbe.
- **Los dados del objetivo**: 2 por cada barco suyo en la zona (solo en los dos casos de paz, cuando la comparten); 1 por escuadra (no corsario) suya o de una potencia en guerra con el pirata, en un puerto sin Peste o una zona junto a la zona; 1 por fortaleza (no llave) de ellos en la zona, sin revuelta ni asedio; 1 contra el musulmán por una Orden Militar en un puerto de la zona. Los impactos: primero los corsarios del musulmán, uno cada uno; luego una escuadra cada dos; uno suelto, otra escuadra. Al Turn Track, y con ellos los líderes navales si no queda barco.
- **Los dados del pirata**: 1 (un solo barco, o un solo puerto del objetivo en la zona) o 2, más la piratería de los líderes navales presentes. Contra una potencia en paz, hace falta que quede un corsario (o Casanove con escuadras).
- **Las recompensas**, que elige el atacado: un barco suyo en la zona o junto a ella (al Turn Track); una carta de su mano robada al azar con los dados verificables (6.3: si tiene tantos recursos como cartas, o más, se roba un recurso; nunca una carta Home, 6.1; el diario no dice cuál: el pirata la ve en su mano, y no puede jugarla este impulso); 1 PV (en el registro de corsarios si es piratería con corsarios, hasta 12; si no, una ficha de PV de piratería, hasta 6); una Orden Militar retirada (si el objetivo es España y hay una junto a la zona). Solo las de algún provecho, y repartidas lo más igualado posible: ninguna por segunda vez hasta dar todas las posibles una vez. Si solo cabe una, o el objetivo no tiene jugador, el servidor las da solo.
- **Interpretaciones (para confirmar)**: el objetivo es un jugador (sus potencias juntas: el texto dice «una potencia mayor», pero España, por ejemplo, es Castilla y Aragón con una sola flota); «la piratería de cualquier líder naval presente» se suma; la piratería del musulmán con algún corsario en la pila cuenta en el registro de corsarios, sin él en fichas de PV.
- **De paso, en la página**: el enlace naval de Sevilla con el golfo de Cádiz sale como «port (only with Jerez, 16.8)» en el desplegable de destinos.
- Comprobado: 18 pruebas sobre el mapa real con dados fijos (las bajas de los piratas; el reparto justo; lo que se rechaza y lo que avisa; el marcador y el caso por evento; los dados del objetivo: fortalezas sí, llaves no, escuadras sí, corsarios no, la Orden Militar; los piratas hundidos; el reparto aceptado y el rechazado; el registro de corsarios con su tope de 12; Torrential Rains; la ruta). En un navegador real: el jugador español inicia la piratería desde su página, el diálogo, el marcador colocado; con barcos portugueses al lado, sus dados hunden una escuadra; sin ellos, el atacado elige en el diálogo de recompensas y el servidor roba la carta al azar.

**Decisiones del responsable (24 de noviembre, tras el 6b)**:
- **Una sola España**: Castilla y Aragón tienen una sola política exterior (y una sola ficha de control). Por eso **las dos están en guerra con los Beltranejos y con los catalanes** (corrige lo del PR 5, que solo ponía a los Beltranejos contra Castilla y a los catalanes contra Aragón): un aragonés que entra donde hay Beltranejos combate, y un castellano con catalanes también.
- **El objetivo de la piratería es una potencia mayor**, con Castilla y Aragón como una sola España: España, Portugal, los Beltranejos, Francia, Cataluña, los nazaríes o el Norte de África. Sus puertos y sus barcos son los de esa potencia; la carta robada y el reparto de recompensas, de su jugador. No se puede piratear a una potencia propia (Portugal a los Beltranejos, por ejemplo).
- **Una pila musulmana mixta**, con corsarios y escuadras, piratea «con corsarios»: el PV va al registro de corsarios.
- **La piratería de los líderes**: nunca coinciden dos con valor de piratería en la pila de un pirata (Barbarroja entra al salir Kemal Reis de juego, 20.2; Kemal Reis solo vuelve para la guerra exterior, fuera del mapa; Casanove es francés). Sumar o tomar el mejor da lo mismo.

**6c hecho (24 de noviembre): la piratería en el mapa de exploración (16.5).** `castle/games/tm/ocean_piracy.py`, en la misma ranura, con pasos `x_…`. Con esto el PR 6 queda completo.
- **El detonante**: el mismo diálogo «☠ Piracy…», en modo «Exploration Map»: una Nao propia en una Zona Oceánica y un jugador con asentamiento en ella (`POST /tm/nao-piracy`). Se rechaza solo lo imposible; **avisan** Francia en guerra con la Alianza Norteafricana y los límites de marcadores, compartidos con el mapa principal. El marcador de piratería va a la zona (salvo por evento); Torrential Rains la prohíbe.
- **Los dados del objetivo**: 1 por asentamiento suyo con Fortaleza en la zona, 1 por escuadra suya (escolta) en la zona, 2 como defensor. Dos impactos sacan la Nao del juego, con su botín; uno la daña, o la saca si ya estaba dañada.
- **Los dados de la Nao**: su piratería (P), más 1 si está dañada o el objetivo tiene un solo asentamiento allí, si no 2.
- **Las recompensas**, que elige el atacado con el mismo reparto justo: una escuadra suya en la zona o en una contigua (al Turn Track); un recurso de uno de sus asentamientos allí, al azar con los dados verificables, o elegido por el atacado si tiró algún dado de fortaleza; 1 PV de piratería (ficha, hasta 6 entre escuadras y Naos).
- **El botín**: cada Nao del mapa tiene su propia caja de botín (`game_variables.tm_nao_loot = {nao: caja}`, de las que ya tenía cada jugador para el botín), asignada al tomar su primer recurso. Una Nao sana lleva dos, una dañada uno; si se pasa, el pirata elige qué conserva (los nombres los ve solo él: la página los pide en privado). El diario **no nombra el recurso** robado.
- **La vuelta a casa**: el pirata elige; si vuelve, sus recursos pasan al almacén, revelados como en el Invierno (18.8: PV, carta, unidades), y la Nao al Turn Track.
- **Interpretación, confirmada por el responsable (29 de noviembre)**: «1 die for each naval squadron in the target Ocean Zone» son las escoltas del objetivo, no cualquier escuadra.
- **Corregido después (29 de noviembre)**: las rutas manuales que ya existían para mover recursos de asentamientos (a la mano, al botín, al azar de una Zona Oceánica, y las del Invierno) escribían en el diario el nombre del recurso, que llegaba a todos los navegadores aunque la página no lo mostrara. Ahora no se nombra cuando va a una mano o a un botín, donde queda oculto; un recurso descartado sí (se aparta boca arriba, 6.3).
- Comprobado: 16 pruebas (la Nao bajo el fuego; los dados del objetivo; lo que se rechaza y lo que avisa; hundida con su botín; dañada; el recurso bajo la Nao; con fortaleza, el atacado elige el asentamiento; el reparto rechazado; el exceso de carga; la vuelta a casa; Torrential Rains; y la ruta con la base de datos real: un recurso de Cabo Verde al botín, revelado al volver, +1 PV, sin nombre en el diario). En un navegador real: el diálogo en modo Nao, la Nao hundida a la primera y, con otros dados, ilesa, sin impactos, y de vuelta a casa con el botón.

**La ficha de Fernando (24 de noviembre, decisión del responsable)**: es una sola ficha de dos caras (20.5): la bicolor, Aragón y Castilla, con la que manda tropas de las dos (5.1), y el reverso rojo, solo Corona de Aragón, desde «Isabella Dies, Crown of Castile Split» («Ferdinand can only command Aragonese units»). La aplicación modela las caras como dos líderes (`ferdinand`, `ferdinand_aragon`) y la disposición inicial ponía en Zaragoza la roja. Ahora:
- las partidas nuevas empiezan con la **bicolor** en Zaragoza (`tm-board.json` y el generador);
- al aplicarse la sucesión de Fernando II (la carta, por cualquier camino: evento, titular, forzada en Invierno), el servidor **le da la vuelta a la ficha** donde esté, y el diario lo dice; los desplazamientos de 20.5 los hace el servidor desde el 26 de diciembre;
- la cara roja **solo manda aragoneses** (5.1 en las comprobaciones del PR 5, el asalto y el despliegue de primavera);
- la página nunca ofrece poner las dos caras a la vez.
- **Con «Cardinal Cisneros Regent» vuelve a la bicolor** (decisión del responsable: Cisneros anula las restricciones de la muerte de Isabel). Por eso la cara se **deriva del gobernante de España** (roja mientras sea Fernando II) y el servidor la pone bien **después de cada escritura** (`castle/derived.py`), como los PV: así se corrigen solas las **partidas ya empezadas** con la roja, en su próxima jugada. Solo en el mapa: un Fernando cautivo conserva su nombre en la mazmorra (la lista de cautivos de la Diplomacia lo guarda) hasta que vuelve; y nunca con una secuencia abierta, que guarda los líderes por su nombre.
- **Dos casos congelados cambian, a propósito** (G6): `tm_full_4turns` y `tm_scripted_4turns` empezaron con la roja en Zaragoza; ahora su primera escritura la pone bicolor. Comprobado antes de regenerar: todos los comandos se reproducen (311 y 244), la única parte del estado que cambia es `gv.tm_markers` (el nombre de la ficha), las tiradas idénticas. La primera versión renombraba también al Fernando cautivo y rompía un rescate de la partida guionizada: por eso solo en el mapa.

## 15. PR 7: IE

**La ficha automática de industrialización (29 de noviembre, a petición de un jugador)**: cada potencia marca en su panel de Acciones la ficha «auto industrialization» (12.13, 20.6) cuando falla su tirada; todos la ven («⟳ auto» en la tabla de jugadores), el diario la anota y sobrevive al reinicio de fin de turno.

**7a hecho (30 de noviembre): el paso de Industrialización de la Fase Final (20.6) lo hace el servidor.** `castle/games/ie/industrialize.py` y `deck_engine.ie_industrialize`.
- **Las respuestas de la mesa de pruebas de IE** (las tres, sí): un paso posterior de la Fase Final usa la industria nueva, así que un **botón** resuelve el paso 6 en su momento («Run Industrialization (20.6) for everyone», en el panel de Acciones, para cualquier jugador o el moderador, una vez por turno), y si nadie lo pulsa se resuelve al avanzar el turno (para que nunca se pierda una tirada); el +1 por dominar la Proyección de Poder lo calcula el servidor con los valores que ya lleva; el Otomano anota sus CP (de Modernización) en el mismo panel y necesita 6.
- **Por cada potencia con CP en industrialización**: con la ficha automática, industrializa sin tirar; si no, un dado (verificable) + los CP + 1 si domina la Proyección de Poder; 5 o más, 6 para Rusia y el Otomano. Si industrializa, su ficha de industria sube una casilla (nunca más allá de la última de su escala) y descarta la ficha automática; si falla, la toma. Los CP del turno vuelven a cero.
- **La dominación de la Proyección de Poder (3.3)**: las dos potencias con más; si hay empate por el segundo puesto, ninguna de las empatadas. Decisiones mías donde el texto calla: tres o más empatadas arriba, ninguna (el segundo puesto queda empatado); con 0, nadie domina.
- **Fuera**: el bloqueo de la Gran Guerra que baja el máximo de industria (29.1) y el resto de la Fase Final.
- Comprobado: 10 pruebas (quién domina, caso por caso; la tirada y los umbrales; el botón para todos, una sola vez; el tope de la escala; la red al avanzar el turno). En un navegador real: Alemania anota 3 CP, pulsa el botón: «die 4 + 3 CP = 7 (needs 5): success · industry 1 → 2»; en la disposición inicial domina solo el Reino Unido (Francia y Rusia empatan a 3 por el segundo puesto).

**7b-1 hecho (30 de noviembre): los pasos 20.2, 20.5, 20.7, 20.8 y 20.10 de la Fase Final los hace el servidor, con el Militarismo (20.1).** `castle/games/ie/end_phase.py` y `deck_engine.ie_end_phase_steps`.
- **Militarismo (20.1)**: cada jugador elige en su panel de Acciones «un paso de ejército» (que coloca a mano, como antes) o «mantener el fuerte de X». El servidor comprueba que el fuerte es suyo y no es de nivel 3 (12.12). La elección vale para el turno en que se hace.
- **El botón «Run End Phase steps»** (cualquier jugador o el moderador, una vez por turno, fuera de la Gran Guerra, con el mapa en uso). Si nadie lo pulsa, se ejecuta al avanzar el turno, antes de la industrialización. Hace:
  - **20.2**: todos los fuertes bajan un nivel; los de nivel 1 salen; los mantenidos se quedan; el de la India nunca se degrada (33.2.3).
  - **20.5**: cada marcador de mano de obra, con las tablas de las hojas de jugador (Alemania, Francia, Austria: 0–2, 3–5, 6–8, 9–11, 12+ dan 1 a 5; Rusia, con todas sus llaves y +2 con el Transiberiano: 2 a 6; Reino Unido: 1 a 3 por llaves territoriales y la colonial aparte, 4, 8, 12 y 17 llaves dan 1 a 4; Otomano: 1 a 4 y la árabe aparte, 6 llaves árabes dan 2). Francia +1 con 6 llaves coloniales. Comprobado: la disposición impresa sale idéntica. Los ejércitos de más se listan en el diario y los quita su jugador (a su elección, como dice 20.5).
  - **Los dos bonos, para siempre** (respuesta de la mesa, con un hilo del foro: «permanent»): Imperial Germany cuando Alemania controla todos los espacios de unificación alemana (sus marcadores de alianza y diplomacia cuentan, 33.1.1); A New Way Forward con 4 nacionalidades con **plena ciudadanía** (no basta con los derechos) de las que Austria controla un espacio; los italianos son los espacios de unificación italiana (decisión del responsable). Se anotan en `game_variables.ie_manpower_bonus` y siguen aunque luego se pierda la condición.
  - **20.7**: todo marcador de tregua en el tablero es una tregua en vigor (decisión del responsable): las de un turno salen, las de dos pasan a uno.
  - **20.8**: las guerras de independencia en +1 independizan su espacio: el marcador sale y el diario lo anuncia, con el jugador que pierde 1 de estabilidad; el desplazamiento (5.7) y la estabilidad, a mano. Las de 0 pasan a +1. La mano de obra se calcula antes, como ordena el reglamento.
  - **20.10**: la Tensión Mundial baja una casilla, nunca por debajo de 0.
- **Fuera, a mano**: 20.3 (construcción de menores), 20.4 (barcos a puerto). **Pendiente, 7b-2**: la resolución de alianzas (20.9, 8.6), con la pregunta al jugador cuando empata.

**7b-2 hecho (30 de noviembre): la Resolución de Alianzas (8.6) la hace el servidor**, en la Fase Final (20.9) y para los eventos Shifting Alliances y Alliance System. `castle/games/ie/alliances.py`, `deck_engine.ie_alliance_resolution` e `ie_alliance_choose`.
- **El botón «Resolve alliances»** del panel de Acciones, con el motivo: «End Phase (20.9)», una vez por turno, o uno de los dos eventos, sin límite. Si nadie hace la del 20.9, la hace el avance de turno.
- **Las reglas**: el orden por influencia total en el MPIT, los empates por orden de turno (4.3); un solo tipo de influencia, desplazamiento sin tirada; dos o tres, un dado por tipo más su influencia, hacia el resultado más alto; 10 o más de ventaja, dos desplazamientos (8.6.1); hacia la otra alianza se pasa antes por la Neutralidad; hacia la Neutralidad se para en ella; nunca a una alianza con tres jugadores (8.4; Italia ni cuenta ni se detiene); una tirada que no puede cambiar nada no se hace (como Rusia en 8.7); Italia, unificada, repite sus empates. Después, el marcador del MPIT de la nueva posición a 1 y los otros dos a 0 (8.5).
- **El empate de un jugador** detiene la resolución (`game_variables.ie_alliance_res`) hasta que ese jugador elige en su panel; los demás ven a quién se espera. Si el avance de turno la encuentra a medias, o tiene que hacerla él, los empates los decide un dado verificable, porque ya no se puede preguntar a nadie: el diario lo dice.
- **Decisiones mías**, donde el reglamento calla: Italia resuelve después de los jugadores con su misma influencia; el aviso de crisis (23.0) si la Tensión Mundial está en 5 al terminar, sin tirarla.
- Comprobado: el ejemplo 8.7 completo con sus dados (Alemania elige la Triple Alianza en el empate, Rusia sin tirada, Austria vuelve a la Neutralidad, Francia se compromete), el doble desplazamiento del ejemplo 8.6.1, el paso por la Neutralidad, el máximo de tres, Italia, la pausa del empate y la elección con la base de datos, la red del avance de turno. En un navegador real: la resolución completa y un empate de Alemania elegido con sus botones.

**7c-1a hecho (30 de noviembre): la batalla terrestre (18.0) la calcula y la tira el servidor.** `castle/games/ie/battle.py`, `deck_engine.ie_land_battle_*`. El primer corte del 7c; en el 7c-1b, las pérdidas, la retirada y el avance.
- **Desde el mapa**: en el panel de un espacio con unidades propias, «⚔ Land battle» con los espacios adyacentes que tienen unidades o un fuerte de otros (o los rebeldes del propio espacio). Un recuadro sobre el mapa muestra la batalla a los dos lados.
- **Lo que el servidor saca del mapa**: las fuerzas principales; el atacante principal (el jugador activo) y el defensor principal (el jugador con unidades allí, que puede elegir entre los jugadores presentes; si no, la potencia con más ejércitos); la potencia de fuego (ejército 2, reducido 1; EF 2 solo contra rebeldes y EF, 0 contra ejércitos; el fuerte, su nivel, para el defensor); la estabilidad baja (la peor de las potencias jugadoras de la fuerza principal, con las filas de las hojas: Otomano turco y árabe aparte, los ejércitos indios solo con la India inestable; una menor sola nunca); el ataque por conexión difícil o severa, -1; solo ejércitos reducidos, -1 (no defendiendo en un fuerte).
- **El apoyo (18.3)** que puede dar cada lado: hasta dos espacios adyacentes, no solo por conexiones rojas (severas); todos los ejércitos si el espacio toca los dos, uno si solo uno; a la mitad una sola vez y redondeando el total arriba, por conexión solo difícil, por espacio ruso (Endless Space) o, ejército por ejército, por no ser de la potencia principal.
- **Cada lado declara**, el atacante primero: el apoyo, un elite (+1: EC, EF colonial de élite o Zuavos de la fuerza principal) y «otros modificadores» con su nota (cartas, Yihad, LoC rota, desembarco anfibio, mano de obra agotada: lo que el mapa no sabe). El atacante puede dejar fuera los ejércitos recién desplegados de la reserva (15.2.3). Una menor independiente o unos rebeldes defienden sin declarar; una menor aliada la declara su jugador aliado.
- **La tirada**: dos dados verificables; Machine Guns convierte los 1 y 2 en 3 salvo para rebeldes; la tabla de resultados con los asteriscos de Hydraulic Recoil. Los dos eventos son dos casillas de la partida en el recuadro (no hay marcador en el tablero y el catálogo de cartas no está en el repositorio).
- Comprobado: la tabla de resultados entera, Machine Guns, Hydraulic Recoil y, con la base de datos real, **el ejemplo de batalla del reglamento** (la guerra austro-prusiana: 4 + 2 de Silesia + 1 de New Rifles contra 2 + 1 de Bohemia + 1 de Hanóver, BDRM +3; con sus dados 5 y 2, diferencia 6, decisiva, 0/2). En dos navegadores reales: Alemania ataca, Austria defiende por Sajonia, 7 contra 4.

**Corregido (30 de noviembre, reporte de staging): un asedio que no se registró.** En una partida, unidades aragonesas estaban en Toledo, de los Beltranejos, sin asedio y por tanto sin botón de asalto: entraron antes de la decisión de «una sola España» (29 de noviembre), cuando el servidor aún no veía a Aragón en guerra con los Beltranejos, y un asedio solo se abre al entrar. Ahora, si una pila del jugador está en un espacio fortificado de otra potencia sin asedio, el recuadro de asedios del mapa le ofrece **«Begin siege»**: el servidor comprueba que es de un enemigo en guerra (o independiente), que la pila supera en número a los de dentro y que no hay nada pendiente allí, y abre el asedio como iniciado en un impulso anterior, de modo que se puede asaltar enseguida. Se probó primero a detectarlos solos en cada recuento, y se descartó: las partidas congeladas mostraron casos (Mazagán, Arcila) en que la detección abría asedios que no lo eran.

**Desmontar caballería (30 de noviembre, a petición del responsable).** `castle/games/tm/dismount.py`. La regla 5.3 permite desmontar caballería «en cualquier momento (incluso justo antes de un combate)», cambiándola por regulares de la misma potencia, de forma irreversible; en el asalto, la caballería no tira dados, y los pasos 3 y 4 de 15.1 recuerdan que puede desmontar. Ahora:
- **en el diálogo del asalto**, el atacante elige cuántos jinetes de la formación desmonta; el servidor hace el cambio con las fichas del fondo (como una pérdida) y la formación pasa a contarlos como infantería antes de los dados;
- **el defensor**, en su turno de cartas de combate del asalto (antes de los dados), ve «Dismount them» para su caballería de dentro;
- **en el mapa**, cada pila de caballería tiene «Dismount», para cualquier otro momento. La pila que se está moviendo o asaltando no puede hacerlo a mitad de su secuencia (su formación se eligió con la caballería): el atacante desmonta en el diálogo, antes de empezar.
- Comprobado: 5 pruebas (el cambio y el cambio parcial con las fichas del fondo, la formación después, la pila en secuencia, el asalto de Toledo con 2 jinetes desmontados: 4 dados en vez de 2, la ruta y sus permisos) y en un navegador real.

**7c-1b hecho (1 de diciembre): después de los dados, el servidor lleva la batalla terrestre hasta el final.** `castle/games/ie/battle.py` (apply_losses, auto_plan, retreat_options, apply_retreat, apply_advance) y `deck_engine.ie_land_battle_answer`.
- **Los pasos**, cada uno de quien le toca, en el mismo recuadro: Hydraulic Recoil, el vencedor decide si añade +1 pérdida a cada lado (los resultados con *); las pérdidas del atacante; las del defensor; si gana el atacante, la retirada del defensor y el avance del atacante. Un lado sin jugador (una menor independiente, rebeldes) lo resuelve el servidor; los pasos sin elección (sin pérdidas, nadie que retirar, un solo destino, una sola unidad para avanzar) también.
- **Las pérdidas (18.6)**: el jugador reparte los pasos por unidad (el servidor sugiere un reparto) y marca cuál toma la primera. El servidor exige: la primera, en la fuerza principal; un ejército 2 pasos, reducido 1, una EF 1, los EC ninguno; las menores (moradas) se eliminan solo con los ejércitos del jugador en su pila ya reducidos; con ejércitos, las EF no toman pérdidas, pero con cada paso de ejército se va una EF; un ejército eliminado se lleva un EC de su pila (las EF coloniales de élite y los Zuavos cuentan como EC); una fuerza solo de EF no puede eliminar ejércitos; no se dejan pérdidas sin asignar mientras quede un paso legal. Con Machine Guns o Hydraulic Recoil, el EC cuyo bonus se usó contra un ejército se elimina al final.
- **La retirada (18.7)**: a un espacio adyacente controlado u ocupado por el bando (sus potencias, las menores aliadas a sus jugadores y los jugadores aliados a sus menores; los marcadores de ocupación cuentan) y sin unidades enemigas; cada unidad puede ir a uno distinto; sin destino, eliminadas; los rebeldes nunca se retiran (21.2); el fuerte se pierde.
- **El avance (18.7.1)**: al menos una unidad de la fuerza principal atacante; el apoyo no avanza; un EC que queda sin ejército de su potencia se elimina (5.1.3). Si fue decisiva, el aviso de la acción extra (18.8), sin aplicarla.
- Comprobado: **el ejemplo del reglamento hasta su imagen 2** (Austria reparte las 2 pérdidas entre los sajones y un ejército en Bohemia, los sajones se retiran a Bohemia, Alemania avanza con sus dos ejércitos y el desplegado se queda en Berlín), las reglas de pérdidas una a una, la retirada imposible con su fuerte, Hydraulic Recoil; y una batalla completa en dos navegadores reales.

**7c-2 hecho (1 de diciembre): las batallas navales de IE (19.0) las lleva el servidor.** `castle/games/ie/naval.py` (las reglas) y `naval_db.py` (la secuencia, en `game_variables.ie_naval`).
- **El disparador**: el movimiento naval se hace en el mapa, libre; el jugador activo, con sus barcos ya en una caja naval o un puerto, pulsa «⚓ Naval battle» en su panel y dice contra quién (por defecto, quien tenga barcos allí; también vale contra quien solo tiene puertos al lado, para la intercepción) y de dónde vino (a donde se retira si pierde, y a donde el enemigo no puede evitar).
- **La secuencia**, cada paso a su jugador: intercepción (en una caja: cada jugador enemigo con barcos en puertos de la caja elige desde cuáles; un dado por puerto, 5+, con los modificadores de 19.1.1; los que interceptan entran); evitar la batalla (si nadie interceptó: cada jugador defensor puede intentarlo a un puerto amigo o una caja sin enemigos, no la del atacante, 5+ con los de 19.2; si lo logra se va, y si no quedan defensores no hay batalla; si falla, -1); minas (en un puerto que es llave: tantos dados como el turno, cada 4+ un impacto al atacante; con más de dos, el atacante elige recibir dos y retirarse); las declaraciones (otros modificadores); los dados; Hydraulic Recoil; las pérdidas de cada lado; la retirada del perdedor (el atacante, a su caja, sin elección; el defensor, a un destino legal, o eliminado).
- **La fuerza (19.5)**: escuadra 2 (reducida 1), acorazado 3 (reducido 2), un acorazado enemigo divide a la mitad las escuadras (el total, redondeado arriba); el fuerte del puerto para el defensor; estabilidad; puertos de la zona (en un puerto, la caja de la que vino el atacante): ninguno -2, dos más que el enemigo +1; solo unidades reducidas -1; no haber evitado -1. Los puertos de las menores aliadas cuentan para su aliado (el ejemplo: Dinamarca para Rusia).
- **Las pérdidas (19.6)**: solo barcos; la mayoría en acorazados mientras puedan; las menores, al final; las unidades de tierra en el mar se pierden si no queda barco que las lleve (19.61). Decisiva: el perdedor dobla sus pérdidas.
- **19.9**: si el defensor pierde en su puerto, su fuerte cae y los barcos vencedores vuelven a la caja de la que vinieron, aunque no quede nadie que retirar.
- **Decisiones mías**: Hydraulic Recoil vale también en la batalla naval (la tabla es la misma); el +1 de intercepción «por barcos ya en la caja» se aplica si hay barcos del interceptor en la caja, sin saber si empezaron allí el impulso; el defensor que se retira lo hace junto a un mismo destino; el apilamiento de 4 en puerto y los estrechos y canales (19.2) no se comprueban; el movimiento tras la batalla (19.8) se hace en el mapa.
- Comprobado: **el ejemplo del Báltico con sus dados** (intercepción 2+1 fallida, evitar 5-1 fallido, 10 contra 1, decisiva, 4 pérdidas: las dos escuadras alemanas), la mayoría en acorazados, las menores al final, la tropa en el mar sin barcos, el evitar con éxito, y una batalla en el puerto de Bretaña (minas, fuerte, sin retirada posible, el fuerte cae y los británicos vuelven al Atlántico Norte). En dos navegadores reales, el Báltico entero.

## 16. PR 9: impulsos y CP en TM (diseño, 1 de diciembre)

**Decisión del responsable (1 de diciembre)**: tras el 7c-2, la prioridad pasa a TM hasta llegar a hacer cumplir las reglas («rules enforcing o casi»); el 7c-3 de IE queda aparcado. El PR 9 empieza en **«avisa»**: el servidor lleva el impulso y los CP y señala lo que va fuera de orden o de presupuesto, sin bloquear; el paso a estricto lo decide el responsable cuando lo vea funcionar.

**Las reglas (11.0, 11.1, 6.1)**: en la fase de Acción, los jugadores toman impulsos en el orden Musulmán, Portugal, España, Francia, hasta que los cuatro pasan seguidos. Cada impulso es jugar una carta por CP, jugar un evento o pasar (no se puede pasar con una carta de casa, la Bula Papal, un evento obligatorio o más cartas que la Administración del gobernante); después, si no pasó, puede ampliarlo con un recurso (sus CP; repetir una acción ya hecha con la carta cuesta 1 CP más). Los CP se gastan acción a acción y no se guardan para otro impulso. Un evento obligatorio da 3 CP; algunos eventos y cartas de casa dan CP, con las limitaciones de las cartas de casa (6.1). Las cartas de respuesta y de combate se juegan fuera del propio impulso.

**Cómo juega hoy la mesa**: en paralelo; «pasar» es definitivo para el turno salvo que el jugador lo deshaga, y el Invierno empieza cuando todos han pasado. Eso no cambia en «avisa».

**Los cortes**:
- **9a, el impulso** (`castle/games/tm/impulses.py`, `game_variables.tm_impulse`): desde que termina la Primavera hasta el Invierno, cada carta jugada por CP o como evento y cada pase es un impulso de su jugador; el servidor sabe de quién es el siguiente (el orden, saltando a los que han pasado) y, si juega otro, lo avisa (diario y lista de Problemas). Las cartas de respuesta y de combate jugadas por otro no son impulso. Cada impulso guarda los CP que trae: los de la carta, 3 de un obligatorio, 0 de otro evento (el jugador puede corregirlo con los que el evento dé).
- **9b, los CP**: las acciones que ya hace el servidor gastan los CP del impulso de su jugador (mover 1, por un paso 2; movimiento naval 1; asalto 1; piratería 2 o lo que diga su evento); las demás (reclutar, construir, influencia, control, quitar disturbios, guerra exterior…) se anotan con un botón «Gastar CP en…» con la lista de acciones y su coste; gastar de más, avisa. La ampliación con un recurso y el +1 por repetir, y las limitaciones de las cartas de casa, también avisan.
- **9c, las reglas que esperaban al impulso**: el asalto «no en el mismo impulso del asedio» y «uno por impulso», y el evitar batalla automático de 13.3 (la formación que ya perdió una batalla en el impulso) se miden con el impulso real.
- **9d, estricto**: un interruptor por partida que convierte los avisos en rechazos, con la salida a mano del moderador.

**9a hecho (1 de diciembre): el servidor lleva el impulso de TM, en «avisa».** `castle/games/tm/impulses.py` y `deck_engine.tm_impulse_note`.
- Desde el fin de las Headlines y del Despliegue de primavera hasta el Invierno, cada carta jugada por CP o como evento y cada pase anota un impulso en `game_variables.tm_impulse` (número, jugador, tipo, carta, CP: los de la carta, 3 de un obligatorio, 0 de otro evento), y el servidor sabe de quién es el siguiente: el orden Musulmán, Portugal, España, Francia, saltando a quien haya pasado (como juega hoy la mesa).
- Si juega o pasa otro, **avisa**: una línea en el diario («⏱ Out of impulse order») y en la lista de Problemas. No bloquea nada.
- Las cartas de respuesta y de combate (TM-042 a TM-062) jugadas por quien no tiene el impulso no son impulso. Deshacer un pase devuelve al jugador al orden; quien se queda sin cartas sale de él.
- Sobre el mapa, una barra: «⏱ Action Phase · N impulses so far · Spain's impulse · last: …», con ⚠ si el último fue fuera de orden.
- **Dos casos congelados cambian, a propósito**: `tm_full_4turns` y `tm_scripted_4turns`, solo en `gv.tm_impulse` (284 y 237 comandos); las tiradas y el diario idénticos.

**9b hecho (1 de diciembre): los CP de cada impulso, en «avisa».** En `impulses.py` (la tabla de acciones con su coste, sacada del reglamento) y `deck_engine.tm_spend_cp`.
- **El presupuesto** de un impulso: los CP de la carta (3 de un obligatorio; los de un evento, si da, los dice su jugador en la barra), más los de los **recursos** con los que lo amplía. **Corregido del 9a**: un recurso jugado no es un impulso nuevo, amplía el del jugador (11.0); fuera de su impulso, avisa.
- **El servidor gasta solo** lo que ya hace: mover una formación (1, por un paso 2, el transporte naval lo que cueste: el PR 5 ya lo calculaba), un asalto (1; no si lo da una carta) y la piratería (2; no por evento).
- **El jugador anota** lo demás en la barra del impulso, «Spend CP on…», con la lista de acciones de las tarjetas de jugador y su coste (reclutar regulares 2, milicia 1, caballería 3, artillería 3; escuadra 2, corsario 1, escolta 1, Nao 2; fortaleza 2 o 3; control de un espacio sin fortificar 1; quitar disturbios 1; guerra exterior 1; consolidar poder 1; movimiento naval 1); las de coste variable (influencia, la dote, declarar la guerra, «otra») piden la cifra.
- **Avisa** (diario y Problemas) cuando se gasta más de lo que tiene el impulso, cuando gasta quien no tiene el impulso, y cuando, tras ampliar con un recurso, se repite una acción ya hecha con la carta sin su +1.
- **Fuera del 9b**: el movimiento naval no se cuenta solo (una acción mueve todos los barcos de la potencia, y el servidor no sabe cuáles van juntos: se anota); las limitaciones de las cartas de casa (6.1), sin comprobar; los costes que cambian por evento (la piratería a 3 entre ciertas potencias), a mano con la cifra.
- **Un caso congelado cambia, a propósito**: `tm_full_4turns`, solo en `gv.tm_impulse` (los movimientos gastan CP); las tiradas y el diario idénticos.

**9c hecho (1 de diciembre): las reglas que esperaban al impulso.**
- **La cuenta de impulsos** de un jugador (la que usan el asedio y el asalto: «no en el mismo impulso en que empezó el asedio», «un asalto por impulso», «los sitiadores no se mueven en el impulso en que sitiaron») sale ahora del registro de impulsos; antes se contaban las cartas del diario, y un recurso que ampliaba el impulso contaba como uno nuevo.
- **La formación que pierde una batalla campal** queda marcada en ese impulso, allí donde acaba (donde se retiró, o dentro de su fortificación). Con la marca: **13.3**, si todas las unidades que intentan evitar la batalla perdieron una en este impulso, la evitan sin tirar (el diario dice «automatic»); **13.1**, si se mueven otra vez en el impulso, avisa. La marca desaparece con el impulso siguiente. Aproximación: el servidor no sigue unidad por unidad; cuenta las unidades de esas potencias que perdieron en ese espacio.

**Huecos de TM, 1: la Peste al salir (1 de diciembre).** `castle/games/tm/plague.py`. 13.1: cada unidad terrestre o naval que sale de un espacio con Peste tira un dado (1-3, eliminada; se tiran todos a la vez y el jugador elige cuáles pierde) y cada líder otro (1-2, al Turn Track). Ahora, cuando un jugador mueve sus piezas desde un espacio con Peste en la fase de Acción, **el servidor tira** (diario «⚕») y: sin nada que elegir (un solo tipo de unidad, o mueren todas) aplica las bajas y sigue con las que quedan; si hay que elegir, el movimiento **espera** (`game_variables.tm_plague`, recuadro en el mapa) a que el jugador diga qué unidades mueren, y después se completa con las supervivientes (hacia una batalla incluida). Los líderes con 1-2 van al Turn Track. El moderador moviendo piezas a mano no tira (G4). Fuera: la Peste del Despliegue de primavera (su propia ruta) y la del Invierno (18.5).

**Huecos de TM, 2: los viajes de las Naos (1 de diciembre).** `castle/games/tm/exploration.py`. Cuando un jugador mueve sus Naos a una Zona Oceánica (desde otra, o desde la caja de Naos construidas) en la fase de Acción, el servidor:
- **avisa** si no puede ir allí (16.1: en los turnos 1 y 2 solo Portugal y a la zona del turno, o a las tres primeras con School of Sagres; desde el turno 3, las zonas 1, 2 y 3; las demás solo con Overseas Voyages jugado) o si tendría más de dos Naos en el mapa de exploración;
- **tira el Control de navegación** de cada Nao que cruza un Paso Peligroso (los bordes rojos del mapa: 1-A, 2-B, 3-B, 3-4): 2D6 + tripulación (+1 Maritime Technology), 2-5 hundida (al Turn Track), 6-7 dañada (si ya lo estaba, hundida); entre la zona 1 y la A no, con cinco o más Islas Canarias;
- **tira Terra Incognita** si el jugador no ha explorado la zona, con la primera Nao que movió (2D6 + tripulación; +1 Maritime Technology; +1 al musulmán hacia 1, 2, 3, A y B con Ceuta o con Gibraltar tomado antes de Muley Hacén): 2-5 hundida (sin efecto y sin avanzar con Experienced Pilot), 6-8 dañada y no avanza, 9-10 explorada (pone el marcador), 11+ también el PV de Cartografía si queda. Las demás Naos la siguen si explora; si no, se quedan.
- Supuestos: las islas Canarias por sus espacios (Gran Canaria: Gáldar, Telde, Real de Las Palmas; Tenerife: Añaza, Acentejo, La Laguna, Taoro; las otras cinco, un espacio cada una); los bordes rojos del mapa son los Pasos Peligrosos; Overseas Voyages (TM-028) y School of Sagres se reconocen por haberse jugado. El moderador moviendo a mano no tira. Fuera: fundar asentamientos (sigue a mano) y los modificadores del Invierno.

**Huecos de TM, 3: Sack y los independientes (1 de diciembre).**
- **Sack (56)**: además de tirar los dados, el servidor da ahora el recurso naval del fondo a la mano del atacante, una carta del mazo con 5-6 y, en una llave de otro jugador, una carta al azar de la mano del anterior dueño con 5-6 (sin cartas de casa ni recursos). El diario no nombra lo robado.
- **Los independientes (21.8)**: sus unidades defienden ahora contra cualquier potencia que entre en su espacio (antes no se las consideraba enemigas y las unidades convivían); como una menor inactiva (21.1), no interceptan ni evitan la batalla. En un espacio sin fortificar nunca se retiran: si no mueren en la batalla, se retira el atacante.
- **Corregido, las menores inactivas (21.1)**: el servidor respondía siempre «quedarse a luchar»; ahora, con cuatro unidades o menos, se repliegan a su fortificación, y si pierden una batalla en su espacio fortificado conservan hasta cuatro dentro y pierden el resto.
- Fuera: los guanches activados por un evento (los mueve a mano el jugador que lo jugó) y Maximiliano.

**Huecos de TM, 4: las guerras exteriores (1 de diciembre).** `castle/games/tm/foreign_war.py`. 20.9: la acción «Fight Foreign War» (1 CP) de Francia (Guerra contra Borgoña, Guerra de Bretaña) y de Portugal (Insurrección tribal), con un botón «Fight (1 CP)» junto a la carta en el mapa.
- Es una **batalla campal** entre todas las unidades de la potencia en la carta y todos los independientes, resuelta por `battle.py` con las mismas ventanas (cartas de respuesta y de combate, carga de caballería) y tres diferencias: **ningún defensor recibe dados extra** (ni el +1 ni el estratégico), **no hay retirada** (ni, por tanto, persecución ni asedio), y los líderes de la potencia **no se capturan** si sus unidades mueren: siguen en la carta (supuesto: 20.9 no dice quién los capturaría).
- Los insurgentes tribales luchan **como milicia**. En Bretaña, la milicia castellana que apoya a los bretones lucha con ellos y las bajas que inflige Francia **alternan**: primero un bretón, luego una milicia.
- **Sin independientes en la carta, la guerra acaba**: las unidades de la potencia van a París (Francia) o a la llave portuguesa que el jugador elige (si Portugal no tiene ninguna, se quedan en la carta), y la potencia gana el **PV de vencedor** (una vez por guerra; se apunta en `tm_vp` con el tipo del marcador). Si quedan independientes, la guerra sigue y hará falta otra acción.
- El servidor gasta el CP de la acción en el impulso (9b).
- Fuera: la Guerra otomano-veneciana (sus unidades salen de las reservas de varias potencias; sigue a mano), dónde van las milicias castellanas que sobreviven a los bretones (el reglamento no lo dice: las mueve el moderador, y el diario lo señala), construir directamente en la carta y los mínimos de unidades (ya los cubre el reclutamiento a mano).

## 17. Los eventos de las cartas de TM, por tandas (1 de diciembre)

**La marca.** Cada carta cuyo evento (o efecto de respuesta o combate) resuelve el servidor lleva en la página una marca junto a su nombre: **⚙ auto** (verde: todo lo que dice la carta) o **⚙ partial** (ámbar: una parte; el resto, a mano). Al pasar el ratón se lee qué hace CASTLE y qué queda a mano. La fuente es una sola, `castle/games/tm/events.py` (`REGISTRY`), que llega a la página en cada carta (`CastleCardOut.automation`): mano, catálogo, pilas, cartas jugadas. Una carta entra en el registro solo cuando el servidor la resuelve de verdad.

**El mecanismo.** Al jugar una carta como evento (`deck_engine.play_card`), su manejador aplica lo que no pide elección; si la carta pide elegir (espacios, un líder, una opción), deja una pregunta en `game_variables.tm_event` y la página la muestra encima del mapa: el jugador elige y «Apply», o «Do it by hand» y CASTLE no hace nada más. Los eventos jugados mientras otro espera se ponen en cola. Al terminar, los CP que da el evento se apuntan en el impulso (9b), salvo en los Titulares. Los eventos nuevos entran en la pausa de Witchcraft que ya existía (si su poseedor lo pidió).

**El texto de las cartas.** El que está cargado en CASTLE, leído de staging con la exportación pública del catálogo (`GET /api/castle/cards/export?game_type=tm`, CSV en las columnas del importador, o JSON con `&format=json`; pública por decisión del responsable el 1 de diciembre, solo con sesión iniciada desde el 21 de diciembre), cotejado con las secciones del reglamento impreso que cada carta cita. La tanda 1 se escribió primero con la hoja «Tanto Monta» de 2024 y se cotejó después con el catálogo: las reglas coinciden; cambian los nombres (Consolidation of Power, French Court Intrigue, The Plague, Catalan Remences, Portugal, Master of the Atlantic), ya puestos.

**Tanda 1 (hecha).**
- Marcadas, porque ya las resolvía el servidor: las cartas de combate y respuesta en las ventanas de batalla, asalto y combate naval (42 a 62, salvo 49, 58 y 60; parciales 47, 53, 61 y 62), los nuevos gobernantes y Papas (parciales: falta resolver el control del Papado, 21.7), Muley Hacén, Alcáçovas, Barcelona y Tordesillas (parciales), Espionage (parcial: el uso de la fase de Acción), Experienced Pilot y Ruler Falls Ill.
- **Nuevas**: Portugal, Owner of the Atlantic (14; los siete puertos de 20.3, sin los que están en disturbios); el comienzo de las guerras exteriores (16, 17 y 24: los independientes en la carta; luego «Fight»); Consolidating Royal Power (70) e Intrigues at the French Court (77), con el PV de cada casa la primera vez que llega a 5; Peasant Revolts (85) y Catalan Presses (102, con el PV de Remences); Poisoned Wine (86, parcial: recolocar el líder el turno siguiente sigue a mano); Rise of the Universities (88); School of Sagres (91, parcial: los límites de Naos y asentamientos los comprueban los jugadores); Maritime Technology (105); Black Plague (117, parcial: la prohibición de entrar y reclutar).
- **Los nuevos reyes cambian también la ficha del líder** en el mapa (Carlos VIII por Luis XI, Bragança por Afonso V al subir João II, Manuel I por João II, Luis XII por Carlos VIII), en el mismo espacio; si el anterior estaba capturado o fuera del mapa, el nuevo se coloca a mano. TM-020, como dice la carta impresa (comprobada por el responsable): muere Afonso V y entra Bragança en su espacio; la ficha de João II ya está en el mapa desde el despliegue de 1470 (Lisboa). (Bragança solo empieza en el mapa en el escenario de 1490.)
- **Corregido de paso**: con Experienced Pilot jugado para él, un jugador ya no tira el Control de navegación (antes solo se aplicaba a Terra Incognita); el PV de la Insurrección tribal usa su marcador (`vp_tribal`).

**Tanda 2 (hecha): diplomacia, influencia y los nuevos Papas.**
- **Un nuevo Papa** (15, 27, 32, 39 y 41), jugado o resuelto en el Invierno como evento obligatorio: se desactiva el Papado (sus espacios en manos de su aliado vuelven a él), los marcadores de control cristianos salen de sus espacios natales, se tira el estado diplomático con la afinidad del Papa (todos tiran), el ganador roba una carta (no en el Invierno) y elige dos movimientos de influencia de cualquiera, arriba o abajo, en las menores italianas (el musulmán si controla Roma). **A mano** (parcial): desplazar las unidades cristianas de los espacios papales y reponer cinco regulares y una escuadra; el ganador cristiano aliado de un musulmán que lo mantiene inactivo; César Borgia.
- **Diplomatic Offensive (73)**, **Genovese Diplomacy (78)**, **Lorenzo the Magnificent (82)**, **Roman Curia (89)**, **Venetian Intrigue (109)**, **Clash of Interests in Navarre (122)** y **Diplomatic Miscue (128)**: completas, con sus dos opciones; la influencia (0 a 6, los vetados por guerra a 0), la comprobación de estado opcional con los dados del servidor (la de un evento: solo tiran los que tienen tanta influencia o más), las desactivaciones (los espacios vuelven a la menor) y las vueltas a las casillas iniciales.
- **Machiavelli (124)**, parcial: la influencia y los 3 CP; la declaración de guerra gratuita, a mano.
- El mecanismo admite ahora que la pregunta la conteste otro jugador (el ganador del Papado, no quien jugó la carta) y preguntas en varios pasos; las líneas del diario llevan el nombre de la carta.

**Tanda 3 (hecha): cartas, recursos y PV condicionados.**
- **Completas**: Spice Trade (36; según quién la juega: Agadir y Tánger; Génova o Venecia controladas o aliadas, con la elección de quién gana el PV; Anfa, Agadir y un asentamiento en la zona 3), Boabdil Captured (112; la carta de la mano musulmana, Boabdil al calabozo español, la elección de España y, si lo libera, su PV y la llave nazarí que elige el musulmán) y Portuguese Commercial Settlements (116; los dados por zona, un recurso por cada 5 y un PV por cada 6).
- **Parciales**: Kingdom Tribute (81; las cartas, el marcador −1 Card y el recurso; a mano los disturbios que pone cada rival y la carta que se descarta), Missive between Kings (83; a mano la carta que se regala), Aixa (99; a mano mirar la mano), Resistance of the Beltranejos (107; Tui, las dos regulares y el PV; a mano las reglas de la nueva llave), Baza, Guadix and Almería (110; a mano el desplazamiento), Jews Expelled (123; a mano quedarse una de las dos cartas), Bartolomé de las Casas (127; a mano el cambio o la devolución) y Slave Trade (108; a mano poner un recurso en una Nao o un asentamiento).
- Las cartas robadas o tomadas de una mano nunca se nombran en el diario.
- Aplazadas: Mediterranean Trade Control (21) y Trade Rivalry with England (29), porque sus tablas de comercio viven dentro de la máquina del Invierno; Natural Disasters (115) y Asian Wako Pirates (119), que necesitan tocar asentamientos y piratería oceánica con cuidado.

**Tanda 4 (hecha): unidades y líderes en el mapa.**
- **Completas**: Abencerrajes (66; la milicia musulmana que elige el jugador, hasta 6, y si juega el musulmán otras tantas regulares) y Great Drowsiness (103; con unidades de una gran potencia en las Canarias, hasta 3 guanches que elige el jugador; los 3 CP).
- **Parciales**: Ottomans Seize Otranto (23; las 4 regulares otomanas, el control norteafricano, los 2 PV y la comprobación de Nápoles en la que compiten todos; a mano desplazar lo que había y quitar los PV si se pierde Otranto), Cardinal Cisneros (37; solo con Isabel muerta: 2 unidades de las Órdenes y el control en Orán y Bugía, y la guerra entre España y el Norte de África; a mano el desplazamiento), Guanche Rebellion on La Gomera (104; un dado por unidad, los dos guanches; a mano desplazar a los supervivientes), Bencomo (111; comprueba Acentejo, pone a Bencomo y 3 guanches, 7 CP; a mano reservar 5 para los guanches), Island People's Pride (19; los dos guanches que se tiran por el acantilado; a mano los 5 CP de acciones guanches) y Cesare Borgia (120; Borgia y 4 milicias, y para Francia los espacios italianos independientes sin tropas; a mano retirarlo al final del turno y 21.7 con Alejandro VI).
- Aplazadas a la tanda 5: la muerte de Ferrante de Nápoles (34) y la Regencia de Argel (33), que ya tiene su interrupción del Invierno; City States Rebel (69), Famine (76), Supply Shortage (94), Unexpected Reinforcements (96), North African Aid (113) y Morisco Uprising (125).

**Tanda 5 (hecha): las cartas de casa.** Un paso común de colocación: una elección por unidad, «tipo en espacio», entre los tipos y espacios que permite la carta (natales, controlados y sin asedio; las escuadras solo en puertos).
- **Completas**: Queen Joanna (4; los dados por espacio natal beltranejo del grupo que se elige, con la elección del 6, y 4 CP; o el PV por una llave natal) y Council of the Principality (9; la carta y 3 CP si Cataluña tiene Barcelona, o las unidades catalanas).
- **Parciales**: Alhambra (1; a mano la repetición del asalto), Sultanate of Fez (2; a mano la declaración de guerra), Overseas Kingdom (3; a mano los movimientos navales), Tanto Monta (5; a mano recuperar la carta del descarte), Crown of Aragon (7; con «una de cada tipo salvo regulares» comprobado; a mano el movimiento de despliegue), Power of the Crown (8; también a la carta de guerra exterior; a mano la cancelación como respuesta), The Rise of France (10; a mano el movimiento y el límite de 4 en un espacio sitiado), Portuguese Explorations (11; a mano los movimientos navales y los recursos), Barbary Pirates of Tlemcen (12; a mano reservar los 8 CP y la caravana) y la Bula Papal (130; los 4 CP; a mano la excomunión o la cruzada).
- Seed of an Empire (6) queda para después: sus reglas de colocación (Naos, Canarias, una de cada tipo) piden más cuidado.

**Tanda 6 (hecha): las aplazadas de más calado.**
- **Death of Ferrante of Naples (34)**, jugada o en el Invierno obligatorio del turno 4, según 21.7: Nápoles deja de ser menor (sin influencia, sin unidades, sin control fuera de Nápoles y Otranto; sus espacios pasan a independientes con la marca `naples_dissolved`, que leen el servidor y el mapa; ya no se resuelve su estado diplomático); el caso según quién tenga la ciudad de Nápoles (una gran potencia: dos regulares y guerra con España y Francia; el Papado: dos regulares papales; nadie: dos independientes, y dos más en Otranto si nadie lo controla); el reparto (España: Seminara, Taranto y Atella; Francia: L'Aquila, Gaeta y Pescara), la guerra entre España y Francia, sus unidades, y el Tratado de Barcelona fuera del juego (quien lo tenga roba otra). A mano: desplazar las unidades ajenas y que el Norte de África o Portugal rechacen la guerra.
- **Famine (76)** y **Supply Shortage (94)**, completas: las pilas de 5 o más (con las menores aliadas) pierden 2 (las del jugador, 1) a su elección; la mitad de las unidades de un jugador en un espacio, elegidas por su dueño (los independientes, al momento).
- **City States Rebel (69)**, parcial: 6 dados (aciertan 5 y 6, supuesto), las bajas que elige el dueño y, si no queda nadie, los líderes capturados por quien la jugó (los navales al Turn Track) y el control a la potencia natal con una regular. A mano: Ragusa, Milán y los espacios nazaríes rendidos.
- **Morisco Uprising (125)**, parcial: el recurso de caravana y, donde elige el musulmán, los marcadores y las regulares moriscas. A mano: volver a robar si el recurso no da CP, y las reglas de 20.1.
- **Corregido**: según 21.8, los guanches luchan como milicia salvo con Bencomo; el servidor los contaba siempre como regulares.
- Siguen aplazadas: la Regencia de Argel (33; ya la resuelve la interrupción del Invierno), las de comercio (21, 29), Natural Disasters (115), Wako (119), Seed of an Empire (6), Unexpected Reinforcements (96) y North African Aid (113).

**Tanda 7 (hecha): comercio, Seed of an Empire y refuerzos con presupuesto de CP.**
- **Completas**: Mediterranean Trade Control (21; la tirada en la tabla del Mediterráneo para España si Génova es su aliada o la controla, para Portugal si Génova está inactiva, con +1 Génova, +1 Florencia y +2 Venecia controladas; y para el musulmán o Francia el recurso y la carta de la mano del otro), Trade Rivalry with England (29; la tirada de la Mesta de España con sus puertos cantábricos, y para Portugal o Francia el recurso y la carta), Seed of an Empire (6; cinco unidades en espacios natales castellanos, la caja de Naos o un espacio canario válido, hasta 3, una de cada tipo salvo regulares), Unexpected Reinforcements (96; hasta 5 CP de unidades donde controlas o tienes unidades, con el límite de 4 en una pila sitiada), Canary Islands Conquest (101; 6 CP de unidades en tus espacios canarios, y 4 CP más si no eres España) y Ransom (87; los líderes de un calabozo, cada dueño elige su espacio fortificado natal; 3 CP).
- **Parciales**: North African Aid (113; a mano Kemal Reis), Sea Dog (92; vuelven las unidades navales del Turn Track y 2 CP; a mano los movimientos navales), War Preparations (97; la carta y la regular; a mano pagar las guerras y los privilegios del despliegue) y Andalusian Nobles Seize Alhama (100; control, milicias, la mitad de los nazaríes eliminados a elección de España, el marcador; a mano el desplazamiento).
- Los costes de las unidades son los de la tabla de acciones (regular 2, milicia 1, caballería 3, artillería 3, escuadra 2, Nao 2).

**Tanda 8 (hecha): los asentamientos.** Con las mismas funciones que usa la página (`tm_set_colony_owner`, `_tm_colony_take_resource`), así que el diario y las cartas de recurso quedan como si lo hiciera el jugador.
- **Completa**: Natural Disasters (115; dos asentamientos sin fortificar en dos zonas y sus recursos, descartados; tres dados y uno más por cada 5-6; el PV si la juega Francia o el musulmán).
- **Parciales**: Settlement Surrenders (93; el asentamiento sin fortificar de un rival, en una zona que has explorado, pasa a ser tuyo y su recurso a tu tarjeta; a mano retirarlo si no te quedan asentamientos en la reserva), Without Previous Declaration (98; lo mismo en las zonas 1 a 3 y 3 CP; a mano la declaración de guerra) y Asian Wako Pirates (119; el PV; a mano la piratería de 6 dados).

**Tanda 9 (hecha): los grandes viajes y lo que quedaba.**
- **Completas**: Overseas Voyages (28, jugada o en el Invierno del turno 4; las Naos de Colón en la zona 1 y de Vasco da Gama en la 3, o en la zona explorada más cercana, o en la caja de Naos), Christopher Columbus (121) y Vasco da Gama (126) según 16.7 (los 2 PV, con el lado de 1 PV volteado; una Nao del jugador a la zona 7 o 5, la exploración con menos de 9 contado como 9, el asentamiento que funda en el espacio que elige, el recurso naval; 4 CP si la juega otro).
- **Parciales**: Treaty of Etaples (30, también en el Invierno del turno 3; la guarnición contra Inglaterra a París, la escuadra y Casanove a un puerto natal, el marcador de Étaples para el comercio del Mar del Norte), Albuquerque (67; la Nao o la influencia y la comprobación; a mano los movimientos navales), Diplomatic Movements (72; la desactivación y la activación para el jugador si puede ser su aliado; a mano el descarte extra y el momento de juego), Nasrid Raids (84; la carta española y el espacio que toma el musulmán; a mano la condición de la caballería) y Marriage Policy (114; los 2 CP; a mano las bodas en su tabla).
- Quedan sin tocar: Emperor Maximilian (13, 20.7), Treachery! (95), Ottoman-Venetian War (129), Holy Inquisition (60), Strategic Anticipation (58) y Boarding and Capture (49), además de la Regencia de Argel (33), que resuelve el Invierno.

**Tanda 10 (hecha): las cartas de impulso y Treachery!**
- **Holy Inquisition (60)**: el jugador cristiano cuyo impulso iba a empezar lo pierde; el registro de impulsos lo anota («lost the impulse») y el turno pasa al siguiente.
- **Strategic Anticipation (58)**: un impulso extra de 3 CP antes del del rival (se puede ampliar con un recurso); el rival juega después.
- **Treachery! (95)**: jugada como evento, se elige el asedio y empieza el asalto (o desde la lista de asedios, «Card: immediate assault»), con todos los requisitos dispensados; si tras el asalto los sitiadores siguen superando a los de dentro, los defensores caen todos, sus líderes son capturados y el espacio cambia de manos. Desde la lista de asedios también cuenta como el impulso de quien la juega.
- Quedan sin tocar: Emperor Maximilian (13; 20.7), la guerra otomano-veneciana (129), Boarding and Capture (49) y la Regencia de Argel (33, que resuelve el Invierno).

**Tanda 11 (hecha): Maximiliano, la Regencia de Argel y Boarding and Capture, las tres parciales.**
- Emperor Maximilian (13): Milán y Metz vuelven a su guarnición inicial (8 y 4) si son independientes y no están sitiadas; las guerras exteriores de Francia reciben 5 independientes y a Maximiliano (Borgoña primero) si no está sitiando; la marca del evento para el Tratado de Senlis. A mano: el socorro de una ciudad sitiada y el ataque a una francesa (20.7, pasos 1 y 2), que se libran ronda a ronda.
- Algiers Regency (33) jugada en la fase de Acción: Argel norteafricana, 4 regulares otomanas, 3 corsarios, Barbarroja en lugar de Kemal Reis, 6 CP. Exigida por el Invierno, sigue su paso propio. A mano: reservar los CP para acciones navales.
- Boarding and Capture (49): la Nao o la escuadra rival que comparte zona con una tuya queda abordada (la escuadra pasa a tu flota). A mano: el uso de una Nao abordada.
- Solo queda sin tocar la guerra otomano-veneciana (129), una guerra exterior naval con reglas propias.

**Tanda 12 (hecha): las que faltaban, todas parciales.** Armagnac rebels (68; disturbios en Auch y dos espacios vecinos que se eligen, Armagnac −3 y otras dos casas −1; a mano la guerra gratuita de Francia contra España), The Desert (71; la primera opción, 3 unidades de una formación no musulmana en un espacio natal norteafricano sin puerto, y 2 CP; a mano la segunda), Holy War (79; los 6 CP; a mano la guerra y el intercambio de unidades), Italian Renaissance (80; los 2 CP, la carta, y la elección de Francia de bajar tres casas por 1 PV; a mano el impulso nuevo) y la guerra otomano-veneciana (129; los 2 CP; a mano la guerra naval).

**Completando las parciales (2 de diciembre).**
- **La declaración de guerra gratuita**, con las mismas declaraciones legales que el Segmento de Guerra (`diplomacy.dow_options`, 9.4) y sus mismos efectos (la guerra y la influencia vetada en una menor): Sultanate of Fez (y 4 CP salvo contra España), Without Previous Declaration, Armagnac rebels (la de Francia contra España, que decide Francia), Holy War (la del musulmán) y Machiavelli. A mano: resolver una menor a la que se declara la guerra (9.4, paso 4).
- **Recuperar una carta del descarte** (Tanto Monta, con Isabel viva): la lista del descarte sin la Bula Papal, The Plague, los eventos obligatorios ni las cartas que el jugador jugó este turno (6.2). A mano: no volver a jugarla como evento si ya lo fue este turno.

- **El desplazamiento (12.5)**, que pedían seis cartas: las unidades terrestres y los líderes de ejército al espacio fortificado (o llave natal) más cercano que controle su potencia, las navales al puerto más cercano, contando las Zonas Marítimas como espacios; quien no tiene adónde ir se queda y el diario lo dice. Supuesto: en un empate, en lugar de elegir el dueño, se toma el primero por nombre. Ahora lo hace el servidor en Ottomans Seize Otranto, Cardinal Cisneros, Baza Guadix and Almería, Guanche Rebellion on La Gomera, Andalusian Nobles Seize Alhama y Death of Ferrante.
- **Cesare Borgia** sale del mapa al terminar el turno.
- **Kingdom Tribute** con 3 cartas: cada rival, por turno, pone su marcador de disturbios en un espacio desocupado de quien la jugó (cada uno elige el suyo). A mano: la carta que se descarta.

**Resultado: todas las cartas de TM con evento llevan ya su marca** (59 completas y 68 parciales); solo quedan sin ella las tres que no tienen evento (63 a 65).

**Las tandas siguientes (propuesta).**
- 3: cartas y recursos (81, 83, 108, 116, 123, 127) y los eventos de PV condicionados (36, 100, 107, 110, 112, 115, 119).
- 4: unidades y líderes en el mapa (19, 23, 33, 34, 37, 66, 69, 76, 94, 96, 103, 104, 111, 113, 120, 125).
- 5: las cartas de casa (1 a 12 y 130), con sus opciones, y lo que queda (exploración, Colón y Vasco da Gama, guerra otomano-veneciana).

## 18. El menú de acciones del impulso de TM (2 de diciembre)

Al jugar una carta por CP, la barra del impulso muestra al jugador cuyo impulso es el menú
de todas las acciones de su Player Card con su coste en ese momento (11.0: +1 si se repite
tras ampliar el impulso con un recurso; caballería nazarí 2, 17.2) y los CP que le quedan.

- `games/tm/actions.py`: `menu` (acciones, coste, si se puede y por qué no, lugares legales),
  `choices` y `execute`. CASTLE ejecuta por sí mismo reclutar (regular, milicia, caballería,
  artillería), construir (escuadra, corsario, escolta, Nao, fortaleza en el mapa o en un
  asentamiento), controlar un espacio sin fortificar, quitar disturbios y consolidar el poder
  (Francia). Reglas: espacios propios controlados sin enemigos, disturbios ni peste (12.2,
  17); puertos para lo naval; Naos desde el Turno 3 salvo Portugal (dos por turno, tres con
  Sagres); fortalezas con los marcadores de la Player Card; control con línea de
  comunicación y presencia (12.4).
- `impulses.budget` y `impulses.cost_now`. Rutas `GET/POST /api/castle/games/{id}/tm/actions`:
  la segunda exige la Fase de Acción, que sea su impulso y que el coste quepa en lo que
  queda; si no, la rechaza. Diario: `tm_action`, con la marca ⚙ auto.
- El transporte naval cuesta 1 CP por cada Zona Marítima o puerto en que entra, 2 como mínimo (16.3); el menú lo muestra como «2+ CP» y no lo ofrece con menos de 2 CP.
- Mover, transporte y movimiento naval, asalto, piratería y guerra exterior siguen en sus
  herramientas del mapa (que ya descuentan sus CP). Lo que no se puede hacer ahora queda plegado en «Not possible now».
- El orden de impulsos y el gasto anotado a mano siguen en modo aviso.
- Declarar la guerra no es una acción del impulso (9.4): se paga con cartas en el Segmento de Guerra de la Fase Diplomática, o viene de un evento (Holy War, Sultanate of Fez, Papal Bull...), de la activación de un menor o, contra el Papado, cuesta una carta al azar de la mano (21.7). Por eso no está en el menú ni en la anotación a mano.
- Influencia diplomática (21.5) y dote (19), también desde el menú. La influencia sube
  un nivel por acción y cuesta lo impreso en la casilla de destino de la Tabla de
  Influencia: Papado y Navarra 1 CP en los niveles 1 a 3 y 2 CP en los 4 a 6; Venecia,
  Génova, Florencia y Nápoles 1 CP siempre (`minors.INFL_COST`). No se compra en el
  nivel 6, con el menor resuelto este turno, tras declararle la guerra ni en Nápoles
  disuelto. La dote es de España desde el Turno 3: de 1 a 5 CP en una sola acción para
  un hijo vivo, soltero y con pretendiente libre (Juan, el heredero, toma su +4 con 1 CP;
  Isabel y Alfonso con la Paz de Alcaçovas se casan sin dote). La tirada de la boda sigue
  en la Fase de Bodas. Cada opción lleva su coste; el menú muestra «1+ CP» cuando varía
  y desactiva lo que no cabe en los CP que quedan.

## 19. Los líderes vuelven del Track de Turnos (8.1; 2 de diciembre)

- Al cambiar de turno, el Track de Turnos se sigue vaciando en la reserva (escuadras,
  Naos), salvo los líderes de TM, que esperan a la Fase de Robo del turno nuevo.
- `winter.turn_track_leaders`: un líder de ejército entra en un espacio natal controlado
  (clave, fortificado, estratégico; entre iguales, donde más unidades tenga su poder); un
  líder naval en un puerto natal bajo control amigo (donde más escuadras tenga su jugador;
  luego clave, fortificado, estratégico). Sin sitio, sigue en el Track y lo intenta el turno
  siguiente. El jugador puede mover después el líder a otra clave de su poder (8.1).
- Corregido: un líder nuevo de la Tabla de Líderes o uno de vuelta de la cuarentena de la
  Peste que no tenía dónde entrar desaparecía; ahora espera en el Track de Turnos.
- Los de la cuarentena del Invierno (18.5) siguen volviendo a los dos turnos (`tm_quarantine`).

## 20. El paso 4 de 9.4 tras una guerra gratuita a un menor (2 de diciembre)

- Holy War (TM-079) y Machiavelli's "The Prince" (TM-124) pueden declarar gratis la guerra a
  un menor. Ahora, como en el Segmento de Guerra: tiran los jugadores Activate del menor
  salvo el declarante (d6 + influencia; el empate, al primero de la lista), y el ganador
  elige en un formulario Intervención (el menor es su aliado, en guerra con el poder que
  declaró, y sus espacios pasan a él) o Aislamiento. El menor queda resuelto para el turno.
- `diplomacy.intervention` es ahora el núcleo común del Segmento de Guerra y de los eventos.
- TM-124 pasa a automática; TM-079 sigue parcial sólo por el intercambio de unidades en sus
  batallas.
- El Papado no es objetivo de declaración en el gráfico diplomático (21.7 tiene su propio
  mecanismo), así que no le alcanza este paso.

## 21. El socorro de Maximiliano a Milán o Metz (20.7 paso 1; 2 de diciembre)

- `games/tm/maximilian.py`. Al jugarse Emperor Maximilian of Austria (TM-013), si Francia
  sitia Milán y/o Metz, Maximiliano (2-8) llega con 8 regulares independientes a cada una y
  se libra de inmediato una batalla de socorro: los de dentro se suman al ataque contra los
  sitiadores franceses. Responde por Maximiliano quien ejecuta el evento (España si lo jugó
  Francia); las bajas de los independientes las toma el servidor.
- Desenlace: más impactos de Maximiliano, los franceses se retiran como perdedores, el sitio
  se rompe y todos los independientes supervivientes quedan de guarnición; empate, hasta
  cuatro entran y el resto se retira del mapa; menos impactos, el socorro es eliminado (los
  que estaban dentro vuelven a entrar). Maximiliano sale del mapa tras el combate en todos
  los casos. Líderes franceses sin unidades frente a independientes, al Track de Turnos.
- Con las dos ciudades sitiadas, el ejecutor elige el orden y la segunda batalla sigue sola;
  después, si hay guerra exterior francesa, Maximiliano va a ella (paso 4).
- Ganchos en `battle.py` (`st["maximilian"]`): sin captura ni persecución, su desenlace en
  lugar de la retirada, y el cierre del sitio.
- Paso 2 (reconquista): ver §22.

## 22. Maximiliano ataca una Milán o Metz francesa (20.7 paso 2; 2 de diciembre)

- `maximilian.reconquer_start`: Maximiliano y 8 regulares independientes atacan la ciudad
  francesa que elige el ejecutor; la campaña vive en `gv["tm_maximilian"]`.
- Una ronda al jugarse el evento y otra al comienzo de cada impulso posterior del jugador
  que lo jugó, también si pasa (`deck_engine.tm_impulse_note`; no las respuestas ni las
  ampliaciones con recurso). Si hay otro combate en curso, la ronda espera a que termine.
- La ronda: con más de 4 franceses, batalla campal; con 4 o menos, Francia elige refugiarse
  dentro (asalto inmediato) o combatir en campo; con la ciudad ya sitiada por él, asalto sin
  requisitos (15 exime a sus fuerzas).
- Fin: derrotado en campo (o con empate), o sin unidades bastantes para sitiar, se va toda su
  formación; la ciudad tomada, o sin franceses, queda con su guarnición independiente y él
  se retira. Los líderes franceses no son capturados por independientes: al Track de Turnos.
- Si la carta activa a la vez un socorro (paso 1) y la reconquista, ésta espera al socorro;
  con la reconquista en marcha, Maximiliano no va a la guerra exterior (paso 4).
- TM-013 pasa a la marca automática completa.

## 23. La guerra otomano-veneciana (TM-129; 20.9; 2 de diciembre)

- `games/tm/ov_war.py`; la guerra vive en `gv["tm_ov_war"]` y en la casilla
  `ottoman_venetian_war`.
- Al jugarse: la escuadra veneciana y la española de las espadas cruzadas y tres otomanas a
  la carta; el Gran Capitán con los cristianos (aunque esté capturado, sitiado o fuera del
  mapa); Kemal Reis con los musulmanes (sale del mapa, o vuelve sólo para esta guerra si
  Barbarroja ya lo había sustituido). Venecia aliada del musulmán se desactiva; su escuadra
  la lleva Portugal (también con Venecia neutral) o el aliado cristiano de Venecia. Quien
  jugó la carta puede librar gratis la primera ronda. Los 2 CP de la carta, una vez.
- Ronda (Fight Foreign War, 1 CP; un cristiano puede gastar 2 para los 2 dados del Gran
  Capitán): 2 dados por unidad naval, Kemal Reis 1, el Gran Capitán 1 (2 en la ronda
  gratuita de un evento cristiano o por 2 CP), el bando que actúa 1 más. 5 o 6 impacta;
  cada dos impactos hunden una unidad; sin retirada; los líderes no mueren; lo hundido sale
  del juego. Las pérdidas cristianas las elige quien gasta los CP.
- Fin: los supervivientes a casa, un puerto por potencia ganadora (la española a un puerto
  español de Italia o Sicilia; la veneciana a Venecia; las otomanas, como escuadras o
  corsarios, a un puerto natal bereber u Otranto si es musulmán), con un regular cada una
  (aragonés, veneciano, otomanos); Kemal Reis a casa (con la flota si ganan los musulmanes)
  salvo que Barbarroja lo hubiera sustituido; el Gran Capitán a un espacio natal aragonés o
  castellano controlado y no sitiado; PV: cristianos, España 1 y quien lleve la escuadra
  veneciana 1; musulmanes 2; la carta sale del juego.
- Las decisiones (ronda gratuita, pérdidas, puerto y escuadras o corsarios) usan el
  formulario de eventos (`events.ask_later` para las que llegan tras un combate, sin CP).
- Mientras dure la guerra, Venecia no puede aliarse con el musulmán: tira en sus comprobaciones de
  estado; si gana, Venecia deja a su aliado (21.6 paso 4) pero no pasa a ser suya: queda inactiva; tras una declaración de guerra a Venecia no puede
  intervenir (queda aislada). `ov_war.venice_barred`, en `minors.apply`, `diplomacy._next_minor` y
  `events._minor_step4`.

- Revisión (2 de diciembre): una Milán o Metz francesa sin franceses dentro no se toma sola; la
  ronda es un asalto contra la plaza vacía (15.1 pasos 3 y 9: 1 dado por infantería más su valor,
  contra el dado de la plaza; con un impacto es suya). Tras ganar en campo, el asalto llega en el
  impulso siguiente.
- El socorro (paso 1) vale para toda Milán o Metz sitiada por Francia, sea de quien sea: si la
  tiene España o Portugal, sus unidades de dentro se suman al ataque y la ciudad sigue siendo suya.
  Una Milán o Metz española o portuguesa no sitiada por Francia no se ve afectada (los pasos 2 y 3
  exigen control francés o independiente).

## 24. Los cinco Papas: la sucesión de 21.7 completa (2 de diciembre)

- `events._papal_succession`, en el orden de 21.7, tras desactivar el Papado y quitar el
  control cristiano de sus espacios: las unidades cristianas que haya en ellos, desplazadas
  (12.5); la potencia cristiana en guerra con el Papado que tenía Roma o Rávena gana 1 PV por
  cada una (`vp_papal_return`, una vez por partida y jugador) y su guerra termina con el nuevo
  Papa; se reponen 5 de fuerza en regulares papales y la escuadra en los espacios natales
  (en Roma, si no Rávena, si no Ancona, bajo control papal; la escuadra, ficha única, vuelve
  a casa si estaba fuera).
- Un ganador cristiano aliado de una potencia musulmana deja el Papado inactivo
  (`minors.apply`), conservando la carta y los movimientos de influencia.
- Con Alejandro VI: si Borgia está en el mapa y el Papado queda aliado de otro jugador
  cristiano que el suyo, Borgia y las unidades papales con él van a Roma y pasan a ese jugador.
  `gv["tm_borgia_by"]` guarda ahora de quién es Borgia (TM-120).
- `diplomacy._set_relation(..., None)` quita el marcador (ni guerra ni alianza).
- Queda a mano sólo el control musulmán del Papado con Borgia (TM-120 con Alejandro VI) y
  su final cuando muere Alejandro VI.

## 25. Lo que una carta permite durante su impulso: movimientos navales y CP navales (2 de diciembre)

- El movimiento naval (16.1: 1 CP mueve todos los barcos y Naos de una potencia una casilla) se
  declara ahora en el menú de acciones, por potencia (España una sola armada; el musulmán y
  Francia eligen cuál; las Naos musulmanas con el Norte de África); después se arrastran los
  barcos. Antes no se cobraba en ningún sitio.
- `impulses.grant` / `grants_of`: permisos en la entrada del impulso, que leen el menú, el
  cobro (`spend`, `cost_now`), la piratería y los viajes de las Naos:
  - `naval_move`: movimientos navales gratis (Overseas Kingdom y Portuguese Explorations,
    primera opción; Albuquerque; Sea Dog: 2 cada una). Coste 0 hasta agotarlos.
  - `only` / `only_label`: los CP del impulso sólo para acciones navales (Barbary Pirates of
    Tlemcen: corsarios, escuadras, movimientos navales y piratería; Algiers Regency:
    movimientos navales y piratería). El menú apaga el resto; anotado a mano, avisa.
  - `piracy_no_markers`: la piratería no pone marcador ni mira los límites por zona (las dos
    anteriores), pero cuesta sus CP.
  - `nao_settlement`: una Nao construida va directa a un asentamiento propio sin Nao (Sea Dog);
    Portuguese Explorations y Albuquerque lo preguntan en su formulario.
  - `mapping`: +1 en las tiradas de Terra Incognita (Sea Dog; la carta dice «Mapping table»).
- Fuera del impulso del jugador (titular, Invierno) no hay permisos: el diario dice «a mano».
- Quedan parciales sólo por otras cosas: Portuguese Explorations (los recursos de la segunda
  opción) y Barbary Pirates (la caravana de Tlemcen).

## 26. Las cartas que tocan las manos (2 de diciembre)

- Campo de formulario «de tu mano» (`events._hand_pick` / `_hand_chosen`): el formulario no
  nombra ninguna carta, porque las variables de la partida son visibles para toda la mesa. La
  página lo rellena con la mano propia de quien contesta (`getHand`), con las exclusiones del
  campo (cartas de casa, la Bula Papal, o sólo ciertas instancias), y el servidor comprueba la
  respuesta contra la mano real.
- Puerto de eventos: `hand_cards`, `random_card`, `discard_card`, `give_card` y `show_hand`
  (la mano se enseña en privado, como el botón Show hand); `steal_card` devuelve ahora qué
  carta robó (`events._steal_id`).
- Kingdom Tribute (con 3): tras los disturbios, la carta que descartas. Missive between Kings:
  la carta que das (ni de casa ni la Bula) y a quién. Aixa: si España tiene un espacio natal
  nazarí original y los nazaríes no se han rendido, (a) España mira la mano musulmana o (b) al
  revés, en privado. Jews Expelled: una carta al azar de España y otra de Portugal (la propia,
  al azar, si eres uno de ellos); te quedas una y la otra se descarta. Bartolomé de las Casas:
  la carta robada a España se devuelve o se cambia por una tuya. Diplomatic Movements: el
  descarte adicional.
- Diplomatic Movements sigue parcial sólo por su momento de juego (titular o primera carta).

## 27. Cartas con reglas propias (2 de diciembre)

- Muley-Hacen seizes Zahara (TM-022): Zahara nazarí, los 4 regulares nazaríes, las unidades
  españolas allí eliminadas y las de otras potencias desplazadas (12.5), 1 PV al musulmán; también
  cuando la exige el Invierno (FORCED_EVENTS). La guerra de la Reconquista ya la ponía el interruptor.
- Treaty of Barcelona (TM-118; 20.7 b): no en el Turno 1 ni tras la muerte de Ferrante. Fernando a
  Barcelona aunque esté cautivo (Zaragoza si España no tiene Barcelona; si tampoco, no se mueve); el
  Rosellón francés a Aragón con desplazamiento; cada uno devuelve los espacios natales del otro que
  tenga (Francia: sólo la propia potencia francesa, no Cataluña) y quien devuelve más claves,
  fortificados y estratégicos gana la diferencia en PV de Barcelona; paz entre España y Francia.
- Papal Bull (TM-130), sólo para el aliado del Papado: Excomunión (una carta al azar de un jugador
  cristiano aliado del musulmán o en guerra con el Papado, descartada) o Cruzada (guerra gratuita a
  una potencia musulmana y/o una carta al azar del musulmán si está aliado con un cristiano); 4 CP.
- Resistance of the Beltranejos (TM-107; 20.4): Tui y Sanabria vuelven a los Beltranejos con
  desplazamiento; `gv["tui_key"]`: Tui vale 1 PV a Portugal mientras la tengan (`tm_vp.compute` y
  `computeVP`); en cuanto la controla otro, el marcador se va para siempre (`tm_vp.refresh`).
- Morisco Uprising (TM-125): la caravana se roba hasta dar con una que dé CP
  (`tm_draw_cp_resource(deck_type="caravan")`).
- ~~Pendiente: el canje de unidades de Holy War (TM-079) dentro de sus batallas.~~ Hecho: `games/tm/holy_war.py` (commit 2568820); la línea se quedó sin actualizar (corregido el 22 de diciembre).

## 28. Grupo 1 de cartas parciales (2 de diciembre)

- Poisoned Wine (TM-086): el regreso del líder lo hace ya el Track de Turnos (8.1): completa.
- Marriage Policy (TM-114): España elige hasta dos hijas casaderas; +3 de dote a cada una (máximo 5)
  en la tabla de bodas; la tirada, en la fase de Bodas. 2 CP.
- Ottomans Seize Otranto (TM-023): los 2 PV ya no son un marcador fijo: `gv["otranto_seized"]` y
  `tm_vp.compute` / `computeVP` los dan mientras el musulmán tenga Otranto.
- The Plague (TM-117): entrar en sus espacios ya avisaba por tierra (13.1); ahora también por mar;
  el menú no construye en ellos (12.2).
- Island People's Pride (TM-019) y Bencomo (TM-111): permiso `guanche_ok` y acción del menú «Build a
  Guanche unit» (1 CP, en un espacio guanche independiente sin unidades de otros); Pride: 5 CP sólo
  para guanches (construir, mover, asaltar) y la carta fuera si no queda espacio canario
  independiente; Bencomo: 5 de sus 7 CP para guanches y la carta fuera si Bencomo ya estaba.
- Segundas opciones: Portuguese Explorations (un recurso elegido de un asentamiento y otro al azar de
  los asentamientos en dos zonas, a la mano, y ambos rellenados) y Barbary Pirates (la caravana de
  Tlemcen a la mano y rellenada). Puerto de eventos: `colony_refill`.
- Prueba que fija las marcas de las cartas automatizadas: ya ha cazado dos registros tardíos que
  las devolvían a «parcial».

## 29. Movimiento Naval de una sola acción y primera fase de «exige» (7 de diciembre)

**Movimiento Naval (16.1).** Una acción de 1 CP mueve todas las unidades navales y Naos de una
potencia mayor. El primer movimiento naval (o el botón de la Player Card) abre la acción; los
siguientes de la misma armada se suman sin coste hasta que el jugador hace otra acción, mueve otra
vez un barco que ya se movió (sale de un lugar al que esta acción llevó barcos) o mueve la otra
potencia del musulmán o de Francia (Francia y Cataluña, una sola en el Turno 1). Los viajes de Naos
y la tirada de Cartografía forman parte de ella (antes las Naos no costaban nada). Un Movimiento
Naval gratuito de una carta cubre toda la armada. `impulses.spend(..., fleet, start, arrive)`.

**«Exige», fase 1** (G3; `tm_rules.enforce`, encendido por omisión, solo el moderador lo cambia).
Para un jugador, nunca para el moderador, el servidor rechaza:
- los avisos inequívocos del movimiento (`movecheck.Hard`): destino no adyacente (tierra y mar), sin
  camino de transporte naval, transporte de más de cinco o a un puerto con barcos enemigos, la
  formación (5.1), líderes solos hacia el enemigo, la Peste, el sitiador en su impulso, la
  formación que perdió en el impulso, barcos a un espacio que no es puerto, líder naval sin barco;
- actuar fuera de su impulso, salvo justo después de jugar una carta de respuesta (11.0);
- gastar más CP de los que tiene el impulso (11.1): movimientos, asalto, piratería, guerra
  extranjera, Naos, Cartografía y el gasto anotado a mano.

Siguen en «avisa» lo que depende de pactos o permisos que el servidor no ve: los estrechos, el
control del destino y quién está en él, Gibraltar, los moriscos, el Papado con Borgia, Canarias tras
Alcaçovas, el puerto de otro jugador y el líder naval que se queda solo. Riesgo conocido: un evento
no automatizado que mueve unidades sin dar CP será rechazado; lo hace el moderador o apaga la casilla.

## 30. Auditoría empírica de TM: partidas enteras por las vías del jugador (10 de diciembre)

`backend/tests/tm_audit.py` juega partidas de TM completas con cuatro jugadores sintéticos que solo
usan lo que la interfaz del jugador usa (cartas, menú de acciones, movimientos, respuestas a combates
y eventos, pasos de invierno). El moderador solo interviene cuando ningún jugador puede seguir, y cada
intervención queda anotada. El catálogo de cartas sale de la hoja «Tanto Monta» del dueño
(`tests/data_tm_catalog.json`: nombre, tipo, CP, turno de entrada y retirada; sin texto).

    cd backend && python -m tests.tm_audit --seed 1 --games 3 --turns 2 --impulses 40 --out informe.md

Cada partida corre en su propio subproceso con una base SQLite temporal. El informe agrupa:
- **CRASH**: un 5xx del servidor o una excepción del motor.
- **MENU**: una opción que el menú ofrece y que la acción luego rechaza (se prueban todas las que caben
  en los CP que quedan, sobre una copia del estado), o una marcada sin fichas que sí construye.
- **STUCK**: un paso que ningún jugador puede dar (evento, combate, invierno).
- **MODERATOR**: lo que tuvo que hacer el moderador.
- **REFUSED**: los rechazos a los jugadores, por ruta y motivo; en su mayoría jugadas al azar ilegales.

Hallazgos (8 partidas, hasta el turno 6) y lo hecho:
- 379 opciones de construcción ofrecidas sin ficha en la reserva (el caso de la escuadra de Marsella).
  El menú marca ahora cada una con `full` y el motivo; la interfaz las muestra en gris («no counter
  left, 17.1»), y la acción entera lo dice si no queda ninguna.
- El rechazo de una unidad de tierra nombra las fichas que quedan cuando no sirven para la pila nueva
  (un 4 libre no hace una pila de 1). CASTLE rehace solo la pila donde se construye; no hace cambio con
  pilas de otros espacios. Pendiente de confirmar con 5.3 del reglamento impreso.
- Un mensaje de movimiento naval llamaba puerto a un espacio de tierra; corregido.
- **Las pérdidas siempre se aplican** (`engagement.remove_units`). Antes solo se rehacía la pila que
  perdía: una ficha de 4 que debía quedar en 3 sin 1 ni 2 libres se rechazaba, y el rechazo caía en
  quien respondía entonces (una ventana de cartas, el titular de otro jugador); en una partida auditada
  se paró el turno 4 entero. Ahora: la pila sola; si no, se hace cambio con todas las pilas de la clase
  (`spring._remake_anywhere`, cada una con su total); y si ni así cabe en la mezcla, la pérdida se hace
  con fichas de más y la vista de la reserva dice cuántas sobran, para ordenarlas a mano.
- **Una división que las fichas no permiten se rechaza al principio**: al abrir la secuencia de un
  movimiento hacia el enemigo (antes fallaba al entrar y bloqueaba al que rechazaba la intercepción)
  y en el paso de unidades de los movimientos por evento (Crown of Aragon), igual que la selección
  vacía.
- Falsos positivos del guion, corregidos en el guion: las ventanas de cartas ocultan a quién esperan
  (`hidden_wait`, se pregunta en privado a `/tm/engagement/mine`), los pasos de invierno que espera
  CASTLE y las elecciones pendientes (`/tm/resources/assign`).

- Una prueba de CoS fallaba una de cada seis veces: la carta devuelta al mazo se puede volver a robar
  al completar la mano (el motor es correcto; la prueba no lo admitía).

Tras los arreglos de pérdidas y divisiones, dos partidas de cinco turnos (semillas 11 y 12) terminaron
sin caídas y sin opciones falsas en el menú; la única intervención del moderador que quedó (la división
de Crown of Aragon) se arregló después, y la semilla 12 repetida llegó al turno 6 sin caídas, sin
opciones falsas, sin pasos atorados y sin el moderador.

## 31. Deshacer la última acción del menú de TM (11 de diciembre)

Regla del dueño: se deshace solo lo que no regala información. Nunca un movimiento (que nadie jugara
una respuesta ya es información), nunca algo con tirada o sorteo (la Nao sacada al azar de la reserva).
Las acciones del menú no tienen ninguna de las dos cosas, salvo la Nao, y no piden nada a nadie.

`games/tm/undo.py`: al hacer una acción del menú, el estado guarda en `tm_undo` las operaciones que
lo devuelven al de antes (`effect.diff_variables`, unos cientos de bytes) y la huella del estado de
después. `POST /tm/actions/undo` las aplica solo si lo pide el mismo jugador, en el mismo turno, y la
huella coincide: cualquier otra cosa ocurrida en la partida la invalida y el botón desaparece. No se
guarda nada si hubo sorteo o si la acción cerró el impulso de un titular. El diario conserva la acción
y su anulación (`tm_action_undone`). El menú trae `undo` y la interfaz muestra «↶ Undo: …».

Sin tope de veces (decisión del responsable, 22 de diciembre): un jugador puede deshacer tantas veces como
quiera mientras se cumpla lo de arriba; la huella ya impide deshacer cuando pasó otra cosa, y el diario deja
ver cada anulación. Se revisará si alguien abusa.

Además (regla del dueño, 11 de diciembre): al construir también se hace cambio con las pilas de la
misma clase en otros espacios (5.3), como en las pérdidas.

Ampliación (mismo día, regla del dueño): el cambio de 5.3 vale en todo rehacer de pilas, también al
dividir una pila para moverla. `spring._remake` prueba primero el rehacer local y, si no cabe, rehace
todas las pilas de la clase conservando el total de cada una (`_remake_plan_anywhere`); la página
hace lo mismo (`remakeAnywhere` en tm-map.js, 593 de 593 casos iguales). El caso 160 de
`tests/data_tm_moves_page.json` cambió por eso: la división que antes se rechazaba ahora se hace.
El contador del North Sea (mejoras de Francia) está en el tablero de Francia de la pestaña «Power
Boards & VP» («North Sea Trade box», con un marcador dibujado por mejora y − / ＋ para el moderador),
no en la barra de la Action Phase; la casilla sí/no «North Sea trade» que había ahí, que nada leía, se
quitó. Solo el moderador lo corrige a mano (corrección del dueño, mismo día): Francia compra las
mejoras con 2 CP en su impulso, en el menú de acciones, y nada más. El servidor rechaza a Francia en
`POST /tm/ns-improvements`, ignora el número que mande en la tirada de comercio de invierno, y la página
le muestra el número sin campo para cambiarlo.

## 32. Ventanas de cartas: condiciones finas, never por defecto y aviso (11 de diciembre)

Decisión del dueño. Cada grupo de ventanas (`games/tm/windows.py`) empieza en `never`. Además del
modo, un grupo puede llevar condiciones (`when`): una lista de reglas, basta con que se cumpla una; las
partes de una regla se cumplen todas a la vez: quién mueve (`movers`), a qué espacios o Sea Zones
entra (`to`), si entra en un espacio mío o de mi aliado (`mine`: controlado por nosotros o con
unidades nuestras dentro) y si la formación tiene más de N unidades (`min_units`). Con `held` la
ventana pregunta si tengo una carta que encaja y se cumple una regla; con `ask`, si se cumple una
regla; `never` no pregunta nunca. Se guarda como `{"mode", "when"}`, o el modo pelado si no hay
condiciones (lo guardado antes sigue valiendo). La piratería no tiene formación: `min_units` no se
cumple ahí.

`GET /tm/window-config` devuelve también `alerts`: las cartas de respuesta que el jugador tiene en
la mano cuyo grupo está en `never`. La página pinta una línea de aviso sobre el mapa mientras dure,
y un aviso emergente una sola vez por carta y grupo (recordado en el navegador), con «Change it…»
que abre el panel en ese grupo.

Ojo al desplegar: en las partidas en curso, quien nunca tocó su panel pasa de «held» a «never». El
aviso existe precisamente para eso.
- Corrección del 12 de diciembre: las cartas de combate (Arquebusiers, Favorable Terrain, Fierce Defense,
  Heavy Cavalry, Surprise Attack) no son de respuesta: tienen su propio paso en cada batalla y ahí se
  pregunta siempre a los dos bandos, tengan o no carta (`windows.ALWAYS`). Ya no son un ajuste de
  «Response cards management» ni generan la alerta de «never»; un ajuste viejo de «combat» no cuenta.
  Excepción (misma fecha): no hay pausa para quien no tiene cartas o sólo su Home Card
  (`DbPort.has_cards`); quien tenga cualquier otra carta, sea o no de combate, es preguntado.

## 33. Limpieza de la interfaz del jugador de TM (11 de diciembre)

Petición del dueño: lo que el servidor ya hace no debe ser un botón del jugador. El moderador lo
conserva todo.

- Menú de acciones: la piratería, el asalto y la guerra extranjera se hacen desde el menú («Do…»), que
  abre su diálogo (`DIALOG_ACTIONS` en tm-map.js; `actions.DIALOG`). El asalto ofrece los asedios del
  jugador; la guerra, las cartas de guerra con sus unidades e independientes (y la Ottoman-Venetian War,
  con la opción del Gran Capitán). Los botones «☠ Piracy…», «Assault (1 CP)» y «Fight (1 CP)» quedan
  solo para el moderador; las filas de asedio y de guerra siguen informando a todos.
- Asaltos, todos desde el menú (12 de diciembre): la fila «Assault fortified space» ofrece, por cada asedio
  propio, el asalto por 1 CP y, si se tiene en la mano, el inmediato con Master of Siege Artillery o con
  Sabotaged Port Entrance (cartas de respuesta, sin CP; se puede aunque queden 0 CP). Treachery! es un
  evento: se juega desde la mano como evento de la iniciativa y entonces la misma fila ofrece sus asedios
  («· Treachery!»), que contesta el formulario del evento. Fuera de la iniciativa propia (o en un asedio
  ajeno), quien tenga una carta de respuesta de asalto ve «Response card: immediate assault» en la fila
  del asedio; Treachery! ya no aparece ahí para el jugador. El moderador conserva todo.
- Undo (12 de diciembre): guardar los ajustes privados de las cartas de respuesta (`tm_window_cfg`,
  `tm_resp_cfg`) ya no invalida el undo de la última acción (no cambian nada de la partida). El
  moderador ve en la barra del impulso «↶ Undo for <jugador>» y deshace por él la última acción del menú,
  con las mismas condiciones.
- «Response cards management ⚙» va en su propia fila («Your response cards…»), no entre los
  interruptores del moderador.
- Los interruptores del moderador, plegados en «⚙ Moderator switches», sin «beta».
- Fuera para el jugador en TM: Draw y End Turn de la cabecera de la mano (el reparto es del servidor y el
  turno se cierra en el panel de invierno), Give de una carta, Discard/Give random card, Discard/Give
  random resource, Draw a CP resource, Draw naval to loot, «→ My hand / → Deck» de las pilas, el editor
  de VP y de cartas a repartir (el servidor los ignoraba), el selector del aliado del Papado, el selector
  de dueño de asentamientos (el servidor ya lo rechazaba), «Resolve» de las potencias menores y «Change
  Player» (el servidor solo deja al creador, a un admin o al moderador).
- Servidor: `papacy_ally` ya no lo cambia un jugador de TM (403); el moderador sí.
- Se quedan: Pass, Play as Ops/Event, Show, Discard (el límite de mano al pasar), Show hand to…,
  mensajes, dado, diario, pilas (ver), «Ready for the Headlines», «Note it» (lo que el menú no hace).
- El lanzador de dados libre del diario (12 de diciembre): oculto para los jugadores de TM, porque el
  servidor tira todos los dados de las reglas (verificables). Lo conserva el moderador como salida a mano
  (lo que queda a mano en los eventos parciales, una errata, un caso no previsto). Sólo la página: la ruta
  `/dice` sigue abierta.
- El formulario libre «⚔ Combat» del panel de un espacio: retirado (13 de diciembre, decisión del dueño).
  La ruta `/tm/combat` sólo la acepta el moderador. Las batallas, los asedios y los asaltos son del servidor.
- Ragusa (13 de diciembre): su casa es un espacio independiente (21.8) para el asedio, el movimiento y el
  control (`E.INDEPENDENT_CONTROL`); «Begin siege» la rechazaba, y por eso los jugadores no tenían camino
  y usaban el formulario libre. La fila «Assault fortified space» del menú ofrece también las plazas con
  tropas propias y sin asedio registrado («begins the siege»): lo inicia y abre el asalto.
- Asedios: dos potencias sin jugador (una menor y los independientes) no son del mismo bando por eso
  solo (`sieges._same_side`).
- Asedios (13 de diciembre): las unidades de una menor aliada que estén en el espacio sitiado sitian con su
  aliado (`sieges.besieging_allies`, en cada recuento), aunque llegaran después; y nunca se cuentan dentro
  como defensores: la amistad de una menor con su aliado se mira en los dos sentidos.
- ~~Pendiente de decidir: las acciones a mano del panel de asentamientos (→ Hand, Discard, loot, Refill).~~ Resuelto el 17 de diciembre: son correcciones del moderador (fila «Correct» del panel del lugar, solo con edición libre); los jugadores recogen por las reglas (la acción de recoger, el invierno). La línea se quedó sin actualizar (22 de diciembre).


## 34. IE: Militarism antes de pasar (13 de diciembre)

Informe de staging: al avanzar el turno el servidor corrió el End Phase (los fuertes degradados, 20.2) con
las elecciones de Militarism (20.1) que hubiera, y nadie había elegido. Ahora nadie pasa sin haber elegido
su Militarism del turno (un paso de ejército o un fuerte que no degrade), y el botón «Run End Phase steps»
no corre hasta que todas las potencias hayan elegido. El panel lo avisa. El caso guionizado de IE se
regeneró (`--seed 1 --turns 3`: el guion elige «army» antes de pasar; 204 acciones aceptadas).

**Corregido el mismo día (Georgios):** elegir antes de pasar tampoco sirve, porque un ataque posterior
puede invalidar la elección. Ahora se pasa libremente; la Militarism se elige solo cuando todas las
potencias han pasado, y el turno no avanza hasta que todas hayan elegido (`advance_turn_manually`). El
botón «Run End Phase steps» y la Alliance Resolution del End Phase (20.9) también esperan a que todas
hayan pasado: hasta entonces el MPIT puede cambiar (por ejemplo, la inversión gratuita de Francia con
su Segunda República, que CASTLE no modela: se hace a mano en el Influence Track). Las resoluciones de
los eventos (Shifting Alliances, Alliance System) siguen en cualquier momento. El caso guionizado se
regeneró otra vez: el guion elige «army» después de que todos pasan, antes de avanzar (204 aceptadas).


## 35. TM: bajas por jugador y contadores apartados del force pool (13 de diciembre)

Informes de Georgios en staging:

- **Bajas (9.2).** Al asaltar Ragusa con norteafricanos y venecianos aliados, CASTLE eligió solo la baja
  veneciana: repartía las pérdidas a partes iguales entre las potencias, y una menor aliada contaba como
  potencia aparte. Ahora las potencias de un mismo jugador (sus menores aliadas incluidas) son una sola
  reserva para las bajas, y ese jugador elige entre todas sus unidades (`battle.player_groups`). El
  reparto a partes iguales de 9.2 queda solo entre jugadores distintos. Es mi lectura de 9.2: no tengo
  aquí el texto exacto de esa regla para citarlo.
- **Force pool (Scenario Book, 1470, jugador musulmán).** El libro de escenarios aparta del force pool
  unidades que entran más tarde. Están en la caja fuera del mapa «Not yet available (set aside)»
  (`games/tm/set_aside.py`); el pool las cuenta en uso, y vuelven a él:
  al empezar el Turno 4 (una regular norteafricana de 2, tres de 1 y una escuadra: las tres de 1 son las
  de Tlemcén, Orán y Bugía); con Muley Hacén Seizes Zahara (la nazarí de 4); con la Regencia de Argel (tres
  corsarios, que son los que el evento coloca). Los otomanos de esa lista no se modelan: nadie los
  construye y los eventos los colocan directamente. Los españoles (Órdenes Militares, espadas cruzadas)
  ya eran contadores especiales del catálogo.
- La caja no entra nunca en el «dar cambio» de 5.3 (`spring._remake_plan_anywhere`, y `remakeAnywhere`
  en el navegador): son esos contadores, no una fuerza.
- Zahara colocaba cuatro contadores nazaríes de 1 aunque el pool solo tenía tres libres: ahora rehace la
  pila con los contadores disponibles (el de 4).
- Solo para partidas nuevas: el tablero inicial incluye la caja. En una partida en curso, el moderador
  puede mover a la caja los contadores que correspondan (sin etiqueta: se liberan por tipo).
- Límite: los totales del catálogo salen del módulo Vassal no oficial (borrador por validar con las
  planchas impresas). Con 7 galeras norteafricanas, antes del Turno 4 el musulmán no puede construir
  ninguna escuadra ni corsario norteafricano.
- La tabla «📦 Force pool» muestra las imágenes de cada contador (sus dos caras) junto a su valor, y
  bajo «Left to build» cuántos vuelven más tarde y cuándo (primer paso de la petición visual de Georgios;
  los tableros de potencia en imagen quedan pendientes de decisión).


## 36. TM: las herramientas a mano, solo del moderador en el servidor (13 de diciembre)

Decisión del dueño. La página ya no ofrecía a los jugadores de TM las herramientas a mano, pero el servidor
las seguía aceptando. Ahora, en TM, solo el asiento del moderador (no un administrador del sitio sin él)
puede (`acting.tm_manual_only_moderator`, 403 para los demás):
- robar del mazo (`/draw`), regalar cartas (`/cards/give`), descartar al azar (`/cards/random-discard`),
  sacar una carta del descarte (`/retrieve`) o devolverla al mazo (`/return-to-deck`);
- robar un recurso por CP o al botín (`/tm/draw-cp-resource`, `/tm/draw-naval-to-loot`);
- todas las acciones del panel de asentamientos (`/tm/colonies/...`: dueño, rellenar, a la mano, descartar,
  al botín, al azar de una Zona Oceánica);
- mover el botín de las Naos (a la mano, a otro, descartar); la página oculta esos botones al jugador.

Lo hace el servidor por las reglas (eventos, 8.4, 18.8, fundar asentamientos). Siguen abiertos: descartar
una carta de la propia mano (límite de administración al pasar) y mostrar la mano. Los demás juegos, sin
cambio. Pruebas: `tests/test_tm_manual_locks.py`.


## 37. TM: lo que encontró la auditoría de partidas completas (13 de diciembre)

Tres partidas simuladas hasta el turno 7 (semillas 21 a 23, unas 1 100 acciones aceptadas cada una)
con los jugadores contestando como lo haría una persona. Errores reales corregidos:
- **Mover con una clase sobregirada.** Si una pérdida se tomó más allá de la reserva (5.3, `beyond_pool`),
  ya no se podía «dar cambio» y ni siquiera mover la misma ficha: una batalla de Portugal no podía cerrarse.
  Ahora, si no hay cambio posible, se mueven las fichas mismas que suman lo pedido (`moves._subset`,
  `subsetOf` en la página); las cantidades que pueden moverse las incluyen.
- **Crown of Aragon (TM-007) y Rise of France (TM-010).** El límite de la formación (5.0) se comprobaba al
  elegir el destino, cuando ya no se podían cambiar las unidades; ahora se rechaza en el paso de las unidades.
- **Isabella Dies (TM-038).** El formulario pedía 3 cartas al repartir; si España daba antes dos a sus
  Headlines, ya no tenía 3 y la respuesta era imposible. Ahora muestra las que tenga, hasta 3.

Artefactos de la propia auditoría, no del juego: French Court Intrigue (el número de casas depende del modo
elegido) y The Plague (las dos casillas dependen de la primera) se validan al responder, como en la mesa.


## 38. TM: fin de impulso, pase por impulso, a quién se espera; mapa sin unidades (14 de diciembre)

Peticiones de la mesa (Gerry, Georgios) y decisión del dueño:
- **A quién se espera.** Una barra fija arriba de la partida (`GET /tm/waiting`, `deck_engine.tm_waiting`) dice
  la fase y a quién esperamos: el evento por contestar, la batalla, la Diplomacia, los Headlines, el Spring,
  el impulso en curso (con los CP que le quedan) o el siguiente, el Invierno. En verde si es uno mismo.
- **Terminar el impulso.** Botón «✔ End my impulse» en la barra del impulso (`POST /tm/impulse/done`,
  `impulses.close`). El diario, y con él la notificación push, dice «X ends its impulse · Y is up next».
  Antes, si el jugador tiene recursos en la mano, CASTLE pregunta si quiere extender el impulso con uno
  (11.0), y avisa de los CP sin gastar, que se pierden (11.1). No se puede terminar con un evento o una
  batalla pendientes. Las cartas de Respuesta no extienden un impulso (11.0: solo los recursos, y en
  España y Francia las extensiones de su sección); se juegan fuera de turno.
- **Pasar.** 11.0: «A power holding one or more cards that passes during an impulse does not have to
  continue to pass». El botón Pass de TM pregunta: solo este impulso (`/end-turn?once=true`: el jugador no
  queda marcado y vuelve a tener impulso) o el resto de la fase (el pase de siempre, que CASTLE salta). Sin
  cartas en la mano el pase es siempre para el resto de la fase. La Fase de Acción termina cuando todos han
  pasado en impulsos seguidos, contando a los que pasaron para el resto (`impulses.everyone_passed`,
  `deck_engine._tm_phase_over_if_all_passed`, diario `tm_action_phase_over`); entonces empieza el Invierno.
  Las condiciones para pasar (cartas Home, Mandatory, la Bula, límite de administración) valen para ambos.
- **Mapa sin unidades.** Casilla «Show units» en la cabecera del mapa de TM (unidades, líderes y Naos) y
  de IE (ejércitos, flotas, fuerzas expedicionarias): solo en esa pantalla (localStorage), nada cambia en
  la partida. Las marcas de control y los tableros quedan.

Pruebas: `tests/test_tm_impulse_flow.py`.
- **Asalto y piratería, solo desde el menú de CP** (decisión del dueño, 14 de diciembre). Se quitaron los
  botones sueltos del moderador («Assault (1 CP)» en la lista de asedios, «☠ Piracy…» en la barra de
  batallas): ambos se juegan solo desde el menú de acciones, con los CP de un impulso.
- **Fichas que solo traen los eventos.** La tabla del force pool ya no las da por construibles: las
  Órdenes Militares (Cardinal Cisneros Regent), las fichas de espadas cruzadas y las otomanas dicen
  «not in play, only with …» el evento que las coloca. Nadie las construye; los eventos ya las ponían.
  Pendiente de verificar contra la hoja impresa: el Scenario Book aparta 11 regulares otomanos (4 + 4 + 3)
  y el catálogo, sacado del módulo de Vassal, tiene 9.

## 39. TM: el orden de impulsos exigido, el pase decidido de antemano, el permiso de paso (14 de diciembre)

Decisiones del dueño tras la partida de staging (Portugal pasó fuera de turno y el diario lo avisó):
- **Cartas solo en tu impulso, y solo en la Fase de Acción** (11.0). `impulses.may_play` y
  `deck_engine.tm_play_problem`, llamados desde `play_card` cuando la partida exige las reglas: fuera de la
  Fase de Acción no se juega carta (el Headline va por su panel); en ella, solo el jugador cuyo impulso es,
  una carta por impulso (salvo la nueva de Italian Renaissance); un recurso solo extiende el impulso propio
  y abierto. Las cartas de Respuesta y de Combate conservan su momento. El moderador, exento. Un impulso
  terminado ya no gasta CP (`may_spend`).
- **El pase decidido de antemano.** Quien pasa cuando no es su impulso no recibe un error: CASTLE guarda la
  decisión (`game_variables.tm_pass_plan`, privada como las ventanas de respuesta: ni la API pública ni el
  deshacer la ven), sin línea en el diario, y pasa por él en cuanto le toca (`tm_run_pass_plans`, tras
  cada fin de impulso y cada pase; el diario dice entonces «passes … (decided ahead)»). Se valida al
  decidirla (Home, Mandatory, límite de administración). Pasar con el impulso propio abierto lo termina y
  deja el pase decidido. La barra superior se lo muestra solo a él, con «Cancel» (`DELETE /tm/pass-plan`);
  Resume también la anula. El autopase («para el resto de la fase») ya existía y se cancela con ↩ Resume.
- **Asalto inmediato con carta.** El botón de la lista de asedios ya no sale en el asiento del moderador:
  actuando por un jugador ve las cartas de esa mano y las juega como él.
- **Reglas de movimiento que dejan de ser aviso** (`movecheck.Hard`): el Estrecho por tierra (2.4), Canarias
  tras Alcaçovas, los Moriscos (una activación por turno, solo en casillas nazaríes; Portugal y Francia solo
  los atacan en casillas castellanas o nazaríes), Borgia, Gibraltar en tregua (nazaríes desde Sohail,
  Castilla desde Jerez, ni aragoneses ni norteafricanos), los puertos de otro jugador sin naves enemigas, el
  líder naval que quedaría solo. **Desde el 15 de diciembre también los estados diplomáticos de 13.1**
  (entrar donde manda o hay tropas de alguien con quien no se está en guerra ni aliado, o en una plaza donde
  un aliado sitia a otro aliado, o un enemigo a otro), por decisión del responsable una vez comprobados los
  casos especiales: Gibraltar en tregua, «una sola España», las guerras bloqueadas de los Beltranejos y
  Cataluña, y The Rise of France (TM-010), cuyas casillas papales cuentan como aliadas también para las
  tropas papales que hay dentro (antes solo para el control). Pruebas en `tests/test_rules_tm_movecheck.py`.
- **Permiso de paso** (`games/tm/passage.py`, `POST /tm/passage`). El Estrecho de Gibraltar (Tánger, Ceuta,
  Gibraltar), el de Mesina y el Guadalquivir (Jerez, 16.8: solo un aliado que lo controle, y diciendo que
  sí). Un jugador pide; los que pueden conceder (quien controla esas casillas, en el Guadalquivir solo un
  aliado) contestan sí o no en el panel bajo el mapa; un sí abre el paso hasta el fin del turno (2.4). Con
  esto los dos avisos navales pasan a exigirse: el servidor ya sabe si hubo permiso.
- **Formularios de dos pasos** (solo opciones válidas): French Court Intrigue y Consolidation of Power
  (primero el modo, luego exactamente las casas que pide); The Plague (primero el espacio, luego solo sus
  vecinos por carretera). Una respuesta con todo a la vez sigue valiendo.
- **Las fichas apartadas en partidas ya empezadas.** Al arrancar el servidor (`main._castle_tm_set_aside`,
  `setup_repair.backfill_tm_set_aside`) las partidas de TM activas que nunca tuvieron la caja de fichas
  apartadas la reciben, una vez, como orden de sistema reproducible: solo lo que aún no ha llegado (el
  Turno 4, Zahara, Argel) y solo si el force pool tiene la ficha libre (si no, se anota y no se fuerza).
  También lo hace `POST /admin/repair-setup`.

Los casos de reproducción de TM se regeneraron: el guion juega ahora en el orden de impulsos y termina cada
impulso (`tests/make_cases.py`).

Pruebas: `tests/test_tm_impulse_flow.py`, `tests/test_tm_set_aside_backfill.py`, `tests/test_rules_tm_events.py`,
`tests/test_rules_tm_movecheck.py`.
- **Naos antes del Turno 3** (aviso de Franck): 16.1, «On Turns 1 and 2, only Portugal can possess Naos». La
  acción Construct a Nao ya lo exigía; los eventos no: Seed of an Empire y Unexpected Reinforcements ofrecían
  una Nao a Castilla en el Turno 1. Ahora no la ofrecen, y la rechazan, antes del Turno 3 salvo a Portugal.

## 40. TM: todas las cartas de respuesta en «Response cards management» (14 de diciembre)

Revisión del dueño de la lista de cartas de respuesta:
- **El diálogo muestra solo lo que ya está en juego**: Holy Inquisition desde el Turno 2, Witchcraft y
  Mercenary Militias desde el Turno 3 (`windows.ENTERS`, por si el catálogo cargado no trae el turno de
  entrada; las etiquetas de los grupos cambian con el turno, `windows.labels`). Lo que llega más tarde se
  nombra en una línea aparte.
- **Una sección nueva, «Played from your hand, at their moment»** (`windows.FROM_HAND`): Boarding and
  Capture, la segunda opción de Master of Siege Artillery y Sabotaged Port Entrance (botón de asalto
  inmediato de la lista de asedios, en cualquier momento), Mercenary Militias (en la ventana de batalla o
  desde la mano en cualquier otro momento), Witchcraft (su propio ajuste), y solo para su dueño la tercera
  opción de The Alhambra of Granada (musulmán) y la segunda de The Power of the Crown (francés).
- **The Alhambra of Granada** entra en el grupo de la ventana tras la tirada del asalto (solo el musulmán,
  contra un defensor nazarí; ya estaba programada, faltaba en el grupo). No avisa de «never»: es una carta
  Home, se tiene desde el principio.
- **Strategic Foresight y Holy Inquisition**: grupo nuevo, `impulse_start`. Cuando termina un impulso,
  CASTLE abre «un momento» antes del siguiente (`deck_engine.tm_open_gate`, `tm_impulse_gate`, privado)
  solo si alguien quiere que le pregunten (never / solo si tengo una que sirva / siempre). Holy Inquisition
  sirve solo contra un jugador cristiano y desde el Turno 2. Mientras tanto el siguiente jugador no puede
  jugar carta (su pase se guarda como decidido); la barra superior dice que hay un momento para cartas de
  respuesta, sin decir para quién. Quien es preguntado ve un aviso con «Let it begin»; el moderador puede
  cerrarlo para todos. Jugar una de las dos cartas lo cierra (tras la Inquisición, el siguiente impulso
  tiene su propio momento).
- **Torrential Rains** ante un transporte naval sin enemigo que responda: si alguien quiere que le
  pregunten (grupo rains), el transporte abre la secuencia en su ventana de lluvias, antes de toda tirada.
  Asalto, piratería, movimiento naval y movimiento hacia el enemigo ya la tenían.

Pruebas: `tests/test_tm_impulse_flow.py`, `tests/test_tm_naval_transport_landing.py`.

## 41. TM: España extiende su impulso sin recurso (14 de diciembre)

Pregunta de la mesa: «¿cómo extiendo el impulso para mover un líder a Canarias?». No estaba. El 11.0 enumera
las extensiones: un recurso (cualquiera que no haya pasado y haya jugado carta); España además puede
«mover un líder a Canarias» (16.3) o tirar en la tabla de la Mesta «en el caso de la guerra de Bretaña»
(20.5, 20.9); Francia puede firmar los tratados de Barcelona y de Senlis (ya estaban: su propio panel).
- `games/tm/extensions.py` (puro) y `deck_engine.tm_spain_extend`; rutas `GET/POST /tm/spain-extend`.
- **Líder a Canarias (16.3)**: un solo líder castellano, sin coste, desde un espacio natal castellano que
  España controla hasta un puerto canario (Lanzarote, Fuerteventura, El Hierro: los que tocan la zona de mar
  de Canarias) que controla Castilla. Se mueve solo, sin tropas.
- **Tirada extra en la Mesta (20.9)**: con al menos dos milicias castellanas en la carta de la guerra de
  Bretaña, una vez por turno (`tm_mesta_extra_turn`), con los modificadores de ese momento (las líneas de
  comunicación a los puertos cantábricos, como la tirada del Invierno y Trade Rivalry with England).
- Las dos sustituyen al recurso («instead of extending that impulse with a resource»): solo en el impulso
  propio de España, tras su carta, no en el Headline («never extended»), no si ya se extendió con un recurso,
  no bajo Witchcraft. Las dos terminan el impulso (los CP sin gastar se pierden) y quedan en el diario.
- En la página: el botón «🏝 Extend without a resource…» en la barra del impulso de España, y la opción en el
  diálogo de «End my impulse» cuando tiene recursos en la mano.
- Supuesto: el texto dice «controlled from any Castilian home space»; lo leemos como «desde cualquier espacio
  natal castellano» (controlado por España). Si el diseñador quiso otra cosa, se ajusta.

Pruebas: `tests/test_tm_spain_extension.py`.

## 42. TM: preguntar al terminar el impulso, dados solo del moderador, lluvias en todo movimiento y las cartas «en cualquier momento» con su pausa (14 de diciembre)

- **Terminar el impulso**: el diálogo de «End my impulse» aparece también sin recursos en la mano cuando España
  puede extender de otra manera (líder a Canarias, tirada extra de la Mesta) o Francia puede firmar Senlis o
  Barcelona; cada opción abre su panel.
- **El lanzador libre de dados**: en TM solo el moderador (por si hubiera algo raro); el servidor rechaza
  (`POST /dice`, 403) a los demás, no solo la página. El guion de los casos de repetición ya no tira con jugadores
  en TM; los dos casos TM, regenerados.
- **Torrential Rains en todo movimiento (13.1 paso 4, 16.1)**: un movimiento terrestre, haya enemigo o no, y un
  movimiento naval sin enemigo abren la secuencia solo en su ventana de lluvias si alguien quiere que le
  pregunten; si nadie, el movimiento ocurre sin pausa. Cada jugador la acota con sus condiciones: quién mueve, a qué
  espacios («a Granada»), «a un espacio mío o de mi aliado», tamaño de la formación (`naval.may_sequence`).
- **Las cartas que se juegan «en cualquier momento»** dejan de ser una lista sin ajuste. El momento antes de cada
  impulso (`tm_open_gate`) pasa a tener cuatro grupos, cada uno con nunca / solo si tengo una que sirva / siempre
  y la condición «de quién es el impulso que empieza»:
  Strategic Foresight y Holy Inquisition; **Mercenary Militias** (desde el Turno 3; en batalla, su grupo de
  siempre); **asalto inmediato** (Master of Siege Artillery, segunda opción, y Sabotaged Port Entrance);
  **Boarding and Capture**. «Solo si tengo una que sirva» pregunta solo si la carta se puede jugar entonces
  (`deck_engine.tm_gate_playable`): un asedio que lo permita (`assault.immediate_problem`), un barco del rival
  en una zona con uno tuyo (`events.boarding_targets`), el turno de entrada, la Inquisición contra un cristiano.
- **The Power of the Crown** (segunda opción, solo Francia): grupo propio; por defecto «solo si la tengo», como
  antes; Francia puede ponerlo en nunca.
- **Witchcraft** conserva su propio ajuste (contra qué cartas y de quién); el diálogo lo enlaza.
- **The Alhambra** (tercera opción) ya estaba en la ventana tras la tirada del asalto.
- Supuesto: «en cualquier momento» se ofrece entre impulsos; una pausa a mitad de impulso ajeno, tras cada
  acción, pararía la mesa a cada paso. Si una carta concreta lo necesita, se añade su propio disparador.

Pruebas: `tests/test_tm_impulse_flow.py`, `tests/test_tm_naval_transport_landing.py`, `tests/test_tm_dice_roller.py`.

## 43. TM: la pausa tras cada acción y la carta de quien está en «nunca» (14 de diciembre)

- **«En cualquier momento» de verdad** (Mercenary Militias, asalto inmediato, Boarding and Capture): además del
  momento antes de cada impulso, CASTLE se detiene **tras cada acción** del jugador cuyo impulso es, para quien lo
  pidió (`deck_engine.tm_open_action_moment`; el mismo grupo y modo; «solo si tengo una que sirva»: solo si la
  carta se puede jugar entonces; la condición «de quién es el impulso»). Una acción: cada gasto de CP y cada
  secuencia que termina (batalla, asalto, piratería). Mientras dura, el jugador activo espera (409 en mover,
  asaltar, piratear, gastar CP, el menú de acciones, fundar, guerra exterior, terminar o extender el impulso, jugar
  otra carta o recurso); los demás pueden jugar sus cartas (el asalto inmediato incluido); el moderador actúa
  libremente y puede cerrarlo. Se guarda en el mismo `tm_impulse_gate` con `kind: "action"`; si nadie lo quiere,
  no se guarda nada. Sin filtros para muchas pausas: cada jugador decide.
- **Quien está en «nunca» y está atento** puede jugar igualmente su carta en una ventana abierta que espera a
  otro: la ventana guarda a quién deja responder la regla (`pending.eligible`) y acepta su carta (no su «pass»,
  nadie le espera); la página le muestra el botón de la carta. Si nadie quería la ventana, no se abre: eso no
  cambia (sería pausar para todos). Las cartas que se juegan desde la mano fuera de turno (Response y Combat) ya
  se podían jugar siempre.

Pruebas: `tests/test_tm_impulse_flow.py`, `tests/test_rules_tm_engagement.py`.

## 44. TM: lo que la auditoría encontró que el servidor dejaba hacer (14 de diciembre)

La auditoría de partidas completas (`tests/tm_audit.py`) prueba ahora a propósito lo que las reglas prohíben
(sondas: fuera de turno, unidades o cartas de otro, una Nao antes del turno 3, sin CP, el estado editado a mano...)
y anota como ILLEGAL lo que el servidor acepta. Lo que encontró, y se cerró:

- **El estado de la partida por PATCH de variables.** Un jugador podía reescribir `tm_impulse` (quedarse el
  impulso), `tm_vp_record` (su puntuación), `tm_sieges`, un combate en curso o banderas como `otranto_seized`:
  solo estaban cerrados el mapa, los PV, los menores, las bodas y el aliado del Papado. Ahora, en TM, un jugador no
  cambia **ninguna** variable a mano (reenviar lo que el servidor ya tiene sigue pasando); el moderador, todo.
- **Las prohibiciones de la tarjeta de acciones solo estaban en el menú.** El POST de una acción construía una
  Nao antes del turno 3 con cualquier potencia (17.4), un corsario sin ser el musulmán, artillería, Consolidate o
  North Sea Trade de quien no puede, o gastaba en otra cosa los CP solo navales de un evento. Ahora la acción
  rechaza lo que el menú marca como no posible.
- **Una carta de respuesta jugada «por CP» fuera de turno** se aceptaba, se anotaba como respuesta y sus CP se
  perdían. Fuera de su impulso se juega por su evento; por CP, en el propio impulso.
- **El asalto (15.1)**: no en el impulso en que empezó el asedio, uno por impulso, una sola formación, el bloqueo
  naval y el puerto fluvial de Sevilla eran solo avisos. Son ahora «exige» para un jugador con las reglas
  aplicadas (como los movimientos, 14 de diciembre); el moderador asalta igual, con el aviso. La línea de
  comunicación sigue siendo aviso. Los guanches asaltan sin asedio previo (15.1, 21.8).

Sigue permitido a propósito: quien acaba de jugar una carta de respuesta actúa fuera de turno
(`impulses.may_spend`), sin comprobar que haga solo lo que dice la carta.

Pruebas: `tests/test_tm_step3_closed.py`, `tests/test_tm_impulse_flow.py`, `tests/test_rules_tm_assault.py`.

## 45. TM: tras la rendición catalana, sin marcador hexagonal en las casillas catalanas (14 de diciembre)

Tras la rendición de Cataluña (22.1), una casilla de origen catalán sin marcador es de Aragón: las cinco son
también de origen aragonés (`deck_engine._tm_home_now`, en el servidor, en los PV y en el mapa). Un marcador
español en Lérida o Puigcerdà, que no tienen forma impresa, sobra y se quita solo tras cada escritura
(`deck_engine.tm_catalan_tidy`, `castle/derived.py`), también en partidas ya en curso. Barcelona, Vic y Ampurias
conservan el cuadrado o el triángulo de España, como cualquier clave o casilla estratégica de origen español.

Pruebas: `tests/test_tm_catalan_markers.py`.

## 46. TM: los Power Boards impresos, la alerta de autowin, el orden del diario y la victoria (14 de diciembre)

**Power Boards.** La pestaña *Power Boards & VP* muestra arriba los cuatro tableros impresos (la foto que dio el dueño,
cortada en `img/tm-boards/<jugador>.webp` por `scripts/tm/tm_power_boards.py`, que escribe sus casillas en
`tm-board.json`, clave `powerBoards`). Son de solo lectura y se dibujan del estado (`powerBoardPieces` en `tm-map.js`):
los marcadores cuadrados que quedan en la carta, una llave natal en manos de otro, los corsarios, la Resistencia nazarí,
las fortalezas por poner, Universidad y Tecnología, los tratados de Francia y el comercio del Mar del Norte, la guarnición
contra Inglaterra, la mazmorra, los marcadores ±1 carta, los marcadores de PV y el estado de cada Home Card. Las tablas
de debajo siguen igual: todo lo que había se queda.

**Alerta de autowin.** Bajo el mapa, quien esté a una o dos llaves de la victoria automática (22.2), contado como el
servidor (`tm_autowin_players`: todas las llaves natales y todos los cuadrados fuera, sin Revuelta ni Peste).

**El diario en orden.** El aviso push de cada línea del diario hacía `commit` de la sesión a mitad de la orden
(`push_utils.send_push_to_user`), y lo que se calcula al cerrar la orden (PV, victoria automática, revelar la semilla)
se adelantaba a lo que faltaba de ella: la resolución de Génova quedó anotada tras la victoria que ella misma dio.
Ahora el despachador de CASTLE no hace `commit` (`commit=False`): la limpieza de suscripciones va con la orden.

**Tras la victoria.** Terminar un impulso dice que la partida ha terminado y quién ganó; el botón ya no aparece. El
ganador ve una vez «CONGRATULATIONS! YOU ARE THE WINNER» con confeti (sin `Math.random`: un generador propio que no
decide nada). Una pregunta de evento o de batalla que espera al jugador sale al frente una vez, con «Take me there».

**Auditoría de 10 partidas (semillas 31 a 40, hasta el turno 7).** Sin caídas del servidor. Dos agujeros cerrados:
en el Invierno un jugador podía mover unidades terrestres a cualquier parte (y sacar las de la caja *set aside*): ahora
solo a donde 18.5 las manda (`_tm_enforce_winter_move`, con `winter_home.stacks`); y el formulario de Juana la
Beltraneja (TM-004) ofrecía en cada 6 las casillas de los demás 6, que luego rechazaba, y el evento quedaba esperando.

Pruebas: `tests/test_tm_victory_log_order.py`, `tests/test_tm_winter_moves.py`,
`test_rules_tm_events.py::test_joanna_each_six_offers_only_its_own_space`.

### 46.1 El marcador de turno, el depósito de PV y el aviso de "never" descartable

- **Marcador de turno.** Nunca se había dibujado. `tm-board.json` trae ahora las casillas `turn.1..7`
  (tipo `turn`, sin zona de clic ni destino de movimiento) y `derivedMarkers()` pone el marcador en
  `turn.{current_turn}`; sigue ahí cuando la partida acaba.
- **Depósito de PV (3×7).** Tampoco se dibujaba. Corregido el 15 de diciembre (el primer intento
  metía los 84 marcadores de PV sin dueño, en abanico, y se salían de las casillas): el depósito guarda
  solo los 21 marcadores de PV de espacios, los que se ganan una sola vez (Granada, Anfa, Gibraltar,
  Otranto, Zahara, Túnez, Orán, Béjaïa, Nápoles, Milán, Metz, Rosellón, Ragusa), uno por casilla, a su
  tamaño normal. Cada uno tiene su casilla fija para toda la partida (`DEPOT_LAYOUT` en `tm-map.js`),
  así que el hueco que queda es el del marcador que alguien tiene, y vuelve a la misma casilla si lo
  pierde. Los de un mismo espacio van seguidos en una fila (Ragusa, con cuatro, ocupa fila y media).
  Los demás PV no se dibujan en el mapa: se ven en los Power Boards y en la lista de PV.
- **Aviso de "never" por carta.** La línea sobre el mapa tiene una ✕ por carta y el aviso emergente una
  casilla "Keep it at never and don't warn me about this card again". Se guarda en este navegador, por
  partida y potencia (`localStorage` `tm-win-mute:{juego}:{potencia}`); Response cards management lista
  aparte las cartas silenciadas con un botón "Warn me again". No cambia nada en el servidor: la carta
  sigue en never y la ventana no espera a ese jugador.

### 46.2 Lo que ya está en los Power Boards no se repite como texto (14 de diciembre)

- Bajo los tableros solo quedan los PV contados uno a uno (para recontarlos y ver de dónde vienen), las
  rendiciones, las cartas del turno siguiente (la Carisma del gobernante, sin su nombre) y el autowin.
- Salen del texto: los Dungeons, la Garrison against England, los card markers, las fortalezas por colocar,
  University, Maritime Technology, los tratados, el North Sea Trade y las Home Cards propias (queda solo la de
  otro que se tenga, como la Bula Papal). El moderador conserva esos controles en un desplegable "✎ Moderator:
  correct what the Power Board shows" por potencia.
- La tira de cajas bajo el mapa ya no muestra los Dungeons ni la Garrison against England. Un clic en esas
  casillas del Power Board abre la caja en el mapa; la lista de destinos de un movimiento las sigue ofreciendo.
- Gobernante nuevo: el tablero imprime al primero. Si `rulers[p]` es otro, se dibuja encima una carta
  (`kind: 'card'` en `TmBoard`, `drawCard`) con su nombre, Carisma, Admin rating y nota, y el retrato de su
  ficha de líder cuando existe (Boabdil, El Zagal, João II, Manuel I, Carlos VIII, Luis XII, Fernando). Cisneros y
  los Sultanes de Fez llevan una corona en su lugar.
- Papa nuevo: el mapa imprime a Paulo II. Si `current_pope` es otro, se dibuja encima una carta con su nombre y
  sus afinidades (`POPE_CARD`, x 5112, y 488, 376×532 en unidades del mapa).
- No hay imágenes de las cartas de gobernante ni de las de Papa: con una foto se recortan como los Power Boards
  y sustituyen a las cartas dibujadas.
- **Actualización, las cartas reales.** El responsable pasó las 131 cartas de TM (sin huecos, de la 1 a la 131;
  127 a 129 vienen como 127a, 128a y 129a). Están en `frontend/castle/static/img/tm-cards/TM-NNN.webp`
  (407×568, unos 5 MB en total), guardadas todas para mostrarlas más adelante. Por ahora solo se usan las que
  se colocan sobre el tablero: los gobernantes (`RULER_CARD`: 18, 20, 25, 26, 35, 37, 38, 40, 131) y los Papas
  (la carta de `TM_POPES[..].source`: 15, 27, 32, 39, 41). La carta dibujada queda solo si falta la imagen.

## 47. IE: la Diplomacia anuncia robos de cartas y CASTLE los ejecuta (11.1, 14 de diciembre)

Sugerencia de la mesa de IE, con el reglamento ya en mano (`rulebook_Prod_10mmBleed`, 11.0 y 11.1): en IE los
pactos no son vinculantes, salvo dar cartas. Se dan al azar (nunca una carta concreta), nunca una Home Card,
se anuncian en orden de turno y el otro jugador debe confirmarlo. La regla no pone límite de número.

- **Al proponer** en el panel común, IE muestra "I give N card(s) · I receive N card(s)" y el texto queda como
  nota opcional. Los términos son `{kind: cards, from, to, n}`, uno por sentido como máximo
  (`castle/games/ie/deals.py`, puro; `deals_db.py`, la base y los dados). Se comprueban al anunciar y otra vez
  al confirmar: si una mano ya no da para el robo, solo se puede rechazar.
- **Al confirmar**, CASTLE roba en el acto con los dados verificables de la partida. Toma solo cartas de acción
  del mazo principal (nunca la Home Card ni los Objetivos Nacionales, que van en el mazo `ng`). En un
  intercambio elige todas las cartas antes de mover ninguna, así que una carta recién recibida nunca vuelve en
  el mismo pacto. Diario: `ie_cards_drawn`, sin nombrar las cartas.
- **Momento (corregido el 15 de diciembre, a petición del moderador).** Como dice la 11.1, "it is done at the end of the
  diplomacy phase". Confirmar deja el robo comprometido y no mueve ninguna carta. Cuando la fase se cierra (la
  última respuesta o el fin de la última ronda; sin cerrarla no se puede pasar ni avanzar el turno), CASTLE hace
  todos los robos confirmados en el orden en que se anunciaron, que es el orden de turno (`deals.due`, y
  `_ie_settle` en el router). Cada robo se hace con las manos tal como están en ese momento, así que una carta
  recibida en un robo anterior puede salir en otro posterior. Una mano que ya no alcanza da lo que tiene, y el
  diario lo dice. El libro queda marcado como `settled`, de modo que nada se roba dos veces.
- Una propuesta de solo texto sigue admitida, como nota: así se repiten igual las partidas y casos grabados
  que ya la usaban.

Pruebas: `tests/test_ie_card_deals.py`.

## 48. TM: los relojes del moderador y el «Listo» antes de los anuncios de la diplomacia (21 de diciembre)

Petición del responsable: un reloj por jugador, visible **solo para el moderador**, con el total de lo que la
mesa esperó a cada jugador, cuánto tardó el último en su última acción desde que le tocaba, y cuánto llevamos
esperando al siguiente. En la diplomacia la espera no puede cargarse solo al otomano (que propone primero),
porque mientras se negocia esperan todos.

**La negociación con «Listo»** (`castle/games/tm/negotiation.py`, puro; `routers/diplomacy.py`).

- En cada turno con fase de Diplomacia, la negociación queda abierta: cada jugador pulsa **Ready** (o lo
  retira) en el panel de diplomacia (`POST /diplomacy/ready`, solo por su propia facción). Diario:
  `tm_negotiation_ready`.
- **Basta con todos menos uno** (decisión del responsable: un jugador solo no tiene con quién negociar). Al
  llegar a n − 1, la negociación se cierra (`tm_negotiation_over`) y empiezan los anuncios de 9.1 en su orden.
  Desde ese instante el reloj corre para quien debe proponer.
- Mientras está abierta, proponer, responder o cerrar ronda devuelve 409 a los jugadores, con el motivo y la
  cuenta («k of n»). El moderador no queda frenado, puede cerrarla en el acto («[MOD] End the negotiation now»)
  y puede apagar la puerta para la partida (`POST /diplomacy/negotiation {on, end}`).
- **Partidas en curso**: la puerta solo se enciende en las partidas nuevas (`tm_negotiation_gate` en la
  preparación inicial). Las que ya se juegan y los casos grabados no la tienen y siguen igual.

**Los relojes** (`castle/waits.py`, tabla `castle_waits`, migración 0012).

- Se apoyan en lo que ya dice la barra de espera (`tm_waiting`): tras cada orden que cambia la partida,
  `waits.update` abre una espera para cada facción que entra en «a quién se espera» y la cierra cuando sale. Así
  la negociación abierta cuenta para todos los que no han pulsado Ready, y nunca para el otomano solo.
- **Se suma el tiempo que se le esperó** (opción elegida por el responsable), no el tiempo que la página estuvo
  abierta.
- `GET /games/{id}/moderator/clocks` (solo el moderador; 403 a los demás) da por facción el total, el número
  de esperas y la más larga, la última espera cerrada y las abiertas. En la página, un desplegable «Clocks»
  bajo el moderador, con los segundos que avanzan en vivo. Ningún jugador lo ve.
- **No cambian la partida**: se calculan dentro de un savepoint que se deshace (porque `tm_waiting` puede crear
  la fase de diplomacia de forma perezosa), no entran en la huella del estado y no se graban en el registro de
  órdenes. Si fallan, se olvida el fallo y la orden sigue. `CASTLE_CLOCKS=off` los apaga.
- Copias de seguridad, retirada de un tipo de juego y el ensayo de despliegue conocen la tabla nueva.

**Pendiente**: IE (cuando tenga impulsos, ver `docs/CASTLE_IE_REGLAS_DISENO.md`), y decidir si los jugadores
llegan a ver algo (por ahora no).

Pruebas: `tests/test_tm_negotiation_clocks.py`; los casos de `tests/make_cases.py` y la auditoría
`tests/tm_audit.py` pulsan Ready antes de las rondas.

## 49. En vivo: el canal de la partida, la barra del impulso y lo nuevo desde la última visita (21 de diciembre)

**Canal en vivo** (`backend/app/castle/live.py`, como el sitio de Twilight Struggle del dueño):
un `EventSource` por página (`GET /games/{id}/live?ticket=`). Tras cada `commit` que toque una
partida (un oyente de la sesión de SQLAlchemy recoge los `game_id` en `before_flush`/`after_flush`
y publica en `after_commit`; un `rollback` no publica nada), el servidor envía `{"type":"game","id":N}`;
la página hace lo de siempre: compara la ficha de sincronía y recarga en silencio. Un ping cada 15 s;
la página da el canal por muerto tras 35 s de silencio y lo reabre. El sondeo queda como red de
seguridad cada 2 min. El `EventSource` no manda cabeceras: la URL lleva un ticket de 2 min
(`POST /games/{id}/live-ticket`), que no sirve como sesión. `CASTLE_LIVE=0` lo apaga.
Límite: el reparto es en memoria, válido con **un solo proceso** de uvicorn (hoy, Procfile).
Con varios procesos haría falta `LISTEN/NOTIFY` de Postgres.

**Retirar la carta** (`games/tm/undo.py` `card_takeback`): una carta jugada por sus CP vuelve a la
mano mientras no se haya hecho nada con ella: sin CP gastados, sin otra línea del diario que no sea
chat, sin otro cambio de las variables, y no si la jugada abrió una ventana de respuesta (Witchcraft
espera) ni para cartas Home, navales o de caravana. Los demás ya la vieron en el diario.

**Página**: la barra fija de arriba muestra, en tu impulso, los CP que quedan, «Actions ↓»,
«↩ Take back», «End impulse», o «Play a card ↓» antes de jugar. Tu turno: el título y el icono de la
pestaña cambian, y una notificación del navegador si la pestaña está oculta y se dio permiso
(sin sonido). El diario marca en dorado lo ocurrido desde tu última visita (por partida, en este
navegador). Los `alert()` son avisos que no bloquean (`toast.js`). El texto escrito y no enviado
sobrevive a las recargas silenciosas.

Pruebas: `tests/test_castle_live.py`, `tests/test_tm_card_takeback.py`.

## 50. TM: la página como una mesa, y la confirmación de lo que no se deshace (21 de diciembre)

A partir de la maqueta aprobada por el responsable (`frontend/castle/static/js/tm-shell.js`, solo partidas TM):

- **Cabecera compacta** con las potencias en el orden de impulsos: PV, cartas en mano, quién actúa
  (una flecha) y quién ha pasado. Un clic en los PV abre su Power Board y sus PV.
- **Tableros**: la fila Map, Power Boards & VP, Minor Powers, Weddings · Diplomacy, Player Aids queda fija
  sobre el área grande; otro tablero reemplaza al mapa y «← Back to map» (o Esc) vuelve.
- **Columna lateral fija**: las acciones del impulso y el diario; al pie, plegados, los jugadores y el mazo.
- **La mano** debajo del mapa, en rejilla, con la carta impresa encima.
- La cabecera del sitio deja de estar fija en estas páginas; queda fija la barra de la partida.
- Las secciones son las de siempre: el módulo las mueve y las devuelve a su sitio al abrir otra partida.

**Confirmación de lo que no se deshace** (el responsable: «los missclicks nos van a crear problemas»):
mover en tu impulso y construir una Nao (se saca al azar) piden un clic más; el foco queda en Cancel,
así que Enter no confirma por accidente; «Don't ask me again in this game» lo apaga en ese navegador.
Lo que el menú puede deshacer (↶ Undo) no pide confirmación. Asaltos y piratería ya pasaban por su
propio formulario.

**Catálogo**: Witchcraft (TM-062) es de 4 CP (migración `0013_tm_witchcraft_cp`; solo el número, los
textos siguen fuera del repositorio).

## 51. TM: la mano ofrece solo lo que se puede hacer ahora (21 de diciembre)

El responsable: «en tu impulso puedes jugar una carta como ops y como evento... las otras opciones ya
ni deberían aparecer... fuera de tu momento, solo puedes jugar cartas de respuesta, y solo a veces...
y en tu propio impulso puede haber cartas que no puedes jugar como evento».

- `GET /games/{id}/hand` añade a cada carta de un jugador TM (no al moderador, y solo con las reglas
  exigidas) `tm_play = {"ops": motivo o null, "event": motivo o null}` (`deck_engine.tm_hand_options`).
- **En tu impulso**: «Play as Ops» y «Play as Event». Si el evento no puede ocurrir, su botón queda gris
  con el motivo al lado (`events.event_problem`, la misma prueba que hace la resolución: TM-037, 072,
  084, 107, 110, 111, 121, 126; y TM-031, 106 en `deck_engine.tm_event_problem`). El servidor lo
  rechaza antes de gastar la carta (antes se jugaba y quedaba «not playable» en el diario). Un Evento
  Obligatorio se juega igual.
- **Fuera de tu impulso**: ningún botón, salvo una carta de respuesta en un momento abierto para ella:
  Strategic Foresight y Holy Inquisition justo antes del impulso de otro; Mercenary Militias, Nobles
  Return Home y Boarding and Capture en ese momento o tras una acción de otro (y en tu propio impulso).
  Las demás se juegan desde su panel (ventanas de batalla, lista de asedios, la pausa de Witchcraft);
  la carta dice «When: …».
- **Give, Show y Discard** desaparecen para los jugadores TM: lo que obliga a ello (un evento, un trato)
  lo pide en su propio panel. El moderador conserva todos los botones; si apaga «enforce», también los
  jugadores.
- Sin cambio en el servidor para el momento de las cartas de respuesta jugadas desde la mano: solo la
  interfaz las oculta (una ventana abierta no debe quedar bloqueada por un error de esta tabla).

## 52. TM: el diario por niveles y por impulsos (21 de diciembre)

Fase 1 del diario: solo presentación, solo en el navegador y solo en las partidas TM (las demás
siguen con «Recent Actions» y sus cinco últimas líneas). El servidor no cambia: el diario es el mismo.

- **Niveles** (`frontend/castle/static/js/tm-journal.js`, la tabla `BY_LEVEL`): un control «Detail:
  Key · Normal · All» encima del diario. *Key*: cartas jugadas, inicio y fin de impulso y pases,
  resultados de batallas, asaltos, asedios y combates navales, VP, guerras y paces, fases y turnos,
  los mensajes de los jugadores y el «undo» del moderador. *Normal*: lo anterior más movimientos,
  cambios de control, despliegues, ventanas de respuesta, eventos y cartas. *All*: todo, también las
  líneas técnicas (sello de los dados, momentos de respuesta, «Ready», pasos del invierno, tiradas a
  mano, `variables_updated`…). Un `action_type` que no está en la tabla es Normal. La elección se
  guarda por partida en el navegador (`localStorage`, `castle-journal-level-<id>`); por defecto, Normal.
- **Grupos**: en la fase de Acción, uno por impulso, con cabecera «Impulse 7 · Spain played *carta*
  for 3 CP» (o «as an event», «passes», «+ recurso», «then passes (empty hand)») y ✔ cuando acabó;
  fuera de ella, uno por fase (Card Draw, Diplomacy, Headline, Spring Deployment, Winter and Victory),
  con una línea «Turn N» entre turnos. El grupo más reciente está abierto y los demás plegados; lo que
  el jugador abre o pliega a mano se respeta en las recargas de esa visita. Se ven el turno actual y el
  anterior; los anteriores, tras un botón. Las líneas de un grupo van en el orden en que ocurrieron; los
  grupos, del más reciente al más antiguo. Cada cabecera dice cuántas líneas se ven a ese nivel y
  cuántas son nuevas.
- **De dónde salen los impulsos** (`groupTmJournal`): el diario no lleva el número de impulso, así que
  se deduce: abre un impulso `play_ops`/`play_event` o `player_passed` en la fase de Acción, salvo un
  recurso (naval, caravana: alarga el impulso), una carta de respuesta o combate (TM-042 a 062) jugada
  fuera de turno, el pase automático tras jugar la última carta, y la carta devuelta a la mano
  (`tm_card_taken_back`). `tm_impulse_done` lo cierra y dice quién sigue. Las fases avanzan con sus
  líneas propias (nunca hacia atrás dentro de un turno); el cierre a mano repetido de una fase
  (`tm_dipl_done`, `tm_spring_done` con `by_hand`) se queda en la fase que cierra, y las líneas del
  reparto que llegan justo después de `diplomacy_phase_started` siguen en Card Draw. Las líneas
  tachadas por un «undo» no abren ni cierran nada.
- **Se conserva**: las líneas son las de siempre (formato, imágenes de las cartas al pasar el ratón,
  «Undo to here» del moderador, tachado); «N new since your last visit» cuenta solo lo que se ve al
  nivel elegido y las líneas nuevas siguen en dorado; el texto escrito sin enviar sobrevive a las
  recargas silenciosas; el botón «Search the whole journal» abre el diario completo con sus filtros.
  También para los observadores.

## 53. TM e IE: el catálogo de cartas en el código (21 de diciembre)

El responsable: «quitemos el CSV para TM e IE, hardcodeado (que sigan saliendo en el Card Manifest)».
Un cambio en una carta de estos juegos es un cambio de sus reglas, que se programa igual; tener la
carta en un CSV aparte solo abría la puerta a que el número de la base y el del código no coincidieran
(Witchcraft con 2 CP en la base y 4 en la carta impresa).

- `backend/app/castle/games/tm/catalog.json` (200 cartas) y `games/ie/catalog.json` (171): una fila por
  carta, con las columnas del CSV del Card Manifest **menos el texto**. Salen del catálogo de staging del
  21 de diciembre.
- ~~Los textos no entran en este repositorio.~~ **Cambiado el 22 de diciembre** (el responsable: las cartas están
  publicadas y su autor lo autoriza): los textos también están en `catalog.json`, y la importación CSV se
  rechaza para TM e IE. Ver §58.
- `castle/catalog_code.py` escribe el catálogo en `castle_cards` al arrancar el servidor (no en las
  pruebas, que siembran su propio catálogo). Casa cada carta por su código y la actualiza en su sitio
  (las partidas conservan sus copias), texto incluido desde el 22 de diciembre. Una carta que esté en la base y no en el
  archivo se deja y se avisa en el registro.
- El borrado de cartas rechaza TM e IE; el Card Manifest las sigue listando. VQ, PIP y CoS no cambian.
- Antes de desplegar: comparar los números del catálogo de producción con estos archivos, porque al
  arrancar el código manda.

**El diario**: el número de impulso es el de la ronda, como lo cuenta la mesa (el 1 del Musulmán, el 1 de
Portugal, el 1 de España, el 1 de Francia, luego el 2 del Musulmán…); quien pasó y vuelve a jugar toma el
número de la ronda en curso. La cabecera de un impulso nombra también las demás cartas jugadas en él
(respuestas de otros, una segunda carta), hasta tres y «and N more».

## 54. TM: la mano como franja de cartas (21 de diciembre)

La mano de un jugador de TM ya no es una columna de fichas: es una franja de cartas impresas bajo el mapa,
en grupos (cartas de casa; cartas para jugar; respuesta y combate; recursos). Una carta que ahora no puede
jugarse sale atenuada (el servidor lo dice en `tm_play`). Un clic abre la carta encima de su sitio: la carta
grande, su nombre, valor y los botones que ya daba la mano (el mismo elemento, así que cada jugada sigue su
flujo). El texto no se repite junto a la imagen; solo se muestra si no hay imagen. Se cierra con ✕, Escape,
otro clic en la carta o un clic en la mesa (no en un diálogo que la carta abrió). La ficha de la carta pasa
del ratón dentro de la franja: la carta ya está a la vista. El moderador sigue con su visor de manos.

De paso: con la mesa de TM la cabecera deja de ser fija, y su filete inferior quedaba suelto a media página;
ahora la cabecera es `position: relative` y el filete vuelve a su sitio.

## 55. TM: acciones eligiendo el lugar en el mapa, empezando por reclutar (21 de diciembre)

En el menú de acciones del impulso, las de reclutar (regular, milicia, caballería, artillería, guanche)
tienen un botón «🗺 Map». Al pulsarlo se iluminan en el mapa los lugares donde puede hacerse ahora (la
misma lista que da el servidor al desplegable, sin los que no tienen fichas ni los que cuestan más de los
CP que quedan) y un clic en uno de ellos la hace, por la misma acción del servidor, que comprueba todas
las reglas y cuenta los CP. Un clic fuera de lo iluminado no hace nada (un aviso lo dice); Esc, el ✕ del
aviso o el mismo botón paran la elección. Si un refresco redibuja el mapa, lo iluminado vuelve; si el
impulso, los CP o los lugares se acaban, la elección se cierra sola. Al hacerse, un aviso lo confirma y
recuerda que «↶ Undo» del panel la deshace mientras no pase nada más. El desplegable y «Do» siguen, y el
menú circular (clic en un lugar primero) también. Siguen, una a una, las demás acciones.

**Construir desde el mapa** (21 de diciembre, después): el mismo botón «🗺 Map» en escuadra naval, corsario,
escolta naval, Nao (la casilla Built Naos) y fortaleza (en el mapa principal y en asentamiento). Si los
lugares de la acción no están en este mapa (un asentamiento que se ve en otro tablero), no se ilumina nada:
un aviso los nombra y se eligen en la lista. La Nao, que se roba al azar, sigue pidiendo confirmación.

**Controlar y quitar disturbios desde el mapa** (21 de diciembre, después): el mismo botón en «Control
unfortified space» y «Remove unrest». Se iluminan los espacios que da el servidor (sin fortificar, de un
enemigo en guerra o independientes, con unidades propias o adyacentes; los disturbios con unidades propias
en el espacio o al lado; España también los levantamientos, 20.1).

**Mover tropas desde el mapa** (21 de diciembre, después): al elegir unidades para mover en el panel del
espacio, CASTLE pide al servidor los destinos legales (`GET /games/{id}/tm/move-targets`, que usa
`games/tm/movecheck.targets`: vecinos por tierra, puertos por transporte naval 16.3, mares y puertos para
las piezas navales; cada destino con su coste en CP y, si no vale, la razón). Se iluminan en el mapa los que
caben en los CP que quedan; el desplegable muestra «(N CP)» o «✕ razón» y agrupa los puertos por transporte.
Un clic en un destino no iluminado dice por qué; ✕ en el aviso cancela el movimiento. Las Naos y el regreso
tras una guerra siguen como antes. Lo comprobado en el navegador: un regular nazarí de Almería a Albox por
1 CP. Sin probar con clic: movimientos navales y transporte.

**Combatir desde el mapa** (21 de diciembre, después). En TM el combate no es una acción aparte: lo abre un
movimiento (batalla campal, asedio, combate naval) o una de las tres acciones con diálogo (asalto, piratería,
guerra extranjera). Por eso:
- Cada destino legal que devuelve `move-targets` dice ahora qué empieza allí (`movecheck.fight`, con las mismas
  pruebas que usa la secuencia: `engagement.defenders_in` e `intercept_candidates`, `sieges.besiegeable`,
  `naval.enemies_at` e `intercept_candidates`): batalla contra quién, asedio, combate naval, solo líderes
  enemigos (capturados), y quién puede intentar interceptar. El mapa los marca con un segundo anillo rojo
  discontinuo (`targets(ids, fight)` en tm-board.js); el desplegable añade «⚔ Castile · interception?»; la
  confirmación lo repite antes de mover.
- Asalto, piratería y guerra extranjera tienen el botón «🗺 Map» en el menú: se iluminan los asedios propios,
  los mares con escuadras propias (o las zonas oceánicas con una Nao propia) y las cajas de guerra; el clic
  abre el mismo diálogo de siempre. Con varias maneras en el mismo sitio (1 CP, o una carta de respuesta sin
  CP) sale el anillo de opciones.
- Las ventanas de respuesta y de cartas de combate no cambian: siguen en el panel del combate.
Comprobado en el navegador: un regular nazarí de Almería a Albox con una unidad castellana (en guerra) marca
batalla e intercepción, la confirmación lo dice y la secuencia arranca esperando a España; el asalto de
Córdoba desde «🗺 Map» abre su diálogo. Sin probar con clic: piratería, guerra extranjera y combate naval.

**La exportación del catálogo pide sesión** (21 de diciembre, decisión del responsable). `GET
/api/castle/cards/export` era pública y devolvía el texto completo de las cartas, que el repositorio público deja
fuera a propósito. Ahora pide sesión iniciada, como `GET /cards`. En el navegador basta la cookie, así que un
enlace de descarga sigue funcionando para quien haya entrado. Producción la tendrá abierta hasta el próximo
despliegue.

**Gibraltar: Castilla y los nazaríes combaten sin guerra** (22 de diciembre, urgencia en staging). Un jugador
musulmán metió desde Sohail un ejército grande (Muley Hacén, regulares, milicias, caballería) en Gibraltar, lleno
de castellanos, y no hubo batalla: el movimiento era legal (movecheck ya conocía la excepción de 20.1), pero la
secuencia de 13.1 solo buscaba enemigos en guerra. La regla 20.1 dice: «Leaders and military units from Castile
and the Nasrid Kingdom of Granada are able to fight in the Gibraltar space even if those two powers are not
currently at war». Ahora `engagement.gibraltar_fight` cuenta como enemigos a Castilla y a los nazaríes solo en
Gibraltar: los defensores (`defenders_in`), quién puede interceptar un movimiento hacia Gibraltar
(`intercept_candidates`, porque la pelea sería en Gibraltar) y el asedio (`sieges.besiegeable`, que el asalto sin
requisito naval de 20.1 ya suponía). Fuera de Gibraltar nada cambia. **Confirmado por el responsable (22 de diciembre)**: Castilla y los nazaríes
pueden interceptar un movimiento hacia Gibraltar sin estar en guerra; el texto dice «fight in the Gibraltar
space», y la intercepción pelea allí.
Para la partida afectada: el moderador deshace ese movimiento (su lista de deshacer) y el jugador lo repite; la
secuencia arranca entonces.

## 56. TM: una línea por acción, niveles del diario con nombre, la página ocupada y más rápida, los jugadores arriba (22 de diciembre)

Cuatro quejas del responsable tras una sesión en staging.

**Una línea por acción.** El movimiento escribía dos líneas: «spends 1 CP: Move formation in clear (Sohail → Gibraltar)»
(`tm_cp_spent`, del cobro) y «Sohail → Gibraltar: 3C Nasrids + …» (`tm_move`). Lo mismo el asalto, la piratería, la
guerra extranjera, la nao y la cartografía. El servidor no cambia (los diarios viejos tienen ya las dos líneas): la
página las funde. `tm-journal.js foldCpLines` busca, para cada `tm_cp_spent` automático, la línea de su acción
justo antes o después (mismo turno, a no más de tres números) y la absorbe; la línea queda «[MUSLIM] spends 1 CP
(Move formation in clear): Muslim moves …». Un gasto anotado a mano por el jugador sigue como línea propia.

**Los niveles.** «Key, Normal, All» no decía nada. Ahora: **Summary** (la carta jugada y lo que de verdad se hizo
con sus CP, una línea por acción, más resultados, VP, guerras, fases y mensajes), **Detailed** (además dados,
ventanas de respuesta, despliegues, control, eventos y cartas) y **Everything** (también las líneas técnicas).
El resumen ya no muestra la nota que el jugador escribió al jugar la carta, que a veces no coincide con lo hecho:
muestra las acciones. La nota sigue en Detailed. Movimientos, acciones del menú y el inicio de batallas,
asaltos, asedios y piraterías suben al resumen.

**La página ocupada.** Entre el clic (Deshacer, mover) y la respuesta el botón seguía igual. Ahora toda escritura
a una partida (`castle-api.js _busyStart`) pone gris y con un giro el botón pulsado, una barra que corre arriba y
la partida sin clics hasta que la respuesta y la recarga que la sigue han llegado (como mucho 15 s; si no hay
recarga, 1,5 s). No cuentan el guardado del tablero (`/variables`), el chat ni los dados.

**Más rápida.** Comparado con twilightstruggle: allí una decisión es un POST pequeño que devuelve la vista nueva,
sin segunda lectura; los demás se enteran por SSE y leen una vez. Aquí, medido en local tras un movimiento:
unas 38 lecturas en 1,6 s, porque la página recargaba dos veces (la del manejador y la de `onMutation` 400 ms
después) y el menú de acciones se pedía dos veces por recarga y tardaba 0,3 s. Arreglos: `_scheduleGameRefresh`
no recarga si ya empezó una lectura después de la escritura; `_request` comparte una lectura GET igual que ya
está en vuelo (cada quien recibe su copia); y `actions.menu` memoriza, solo durante una lectura del menú, los
espacios de origen y los marcadores de estado (se preguntaban cientos de veces). Resultado en local: 20 lecturas
en 0,4 s. El menú dio idéntico en 196 tableros de las 100 partidas de auditoría, 5 veces más rápido (99 s → 19 s
en total). Lo que queda para igualar a twilightstruggle es que el POST devuelva el estado y la página no lea
diecinueve cosas tras cada clic; es un cambio mayor, no hecho.

**Los jugadores arriba.** Las píldoras del orden de impulso mostraban la potencia y, en el título, un campo que no
existía (`user_name`), así que el nombre nunca salía. Ahora cada píldora lleva la potencia y debajo el nombre del
jugador, los VP, las cartas en mano y, si tiene, los recursos (naval, caravana, tesoro) con su desglose al pasar
el ratón.

**La columna de la derecha se desplaza a la vista.** Ya tenía su propio desplazamiento, pero la barra se ocultaba
(macOS esconde las barras hasta que se usa la rueda) y el diario parecía cortado. Ahora la barra se ve siempre,
fina, y mientras queda algo debajo aparece al pie un degradado con «More below ↓», que baja la columna.

## 57. Un viaje en vez de veinte: las lecturas juntas, la escritura con la vista, los tiempos reales (22 de diciembre)

El responsable pidió hacer ya los cuatro pasos para la lentitud. Desde aquí, una petición a staging que no hace
nada tarda entre 0,2 y 0,7 s en ir y volver: lo caro no es el cálculo sino el número de viajes. Tras cada decisión
había tres viajes en cadena (la escritura, una tanda de cinco lecturas, otra de catorce que esperaba a la primera).

**Lo que la página aprende.** Al dibujar una partida (`loadGameDetail` llama a `beginDraw`), `castle-api.js` anota
durante 2,5 s qué lecturas GET de esa partida hace (`_recipe`, hasta 40; nunca `/live`, `/sync-token` ni
`/bundle`). Es la receta de la siguiente vez.

**La escritura trae la vista** (paso 4, como Twilight Struggle). Toda escritura a una partida lleva la receta en
la cabecera `X-Castle-Bundle`. `castle/bundle.py BundleAfterWrite` (middleware ASGI, dentro del gzip) deja
terminar la escritura y, si salió bien, hace esas lecturas dentro del propio servidor y responde
`{"__castle_result": …, "__castle_bundle": {ruta: respuesta}}` con `X-Castle-Bundled: 1`. La página desenvuelve el
resultado (el código que llamó recibe lo de siempre) y guarda las lecturas para la recarga que sigue, que ya no
sale a la red. Una escritura rechazada o una respuesta que no es JSON van tal cual.

**Una lectura para todo** (pasos 1 y 3). Cuando la recarga no la provoca una escritura propia (movió otro
jugador, la primera visita con receta), `beginDraw` pide `GET /api/castle/games/{id}/bundle?p=…` y las lecturas
de la página esperan a esa respuesta en vez de salir cada una. Ya no hay dos tandas.

**Seguridad.** Cada lectura del paquete pasa por toda la aplicación con las credenciales de quien la pide (cookie
o token): autenticación, permisos y el filtrado por jugador son los de siempre; una mano ajena queda fuera porque
su lectura da 403. Solo GET de la misma partida, sin `..`, sin el canal en vivo, sin paquetes dentro de paquetes,
seis a la vez como mucho. Lo que no es un 200 con JSON se omite y la página lo pide como antes.

**Lo guardado caduca.** Las respuestas valen solo para ese dibujo (3 a 4 s); cualquier escritura las olvida. El
aviso del canal en vivo de un estado que la página ya dibujó (el de su propia escritura) no recarga otra vez
(`_quietReloadWhenIdle` compara el token).

**Medido en local.** Un movimiento: antes de hoy 38 lecturas y 1,6 s; esta mañana 20 lecturas y 0,4 s; ahora un
solo viaje (más un `sync-token` diminuto) con 19 lecturas servidas dentro, 0,45 s en total, de los que 0,24 s son
las lecturas en el servidor. Otro jugador que mira: un `sync-token` y un paquete, en vez de unas veinte lecturas.

**Los tiempos reales** (paso 2). Cada decisión mide desde el clic hasta la página lista: el viaje de la
escritura, el tiempo del servidor (cabecera `Server-Timing`, que ahora llevan todas las respuestas de la API: `app`
y `bundle`), las lecturas a la red y las servidas del paquete. Las 30 últimas quedan en la pestaña (en la consola,
`castleTimings()`); una de más de 2 s se informa como `slow_decision` (como mucho una por minuto) y el
administrador la ve en Admin, con el desglose. Así sabremos cuánto esperan de verdad los jugadores.

## 58. TM e IE: los textos de las cartas en el código; títulos como en la carta impresa (22 de diciembre)

- Títulos corregidos en `games/tm/catalog.json` (el servidor los sincroniza al arrancar; el CSV no puede cambiar
  nombres de TM): TM-004 «Joanna la Beltraneja», TM-022 «Muley Hacen Seizes Zahara», TM-065 «Title of "Catholic
  Monarchs" 1496», TM-068 «Armagnac Rebels», TM-069 «City State Rebels», TM-078 «Genoese Diplomacy», TM-129
  «Ottoman-Venetian War, 1499-1503». Los títulos de formularios y tiradas de `events.py` que los repetían, también.
  Ningún código busca una carta por estos nombres (solo «Sagres», TM-091, que no cambia). Las líneas antiguas del
  diario conservan el nombre de entonces.
- Se quedan como están, a propósito: TM-095 «Treachery!» (TM-059 la llama así), TM-101, TM-020, TM-066, TM-016/017 y
  TM-082/083 (erratas o mayúsculas de la propia impresión).
- **Los textos de las cartas, al código** (decisión del responsable, 22 de diciembre: las cartas están publicadas y
  su autor lo autoriza). `catalog.json` de TM y de IE trae ahora la columna `description`; el servidor la escribe en
  la base al arrancar, como el resto, así que staging y producción se corrigen solos al desplegar. La importación
  CSV se rechaza para TM e IE: un arreglo es un commit. Fuente: el catálogo de staging del 21 de diciembre, más
  las erratas de 39 cartas de TM revisadas frase a frase contra la imagen (TM-102 es un cambio de nombres de lugar:
  Lérida, Gerona, Ampurias, Palamós, como el mapa) y las 9 correcciones de IE de §8.1 (el texto de IE-101 y los
  requisitos de juego de IE-049, 087, 088, 089, 102, 105, 108 e IE-112), que nunca se llegaron a importar.
- TM-131 (Sultans of Fez) no tiene fila en el catálogo a propósito: es un gobernante (`RULER_CARD` en `tm-map.js`),
  y una fila la metería en el mazo que se reparte.
- El número de impulso en las líneas de juego del servidor: no se hace. La cabecera del diario ya lo muestra (§53)
  y escribirlo obligaría a regrabar los casos de TM sin cambio visible.

## 59. TM: la barra de arriba ya no dice a quién espera una ventana de cartas (22 de diciembre, fuga)

Informe de staging: en una ventana «antes de la batalla» (Nobles Return Home o Mercenary Militias), la barra de
arriba decía «Waiting for France» y resaltaba la píldora de Francia, a la vista de todos. Como la ventana solo
espera a quien quiere que le pregunten (tiene la carta o lo pidió, `windows.py`), eso decía quién tenía una
carta de respuesta. El estado de la partida y el panel de batalla ya lo ocultaban (`windows.public`); la barra
(`deck_engine.tm_waiting`) no. Ahora, con una ventana abierta, la barra dice «a possible card in the battle panel
(who is not shown)» y no nombra a nadie; quien es preguntado ve «Your move», y el moderador sigue viendo a quién
se espera (`/tm/waiting` por espectador).

También: a quien no es preguntado pero puede jugar en la ventana, el panel le ofrecía todas las cartas de la
ventana (los botones eran fijos, no salían de la mano de nadie, pero parecían una pista). Ahora
`/tm/engagement/mine` devuelve solo las de la ventana que él tiene (`cards`), y sin ninguna no se le ofrece jugar.

Y (22 de diciembre, segundo informe): al jugador **preguntado** el panel también le ofrecía todas las cartas de la
ventana, aunque no las tuviera y aunque aún no estuvieran en juego (Mercenary Militias, desde el Turno 3). Ahora
`/tm/engagement/mine` devuelve también para él solo las que tiene y ya entraron (`windows.ENTERS`), y el formulario
de milicias solo aparece si tiene alguna. El servidor ya rechazaba jugar una carta que no está en la mano; esto
era solo lo que se mostraba. El moderador, cuando responde por otro, sigue viendo la lista entera.

## 60. TM: Nobles Return Home y Mercenary Militias validadas en la batalla; 💰 en las píldoras (22 de diciembre)

En la ventana de una batalla o de un asalto, las dos cartas se aplicaban tal como las declaraba el jugador.
Ahora `battle.check_resp` las comprueba contra su texto **antes** de gastar la carta (si se rechaza, la carta
sigue en la mano):
- **Nobles Return Home (TM-053)**, cualquier jugador: solo milicias; de una pila, la mitad redondeando arriba; de
  otra pila, también si está en el mismo espacio (sección 87), hasta dos; no añade nada.
- **Mercenary Militias (TM-061), primera opción**, cualquier jugador: 4 milicias de una de sus potencias en un
  espacio que controla o con unidades suyas no sitiadas (`events._merc_spaces`, la misma regla que fuera de
  batalla); si la reserva no tiene cuatro, las que haya.
- **Segunda opción**: solo en batalla campal (no en asalto) y solo un jugador de uno de los dos bandos; hasta cinco
  milicias de las potencias del otro bando en el espacio de la batalla cambian de lado, con el mismo número de
  milicias suyas.

El panel pide cada carta con su forma: las pilas de milicia para Nobles Return Home y, para Mercenary Militias,
«añadir 4 en…» o «cambiar de lado N de…» (esta solo si el jugador está en la batalla campal).

Las píldoras de arriba muestran los recursos en mano con 💰 en vez de «res»; el desglose sigue en el tooltip.

## 61. TM: los movimientos navales gratis y la Nao del Built Naos box, desde el mapa (22 de diciembre)

Un jugador portugués jugó Overseas Kingdom como evento (primera opción: sin PC, 2 movimientos navales gratis) y no
pudo mover nada:
- **Los barcos.** `move-targets` devolvía para cada Sea Zone el costo base (1 PC) y la página lo comparaba con los PC
  que le quedaban al impulso (0): «needs 1 CP, 0 left». El servidor habría aceptado el movimiento gratis. Ahora
  `move-targets` devuelve el costo real en ese momento (`impulses.cp_now`, el mismo cálculo que `may_spend`):
  0 con un movimiento gratis del evento o con un barco que se une al Naval Move ya abierto (16.1).
- **La Nao del Built Naos box.** La página no conocía la única conexión de la casilla, Ocean Zone 1 (el servidor
  sí: `exploration.border`), y no ofrecía destino; solo el moderador podía moverla con «anywhere else». Ya lo ofrece.

## 62. TM: órdenes de batalla (22 de diciembre)

Pedido del dueño: que un jugador pueda decirle al servidor, por adelantado y en secreto, algunas decisiones, para
que las batallas no se eternicen («voy a cargar», «no intercepto», «en esta batalla juego la carta X», «sáltate mi
parada de cartas de combate en la próxima batalla»). Antes, por correo, un jugador entraba y lo decía todo de golpe.

**Dónde.** `games/tm/orders.py`; botón «Battle orders ⚡» junto a la gestión de cartas de respuesta y de combate.
Se guardan en `game_variables.tm_battle_orders`, privadas como `tm_window_cfg` (`schemas._scrub_game_variables`,
`game_types.private_gv_keys`), y guardarlas no invalida el deshacer (`undo.SETTINGS`).

**Las órdenes:**
- Interceptar (tierra y mar): «no lo intento».
- Evitar batalla (tierra y mar): «no lo intento».
- Replegarse a la fortificación (con 4 unidades o menos, 13.4): «me repliego» o «me quedo a pelear».
- Carga de caballería: «cargo» o «no cargo», haga lo que haga el otro.

Cada una vale **solo la próxima vez** o **hasta que la cambie**.

**Cartas de combate:**
- «En mi próxima batalla juego X»: se juega en la próxima batalla, asalto o combate naval donde la carta se pueda
  jugar. Fierce Defense espera una batalla donde el jugador defienda, y la orden se borra si la carta deja la mano.
  Después de jugarla, el servidor no vuelve a parar en ese paso por otra carta de combate de ese jugador. Los
  demás siguen pudiendo cancelarla con Ambush o Witchcraft: su ventana se abre como siempre.
- «Sáltate mi parada»: en la próxima batalla no se para por sus cartas de combate, diga lo que diga su gestión de
  cartas de combate.

**Cómo.** En `engagement._advance`, antes de mostrar la pregunta a quien debe contestarla (y antes del filtro de las
ventanas de combate), `orders.apply` contesta por el jugador con el mismo `answer()` que usaría el botón, con las
mismas validaciones. Si la orden no cabe en ese momento, se pregunta como siempre. El diario no dice que la decisión
estaba tomada de antemano.

**No cubre** (son decisiones con elección de unidades o destino que dependen de la situación): interceptar o evitar
*con* unidades concretas, las bajas y la retirada.

## 63. TM: destinos imposibles rechazados antes de confirmar; el Naval Move en curso, dicho (22 de diciembre)

- **Clic en un destino imposible.** Con escuadras de Lisboa elegidas, un clic en el Built Naos box abría el cuadro
  «This cannot be undone»; el servidor lo rechazaba solo después. La lista de destinos ya filtraba, el clic en el
  mapa no. Ahora `moveRefusal` (tm-map.js) dice el motivo antes de confirmar: las mismas reglas que
  `_tm_enforce_box_move` (solo las Naos en el Mapa de Exploración; las Naos solo entre el Built Naos box, las Ocean
  Zones y los asentamientos) y cualquier espacio o Sea Zone fuera de la lista de `move-targets`. El moderador,
  como siempre, mueve lo que quiera.
- **«Naval move free (1 left)».** Overseas Kingdom da 2 Naval Moves gratis. Cada uno mueve todos los barcos y Naos
  de la potencia un espacio (16.1). El «Do» del menú abre el primero; cada pila que se mueve se une a él; un barco
  que ya se movió abre el segundo, también gratis, sin pulsar nada. El menú decía «free (1 left)», que se leía como
  «te queda un movimiento». Ahora dice «free: 1 more Naval Move» y, mientras hay un Naval Move abierto, una línea
  «⚓ Naval Move under way» lo explica.

## 64. TM: una línea por movimiento naval en el diario (22 de diciembre)

Un movimiento naval escribía «Portugal moves 2NS Portugal + Lion of the Seas at sea: Lisbon → Portuguese Coast» y,
en seguida, «The ships enter Portuguese Coast». Entre las dos solo cabe la ventana de Torrential Rains; si nadie la
juega, la segunda repite la primera. `foldCpLines` (tm-journal.js) la oculta cuando va justo después del inicio del
mismo movimiento; si algo pasó en medio, se queda. Es presentación, así que vale también para los diarios viejos.
La línea de PC fundida dice ahora qué fue: «part of the Naval Move under way (no further CP)» para un barco que se une
al Naval Move abierto, o «no CP, a free …» para una acción gratis de un evento, en vez de «spends 0 CP».

Corrección del mismo día: con un barco unido al Naval Move y una Nao que zarpaba justo después, la línea de PC del
barco se fundía con el viaje de la Nao (se busca primero la línea siguiente) y la de la Nao quedaba suelta
(«spends 0 CP: Naval move (Nao: Built Naos → Ocean Zone 1)»). `cpFits` solo funde una línea «Nao: …» con un viaje de
Nao, y las demás con cualquier otra acción.

## 65. TM: la bandeja de dados (22 de diciembre)

Pedido del dueño: los dados quedaban «medio perdidos en el log, sin ninguna relevancia». Ahora la cabecera de TM
muestra la última tirada **como dados** (caras con puntos, los 5 y 6 en rojo), con lo que se tiró: «Field battle:
attacker ⚃⚄⚅…», «Avoid battle in Seville ⚂⚅». Una tirada nueva desde la última que vio este navegador entra rodando, y
una bandeja grande la muestra unos segundos abajo al centro. Un clic en la bandeja lista las últimas cinco tiradas,
con quién, cuándo y sus líneas del diario.

**De dónde salen.** `GET /games/{id}/tm/last-roll` lee los comandos de la partida (`castle_commands.rng_draws`).
Devuelve **solo dados** (d6) de las tiradas de las reglas («TM …»), agrupados por motivo. Esos valores ya los
publica el diario. Las barajadas y las elecciones al azar del flujo siguen privadas mientras dura la partida, como
manda la verificación de dados (Fase 0, 4.3). Archivos: `tm-dice.js`, la ruta en `gameplay.py`,
`tests/test_tm_dice_tray.py` y un caso en el humo.

## 66. TM: lo que encontró jugar partidas enteras en la página (24 de diciembre)

Cada punto se comprobó contra el código, el reglamento o el texto de la carta; las reglas tienen su prueba en
`tests/test_tm_play_findings.py`.

**Reglas.**
- Piratería: la casilla «by an event» daba a cualquiera piratería gratis, sin marcador y fuera de su impulso. Ahora el
  marcador solo lo evita el permiso `piracy_no_markers` del impulso (Barbary Pirates of Tlemcen, Algiers Regency) o el
  paso de Argel del Invierno (`deck_engine.tm_piracy_unmarked`), y los PC se gastan siempre. «A mano», sin PC ni
  marcador, queda para el moderador y para las partidas sin reglas exigidas.
- 11.0: repetir una acción con los PC de un recurso no cuesta +1 cuando la carta del impulso era una Home card.
- 14, paso 8: una carga anulada por Arquebusiers (TM-042) no obliga a perder caballería primero.
- 16.4, paso 3: el pirata elige qué escuadras pierde cuando tiene de varias potencias (paso `p_losses`).
- TM-098 ofrece la guerra gratis aunque no haya asentamiento que tomar; TM-084 admite los espacios estratégicos;
  TM-070 lo resuelve Francia (11.0: «the player listed on the card resolves the action»); TM-008 solo ofrece las
  guerras extranjeras en juego.
- 18.5: el plan inicial de vuelta a casa propone una llave sin desgaste, si la hay.
- La ventana `a_after` del asalto ya no se detiene por una carta que rechazaría (`windows.may_answer`).

**A quién se espera** (la barra y los relojes usan lo mismo): en el Invierno se nombra a quien tiene un paso abierto; en
una guerra a un menor, al ganador de la tirada, no a quien declaró.

**Página.** «Show me ↓» en todas las fases y sin quedar bajo las barras fijas (`tmScrollTo`); el despliegue de Spring
empieza en «No deployment»; declarar la guerra pide confirmación y dice los PC que se pierden, igual que cerrar el
impulso del Headline; el asalto no se ofrece en el impulso en que empezó el asedio (15.1); el botón Pass espera a la
Action Phase; el observador ve los VP, los controles del diario y los dados (`/tm/last-roll` lo lee quien pueda abrir la
partida, como el diario).

Los estados guardados sin los campos nuevos (`met`, `defence`) se cargan igual que antes.

## 67. TM: preguntas para la mesa (24 de diciembre)

Salieron al jugar partidas enteras. Entre paréntesis, lo que hacía CASTLE al escribirlas.
Contestadas en la sección 70: 11 y 12; en la 71: 2, 9, 10, 13 (la primera mitad) y 14; en la 72: 5 y 8. Las demás siguen abiertas.

1. Tras la Paz de Alcaçovas, ¿pueden los Beltranejos hacer un despliegue de Primavera (20.4)? (No.)
2. Al comparar cartas y recursos para un robo al azar (6.3), ¿cuentan las Home cards como cartas? (No.)
3. TM-033 dice que ignora «si una zona ya ha sido pirateada», y 16.4 que una vez por zona durante el evento. (Una vez
   por zona.)
4. 21.8: ¿sirven los 3 CP de TM-103 para los guanches, y pueden los 3 CP de TM-104 construirlos? (TM-103 no; TM-104 solo
   mueve y ataca.)
5. Tras Alcaçovas, ¿pueden las unidades beltranejas tomar el control de una casilla con otra carta? 20.4 solo nombra
   mover, reclutar y asaltar. (Sí.)
6. En el Turno 2, ¿puede una Nao ir directa de la caja de Naos construidas a la Zona 2 (16.1)? (Sí.)
7. ¿La guerra otomano-veneciana se combate una vez por impulso, o tantas como den los CP? (Las que den los CP.)
8. TM-111: ¿hay que exigir los 5 CP reservados a los guanches? (Solo se anota.)
9. ¿Puede un evento poner unidades en una casilla con disturbios? El 17 dice que nunca; Power of the Crown ofrece Dijon
   y Toulouse. (No las quita de la oferta.)
10. Kingdom Tribute: ¿puede quien entrega una carta elegir una de sus Home cards?
11. 15.2: la otra potencia de un jugador, ¿puede unirse a una batalla de socorro?
12. TM-101: ¿quién recibe los 6 CP?
13. Italian Renaissance (TM-080): ¿da los PV por casas nobles que ya estaban en el fondo? ¿Y cómo se resuelve como
    Titular?
14. 18.8, recurso de unidades en Invierno: ¿elige el jugador la casilla, y qué pasa si ninguna es legal? (Va a la mejor
    casilla propia sin asedio ni disturbios; si no hay, lo pone el moderador.)
15. 21.8: el corsario de Yerba, ¿se mueve a mano cuando los movimientos a mano están cerrados?

## 68. TM: la auditoría externa de diciembre (25 de diciembre)

Otro equipo revisó CASTLE contra el reglamento y entregó 208 hallazgos, que son 179 defectos distintos. Cada uno se
comprobó primero contra el reglamento y el código; los que ya estaban corregidos se dicen. Las pruebas están en
`backend/tests/test_tm_audit_*.py`, con el identificador del hallazgo en cada una.

Lo que cruza varios bloques:

- **Partidas en juego.** Las guardadas cargan y siguen igual que antes hasta el primer paso que una corrección toca. No
  hay que convertir nada. Los casos de repetición antiguos lo confirmaron: sus órdenes dieron el mismo estado hasta el
  primer Invierno. Una batalla que se quedó parada por BATTLE-2 se suelta con el botón «Go on».
- **Una sola lectura.** `engagement.at_war` y `friendly` (menores aliadas incluidas), `Board.homes` (casillas propias
  de hoy, también tras la rendición nazarí), `deck_engine.tm_space_type` y `movecheck.river_open` responden cada una a su
  pregunta en todo el código.
- **El musulmán y Roma.** El musulmán está siempre en guerra con el Papado (21.7), pero la comprobación leía el cuadro
  diplomático, que no tiene esa casilla: nunca podía tomar Roma, Rávena ni Ancona. `papal_front.at_war_with_papacy` lo
  corrige. No figuraba en la auditoría.
- **El mazo se baraja antes del reparto** (CARDS-1) también en VQ, IE (10.1) y PIP: las cartas nuevas y los descartes no
  podían salir en su propio turno. En IE lo dice el reglamento; en VQ y PIP es la regla común de la familia, y no se tuvo
  el texto a mano para citarla.
- **Partidas simuladas.** Tres partidas de cinco turnos con todos los bloques, y antes dos de cuatro sin el último:
  ningún fallo del servidor, ninguna jugada ilegal aceptada, ningún estado incoherente.

### Batalla, asedio, asalto, puntos de victoria y rendiciones

**Batalla, asedio y asalto**

- **BATTLE-2**: una guarnición que nadie juega (independientes, menor inactivo) y que pierde con más de cuatro unidades conserva cuatro dentro y pierde el resto (21.1, 21.8); la batalla ya no se queda esperando a nadie. Una batalla ya detenida en una partida guardada muestra «Go on» en el panel de encima del mapa: cualquiera de la partida puede pulsarlo y el servidor responde. El movimiento rechazado mientras tanto ya no da error del servidor.
- **BATTLE-3 y BATTLE-10**: se capturan los líderes de cualquier bando que se queda sin unidades, también los del que tuvo más impactos y también si la última unidad cae en la persecución (14, paso 9). Si el atacante gana sin unidades, no hay asedio.
- **BATTLE-4**: al retirarse, el dueño elige qué líderes entran en la fortificación y cuáles se van, con unidades o sin ellas (14.1); vale también para la fuerza de socorro. Un líder solo dentro queda asediado. Una respuesta sin líderes (página antigua) funciona como antes.
- **BATTLE-6**: Bencomo, Maximiliano y Borgia, capturados por un jugador en batalla o asalto, salen del tablero (14, paso 9); la primera captura sigue dando su PV. Si nadie los captura (independientes), van al registro de turnos, como hasta ahora.
- **BATTLE-7**: la artillería de asedio que supera a la infantería (5.3) no tira dados en el asalto, no puede mover, interceptar ni evitar batalla, y se elimina en una retirada forzada (batalla o asedio roto).
- **BATTLE-8**: una fuerza de socorro llegada por mar y vencida no vuelve al puerto de origen (16.3, paso 4): con igualdad de impactos entra lo que quepa y el resto se elimina; con menos impactos se elimina y se capturan sus líderes.
- **BATTLE-9**: en el máximo de cuatro unidades dentro cuentan las de otra potencia que ya están allí (15.2).
- **BATTLE-11**: al romperse un asedio sin casilla de retirada, los líderes los captura quien está dentro en ese momento, aunque la fortaleza estuviera vacía al empezar; también cuando se rompe en la misma batalla. Sin jugador que los capture, van al registro de turnos.
- **BATTLE-15**: al tomar un puerto sin guarnición, el líder naval del defensor va al registro de turnos, igual que los barcos (15.1, paso 9).
- **BATTLE-17**: si ambos bandos quedan eliminados y el que cargó conserva una unidad, esa unidad no puede ser de caballería mientras haya otra (14, paso 8).
- **BATTLE-19**: con fuerzas de socorro, las pérdidas por cartas (Ataque sorpresa, Persecución, Caballería pesada) tampoco exigen la mitad de regulares o caballería ni el reparto entre potencias (15.2).
- **BATTLE-24**: si los vencidos son de dos jugadores y pueden entrar en la fortificación, cada uno decide por sus piezas, en orden de impulso. Una pregunta ya abierta a uno solo en una partida guardada se responde como antes.

**Puntos de victoria y rendiciones**

- **VICTORY-1**: un espacio en disturbios no cuenta para ningún objetivo que exija controlarlo (12.4): PV condicionales, Rosellón, *Lord of Italy*, el PV anual de Barcelona y la supremacía atlántica en el momento de ganarla (unos disturbios posteriores no la quitan). Un marcador de levantamiento morisco cuenta como disturbios salvo para los nazaríes (20.1). La peste no afecta a estos PV.
- **VICTORY-2**: en la rendición nazarí, si Génova era aliada suya, sus espacios natales vuelven a Génova (21.4, 22.1).
- **VICTORY-5**: jugada la Regencia de Argel, la victoria automática musulmana exige Argel, lo tenga quien lo tenga (20.2, 22.2).
- **VICTORY-6 y PIRACY-18**: TM-121 y TM-126 voltean solo el marcador de su viaje; el PV ganado en la otra zona se queda (16.7).
- **VICTORY-8**: la peste en Otranto no quita los 2 PV especiales; los disturbios sí.
- **VICTORY-9**: una fortaleza construida cuenta en la bonificación por espacios devueltos, en Alcaçovas y en Barcelona.
- **POWERS-A-14**: en un espacio devuelto por Alcaçovas se desplazan todas las unidades y líderes que no sean del nuevo controlador, también los de terceras potencias (20.4).
- **VICTORY-10**: al terminar un impulso francés, si una formación portuguesa con líder y una francesa (con líder o con tres unidades) coinciden en Burgos o Vitoria, Portugal y Francia ganan 2 PV cada uno, una sola vez y nunca después de la Paz de Alcaçovas (20.4). Si alguno de los dos marcadores ya se puso a mano, no se repite.
- **VICTORY-11**: en la Fase de Victoria del último turno el servidor tira por cada líder cautivo y, con 5 o más, el captor recibe y revela un recurso naval antes de decidir el ganador; sin disturbios (7, 9.3).
- **VICTORY-13**: sin claves natales, las unidades beltranejas solo mueven, reclutan y asaltan con su carta propia jugada como evento (22.1).

Lecturas adoptadas:

- Las fortalezas construidas cuentan como «fortifications» y «fortresses» en 20.4, 20.7 y 22.3 (VICTORY-9; ambigüedad 14 del informe).
- BATTLE-17: si todas las unidades del bando son de caballería, la que queda es de caballería.
- BATTLE-19: la regla nombra las dos exigencias de la mitad y del reparto; la primera pérdida de caballería tras una carga se mantiene.
- VICTORY-11: se respeta el acuerdo de «sin tirada por ese cautivo» del mismo turno (9.1).
- Los 5 PV de la primera toma de Roma (21.7) no se condicionan a los disturbios: premian la toma, no el control mantenido.

### Potencias menores aliadas y jugadores aliados entre sí

- **DIPLO-2, MOVE-1, MINORS-1**: una potencia menor activa comparte las guerras y las alianzas de su aliado, en los dos sentidos (9.2, 21.3): se la puede atacar y ella ataca, asedia e intercepta. Un marcador de guerra propio que siga en el cuadro no cuenta mientras esté activa. La menor inactiva solo tiene sus propias guerras y no es amiga de nadie. El Papado lleva las suyas aparte (21.7). El cuadro diplomático se lee igual que antes.
- **NAVAL-1**: en el mar, los barcos de la menor (y el escuadrón papal) son de su aliado: combaten, interceptan y evitan con él, en un solo grupo y un solo combate, y usan sus puertos.
- **MOVE-2, MINORS-10**: las unidades de la menor sirven a su aliado para interceptar, controlar casillas y quitar disturbios; el marcador de control es el del aliado. Las papales, bajo la Borgia del musulmán, ponen marcador papal.
- **MOVE-5**: las unidades independientes adyacentes no impiden controlar una casilla ni quitar disturbios (2.2). Los guanches sí.
- **MOVE-23**: también puede interceptar la potencia aliada del enemigo que tiene unidades en la casilla de destino (13.1).
- **MOVE-27**: cada potencia mayor hace su propio intento de evitar batalla, con sus menores en el mismo grupo (13.3). Nazaríes y Norte de África, o Castilla y Aragón, van juntas solo con un líder allí que mande a las dos (5.1). Las unidades papales no evitan batalla fuera de sus casillas propias.
- **PIRACY-13**: los barcos y puertos de la menor aliada cuentan para el pirata y para el objetivo: requisitos, dados de defensa, pérdidas y premios.
- **BATTLE-1**: el dado de casilla estratégica se da si la controla cualquier potencia del jugador que defiende.
- **BATTLE-5**: si la mayoría de las unidades que toman una casilla al asalto son de una menor, el control es de su aliado.
- **BATTLE-12**: dos jugadores aliados pueden asediar la misma casilla, cada uno con su asedio: cada uno debe superar por sí solo a los de dentro, asalta desde su propio impulso y se rompe y retira por separado (15, 9.2).
- **BATTLE-14**: en el bloqueo cuentan los escuadrones de las menores aliadas, en los dos bandos y cada barco una vez.
- **BATTLE-16**: tras una carga, la primera baja de caballería es una por bando, no una por aliado. La otra mitad del hallazgo (Arcabuceros anula también esa obligación) ya funcionaba.
- **BATTLE-21**: entre dos potencias de un mismo jugador, la pérdida impar se decide con un dado (9.2); el jugador ya no la elige.
- **WINTER-15**: la peste afecta también a las unidades de menores aliadas y a los moriscos.

Lecturas adoptadas:

- BATTLE-16: si varios aliados tienen caballería y bajas que sufrir, un dado dice quién da la primera; una baja única pasa al aliado que tiene caballería.
- BATTLE-21: el dado elige entre los repartos más iguales que las demás reglas permiten. Las bajas de una menor cuentan para cualquiera de las dos potencias.
- BATTLE-12: una carta de respuesta jugada por un tercero en una casilla con dos asedios inicia el asalto del primer sitiador.
- NAVAL-1: el escuadrón papal combate en el grupo de su aliado, como el de cualquier menor (21.7).
- MOVE-23: no intercepta quien es aliado del que mueve.

### Movimiento, intercepción, control y líneas de comunicación

- **MOVE-3**: unidades y líderes que ya intentaron interceptar en el impulso no se vuelven a ofrecer. Se guarda cuántas de cada clase lo intentaron por casilla (`tm_tried`), y la cuenta sigue a las unidades cuando se mueven o se pierden. Sin impulso registrado no se cuenta nada.
- **MOVE-4**: los que interceptan han de ser una sola formación (5.1); si no, se rechaza. Un líder solo únicamente intercepta hacia una casilla con unidades amigas suyas. Si el montón entero no es una formación, la página no preselecciona nada y dice por qué.
- **MOVE-6**: una casilla con fortaleza construida ya no se ofrece en «Controlar casilla no fortificada».
- **MOVE-7**: Túnez cuenta como independiente para entrar, asediar y controlar.
- **MOVE-8**: se puede interceptar hacia una casilla independiente.
- **MOVE-9**: Fernando por su cara roja no aporta mando a una formación con castellanos (20.5).
- **MOVE-10**: la LOC solo cruza Mesina o Gibraltar si el estrecho está abierto para esa potencia, y Sevilla solo es puerto con Jerez.
- **MOVE-11**: la LOC puede salir de una casilla propia con fortaleza construida, y no de una nazarí con marcador de control nazarí (20.1).
- **MOVE-12 / POWERS-B-2**: Portugal puede tomar control a los beltranejos, y Francia a Cataluña, en casillas no fortificadas.
- **MOVE-13 / POWERS-B-16**: si más de una potencia del jugador puede ganar el control, el jugador elige, en la acción de control y al tomar una casilla por asalto (paso nuevo `a_control`). Castilla y Aragón son una sola España: no se pregunta. En casillas propias portuguesas o francesas, beltranejos (antes de Alcaçovas) y catalanes dan el control a Portugal y a Francia (9.4). Cada potencia necesita su propio derecho y su propia LOC.
- **MOVE-14**: se rechaza entrar donde un enemigo asedia a otro, y en una fortificada de un aliado común del que mueve y de las unidades que hay allí.
- **MOVE-15**: sigue siendo aviso, pero se escribe en todas las vías del movimiento y se ve en la lista de destinos.
- **MOVE-16**: las unidades ya estaban corregidas (solo quedan fijas las derrotadas). Se añade que los líderes de la formación derrotada tampoco mueven.
- **MOVE-17 / BATTLE-18**: «volver» sigue 14.1: sin vuelta legal, la formación se elimina y sus líderes son capturados; la página lo dice antes. «Seguir» pide la casilla adyacente y hace el movimiento en el acto, con sus CP y sus comprobaciones; si se rechaza, la formación sigue teniendo que elegir.
- **MOVE-18**: con Gibraltar musulmana, sus unidades pueden interceptar hacia ella desde Tánger y Ceuta.
- **MOVE-19**: las casillas de Tlemcen no se ofrecen ni se aceptan antes del turno 4 (movimiento, control y LOC).
- **MOVE-21**: beltranejos y catalanes solo entran, interceptan y controlan en las casillas de 9.4. Las potencias en guerra con España pueden atacarlos en las casillas que dice la regla, sin guerra con ellos (contra los beltranejos, solo tras Alcaçovas).
- **MOVE-24 / BATTLE-20**: los marcadores de Rebelión Morisca cierran una casilla como los de disturbios al evitar batalla y al romperse un asedio (no para los nazaríes).
- **MOVE-26**: una formación perdida entera por la Peste paga igual los CP del movimiento.
- **MOVE-28**: los desplazados van a la fortificada más cercana de su propia potencia (España cuenta como una). Solo si no hay ninguna van a la de otra potencia del mismo jugador.

Lecturas adoptadas:

- 13.4: un transporte naval no puede volver por mar; si sus unidades no siguen por tierra, se pierden (por analogía con 16.3, punto 4). Antes «volver» se rechazaba.
- 9.4: tras la rendición nazarí, las casillas nazaríes cuentan como castellanas (22.1) también para los beltranejos.
- 12.2: con unidades de varias potencias en casillas contiguas también se elige (amplía el criterio del 4 de diciembre de 2026, que trataba el caso de una sola).
- 12.5: si la potencia no tiene ninguna fortificada, se usa la de otra potencia del mismo jugador antes que dejar las unidades en el sitio.

### Movimiento y combate naval, transporte y escoltas

- **NAVAL-2.** Un Naval Move con secuencia (intercepción, evitar batalla o combate) se cierra al resolverse: mover barcos otra vez es otro Naval Move (1 CP o el gratis de un evento). Los barcos de la pila que pierde un combate naval quedan anotados donde se retiran (`tm_impulse.lost_sea`) y no participan en otro Naval Move de ese impulso. Las naos sí pueden mover todavía en el Naval Move cerrado.
- **NAVAL-3.** Si a la flota le quedan barcos por mover en el mapa principal, el movimiento que el enemigo puede responder espera (paso `n_gather`): el jugador añade desde el mapa las demás pilas, sin más CP, y pulsa «Resolve the Naval Move». Entonces mueven todas a la vez, y siguen las intercepciones, las evasiones y los combates de cada destino, cada paso para todos los destinos antes del siguiente. Con combates en varios sitios el jugador elige el orden (`n_place`). Si no quedan más barcos, se resuelve al momento, como antes. Los movimientos sin enemigo que responda se siguen haciendo al instante.
- **NAVAL-4.** En el Turno 1 los barcos franceses y catalanes combaten, evitan batalla e interceptan como una sola fuerza.
- **NAVAL-5.** Cada paso naval se juzga por la flota de la potencia mayor, no por jugador: Norte de África y nazaríes son dos flotas (una tras la rendición nazarí), y Francia y Cataluña dos desde el Turno 2. Los barcos de un menor aliado son de la flota de su potencia mayor. Una selección de dos flotas se rechaza.
- **NAVAL-6.** El transporte naval no cruza Gibraltar ni Mesina cerrados.
- **NAVAL-7.** No hay transporte naval a Ragusa mientras su escuadra esté en el puerto.
- **NAVAL-8 y NAVAL-A1.** Con la guerra en el mar (20.4), España y Portugal se atacan en puerto y esos barcos impiden desembarcar.
- **NAVAL-9.** *Torrential Rains* quita 2 CP del impulso (los que queden, si son menos) y prohíbe asaltos, piratería, movimientos navales, transportes y el envío de escoltas durante el resto del impulso, se juegue contra un movimiento naval, uno terrestre, un asalto o la piratería. **Pendiente:** el límite de 1 casilla por unidad terrestre no se comprueba.
- **NAVAL-10.** Acción nueva «Send naval escort» (1 CP) en el menú: una escuadra (no un corsario) del mapa principal a una zona oceánica explorada. No se ofrece si dejaría solo a un líder naval.
- **NAVAL-11.** Los impactos que sobran tras las parejas eliminan un corsario cada uno, aunque queden escuadras; solo el impar que aún sobre cuesta otra escuadra al perdedor.
- **NAVAL-12.** Al estallar una guerra entre potencias con barcos en la misma zona marítima se abre un combate naval, con la potencia anterior en el orden de impulsos como atacante. Se apunta en `tm_sea_wars` y empieza cuando no hay otra cosa resolviéndose. No se aplica en puertos ni a guerras ya declaradas antes de este cambio.
- **NAVAL-13.** Bernat debe zarpar con la última escuadra española.
- **NAVAL-14.** No se evita batalla ni se retira hacia un puerto con peste.
- **NAVAL-15.** Los 5 dados de *Admiralty* cuentan para decidir quién conserva una unidad si ambos lados son aniquilados.
- **NAVAL-16.** Una formación viaja en barcos de la flota de su propia potencia, o prestados a ella (9.2 c).
- **NAVAL-17.** Los interceptores se buscan con los barcos ya movidos: los enemigos que quedan en la zona de salida pueden interceptar.

Lecturas adoptadas:

- NAVAL-11: el orden impreso de 16.2, paso 8 (escuadras, corsarios, impar), como propone el informe.
- NAVAL-14: el texto de la carta TM-117 vale también para evitar batalla y retirarse, aunque 16.1 y 16.2 no lo repitan.
- NAVAL-9: los 2 CP perdidos se suman al coste de la acción declarada, que se cobra igual.
- NAVAL-10: ni corsarios (16.1 habla de «naval squadrons») ni la última escuadra que acompaña a un líder naval.
- NAVAL-12: el texto impreso da la batalla para las guerras de la Fase de Acción y los titulares; CASTLE la abre también para las del Segmento de Guerra de la Fase de Diplomacia.

### Piratería, exploración y Naos

- **PIRACY-1**: los Controles de Navegación se cuentan por las flechas impresas, no por el color de la frontera: dos en 1-A; una en 2-B, 3-B, 3-4, 4-5, 7-8, A-B y 8-B; ninguna en 1-2, 2-3, 5-6 y 7-A (comprobado en la imagen del tablero del repositorio). La tabla está en `exploration.ARROWS`, y el Invierno (18.7, asentamiento más cercano) usa la misma.
- **PIRACY-2**: cada Nao usa su movimiento una vez por movimiento naval, llegue o no, y también con la tirada de Cartografía. Si la página no dice qué Nao tira, el servidor toma una que aún no haya actuado (la de mejor tripulación). Lo que queda marcado es la Nao, no la zona a la que llegó: otra Nao que ya estaba allí se suma sin pagar de nuevo.
- **PIRACY-3, 4 y 5**: una sola comprobación (`_tm_nao_gate`) para todo uso del movimiento de una Nao: entre zonas, desde y hacia un asentamiento, desde y hacia la caja Built Naos, fundar y Cartografía. A un jugador se le exige que la Nao sea suya y esté donde dice, la Fase de Acción (o el impulso de su propio titular), un destino adyacente y 1 CP de movimiento naval en su impulso. Un asentamiento solo es adyacente a su propia zona oceánica. Salir de él a una zona sin explorar tira Terra Incognita. En el Invierno las Naos de un jugador solo se mueven con el panel de 18.7. El moderador sigue libre.
- **PIRACY-6**: una Nao que entra en la caja Built Naos con recursos los entrega en el acto (al Almacén, revelados como en 18.8) y va a la pista de turnos; sin recursos se queda en la caja. Cuesta el movimiento naval.
- **PIRACY-7**: una Nao dañada lleva un recurso (5.2). Si llevaba dos, su jugador elige cuál conserva, tanto tras una piratería sin impactos como cuando la daña un viaje. La carga de una Nao hundida, desmantelada o retirada se descarta con ella; al cambiar de turno se limpia lo que hubiera quedado suelto en las partidas guardadas.
- **PIRACY-8**: ya estaba corregido (primer intento de Vasco da Gama en la zona 4, sin Control de Navegación).
- **PIRACY-11**: piratea una sola potencia (16.4, «the active power»): el musulmán y Francia dicen cuál cuando tienen barcos de dos en la zona (Francia y Cataluña son una fuerza en el Turno 1; España, una sola armada). Solo sus barcos cuentan para los dados y las pérdidas, y solo sus guerras para los dados del objetivo. Si nadie lo dice, el servidor toma la que puede hacerlo con más barcos. Una piratería ya abierta sigue como empezó.
- **PIRACY-12**: los barcos independientes (Ragusa) no defienden a otros contra la piratería.
- **PIRACY-14**: con *Barbary Pirates of Tlemcen* no se piratea donde ya hay un marcador musulmán, ni donde ya hay los de otros dos jugadores; con *Algiers Regency*, sí. Con los dos, cada zona una sola vez, también las oceánicas y en el paso de Algiers Regency del Invierno.
- **PIRACY-15**: ya estaba corregido (la casilla «by hand» solo vale para el moderador o con las reglas sin exigir; los eventos pagan sus CP).
- **PIRACY-16**: una Nao retirada por piratería (16.5, paso 3) sale de la partida: queda en `tm_naos_lost` y no vuelve a la reserva. Si el moderador la devuelve al mapa, deja de contar como perdida al cambiar de turno.
- **PIRACY-17**: el límite de dos Naos cuenta las de zonas oceánicas y asentamientos, y no las de Colón y Vasco da Gama. Sigue siendo un aviso. *Albuquerque* usa el mismo recuento.
- **PIRACY-19**: la exploración de TM-121 y TM-126 suma el +1 de *Maritime Technology*.
- **PIRACY-20**: *School of Sagres* vale solo si se jugó su evento (`tm_sagres_played`), en los viajes y en el menú.

Lecturas adoptadas:

- PIRACY-16: 16.5 («remove the pirating Nao from the game») prevalece como texto específico sobre 17.4.
- PIRACY-7: el reglamento no dice qué pasa con la carga de una Nao hundida o que funda; se descarta.
- Los valores de Piratería de los líderes navales del jugador presentes en la zona se suman aunque sean de su otra potencia (16.4: «any naval leader present»); van a la pista de turnos solo si no queda allí ningún barco suyo.
- *Barbary Pirates of Tlemcen* no cuenta para el límite de tres piraterías por turno, porque no pone marcador.

### Diplomacia, potencias menores y Nápoles

- **MINORS-2, DIPLO-6**: la desactivación (21.4) es una sola función, `minors.deactivate`, para eventos, comprobaciones, acuerdos y la guerra otomano-veneciana. Retira los marcadores del antiguo aliado, desplaza a las unidades ajenas de esas casillas (12.5) y devuelve las unidades de la menor: las terrestres a su casilla natal fortificada más cercana, si no a la no fortificada, si no se eliminan; las escuadras a su puerto natal más cercano o se eliminan.
- **MINORS-3, DIPLO-4**: la activación (21.2) es una sola función, `minors.activate`, también para la intervención. Una potencia en guerra con la menor elige en el panel de eventos si declara gratis la guerra al nuevo aliado; si no la declara (o no puede), sus unidades salen de las casillas que controlaba la menor. Se retiran los marcadores de las potencias que podían haberla activado en esa comprobación, y las marcas de guerra de la columna de la menor.
- **MINORS-4**: al tomar Roma el musulmán se comprueban todas las menores en orden aleatorio, con su influencia a 0 y compitiendo todos, también las ya resueltas ese turno (desde sus casillas iniciales).
- **DIPLO-1, MINORS-5, POWERS-B-7**: ningún acuerdo termina las guerras permanentes: nazaríes y España desde Zahara, España y Norte de África desde Cisneros, y toda potencia cristiana con las musulmanas desde la caída de Roma. Se leen de las marcas de los eventos, así que valen en partidas empezadas.
- **DIPLO-7, MINORS-6, POWERS-A-11**: si Roma cae antes de *Muley Hacén Seizes Zahara*, la carta se ejecuta con todo su efecto.
- **MINORS-7**: ya estaba corregido (el musulmán roba una carta al desactivar el Papado por alianza); ahora hay prueba.
- **MINORS-8**: durante el régimen de Borgia las unidades papales están en guerra también con las menores, salvo Navarra inactiva.
- **MINORS-9**: si el musulmán pierde el Papado en una comprobación, el régimen termina primero (PV, unidades papales a sus casillas natales, casillas devueltas) y después actúa el nuevo aliado.
- **MINORS-11**: *Diplomatic Movements* marca como resuelta la menor que activa, y respeta que Venecia no se alíe con el musulmán durante su guerra.
- **MOVE-20, MINORS-12**: se rechaza la entrada en Canarias de unidades terrestres aragonesas, Fernando, beltranejos y catalanes.
- **MINORS-13, BATTLE-13**: ya estaban corregidos (mover, combatir y asaltar con los guanches en el impulso de la carta).
- **MINORS-14**: con la Amenaza a Roma, el jugador cristiano del impulso abierto mueve y asalta con las unidades terrestres papales dentro de las casillas natales papales; lo que tomen queda para el Papado.
- **MINORS-15, BATTLE-22, MOVE-22, DIPLO-13**: `deck_engine.tm_space_type` y `tm_independent_home` dicen qué es ahora una casilla. Gaeta, Cerignola y Garigliano son simples hasta *Death of Ferrante* (control, dado estratégico, invierno, PV, regreso de líderes, asalto, mapa); las casillas de Nápoles no son independientes para ceder hasta entonces.
- **MINORS-16**: *Death of Ferrante* desplaza también las escuadras y los líderes, y quien rechaza la guerra retira de Nápoles todas sus unidades.
- **DIPLO-3**: la guerra de las dos potencias musulmanas a Navarra es una sola comprobación; quien interviene queda en guerra con ambas.
- **DIPLO-5**: las guerras por evento solo tienen las restricciones de todo momento (no la paz de esta fase, ni los turnos 2 y 3 de Norte de África, ni los tres tratados de Francia).
- **DIPLO-10**: en una guerra por evento contra una potencia musulmana se pregunta al musulmán si incluye a la otra. *Holy War* con las dos ya estaba corregida.
- **DIPLO-11**: ya estaba corregido (Pacheco es de Portugal; Roger, de Francia).
- **DIPLO-12**: el servidor ya respetaba el orden de las declaraciones; ahora la página envía el orden en que se marcan.
- **DIPLO-14**: no se propone ni se confirma un acuerdo por más cartas o recursos de los que tiene quien los entrega (sin contar las cartas Home ni la Bula Papal). Se suman todas las cláusulas del acuerdo.

Lecturas adoptadas:

- «Eligible to activate during this status check»: las potencias de la línea *Activate* que compitieron en esa comprobación; en una alineación directa, toda la línea; en una intervención, la línea menos el declarante.
- La guerra con el Papado se lleva aparte (21.7): los pasos 2 y 5 de 21.2 no la tocan.
- Una potencia que no puede declarar la guerra por las restricciones de todo momento cuenta como que la rechaza.
- El caso especial a) de 9.4 vale para las guerras por evento y las gratuitas de 21.2, no para Zahara ni contra un aliado del declarante (dictamen del 19 de diciembre de 2026).
- *Ottomans Seize Otranto*: la comprobación de Nápoles que pide la propia carta no deshace lo que la carta acaba de poner en Otranto. Las comprobaciones posteriores sí siguen 21.2 y 21.4.
- Tras la caída de Roma, los dos movimientos de influencia del ganador del Papado los hace el musulmán, y solo si queda alguna menor italiana por comprobar.

### Potencias, bodas y guerras exteriores

- **POWERS-A-1**: la guerra permanente entre los nazaríes y España se lee del evento *Muley Hacén Seizes Zahara* (`muley_hacen_zahara`), no de la ficha; vale para partidas empezadas y el moderador no tiene que hacer nada. La pestaña de diplomacia dibuja «At war» aunque nadie girase la ficha.
- **POWERS-A-2**: Arturo no tira en el Turno 4; el resto de la Tabla de Muertes coincide con la impresa.
- **POWERS-A-3**: en el Turno 7 se resuelven primero las bodas y el aislamiento de Francia; las muertes automáticas llegan después, sin dado.
- **POWERS-A-4**: una tirada por boda y turno. Se puede seguir tirando antes de la fase, y la fase no la repite.
- **POWERS-A-5**: en rendición temporal, los beltranejos solo reciben CP de su carta propia jugada como evento.
- **POWERS-A-9 / POWERS-B-13**: la Regencia de Argel desplaza de Argel a todos salvo Norte de África y otomanos; Barbarroja aparece en Argel; Kemal Reis sale del juego, o sigue en la guerra otomano-veneciana hasta que termine.
- **POWERS-A-10 / VICTORY-7**: los nazaríes evacúan a una sola clave norteafricana amiga (Argel incluida tras la Regencia), solo regulares y caballería. Sin clave amiga, las unidades salen de la partida y el levantamiento morisco se resuelve igual.
- **POWERS-A-12**: Manuel I, viudo de Isabel, puede casarse con María.
- **POWERS-A-13**: tras Alcaçovas, los beltranejos repiten un solo asalto, en un solo espacio y solo si el impulso se amplió con un recurso.
- **POWERS-A-15 / POWERS-A-A1**: la rendición abre un formulario para la evacuación y el levantamiento (ya corregido antes de esta tanda).
- **VICTORY-12**: si queda una clave nazarí, la Fase de Victoria espera el formulario antes de registrar los PV y buscar ganador; después hay que pulsar otra vez el fin de turno.
- **POWERS-B-1**: Francia puede firmar el Tratado de Barcelona entregando una carta y un recurso al azar (antes fallaba).
- **POWERS-B-3**: en una guerra exterior en curso no salen unidades ni entran con un movimiento; sí puede sumarse un líder de ejército de la potencia. El moderador queda libre.
- **POWERS-B-4**: hasta la rendición de Cataluña, ningún líder francés salvo Anjou entra en casillas propias catalanas.
- **POWERS-B-5**: con las coronas separadas, Castilla y Aragón solo forman juntas en Italia o Sicilia bajo el Gran Capitán.
- **POWERS-B-6**: en ese periodo, los castellanos solo entran en Italia con *Crown of Aragon*.
- **POWERS-B-8**: *Cardinal Cisneros Regent* desplaza de Orán y Bugía todas las unidades no españolas, también navales y de terceros.
- **POWERS-B-9**: Fernando solo va a Barcelona, o se libera, con la carta TM-118; no cuando Francia firma por su cuenta.
- **POWERS-B-11**: Borgoña y Bretaña terminan cuando no quedan independientes, aunque siga allí la milicia castellana (cartas de Francia, Senlis, Mesta).
- **POWERS-B-12**: los musulmanes vencedores de la guerra otomano-veneciana vuelven a un puerto bereber u Otranto.
- **POWERS-B-14**: si la ronda del propio evento acaba con el ataque de Maximiliano, este acude a la guerra exterior activa.
- **POWERS-B-15**: con Pamplona en manos francesas sin alianza, Foix-Navarra vale nivel 3.

Lecturas adoptadas:

- A-3: «Francia aislada» se concede antes de las muertes automáticas del Turno 7.
- A-5: los recursos que amplían el impulso de otra carta tampoco pagan acciones beltranejas en rendición temporal.
- A-9: «no norteafricanas» se lee al pie de la letra: también se desplaza a los nazaríes.
- B-3: los líderes pueden salir de la carta de guerra; la regla solo retiene a las unidades.
- B-6: quien ya está en Italia puede moverse por ella; pasar de Sicilia a Italia cuenta como entrar.
- B-12: «Berber» se limita a las casillas propias norteafricanas, y Argel desde la Regencia.
- B-14: vale cualquier final en la ronda del evento (derrota, pocas unidades o ciudad tomada), no los de rondas posteriores.
- B-15: cuenta el control francés de Pamplona, sin mirar cómo se obtuvo.

### Construcción, Invierno y moriscos

- **WINTER-1**: ya corregido antes de esta ronda; los regulares otomanos invernan como norteafricanos (20.2). Ahora lo fija una prueba.
- **WINTER-2, WINTER-18**: los moriscos no aparecen en el regreso de unidades (18.5) y se quedan donde están. Solo los de una formación sitiadora van a la casilla fortificada nazarí más cercana, o a otra si no hay ninguna (20.1), con el paso 18.5 del jugador musulmán.
- **WINTER-3**: tras la rendición, las unidades nazaríes que quedan invernan como norteafricanas, en tierra y en el mar (22.1).
- **WINTER-4, VICTORY-3**: tras la rendición, todas las casillas de color nazarí, con Granada, Málaga y Almería, son casillas propias castellanas para construir, reemplazar, invernar, desplegar, disolver milicias, recibir líderes, trazar líneas de comunicación y contar claves. La lectura está en un solo sitio: `deck_engine._tm_homes` y `_TmBoard.homes` / `home_keys`.
- **WINTER-5**: ya corregido antes de esta ronda; no se construye en casillas bereberes antes del Turno 4. Ahora lo fija una prueba.
- **WINTER-6**: el corsario se construye también en los puertos propios nazaríes, con la ficha nazarí (17.3).
- **WINTER-7, VICTORY-4**: una potencia sin ninguna clave propia no construye unidades, terrestres ni navales (tampoco escoltas ni en cartas de Guerra Exterior), hasta recuperar una (2.1, 22.1). El menú dice el motivo. Siguen llegando la milicia de Invierno y las unidades de los eventos. Aragón construye aunque Castilla no pueda.
- **WINTER-8**: la formación única de los franceses en Barcelona y de los portugueses en una clave beltraneja se cuenta solo con sus unidades. No se ha tocado la mitad de Zaragoza y el Gran Capitán.
- **WINTER-10**: esa formación suma los líderes según 5.1 y admite una unidad más si hay caballería; en Atella, L'Aquila y Otranto, el mejor líder más una caballería.
- **WINTER-11**: con los reemplazos, el Norte de África recibe un corsario en Argel si lo controla, se jugó la Regencia y queda una ficha (18.6).
- **WINTER-13**: la milicia de reemplazo es para la potencia sin ninguna clave propia, no para la que las tiene en disturbios, y solo donde cabe según 18.5. París ya se ofrecía.
- **WINTER-14**: solo un líder de ejército que pueda mandar a esa potencia evita la disolución; París es clave propia francesa.
- **WINTER-16, POWERS-A-7**: el recurso de caravana se roba siempre que queden moriscos en el mapa tras la rendición, hayan hecho algo o no.
- **WINTER-17, POWERS-A-6**: tras un levantamiento con éxito, Zahara queda en manos nazaríes (conserva el marcador nazarí, porque sin él sería castellana).
- **WINTER-19**: las escuadras invernan en puertos de su propia potencia mayor: francesas y catalanas por separado, portuguesas y beltranejas por separado; Castilla y Aragón comparten armada.
- **WINTER-20**: los eventos obligatorios se resuelven en el orden impreso, con Boabdil en su lugar en los Turnos 5 y 6.
- **WINTER-21**: las Órdenes Militares tiran justo después de los eventos obligatorios (18.2), y los efectos moriscos se resuelven tras los reemplazos (18.6). Un Invierno ya empezado termina igual: lo que falte se hace, una sola vez, como muy tarde al cerrar el turno.
- **WINTER-22**: los reemplazos de un jugador esperan al Invierno y a su paso 18.5. El moderador puede ponerlos cuando quiera.
- **WINTER-23**: París no admite fortaleza.
- **POWERS-A-8**: tras la rendición, los moriscos solo actúan con los CP de un único recurso (el impulso ha de estar ampliado) y en un solo impulso por turno: mover, controlar, asaltar, reclutar milicia morisca, construir el corsario nazarí o piratear con él. La milicia y el corsario entran en una clave controlada por los nazaríes o en una casilla nazarí que no sea clave y no tenga marcador. Los moriscos toman control solo de casillas propias nazaríes originales.
- **SPRING-15**: antes de la rendición, los regulares moriscos despliegan con los nazaríes, solo a casillas propias nazaríes originales.

Lecturas adoptadas:

- 22.1 («all spaces») prevalece sobre 20.1 («non-key»): las tres claves nazaríes pasan a ser castellanas.
- Zahara vuelve a los nazaríes, como dice 20.1, aunque también sea casilla propia castellana.
- «Their major power» (18.7) es la potencia de la escuadra, no la compañera del mismo jugador.
- El límite del visitante en Barcelona y en las claves beltranejas cuenta solo a los visitantes.
- La prohibición de construir sin clave propia vale también para los beltranejos con su carta natal jugada como evento.
- Un Nao no es una unidad naval a estos efectos (17 enumera «naval units, Naos» por separado): una potencia sin clave propia aún puede construirlos.
- La piratería cuenta como acción morisca solo si el corsario nazarí está sin barcos norteafricanos en la zona marítima. El movimiento naval del corsario no se limita, porque mueve toda la armada.

### Cartas, mano, recursos, Primavera e impulsos

- **CARDS-1**: en TM los descartes y las cartas del nuevo turno se barajan en el mazo ANTES del reparto (6.2). Una partida en curso lo tiene bien desde su próximo Nuevo turno. VQ, IE y PIP también, desde esta misma revisión.
- **CARDS-2**: un recurso naval o de caravana se revela al llegar al Almacén en cualquier fase (6.3, 18.8), también si lo da un evento, un saqueo o un asentamiento tomado: los PV se anotan, las unidades se colocan y «Draw Card» roba en el acto. En Invierno sigue siendo un marcador de +1 carta. Los de CP se quedan en la mano sin nombrarse.
- **CARDS-3**: TM-090 El gobernante cae enfermo deja la administración en 0 este turno y pone un marcador de −1 carta (8.3), que cuenta en el siguiente robo y se retira después. En una partida que ya la había jugado, el marcador se pone al hacer el Nuevo turno.
- **CARDS-4, CARDS-A1, PIRACY-9, PIRACY-10**: ya corregidos antes de esta ronda. El robo al azar compara cartas y recursos (6.3), las cartas propias no cuentan ni se roban, y se pagan de uno en uno. Ahora lo fija una prueba.
- **CARDS-5**: «jugada este turno» (6.2) cuenta también las cartas jugadas en batallas, asedios y combates navales, en los titulares, en el Segmento de Guerra y como Preparativos de guerra. Hay una sola lectura: `deck_engine.tm_played_this_turn`.
- **CARDS-6**: las cartas propias usadas no están en la pila de descartes (6.1): Tanto Monta y las demás recuperaciones no las ofrecen.
- **CARDS-7, WINTER-12**: una unidad de un recurso o de reemplazo hace cambio con las demás fichas y solo se pierde si la reserva no tiene ninguna de ese tipo (17.1, 18.8).
- **SPRING-1**: ya corregido antes de esta ronda. Con la última carta del último jugador activo, sus CP se gastan antes de que acabe la fase, y pasa al terminar su impulso si ya no tiene cartas. Ahora lo fija una prueba, con pases decididos de antemano y con el moderador.
- **SPRING-2**: una carta de respuesta jugada como evento mientras hay un impulso abierto es siempre una interrupción (6.1), también si la juega el siguiente en el orden: ni cierra el impulso ni gasta el suyo. Sin ningún impulso abierto es su propio impulso. Jugada por sus CP es un impulso normal.
- **SPRING-3**: ya corregido antes de esta ronda (el +1 no se aplica a las cartas propias).
- **SPRING-4**: el +1 de la acción repetida al ampliar (11.0) se cobra también en lo que se hace desde el mapa: mover, transportar, asaltar, piratería, asentamientos, viajes de Naos, cartografía y guerras exteriores. El mapa enseña ya el coste con el recargo, y se rechaza si no alcanzan los CP.
- **SPRING-5**: ya corregido antes de esta ronda (beltranejos y Cataluña despliegan).
- **SPRING-6**: un impulso se amplía una sola vez (11.0, 18.8). El segundo recurso se rechaza y no se ofrece; al moderador solo se le avisa.
- **SPRING-7**: la artillería de asedio despliega solo con una unidad de infantería por cada una (5.3), también en los eventos que mueven «con las reglas del Despliegue de primavera» (TM-007, TM-010).
- **SPRING-8**: la artillería cuenta en el límite de cinco unidades por mar (10), aunque no en el de la formación.
- **SPRING-9**: con Gibraltar en manos del jugador musulmán, sus potencias despliegan de Tánger o Ceuta a Gibraltar por una conexión normal, solo de sur a norte (2.4, 20.1).
- **SPRING-10**: solo las escuadras cierran una zona marítima, levantan el bloqueo o van de escolta; los corsarios no (5.4, 10).
- **SPRING-11**: las tropas de una clave asediada no despliegan (15).
- **SPRING-12, SPRING-A1**: ya corregidos antes de esta ronda, con `movecheck.river_open` como única lectura de la regla de Sevilla y Jerez (2.4, 16.8). Ahora lo fijan pruebas.
- **SPRING-13**: quien sale de una casilla con peste en la Primavera tira (13.1): 1–3 elimina la unidad, 1–2 manda al líder a la pista de turnos. Si hay que elegir bajas, el despliegue espera a que su jugador lo diga en el panel de Primavera (`tm_spring.plague`), o a que el moderador lo haga o cierre la fase. La escolta naval también tira.
- **SPRING-14**: las escuadras de Cataluña y de los beltranejos en puerto cierran la zona marítima como las de cualquier otra potencia mayor (3.2, 9.4, 10).
- **SPRING-A2**: ya corregido antes de esta ronda (Francia despliega desde París).
- **BATTLE-23**: en el asalto a Sevilla, las escuadras del Gulf of Cadiz cuentan para el bloqueo solo si el atacante controla Jerez, o si su aliado que lo controla le ha dado paso (16.8). Usa el mismo `river_open`.

Lecturas adoptadas:

- Las cartas pagadas en el Segmento de Guerra cuentan como jugadas («as if they had been played for CP», 9.4), no como jugadas como evento. Lo mismo la carta de apoyo de un titular y el titular del cuarto puesto.
- La ampliación especial de España (Mesta, Canarias) ocupa la única ampliación del impulso.
- Un recurso sin CP que quedó en una mano de una partida en curso hace su efecto al jugarse, sin ampliar el impulso.
- Tras la peste, los supervivientes de un despliegue siguen hasta su destino aunque el líder o la infantería se hayan perdido: la formación era correcta al salir y todos tiran a la vez.
- La artillería cuenta en las cinco unidades por mar: la regla 10 dice «land units» y 5.3 la cuenta entre los tres tipos de unidad terrestre.

Pendiente:

- Los movimientos de TM-007 y TM-010 desde una clave con peste todavía no tiran por la peste (13.1). La auditoría no los nombraba.

### Pendiente tras la auditoría

Resuelto el mismo 25 de diciembre (sección 70), salvo una cosa que queda así a propósito: un recurso de un asentamiento que
el moderador pasa a una mano no se revela, porque su movimiento es una corrección y no debe tener efectos.

## 69. TM: preguntas de la auditoría para la mesa (25 de diciembre)

Se suman a las de la sección 67. Entre paréntesis, lo que hacía CASTLE al escribirlas. Contestadas en la sección 70: 1 a 5,
10 a 12, 15, 16, 18, 21 y 24; en la 71: 6, 7, 9, 14, 17, 20, 27 y 28; en la 72: 8 y 25. Las demás siguen abiertas.

1. CARDS-8: con las guerras de Borgoña y de Bretaña activas, ¿pierde Francia una carta o dos (20.9)? (Una.)
2. CARDS-9: ¿se suman la carta que el musulmán roba por el Papado inactivo y la que roba por tener Roma? (No: una.)
3. DIPLO-8: ¿puede empezar la guerra entre los nazaríes y España antes de *Muley Hacén Seizes Zahara*, por una
   intervención musulmana en Génova (20.1)? (Sí.)
4. DIPLO-9: ¿se puede declarar otra vez la guerra a una menor ya resuelta en ese turno? (No.)
5. MOVE-25: ¿tira por peste quien intercepta desde una casilla con peste? (No.)
6. WINTER-9: ¿hasta dónde llegan las excepciones de líder de 18.5 en las claves de la otra potencia del mismo jugador?
7. POWERS-B-10: en el Tratado de Barcelona, ¿«French control» del Rosellón incluye a Cataluña?
8. BATTLE-24: dos dueños vencidos ante una fortificación, ¿cómo se reparten las cuatro plazas y la casilla de retirada?
   (Elige primero quien va antes en el orden de impulso; lo que queda fuera va a la casilla del primero.)
9. BATTLE-7: ¿se elimina la artillería sobrante también al evitar batalla? (No: se rechaza la elección.)
10. VICTORY-1: un levantamiento morisco, ¿anula también el PV de la propia casilla clave o estratégica (20.1)? (No.)
11. MOVE-15: ¿se rechazan ya los movimientos de unidades asediadas? (Sigue el aviso acordado el 23 de noviembre.)
12. MOVE-9: ¿puede un líder mandar una formación compuesta solo por unidades de otra potencia? (Sí, salvo Fernando por
    su cara roja.)
13. MOVE-17: tras no poder asediar, ¿puede la formación «seguir» por 1 CP a la casilla de la que vino, si no es una
    retirada legal? (Sí.)
14. MOVE-28: ¿qué es «controlled home key» en 12.5? (La fortificada más cercana de la propia potencia.)
15. NAVAL-12: ¿hay combate naval inmediato también si la guerra se declara en la Fase de Diplomacia (9.4)? (Sí.)
16. En un puerto con barcos de varios enemigos, 16.2 (paso 9) retira al atacante tras el primer combate y 16.1 (paso 9)
    le hace combatir con cada uno. (Se sigue 16.2.)
17. ¿Puede el Naval Move gratis de un evento enviar una escolta? (No: siempre 1 CP.)
18. PIRACY-16: una Nao destruida en piratería, ¿sale de la partida (16.5) o vuelve al turno siguiente (17.4)? (Sale.)
19. ¿Se pierde la carga de una Nao que se hunde o que funda un asentamiento? (Sí.)
20. *Barbary Pirates of Tlemcen*: ¿cuenta para el límite de tres piraterías por turno, y pone marcador en el mapa de
    exploración? (Ni lo uno ni lo otro.)
21. ¿Sigue Otranto en manos musulmanas cuando otra potencia gana una comprobación posterior de Nápoles? (No: 21.2.)
22. POWERS-B-14: ¿acude Maximiliano a la guerra también si toma la ciudad en la ronda del evento? (Sí.)
23. POWERS-B-15: ¿vale nivel 3 una Pamplona cedida a Francia y no tomada al asalto? (Sí.)
24. POWERS-A-9: ¿deben salir de Argel también los nazaríes con la Regencia? (Sí: «no norteafricanas».)
25. Un regular morisco en Zahara, ¿produce por sí mismo efectos de Invierno? (No.)
26. Zahara recuperada conserva un marcador nazarí: ¿se puede reclutar allí milicia morisca?
27. WINTER-8: ¿cómo se cuenta el límite en Zaragoza con el Gran Capitán?
28. WINTER-14: ¿protege un líder a más milicias de las que puede mandar, y tira la morisca para disolverse?

## 70. TM: decisiones del dueño (25 de diciembre)

| Asunto | Decisión | Dónde |
|---|---|---|
| CARDS-8 | Francia pierde una carta por cada guerra activa: Borgoña y Bretaña, dos | `deck_engine._tm_card_markers` |
| CARDS-9 | La carta del Papado inactivo y la de Roma se suman | igual |
| MOVE-9 | Un líder solo manda unidades de su potencia; de otra, solo los líderes comunes que nombra 5.1 (y los Beltranejos con Alfonso V, las menores aliadas, los moriscos y otomanos con los musulmanes) | `spring.commands`, `formation_limit` |
| MOVE-15 | Las unidades asediadas no mueven: se rechaza (antes, aviso) | `movecheck.BESIEGED` |
| MOVE-25 | Quien intercepta con éxito desde una casilla con Peste tira 13.1 al salir, por tierra y por mar; si hay que elegir pérdidas, elige su jugador | `engagement._leave_plague` |
| VICTORY-1 | Un levantamiento morisco anula también el PV de su casilla, salvo para los nazaríes | `tm_vp.compute`, `computeVP` del mapa |
| DIPLO-8 | Antes de *Muley Hacén Seizes Zahara*, en una intervención entre los nazaríes y España entra en guerra solo Norte de África. Vale en los dos sentidos: también si interviene España | `diplomacy.before_zahara` |
| DIPLO-9 | Una menor ya resuelta no recibe otra declaración hasta el turno siguiente (como estaba) | |
| POWERS-A-9 | Las unidades nazaríes siguen en Argel con la Regencia | `events._algiers` |
| Otranto | Tomada con la carta, no sigue a Nápoles en sus comprobaciones posteriores | `minors._seized` |
| TM-101 | Los 6 CP son de la potencia mayor que controla casillas de Canarias, juegue quien juegue la carta; si hay varias, elige quien la juega | `events._canary_begin` |
| 15.2 | Las unidades de la otra potencia del jugador se unen al socorro solo con un líder que mande a ambas y que participe | `battle.relief_of`, `_relief_join` |
| NAVAL-12 | El combate naval inmediato vale también para las guerras de la Fase de Diplomacia (como estaba) | |
| PIRACY-16 | La Nao destruida pirateando sale de la partida (como estaba) | |
| Puerto con varios enemigos | No puede darse: 16.1 prohíbe entrar en el puerto de un aliado y ningún enemigo comparte puerto. Nada que cambiar | |

Con ellas se cierran los flecos de la sección 68:

- *Torrential Rains*: tras la carta, ninguna unidad terrestre del jugador pasa de una casilla en el impulso. Las que ya movieron
  se apuntan en `tm_wet`, como `tm_tried` apunta las interceptaciones, y siguen a su pila.
- TM-007 y TM-010 tiran por la Peste de la clave de salida (13.1), con un paso más si hay que elegir pérdidas.
- Con Roma en manos musulmanas, las unidades papales trazan la línea de comunicación hasta cualquier fortificación de un jugador
  cristiano (21.7).
- Una Nao que se queda dañada en el mar en Invierno conserva un solo recurso, el que elija su jugador (5.2).
- El panel de Primavera ofrece a una formación con moriscos solo casillas nazaríes de origen (20.1).

Las partidas guardadas siguen valiendo: `tm_wet` es nuevo y opcional, y un formulario de TM-101 abierto antes del cambio se
cierra como entonces.

## 71. TM: segunda tanda de decisiones del dueño (25 de diciembre)

| Asunto | Decisión | Dónde |
|---|---|---|
| WINTER-14 | Un líder protege de disolverse solo a la milicia que cabe en su formación (5.1), llenada primero con milicia; el resto tira un dado por unidad. Dos líderes suman, y cada uno protege solo a quien puede mandar | `deck_engine._tm_militia_shield`, `_tm_militia_eligible` |
| Moriscos | Su milicia tira para disolverse como cualquier otra, salvo en una clave nazarí. Hasta ahora no tiraba nunca | igual |
| WINTER-9 | Con Fernando o el Gran Capitán, las claves propias de la otra corona son destino de Invierno estén donde estén; igual las francesas para catalanes con Anjou y las nazaríes para norteafricanos con un líder nazarí. El líder va con ellas, o se queda con las que ya están allí | `winter_home.leader_keys` |
| WINTER-8 | En esa clave caben tantas visitantes como una formación de su líder; las de la potencia anfitriona no cuentan | `winter_home._guest_key`, `_counted`, `_cap` |
| MOVE-28 | El dueño de unas unidades desplazadas (12.5) elige entre las casillas fortificadas más cercanas de su potencia y cualquier clave propia controlada; las navales, entre los puertos igual de cercanos | `events.displace`, `ask_displaced`, `placement.py` |
| POWERS-B-17 | España elige adónde vuelve el Gran Capitán de la guerra otomano-veneciana (20.9) | `ov_war.finish` |
| 18.8 | El dueño elige la casilla de las unidades de un recurso entre las de la mejor categoría disponible | `deck_engine._tm_reveal_resource` |
| Disturbios y peste | Ninguna carta ofrece una casilla con Unrest o Plague para añadir unidades. Un levantamiento morisco no cuenta como disturbio para los nazaríes. Si no queda ninguna casilla, el resto de la carta sigue | `events.calm`, `home_spaces` |
| POWERS-B-10 | El Tratado de Barcelona entrega a Aragón solo el Rosellón con marcador francés; Cataluña conserva lo suyo | `events.barcelona_apply` |
| TM-080 | Las tres casas tienen que bajar de verdad: solo se ofrecen las que están por encima del mínimo, y con menos de tres no hay elección ni PV | `events._renaissance_form` |

**Cómo se pregunta.** CASTLE coloca las piezas en el acto, como siempre, y después pregunta a su dueño si las deja o las
lleva a otra casilla permitida. Así no queda ninguna pieza en el aire mientras alguien contesta. Si solo hay un destino,
no pregunta. Cada jugador responde de una vez por todos sus grupos (misma potencia, mismo origen; tierra y mar aparte).
La pregunta va por la cola de los eventos, como las de 9.4 y 21.2, y el juego la espera igual que a ellas.

**Los eventos que nombran la casilla no cambian**: las cuatro milicias de Alhama, los otomanos en Otranto o las Órdenes en
Orán llegan aunque haya disturbios. La prohibición quita casillas de las ofertas, y en esos no hay oferta.

**Lo que ya decía el reglamento.** 6.1: una Home card no se puede elegir cuando un evento hace elegir una carta de la mano, así
que *Kingdom Tribute*, *Diplomatic Movements* y *The Desert* ya no dejan descartarla. BATTLE-7: evitar batalla llevándose
más artillería que infantería se rechaza; la que sobra se queda en el espacio (13.3, 5.3). Escoltar es su propia acción de 1 CP. La piratería de *Barbary Pirates of
Tlemcen* ni cuenta para el límite ni pone marcador.

**Zahara y los moriscos** (69, pregunta 25; resuelta en la 72: se queda así). Es casilla de Castilla y de los nazaríes (2.4), así que su marcador nazarí no
se retira al «recuperar» la casilla: con el texto literal de 20.1, un regular morisco allí daría dos milicias cada Invierno, sin fin.
CASTLE no aplica el efecto.

Las partidas guardadas siguen valiendo: `tm_place_asks` es nueva y opcional, y un formulario abierto antes del cambio se
contesta con sus opciones de entonces. *Italian Renaissance* es la excepción: rechaza una casa que ya está en el mínimo.

## 72. TM: tercera tanda de decisiones del dueño (25 de diciembre)

| Asunto | Decisión | Dónde |
|---|---|---|
| Beltranejos tras Alcaçovas (67, pregunta 5) | Pueden tomar el control de una casilla con cualquier carta: 20.4 solo limita mover, reclutar y asaltar (como estaba) | `impulses.beltranejos_refusal` |
| TM-111 Bencomo (67, pregunta 8) | De los 7 CP, 5 son solo para construir, mover o asaltar con guanches. Los otros 2, y los de un recurso, son libres. No importa el orden | `impulses.guanche_refusal` |
| Dos dueños vencidos ante una fortificación (69, pregunta 8) | Elige primero quien va antes en el orden de impulso, y los que quedan fuera van a su casilla (como estaba) | `battle.py` |
| Regular morisco en Zahara (69, pregunta 25) | No produce los efectos de Invierno de 20.1 (como estaba) | `winter.morisco_effects` |
| Fichas de asentamiento (16.6) | Sin fichas no se funda: se rechaza. España 10, Portugal 12, Francia 4, el musulmán 4 | `founding.COUNTERS`, `counters_left` |

**De dónde salen las fichas.** Del módulo de Vassal 4.1: su carpeta «Settlement» y las 14 partidas iniciales que las colocan
dan los mismos números. La quinta musulmana está aparte, como dice el reglamento: llega con Gibraltar tomado antes de *Muley Hacén
Seizes Zahara* (20.1) o con Ceuta en manos musulmanas (20.2), y ya no se pierde (`tm_fifth_settlement`, clave nueva y opcional).

*Settlement Surrenders* y *Without Previous Declaration* ya no preguntan si quedan fichas: CASTLE las cuenta. Un formulario abierto
antes se contesta como entonces, y un impulso de Bencomo abierto antes sigue sin reserva (`guanche_keep` es del impulso).

## 73. TM: repaso visual y dudas que el reglamento ya contesta (25 de diciembre)

La página se recorrió con partidas reales detenidas en cada fase (Diplomacia, titulares, Primavera, Acción, evento, batalla,
Invierno, partida terminada), a 1440 y 1920 de ancho, en móvil, en oscuro y en español.

**Arreglado**

- En oscuro, la barra «Your move» era crema sobre menta (contraste 1,2 a 1). También suben el botón rojo y la marca «now».
- Con la partida terminada y a la espera del moderador, la barra seguía diciendo «Your move: play a card» y el panel ofrecía
  acciones que el servidor rechaza. Ahora la barra se oculta y el jugador no ve acciones.
- El botón Refresh ocupaba una segunda fila de la cabecera a 1440: queda en su flecha.
- Las acciones del impulso ocupan una línea cada una (antes dos). Los formularios de evento empiezan vacíos («choose…»): antes
  «Seed of an Empire» venía con cinco regulares en Ávila ya elegidos. El aviso de batalla dice dónde y qué se pregunta.
- «Begin siege» solo en el impulso propio; los tableros de potencia, en el orden de impulso y de dos en dos; el pie de página ya
  no dice que CASTLE no arbitra.
- La línea del impulso se partía en columnas; el diario decía «(from in_deck)».

**Dudas de las secciones 67 y 69 que cierra el texto** (CASTLE ya lo hace así)

- 67, 1: los Beltranejos no despliegan en Primavera tras Alcaçovas: 20.4, «may only undertake move, recruit, and assault actions
  when the Beltranejos Home card is played as an event».
- 67, 3: una vez por zona durante el evento: 16.4, «A single zone may only be targeted once during the execution of either event».
- 69, 26: no se recluta milicia morisca en una Zahara con marcador: 20.1, «a Nasrid non-key space with no control marker».

## 74. TM: tercera tanda de respuestas (25 de diciembre)

- **TM-103 y TM-104** (67, 4): como hoy. La 104 deja mover y atacar con guanches, no construirlos, porque su texto no lo dice.
- **Guerra otomano-veneciana** (67, 7): un combate por impulso, como las demás; cuenta el gratuito de jugar la carta
  (`ov_war.fought_now`, `_tm_fw_once`).
- **Pamplona** (69, 23): como hoy. Francia solo llega por asalto (nivel 3) o por la alianza con Navarra (nivel 5).
- **Nao del Turno 2** (67, 6): de la caja a la Zona 1 y de la Zona 1 a la Zona 2. Ya no va directa. Corrige la sección 73.
- **Corsario de Yerba** (67, 15; `games/tm/djerba.py`): quien controla Túnez lo recibe allí y lo usa como suyo (mueve, combate,
  piratea sin estar en guerra, vuelve en Invierno). Si se hunde, vuelve gratis a Túnez al empezar el turno. Si Túnez cambia de manos,
  cambia él también; si queda independiente, vuelve a su caja. El Algiers Regency lo retira. Sus PV cuentan entre los 6 marcadores
  de piratería, no en la pista de corsarios. Se ajusta al guardar la partida, así que vale para las empezadas.
- **Carga** (69, 19): la que se pierde con la Nao va a la pila de recursos descartados (`ocean_piracy.lose_loot`, ya era así).
- **Italian Renaissance** como titular (67, 13b): la carta se roba al ejecutarlo, como hoy.
- De paso: en la piratería, una escuadra prestada no se podía perder (se buscaba con la clase de las propias).

## 75. TM e IE: la mesa rediseñada (26 de diciembre)

Las ocho propuestas aprobadas por el dueño, más lo aprovechable de comparar con Twilight Struggle.

- **Regla visual**: donde el juego tiene ficha o marcador, CASTLE enseña esa ficha, nunca un signo inventado (mapa, botones,
  paneles, mano, cabecera). Un signo solo para lo que no la tiene (asalto, matrimonio, piratería). `counterSrc`, `unitCtrs` en
  `tm-map.js`; con el mapa entero a la vista, las fichas de unidades se agrandan (`--tm-big`, `tm-board.js`).
- **Una cabecera** a cualquier ancho; el menú del sitio queda en ☰. El mapa toma su proporción exacta.
- **Columna lateral con tres partes** (`tm-shell.js`): Now (lo que se pide), Journal, Table (herramientas, relojes, órdenes). Se
  abre Now cuando pasa a tocarte; al acabar no se cambia sola; durante 4 s nada quita la parte que el lector eligió
  (`shellPicked`). En el móvil, las mismas partes en la barra inferior.
- **Mano** fija abajo. **Acciones**: un botón por acción, con su ficha y su coste; los lugares válidos se iluminan en el mapa.
- **Batalla**: los dos bandos, dados y probabilidades antes de decidir. **Invierno**: solo el paso actual.
- **Diario**: un solo panel, sin desplegar el texto de la carta, con el resumen de lo ocurrido desde la última visita.
- **Repetición en el mapa** (`tm-replay.js`): lo ocurrido desde la última visita, o los últimos impulsos, uno a uno.
- **Mientras se espera** (`idleHtml`): el orden de los impulsos, cuántos faltan y lo que se puede dejar decidido (cartas de
  respuesta, de combate, órdenes de batalla, pase anticipado).
- **A quién le toca**: «Your move» en My Games, aviso por push propio y enlace a la siguiente mesa que espera
  (`tests/test_castle_whose_move.py`).
- **IE**: misma cabecera, columna y mano. «Straits and canals» va debajo del mapa salvo que haya una petición que contestar.
- **Pruebas de navegador**: `side(page, parte)` abre la parte antes de mirar en ella; `CASTLE_E2E_ARTIFACTS` separa las capturas.

## 76. TM: la segunda auditoría (26 de diciembre)

219 defectos distintos, repartidos por causas entre siete revisiones; el detalle, las lecturas y las preguntas, en
`CASTLE_TM_AUDITORIA_2.md`. Quedan sin tocar REGC-9, EV1-22, el caso 2 de SEC-8, RULC-7 en tierra y el escenario de 1490 (MAP-12).

- **Mapa** (`tm-board.json`): entra Bayona a Fuenterrabía; salen Málaga a Granada, Ceuta a Badis, Bourges a París, La Coruña a León
  y Atella a Nápoles, comprobados sobre el tablero impreso. Añaza no está fortificada; París sí.
- **Potencias**: otomanas y nazaríes exiliadas cuentan como norteafricanas (20.2, 22.1); los moriscos, nunca en formación con ellas;
  Francia y los beltranejos son aliados mientras lo sean Francia y Portugal (9.2). Una sola prueba de acceso: `engagement.barred`.
- **Disturbios** en el reparto de cartas y en las bonificaciones que piden control (12.4).
- **Titulares**: sin evento posible no hay CP; las cartas salen de la partida solo si su evento ocurrió (`tm_event_happened`).
- **CP para otro jugador** (`impulses.grant_cp`): son una entrada propia del registro, sobre el impulso en curso.
- **Una acción cada vez**: `gameplay._tm_busy_guard`. Toda ruta nueva que gaste CP debe llamarla.
- **Rendición nazarí** en dos tiempos: evacuación y levantamientos, y después la entrega. El turno espera.
- **Paz de Alcaçovas**: acaban los asedios; los sitiadores se retiran y, sin casilla legal, se desplazan (12.5).
- **Secreto**: el titular comprometido no se ve hasta revelarlo; las respuestas llevan la marca `q` de su pregunta; la carta robada
  por piratería (`tm_stolen_cards`, privada) no se juega ese impulso.
- **Solo el moderador** resuelve a mano menores y sucesiones y escribe líneas oficiales del diario.
- **Invierno**: los 6 CP de *Algiers Regency* son un impulso (`kind: "winter"`); el dueño elige las bajas de peste y milicia; el
  líder naval no se queda solo.
- **Página**: lo elegido en un formulario sobrevive a la actualización; un panel nuevo con formulario se añade a `_TM_FORMS`.
- **Partidas en curso**: sin migración. Las claves nuevas son opcionales y las fichas españolas erróneas de Nápoles se reparan solas.

## 77. TM: el Invierno tira solo y lo que se decide por adelantado (26 de diciembre)

- **Dados del Invierno**: la peste y la milicia (18.5) no se piden nunca. CASTLE las tira en cuanto están contestados los eventos
  obligatorios (18.1), y al abrir el panel si alguna quedó debida (`tm_winter_resume`). Al jugador solo se le pregunta de dónde
  salen las bajas cuando hay más de una posibilidad. «Done by hand» es solo del moderador, en la página y en el servidor.
- **Decidir por adelantado** (`tm_plans.py`, clave privada `tm_plans`): declarar guerra o no (9.4), la escolta y el despliegue de
  primavera (10), y la unidad nueva del Invierno (18.6). Solo lo ve su dueño, que puede cancelarlo o cambiarlo.
  - Cuándo: la guerra, desde las negociaciones (entonces solo «ninguna»; las guerras concretas, desde el rescate); la primavera,
    desde los Titulares; la unidad nueva, desde la Fase de Acción (la página la ofrece a quien ya pasó).
  - `tm_plans.run` corre tras cada escritura y usa las mismas comprobaciones y las mismas rutas que una decisión normal.
  - Si ya no es posible, no se hace nada: el plan queda como `dropped` con su motivo y CASTLE vuelve a preguntar. También pregunta
    si entretanto empieza una guerra del jugador, cambia el precio o la peste llega a la clave de salida.
- **Unidad nueva (18.6)**: con un solo lugar y un solo tipo, CASTLE la coloca sin preguntar. Un jugador no puede contestar «ninguna»:
  la regla dice que cada potencia añade una. El moderador sí.
- **Barra**: a quien espera se le ofrece un botón que abre el formulario, y se le recuerda lo que dejó decidido.
- **Partidas en curso**: sin migración; `tm_plans` es opcional.
- **Traducción** (`i18n.js`): un hueco de un patrón ya no toma media etiqueta. En español y chino, la línea del diario «played
  **caravan resource** for 2 CP» dejaba la página en un bucle sin fin.

## 78. TM: las decisiones del responsable del 26 de diciembre

Cierran las preguntas de la segunda auditoría. Donde esta sección y `CASTLE_TM_AUDITORIA_2.md` difieran, vale esta.
Pruebas: `tests/test_tm_rulings_1226.py`.

**Cartas**
- El texto de carta de CASTLE manda. *TM-124* solo en la Fase de Acción, nunca de titular; primero la guerra (con la intervención o
  el aislamiento) y después la influencia.
- Los CP propios de un evento (5 guanches de *TM-019*, 6 navales de *TM-033*) se suman a los 3 generales.
- *TM-123*: un Evento obligatorio no se descarta; si lo son las dos, elige el jugador.
- Un jugador no descarta de su mano por su cuenta; el moderador, sí.
- *Tanto Monta* de titular: la carta recuperada se juega en ese segmento o se guarda.
- *TM-096* y *TM-101*: con dos potencias posibles en un sitio, el jugador dice de cuál es cada unidad (segundo formulario, `q0`…).
- *Witchcraft* contesta también a *Power of the Crown* y a *Arquebusiers* en la Guerra Otomano-Veneciana (pausa `call: "event"`).
- *Alhambra* no refuerza un espacio sitiado. Al repetir, los tres dados que se quitan salen antes de los normales; los de *Maestro
  de la artillería de asedio* siguen impactando con 3 o más.
- *Famine*: las potencias mayores aliadas forman un solo grupo; con tropas del jugador en él pierde 1, si no 2.
- *TM-104* quita también el marcador de control de La Gomera.

**Disturbios**: el espacio no da ningún beneficio a quien lo controla (`_TmBoard.benefits`): saqueo, comercio, caravanas, Canarias,
Ceuta, y la carta extra de Roma.

**Guerras y Papado**
- *Muley Hacén* y la caída de Roma separan a los antiguos aliados que quedan en guerra (12.5). El líder español de Zahara es capturado.
- Alcaçovas: los sitiadores se desplazan siempre (12.5), sin la retirada de 15.3.
- Boabdil, tras la rendición, vuelve a una clave norteafricana que elige el musulmán.
- Segunda conquista musulmana de Roma: se repiten las comprobaciones, sin PV. Con el régimen de Borgia, solo la Bula papal.
- Roma, Rávena y Ancona solo se ceden a una potencia en guerra con el Papado. Borgia va a la primera que siga siendo papal, en ese
  orden; si no queda ninguna, al espacio fortificado más próximo de su nuevo dueño.

**Recursos**
- «De la reserva», sin tipo, es caravana para el musulmán (*TM-074*, *TM-081*).
- Un asentamiento tomado por *TM-093* o *TM-098* no recibe otro recurso hasta el reparto de cartas.
- Nao dañada con dos recursos en la vuelta del Invierno: entrega uno, el que elija su dueño (`tm_cargo_asks`, privada).
- Defecto antiguo corregido: `winter_fleet.apply` guardaba después de las entregas una copia vieja de las variables y borraba los PV y
  las unidades recién entregados; y «Draw Card» robaba en el acto en vez de dar el marcador de +1 carta (18.8).

**Resto**
- Francia: una extensión por impulso, tratados (uno o los dos) **o** un recurso. (Firmar antes de la carta: ya no, sección 82, 5.1.)
- Los nazaríes no reclutan en Zahara ni Sohail con el marcador de levantamiento morisco.
- Un líder devuelto en un acuerdo: su dueño elige el destino al cerrarse.
- Intercepciones en tierra: el dueño ordena sus grupos (acción `first`).
- La carta pagada como rescate solo la ven quien paga, quien cobra y el moderador.
- Muerte de Juan en el turno 4: el reglamento (solo con 1), no la tabla del tablero; el panel de bodas lo advierte.

**Sin cambios**: transporte a Canarias 4 CP y 5 unidades; Francia sin −1 de Carisma; las unidades reclutadas con un titular sí se
despliegan en primavera; Francia puede reforzar París con sus eventos; 2 niveles cedidos en total por jugador (influencia).

**Partidas en curso**: sin migración; las claves nuevas son opcionales.

## 79. La partida en tres ritmos: en directo, lenta y asíncrona (26 de diciembre)

Revisión de la página pensando en quien juega seguido, en quien juega un rato cada noche y en quien vuelve a los tres días.

**Defectos encontrados al revisar**
- El canal en directo anunciaba el cambio en un `savepoint`, antes del `commit`: otra página podía leer la partida vieja y no enterarse
  hasta el sondeo (2 minutos). `live._after_commit` ignora ahora las transacciones anidadas.
- Cada línea del diario enviaba su propia notificación, dentro del comando y con la partida bloqueada.
- Las notificaciones salían con `ttl=0`: un teléfono dormido no las recibía nunca. Ahora esperan tres días.
- En TM e IE muchas decían el nombre interno («[SYSTEM] tm impulse gate»). `push_lines.py` da su frase a lo que importa y calla lo demás.
- Abrir una partida la leía y dibujaba dos veces: pedir el pase del canal contaba como jugada (`_ASIDE` en `castle-api.js`).
- En el teléfono, la hoja de la primavera no se abría sola si su panel llegaba tarde.
- El diario ponía «? no evita la batalla» cuando defendían independientes o una potencia menor.

**Notificaciones** (`push_queue.py`): se anotan durante el comando y salen tras el `commit` desde otro hilo. Una por partida, que
sustituye a la anterior (`tag`). Lo propio (turno, mensaje, acuerdo) suena y sale al segundo y medio; lo ajeno se agrupa, en silencio,
tras 45 s de calma (4 minutos como mucho; 8 s en los juegos sin esperas). No se envía a quien tiene la partida a la vista.
`CASTLE_PUSH=inline` las envía en el acto (pruebas).

**Mis notas y notificaciones** (`castle_player_prefs`, migración 0015; `prefs.py`, `routers/table.py`, `my-table.js`), en los cinco juegos:
notas privadas, qué se notifica (todo, solo lo mío, nada), recordatorio, correo y «estoy fuera hasta». Nadie más, tampoco el moderador
ni un administrador, lee las notas.

**Recordatorios** (`reminders.py`, cada 10 minutos): si la mesa espera a un jugador, a las 24 h (o lo que elija), al triple y a los siete
tantos; tres como mucho; no si está fuera o mirando la partida, ni en esperas de más de 30 días. El correo es opcional. El moderador
puede mandar uno a mano desde los relojes, uno por hora y jugador; nunca por una ventana de respuesta privada, que delataría una carta.
`CASTLE_REMINDERS=off` los apaga. Solo TM e IE saben a quién se espera.

**Quién está** (`live.py`, evento `presence`): un punto verde junto al nombre, y en la barra «en la mesa ahora» o «fuera hasta el 10 de
enero». Una página a la vista sin tocar diez minutos no cuenta como presencia.

**Formularios**
- Invierno, unidades a casa: una línea por formación con lo que propone CASTLE; los números, tras «Cambiar».
- Primavera: «Se queda en casa» por potencia (marcado); los campos salen al quitarlo o al desplegar desde el mapa; el botón dice lo que hará.
- Bandeja de dados: para qué fue la tirada, una vez, y sus dados.
- La presencia se ve también en la tabla de jugadores, en los cinco juegos.
- Lo que el lector despliega a mano sigue desplegado cuando la jugada de otro redibuja su panel (`_foldPut` en `castle-app.js`).

## 80. Probabilidades de un combate antes de comprometerse (26 de diciembre)

Al estilo de los porcentajes de realineamiento de los juegos de guerra fría en línea: quien va a atacar ve lo que se juega antes de pulsar.

**El cálculo** (`games/tm/odds.py`, puro, sin dados ni azar): probabilidades exactas, por enumeración, con las funciones del motor
(`battle.forces`, `side_dice`, `charge_dice`, `hits`, `assault.attacker_dice`, `defender_dice`, `naval.fight_dice`, `loss_plan`), de modo
que una regla que cambie en el motor cambia aquí. Por bando: dados, impactos y pérdidas esperados (nunca más que las unidades que hay), y
la probabilidad de ganar con la regla real de cada combate: batalla y combate naval, el empate es del defensor; asalto, al atacante
le hace falta un impacto al menos, que no quede nadie dentro y conservar una unidad (salvo ¡Traición!). Con Ataque por sorpresa el bando que recibe primero pierde las unidades que menos le cuestan.
Si alguien puede cargar, van también las cifras con carga; con sitiados que pueden salir, las cifras si se quedan dentro; contra varias
flotas, una tras otra.

**Por dónde sale**: `GET /tm/move-targets` añade `fight.odds` a cada destino con batalla o combate naval; `GET /tm/odds` da las del combate
en curso, o las de un asalto aún sin empezar (`space`, `picks`, `dismount`, `card`), solo con piezas propias. No escriben nada. Usan solo lo
que está en el mapa y las cartas de combate ya declaradas: ni manos ni órdenes privadas, y dan lo mismo a todos.

**En la página** (`tm-odds.js`): en la confirmación de un movimiento contra el enemigo, en la ventana del asalto (cambia con la formación y
con lo que se desmonta) y en el panel de batalla hasta que se tiran los dados. En el mapa, el destino dice «Ganas el 62% de las veces», y la
lista de destinos lleva el mismo número. Una línea dice siempre lo que no se cuenta: cartas por jugar, intercepción, evitar la batalla. En
el teléfono el panel de batalla pliega la tabla de impactos y pérdidas.

**Partidas en curso**: sin migración ni claves nuevas.

**Ideas para más adelante**: en `CASTLE_ROADMAP.md`, desde el 30 de diciembre.

## 81. Confirmar, pantalla completa, animaciones, repetición y sonido (26 de diciembre)

Cinco peticiones del dueño del proyecto. Todo es de la página salvo la lectura de la repetición; ninguna partida en curso necesita cambios.

**Un paso para confirmar** (`confirm-step.js`; «Confirmar mis decisiones», en Mi mesa). Tres modos: antes de cada decisión, solo ante lo que no se
puede deshacer (el de fábrica) o nunca. Toda escritura del cliente está clasificada (`confirm.test.js` falla si aparece una sin clasificar) y pasa por
una puerta en `castle-api.js` (`setGate`). Un formulario enviado cuenta ya como deliberado. La pregunta sale junto al clic, dice qué se va a hacer, y un
doble clic no vale como sí.

**Pantalla completa** (`table-full.js`). El mapa a toda la ventana, con las cartas y el panel de decisiones encima. Se configura: cartas al pie, al
lado u ocultas; panel que se abre cuando toca, siempre o a mano; a qué lado; mapa debajo o junto a lo demás; abrir siempre así. Teclas C, P, M y Esc.
Los demás tableros se eligen en la barra. TM e IE.

**Las jugadas de los demás, en movimiento** (`play-anim.js`). La carta, las fichas oficiales de un sitio a otro, los dados y el resultado, con un letrero
que lo dice. Salen de las líneas del diario que el lector ya ve (`beatsOf`, pura, con sus pruebas), así que no enseñan nada nuevo ni piden nada al
servidor. Al abrir la partida, la última jugada de otro desde la última visita; con la página abierta, cada cosa según llega. Nunca las propias. Un clic
en el mapa la termina, ⏭ pasa a lo siguiente, y la velocidad (o no mostrarlas) se guarda en el navegador. No interrumpe a quien está moviendo o decidiendo.
Con «reducir movimiento» en el sistema, las fichas aparecen en su destino. «Desde tu última visita» y «Los últimos impulsos» (`tm-replay.js`) también se mueven, y ahora
los tiene IE.

**Repetición de una partida terminada** (`castle/film.py`, `game-film.js`, `GET /games/{id}/replay`). TM e IE, jugada a jugada, en su propio mapa, con el
diario, la carta, los dados, los PV y todas las manos a la vista. Hasta que la partida está cerrada, y mientras su final espera al moderador, el servidor
la niega a todos. Los estados salen de las recetas de deshacer, andadas hacia atrás en memoria desde el final y comprobadas en cada instantánea; por eso
TM e IE conservan sus recetas al terminar (unos 7 MB por partida de TM). Donde faltan, va de instantánea en instantánea y lo dice. Lo que el moderador
deshizo no se cuenta como jugada. No escribe nada.

**Sonido** (`sound.js`, `sound-cues.js`, `sound-ui.js`, `static/audio/`). Encendido de fábrica (el responsable, 29 de diciembre; antes apagado), y quien lo apagó lo conserva apagado; el navegador no deja sonar nada hasta el primer clic; botón 🔇/🔊 en la cabecera, con dos canales (música y
efectos), cada uno con su interruptor y su volumen. Las listas de partidas tienen las piezas comunes; cada turno de TM e IE alterna la suya con ellas; batalla,
Invierno, Diplomacia y Gran Guerra tienen la suya, y al confirmarse un final suenan enteras las tomas de la del vencedor, también para quien abre después una partida terminada. Los efectos salen de las líneas nuevas del diario: solo
la de más peso de las que llegan juntas, nada al abrir ni por lo antiguo. Con varias pestañas suena la que se usa. Los efectos son grabaciones CC0 (`CREDITS.md`).
Para añadir música: `python3 scripts/audio/prep.py music CARPETA` y guardar `static/audio`.

**Sin comprobar**: los efectos no los ha escuchado nadie; el sonido y las animaciones, en teléfonos reales y Safari.

## 82. TM: las decisiones del responsable del 27 de diciembre

Contestan las preguntas de la tercera auditoría (`CASTLE_TM_AUDITORIA_3.md`). Prevalecen sobre lo que digan las secciones 60 a 81 y los
documentos de las auditorías; cada punto nombra lo que sustituye. Las decisiones de reglas, cartas y tablero, para el autor del juego,
están en `faq/TM_FAQ_es.md`; el PDF sale de `scripts/faq/build.js`.

### Guerra, relaciones, retiradas y desplazamientos

- **1.2 (ORAMOVE-12)**: una unidad solo entra en un espacio enemigo, ataca, asedia, asalta o desembarca para combatir si su propia potencia está en guerra (o puede atacar allí, 9.4). Un líder de la otra potencia del jugador presta el mando, no la guerra. Si la formación lleva unidades en paz con el enemigo de ese espacio, el movimiento se rechaza y se dice qué potencia está en paz; el mapa lo avisa antes de pulsar. Las unidades en paz que ya están allí no cuentan entre los sitiadores, no entran en el asalto (tampoco en el inmediato de una carta) y, si están dentro de la fortaleza, no se unen a la fuerza de socorro. La prueba es una sola: `engagement.at_peace`, sobre `engagement.war_powers`. Sustituye la lectura «basta con que una de las potencias esté en guerra» en movimiento, asedios y asaltos.
- **1.3 (ORAMOVE-13, ORAACT-1)**: donde 9.4 o la tregua de Gibraltar dejan que dos potencias se ataquen sin guerra, las dos son enemigas allí para todo, en los dos sentidos: cierran la retirada, evitar batalla y la línea de comunicación; impiden reclutar en la plaza sitiada y tomar el control desde el espacio de al lado. Lo que sigue siendo de un solo sentido es quién puede atacar (`enemy(..., limited=True)`). Completa el punto de `engagement.enemy` del bloque B de la tercera auditoría.
- **2.1 (FIXPOW-2)**: una Intervención desplaza solo si la guerra entre el ganador y quien declaró es nueva. Dos potencias que ya estaban en guerra conservan sus asedios y sus unidades donde están.
- **2.2 (FIXPOW-12)**: en el periodo obligatorio de Alcaçovas, si el ganador y quien declaró son Portugal y España, solo se ofrece Aislamiento, con el motivo, tanto en el Segmento de Guerra como tras una declaración gratuita de una carta. El servidor rechaza la Intervención, también en una pregunta abierta antes del cambio.
- **2.3 (FIXPOW-7)**: revisadas todas las paces. Barcelona, los acuerdos y Alcaçovas desplazan a los sitiadores (12.5), nunca la retirada de 15.3. Senlis no termina ninguna guerra entre potencias mayores, y con un Papa nuevo ya se desplazaba a los cristianos de los espacios papales. Sin cambios.
- **2.4 (ORAWIN-2)**: al rendirse los nazaríes, los beltranejos o los catalanes (22.1), las unidades y líderes de sus aliados, y los de la otra potencia del jugador, dejan los espacios que cambian de manos (12.5), haya guerra o no. No se mueven los que están donde el nuevo dueño es su propio jugador, ni los moriscos. El diario dice quién va adónde. Donde hay varios destinos legales, elige su dueño.
- **3.1 (FIXLAND-7)**: un líder enemigo solo en un espacio sin fortificar no lo cierra a una retirada, a evitar batalla ni al asedio roto: el grupo entra y lo captura (13.1), y el diario lo anota. En un espacio fortificado sí lo cierra. La línea de comunicación no cambia (12.1).
- **3.2 (ORAWAR-3)**: un grupo mixto se retira solo a un espacio legal para todas las potencias a las que les quedan unidades en él (14.1 y 15.3), también vacío. Si parte puede meterse en la fortaleza, se ofrecen los espacios legales para alguna, se dice a cuál está cerrado cada uno y el servidor comprueba a los que quedan fuera. Con varios dueños, si el espacio elegido por el primero no sirve al final a todos, se vuelve a preguntar. Si ninguno sirve a todos, los de fuera se eliminan. Sustituye la regla anterior, por la que, a falta de otro, valía un espacio abierto solo a parte del grupo.
- **3.4 (ORASPR-5b)**: el marcador de Levantamiento Morisco es Descontento para todos menos nazaríes y moriscos, también para el Norte de África. Ya era así.
- **4.4 (FIXCP-2)**: la guerra al Papado (21.7) se declara solo en el impulso propio, antes de empezarlo (cerrado el anterior) o durante él, sin combate ni pregunta abiertos. Ni mientras el anterior sigue abierto ni con los CP que un evento dé en el impulso de otro. El moderador conserva lo que podía.
- **FIXPOW-5 (p. 44)**: tras la rendición, los moriscos y los nazaríes exiliados comparten formación si *Boabdil* va en ella; los moriscos nunca con norteafricanos ni otomanos. Sustituye el «nunca en formación con ellas» de la sección 76 para los exiliados.
- **ORASPR-3, ORASPR-7**: sin cambios: valen el despliegue de la potencia dueña del espacio de salida, y la armada única de Castilla y Aragón, como quedó en el bloque B.

**Lecturas tomadas**

- El Papado se trata al pie de la letra: tiene sus propias guerras (21.7). Una formación con unidades papales no ataca a una potencia que solo está en guerra con el aliado del Papado; en Roma, Rávena y Ancona cuenta el frente papal. En defensa no cambia nada (9.2).
- En una retirada, las unidades papales que deben eliminarse al salir de sus espacios (21.7) no cierran el espacio a las demás.
- Un asedio registrado antes del cambio sigue con las potencias que tenía; solo el asalto pide que estén en guerra. Un movimiento o una batalla ya abiertos terminan con las reglas con que empezaron.

### Impulso, cartas, mar e Invierno

- **1.1 (ORAACT-A2)**: los límites de exploración y fundación se rechazan a los jugadores; antes solo se avisaba. Son: las zonas cerradas hasta *Overseas Voyages* (16.7), los límites de los turnos 1 y 2, no más de dos naos en el mapa de exploración, un asentamiento por zona e impulso (16.6), los espacios propios de Portugal antes que los grises, y las prohibiciones de Alcaçovas y Tordesillas. Son `exploration.limit_problem` y `founding.found(enforce=True)`. El mapa solo ilumina los destinos que valen (`/tm/move-targets` responde también por las naos) y el panel del asentamiento solo ofrece las naos que pueden fundar, con el motivo de las demás (`GET /tm/found-settlement`). El moderador, y una mesa con las reglas sin exigir, siguen pudiendo con aviso. Sustituye todo lo que en 16.1, 16.6 y 16.7 era solo un aviso.
- **1.4 (ORAACT-6)**: un recurso se juega cuando la carta ya no tiene CP. El jugador puede renunciar a los que quedan: `POST /tm/impulse/give-up`, con el número que ha visto; si ya es otro, 409. No se deshace, y el diario lo dice (`tm_cp_given_up`). Los CP cedidos no cuentan como acción para el +1 de 11.0. La página pone el motivo y el botón en el recurso, en «End impulse», en los tratados de Francia y en la ampliación de España. Un impulso ya ampliado en una partida guardada, con CP de la carta, sigue como estaba.
- **5.1 (FIXCP-3)**: en la fase de acción Francia firma Barcelona o Senlis solo en su propio impulso, tras jugar la carta y gastar sus CP o renunciar a ellos. Nunca antes de la carta, tras pasar ni en el impulso de otro. Los dos tratados caben en la misma ampliación. Anunciarlos en la fase de Diplomacia, y Barcelona (c) en el despliegue de Primavera, siguen igual (21.7). Las otras ampliaciones (el líder español a las Canarias, la tirada de la Mesta) siguen la misma regla. Sustituye «Firmar antes de la carta cuenta para ese impulso» (78). Una firma anterior guardada en una partida empezada sigue contando.
- **5.4 (CARDS-13)**: el jugador en turno que juega como evento una carta de respuesta antes de empezar su impulso elige: «como mi impulso» (es la carta del impulso) o «como respuesta» (después juega otra carta y no puede pasar mientras tenga una que pueda jugar). Vale para TM-049, TM-053, TM-061 y los asaltos inmediatos de TM-052 y TM-055. Sin elegir, el servidor lo pide (`tm_as`). Las acciones gratis que dé la respuesta se pueden hacer antes de jugar esa otra carta. Tras su carta, dentro del impulso, es una respuesta, como antes. Sustituye «sin impulso abierto es su propio impulso» (SPRING-2).
- **3.3 (FIXSEA-9)**: el desgaste del regreso (18.5) es un solo cálculo para todas las unidades del jugador que hacen el mismo camino, también de potencias distintas, redondeado hacia arriba una vez. El dueño elige cuáles; si no, las más baratas. Un plan de Invierno guardado con la cuenta anterior se ajusta. Sustituye la cuenta por pila.
- **4.1 (ORAVP-4)**: Tui (TM-107), mientras es clave y la tienen los beltranejos, cuenta entre los marcadores cuadrados de Portugal para la victoria automática, salvo con Descontento o Peste.
- **4.2 (ORAACT-5)**: controlar una casilla simple y controlar una estratégica son dos acciones distintas para el +1 de 11.0. En una partida guardada, un control anterior sin esa distinción cuenta para las dos.
- **4.3 (Cartografía, 16.6)**: +1, una sola vez, con una escuadra propia de escolta en cualquier zona oceánica. Sustituye «en la misma zona».
- **5.3 (ORAWIN-6)**: con *City State Rebels* (TM-069) el jugador musulmán elige qué regular morisco se mueve, juegue quien juegue la carta. Es el mismo formulario del evento, dirigido a él. Sustituye «elige quien juega la carta».
- **6.1**: *Cavalry Pursuit* (TM-050, primera opción) se ofrece al ganar la batalla de una guerra extranjera con caballería propia viva y enemigos restantes. Sustituye «sin retirada no hay a quién perseguir».
- **6.2**: *Mercenary Militias* (TM-061) puede poner sus milicias en una carta de guerra extranjera donde haya unidades del jugador, hasta el límite de esa carta, en la ventana de la batalla y como evento.
- **6.3 (FIXEV-13)**: TM-096 y TM-101 ofrecen artillería aragonesa donde Aragón puede tener un regular (por ejemplo, Sevilla). Si es la única potencia que la construye allí, no se pregunta de quién es.
- **6.4 (RUL78-8)**: la elección entre dos potencias vale también para Portugal con los beltranejos y Francia con los catalanes, con unidades terrestres y en las casillas propias de la segunda. En las Canarias (TM-101) no cambia nada, porque ninguna es casilla propia de ellos.
- **7.1 (RUL78-9)**: el recurso sin tipo de TM-108 (segunda opción) es de caravana para el musulmán. El de TM-119 es naval para todos.
- **7.2 (RUL78-11)**: ninguna carta coloca una unidad nazarí en Zahara o Sohail con el marcador de levantamiento morisco (`events.calm`), tampoco TM-061 ni TM-096. Los regulares moriscos sí. Amplía el punto de la 78 sobre reclutar allí.
- **TM-012 ampliada con un recurso**: no poner marcador de piratería vale solo para los 8 CP de la carta. La piratería pagada con los CP del recurso lo pone, y el menú lo dice.
- **ORAWAR-6**: cuando dos aliados podrían dar el regular o la caballería que falta para «al menos la mitad» (14, paso 8), un dado decide a quién se pregunta el último, que es quien queda obligado si los otros no lo dan. No hay dado si lo que tiene cada uno ya lo decide. Completa la regla del bloque C de la tercera auditoría.

### Planes, final de la partida, asientos y deshacer

**Decidir por adelantado (5.2, FIXCP-4)**
- Un plan solo existe dentro de su propia fase. Las declaraciones de guerra (9.4), durante el segmento de guerra, mientras declaran los demás: ni en las negociaciones ni en los rescates. La escolta y el despliegue (10), cuando los eventos titulares de esa Primavera ya están resueltos. Las unidades nuevas (18.6), durante ese Invierno. Antes de la fase la página no lo ofrece y el servidor lo rechaza. El pase decidido en la Fase de Acción sigue igual, y los motivos por los que se vuelve a preguntar también. **Sustituye** en la sección 77 lo que permitía decidir antes: «no declaro» durante las negociaciones, la Primavera desde los Titulares y las unidades del Invierno desde la Fase de Acción.
- Partidas en curso: un plan guardado por la versión anterior no se cumple. Se pregunta al jugador con normalidad y solo él ve por qué. Esto incluye los que se hicieron ya dentro de su fase, porque el estado guardado no los distingue: quien lo tuviera decide otra vez.

**El final confirmado es definitivo (7.4, NOV-8, PAGEB-9; TM e IE)**
- Confirmado el final, la partida no se reabre nunca. En TM, el servidor rechaza «Revert» también al moderador (409) y el botón desaparece. En IE no había forma de reabrirla; una prueba lo fija. Antes de confirmar, el moderador puede revertir la victoria, corregir el mapa o deshacer la decisión que terminó la partida. **Sustituye** el aviso de NOV-8 que añadió la tercera auditoría.
- Vale para toda partida cerrada, también la que terminó sin moderador y por eso sin confirmación.

**Cambio de jugador en un asiento**
- **FIXCP-10**: al cambiar el titular de un asiento se borran las decisiones privadas del que se va: el pase decidido, los planes, las órdenes de batalla y los ajustes de las ventanas de cartas. El nuevo empieza con los valores por omisión. La línea del diario guarda en `old_user_id` a quien se va.
- **UNDO-5**: en todos los juegos, deshacer más allá de un cambio de jugador o del nombramiento de un moderador conserva quién ocupa hoy cada asiento. Esas líneas del diario no se tachan y el diálogo lo dice. Completa las secciones 4.2 y 7.3 de `CASTLE_DESHACER_DISENO.md`.
- **UNDO-7**: al deshacer se borran los planes y los pases decididos después del punto al que se vuelve. Los anteriores, si siguen vivos, se conservan. Los ajustes de ventanas y las órdenes de batalla se conservan como están hoy. **Sustituye** en la sección 7.3 de `CASTLE_DESHACER_DISENO.md` que `tm_pass_plan` y `tm_plans` se conserven siempre.

**Fin del turno (FLOW-A10)**
- Cuando solo falta terminar el turno, la barra dice a los cuatro que cualquier jugador puede hacerlo y ofrece el botón. Nadie recibe un aviso. Ya lo hizo PAGEA-6; ahora una prueba lo fija en el servidor.

**Lecturas tomadas**
- Las órdenes de batalla son ajustes, no planes: el deshacer no las borra, el cambio de asiento sí.
- El deshacer del propio jugador (su última acción) no toca los planes de los demás.

### Probabilidades de un combate

- **7.3. Probabilidades de un combate en TM: todos los resultados posibles, no solo quién gana los dados.** CASTLE enseña ahora una fila por cada forma en que puede acabar el espacio (como la vista previa de un realineamiento en TS), con su barra y su porcentaje; los porcentajes suman 100 y va primero lo mejor para el atacante. Ejemplos: «Tomas Baza», «Baza bajo asedio; el defensor puede meterse dentro o retirarse», «El defensor es eliminado, pero debes retirarte», «Ganas los dados pero debes retirarte» (21.8, o si no superas en número a los de dentro, 14.1), «Pierdes los dados, pero el asedio se rompe» (15.2), «El asedio se rompe: debes irte» (15.3). El color dice a quién favorece la consecuencia para el atacante (mejor, peor, ni una cosa ni otra), no quién sacó más impactos; arriba va la suma de las tres. Bajo la fila: adónde se retira, qué líderes caen (o pueden caer) capturados y si no hay retirada legal. Al abrir una fila salen las unidades que quedan a cada lado tras los dados, con su porcentaje; las líneas de menos del 1% van juntas, y las filas de menos del 0,5%, si hay más de una, en «Cualquier otra cosa».
- **De dónde salen.** Cada combinación de pérdidas se juega hasta el final con el mismo código del combate (batalla campal, asalto, combate naval, recuento de asedios) sobre una copia en memoria del mapa: no se tira, no se guarda y no se anota nada, y no se miran manos ni órdenes privadas. Donde un jugador elegirá (dentro o retirarse) se juegan las dos opciones y la fila dice que es una elección. Donde alguien elige sus pérdidas, se cuenta cuántas unidades quedan, no cuáles.
- **Dónde se ve.** Batalla campal, asalto (también inmediato), combate naval, socorro (15.2), transporte naval (16.3), Peste antes de la batalla (13.1), Ataque por sorpresa y, nuevo, antes de librar una guerra exterior (20.9), que además pregunta con el diálogo de «no se puede deshacer» en lugar del aviso del navegador. En un movimiento, la tabla completa se calcula al elegir el destino; la lista y el rótulo del mapa siguen dando un solo número, que ahora dice lo que es: ganar los dados. En el panel de combate, en un teléfono, las filas van plegadas bajo la suma.
- **Lo que se conserva.** La tabla de dados e impactos esperados (plegada), una línea por carga de caballería (cómo cambia lo mejor y lo peor) y la lista de lo que no se cuenta.
- **Sustituye** en la sección 80 («Probabilidades de un combate antes de comprometerse», 26 de diciembre) lo que se enseña: el número grande «gana el X%» y el aviso suelto de 21.8. El cálculo exacto de los dados de esa sección (`odds.py`) sigue; las consecuencias las añade `outcomes.py`. `GET /tm/odds` acepta además `from`, `to` y `picks` (un movimiento aún sin hacer) y el espacio de una guerra exterior.

## 83. TM: cartas en español del autor, vocabulario y mando prestado en la intercepción (27 de diciembre de 2026)

**Las cartas natales en español (1 a 12)**
- El autor entregó las cartas 1 a 12 corregidas para la segunda edición. En español, CASTLE enseña esa imagen (`img/tm-cards/es`) y ese texto, literal, en lugar de la traducción anterior. En inglés y en chino no cambia nada. `tmCardPic` (tm-board.js) elige la imagen; al llegar más cartas basta añadirlas y subir `TM_CARDS_ES`.
- Cotejo con el inglés: una sola diferencia que cambia el juego. La carta 1 dice en español «(controlados y no asediados)» y en inglés no pone condición. Se jugaba ya como dice el español, así que el código no cambia. En las cinco cartas con dos textos ingleses distintos (4, 6, 7, 9 y 12), el español coincide con el más reciente, el que usa CASTLE.

**Vocabulario en español (decisión del dueño)**
- *Home* es «natal» en todo: carta, clave, casilla y puerto natal. *CP* es «PA» (puntos de acción). Las cartas del autor dicen «carta del reino», «espacio nacional» y «ciudad principal»: su texto se deja como está.

**Mando prestado en la intercepción (13.2, 5.1)**
- Un líder cuya potencia está en paz puede mandar la intercepción de unidades de la otra potencia del mismo jugador, si puede mandar a ambas, llevando solo unidades de la potencia que está en guerra. Es la misma regla que al mover (sección 82, 1.2). No va solo y las unidades en paz no se ofrecen. `engagement.lent_leaders`.

## 84. TM: respuestas del autor a la FAQ (27 de diciembre de 2026)

El autor contestó 20 respuestas de la FAQ (versión 1.2). Tres cambian lo que hacía CASTLE y sustituyen a decisiones anteriores:

- **4.5 (sustituye a la 3.2 de la sección 82 y a ORAWAR-3): retirada de una pila de varias potencias (14.1, 15.3).** Si hay un espacio válido para todas, solo se ofrecen esos. Si no hay ninguno, se ofrecen los válidos para alguna: entran las unidades de esa potencia y las de las demás se eliminan. Sus líderes se capturan, como en 14.1 cuando no hay espacio legal (lectura nuestra, el autor solo habla de unidades). Vale para la batalla perdida, el asedio roto, la fuerza de socorro y la vuelta de una formación. `engagement.where_some_may`, `closed_to`, `shut_out`; el diario lo dice con `shut_out` y `shut_powers`.
- **6.2 (sustituye a PIRACY-16): la Nao destruida mientras piratea** va a la Pista de Turnos y vuelve a la reserva el turno siguiente (17.4), con su botín perdido. En las partidas en curso, las Naos que habían salido para siempre (`tm_naos_lost`) vuelven a la reserva al empezar el turno siguiente.
- **6.6 (sustituye a la 4.3 de la sección 82): el más 1 de Cartografía por una escolta** exige que la escuadra esté en la Zona Oceánica que se cartografía.

Dos decisiones más del mismo día:

- **2.7: Francia firma un solo tratado por impulso** (Barcelona o Senlis). Sustituye a la 8.1 del 26 de diciembre, que admitía los dos. Un impulso en curso que ya tuviera los dos se queda como está.
- **1.4: en las quince cartas con dos textos en inglés vale el que aplica CASTLE**, el más reciente, salvo que el texto español corregido por el autor diga otra cosa. Ese texto solo existe para las cartas 1 a 12 y no contradice a ninguna, así que nada cambia. No sirven como referencia las cartas españolas antiguas, anteriores a la publicación.

- **13.2: pregunta retirada** (decisión del dueño): una formación que no puede sitiar vuelve gratis al espacio del que vino (13.4, con los límites de 14.1 que ya se aplicaban), así que nadie paga por volver. CASTLE no cambia.

Las demás respuestas del autor confirman lo que ya se hacía. La FAQ pasa a la versión 1.3.

## 85. IE: los eventos de las cartas y las ventanas de respuesta (27 de diciembre de 2026)

CASTLE resuelve ahora los eventos de las cartas de IE y pregunta las cartas de respuesta y de combate en su momento, en privado. El detalle técnico y las lecturas están en `CASTLE_IE_REGLAS_DISENO.md`, «Los eventos y las respuestas»; las dudas, en `CASTLE_IE_PREGUNTAS_MESA.md`, 121 a 144.

- **Para el jugador.** Se juega la carta y CASTLE tira, mueve marcadores, da los PA y pregunta solo lo que la carta deja elegir. El menú y la mano no ofrecen nada más mientras el evento está abierto. Los PA de un evento valen únicamente para lo que dice la carta.
- **Las cartas de respuesta.** La mesa lee que se esperan posibles respuestas, nunca de quién ni a qué. Cada jugador elige: que se le pregunte solo cuando tiene una carta que responde (por omisión), siempre (así una pausa no delata nada) o nunca. Puede además callar una carta por el turno o para siempre.
- **El moderador** ve a quién se espera, puede cerrar una ventana, y terminar un evento a mano. El mapa y el mazo siguen siendo suyos sin límites.
- **Estados Unidos e Italia en la Gran Guerra.** Quien lleva sus impulsos (15.4.1, 26.3) tiene ya sus opciones en el menú y mueve sus unidades en el mapa. Antes el servidor lo admitía y la página no lo ofrecía.
- **Declarar la guerra con la Tensión Mundial en 3 o más** se rehúsa a los jugadores también con los PA de un evento (12.17.1). Si la declara el moderador y la Tensión llega a 5, la guerra espera a la tirada de Crisis (pregunta 144).
- **Las partidas en juego no cambian.** Son dos interruptores, `events` y `responses`, que traen las partidas nuevas y que el moderador puede encender en una ya empezada (panel de impulsos, ajustes). El cambio vale desde la carta siguiente.

## 86. TM: las 131 cartas en español y el vocabulario del autor (28 de diciembre de 2026)

- **Imágenes.** Las cartas 1 a 12 son las del autor, sin cambios. Las 13 a 131 las compone `scripts/tm/cards_i18n/` con la traducción de CASTLE, sobre la ilustración de cada carta; están en `frontend/castle/static/img/tm-cards/es/`. Cuando llegue el texto oficial del autor se cambia el archivo de textos y se vuelven a generar.
- **La página en español** enseña siempre la carta en español: mano, diario, ventanas, repetición. En los demás idiomas, la inglesa.
- **Vocabulario**, solo en TM: espacio (no casilla), revueltas (no disturbios), evento cabecera (no titular), PA (no CP), carta natal. Está en `scripts/i18n/GLOSSARY.md`. Los demás juegos conservan el suyo.

## 87. TM: la cuarta auditoría y las decisiones del responsable (28 de diciembre de 2026)

La auditoría encontró 102 defectos distintos (1 alto, 17 medios, 84 bajos) y 20 casos dudosos. Lo que CASTLE hace ahora, causa por causa, está en `CASTLE_TM_AUDITORIA_4.md`. Pruebas: `test_tm_audit4_*.py` y `test_tm_rulings_1228.py`.

**Decidido por el responsable**

- **CORB-4**: una alianza entre España y los nazaríes suspende el combate en Gibraltar. **RBD-7**: conservar Gibraltar no evita la rendición nazarí.
- **RBA-2**: un jugador puede cederse espacios y milicias entre sus dos potencias, con las condiciones y límites de 9.1. Cartas y recursos no, porque la mano es la misma.
- **RBC-1, 16.8**: piratear Sevilla sin Jerez abierta se rechaza. El permiso se pide a quien tenga Jerez, sea o no aliado, y él decide.
- **RBC-6**: la nao de Colón o de Vasco da Gama que vuelve a casa con su botín sale del juego. La pregunta y el diario lo dicen.
- **CORC-7**: la Alhambra de Granada se pregunta la primera tras la tirada, al jugador musulmán, solo si la tiene, si el defensor es nazarí y si hay impactos (paso `a_alhambra`). Después vienen Liderazgo y Maestro de la artillería de asedio (`a_after`).
- **FAQA-3**: si una carta cambia los dados, quien ya había pasado vuelve a ser preguntado cuando tiene una carta que sirve, y la Alhambra también. Sacrificar un líder no cambia los dados: sus impactos quedan fijos aunque la tirada se repita.
- **CORA-6**: los PA de *Strategic Foresight* se amplían solo con un recurso. No dan paso a un tratado ni a la guerra al Papado.
- **CORE-3**: *Bencomo* con Acentejo tomado no da nada, como estaba.
- **CORE-8**: los PV de *Rise of Universities* (TM-088) y *Lorenzo the Magnificent* (TM-082) se cobran cada vez que se juegan.
- **CORE-10**: *Mediterranean Trade Control* (TM-021) da la tirada a España y a Portugal si se cumplen las dos condiciones.
- **CORE-14**: *Ransom* (TM-087) devuelve al líder solo a un espacio natal fortificado y controlado de su propia potencia. Sin ninguno, a la pista de turnos.

**Resuelto por el texto impreso**

- **CORB-6**: en un despliegue mixto, cada unidad se juzga por las guerras de su propia potencia. **FAQB-3**: «clave amiga» incluye la de un aliado (2.2).
- **RBB-3**: unos barcos no evitan batalla ni se retiran a un puerto en revueltas (12.4). **RBA-1**: se puede prestar la última escuadra de un líder naval, y él va a la pista de turnos (5.1). **RBC-5**: la escuadra perdida por la peste va a la pista de turnos (17.3).
- **CORC-5**: el límite de una guerra exterior frena también a la milicia que cambia de bando (20.9).
- **FAQA-4**: al evitar batalla, la artillería sobrante se puede dejar atrás (13.3, 5.3). Corrige la sección 71.
- **TM-053**: «otra pila» puede ser la segunda del mismo espacio. Corrige la sección 60.
- **5.4 de la sección 82**: TM-058 y TM-060 no entran en su lista, porque se juegan antes del impulso de otro.
- **MOD-2**: los cambios de los ajustes de reglas se anotan en el diario.
- La FAQ, versión 1.4, recoge todo esto y corrige las respuestas que señalaba la auditoría.

**Partidas en juego.** Cargan y siguen. Una ventana `a_after` guardada con la Alhambra pendiente se contesta todavía. No hay campos nuevos obligatorios; la migración 0016 solo crea la tabla de respuestas guardadas.

**El bloque de cartas en momentos especiales** (pruebas en `test_tm_rulings_1228b.py`, `test_tm_audit4_c.py` y `test_tm_audit2_d.py`)

- **TM-074 y TM-097 como evento cabecera**: se pueden elegir, pero su evento no se produce. La ventana de elección lo avisa en cuanto se seleccionan.
- **TM-080 como evento cabecera**: la carta robada, los 2 PA y el impulso nuevo ocurren dentro del segmento, con cualquier carta de la mano que no sea un recurso (`impulses.headline_takes`). La elección de Francia llega al cerrar el segmento (`events.headline_renaissance_due`).
- **TM-055 y TM-052, asalto inmediato**: son cartas de respuesta. Su asalto no cuenta para el límite de uno por espacio e impulso, ni lo gasta. El responsable lo decidió para TM-055; TM-052 sigue la misma razón.
- **Formación de un asalto que inicia un tercero**: la elige el sitiador. CASTLE pregunta (paso `a_formation`) solo si las unidades sitiadoras no son una sola formación. Las preferencias que mande quien juega la carta no cuentan.

**Lo que quedó por decidir** ese día está resuelto en la sección 89, salvo las cartas 103 y 104, que se consultan al autor.

## 88. Cartas legibles y Boarding and Capture antes del combate (28 de diciembre de 2026)

Un jugador con poca vista no podía leer las cartas. Todo lo que sigue se guarda en el navegador de cada jugador y no toca las partidas.

- **Cartas como texto** (`card-text.js`): botón «Aa» en la carta abierta, o Mesa → «Leer las cartas». Tres modos: imagen, letra grande y letra muy grande. En texto, la fila de la mano muestra los nombres, la carta abierta y el recuadro al pasar el ratón muestran el texto en el idioma del jugador, y solo se desplaza el texto, nunca la página. Vale para todos los juegos; los que no tienen imágenes solo cambian de tamaño.
- **Tamaño de la mano** (TM e IE): botones − y + en la barra de la mano, o arrastrar su borde superior. De 0,8 a 2,6 veces. La carta abierta y la del ratón crecen con ella hasta 1,8 veces. El mapa se ajusta a lo que queda.
- **Cartas de TM en chino**: las 131, en `img/tm-cards/zh`, con el mismo generador que las españolas (`scripts/tm/cards_i18n/build.py zh`) y el texto del diccionario chino, sin revisar aún por un hablante nativo. Si cambia un texto, una prueba señala qué imagen quedó vieja (`made_zh.json`).
- **Imagen en otro idioma**: si la carta impresa no está en el idioma de la página (las de IE, en español y en chino), su texto traducido sale al lado de la imagen.
- **Boarding and Capture (TM-049)**: condición nueva en la gestión de cartas de respuesta, «justo antes de un combate naval (y en ningún otro momento)». Es la parte `fight` de una regla de `windows.py`: descarta las pausas entre acciones (paso `i_board`) y deja la de antes del combate (`n_board`).
- El valor de las cartas de TM e IE se escribe en CP (PA en español), no en «ops».
- **El moderador en la vista de un jugador** (TM e IE) ve los botones que vería ese jugador en ese momento. Cada carta abierta tiene además «Moderador: todos los botones», para corregir algo a mano; el servidor sigue sin ponerle límites. Con las reglas sin exigir, todos los botones, como antes.

Pruebas: `tm-page.test.js` y `test_tm_rulings_1228b.py`, `test_tm_hand_options.py`, `test_ie_hand_options.py` y `test_tm_card_images_i18n.py`.

## 89. Las últimas preguntas de la cuarta auditoría (28 de diciembre de 2026, por la noche)

Respuestas del responsable. Pruebas en `test_owner_rulings_1228c.py` y en `tm-page.test.js`.

- **Partida terminada y confirmada** (MOD-3, CORA-9), en todos los juegos: nada cambia ya, tampoco para su moderador. Queda abierto el chat, los ajustes personales y lo que un administrador hace con la mesa misma: cambiarle el nombre, borrarla, restaurarla o sacar una copia. Un administrador tampoco toca lo que hay sobre ella. Lo impone `commands._refuse_once_over` (409) antes de llegar a ninguna ruta. En la página, `CastleAPI.readOnly` vale `'over'` y la clase `over-ro` quita los controles. Las manos, los mazos y la repetición se siguen viendo.
- **Mesa sin moderador cuyo creador desapareció**: solo un administrador (o el propio creador, si vuelve) nombra moderador. Se retira la norma de que lo hiciera el primer jugador en orden de impulso.
- **TM-119**: cada éxito da, a elección del musulmán, el recurso de un asentamiento del objetivo en esa zona, un recurso naval de la reserva, o la eliminación de un asentamiento de allí sin recurso, también el que lo acaba de perder. Corrige el dictamen del 4 de diciembre (siempre de la reserva). Una elección guardada con las opciones de antes se contesta igual.
- **TM-124 como evento cabecera**: se puede elegir, con aviso, y no se produce, como TM-074 y TM-097. Corrige el dictamen del 26 de diciembre, que la rechazaba.
- **TM-103 y TM-104**: se pregunta al autor si vale la regla 21.8 (construir y mover guanches con las cuatro cartas) o el texto de cada carta. Mientras tanto, lo de cada carta.
- **VQ en producción**: no se sube nada; el fallo de la lectura de la mano no es crítico allí.

**La ficha de Foix-Navarra (20.7; una mesa, 29 de diciembre).** Sigue sola a Navarra: casilla 5 («Political») si es aliada de Francia, 3 («Military») si Francia controla Pamplona sin alianza, y la primera en los demás casos. Antes el nivel se calculaba bien para el robo de cartas, pero la ficha solo la movía el moderador a mano. La página la dibuja donde corresponde (`tm-map.js`, `shownMarkers`), así que las partidas en curso y la repetición quedan bien sin tocar lo guardado.

**El movimiento de una carta jugada como evento cabecera (10; una mesa, 29 de diciembre).** España quiso hacer en el mapa el movimiento de *Crown of Aragon* antes de ejecutar su evento cabecera, y el rechazo hablaba de fases sin decir qué faltaba. Ahora:

- El rechazo dice lo que va primero (`gameplay._tm_not_the_phase`): esperar a que se revelen, jugar el propio, esperar a los anteriores o contestar el evento ya abierto. La página lleva a ese botón (`showFirst`).
- Con el evento abierto, un clic en un espacio que el evento pide lo ofrece en el anillo (`eventRadial`), y la elección siguiente sigue en el mapa (`evFlowOn`). Vale para todos los eventos que piden espacios. «Details» abre la ficha del espacio como siempre, y el moderador no ve cambio alguno.
- Las unidades de TM-007 y TM-010, y las que pierden por la peste, se eligen con − y + por clase (`count` en el campo). Un evento abierto antes del cambio conserva sus casillas.

Pruebas: `test_tm_headline_move_1229.py` y «The Crown of Aragon» en `tm-page.test.js`.

**Isabel viajó sola (TM-007 y TM-010; una mesa, 1 de enero de 2027).** España quería llevar a Isabel y a todas sus tropas de Valladolid a Sevilla. La carta lo permite (formación española, castellanos incluidos) y el servidor lo hacía bien, pero el formulario se abría con todas las unidades a cero, aceptaba sin avisar que un líder fuera solo, y la pregunta del destino no decía quién iba. Ahora:

- El paso de las unidades se abre con el mejor líder y todas las que pueden ir con él, hasta el límite de la formación (5.1) y lo que permiten partir las fichas (`events._evmove_preset`; cada campo lleva su `preset`). El jugador quita lo que no quiera.
- Una línea dice en cada momento quién va y quién se queda, y avisa en rojo si un líder iría solo. Ir solo sigue siendo legal.
- El paso del destino encabeza con «Leaving Valladolid: …», y la confirmación repite quién, de dónde y adónde. Los pasos anteriores ya no dicen «This cannot be undone», porque tienen el botón «← Back»; volver conserva lo elegido.
- Los demás jugadores no ven quién va, ni lo propuesto, hasta que el movimiento se hace (`schemas.tm_event_for`).
- Un formulario abierto antes del cambio sigue valiendo como estaba.

El deshacer del moderador tuvo su parte: véase `CASTLE_DESHACER_DISENO.md`, 15.

**Los eventos cabecera se ejecutan solos (10; el responsable, 29 de diciembre).** La regla dice «Then execute your selected event»: el botón «Play your Headline» no ofrecía nada que decidir. Ahora cada evento se ejecuta cuando llega su puesto, al final de la misma escritura (`headlines.run`, desde `derived.refresh`). Sigue esperando lo que sí es una decisión: los puntos de Admin del segundo puesto, el marcador de influencia del cuarto, una pregunta abierta y una carta que el moderador haya movido.

- Vale para los turnos que se revelen desde ahora (`extra_state["auto"]`). Un turno ya revelado conserva el botón, y también una mesa con las reglas sin exigir, que hace los eventos a mano.
- Si una ejecución falla, no se bloquea nada: el botón sigue ahí. Una página abierta de antes que lo pulse no repite el evento ni recibe un error.
- La nota que se podía escribir junto al botón desaparece: para eso está el chat.
- Un caso congelado cambia, a propósito: `tm_full_4turns` (se ejecutan en la orden que los revela). El bot de `tm_audit.py` contesta ahora las retiradas de asedios y puertos.

**Lo que una mesa de IE no encontraba (29 de diciembre).** Comentarios de un jugador en una partida sin la secuencia de juego. Ahora:

- **El diario va entero de lo más nuevo a lo más viejo**, también dentro de cada impulso o fase (TM e IE). Antes los bloques iban así, pero las líneas de cada uno al revés: sin secuencia toda la fase es un solo bloque, y lo último quedaba al fondo, lejos del cuadro de mensajes y dados.
- **La pila de descartes se abre desde la mano** (TM e IE), no solo desde la pestaña «Table», cuyo desplegable ahora la nombra.
- **La pestaña «Now» de una partida de IE sin secuencia** ya no sale vacía: el turno, quién sigue y quién ha pasado, por qué CASTLE no dice de quién es el impulso y cómo se activa. Si le toca proponer en la Diplomacia, la página se abre ahí y la pestaña lleva su aviso.
- **La barra de la mano no tapa el mapa de IE**: el mapa toma el alto que queda, como el de TM. En una ventana baja se encoge el mapa, no la mano.

Prueba: «ie_events: a game without the sequence of play» en `smoke.test.js`. No cambia nada guardado.
- **Un móvil apaisado** (su foto): la fila de pestañas de IE se pegaba a 42 px del borde y flotaba sobre el mapa. Con la pantalla baja y tumbada (hasta 520 px de alto), en IE y en TM, la barra de abajo pasa al costado, la cabecera es una sola línea, las pestañas se van con la página y las hojas (Now, Hand, Journal, Table) se abren junto al mapa, a toda la altura. La pantalla completa conserva sus propias normas.

**Refugiarse, evitar la batalla o combatir, en un solo panel (13.3, 13.4; una mesa, 30 de diciembre).** Cuatro catalanes en Barcelona, y el jugador francés no encontraba cómo entrar en la fortificación: esa pregunta venía después, tras el botón «Stay and fight». Ahora:

- Si en el espacio hay cuatro unidades o menos y puede refugiarlas quien contesta, el panel de evitar la batalla ofrece las tres salidas: intentarlo, refugiarse dentro o combatir fuera. Elegir la segunda o la tercera contesta de una vez las dos preguntas (`engagement.answer`, paso `avoid`), y manda sobre una orden dada antes.
- El intento no cierra el refugio: si falla, o si solo se va una parte, se pregunta por él a los que quedan, y el panel lo dice.
- Con más de cuatro unidades, el panel dice que solo caben cuatro, y que lo pueden hacer los que queden si una parte se va antes. Si otra potencia aún tiene que contestar, el botón es «Do not avoid the battle».
- `engagement.refuge` lo calcula al enviar la partida (`schemas._scrub_game_variables`): no se guarda nada, y vale para una pregunta abierta antes del cambio.

Pruebas: `test_rules_tm_engagement.py` y «the walls» en `tm-page.test.js`.

**El impulso de un evento cabecera termina solo (10; una mesa, 30 de diciembre).** España había gastado sus 2 PA en dos movimientos y la secuencia seguía esperando el botón de terminar. El evento cabecera no se puede prolongar («this event can never be extended»), así que no quedaba nada que decidir. El cierre ya existía, pero solo lo llamaban el menú de acciones y la respuesta a un evento, no un movimiento en el mapa ni el final de una batalla. Ahora:

- `headlines.run` lo comprueba al final de cada escritura: sin PA, sin movimientos gratis, sin carta nueva que jugar y sin pregunta ni batalla abierta, el impulso se cierra y se ejecuta el puesto siguiente. Una partida que ya esperaba el botón sigue con la primera escritura.
- El botón queda para renunciar a lo que falte por gastar.
- **Un Movimiento Naval no se cierra a medias** (`naval.may_join`): con 0 PA, los demás barcos y Naos de esa armada aún pueden moverse en él sin más PA (16.1). Antes, si el último PA se gastaba en un Movimiento Naval desde el menú, el impulso se cerraba antes de mover los barcos. La página lo dice junto al botón.
- Con las reglas sin exigir no cambia: esa mesa hace los eventos a mano.

Pruebas: `test_tm_headline_move_1229.py` y «The Crown of Aragon» en `tm-page.test.js`.

**Encender la secuencia de IE en mitad de una fase de acción (una mesa en el turno 3, 30 de diciembre).** Se puede mientras nadie haya pasado, y conviene hacerlo al terminar una vuelta, después del otomano: el primer impulso es siempre el de Alemania (4.3). Antes, la secuencia empezaba sin saber nada de ese turno, y una Cadena de PA ya hecha no se podía gastar. Ahora `sequence_db._so_far` recoge las cadenas (12.14), quién ha industrializado (12.13) y las cartas jugadas, de los tableros de los jugadores y del diario. El mapa y las manos no cambian. Prueba: `test_ie_impulses.py`.

## 90. El Invierno es simultáneo y el diario se copia (30 de diciembre de 2026)

**Asedios en Invierno (TM, 18.5).** Todas las unidades vuelven a casa a la vez, así que mientras el Invierno está
en curso ningún asedio se recuenta ni se rompe a medias, y a nadie se le pide la retirada de 15.3. Antes, las
unidades de España que volvían a Gibraltar "rompían" su asedio, y la pregunta al Musulmán dejaba sin poder enviar
su Invierno a los demás. Al cerrar el turno acaban todos los asedios salvo los de las Canarias, L'Aquila y Atella
(21.7) y Otranto (20.2), y los que siguen se recuentan entonces. Una partida que estuviera ya parada en esa
pregunta sigue sola. Código: `sieges.in_winter`, `sieges.suspend`; pruebas: `tests/test_tm_winter_sieges.py`.

**Copiar el diario (TM e IE).** Botón "Copiar" en la barra del diario (lo que está abierto, el turno o todo, con el
nivel de detalle elegido) y en el buscador del diario completo (las líneas que pasan los filtros). Copia texto
limpio en el idioma de quien lee. Mientras hay texto del diario seleccionado, el diario no se vuelve a dibujar:
antes cada jugada de otro borraba la selección. Código: `static/js/journal-copy.js`.

**IE, las preguntas 145 a 194 releídas contra el reglamento.** Quedan tres para la mesa. Seis lecturas no seguían la letra y se corrigieron: las trincheras
sin límite de marcadores (4.2.1), México y Canadá ocupados sin unidad (15.3, `gw["us_held"]`), el marcador de operación naval conjunta de quien no mueve
(15.2.2), el paso de ejército del Militarismo con los límites de antes (20.1, `militarism.limits`), el realineamiento de la CSA (IE-032) y Rapid Deployment
hacia barcos enemigos (33.2). Los combates navales de apertura (15.1) se libran también en la Gran Guerra (`war_extra.gw_opening`). El detalle está en
`CASTLE_IE_PREGUNTAS_MESA.md`. Una partida en curso no cambia nada de lo guardado: lo nuevo vale desde la acción siguiente.

**TM, socorro con dos potencias (preguntas de la mesa del 30 de diciembre).** Comprobado que CASTLE ya lo hace así, con pruebas nuevas
(`test_tm_rulings_dec25.py`): sin un líder común, solo salen las unidades sitiadas de la potencia que socorre. Con él, en cualquiera de las dos pilas, salen
las de ambas, si la suya está en guerra con el sitiador. Está en el FAQ para el autor (1.7), por confirmar.

## 91. Los acuerdos de Diplomacia, a la vista (TM e IE, 2 de enero de 2027)

Una mesa creía que lo pactado solo se podía anunciar: los acuerdos que CASTLE ejecuta (9.1, 9.2) estaban en un desplegable
cerrado, debajo de un cuadro de texto que no obligaba a nada.

- **Sin cuadro de texto y sin desplegable.** El jugador elige con quién (ya no sale primero «consigo mismo») y ve todos los tipos
  de acuerdo como botones. Los que ahora no son posibles salen apagados. Lo que no obliga a nadie se escribe como mensaje en el diario.
- **Lo elegido va con la propuesta** aunque no se pulse «Añadir al acuerdo», que sirve para juntar varios. Junto al botón de enviar
  se lee lo que CASTLE hará cuando el otro acepte; sin nada elegido no se puede enviar.
- **El moderador puede ejecutar un acuerdo contado solo de palabra**: «Añadir acuerdo» lleva los mismos botones, entre dos jugadores
  cualesquiera y en cualquier ronda, con las mismas comprobaciones, y se hace al instante (`mod-add` con `terms`,
  `tm-deal-options?frm=`).
- **En IE** solo obligan los robos de cartas pactados (11.1), así que el panel es eso: con quién, cuántas doy y cuántas recibo, y qué
  pasará si acepta. El moderador también puede añadir uno mientras dure la fase.
- Las propuestas ya enviadas en partidas en curso no cambian.
- El servidor de las pruebas de navegador (SQLite) atiende las escrituras de una en una, como hace el bloqueo de la partida en
  PostgreSQL. Sin eso, dos escrituras a la vez dejaban a veces una decisión que no se podía deshacer, y la prueba fallaba.

Pruebas: `test_rules_tm_deals.py`, `test_ie_card_deals.py` y «a deal» en `tm-page.test.js`.
