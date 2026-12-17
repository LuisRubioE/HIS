# CASTLE Fase 1: reproducir las partidas y aislar las reglas

Documento de diseño. Estado: **propuesta, revisada** (orden de fases, marco común para todos los juegos, partidas en curso y visibilidad). Base: `develop` en `9399636` (Fase 0 completa). Continúa `docs/CASTLE_FASE0_DISENO.md`.

## 1. Objetivo

La Fase 0 graba cada partida: comandos, tiradas, huellas del estado y fotos. La Fase 1 usa esa grabación para dos fines, por este orden:

1. **Reproducir.** Volver a ejecutar la historia de una partida real y comprobar, comando a comando, que se llega exactamente al mismo estado. Es la herramienta que mide si CASTLE es determinista, que convierte cada partida jugada en una prueba de regresión y que protege cualquier refactorización posterior.
2. **Aislar las reglas, fase a fase del turno, con un marco común a todos los juegos.** Separar las reglas del almacenamiento: funciones que reciben un estado y devuelven otro, sin tocar la base de datos. Tanto Monta hace de piloto, pero el marco sirve para todos los juegos de CASTLE y para los que lleguen. Es el primer paso real hacia hacer cumplir las reglas.

Lo que la Fase 1 **no** hace: no hace cumplir ninguna regla nueva, no cambia lo que ve el jugador y no cambia dónde se guardan los datos.

## 2. Por qué en este orden

Separar las reglas sin un reproductor es operar a ciegas: no hay forma de demostrar que el código nuevo hace lo mismo que el viejo. Con el reproductor, cada paso de la separación se valida contra todas las partidas reales grabadas hasta ese día. Por eso el reproductor va primero, y necesita historia grabada.

Las partidas reales se juegan en **producción**; en staging hay muy pocas (alguna con jugadores reales, con fines de prueba, y las de los bots). Así que el reproductor se puede construir y probar con staging, pero **la mayor parte de los casos de prueba vendrá de producción, cuando la Fase 0 llegue allí**.

## 3. Lo que hay hoy (verificado en el código)

| Hecho | Consecuencia para la Fase 1 |
|---|---|
| Cada comando guarda su verbo, ruta, argumentos, actor, tiradas, filas creadas y huellas | Base del reproductor |
| Los argumentos de más de 4 KB se guardan como huella (`$digest`), no enteros | Un comando así no se puede volver a ejecutar tal cual. Para las ediciones libres hay `effect`; para el resto, hay que medir si ocurre (sección 5.6) |
| **El motor lee el diario para decidir** en tres sitios: `_tm_resolve_count` (TM), `_pip_event_fired_this_turn` (PIP) y `_ottoman_can_intercept` (VQ) | El diario es estado, pero la huella lo excluye y las fotos no lo guardan. Hay que resolverlo (sección 6) |
| Los módulos más recientes de TM (`tm_spring.py`, `tm_diplomacy.py`, `tm_espionage.py`) ya tienen su propio estado en `game_variables` y casi no consultan la base | Son el mejor punto de partida para separar reglas (sección 7) |
| `tm_spring.py`: 744 líneas, 1 consulta, ningún dado | La parte más fácil de separar cuando llegue la Primavera |
| El Invierno de TM vive en `deck_engine.py` (9 900 líneas) | Se deja para después |
| 39 usos de `datetime.now` en el motor, casi todos para marcar horas (`played_at`, `drawn_at`) | Excluidos de la huella. Hay que confirmar que ninguno decide nada |

## 4. Decisiones de diseño

| # | Decisión | Motivo |
|---|---|---|
| E1 | El reproductor **vuelve a ejecutar las peticiones reales** contra una base temporal, a través de la propia aplicación, con la grabación activa | Reproduce exactamente el camino del jugador (endpoint, motor, registrador), sin reescribir nada para la ocasión. La huella que calcula la copia se compara con la grabada |
| E2 | La base temporal se construye desde la **foto `genesis`** de la partida, más el catálogo de cartas, la semilla, usuarios mínimos y el diario hasta ese punto | La foto ya contiene todas las filas de la partida, salvo marcas de tiempo, nombre y diario |
| E3 | Las ediciones libres se reproducen enviando el **resultado ya fusionado** (aplicando `effect`), sin `base` | La fusión a tres vías depende de lo que tenía el cliente; el resultado no. Los vigilantes del mapa (victoria automática, tratados) se siguen ejecutando |
| E4 | Las filas que crea cada comando reciben en la copia **los mismos identificadores que tuvieron en el original** (están en `created_rows`) | En producción, los identificadores se intercalan con los de otras partidas. Traducirlos no basta, porque `game_variables` también guarda identificadores de cartas; dando los mismos, la comparación es exacta sin traducir nada. (Cambiado al implementar: el diseño inicial proponía traducir) |
| E5 | Dos modos: **fidelidad** (con el código del commit grabado en `env.code`) y **regresión** (con el código actual) | Fidelidad mide si CASTLE es determinista. Regresión responde si el código de hoy sigue jugando igual las partidas de ayer, y señala qué cambió cuando se corrige una regla a propósito |
| E6 | Las partidas grabadas se convierten en **casos de prueba congelados**, ejecutados por la integración continua | Cada partida jugada protege el código a partir de entonces |
| E7 | Las reglas se separan **sin cambiar el almacenamiento**: un adaptador lee de la base un estado en memoria y otro escribe el resultado | Mover los datos a un único documento JSONB es una decisión aparte y arriesgada; se puede tomar más adelante con el reproductor ya funcionando |
| E8 | La unidad de trabajo es **la fase del turno**, en el orden en que se juega: Diplomacia, Primavera, Acción, Invierno | Es como piensan los jugadores y el reglamento, y cada fase tiene un principio y un final claros donde comparar el estado |
| E8b | **Todo lo que comparten los juegos va a un marco común** (`castle/games/common/`); cada juego aporta solo lo suyo (`castle/games/<juego>/`). La secuencia de fases de cada juego se declara en su entrada del registro de tipos de juego | Es la decisión D10 de la Fase 0 llevada a las reglas: un juego nuevo añade su secuencia y sus fases, no reescribe el mecanismo |
| E8c | En cada fase, **primero la parte común** (por ejemplo, la diplomacia que usan todos los juegos), **luego TM como piloto**, luego PIP e IE | Lo común beneficia a todos los juegos a la vez, y el piloto de TM valida el marco antes de extenderlo |
| E9 | Lo que el motor lee del diario pasa a **estado explícito** | El diario debe volver a ser solo narración |

