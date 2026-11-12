# CASTLE Fase 1: reproducir las partidas y aislar las reglas

Documento de diseño. Estado: **propuesta**. Base: `develop` en `9399636` (Fase 0 completa). Continúa `docs/CASTLE_FASE0_DISENO.md`.

## 1. Objetivo

La Fase 0 graba cada partida: comandos, tiradas, huellas del estado y fotos. La Fase 1 usa esa grabación para dos fines, por este orden:

1. **Reproducir.** Volver a ejecutar la historia de una partida real y comprobar, comando a comando, que se llega exactamente al mismo estado. Es la herramienta que mide si CASTLE es determinista, que convierte cada partida jugada en una prueba de regresión y que protege cualquier refactorización posterior.
2. **Aislar las reglas de Tanto Monta.** Separar las reglas del almacenamiento: funciones que reciben un estado y devuelven otro, sin tocar la base de datos, empezando por un subsistema. Es el primer paso real hacia hacer cumplir las reglas.

Lo que la Fase 1 **no** hace: no hace cumplir ninguna regla nueva, no cambia lo que ve el jugador y no cambia dónde se guardan los datos.

## 2. Por qué en este orden

Separar las reglas sin un reproductor es operar a ciegas: no hay forma de demostrar que el código nuevo hace lo mismo que el viejo. Con el reproductor, cada paso de la separación se valida contra todas las partidas reales grabadas hasta ese día. Por eso el reproductor va primero y necesita historia grabada: conviene empezar con unas semanas de partidas de staging y, mejor aún, de producción.

## 3. Lo que hay hoy (verificado en el código)

| Hecho | Consecuencia para la Fase 1 |
|---|---|
| Cada comando guarda su verbo, ruta, argumentos, actor, tiradas, filas creadas y huellas | Base del reproductor |
| Los argumentos de más de 4 KB se guardan como huella (`$digest`), no enteros | Un comando así no se puede volver a ejecutar tal cual. Para las ediciones libres hay `effect`; para el resto, hay que medir si ocurre (sección 5.6) |
| **El motor lee el diario para decidir** en tres sitios: `_tm_resolve_count` (TM), `_pip_event_fired_this_turn` (PIP) y `_ottoman_can_intercept` (VQ) | El diario es estado, pero la huella lo excluye y las fotos no lo guardan. Hay que resolverlo (sección 6) |
| Los módulos más recientes de TM (`tm_spring.py`, `tm_diplomacy.py`, `tm_espionage.py`) ya tienen su propio estado en `game_variables` y casi no consultan la base | Son el mejor punto de partida para separar reglas (sección 7) |
| `tm_spring.py`: 744 líneas, 1 consulta, ningún dado | El candidato más sencillo |
| El Invierno de TM vive en `deck_engine.py` (9 900 líneas) | Se deja para después |
| 39 usos de `datetime.now` en el motor, casi todos para marcar horas (`played_at`, `drawn_at`) | Excluidos de la huella. Hay que confirmar que ninguno decide nada |

## 4. Decisiones de diseño

