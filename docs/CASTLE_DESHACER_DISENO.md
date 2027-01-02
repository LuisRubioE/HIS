# CASTLE: deshacer decisiones (moderador) y fin de partida confirmado

Documento de diseño. Estado: **PR 1 a PR 5 implementados**: las recetas se guardan; el moderador deshace desde la bitácora; el fin de partida espera su confirmación; el reproductor juega el deshacer y la confirmación; las recetas se borran al terminar la partida. Escrito sobre `develop` en `e7b6359` (20 dic 2026). Lo medido con el PR 1 está en la sección 13.

Decisiones del propietario (20 dic 2026):

1. El moderador puede **deshacer una o varias decisiones** de la partida. La unidad es la **decisión**: una petición al servidor que cambió el estado, que puede ser menos que un impulso (un reclutamiento, un movimiento, una respuesta en una ventana).
2. **Los dados usados se quedan usados.** Al deshacer, el generador de azar no retrocede: lo siguiente que se tire usa los valores siguientes. No se reproducen las mismas tiradas.
3. **Lo que un jugador ya vio no tiene remedio.** El diseño no intenta ocultarlo.
4. **El botón desaparece cuando la partida termina.** Pero cuando un jugador gana y hay moderador, la partida no termina sola: el moderador **confirma explícitamente** el final antes de que se revele todo (la semilla de los dados incluida) y se vuelva definitivo.
5. **No debe romper las partidas en curso.**

Elegida la opción B (deshacer decisiones exactas) frente a la A (puntos de restauración por impulso o fase).

## 1. Lo que hay hoy (verificado en el código)

| Hecho | Dónde |
|---|---|
| Cada petición que cambia una partida es una fila de `castle_commands`, escrita en la misma transacción que el cambio, bajo el candado de la partida | `castle/commands.py` |
| El registrador calcula el **documento de estado completo** antes (`ctx.doc_before`) y después de cada comando, y guarda solo su hash, los hashes por parte (`hash_parts`) y el cambio de `game_variables` hacia adelante (`effect`) | `commands.py` `_record` |
| `effect` no sirve para deshacer: solo cubre `game_variables`, va de antes a después, y lo que pasa de 64 KB se guarda resumido en un hash (`shrink`) | `commands.py` |
| El documento de estado incluye la fila de la partida (con `game_variables` entero), estado, jugadores, cartas, cartas mostradas, fases de diplomacia, titulares y edictos con sus hijos, y la época y el contador del generador (nunca la semilla). Excluye las columnas `*_at`, el nombre y `state_version` | `castle/fingerprint.py` |
| Ningún tipo de juego usa hoy `fingerprint_extra` (estado fuera de esas tablas) | `game_types.py` |
| **Las fechas importan a la lógica**: las pilas de descartes, de titulares descartados y de retiradas se ordenan por `played_at`; una clave de mano usa `drawn_at` | `routers/games.py` 1691, 1732, 1785; `deck_engine.py` 10708 |
| La bitácora (`castle_action_log`) es **inmutable**: nunca se actualiza ni se borra una fila | `models.py`, `CastleActionLog` |
| Cada comando anota qué líneas de bitácora escribió (`log_seq_from`, `log_seq_to`) | `castle_commands` |
| Hay copias completas del estado en `castle_snapshots`: génesis, cada turno nuevo, a petición del moderador | `commands.py` |
| Al pasar la partida a `completed`, el registrador publica la semilla de la época en curso | `commands.py` `_record`, `rng.reveal_current_epoch` |
| La partida pasa a `completed` en **cuatro** sitios: victoria automática de TM al guardar el mapa (`tm_watch_autowin`), fin de la Gran Guerra de IE (`_advance_war_turn`), victoria de TM al cambiar de turno y fin por número máximo de turnos (ambos en `_advance_turn`) | `deck_engine.py` 1352, 6851, 9617, 9649 |
| TM ya tiene un "deshacer la última acción del menú" del jugador, con su propia regla (11 dic 2026) y su lista de ajustes privados que no cuentan: `tm_window_cfg`, `tm_resp_cfg`, `tm_pass_plan` | `games/tm/undo.py` |
| Los cambios de esquema son revisiones de Alembic que se aplican solas al arrancar | `docs/MIGRATIONS.md` |

## 2. Idea central

