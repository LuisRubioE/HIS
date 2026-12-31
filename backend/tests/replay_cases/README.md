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
| `tm_scripted_4turns.json` | TM | 1 → 5 | 324 (regenerado el 28 de diciembre: la cuarta auditoría externa de TM; la disolución de milicias avisa ya de las pérdidas de más por falta de fichas, y el anterior se repetía idéntico hasta el primer Invierno, la orden 55; antes, regenerado el 26 de diciembre, otra vez: ningún jugador descarta de su mano por su cuenta, en el guion lo hace el moderador; el caso anterior se detenía en su primer descarte, la orden 5; antes, regenerado el 26 de diciembre: los dados del Invierno salen solos y ningún jugador deja sin decir la unidad nueva, 18.6; el caso anterior se repetía idéntico hasta la orden 65, esa respuesta; antes, el mismo día: la segunda auditoría externa de TM; el caso anterior se repetía idéntico hasta el primer pase automático, que ahora queda señalado; antes, el 25 de diciembre: las correcciones de la auditoría externa de TM y el mazo barajado antes del reparto, 6.2; el caso anterior se repetía idéntico hasta el primer Invierno; antes, el 24 de diciembre: los Beltranejos y Cataluña también despliegan en Primavera, 3.2, y el pase por mano vacía espera al fin del impulso; antes regenerado el 14 de diciembre, sin tiradas libres de jugadores (en TM solo el moderador); `--seed 1 --turns 4`: el guion juega en el orden de impulsos, 11.0, y termina cada impulso) |
| `ie_scripted_3turns.json` | IE | 1 → 4 | 206 (regenerado el 25 de diciembre: el mazo barajado antes del reparto, 10.1; el guion apaga primero la secuencia, que desde diciembre nace encendida, porque este caso guarda una partida llevada a mano; antes, el 13 de diciembre, `--seed 1 --turns 3`: cada potencia elige su Militarism, 20.1, cuando todas han pasado y antes de avanzar el turno) |
| `ie_seq_3turns.json` | IE | 1 → 4 | 361 (regenerado el 31 de diciembre: reglamento 1.1, al desmovilizar salen también las unidades de los espacios neutrales, 17.0 (era idéntico hasta la orden 263); el anterior, de 351 órdenes: regenerado el 25 de diciembre: el mazo barajado antes del reparto, 10.1; el número es el de órdenes del caso; antes, el 22 de diciembre con IE-4 y el interruptor `ie_auto`: la partida nace con él, y el bot mueve y pacifica desde el mapa; antes regenerado con IE-6: la Fase Final corre con el último Militarism, mueve fichas y abre elecciones que el bot contesta, entre ellas el Metternich's Legacy del turno 1; creado el 21 de diciembre, `--ie-seq --seed 1 --turns 3`: la secuencia de juego de IE-1 encendida y en "enforce"; el bot de auditoría (`tests/ie_audit.py`) juega cada impulso en el orden 4.3: carta de casa antes de la Acción, cartas por CP o evento con su gasto declarado, cadenas de CP, industrialización, guerras y pases consecutivos que cierran la Fase de Acción) |
| `ie_seq_war.json` | IE | 1 → 2 | 138 (regenerado el 31 de diciembre: reglamento 1.1, la guerra se declara con todos los PA de la carta, 12.17 (era idéntico hasta la orden 36); el anterior tenía 199 órdenes; regenerado el 30 de diciembre: el paso de ejército del Militarismo guarda los límites de antes de la Fase Final, 20.1, y las 199 órdenes son las mismas; ese mismo día, antes: el Reino Unido atacado puede llamar a los neutrales, 33.2; el anterior se repetía idéntico hasta la orden 33, esa pregunta; antes, rebasado el 25 de diciembre: el mazo barajado antes del reparto, 10.1; regenerado el 24 de diciembre: una travesía ante un puerto que puede interceptar se detiene antes, 19.1; creado el 23 de diciembre, `--ie-seq --ie-case war --seed 3 --turns 1`: diseño 9.4, una guerra; todos los grupos de reglas en "enforce", el bot declara guerras desde su panel, contesta sus elecciones y juega su maniobra con batallas) |
| `ie_seq_naval.json` | IE | 1 → 2 | 120 (rebasado el 25 de diciembre: el mazo barajado antes del reparto, 10.1; regenerado el 24 de diciembre: la batalla en paz la empieza el moderador, 12.17; creado el 23 de diciembre, `--ie-seq --ie-case naval --seed 1 --turns 1`: en el primer impulso el moderador pone dos escuadras de Alemania y dos de Rusia en el Báltico y Alemania libra la batalla naval hasta el final, cada paso contestado por quien la mesa espera) |
| `ie_seq_italy.json` | IE | 1 → 2 | 111 (rebasado el 25 de diciembre: el mazo barajado antes del reparto, 10.1; creado el 23 de diciembre, `--ie-seq --ie-case italy --seed 1 --turns 1`: la carta de Italia, IE-030, obligatoria, en el catálogo; el moderador la pone en la mano de Alemania y Alemania la juega en su primer impulso, evento y después CP) |
| `ie_seq_crisis.json` | IE | 1 → 2 | 108 (rebasado el 25 de diciembre: el mazo barajado antes del reparto, 10.1; creado el 23 de diciembre, `--ie-seq --ie-case crisis --seed 1 --turns 1`: la Tensión Mundial en 5 y "gw" fuera de `ie_auto`; la potencia activa tira en la Tabla de Crisis, 23.0, desde el panel de la GW) |
| `ie_seq_gw.json` | IE | Gran Guerra | 68 (regenerado el 31 de diciembre: reglamento 1.1, las aguas europeas enteras con un solo NMP también desde un puerto, 12.3 (era idéntico hasta la orden 23); el anterior tenía 62 órdenes; regenerado el 31 de diciembre: en la Guerra Colonial, 29.2, contesta el líder de cada alianza; el anterior tenía 75 órdenes; era el mismo hasta esa pregunta; antes, regenerado el 30 de diciembre: la primera clave que Rusia pierde no le cuesta estabilidad, 33.5; el anterior se repetía idéntico hasta la orden 38, la pérdida de Riga; antes, regenerado el 28 de diciembre: la Gran Guerra sin manos, con "gw" y "events" en `ie_auto` como nace el caso; el anterior divergía en la orden 4, el Estallido, que ahora pregunta lo que antes quedaba apuntado para la mesa, también los objetivos nacionales que cada potencia guarda, 25.5; antes, el 24 de diciembre: sigue la estabilidad de 30.0 y el despliegue gratis de Alemania; creado el 23 de diciembre, `--ie-seq --ie-case gw --seed 1`: la Gran Guerra detonada, las elecciones del Estallido, la Planificación y la maniobra del turno 0 de la GW hasta el turno 1) |
| `pip_scripted_4turns.json` | PIP | 1 → 5 | 87 (rebasado el 14 de diciembre: Guillermo II tira su muerte natural en el Invierno del Turno 4) |
| `pip_full_4turns.json` | PIP | 1 → 5 | 164 (regenerado el 25 de diciembre: el mazo barajado antes del reparto; antes regenerado el 14 de diciembre por la muerte natural de Guillermo II, 1-3 en el Invierno del T4 y segura en el del T5; los Edictos de cada turno con Oración Santa y Brujería, que se anulan y deshacen; el Cónclave de invierno resuelto, y con él el reparto) |
| `tm_full_4turns.json` | TM | 1 → 5 | 335 (regenerado el 28 de diciembre por lo mismo; el anterior se repetía idéntico hasta la orden 58; antes, regenerado el 27 de diciembre: la tercera auditoría externa de TM y las decisiones del responsable de ese día; el anterior se repetía idéntico hasta la orden 18, y en la 19 los nazaríes desplegaban de Granada a Tetuán por un mar con flota de otra potencia y sin escuadra suya ni prestada, sección 10; antes, regenerado el 26 de diciembre por lo mismo que el guionizado; el anterior se repetía idéntico hasta la orden 27; el guion contesta ahora la pregunta de un líder devuelto, 9.1; antes, regenerado el 26 de diciembre por lo mismo que el guionizado, 18.6; antes, el mismo día: la segunda auditoría externa de TM, y el guion ya prueba otro marcador en el rango 4 de los titulares y deja gastar los PC que un titular da a otro jugador; antes, el 25 de diciembre: lo mismo que el guionizado; antes, el 24 de diciembre, con las correcciones halladas jugando partidas enteras; al acabar el turno 4 hay una victoria que el moderador revierte, así que termina en él. Antes regenerado el 21 de diciembre: con moderador, el fin de partida espera su confirmación; la victoria automática que el guion encuentra en la orden 288 la revierte el moderador y la partida sigue. Idéntico al anterior hasta la orden 287. Antes regenerado el 14 de diciembre, en el orden de impulsos, sin tiradas libres de jugadores y con las lluvias en todo movimiento; antes el 7 de diciembre, `MAKE_CASES_TM_MIX=1 --seed 1 --turns 4 --tm-full`: las correcciones del mapa a mano las hace el moderador (Paso 3), la Fase de Matrimonios es automática y el Titular ejecutado es un impulso con sus CP; además el Espionaje jugado, las Headlines, la Primavera: escolta naval, despliegue, Preparativos de Guerra; y el Invierno con sus tiradas de verdad: comercio, caravanas, recursos que vuelven, colonias que se rellenan) |

## Una partida congelada a mitad (Castles of Sand)

`cos_midyear_battle.json` no empieza en la creación de la partida, sino en una
instantánea manual tomada en 1111: una batalla abierta, con dos tácticas ya
elegidas en secreto y la tercera por llegar. Así guarda el estado tal como lo
escribió el código de ese día, que es lo que encuentra el código nuevo en una
partida en curso en staging. Después siguen 150 órdenes: la batalla tirada,
el resto del año, el fin del turno de CASTLE y las pujas, el orden y los Main
Events de 1112. Si un cambio ya no sabe leer ese estado, la orden falla; si lo
juega distinto, la prueba nombra la parte que diverge.

    cd backend && python -m tests.make_cos_case --out tests/replay_cases/cos_midyear_battle.json

Regenerado el 31 de diciembre de 2026 por los hallazgos de Daniel Hartsig: el último en
elegir puesto ya no elige, el consejo cuesta 2 CP por ficha gastada y la ficha de jugador
activo espera a «Next», y se pregunta si se neutraliza el evento. El anterior se repetía
idéntico hasta su novena orden, la primera elección de puesto.

Regenerarlo solo tras un cambio de reglas intencionado, y decirlo en el commit:
si se regenera para «arreglar» un fallo de compatibilidad, la red deja de servir.
El reproductor acepta empezar en una instantánea concreta
(`load_case(url, id, start="manual")`).

Regenerar uno (por ejemplo tras un cambio de reglas intencionado):

    cd backend && python -m tests.make_cases tm --seed 1 --turns 4 --out tests/replay_cases/tm_scripted_4turns.json

(`MAKE_CASES_DEBUG=1` lista lo que el servidor rechazó y por qué.)

Los casos de IE por fase (diseño 9.4) se generan con `--ie-seq --ie-case war|naval|italy|crisis|gw`;
el guion se niega a grabar si el bot encuentra algo o si la partida no llegó a lo que el caso
prueba (entonces se prueba otra semilla). Desde el 23 de diciembre una partida nueva con la
secuencia nace con la puerta de «Listo» de la Diplomacia (`games/ie/negotiation.py`) y el bot la
juega; `ie_seq_3turns.json` no se regeneró: su génesis es de antes y se repite idéntico.
El 24 de diciembre los cinco casos `ie_seq_*` con la mano vacía en algún turno se rehicieron con `--rebase-to`: el
pase automático deja ahora la marca `auto_passed` en el jugador (para despertarlo si recibe una carta).

El de TM completo juega también las Headlines y la Primavera (`--tm-full`) y
abre las ramas que el guion por defecto no alcanza (`MAKE_CASES_TM_MIX=1`:
cartas de recurso, Espionaje y Preparativos de Guerra en la baraja y, por
mano del moderador, en la de algún jugador; algunas Zonas Oceánicas
exploradas; liberaciones del captor; el Espionaje usado):

    cd backend && MAKE_CASES_TM_MIX=1 python -m tests.make_cases tm --tm-full --seed 1 --turns 4 --out tests/replay_cases/tm_full_4turns.json

El de PIP completo (`MAKE_CASES_PIP_MIX=1`) añade a la baraja las dos cartas que
anulan Edictos y las pone en alguna mano, y resuelve el Cónclave de invierno
(sin él no hay reparto y, desde el Turno 2, nadie tiene cartas):

    cd backend && MAKE_CASES_PIP_MIX=1 python -m tests.make_cases pip --seed 1 --turns 4 --out tests/replay_cases/pip_full_4turns.json

**El orden de las claves cuenta.** Una ruta puede depender del orden en que
recibe las claves de un objeto JSON (el despliegue de TM mueve las clases de
unidades en ese orden). La reproducción devuelve el cuerpo de cada comando tal
como llegó: `castle_commands.args` es JSON y no JSONB (que reordena las
claves; migración 0004) y los casos se escriben sin ordenar claves.
