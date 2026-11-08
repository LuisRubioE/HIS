# Playtest automático de PIP con agentes

Cinco agentes juegan una partida completa de Primus Inter Pares en CASTLE (staging), hasta seis turnos o hasta que alguien gane, cada uno con su potencia, y un sexto agente hace de moderador. Al terminar, cada uno escribe un informe con tres secciones (bugs de CASTLE, rarezas de diseño, experiencia de juego) y el moderador añade su crónica, sus decisiones de reglas y un resumen ejecutivo.

## Cómo funciona

- **Jugadores:** Sonnet. **Moderador:** Opus. Configurable.
- Cada agente usa su propia cuenta de staging y solo ve lo que su potencia vería: su mano, el mapa público y el diario.
- Los agentes conocen las reglas de Here I Stand (PDF oficial de 2023, descargado al arrancar) y la ayuda de jugador de PIP v5.7 (incluida aquí), que prevalece sobre HIS.
- **Cada jugador aplica las reglas él mismo**: mueve unidades, paga los CP, tira dados, aplica los eventos. El moderador revisa cada impulso, corrige y anota cada decisión de reglas.
- **Diplomacia secreta:** las negociaciones limitadas del Turno 1 se hacen por un canal privado entre las dos partes; luego el anunciante publica los términos en CASTLE y el destinatario los acepta o rechaza, como en la interfaz.
- **Diplomacia de los Turnos 2 a 6:** primero rondas de conversaciones secretas en las que cualquiera habla con cualquiera (`PLAYTEST_DIPLOMACY_ROUNDS`, 2 por defecto); después la ronda pública del panel de Diplomacia de CASTLE, en orden de impulso: cada potencia responde a lo que le ofrecieron, hace sus propuestas a las que van después y declara guerras pagando su coste. Al final el moderador aplica lo acordado, los rescates y el levantamiento de excomuniones.
- El arnés hace lo que normalmente haría el navegador: siembra el mapa inicial y las potencias menores, y recalcula los puntos de victoria tras cada cambio del mapa.

Fases cubiertas: en el Turno 1, Batalla de Civitate, diplomacia limitada 1, Dinastía Macedonia y diplomacia limitada 2; en cada turno, diplomacia (desde el Turno 2), despliegue de primavera, edictos, fase de acciones e invierno (incluidos Cónclave y Romano IV si se abren). En cada Invierno el moderador comprueba la victoria; si alguien gana, la partida se detiene y se escriben los informes.

## Dónde ver los resultados

- **En CASTLE:** al final, el moderador publica todos los informes en el diario de la partida. La partida se llama como `PLAYTEST_GAME_NAME`.
- **En los logs de Railway:** toda la partida en directo y, al final, el informe completo.

## Puesta en marcha en Railway (sin consola)

1. En el proyecto de Railway, **New → GitHub Repo → este repositorio**, rama `develop`. Es un servicio nuevo, aparte de la web.
2. En **Settings → Deploy → Custom Start Command** del nuevo servicio:
   `pip install -r playtest/requirements.txt && python -m playtest.run`
3. Si Railway te deja desactivar los despliegues automáticos de ese servicio, hazlo, para que no arranque con cada push a `develop`. Si no, no pasa nada grave: una partida con el mismo nombre nunca se juega dos veces.
4. En **Variables** del servicio:

| Variable | Valor |
|---|---|
| `PLAYTEST_ENABLED` | `1` (interruptor de seguridad) |
| `ANTHROPIC_API_KEY` | tu clave de la API de Anthropic |
| `CASTLE_BASE_URL` | `https://his-staging.up.railway.app` |
| `PLAYTEST_ADMIN_EMAIL` | una cuenta **de staging** con rol admin; mejor un usuario de pruebas creado para esto que tu cuenta personal |
| `PLAYTEST_ADMIN_PASSWORD` | su contraseña |
| `PLAYTEST_GAME_NAME` | p. ej. `Bots T1 #1`; cámbialo para lanzar otra partida |

La cuenta admin solo se usa para crear las 6 cuentas de bots, comprobar que la partida no exista ya y crear la partida. Las contraseñas de los bots son aleatorias en cada partida (si las cuentas ya existen, el admin les pone la nueva) y nunca se escriben en los logs; `PLAYTEST_BOT_PASSWORD` fija una si quieres entrar como un bot.