El registrador ya tiene en la mano, en cada comando, el estado completo de antes y el de después. Hoy los tira tras calcular los hashes. El diseño consiste en **guardar la receta inversa**: lo necesario para convertir el estado de después en el de antes. Deshacer N decisiones es aplicar N recetas inversas en orden contrario, verificando el hash en cada paso.

Todo ocurre en un solo sitio, el registrador. **No hay que tocar ningún endpoint de juego** para que una decisión se pueda deshacer: cualquier comando registrado con su receta es reversible, sea de TM, IE, PIP, VQ o CoS.

## 3. La receta inversa

### 3.1 Dónde se guarda

Una tabla nueva, `castle_undo_steps`, no columnas nuevas en `castle_commands`:

| Columna | Contenido |
|---|---|
| `id` | |
| `game_id` | FK a `castle_games`, `ON DELETE CASCADE` |
| `command_seq` | el comando que esta receta deshace |
| `inverse` | JSONB: la receta (3.2) |
| `bytes` | tamaño de la receta, para medir |
| `created_at` | |

Motivos: `castle_commands` no cambia (el reproductor y las herramientas que la leen siguen igual), la tabla se puede vaciar o podar sin tocar la historia, y una revisión de Alembic que solo **añade** una tabla no puede romper nada de lo existente.

### 3.2 Formato

```json
{
  "game":  {"cols": {"current_turn": 3, "status": "active", ...},   // columnas cambiadas, valor de ANTES
            "gv":   [ops de effect.diff_variables(gv_despues, gv_antes)]},
  "rows":  {"castle_game_card_instances": {"delete": [ids creados por el comando],
                                           "put":    [filas completas de ANTES de las cambiadas o borradas]},
            "castle_game_players": {...}, ...},
  "parts_before": {...}                                              // hash_parts del estado de antes
}
```

- Las filas se comparan **por id**, no como listas: mover una carta deja una fila en `put`, no las ~300 del mazo.
- Las filas de `put` llevan **todas** sus columnas, **fechas incluidas** (`played_at`, `drawn_at`, `revealed_at`, `completed_at`…), porque la lógica ordena por ellas (sección 1).
- La inversa de `game_variables` se calcula con el mismo `diff_variables` que ya usa `effect`, pero de después a antes y **sin resumir** (nada de `shrink`): una receta que no se pudiera aplicar entera no sirve.
- El generador (`castle_game_rng`) **no** está en la receta: los dados usados se quedan usados (decisión 2).

### 3.3 Las fechas: un documento ampliado, sin cambiar la huella

Las fechas no están en el documento de estado. Para no añadir consultas, `state_document` lee las filas una vez **con** sus columnas `*_at`, y de ahí salen dos cosas:

- el documento ampliado, para la receta;
- el documento de siempre (el ampliado sin `*_at`), para el hash.

**Requisito duro: el hash no puede cambiar ni en un bit.** Si cambiara, el siguiente comando de cada partida en curso vería `chain_ok = false` y el registrador tomaría una copia `resync`. No se rompería la partida, pero ensuciaría su historia. La prueba: el hash de cada copia guardada en los casos del reproductor (`backend/tests/replay_cases/`) recalculado con el código nuevo es idéntico al guardado.

### 3.4 Coste

- **Cálculo**: el registrador ya tiene ambos documentos; la diferencia por id es lineal y barata. `castle_commands.duration_ms` permite comparar la latencia antes y después en staging.
- **Espacio**: sin medir. La mayoría de las decisiones cambian pocas cosas, así que se esperan pocos KB por receta. El PR 1 (sección 9) sale **sin interfaz** precisamente para medir con partidas reales en staging antes de decidir cuánto guardar (sección 7.4).

## 4. Deshacer

### 4.1 Quién y cuándo

- Solo el **moderador de esa partida**. Los administradores no, como en el resto de CASTLE.
- Solo con la partida `active`, o con el final **pendiente de confirmar** (sección 6). Con la partida `completed` el botón no existe.

### 4.2 La operación

`POST /games/{id}/moderator/undo` con `{"to_seq": k}`: deshace los comandos k a n (n es el último), ambos incluidos.

1. Bajo el candado de la partida (el mismo `command_context` de cualquier escritura).
2. **Comprueba la cadena antes de tocar nada**:
   - cada comando de k a n tiene su receta (si alguno no la tiene, por ser anterior al despliegue o porque el registrador falló, se rechaza: "no se puede deshacer más allá de X");
   - ninguno es un deshacer de otro moderador que ya se deshizo (7.2);
   - el estado actual, sin la parte `rng`, coincide con los `hash_parts` del comando n.
