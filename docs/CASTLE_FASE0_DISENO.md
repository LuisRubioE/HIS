# CASTLE Fase 0: azar determinista y registro de comandos

Documento de diseño. Estado: **implementada** (PR 1 a 6). Diseño sobre `develop` en `8511b78`, implementación sobre `548d119`. Lo que cambió al implementarla está en la sección 10.

Decisiones ya tomadas:

- La grabación (`record`) se activa en **todos los tipos de juego**, no solo en Tanto Monta. Es previsible que PIP e IE sigan el mismo camino que TM y que se añadan juegos nuevos.
- VQ probablemente saldrá de CASTLE cuando exista en Rally the Troops. El diseño debe permitir retirar un tipo de juego sin perder su historia (5.9).

## 1. Contexto y objetivo

CASTLE quiere ir automatizando Tanto Monta hasta poder hacer cumplir sus reglas, como hace Rally the Troops. Ese camino exige tres capacidades que hoy no existen:

1. **Reproducir** una partida: volver a obtener exactamente el mismo estado a partir de su historia.
2. **Verificar** una corrección de reglas contra partidas reales.
3. **Depurar** un error con sus datos exactos, incluidas las tiradas.

La Fase 0 pone los cimientos de esas capacidades **sin cambiar nada de lo que ve el jugador**:

- un generador de azar determinista, con semilla secreta por partida;
- un registro de comandos (`castle_commands`) que anota cada petición que cambia el estado de una partida, incluidas las ediciones libres del mapa;
- una huella (hash) del estado antes y después de cada comando, y una foto completa del estado en momentos clave.

Lo que la Fase 0 **no** hace: no vuelve puro el motor, no hace cumplir ninguna regla nueva y no permite todavía volver a ejecutar una partida completa de forma automática. Eso es la Fase 1. Lo que sí consigue es que, a partir del día en que se active, cada partida quede grabada de forma que la Fase 1 pueda aprovecharla.

## 2. Lo que hay hoy (verificado en el código)

| Hecho | Dónde |
|---|---|
| 37 llamadas a `random` repartidas en 4 archivos: 30 en el motor, 3 en `games.py`, 1 en `headlines.py` y 3 en `tm_diplomacy.py` | `grep -n "random\." backend/app/castle` |
| Ninguna semilla se guarda. Las tiradas solo quedan como texto en el diario | p. ej. `deck_engine.py`, `_tm_winter_upkeep`, `tm_combat_roll` |
| Varias elecciones al azar se hacen sobre consultas **sin `ORDER BY`**, así que el resultado depende del orden en que Postgres devuelva las filas | p. ej. `_ie_shuffle_ng` (`deck_engine.py`, `q.all()` y luego `random.shuffle(positions)`) |
| Todos los routers de partida pasan por `lock_game_for_write`, que bloquea la fila de la partida en cada escritura. La excepción es `cards.py`, que solo toca el catálogo | `main.py` (bloque `_castle_write_lock`) |
| Las escrituras se confirman en los routers (146 `db.commit()`). El motor casi nunca confirma (1 vez) | `castle/routers/*.py` |
| `GET /games/{id}` **escribe**: `_heal_orphan_committed_cards` repara cartas y confirma, sin bloqueo y fuera de cualquier registro | `routers/games.py` |
| El estado de una partida está repartido entre `game_variables` (JSON), jugadores, instancias de cartas y tablas de fases | `castle/models.py` |
| Los datos privados de `game_variables` se ocultan por **lista negra** (`tm_resp_cfg`, `tm_esp_private`) | `castle/schemas.py`, `_scrub_game_variables` |
| Una victoria declarada puede revertirse y la partida vuelve a quedar activa | `deck_engine.tm_revert_victory` |
| Los respaldos copian una lista fija de tablas | `routers/admin_import.py`, `BACKUP_TABLES` |
| Las tablas nuevas se crean con DDL explícito en `main.py` (Postgres) y `create_all` (SQLite). Alembic figura en `requirements.txt` pero no se usa | `main.py` |

## 3. Decisiones de diseño

