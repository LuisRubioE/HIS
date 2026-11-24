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