3. Aplica las recetas de n a k, en ese orden. Por cada una:
   - borra las filas creadas, hijos antes que padres (propuestas antes que fases de diplomacia, elecciones antes que fases de titulares y edictos);
   - reinserta o sobrescribe las filas de `put` con su mismo id y sus fechas;
   - aplica la inversa a la fila de la partida y a `game_variables`, **conservando los ajustes privados** de los jugadores (7.3).
4. **Verifica**: el documento resultante, sin `rng` y sin los ajustes privados, coincide con los `hash_parts` del comando k−1 (el estado justo antes de k). Si no coincide, **toda la transacción se revierte** y la partida queda como estaba: nunca a medias.
5. Escribe en la bitácora **una entrada nueva** `moderator_undo` con los comandos deshechos y el rango de líneas de bitácora que escribieron (`log_seq_from` del comando k a `log_seq_to` del n). Las líneas antiguas no se tocan.
6. Sube `state_version`: las pantallas abiertas se refrescan con su actualización automática. Ojo: hoy **no** existe una comprobación que rechace una escritura hecha desde una pantalla que vio un estado anterior (el rechazo `stale_client` de `client_version.py` es por versión del código de la página, no del estado). Un jugador con un formulario abierto durante el deshacer podría enviar una acción que el servidor valida contra el estado ya restaurado: si sigue siendo legal, se aplica. Ver 12.4.

El propio deshacer es **un comando más**, registrado con sus hashes y con **su propia receta**. La historia nunca se reescribe; solo se añade. Por eso un deshacer equivocado también se puede deshacer.

### 4.3 Los dados (decisión 2)

El contador del generador no retrocede. Consecuencias que el moderador debe conocer, y que la interfaz le recordará al confirmar:

- Si se deshace una batalla y se repite, **sale otra tirada**. El deshacer permite, en la práctica, volver a tirar. El moderador es quien decide cuándo es legítimo.
- Si se deshace un barajado o un robo al azar, el mazo vuelve a su orden anterior, pero el próximo barajado o robo será distinto.

Técnicamente: la parte `rng` se excluye de las comparaciones de los pasos 2 y 4, y la verificación del reproductor (Fase 1) debe saber que tras un deshacer el contador no coincide con el de antes de k (sección 8).

### 4.4 Lo que se ve (decisión 3)

- **Moderador**: en la bitácora, junto a cada línea que procede de un comando reversible, un botón "Deshacer hasta aquí" (incluida). Antes de ejecutar, un diálogo lista las decisiones que se deshacen (las líneas de bitácora de cada una) y recuerda lo de los dados.
- **Todos**: las líneas deshechas aparecen **tachadas**, no borradas, con la entrada "El moderador deshizo N decisiones". Lo tachado se calcula al pintar, a partir de las entradas `moderator_undo`; la tabla sigue siendo inmutable.
- Lo que un jugador vio en el tramo deshecho (una carta robada, una mano mostrada) no se oculta: la bitácora de cada jugador ya filtra lo que no le corresponde, y eso no cambia.

## 5. Qué decisiones se pueden deshacer

Todos los comandos con receta, de cualquier tipo (`action`, `free_edit`, `moderator`, `system`, `admin`). Deshacer hasta k deshace también los comandos de sistema que vinieron después (temporizadores, avances automáticos): el estado vuelve entero al de antes de k.

No se puede deshacer:

- más allá del primer comando sin receta (para las partidas en curso, más allá del despliegue);
- a través de una partida `completed` (sección 6);
- los comandos de lectura (`kind = read`) no cuentan como decisiones en la interfaz, pero sí se deshacen si caen en el tramo.

## 6. Fin de partida confirmado (decisión 4)

### 6.1 Hoy

Los cuatro sitios de la sección 1 ponen `status = "completed"` y `completed_at`. Al cerrar el comando, el registrador ve el cambio y publica la semilla. Algunos caminos además revelan información en ese momento (por ejemplo IE, en el fin por turnos, cuenta lo revelado de cada jugador: `ng_revealed`).

### 6.2 Propuesta

Un único punto de salida, `finish_game(db, game, reason, data)`, al que llamen los cuatro sitios.