| # | Decisión | Motivo |
|---|---|---|
| D1 | Un comando es **una petición HTTP de escritura sobre una partida**. Las cascadas automáticas (el Invierno que corre solo, las rendiciones que se leen del mapa) forman parte del comando que las desencadenó | Las cascadas son consecuencias deterministas; no hace falta grabarlas aparte |
| D2 | El registro se captura **sin tocar los 172 endpoints**: se amplía la dependencia que ya bloquea la partida y se escucha `before_commit` de SQLAlchemy | El comando se escribe en la misma transacción que el cambio: o quedan los dos, o ninguno |
| D3 | El azar usa un generador **basado en contador** (HMAC-SHA256 sobre semilla, época y contador). No se usa el `random` de Python | Reproducible entre versiones de Python y con un estado que es solo un número |
| D4 | La semilla vive en una **tabla aparte** (`castle_game_rng`), nunca en `game_variables` | `game_variables` viaja al cliente. La lista negra es frágil y una semilla filtrada deja predecir todos los dados |
| D5 | Al crear la semilla se publica su compromiso (`sha256(semilla)`) en el diario. Al terminar la partida se revela la semilla. Si la partida se reactiva, se abre una **época nueva** con semilla nueva | Cualquiera puede verificar los dados al final. Las épocas evitan que una victoria revertida deje expuesta una semilla todavía en uso |
| D6 | Toda lista que se pasa al generador debe estar en **orden canónico**: o se da `key=` o los elementos son primitivos | Así la elección no depende del orden de las filas en la base de datos |
| D7 | Para las ediciones libres se guarda el **efecto** (el cambio realmente aplicado tras la fusión a tres vías), no solo la intención | Una edición libre se puede volver a aplicar aunque `merge3` cambie en el futuro |
| D8 | Solo se registran los comandos **aplicados**. Si la petición falla y se revierte, el comando desaparece con ella | Simplicidad. Los rechazos se cuentan en los logs del servidor |
| D9 | `castle_games` gana un `state_version` que sube con cada comando | Base para el control optimista de concurrencia de fases posteriores y para un token de sincronización más barato |
| D10 | Se graba en todos los tipos de juego. Lo que cambia de un juego a otro (tablas de fases propias, ediciones libres, claves privadas) se declara en un **registro de tipos de juego** y no se reparte en condicionales (5.8) | Añadir un juego nuevo, o retirar VQ, toca una entrada del registro y no el mecanismo de grabación |
| D11 | La revelación de la semilla y la apertura de una época nueva se deciden en **un solo punto**: el `before_commit` detecta el paso de `status` a `completed` y `rng_for` abre época nueva si la última ya está revelada | No depende de enganchar cada camino que termina o reactiva una partida, ni de los que se añadan en el futuro |

## 4. El generador de azar

### 4.1 Interfaz

Nuevo módulo `backend/app/castle/rng.py`. Esta implementación de referencia está probada (ver 4.4).

```python
import hashlib
import hmac
from typing import Callable, Iterable, Optional, TypeVar

T = TypeVar("T")
_DOMAIN = b"castle-rng/v1"
_PRIMITIVE = (int, str, tuple)


class GameRng:
    """Deterministic, counter-based random source for one game.

    Each value is HMAC-SHA256(seed, domain | epoch | counter), so the stream
    is reproducible from (seed, epoch, counter) alone. Never use the stdlib
    `random` module in game code."""

    def __init__(self, seed: bytes, epoch: int = 0, counter: int = 0):
        if len(seed) != 32:
            raise ValueError("seed must be 32 bytes")
        self._seed, self.epoch, self.counter = seed, epoch, counter
        self.draws: list = []          # audit trail for the current command

    def _next_u64(self) -> int:
        msg = _DOMAIN + self.epoch.to_bytes(4, "big") + self.counter.to_bytes(8, "big")
        self.counter += 1
        return int.from_bytes(hmac.new(self._seed, msg, hashlib.sha256).digest()[:8], "big")

    def below(self, n: int) -> int:
        """Uniform integer in [0, n), without modulo bias (rejection sampling)."""
        if n <= 0:
            raise ValueError("n must be positive")
        limit = (1 << 64) - ((1 << 64) % n)
        while True:
            x = self._next_u64()
            if x < limit:
                return x % n

    def die(self, sides: int = 6, *, why: str = "") -> int: ...
    def dice(self, count: int, sides: int = 6, *, why: str = "") -> list[int]: ...
    def choice(self, items: Iterable[T], *, key: Optional[Callable] = None, why: str = "") -> T: ...
    def shuffled(self, items: Iterable[T], *, key: Optional[Callable] = None, why: str = "") -> list[T]: ...
    def sample(self, items: Iterable[T], k: int, *, key: Optional[Callable] = None, why: str = "") -> list[T]: ...
```

Reglas de uso:

- `why` es una etiqueta para auditoría, por ejemplo `"18.5 plague, Granada"`. Se guarda en `castle_commands.rng_draws`.
- `choice`, `shuffled` y `sample` ordenan primero por `key`. Si no se da `key`, los elementos deben ser `int`, `str` o `tuple`; en otro caso se lanza `TypeError`. Con objetos ORM siempre se usa `key=lambda i: i.id`.
- `shuffled` devuelve una lista nueva (Fisher-Yates) y no modifica la original. Eso evita el patrón actual de barajar `positions` y emparejarlo con filas sin orden.
- El rechazo por sesgo puede consumir más de un valor del contador. No pasa nada: el resultado sigue siendo determinista.

### 4.2 Cómo se obtiene en el código

```python
# backend/app/castle/rng.py
def rng_for(db: Session, game: CastleGame) -> GameRng:
    """The game's generator for this request. Creates the seed (epoch 0) on
    first use and publishes its commitment in the journal. The same object is
    returned for the whole request (cached in db.info), and its counter is
    written back to castle_game_rng when the session commits."""
```

- La fila de la partida ya está bloqueada por `lock_game_for_write`, así que dos peticiones nunca consumen el mismo contador.
- El contador se escribe de vuelta en el `before_commit` (ver 5.4), en la misma transacción.
- Las funciones del motor reciben el generador, no lo crean. Por ejemplo, `tm_combat_roll(kind, att, dfn, ..., rng)`. Así, en la Fase 1 basta con cambiar quién se lo pasa.

### 4.3 Semilla, compromiso y épocas

```sql
CREATE TABLE castle_game_rng (
    game_id      INTEGER NOT NULL REFERENCES castle_games(id) ON DELETE CASCADE,
    epoch        INTEGER NOT NULL DEFAULT 0,
    seed         BYTEA   NOT NULL,              -- 32 bytes, secrets.token_bytes(32)
    commitment   CHAR(64) NOT NULL,             -- sha256(seed), published at creation
    counter      BIGINT  NOT NULL DEFAULT 0,
    created_at   TIMESTAMPTZ NOT NULL DEFAULT now(),
    revealed_at  TIMESTAMPTZ NULL,              -- set when the game ends
    PRIMARY KEY (game_id, epoch)
);
```

- **Al crear la semilla** se escribe en el diario `rng_committed {epoch, commitment}`, que es público.
- **Al terminar la partida** se escribe `rng_revealed {epoch, seed_hex}`. Con la semilla, cualquier jugador puede recalcular todos los dados de esa época.
- **Si la partida se reactiva**, se abre la época `n + 1` con semilla nueva y se publica su compromiso. La época revelada ya no se usa.
- **Dónde se decide (D11).** El `before_commit` compara el `status` del inicio del comando con el del final. Si pasó a `completed`, revela la época actual. `rng_for` nunca entrega una época revelada: si la última lo está, crea la siguiente. Así no importa por qué camino termine o se reactive una partida. Los caminos conocidos hoy, como referencia para las pruebas:
  - terminan la partida: `tm_watch_autowin` (victoria automática de TM), `_advance_war_turn` (fin de la guerra en IE), y `_advance_turn` por victoria o por límite de turnos;
  - la reactiva: `tm_revert_victory`;
  - `restore_deleted_game` no necesita época nueva, porque borrar no revela la semilla.
- La semilla **nunca** sale por la API ni entra en `game_variables`, y los endpoints de administración no la exponen mientras no esté revelada. Hay que añadir `castle_game_rng` a `BACKUP_TABLES`; los respaldos ya van cifrados.

### 4.4 Pruebas hechas a la implementación de referencia

Se ejecutaron en un entorno aislado, sin tocar el repositorio:

- Dos generadores con la misma semilla producen las mismas 50 tiradas. Retomar desde un contador dado reproduce la secuencia.
- 600 000 tiradas de d6: cada cara entre 16,63 % y 16,71 % (el ideal es 16,67 %).
- 120 000 barajadas de 3 elementos: las 6 permutaciones aparecen entre 19 843 y 20 133 veces cada una (el ideal es 20 000).
- `choice([object()])` sin `key` lanza `TypeError`.
- Épocas distintas con la misma semilla dan secuencias distintas.

### 4.5 Migración de las 37 llamadas

| Archivo | Llamadas | Notas |
|---|---|---|
| `routers/games.py` | 3 | `POST /dice` primero: es el caso más simple y el más visible |
| `routers/headlines.py` | 1 | d6 del rango 2 |
| `tm_diplomacy.py` | 3 | Rescate y beneficio (9.3) e intervención de menores (9.4) |
| `deck_engine.py`, funciones TM | 13 | Invierno, combate, recursos, Mesta, líderes |
| `deck_engine.py`, funciones PIP | 6 | Mortalidad, cónclave, Civitate, macedonios |
| `deck_engine.py`, funciones comunes, VQ e IE | 11 | **Barajado del mazo** (`_shuffle_deck`, `reshuffle_deck`), descarte al azar, tableros de España y Portugal, National Goals |