## 5. El reproductor

### 5.1 Uso

```bash
cd backend
# Fidelidad: ¿es determinista CASTLE en esta partida?
python -m app.castle.replay GAME_ID --source $DATABASE_URL --scratch postgresql://.../replay
# Desde un caso congelado (sin acceso a la base de origen)
python -m app.castle.replay --case tests/replay_cases/tm_0001.json --scratch sqlite:///replay.db
```

### 5.2 Construir la base temporal

1. Crear el esquema desde los modelos (como hacen las pruebas) y marcarlo en la revisión de Alembic del commit que se reproduce.
2. Copiar el **catálogo** de cartas del tipo de juego, con sus identificadores, y comprobar que su huella coincide con `env.catalog` del primer comando. Si no coincide, el catálogo cambió y se avisa.
3. Crear **usuarios mínimos** con los identificadores que usa la partida (jugadores y actores), sin datos personales.
4. Insertar las filas de la **foto `genesis`** con sus identificadores, y un nombre de partida de relleno.
5. Copiar la **semilla** (`castle_game_rng`) y dejar el contador en la posición de la foto.
6. Copiar el **diario** hasta el punto de la foto (sección 6).

### 5.3 Volver a ejecutar

Para cada comando grabado, en orden:

- `kind = setup`: la creación. Si la foto `genesis` es la de después de crear (`command_seq = 1`), se salta.
- `free_edit`: `PATCH /variables` con los valores que resultan de aplicar `effect` a las claves cambiadas, más `vp` y `hand_sizes` si estaban en los argumentos.
- `system`: se llama a la función del sistema correspondiente (por ejemplo, la reparación de cartas huérfanas).
- Cualquier otro: la misma petición (método, ruta, consulta y cuerpo), con un token del mismo actor y los identificadores traducidos (E4).

Antes de cada comando se comprueba que la copia está en el estado de partida grabado (`hash_before`). Después, se compara su huella con `hash_after`. En la primera diferencia, el reproductor se detiene y muestra qué partes del estado difieren (jugadores, cartas, cada clave de `game_variables`...), gracias a la huella por partes que cada comando guarda desde la Fase 1 (`hash_parts`). Si el estado ya era distinto antes del comando y la cadena estaba rota, lo dice: la partida se modificó por fuera del registro y ese cambio no se puede reproducir.

### 5.4 Resultado

Por comando: `OK`, `DIVERGE` (con el detalle) o `NO REPRODUCIBLE` (con la causa, por ejemplo argumentos resumidos en una huella). Al final, un resumen por partida. El código de salida es distinto de cero si algo diverge, para la integración continua.

### 5.5 Casos congelados

Un caso es un fichero con la foto `genesis`, los comandos, la semilla, el catálogo y el diario inicial. Se hace así:

1. Un administrador descarga la historia de la partida: `GET /api/castle/games/{id}/admin/history` (solo administradores, porque contiene toda la información oculta y la semilla).
2. `python -m app.castle.replay export --from HISTORIA.json --out tests/replay_cases/<juego>_<id>.json` (o directamente desde una base: `export ID --source URL`):
   - comprueba que la partida original se reproduce exactamente (si no, no sirve como referencia y no se exporta);
   - la **anonimiza**: los usuarios quedan como identificadores sin datos, y se borran los nombres, mensajes, notas, comentarios de dados y textos de propuestas;
   - como los textos forman parte del estado, la reproduce una vez más para **fijar las huellas esperadas** de la versión anonimizada;
   - comprueba que el caso final se reproduce por sí solo.
3. **No exporta partidas con la semilla todavía secreta** (en curso): el caso revelaría sus tiradas futuras. Para partidas de prueba existe `--allow-unrevealed`.

Los casos de `tests/replay_cases/` los reproduce `tests/test_replay_cases.py` en cada ejecución de las pruebas.

### 5.6 Ajuste necesario en la Fase 0

Hay que medir en staging qué comandos tienen argumentos resumidos:

```sql
SELECT verb, count(*) FROM castle_commands
WHERE args::text LIKE '%$digest%' GROUP BY verb ORDER BY 2 DESC;
```