- **Sin moderador** en la partida: hace exactamente lo de hoy. Nada cambia.
- **Con moderador**: no pone `completed`. Guarda en `game_variables` la clave `castle_end_pending = {reason, data, seq}`, escribe en la bitácora "Fin de partida pendiente de confirmar por el moderador" y deja la partida **congelada**:
  - `command_context`, el punto por el que pasa toda escritura, rechaza cualquier comando de la partida salvo los del moderador: confirmar, deshacer y sus ediciones;
  - las revelaciones del final **no** ocurren todavía.
- **Confirmar** (`POST /games/{id}/moderator/confirm-end`): ejecuta lo que hoy hace cada camino al terminar (estado `completed`, `completed_at`, revelaciones, entrada `game_completed`). La semilla se publica como hoy, al cerrar ese comando.
- **Deshacer** con el final pendiente: como `castle_end_pending` vive en `game_variables`, la receta del comando que lo puso lo quita. La partida vuelve a estar activa sin código especial.

Trabajo previo imprescindible: auditar los cuatro caminos y separar en cada uno **"decidir que termina"** de **"revelar y cerrar"**. Lo primero ocurre al detectar el final; lo segundo, al confirmar.

### 6.3 Al terminar

Con la partida `completed`, el botón desaparece y las recetas de esa partida se pueden borrar (7.4): ya no hay nada que deshacer y contienen información oculta que ya no importa.

## 7. Detalles

### 7.1 Ids y referencias

Las filas borradas se reinsertan con su id original. Las creadas y luego deshechas no reutilizan su id: las secuencias siguen adelante. Las referencias a ids dentro de `game_variables` siguen siendo coherentes, porque `game_variables` vuelve a su estado anterior en el mismo paso.

### 7.2 Deshacer un deshacer

El deshacer tiene receta, así que se puede deshacer como cualquier comando. La interfaz lo ofrece en la entrada `moderator_undo` ("Rehacer"), que es lo mismo por dentro: deshacer el comando de deshacer. Los dados siguen hacia adelante, también aquí.

### 7.3 Ajustes privados

Las preferencias de cada jugador (en TM: `tm_window_cfg`, `tm_resp_cfg`, `tm_pass_plan`) no son estado de juego y no deben retroceder. Cada tipo de juego las declara en su entrada de `game_types` (un campo nuevo, por ejemplo `private_keys`). La lista de TM sale de `games/tm/undo.py`; las de los demás juegos hay que buscarlas en la auditoría del PR 2.

### 7.4 Cuánto se guarda

Pendiente de medir (PR 1). Propuesta inicial: todas las recetas de la partida mientras esté activa, y borrarlas al completarse. Si el tamaño lo exige: solo el turno en curso y el anterior.

### 7.5 El "deshacer" de los jugadores en TM

`games/tm/undo.py` sigue igual. Si el moderador deshace un tramo, el estado vuelve a ser exactamente el de antes. Si en ese estado el jugador tenía su "deshacer la última acción" disponible, vuelve a estarlo, y es correcto, porque su comprobación es una huella de ese mismo estado.

### 7.6 Estado fuera del documento

Hoy ningún juego usa `fingerprint_extra`. Si alguno lo usa en el futuro, deberá aportar también cómo restaurarlo. Mientras no lo haga, el deshacer se rechaza en ese tipo de juego, en vez de restaurar a medias.

## 8. El reproductor (Fase 1)

- **El deshacer como comando**: el reproductor lo vuelve a ejecutar a través del mismo endpoint. En la base de pruebas, las recetas existirán porque el registrador las habrá generado al reproducir los comandos anteriores.
- **Los dados**: tras un deshacer, el contador del generador no coincide con el de antes del tramo. Es lo esperado. La comparación de huellas sigue siendo exacta, porque el contador forma parte del estado tanto en el original como en la reproducción.
- **Confirmar el final**: es un comando más del moderador.

## 9. Plan de implementación

Cada PR se sube a `develop` y se prueba en staging. Nada va a producción sin la orden expresa del propietario.