En cada llamada se revisa además que la lista venga **ordenada**. Una prueba automática (5.7) impide que vuelva a aparecer `import random` dentro de `backend/app/castle/`, salvo en `rng.py`.

Orden de las tandas: primero las funciones **comunes** (barajado del mazo y descarte al azar), porque las usan los cuatro juegos; luego TM, PIP e IE; **VQ al final**. Aunque VQ vaya a salir, sus llamadas también se migran: son pocas, y una excepción en la prueba de `random` sería una puerta abierta para el siguiente juego.

## 5. El registro de comandos

### 5.1 Esquema

```sql
ALTER TABLE castle_games ADD COLUMN state_version INTEGER NOT NULL DEFAULT 0;

CREATE TABLE castle_commands (
    id             BIGSERIAL PRIMARY KEY,
    game_id        INTEGER NOT NULL REFERENCES castle_games(id) ON DELETE CASCADE,
    seq            INTEGER NOT NULL,          -- 1..n per game, no gaps
    kind           VARCHAR(12) NOT NULL,      -- action | free_edit | moderator | system | admin
    verb           VARCHAR(80) NOT NULL,      -- "<router>.<endpoint>", e.g. "gameplay.tm_spring_deploy"
    http_method    VARCHAR(8)  NOT NULL,
    route          VARCHAR(200) NOT NULL,     -- path template, e.g. /api/castle/games/{game_id}/variables
    args           JSONB NOT NULL,            -- path + query params + body (large values digested, 5.3)
    effect         JSONB NULL,                -- what actually changed in game_variables (5.3)
    actor_user_id  INTEGER NULL REFERENCES users(id) ON DELETE SET NULL,
    actor_role     VARCHAR(30) NULL,          -- faction acted as, "moderator", "admin" or "system"
    request_id     VARCHAR(64) NULL,          -- X-Castle-Request-Id sent by the client
    state_version  INTEGER NOT NULL,          -- castle_games.state_version after this command
    hash_before    CHAR(64) NULL,
    hash_after     CHAR(64) NULL,
    chain_ok       BOOLEAN NULL,              -- hash_before = hash_after of seq - 1
    rng_epoch      INTEGER NULL,
    rng_from       BIGINT NULL,               -- counter before the command
    rng_to         BIGINT NULL,               -- counter after (draws consumed = rng_to - rng_from)
    rng_draws      JSONB NULL,                -- [[why, kind, value], ...]
    created_rows   JSONB NULL,                -- {"castle_game_card_instances": [ids], ...}
    log_seq_from   INTEGER NULL,              -- castle_action_log rows written by this command
    log_seq_to     INTEGER NULL,
    env            JSONB NOT NULL,            -- {"code": git sha, "catalog": digest, "schema": 1}
    duration_ms    INTEGER NULL,
    created_at     TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT uq_castle_commands_game_seq UNIQUE (game_id, seq)
);
CREATE UNIQUE INDEX uq_castle_commands_game_request
    ON castle_commands (game_id, request_id) WHERE request_id IS NOT NULL;

CREATE TABLE castle_snapshots (
    id            BIGSERIAL PRIMARY KEY,
    game_id       INTEGER NOT NULL REFERENCES castle_games(id) ON DELETE CASCADE,
    command_seq   INTEGER NOT NULL,           -- state AFTER this command (0 = before the first)
    reason        VARCHAR(12) NOT NULL,       -- genesis | turn | manual
    state         JSONB NOT NULL,             -- the fingerprint document (5.2)
    state_hash    CHAR(64) NOT NULL,
    created_at    TIMESTAMPTZ NOT NULL DEFAULT now()
);
CREATE INDEX idx_castle_snapshots_game ON castle_snapshots (game_id, command_seq);
```

En SQLite (local) se usa `JSON` en lugar de `JSONB` mediante `JSON().with_variant(JSONB, "postgresql")`, y `BLOB` en lugar de `BYTEA`.

Significado de los campos menos obvios:

- **`kind`** sale de una tabla en código. Es `free_edit` para `games.update_variables` y las demás ediciones libres del tablero; `moderator` cuando `actor_role` es moderador; `admin` para `admin/*`; `system` para reparaciones automáticas; `action` en cualquier otro caso.
- **`verb`** se arma con el módulo del router y el nombre de la función del endpoint. Si se renombra un endpoint, se añade un alias, para que los comandos viejos sigan identificándose.
- **`env.code`** es el commit desplegado. Hay que verificar que Railway exponga `RAILWAY_GIT_COMMIT_SHA` en este proyecto; si no, se usa una variable puesta en el build. **`env.catalog`** es una huella del catálogo de cartas del tipo de juego, porque el catálogo se puede reimportar y también es una entrada de las reglas.
- **`created_rows`** guarda los ids que la base de datos asignó durante el comando. En la Fase 1, al volver a ejecutar en otra base, los ids serán distintos y habrá que traducirlos.

### 5.2 La huella del estado

`state_fingerprint(db, game) -> (hash, document)` arma un JSON canónico (claves ordenadas, sin espacios) con:

- de `castle_games`: `status`, `current_turn`, `max_turns`, `game_variables` completo (incluidas las claves privadas) y si está borrada;
- de `castle_game_state`: `current_turn`, `active_phase`, `papal_ally_player_id` y `extra_state`;
- los jugadores ordenados por id: `faction`, `user_id`, `seat_order`, `status`, `current_vp`, `cards_next_turn`, `passed_current_turn` y `extra_state`;
- las instancias de cartas ordenadas por id: `card_id`, `deck_type`, `state`, `secret`, `draw_order`, `held_by_player_id`, `turn_entered` y `loot_container`;
- las fases de diplomacia, headlines y edictos con sus propuestas y envíos, y las cartas mostradas;
- del generador, la época y el contador (**nunca la semilla**).

Se excluyen todas las marcas de tiempo (`*_at`), el nombre de la partida y el diario. Las marcas de tiempo no son deterministas y el diario es narración derivada.

`_compute_sync_token` ya calcula una huella parecida para el refresco automático. Conviene que los dos compartan el código que arma el documento.

### 5.3 Argumentos y efecto de las ediciones libres

El `PATCH /variables` de Tanto Monta manda `tm_markers` completo, unos 20 a 30 KB, y además su `base`. Guardarlo tal cual por cada movimiento haría crecer la tabla demasiado. Por eso:

- **`args`**: cualquier valor de más de 4 KB se sustituye por `{"$digest": sha256, "$size": bytes}`. La intención queda identificada pero no se copia entera.
- **`effect`**: la diferencia entre el `game_variables` anterior y el resultante, por clave:
  - `{"set": {clave: valor}}` para valores pequeños y `{"del": [clave]}` para claves borradas;
  - para listas grandes, `{"list": {clave: {"removed": [...], "added": [...]}}}` como multiconjunto, con el mismo criterio que ya usa `merge3`.

  Un movimiento en el mapa se reduce así a unos cientos de bytes.

Además, Postgres comprime automáticamente los JSONB de más de unos 2 KB.

### 5.4 Cómo se captura

1. **Dependencia.** `lock_game_for_write` pasa a llamarse `command_context` (se conserva el nombre viejo como alias). En cada petición de escritura sobre una partida:
   - toma el bloqueo de fila, como hoy;
   - guarda en `db.info["castle_cmd"]` el verbo, la ruta, los argumentos (lee el cuerpo con `await request.body()`, que Starlette deja en caché), el actor, el `X-Castle-Request-Id`, la hora de inicio, una copia de `game_variables` y `hash_before`.
2. **`after_flush`.** Anota los ids nuevos de las tablas CASTLE en `created_rows`.
3. **`before_commit`.** Si la sesión tiene un comando pendiente:
   - hace `flush`;
   - calcula `hash_after` y `effect`;
   - escribe el contador del generador y sube `state_version`;
   - inserta la fila con `seq = max(seq) + 1` (es seguro porque la partida está bloqueada);
   - calcula `chain_ok` comparando con el `hash_after` anterior.
4. **Varias confirmaciones en una misma petición.** La primera inserta la fila; las siguientes la actualizan (`hash_after`, `rng_to`, `effect` acumulado). Una petición sigue siendo un solo comando.
5. **Si nada cambió** (las dos huellas coinciden y no se escribió diario), no se inserta fila.

La única pieza que toca el cliente es `castle-api.js`, que añade la cabecera `X-Castle-Request-Id` con un UUID por petición. El jugador no nota nada.

### 5.5 Fotos del estado

Se guarda una foto en `castle_snapshots`:

- **`genesis`**: el estado antes del primer comando registrado de cada partida. Para las partidas que ya están en curso cuando se active la Fase 0, ese es el punto de partida de su historia reproducible.
- **`turn`**: cada vez que cambia `current_turn`.
- **`manual`**: a petición del administrador.