Si aparece algo además de `games.update_variables`, esos comandos pasan a guardar sus argumentos completos. La compresión de Postgres absorbe el coste.

**Medido en staging el 12 de noviembre: solo `games.update_variables` (1 comando).** No hace falta ajustar nada. La muestra es pequeña, así que conviene repetir la consulta en unas semanas, y en producción.

## 6. El diario como estado

Los tres sitios donde el motor decide leyendo el diario:

| Función | Qué busca | Propuesta |
|---|---|---|
| `_tm_resolve_count` (TM) | Cuántas veces se resolvió un evento activo | Un contador en la propia carta (columna o `extra_state` de la instancia) |
| `_pip_event_fired_this_turn` (PIP) | Si un evento se jugó este turno | Una lista de eventos jugados en el turno, en `game_variables`, que se vacía al avanzar turno |
| `_ottoman_can_intercept` (VQ) | Cuál fue la última acción sobre la carta VQ-001 | Un campo con la última acción relevante en la instancia de la carta |

Para las partidas en curso, cada dato nuevo se **calcula una vez desde el diario** con una revisión de Alembic. Mientras tanto, el reproductor copia el diario inicial (5.2), de modo que funciona aunque esto no esté hecho.

## 7. Separar las reglas: un marco común, fase a fase

### 7.1 Las fases de cada juego

Cada juego declara su secuencia de fases en su entrada de `castle/game_types.py`. Lo que hay hoy en el código y en el arnés de bots:

| Juego | Secuencia del turno | Automatizado hoy |
|---|---|---|
| **TM** | Robo de cartas (8) → **Diplomacia** (9: negociación, rescates 9.3, guerras 9.4) → **Primavera** (10: Espionaje antes de las Headlines, Headlines, escolta naval, despliegue de tropas) → **Acción** → **Invierno** (18) → Victoria (22) | Robo, rescates y guerras, Headlines, escolta y despliegue, Invierno y Victoria. De la Acción, solo la mecánica de cartas (jugar, descartar, pasar); los movimientos del mapa son ediciones libres |
| **PIP** | Turno 1: Batalla de Civitate, diplomacia limitada, Dinastía Macedonia. Cada turno: **Diplomacia** (desde el Turno 2) → **Primavera** (despliegue) → Edictos → **Acción** → **Invierno** (mortalidad de gobernantes, Cónclave, Romano IV) | Apertura del Turno 1, Edictos, Cónclave, mortalidad. De la Acción, la mecánica de cartas |
| **IE** | Preparación (reparto y descarte por estabilidad, 10) → **Diplomacia** → **Acción** → ... ; Objetivos Nacionales en los turnos 1, 3 y 5; la Gran Guerra con su propio contador de turnos | Reparto, Objetivos Nacionales, contador de la Gran Guerra. La secuencia completa de IE está **por confirmar** con usted |
| **VQ** | Se grabará y se podrá reproducir como las demás, pero **no se separan sus reglas**: va a salir de CASTLE | |

### 7.2 El marco común

```python
# castle/games/common/phase.py
class Phase(Protocol):
    name: str                                            # "diplomacy", "spring", ...
    def options(self, state, role) -> dict: ...          # qué puede hacer este rol ahora
    def apply(self, state, role, action, rng) -> tuple[state, list[Event]]: ...
    def done(self, state) -> bool: ...                    # ¿se puede pasar a la siguiente?

# castle/games/common/adapter.py
class StateAdapter(Protocol):
    def load(self, db, game): ...                        # de la base a un estado en memoria
    def save(self, db, game, state, events) -> None: ... # del estado a la base, y Event al diario
```

- **Funciones puras**: `apply` no recibe la base de datos, no lee la hora y recibe el generador de azar como argumento.
- **Los `Event`** son las líneas del diario que hoy escribe cada fase. El adaptador las convierte en entradas del diario, con la misma forma que ahora para que el cliente no cambie.
- **Los endpoints no cambian**: siguen recibiendo las mismas peticiones y llaman a `load`, `apply` y `save`.
- **Cada juego tiene su propio estado en memoria** (`TmState`, `PipState`, `IeState`), con una base común: jugadores, cartas, turno, fase.

### 7.3 El orden de trabajo

En cada paso, primero lo común, luego TM como piloto, luego PIP e IE:

1. **Diplomacia.**
   - **Común:** la ronda de propuestas del panel de Diplomacia (`routers/diplomacy.py`), que usan todos los juegos con variaciones por juego.
   - **TM:** rescates y declaraciones de guerra (`tm_diplomacy.py`, con dados).
   - **PIP:** la diplomacia limitada del Turno 1.
2. **Primavera.**
   - **TM:** el Espionaje, las Headlines (`routers/headlines.py`, que hoy mezcla ruta y reglas), la escolta naval y el despliegue (`tm_spring.py`).
   - **PIP:** el despliegue y los Edictos.
3. **Acción.** Es la fase con menos automatización: solo existe la mecánica de cartas, común a todos los juegos (jugar por CP o por evento, descartar, pasar, mantener la mano).
   - En la Fase 1 se separa esa mecánica común.
   - **Los movimientos, combates y asedios no están automatizados, y escribirlos es trabajo nuevo, no una separación**: corresponde a la Fase 2, que será la de hacer cumplir las reglas.