| PR | Qué | Visible para el jugador |
|---|---|---|
| 1 | Revisión de Alembic con la tabla `castle_undo_steps`. El registrador calcula y guarda la receta, envuelto en `try/except`: si falla, la decisión simplemente no se podrá deshacer y la partida sigue. El documento ampliado con fechas, con la prueba de que el hash no cambia. Interruptor `CASTLE_UNDO=off`. Medición de tamaño y latencia en staging | Nada |
| 2 | El motor de deshacer (4.2) y el endpoint del moderador. Los ajustes privados de cada juego (7.3). Pruebas (sección 10) | Nada aún |
| 3 | Interfaz: botón en la bitácora para el moderador, diálogo de confirmación, líneas tachadas para todos, "Rehacer" | Sí |
| 4 | Fin de partida confirmado: `finish_game`, auditoría de los cuatro caminos, congelación, confirmación, interfaz | Sí, en partidas con moderador |
| 5 | Reproductor: el deshacer y la confirmación como comandos reproducibles. Poda de recetas al completar | No |

## 10. Pruebas

- **La prueba clave, en todos los juegos**: para cada caso grabado del reproductor (`backend/tests/replay_cases/`: TM, IE, PIP y CoS), jugar los comandos, deshacerlos uno a uno y luego todos de golpe, y comprobar en cada paso que el estado sin `rng` coincide exactamente con el de antes.
- **El hash del documento de siempre no cambia** con la lectura ampliada (3.3).
- **Recetas**: cartas movidas entre mano, mazo y descarte, el orden de los descartes por `played_at` preservado, filas creadas y borradas, fases de diplomacia y titulares con sus hijos.
- **Rechazos**: deshacer más allá del primer comando sin receta; con la cadena rota; por un administrador que no es moderador; con la partida terminada.
- **Fallo a mitad**: una verificación que no cuadra revierte toda la transacción.
- **Dados**: tras deshacer una tirada, la siguiente tirada es nueva.
- **Fin confirmado**: la partida queda congelada para los jugadores, el moderador confirma y se publica la semilla, y un deshacer con el final pendiente reactiva la partida. Sin moderador, el final es inmediato, como hoy.
- **Partidas en curso**: una partida creada antes del PR 1 sigue funcionando, su cadena sigue intacta (`chain_ok`) y solo se puede deshacer desde el despliegue.
- Antes de producción: el ensayo de despliegue con una copia de la base de producción (`docs/RELEASE_REHEARSAL.md`).

## 11. Cómo se protegen las partidas en curso (decisión 5)

| Riesgo | Protección |
|---|---|
| El esquema cambia | Solo se añade una tabla nueva. Ninguna columna existente cambia |
| La huella cambia y se rompe la cadena | Requisito duro con prueba (3.3) |
| El registrador falla al calcular la receta | `try/except`: la decisión no se podrá deshacer, nada más. Es la misma filosofía de hoy: el registrador nunca bloquea el juego |
| La latencia sube | Se mide en staging con el PR 1, que no cambia nada visible |
| Se intenta deshacer historia antigua | Sin receta no hay deshacer: el límite es el despliegue |
| Un deshacer deja la partida a medias | Todo en una transacción con verificación final. Si no cuadra, no se aplica nada |
| El fin de partida cambia de comportamiento | Solo en partidas con moderador, y lo único que añade es una confirmación. Sin moderador, igual que hoy |
| Algo sale mal en producción | `CASTLE_UNDO=off` desactiva el cálculo y el botón sin desplegar |

## 12. Preguntas abiertas

1. Cuánto guardar (7.4): se decide con las medidas del PR 1.
2. Si un jugador puede **pedir** un deshacer al moderador desde la interfaz, o basta el chat de siempre.
3. Si el diálogo del moderador debe obligar a escribir un motivo, que quedaría en la bitácora.
4. Pantallas desfasadas (4.2, paso 6). Opciones: (a) aceptarlo, porque el servidor valida cada acción contra el estado restaurado y el moderador avisa por el chat; (b) que el deshacer congele la partida unos segundos mientras las pantallas se refrescan; (c) que toda escritura lleve el `state_version` que vio la página y se rechace si no coincide. La (c) es la más sólida, pero toca todas las peticiones del frontend y merece su propio diseño. Propuesta: (a) ahora, (c) más adelante si hace falta.

## 13. Medido con el PR 1

Cada partida grabada de `backend/tests/replay_cases/` se reprodujo con el código nuevo. Resultados:

- **La huella no cambia**: las siete partidas reproducen todos sus comandos con el hash grabado por el código anterior.
- **Todas las recetas llevan atrás**: deshaciendo comando a comando desde el final, cada estado alcanzado coincide (salvo los dados) con el grabado antes de ese comando, hasta el primero. Lo comprueba `tests/undo_chain_check.py` dentro de `tests/test_replay_cases.py`, en cada ejecución de las pruebas.