| # | Decisión | Motivo |
|---|---|---|
| E1 | El reproductor **vuelve a ejecutar las peticiones reales** contra una base temporal, a través de la propia aplicación, con la grabación activa | Reproduce exactamente el camino del jugador (endpoint, motor, registrador), sin reescribir nada para la ocasión. La huella que calcula la copia se compara con la grabada |
| E2 | La base temporal se construye desde la **foto `genesis`** de la partida, más el catálogo de cartas, la semilla, usuarios mínimos y el diario hasta ese punto | La foto ya contiene todas las filas de la partida, salvo marcas de tiempo, nombre y diario |
| E3 | Las ediciones libres se reproducen enviando el **resultado ya fusionado** (aplicando `effect`), sin `base` | La fusión a tres vías depende de lo que tenía el cliente; el resultado no. Los vigilantes del mapa (victoria automática, tratados) se siguen ejecutando |
| E4 | Los identificadores se **traducen**: el comando k creó ciertas filas en el original (`created_rows`) y crea las suyas en la copia; se emparejan en orden y se traducen en los argumentos de los comandos siguientes y al comparar huellas | En la copia, los identificadores nuevos no coinciden con los originales, porque en producción se intercalan con los de otras partidas |
| E5 | Dos modos: **fidelidad** (con el código del commit grabado en `env.code`) y **regresión** (con el código actual) | Fidelidad mide si CASTLE es determinista. Regresión responde si el código de hoy sigue jugando igual las partidas de ayer, y señala qué cambió cuando se corrige una regla a propósito |
| E6 | Las partidas grabadas se convierten en **casos de prueba congelados**, ejecutados por la integración continua | Cada partida jugada protege el código a partir de entonces |
| E7 | Las reglas se separan **sin cambiar el almacenamiento**: un adaptador lee de la base un estado en memoria y otro escribe el resultado | Mover los datos a un único documento JSONB es una decisión aparte y arriesgada; se puede tomar más adelante con el reproductor ya funcionando |
| E8 | El primer subsistema separado es **el Despliegue de Primavera de TM** (`tm_spring.py`); después la Diplomacia; el Invierno, al final | De menos a más riesgo. La Primavera no tira dados y casi no consulta la base |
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

Después de cada comando se compara la huella de la copia con `hash_after`. En la primera diferencia, el reproductor se detiene y muestra qué partes del documento difieren (jugadores, cartas, `game_variables`...) y en qué claves.

### 5.4 Resultado

Por comando: `OK`, `DIVERGE` (con el detalle) o `NO REPRODUCIBLE` (con la causa, por ejemplo argumentos resumidos en una huella). Al final, un resumen por partida. El código de salida es distinto de cero si algo diverge, para la integración continua.

### 5.5 Casos congelados

`python -m app.castle.replay export GAME_ID --out tests/replay_cases/...json` guarda en un solo fichero la foto `genesis`, los comandos, la semilla, el catálogo y el diario inicial. **Antes de guardarlo se anonimiza**: los usuarios pasan a llamarse `p1`, `p2`..., y se borran los textos libres (mensajes, notas, comentarios de dados). Así se puede guardar en el repositorio y ejecutar en la integración continua.

### 5.6 Ajuste necesario en la Fase 0

Hay que medir en staging qué comandos tienen argumentos resumidos:

```sql
SELECT verb, count(*) FROM castle_commands
WHERE args::text LIKE '%$digest%' GROUP BY verb ORDER BY 2 DESC;
```

Si aparece algo además de `games.update_variables`, esos comandos pasan a guardar sus argumentos completos. La compresión de Postgres absorbe el coste.

## 6. El diario como estado

Los tres sitios donde el motor decide leyendo el diario:

| Función | Qué busca | Propuesta |
|---|---|---|
| `_tm_resolve_count` (TM) | Cuántas veces se resolvió un evento activo | Un contador en la propia carta (columna o `extra_state` de la instancia) |
| `_pip_event_fired_this_turn` (PIP) | Si un evento se jugó este turno | Una lista de eventos jugados en el turno, en `game_variables`, que se vacía al avanzar turno |
| `_ottoman_can_intercept` (VQ) | Cuál fue la última acción sobre la carta VQ-001 | Un campo con la última acción relevante en la instancia de la carta |

Para las partidas en curso, cada dato nuevo se **calcula una vez desde el diario** con una revisión de Alembic. Mientras tanto, el reproductor copia el diario inicial (5.2), de modo que funciona aunque esto no esté hecho.

## 7. Separar las reglas: primero la Primavera de TM

### 7.1 Forma