4. **Invierno.**
   - **TM:** el Invierno (regla 18) y la Victoria (22), por pasos.
   - **PIP:** la mortalidad, el Cónclave y Romano IV.
   - **IE:** lo que corresponda, según se confirme la secuencia.

El robo de cartas del principio del turno (común a todos, con variantes como el de TM, 8) va con el Invierno, porque es la transición de un turno al siguiente.

### 7.4 Cómo se demuestra que no cambia nada

1. **Antes de tocar una fase**, se congelan como casos de prueba las partidas de staging que hayan pasado por ella.
2. La fase se reescribe sobre el marco común.
3. **Todos los casos congelados deben seguir reproduciéndose sin divergencias**, de todos los juegos, no solo del que se tocó: así se detecta si un cambio en lo común rompe otro juego.
4. Pruebas unitarias de la fase sobre el estado en memoria, sin base de datos, en milisegundos.

## 8. Las partidas en curso, los cambios de código y lo que ven los jugadores

### 8.1 Las partidas en curso

- **El reproductor no toca las partidas en juego.** Trabaja siempre sobre una copia en una base temporal y nunca escribe en la base real.
- **Una partida empezada antes de la Fase 0** se reproduce desde su foto `genesis`, que es su estado justo antes de su primera acción grabada. Lo que se jugó antes de esa acción no se puede reproducir, pero la partida sigue jugándose con normalidad.
- **Separar las reglas cambia el código, no los datos** (E7). Una partida en curso sigue exactamente igual: la siguiente jugada la resuelve el código nuevo, que solo se publica después de comprobar, reproduciendo las partidas grabadas, que hace lo mismo que el viejo.
- **La única excepción que toca datos es el diario como estado** (sección 6): una revisión de Alembic calcula, desde el diario de cada partida en curso, los datos nuevos. Se ensaya antes sobre una copia y se valida reproduciendo.

### 8.2 Cuando se corrige un error o se cambia una regla

- **La partida real no cambia.** Lo jugado queda como se jugó y, desde ese momento, se juega con el código corregido. CASTLE no reescribe la historia de las partidas en curso (Rally the Troops sí puede, con `rtt patch`; aquí no se hará en esta fase).
- **Al reproducir con el código nuevo (modo regresión), los casos afectados divergen exactamente en la primera acción en la que el cambio altera el resultado.** Eso no es un fallo: es información. Dice qué partidas y qué jugadas afecta el cambio.
  - **Si es el efecto buscado**, se vuelve a congelar ese caso desde esa acción, con un comando que actualiza las huellas esperadas, y se explica en el commit.
  - **Si no se esperaba**, se ha encontrado un error nuevo antes que los jugadores.
- **En modo fidelidad** (con el código original de cada partida), la corrección no influye.
- En la práctica: después de un cambio, la integración continua dice qué casos cambian; quien hizo el cambio confirma que es lo esperado y los actualiza.

### 8.3 Lo que ven los jugadores

- **La Fase 1 es invisible para los jugadores**: el reproductor es una herramienta de línea de comandos, y separar las reglas es una reorganización interna que no cambia ni la pantalla ni el comportamiento.
- **De la Fase 0, desde ahora los jugadores no ven nada.** Las líneas del diario que sellan y revelan la semilla, y la auditoría de dados (con el enlace a la página de verificación), solo las ven los administradores, mientras `CASTLE_DICE_SEAL_PUBLIC` no esté activado en el entorno. El sello se sigue haciendo y guardando, así que activarlo más adelante no pierde nada.

## 9. Estado

**PR 1 hecho**: `backend/app/castle/replay.py` (`python -m app.castle.replay GAME_ID --source URL [--scratch URL]`).

- Funciona sobre SQLite y Postgres. La copia por defecto es un fichero SQLite temporal; Postgres es más fiel a producción.
- La columna `castle_commands.hash_parts` es la primera revisión real de Alembic (`0002`).
- Reproduce los comandos de jugadores, las ediciones libres del tablero y los comandos del sistema (reparación de cartas huérfanas, revelación al retirar un tipo de juego).
- Probado con partidas de los cuatro juegos (dados, ediciones del tablero, barajados, descartes, avance de turno con cartas nuevas, partidas anteriores a la Fase 0, épocas de semilla) y sobre todas las partidas de una copia con forma de staging. Todas se reproducen, salvo las que se habían modificado por fuera del registro, que el reproductor señala con esa causa.
- Las pruebas (`tests/test_replay.py`) se ejecutan en la integración continua.

**Hallazgos del reproductor con una partida completa de bots** (el arnés en modo ensayo, `PLAYTEST_FAKE_LLM=1`, contra un CASTLE local: dos turnos de PIP con todas sus fases):