| Partida | Comandos | Total | Media | Máximo |
|---|---|---|---|---|
| TM, 4 turnos (real) | 319 | 567 KB | 1,8 KB | 20 KB |
| TM, 4 turnos (guion) | 318 | 516 KB | 1,7 KB | 15 KB |
| IE, 3 turnos (guion) | 196 | 234 KB | 1,2 KB | 24 KB |
| PIP, 4 turnos | 158 | 218 KB | 1,4 KB | 13 KB |
| CoS, media batalla | 133 | 99 KB | 0,8 KB | 3 KB |

Una partida entera de TM quedaría, por extrapolación, en el orden de 1 a 2 MB. Bastante menos de lo que se temía: la propuesta de 7.4 (guardar todas las recetas mientras la partida esté activa y borrarlas al terminar) parece razonable. Falta medir en staging, con partidas reales, la latencia (`castle_commands.duration_ms`) antes y después del despliegue.

Lo que añadió el PR 1, además de lo previsto: la tabla nueva entra en las copias de seguridad cifradas (`BACKUP_TABLES`), en el archivo de retirada de un tipo de juego y en la lista de cambios conocidos del ensayo de despliegue.

## 14. Lo que hizo el PR 2

- `undo_steps.target_of` calcula en memoria el estado al que hay que volver y comprueba cada paso contra lo grabado. `undo_steps.write` lo escribe de una vez: borra hijos antes que padres e inserta padres antes que hijos. Después, `undo` vuelve a leer el estado y lo compara; si algo no cuadra, el endpoint revierte la transacción entera.
- Endpoints, solo para el moderador de la partida (un administrador que no la modera recibe 403):
  - `GET /api/castle/games/{id}/moderator/undo`: las últimas decisiones, de la más reciente a la más antigua, cada una con su rango de bitácora y si se puede deshacer hasta ella;
  - `POST /api/castle/games/{id}/moderator/undo` con `{"to_seq": k}`: deshace k y todas las posteriores. Devuelve el rango de bitácora deshecho, que también queda en la entrada nueva `moderator_undo`.
- Ajustes privados (7.3): campo `undo_keep_keys` de `game_types`. En TM: `tm_window_cfg`, `tm_resp_cfg`, `tm_pass_plan` y `tm_plans` (lo decidido por adelantado), los mismos que ignora el deshacer del jugador. Los demás juegos no tienen ninguno conocido.
- Deshacer hasta una decisión anterior a otro deshacer deshace también ese deshacer: el resultado es el estado anterior a la decisión elegida.
- Verificado:
  - en cada caso grabado, el deshacer real, por el camino de escritura de la base, devuelve todas las decisiones (319 en la partida de TM) al estado inicial exacto, salvo los dados, y también funciona a mitad de camino (`tests/undo_chain_check.py`);
  - una carta robada vuelve al mazo y el contador de los dados sigue adelante;
  - los ajustes de un jugador se conservan;
  - se rechazan la creación, un número inexistente, una partida terminada y un estado cambiado fuera del registro, sin cambiar nada.
- Probado también contra Postgres 16 local: las pruebas del deshacer y la partida de TM de 319 decisiones, deshecha entera con resultado exacto.
- Pendiente: la interfaz (PR 3).

## 15. Lo que hizo el PR 3 (la interfaz)

- En la bitácora, solo para el moderador de una partida en curso, cada decisión que se puede deshacer lleva en su última línea el botón «↶ Undo to here» (también en la bitácora completa). Lo pide `GET /moderator/undo` al pintar la bitácora; un jugador o un observador no lo ven.
- El diálogo vuelve a leer la lista y la bitácora al abrirse, cuenta las decisiones que se deshacen (y las que no dejaron línea), muestra sus líneas y las advertencias: los dados usados siguen usados, lo visto no se olvida, los ajustes propios de cada jugador se conservan.
- **Pantalla vieja (12.4, para el deshacer):** el diálogo envía `expect_last`, la decisión más reciente que mostró; si el juego avanzó entretanto, el servidor responde 409 y no cambia nada. La prueba en navegador lo encontró de verdad: en IE, leer `/diplomacy` inicia la fase de forma perezosa y graba una decisión, de modo que un diálogo que decía «2» habría deshecho 3. Para las acciones de los jugadores sigue abierta la opción (c).
- Las líneas deshechas se ven tachadas para todos, con «undone». La línea `moderator_undo` dice cuántas decisiones y qué rango; desde ella se rehace (deshacer el deshacer), y entonces su rango deja de tacharse y se tacha el suyo.
- Probado en Chromium con un servidor local: deshacer, el rechazo por pantalla vieja, rehacer, el jugador sin botón; y la prueba `test_a_dialog_shown_before_the_game_moved_on_is_refused`.