```python
# backend/app/castle/games/tm/spring.py  (reglas puras: sin db, sin hora, sin random)
def options(state: TmState, player: str) -> SpringOptions: ...
def apply(state: TmState, player: str, action: SpringAction) -> tuple[TmState, list[Event]]: ...

# backend/app/castle/games/tm/adapter.py  (lo único que toca la base)
def load(db, game) -> TmState: ...
def save(db, game, state: TmState, events: list[Event]) -> None: ...
```

- `TmState` es un objeto en memoria con lo que la regla necesita: marcadores del mapa, estado de la Primavera, relaciones diplomáticas y la carta War Preparations (dónde está y quién la tiene).
- Los `Event` son las líneas del diario que hoy escribe `tm_spring.py`; el adaptador las convierte en entradas del diario.
- Los endpoints de `gameplay.py` no cambian: llaman a `load`, `apply` y `save` en lugar de a las funciones actuales.

### 7.2 Cómo se demuestra que no cambia nada

1. **Antes de tocar nada**, se congelan como casos de prueba todas las partidas de staging que hayan pasado por una Primavera.
2. La Primavera se reescribe sobre `TmState`.
3. **Todos los casos congelados deben seguir reproduciéndose sin divergencias.**
4. Pruebas unitarias de la regla 10 del reglamento sobre `TmState`, sin base de datos, en milisegundos.

### 7.3 Después

La Diplomacia (`tm_diplomacy.py`, con dados: recibe el generador como argumento) y luego el Invierno, troceado por pasos de la regla 18. Cada uno en su propio PR, validado igual.

## 8. Plan de entrega

| PR | Contenido | Criterio de aceptación |
|---|---|---|
| 1 | Reproductor: base temporal, reejecución, traducción de identificadores, comparación de huellas, informe | Reproduce sin divergencias las partidas de las pruebas de la Fase 0, en SQLite y en Postgres |
| 2 | Ajuste de argumentos (5.6) y exportación de casos anonimizados | Un caso exportado se reproduce sin acceso a la base de origen |
| 3 | Reproducción de todas las partidas de staging (modo fidelidad) | Informe con cada divergencia y su causa |
| 4 | Corrección de las causas de no determinismo que salgan en el PR 3, más el diario como estado (6) | Las partidas de staging se reproducen sin divergencias |
| 5 | Casos congelados en el repositorio y en la integración continua | La integración continua reproduce todos los casos en cada push |
| 6 | Primavera de TM separada (7) | Casos congelados y pruebas unitarias en verde |
| 7 | Diplomacia de TM separada | Ídem |
| 8 | Invierno de TM separado, por pasos | Ídem |

Los PR 1 y 2 pueden empezar ya. El 3 necesita algunas semanas de partidas grabadas en staging. Del 6 en adelante conviene tener también partidas de producción.

## 9. Riesgos y preguntas abiertas

1. **Efectos fuera de la base durante la reproducción**: notificaciones push y correos. La base temporal no tiene suscripciones push y el reproductor desactiva el correo, pero hay que comprobarlo endpoint por endpoint.
2. **Comandos que dependen de la hora.** Si alguno de los 39 usos de `datetime.now` decide algo (por ejemplo, plazos), divergirá. El PR 3 los encontrará.
3. **Divergencias legítimas en modo regresión.** Cuando se corrige una regla a propósito, las partidas antiguas divergen. El reproductor debe permitir marcar un caso como "cambio aceptado" a partir de un comando, igual que `rtt patch` en Rally the Troops.
4. **Coste en la integración continua.** Muchos casos largos ralentizan cada push. Se puede reproducir un subconjunto en cada push y todos cada noche.
5. **Pregunta para usted:** ¿acepta guardar en el repositorio casos de partidas reales, anonimizados (sin nombres, correos ni textos libres)? Si no, quedarían cifrados fuera del repositorio, como los respaldos, y la integración continua no podría usarlos.
6. **Pregunta para usted:** el orden propuesto para TM es Primavera, Diplomacia, Invierno. ¿Prefiere otro según lo que más le preocupe en las partidas reales?