- **Lecturas que escriben.** Al menos siete peticiones de lectura escriben en la partida (el panel de Edictos crea la fase la primera vez que se mira; Headlines, Colonias, Recursos, Diplomacia, Espionaje y Cartas de respuesta de TM hacen cosas parecidas). El registrador no las veía y rompían la cadena. Ahora **cualquier escritura durante una petición sobre una partida, sea del método que sea, se registra**: una lectura no cuesta nada mientras no escriba, y justo antes de su primera escritura se convierte en un comando de tipo `read`. El reproductor la rehace repitiendo la lectura. Cubre también las que se escriban en el futuro.
- **Orden que dependía de la base de datos.** El reparto automático de cartas recorría los jugadores en el orden en que la base los devolvía, sin fijar, y robaba del mazo ordenando solo por `draw_order`, con empates sin resolver. Una misma partida repartía distinto en SQLite que en Postgres; en Postgres, tampoco está garantizado después de modificar filas. Ahora los jugadores van siempre por orden de identificador y el mazo desempata por identificador.
- **Primer caso congelado**: `tests/replay_cases/pip_bots_2turns.json` (89 comandos), que se reproduce en SQLite y en Postgres.

**Huecos en la historia.** Si una partida se modifica por fuera del registro (una escritura que el registrador no ve, como las lecturas que escribían antes de corregirlo), su cadena se rompe en el comando siguiente. Desde ahora:

- el registrador guarda en ese momento una foto `resync` con el estado real justo antes del comando;
- el reproductor empieza desde la primera foto válida después del último hueco (la `resync`, o cualquier foto posterior);
- para las partidas con huecos anteriores a este cambio, el moderador tiene el botón **"Take snapshot"** en el panel Deck State: a partir de esa foto, la partida se puede reproducir.

**PR 2 hecho**: descarga de la historia para administradores, exportación de casos anonimizados (`replay export`), reproducción de casos (`replay case`) y la carpeta `tests/replay_cases/` con su prueba. La carpeta está vacía hasta que se exporten las primeras partidas de staging.

**Avance del 18 de noviembre:**

- **Casos congelados de los tres juegos** (`tests/make_cases.py`): partidas guionizadas y deterministas (semilla fija, también para los dados) que recorren las fases de cada juego a través de la API real: TM 3 turnos (181 acciones), IE 3 turnos (187), PIP 4 turnos (87), más la de los bots. Se reproducen en la integración continua (PR 5).
- **El diario como estado (sección 6, PR 4)**: las cuentas de resoluciones de TM y los eventos ya jugados en el turno de PIP son estado de la partida; las partidas anteriores las calculan una vez desde su diario. La de VQ se deja como está.
- **Marco común (PR 6)**: `castle/games/common/phase.py` (`Event`, `RuleError`, `Actor`) y la secuencia de fases de cada juego en `game_types.py` (`PhaseSpec`).
- **Diplomacia común separada (PR 7, primera parte)**: reglas puras en `castle/games/common/diplomacy.py`, adaptador en `diplomacy_db.py`; las rutas solo cargan, aplican y guardan. Comprobado: los cuatro casos se reproducen sin divergencias, y **el diario sale idéntico línea a línea** en una partida de cada juego jugada con el código anterior y con el nuevo (76 líneas de Diplomacia); siete pruebas de las reglas puras, sin base de datos.
- **Diplomacia limitada del Turno 1 de PIP separada (PR 7, segunda parte)**: `castle/games/pip/turn1_diplomacy.py` y su adaptador.
- **Rescates y guerras de TM separados (PR 7, tercera parte; 19 de noviembre)**: reglas en `castle/games/tm/diplomacy.py`; `tm_diplomacy.py` queda como fachada con los mismos nombres y firmas. Como sus efectos van entrelazados (cada guardado del tablero recalcula los PV y escribe en el diario; dados, cartas que cambian de mano y líneas del diario en un orden preciso), las reglas no reciben un estado y devuelven eventos, sino que piden cada efecto a un **puerto** (`Port`), en el mismo momento en que lo hacían antes; el de la base de datos es `castle/games/tm/diplomacy_db.py`. Comprobado:
  - los cuatro casos congelados se reproducen sin divergencias;
  - **el diario sale idéntico línea a línea** con el código anterior y con el nuevo en diez partidas guionizadas de cinco turnos (cuatro con el guion por defecto y seis con `MAKE_CASES_TM_MIX=1`, que añade recursos y Espionaje a la baraja y abre las ramas que el guion por defecto no toca: liberación por el captor, beneficio de recurso, todas las tiradas de cautivos); en total, unas 65 000 líneas, con 76 declaraciones, 44 intervenciones, 27 rescates pagados, 2 liberaciones, 12 tiradas de cautivos y un beneficio de recurso;
  - el rescate pagado con un recurso, que ninguna partida guionizada alcanzó, tiene una prueba por la API que pasa igual con el código anterior y con el nuevo;
  - doce pruebas de las reglas con un puerto en memoria (`tests/test_rules_tm_ransom_war.py`), que fijan además el orden de los efectos.
- **El PR 7 queda completo.**

**PR 8, Primavera (19 de noviembre):**