**Los puntos sin línea (una mesa, 1 de enero de 2027).** Las respuestas a una carta que pregunta por pasos (de dónde, quién, adónde) graban cada una su decisión, pero solo la última escribe en la bitácora, y esa línea es de nivel «Detailed». En «Summary» el moderador solo veía el botón de la carta jugada; y deshacer solo la última respuesta dejaba en pie la elección equivocada. Ahora:

- «↶ Undo…», en la cabecera de la bitácora de TM e IE, abre la lista de todas las decisiones a las que se puede volver, también las que no dejaron línea, con lo que se contestó (`events.answer_words`: espacios, unidades y líderes; nunca una carta de una mano).
- El botón de una línea deshace, por defecto, desde la primera respuesta de esa carta; el diálogo ofrece también deshacer solo la última.
- El botón de cada decisión está en su línea más reciente **que se vea** en el nivel elegido.

Quién puede deshacer no cambia: solo el moderador de la partida.

## 16. Lo que hizo el PR 4 (el fin confirmado)

- `castle/game_end.py`: `finish()` es la única salida de los cuatro caminos (victoria automática de TM, fase de victoria de TM, fin de la Gran Guerra de IE, último turno). Sin moderador, o con `CASTLE_UNDO=off`, cierra al instante, como antes. Con moderador guarda `castle_end_pending = {turn, why, entry, reveal}` en `game_variables` y escribe `game_end_pending` en la bitácora.
- Lo que el final revela espera a la confirmación: la semilla (el registrador la publica cuando el estado pasa a `completed`) y, en IE al llegar al último turno sin Gran Guerra, los Objetivos Nacionales (`reveal = "ie_ng"`). La línea `tm_victory` sí se escribe al decidir, como antes; el confeti del ganador espera a la confirmación.
- Congelación: `commands.command_context` responde 409 a toda escritura de la partida que no sea del moderador, salvo el chat. El moderador puede todo (confirmar, deshacer, editar, actuar por una potencia), menos avanzar el turno, que se rechaza con el final pendiente.
- `POST /games/{id}/moderator/confirm-end` (solo el moderador de la partida): `game_end_confirmed`, luego lo de siempre (`completed`, `game_completed`, revelaciones, semilla). Después no se puede deshacer nada.
- Deshacer la decisión que terminó la partida quita `castle_end_pending` con el resto de la receta; revertir la victoria en TM también lo quita.
- Interfaz: una barra «The game has ended» para todos; para el moderador, el botón «Confirm the end» con aviso de que es definitivo. El botón de deshacer desaparece al completarse.
- **Efecto en las partidas en curso:** al desplegarlo, toda partida con moderador que termine quedará pendiente hasta que su moderador confirme.
- Pruebas: `tests/test_game_end_confirm.py` (6) y las de los cuatro caminos (`test_game_endings.py`, `test_seed_lifecycle.py`, `test_tm_victory_log_order.py`), que ahora pasan por la confirmación.

## 17. Lo que hizo el PR 5 (el reproductor y la poda)

- El deshacer y la confirmación ya eran peticiones registradas; el reproductor las juega como cualquier otra. Un solo ajuste: la copia numera sus comandos desde 1 a partir de la instantánea de la que parte, así que `to_seq` y `expect_last` se desplazan por esa diferencia (`replay._undo_body_here`). Las recetas existen en la copia porque el registrador las genera al reproducir los comandos anteriores; los dados siguen adelante igual que en el original.
- Probado con `tests/test_undo_replay.py`: una partida con un deshacer de dos decisiones, una tirada nueva, un rehacer, el final pendiente y su confirmación se reproduce exacta, en SQLite y en Postgres 16.
- Poda (7.4): al cerrarse el comando que deja la partida `completed`, sus recetas se borran (`undo_steps.prune`, envuelto en `try/except` como el resto del registrador). Con el final pendiente se conservan, porque todavía se puede deshacer.
- `tests/undo_chain_check.py` ya no exige recetas a una partida terminada; exige que no le quede ninguna.

