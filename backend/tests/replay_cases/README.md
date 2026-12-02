# Casos de reproducción

Cada fichero `*.json` es una partida real, **anonimizada**, que
`tests/test_replay_cases.py` vuelve a jugar entera en cada ejecución de las
pruebas (y en la integración continua). Si un cambio de código altera cómo se
juega cualquiera de estas partidas, la prueba lo dice, con la acción y la parte
del estado que cambian.

Cómo se añade una partida:

1. Un administrador descarga su historia:
   `https://<servidor>/api/castle/games/<ID>/admin/history`
2. `cd backend && python -m app.castle.replay export --from castle-game-<ID>-history.json --out tests/replay_cases/<juego>_<ID>.json`
   - Comprueba que la partida original se reproduce exactamente, la anonimiza
     (sin nombres, correos ni textos libres) y comprueba que el caso se
     reproduce solo.
   - No exporta partidas con la semilla todavía secreta (en curso), porque el
     caso revelaría sus tiradas futuras. Para partidas de prueba:
     `--allow-unrevealed`.

Si un cambio intencionado (una regla corregida) hace divergir un caso, se
vuelve a exportar desde su historia original, o se regenera con
`python -m app.castle.replay case CASO.json --rebase-to CASO.json`, y se
explica en el commit.

## Partidas guionizadas

Además de las reales, hay partidas generadas por un guion determinista
(`tests/make_cases.py`), para que cada juego tenga su red de seguridad aunque
en staging haya pocas partidas reales. Con una semilla fija, en cada paso un
jugador hace algo plausible (juega una carta por CP o como evento, descarta,
tira dados, cambia quién tiene un espacio del mapa, escribe en el diario o
pasa), y el guion recorre los pasos propios de cada juego: la Diplomacia de
todos; en TM el Espionaje, los segmentos de Rescate y de Guerra (9.3, 9.4: capturas en la fase de acción, rescates pagados o rechazados, tiradas del captor, declaraciones pagadas con cartas, adhesiones e intervenciones), la Primavera, y en el Invierno las
tiradas (18.3, 18.5, 18.8) y los reemplazos (18.6); en IE los Objetivos
Nacionales de los turnos 1, 3 y 5; en PIP la apertura del Turno 1 (Civitate,
las dos negociaciones limitadas y la Dinastía Macedonia) y los Edictos.

| Caso | Juego | Turnos | Acciones aceptadas |
|---|---|---|---|
| `tm_scripted_4turns.json` | TM | 1 → 5 | 260 (con rescates, beneficios del captor y declaraciones de guerra) |
| `ie_scripted_3turns.json` | IE | 1 → 4 | 186 (regenerado el 2 de diciembre, `--seed 1 --turns 3`: el jugador que solo guarda sus Objetivos Nacionales pasa solo) |
| `pip_scripted_4turns.json` | PIP | 1 → 5 | 87 |
| `pip_full_4turns.json` | PIP | 1 → 5 | 163 (los Edictos de cada turno con Oración Santa y Brujería, que se anulan y deshacen; el Cónclave de invierno resuelto, y con él el reparto) |
| `tm_full_4turns.json` | TM | 1 → 5 | 328 (además el Espionaje jugado, las Headlines, la Primavera: escolta naval, despliegue, Preparativos de Guerra; y el Invierno con sus tiradas de verdad: comercio, caravanas, recursos que vuelven, colonias que se rellenan) |

Regenerar uno (por ejemplo tras un cambio de reglas intencionado):

    cd backend && python -m tests.make_cases tm --seed 1 --turns 4 --out tests/replay_cases/tm_scripted_4turns.json

(`MAKE_CASES_DEBUG=1` lista lo que el servidor rechazó y por qué.)

El de TM completo juega también las Headlines y la Primavera (`--tm-full`) y
abre las ramas que el guion por defecto no alcanza (`MAKE_CASES_TM_MIX=1`:
cartas de recurso, Espionaje y Preparativos de Guerra en la baraja y, por
mano del moderador, en la de algún jugador; algunas Zonas Oceánicas
exploradas; liberaciones del captor; el Espionaje usado):

    cd backend && MAKE_CASES_TM_MIX=1 python -m tests.make_cases tm --tm-full --seed 3 --turns 4 --out tests/replay_cases/tm_full_4turns.json

El de PIP completo (`MAKE_CASES_PIP_MIX=1`) añade a la baraja las dos cartas que
anulan Edictos y las pone en alguna mano, y resuelve el Cónclave de invierno
(sin él no hay reparto y, desde el Turno 2, nadie tiene cartas):

    cd backend && MAKE_CASES_PIP_MIX=1 python -m tests.make_cases pip --seed 1 --turns 4 --out tests/replay_cases/pip_full_4turns.json

**El orden de las claves cuenta.** Una ruta puede depender del orden en que
recibe las claves de un objeto JSON (el despliegue de TM mueve las clases de
unidades en ese orden). La reproducción devuelve el cuerpo de cada comando tal
como llegó: `castle_commands.args` es JSON y no JSONB (que reordena las
claves; migración 0004) y los casos se escriben sin ordenar claves.