- **Primero, la red.** El guion juega ya las Headlines y la Primavera de TM (`--tm-full`) y, con `MAKE_CASES_TM_MIX=1`, abre sus ramas raras (Zonas Oceánicas exploradas para la escolta, Preparativos de Guerra en mano para el despliegue). Nuevo caso congelado `tm_full_4turns.json` (296 acciones).
- **Hallazgo: la reproducción no era fiel al orden de las claves.** El despliegue mueve las clases de unidades en el orden en que las da la petición; el cuerpo grabado volvía con las claves en otro orden (`castle_commands.args` era JSONB, que reordena las claves de un objeto, y los casos se escribían ordenados). Mismas fichas, otra lista, otra huella. Corregido en la grabación, no en el juego: `args` pasa a JSON (migración 0004, idempotente, probada en Postgres desde una base en 0003) y los casos conservan el orden. La regla general: la reproducción devuelve el cuerpo exactamente como llegó.
- **Escolta naval y despliegue de TM separados**: reglas en `castle/games/tm/spring.py`, puerto en `spring_db.py`, `tm_spring.py` como fachada. El puerto se parece a la partida en lo que el mapa lee (`game_variables`, `current_turn`), así que los lectores del mapa no cambian; lo demás (guardar, el diario, quién juega, Preparativos de Guerra: encontrarla, jugarla, robar otra) son métodos. Comprobado: los cinco casos se reproducen; **el diario sale idéntico línea a línea** con el código anterior y el nuevo en seis partidas completas de cinco turnos (unas 43 500 líneas: 21 fases de Headlines, 79 escoltas, 126 despliegues, 14 Preparativos de Guerra); siete pruebas de las reglas con un puerto en memoria.
- **Espionaje de TM separado**: reglas en `castle/games/tm/espionage.py`, puerto en `espionage_db.py`, `tm_espionage.py` como fachada. Una trampa conservada a propósito: «¿ha terminado todo lo anterior a las Headlines?» mira primero si la negociación está cerrada y solo entonces pregunta a los rescates y guerras, porque preguntarles puede crear su estado (y escribir en el diario). El guion juega ahora el Espionaje (respuesta del poseedor con «listo» en el Turno 1 o con sus declaraciones después, ejecución, elección de carta) y el caso congelado `tm_full_4turns.json` se regeneró para incluirlo. (Desde el 17 de diciembre de 2026, por decisión del moderador, el Espionaje se juega dentro de la fase de Headlines antes de revelar: ya no hay «listo» en el Turno 1 ni pregunta en la Diplomacia.) Comprobado: **diario idéntico línea a línea** en ocho partidas completas (unas 60 000 líneas, 14 Espionajes jugados y resueltos); cinco pruebas de las reglas, entre ellas la rama que ningún guion alcanzó (nada que tomar: el Espionaje se descarta).
- **Headlines de TM: las decisiones separadas** (`castle/games/tm/headlines.py`). Aquí el estado vive en sus propias filas y cada headline se juega con el motor de cartas (`play_card`), que es materia del PR 9; envolverlo todo en un puerto habría sido el mismo código con una capa más. Se aplica la otra variante, «núcleo funcional»: toda decisión de reglas es una función pura (qué carta cabe en cada ranura y en qué orden se comprueba, el orden de los cuatro jugadores, qué da el dado del rango 2 y cuánto cuesta su canje, qué sigue a cada turno, incluido el doble clic), y las rutas cargan, llaman a la decisión y escriben. Comprobado: **diario idéntico línea a línea** en ocho partidas completas (36 fases de Headlines, los tres resultados del dado, 9 canjes); cinco pruebas de las decisiones, incluidas las ramas que ningún guion alcanza.
- **Error encontrado y corregido (solo staging)**: el canje de administración por PV del rango 2 sumaba los PV directamente al total, y el recuento de PV desde el mapa (servidor, desde esta semana) se los quitaba en la línea siguiente. Ahora pone marcadores «Headline VP» en la tarjeta del jugador.
- **PIP**: el despliegue de primavera se hace a mano en el mapa; no hay código del servidor que separar. **Edictos: las decisiones separadas** (`castle/games/pip/edicts.py`), con la misma variante que las Headlines: orden de resolución (cartas de anulación primero, luego CP, empates al Papado), quién puede actuar en cada paso, anulaciones de Oración Santa y Brujería (incluida la anulación deshecha), qué hacer con el edicto en curso. Antes, la red: el guion (`MAKE_CASES_PIP_MIX=1`) pone las dos cartas de anulación en juego y resuelve el Cónclave de invierno, que retenía el reparto (sin él, desde el Turno 2 nadie tenía cartas y casi ningún Edicto llegaba a revelarse: 6 de 30; ahora, 30 de 30). Nuevo caso congelado `pip_full_4turns.json` (163 acciones). Comprobado: **diario idéntico línea a línea** en ocho partidas de cinco turnos (40 fases de Edictos, 45 anulaciones, 6 deshechas); cuatro pruebas de las decisiones.
- **El PR 8 queda completo.**

**PR 9, Acción: la mecánica de cartas común (19 de noviembre):**

- `castle/games/common/cards.py`: lo que comparten los cuatro juegos al jugar, descartar y pasar, como funciones puras: las comprobaciones (en su orden y con sus mensajes), la pila a la que va una carta jugada (incluidas las excepciones: Maximiliano, las guerras extranjeras obligatorias de TM, la pila de cartas de casa de VQ e IE, las disposiciones de PIP, Ruler Falls Ill), si conserva a su dueño, los CP que muestra el diario, qué cuenta contra el límite de administración y qué pasa al pasar por encima (Court Intrigues de PIP). `deck_engine` toma de ahí las decisiones y las constantes; los efectos propios de cada juego tras una jugada (sucesiones, Nueva Administración de IE, Filipinas de VQ, interruptores de TM…) siguen donde estaban.
- Comprobado: **diario idéntico línea a línea** en ocho partidas, dos de cada juego (TM, PIP, IE y VQ): 146 eventos, 359 jugadas por CP, 145 descartes, 137 pases. Las excepciones de destino, que ningún guion alcanza, se comparan en las pruebas con la lógica anterior copiada literalmente como referencia, sobre más de 10 000 combinaciones.
- Huecos del guion vistos de paso (iguales con el código anterior y con el nuevo, ajenos a este PR): en alguna semilla de PIP la apertura del Turno 1 se queda atascada (el guion pide un desempate macedonio que no hay), y en VQ nunca fija la preferencia religiosa del Imperio, así que el turno no avanza.
- Siguiente: el PR 10 (Invierno: TM, PIP e IE, por pasos).