### 5.6 Escrituras fuera de comandos

`chain_ok = false` revela que el estado cambió por fuera del registro. Fuentes conocidas:

- **`_heal_orphan_committed_cards` en `GET /games/{id}`.** Propuesta: cuando haya algo que reparar, que tome el bloqueo y se registre como comando `system.heal_orphan_cards`.
- **La restauración de respaldos** (`admin_import`). Tras restaurar se toma una foto `manual` de cada partida y la cadena vuelve a empezar desde ahí.
- **Ediciones directas en la base de datos.** Quedan detectadas, que es lo que se busca.

### 5.7 Pruebas que entran en la Fase 0

Hoy el repositorio no tiene pruebas. Se añade `backend/tests/` con pytest y SQLite en memoria:

- **`test_rng.py`**: vectores conocidos (semilla fija → primeras tiradas fijas), uniformidad, épocas y el `TypeError` sin `key`.
- **`test_no_stdlib_random.py`**: falla si aparece `random.` o `import random` en `backend/app/castle/` fuera de `rng.py`.
- **`test_commands.py`**, con `TestClient`:
  - una tirada de dados crea un comando con `rng_to - rng_from = n`;
  - un `PATCH /variables` crea un `free_edit` con `effect`;
  - una petición que falla no deja comando;
  - la cadena `hash_before`/`hash_after` es continua.

### 5.8 Registro de tipos de juego

La grabación es común a todos los juegos, pero cada juego aporta piezas propias. Para no llenar el mecanismo de condicionales `if game.game_type_code == ...`, se declaran en un registro, `backend/app/castle/game_types.py`:

```python
@dataclass(frozen=True)
class GameTypeSpec:
    code: str                                   # "tm", "pip", "ie", "vq", ...
    name: str                                   # "Tanto Monta"
    free_edit_verbs: frozenset[str]             # verbs recorded as kind="free_edit"
    private_gv_keys: frozenset[str]             # never sent to clients, e.g. {"tm_esp_private"}
    fingerprint_extra: Callable[[Session, CastleGame], dict] | None = None
    retired: bool = False                       # still readable, no new games (5.9)

GAME_TYPES: dict[str, GameTypeSpec] = {
    "tm":  GameTypeSpec("tm",  "Tanto Monta", ...),
    "pip": GameTypeSpec("pip", "Primus Inter Pares", ...),
    "ie":  GameTypeSpec("ie",  "Imperial Elegy", ...),
    "vq":  GameTypeSpec("vq",  "Virgin Queen", ...),
}
```

- **`fingerprint_extra`** añade a la huella el estado que solo existe en un juego, por ejemplo las tablas de edictos de PIP o de headlines de TM. La huella común (5.2) cubre lo compartido.
- **`private_gv_keys`** recoge en un solo lugar las claves que hoy oculta `_scrub_game_variables`. En la Fase 0 solo se usa para no exponerlas si algún día los comandos se muestran por la API (por ejemplo, en un visor de repeticiones). En la Fase 1 se convierte en la base de la vista por lista blanca.
- **Un juego nuevo** necesita una entrada en el registro y nada más para quedar grabado desde su primera partida. Una prueba comprueba que todo `game_type_code` que exista en `castle_games` tenga su entrada.

### 5.9 Retirada de un tipo de juego (previsto para VQ)

`castle_commands`, `castle_snapshots` y `castle_game_rng` borran en cascada con la partida. Si un día se borran las partidas de VQ, se pierde su historia. Por eso, retirar un tipo de juego sigue estos pasos:

1. Marcar `retired=True` en el registro. No se pueden crear partidas nuevas de ese tipo, pero las existentes se pueden leer.
2. Revelar la semilla de las partidas que queden abiertas, ya que no se van a jugar más.
3. Exportar cada partida (fila de la partida, jugadores, cartas, diario, comandos, fotos y semillas) a un archivo JSON cifrado con la misma clave de los respaldos (`BACKUP_ENCRYPTION_KEY`).
4. Solo entonces, si se quiere, borrar las partidas de la base.

El script de exportación entra en el PR 5 (sección 7), porque comparte formato con los respaldos.

## 6. Volumen estimado

No tengo cifras reales de producción, así que esto es una estimación que **hay que medir**. La medida es fácil: `SELECT game_id, count(*) FROM castle_action_log GROUP BY game_id` da el orden de magnitud de las acciones por partida.