Opcionales: `PLAYTEST_BOT_PASSWORD`, `PLAYTEST_PLAYER_MODEL` (por defecto `claude-sonnet-5-5`), `PLAYTEST_MODERATOR_MODEL` (por defecto `claude-opus-5-5`), `PLAYTEST_REVIEW_EVERY` (cada cuántos impulsos revisa el moderador: `5` por defecto, una vez por ronda de las cinco potencias; `1` tras cada impulso, más hallazgos y más gasto; `0` solo en el Invierno), `PLAYTEST_MAX_TOTAL_TOKENS` (tope de gasto en tokens ponderados, 100 millones por defecto; el Turno 1 gasta unos 8 millones, unos 11 dólares; una partida entera de seis turnos, con turnos más largos que el primero, debería quedar entre 60 y 100 dólares), `PLAYTEST_LAST_TURN` (hasta qué turno jugar, 6 por defecto; `1` para jugar solo el Turno 1 como antes), `PLAYTEST_DIPLOMACY_ROUNDS` (2), `PLAYTEST_MAX_FLOOR_CALLS` (2500), `PLAYTEST_NEGOTIATION_ROUNDS` (4), `PLAYTEST_REPORT_LANGUAGE`, `PLAYTEST_BOT_EMAIL_BASE`, `PLAYTEST_MAX_OUTPUT_TOKENS` (16000 por defecto: tope de salida de cada llamada; estos modelos siempre razonan y el razonamiento cuenta dentro del tope, así que con 4000 el moderador se quedaba sin presupuesto pensando el Invierno), `PLAYTEST_MODERATOR_EFFORT` (`medium` por defecto) y `PLAYTEST_PLAYER_EFFORT` (vacío: el valor por defecto del modelo), `PLAYTEST_HIS_FULL` (`1` para dar a los agentes el reglamento de HIS completo; por defecto se omiten los capítulos que PIP no usa: cartas de potencia, Reforma, Nuevo Mundo, potencias mayores y menores de HIS y victoria, lo que reduce en un tercio el contexto que se relee en cada llamada).

5. Despliega. El servicio crea las cuentas de los bots (como `tu+pipbot-seljuk@...`, sin enviar correos), crea la partida, juega y publica los informes. Al terminar se detiene solo.

En el diario de la partida quedan también los dictámenes del moderador (⚖️ RULING) y, al final, un recuento de errores (🧮 Error tally): revisiones con problema, consultas al moderador y acciones que el servidor rechazó, por jugador.

Para otra partida: cambia `PLAYTEST_GAME_NAME` y vuelve a desplegar.

## Reanudar una partida interrumpida

Si una partida se corta a medias (un redespliegue del servicio, un reinicio de Railway, una fase que se atascó), pon `PLAYTEST_RESUME=1` con el mismo `PLAYTEST_GAME_NAME` y vuelve a desplegar. El arnés vuelve a entrar con las mismas cuentas de bots y continúa desde la última fase que anunció en el diario («▶ Turn N · Phase: …»), o desde el principio del turno si este ya avanzó. Durante esa primera fase avisa a cada agente de que la sesión se reanudó, para que lea el diario y no repita lo ya hecho. La memoria de los agentes (cuadernos, negociaciones privadas) no se conserva entre sesiones.

Quita `PLAYTEST_RESUME` cuando termine: con la variable puesta, cada despliegue retoma la partida si no ha acabado, y eso cuesta dinero.

Para que los despliegues de la web (cada subida a `develop`) no corten una partida en curso, desactiva los despliegues automáticos de este servicio en Railway.

## Seguridad

- No arranca sin `PLAYTEST_ENABLED=1`, y se niega a jugar contra producción (`hereistand.app`).
- Si la partida ya existe, no hace nada: un reinicio o un redespliegue nunca lanza una segunda partida de pago.
- Antes de crear nada, comprueba la clave de la API y los modelos.
- Si una fase no se puede completar, para y pasa directamente a los informes en vez de dar vueltas.
- Tope de tokens (`PLAYTEST_MAX_TOTAL_TOKENS`) y de turnos de agente (`PLAYTEST_MAX_FLOOR_CALLS`). El informe final da el coste estimado por asiento, y el transcript registra el consumo de cada llamada.

## Límites conocidos

- Los agentes comparten modelo y por tanto puntos ciegos: sus informes son hipótesis que hay que contrastar.
- Las automatizaciones del navegador que el arnés **no** replica (entrada y salida de líderes según la tabla de rotación, recolocar al Papa en Roma, poner en el mapa a los sucesores de los gobernantes) quedan a cargo del moderador, al que se le pide expresamente al empezar cada turno. El arnés sí recalcula los PV antes de cada fase, como hace el navegador al pintar.
- La influencia inicial de las potencias menores se toma de `castle-app.js`, donde está marcada como estimación.

## Prueba sin gastar tokens

`PLAYTEST_FAKE_LLM=1` sustituye el modelo por un guion que recorre la partida entera contra un CASTLE local; sirve para comprobar la fontanería, no para jugar.