**PR 10, Invierno, por pasos (19 de noviembre):**

- **TM, primeros pasos** (`castle/games/tm/winter.py`): las menores resueltas vuelven a su influencia inicial (18.10), el sello árabe de los espacios nazaríes pasa a su cara normal (18.2), terminan las alianzas entre potencias mayores (18.9), y el mantenimiento de invierno previo a la Victoria (Órdenes Militares contra los corsarios, peste, efectos moriscos, fuera los marcadores de préstamo, piratería y administración). Los dados del mantenimiento los pasa quien llama, en el mismo orden.
- Comprobado: **diario idéntico línea a línea** en seis partidas de seis turnos. Como en esas partidas el mantenimiento casi nunca tiene nada que hacer, además una **prueba diferencial**: 600 tableros aleatorios con Órdenes, peste, moriscos y marcadores, cada versión del código en su propio proceso, con los mismos dados y la base de datos sustituida: resultados idénticos en los 600 (Órdenes 325 veces, peste 448, moriscos 390, marcadores retirados 568). Cinco pruebas de las reglas.
- **TM, mantenimiento del robo de cartas del turno nuevo** (8.1, 8.2, 20.2): las fortalezas vuelven a dos, la Tabla de Líderes, los líderes que vuelven de la cuarentena de la peste y los bereberes de Tremecén en el Turno 4, como decisiones puras; los guardados intermedios, las relecturas de `game_variables` y las líneas del diario siguen en su sitio y en su orden. Comprobado: diario idéntico en dos partidas de seis turnos, y prueba diferencial sobre 800 tableros aleatorios comparando **cada guardado intermedio** y cada línea del diario: idénticos (líderes que entran 220 veces, sustituidos 284, retirados 288, de vuelta de la peste 260, bereberes 74).
- **TM, fase de Victoria** (`castle/games/tm/victory.py`): la comprobación de victoria (estándar, dominio, límite de turnos, desempates hacia atrás), la anulación del moderador, la Resistencia nazarí, el PV de Barcelona y el Señor de Italia (1, 2 o 3 PV; 3 solo la primera vez). `deck_engine` conserva los nombres como alias. Comprobado: diario idéntico en cinco partidas jugadas hasta el final (5 victorias, por dominio y por límite de turnos; 34 PV de Barcelona; 14 Resistencias); tres pruebas de las reglas, entre ellas el Señor de Italia, que ningún guion alcanza.
- Aclaración de reglas (del responsable del proyecto): en las Headlines un jugador siempre tiene dos cartas válidas, en el peor caso sus dos cartas de casa, que valen en ambas ranuras. El atasco visto en algún guion era del guion, que descartaba las cartas de casa; corregido.
- **Dos hallazgos del reproductor al guionizar el Invierno de verdad.** El guion confirmaba los pasos del Invierno en otro orden que el de la regla 18 y marcaba «a mano» las tiradas de recursos que CASTLE hace solo (nunca se tiraba un recurso); con `MAKE_CASES_TM_MIX=1` ahora sigue el orden y deja tirar a CASTLE (22 rondas automáticas, comercio, caravanas, 53 recursos movidos, 56 colonias rellenadas en cuatro partidas). Eso destapó:
  - **El relleno de colonias dependía del orden de las claves de `gv.colonies`**: cada colonia toma la siguiente carta del mazo, en el orden del diccionario; la foto de partida de una reproducción guarda las claves ordenadas, y un guardado del tablero también puede reordenarlas. Ahora se recorren por nombre (igual en el recurso al azar de un océano, que elegía de una lista en ese orden). No cambia ninguna probabilidad: solo fija quién roba primero. Regla general: **ninguna regla puede depender del orden de las claves de un objeto de `game_variables`.**
  - **El reproductor reenviaba lo que el servidor había añadido**: un guardado grande del mapa se reconstruye desde su efecto, y el efecto incluye lo que el servidor hizo durante la petición (una rendición pendiente, una victoria automática). Reenviado como si lo mandara la página, el servidor creía la victoria ya declarada y no terminaba la partida. Ahora se reenvían solo las claves que la página mandó.