Con supuestos razonables (entre 2 000 y 5 000 comandos por partida, de 1 a 3 KB cada uno tras digerir los argumentos y comprimir), salen **de 5 a 15 MB por partida**, más alrededor de 1 MB de fotos (una por turno, de 50 a 150 KB). El costo de calcular dos huellas por escritura también hay que medirlo en staging antes de activarlo en producción. Si resulta caro, `hash_before` puede calcularse solo en una muestra de comandos.

## 7. Plan de entrega

Cada paso es un PR independiente sobre `develop`.

| PR | Contenido | Criterio de aceptación |
|---|---|---|
| 1 | `castle/rng.py` y `test_rng.py`, sin conectar a nada | Pruebas en verde |
| 2 | Tablas `castle_game_rng`, `castle_commands` y `castle_snapshots`; columna `state_version`; las tres tablas en `BACKUP_TABLES` | Arranque limpio en SQLite y en Postgres de staging; respaldo y restauración incluyen las tablas |
| 3 | Registro de tipos de juego (5.8), `state_fingerprint`, `command_context`, los oyentes `before_commit` y `after_flush`, la foto `genesis` y `X-Castle-Request-Id` en `castle-api.js`. Detrás de `CASTLE_COMMANDS=off\|record`, que en `record` graba **los cuatro juegos** | Una partida de staging de cada juego (TM, PIP, IE y VQ) con `record`, sin cambios visibles y con `chain_ok` siempre verdadero salvo causas conocidas |
| 4 | Migración de las 37 llamadas al generador, en tandas: funciones comunes y dados; TM; PIP; IE; VQ. Cada tanda revisa el orden de las listas | `test_no_stdlib_random.py` en verde; el arnés de bots juega una partida de PIP sin errores |
| 5 | Compromiso y revelación de la semilla con épocas, decididas en un solo punto (D11); `_heal_orphan_committed_cards` como comando; script de exportación para retirar un tipo de juego (5.9) | Una partida terminada por cada uno de los cinco caminos conocidos publica su semilla; una victoria revertida abre época nueva; un script de verificación recalcula los dados del diario |
| 6 (opcional) | Línea base de Alembic, marcada sobre la base de producción | Migraciones posteriores sin DDL a mano en `main.py` |

## 8. Riesgos y preguntas abiertas

1. **Latencia.** Dos huellas por escritura leen todas las cartas de la partida. Hay que medirlo (5.4, 6).
2. **Ids y marcas de tiempo.** Al volver a ejecutar comandos en otra base, los ids y las horas no coinciden. Para eso están `created_rows` y la exclusión de `*_at`, pero la traducción de ids es trabajo de la Fase 1.
3. **Orden de las consultas.** Cualquier código que dependa del orden de filas sin `ORDER BY`, aunque no use azar, rompe la reproducibilidad. La migración del PR 4 revisa los casos ligados al azar; los demás saldrán como divergencias de huella en la Fase 1.
4. **Fuentes de no determinismo además del azar**: `datetime.now()` usado en decisiones (hay 39 usos en el motor, la mayoría para marcar horas) y el catálogo de cartas reimportado a mitad de partida (cubierto por `env.catalog`).
5. **Revelar la semilla.** Queda cubierto por D11: la revelación se decide al ver el cambio de `status` y `rng_for` nunca entrega una época revelada, sea cual sea el camino. El único hueco sería código que tire dados **sin** pasar por `rng_for`, y eso lo impide la prueba de `random`.
6. **Grabar los cuatro juegos multiplica el volumen.** La estimación de la sección 6 es por partida; el total depende de cuántas partidas haya en curso de cada juego. Se mide en staging durante el PR 3.

## 9. Lo que habilita la Fase 0

- **Auditoría exacta.** Cada cambio de estado queda con su autor, sus argumentos, sus dados y sus huellas.
- **Dados verificables por los jugadores** al terminar la partida.
- **Un corpus de partidas reales**, grabado desde el primer día, para las pruebas de regresión y la reejecución de la Fase 1.
- **Detección de escrituras fuera de banda** mediante la cadena de huellas.
- **Base para la Fase 1**: el núcleo puro solo tendrá que recibir `(estado, comando, generador)` en lugar de `(db, game)`, y su resultado podrá compararse con las huellas ya grabadas.

## 10. Estado de la implementación

Código: `backend/app/castle/rng.py`, `commands.py`, `fingerprint.py`, `effect.py`, `game_types.py`, `verify_rng.py`, `retire_game_type.py`. Pruebas: `backend/tests/` (pytest; SQLite por defecto, Postgres con `CASTLE_TEST_DATABASE_URL`). Se ejecutan con `cd backend && pip install -r requirements-dev.txt && pytest`.