- El caso congelado `tm_full_4turns.json` se regeneró (semilla 3, 328 acciones) con el Invierno de verdad.
- **TM, tiradas del Invierno** (`castle/games/tm/resources.py`): el orden de la regla 18 para cada jugador, la tabla de Retorno de recursos (fila y resultado por colonia, con o sin saqueador), el destino de una caravana bloqueada y lo que da cada comercio. `tm_resources_items` ya era un lector puro (solo lee las variables de la partida); se deja donde está. Comprobado: diario idéntico en seis partidas con Inviernos de verdad (35 rondas de cada comercio, 35 envíos de caravanas, 10 caravanas bloqueadas, 86 recursos movidos, 95 colonias rellenadas); las tablas, contra la lógica anterior copiada como referencia, para todos los totales posibles.
- **Invierno de PIP** (`castle/games/pip/winter.py`): fuera los marcadores de saqueo (paso 2), arzobispos, patriarcas, Roma y el Califa libres otra vez, las menores resueltas a su influencia inicial, fin de las alianzas entre potencias mayores, y la mortalidad natural del paso 16 con su sucesión (sucesor natural, regencia, o Cónclave si muere el Papa). El Cónclave mismo ya vivía en funciones propias de `deck_engine`. Comprobado: en seis partidas de seis turnos, diario idéntico y además **la huella del estado completo idéntica después de cada uno de los unos 1 430 comandos** (tres de estos pasos no escriben en el diario); 86 tiradas de mortalidad, 63 muertes naturales, 19 Cónclaves. Dos pruebas de las reglas, entre ellas el saqueo, que ningún guion alcanza.
- **Fin de turno de IE** (`castle/games/ie/winter.py`): los CP encadenados no gastados se pierden y la pista de Industrialización vuelve a cero, los marcadores de carta salen de las fichas de jugador tras el reparto (10.3; los del registro de turnos se quedan), y la pista de turnos de la Gran Guerra. Comprobado: diario y huella del estado tras cada comando idénticos en seis partidas de seis turnos; como esos pasos no ocurren en los guiones, además prueba diferencial sobre 800 casos aleatorios (431 cadenas, 379 pistas de Industrialización, 513 retiradas de marcadores): idénticos. Tres pruebas de las reglas.
- Confirmado por el responsable del proyecto: el orden de impulsos de PIP para la Diplomacia es el orden en que CASTLE lista las potencias (Selyúcidas, Bizancio, Sacro Imperio, Normandía, Papado), el que ya usaba el código.
- **El PR 10 queda completo, y con él la Fase 1** (PR 1 a 10): las reglas de las fases de TM, PIP e IE (y la mecánica de cartas común, también de VQ) viven en `castle/games/`, aparte de la base de datos, cada paso comprobado contra el código anterior.

## 10. Plan de entrega

| PR | Contenido | Criterio de aceptación |
|---|---|---|
| 1 | Reproductor: base temporal, reejecución, traducción de identificadores, comparación de huellas, informe | Reproduce sin divergencias las partidas de las pruebas de la Fase 0, en SQLite y en Postgres |
| 2 | Ajuste de argumentos (5.6) y exportación de casos anonimizados | Un caso exportado se reproduce sin acceso a la base de origen |
| 3 | Reproducción de todas las partidas de staging (modo fidelidad) | Informe con cada divergencia y su causa |
| 4 | Corrección de las causas de no determinismo que salgan en el PR 3, más el diario como estado (6) | Las partidas de staging se reproducen sin divergencias |
| 5 | Casos congelados en el repositorio y en la integración continua | La integración continua reproduce todos los casos en cada push |
| 6 | Marco común (7.2) y registro de la secuencia de fases de cada juego (7.1) | Sin cambios de comportamiento: todos los casos congelados en verde |
| 7 | Diplomacia: lo común, después TM, después PIP | Casos congelados de todos los juegos y pruebas unitarias en verde |
| 8 | Primavera: TM (Espionaje, Headlines, escolta, despliegue), después PIP (despliegue, Edictos) | Ídem |
| 9 | Acción: la mecánica de cartas común | Ídem |
| 10 | Invierno: TM, PIP e IE, por pasos, con el robo de cartas del turno siguiente | Ídem |

Los PR 1 y 2 pueden empezar ya, con las partidas de staging. El 3 y los siguientes necesitan bastante historia grabada, y como las partidas reales se juegan en producción, **necesitan que la Fase 0 esté en producción unas semanas antes**.

## 11. Riesgos y preguntas abiertas

1. **Efectos fuera de la base durante la reproducción**: notificaciones push y correos. La base temporal no tiene suscripciones push y el reproductor desactiva el correo, pero hay que comprobarlo endpoint por endpoint.
2. **Comandos que dependen de la hora.** Si alguno de los 39 usos de `datetime.now` decide algo (por ejemplo, plazos), divergirá. El PR 3 los encontrará.
3. **Divergencias legítimas en modo regresión.** Cuando se corrige una regla a propósito, las partidas antiguas divergen. El reproductor debe permitir marcar un caso como "cambio aceptado" a partir de un comando, igual que `rtt patch` en Rally the Troops.
4. **Coste en la integración continua.** Muchos casos largos ralentizan cada push. Se puede reproducir un subconjunto en cada push y todos cada noche.
5. **Decidido:** los casos de prueba se guardan en el repositorio, **siempre anonimizados** (sin nombres, correos ni textos libres). Al principio salen de staging, donde hay pocas partidas: las de los bots y alguna con jugadores reales con fines de prueba. Cuando la Fase 0 esté en producción, saldrán sobre todo de allí.
6. **Decidido:** el orden es el del turno, Diplomacia, Primavera, Acción, Invierno, y el diseño vale para todos los juegos (7).
7. **Por confirmar:** la secuencia completa del turno de IE (7.1).