Diferencias con el diseño:

- `castle_game_rng` lleva una columna `id` y la unicidad va en `(game_id, epoch)`. Así encaja con la resincronización de secuencias de los respaldos, que asume una columna `id`.
- **La creación de una partida es su primer comando** (`kind = "setup"`, `games.create_game`), porque ahí se hacen los primeros barajados. Para las partidas nuevas, la foto `genesis` es el estado tras ese comando (`command_seq = 1`). Para las partidas anteriores a la Fase 0, es el estado antes de su primer comando registrado (`command_seq = 0`).
- **Un comando sin cambios no se graba**: si la huella no cambia y no hubo tiradas, no hay fila. Los mensajes del chat no son comandos.
- **Un fallo del registrador no bloquea la partida**: se escribe en un savepoint; si falla, el cambio se confirma sin su comando, el error queda en el log del servidor y el siguiente comando muestra `chain_ok = false`.
- **La huella se lee con consultas Core**, no con objetos ORM. En una partida de tamaño real (unas 300 cartas, un tablero de 23 KB), la grabación añade unos 22 ms por escritura en un Postgres local, con un máximo de 59 ms. En Railway hay que sumar la latencia de red de unas 20 consultas.
- **Orden no determinista corregido además del previsto**: los dados del cónclave de PIP recorrían un `frozenset`, cuyo orden cambia entre procesos de Python, y el barajado recorría los tipos de mazo tal como los devolvía un `DISTINCT` sin orden.
- **`sample` anota también el tamaño de la población** (`sample/k/n`), para que la verificación pueda repetirlo.
- **Las restauraciones de respaldo** no necesitan foto `manual`: el respaldo incluye las tablas de comandos y fotos, así que la cadena se restaura coherente con el estado.

Herramientas:

- `python -m app.castle.verify_rng GAME_ID ...` repite todas las tiradas desde la semilla y comprueba valores, contadores y compromiso. Lee la semilla de la base, así que la usa quien opera el servidor. Para que un jugador pudiera verificar solo con el diario, este tendría que publicar la posición del contador de cada tirada; queda para una fase posterior.
- `python -m app.castle.retire_game_type CODE --out FICHERO [--reveal-open]` aplica la sección 5.9.

Hallazgos ajenos a la Fase 0, que no se tocaron:

- La aplicación no arranca sobre una base vacía: la migración de `main.py` da por hecho que las tablas ya existen. Las pruebas crean las tablas antes de arrancar.

Completado después:

- **Alembic (PR 6)**: ver `docs/MIGRATIONS.md`. La revisión inicial no cambia nada; el arranque la registra sola.
- **Fotos manuales**: `POST /api/castle/games/{id}/admin/snapshot` (moderador o administrador). Devuelve solo la huella; la foto no sale del servidor.
- **Verificación por los jugadores**: `GET /api/castle/games/{id}/dice-audit` entrega, solo para las series ya reveladas, la semilla y cada tirada con su posición. La página `/castle/verify.html?game=ID`, enlazada desde la línea del diario que revela la semilla, recalcula todo en el navegador del jugador. `verify_rng --audit` hace lo mismo sin base de datos.
- **Los cuatro caminos que terminan una partida** (victoria automática de TM, fase de victoria de TM, fin de la Gran Guerra de IE, último turno) y el botón real de revertir la victoria de TM tienen pruebas.
- **Integración continua**: `.github/workflows/castle-tests.yml` ejecuta las pruebas en SQLite y en Postgres 16 en cada push y cada pull request.

- **Oculto a los jugadores por ahora**: las líneas del diario que sellan y revelan la semilla, y la auditoría de dados, solo las ven los administradores mientras `CASTLE_DICE_SEAL_PUBLIC` no esté activado. El sello se sigue haciendo y guardando.

- **Lecturas que escriben** (añadido en la Fase 1): una petición de lectura que escribe en la partida queda registrada como comando de tipo `read`. Ver `docs/CASTLE_FASE1_DISENO.md`, sección 9.

Decidido no hacer:

- **Unificar el token de sincronización con la huella** (sección 5.2). El token decide cuándo se refresca la pantalla de los jugadores y hoy funciona; la huella pesa más y depende de que la grabación esté activa. El beneficio no compensa el riesgo.

Pendiente de quien opera staging y producción:

- Medir en Railway la latencia que añade la grabación y el volumen de `castle_commands` (sección 6).
- Comprobar que `env.code` no salga `unknown` (`SELECT DISTINCT env->>'code' FROM castle_commands`).
- Si se quiere, una partida completa del arnés de bots (tiene coste).

