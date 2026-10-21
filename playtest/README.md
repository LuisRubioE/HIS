# Playtest automático de PIP con agentes

Cinco agentes juegan el Turno 1 de Primus Inter Pares en CASTLE (staging), cada uno con su potencia, y un sexto agente hace de moderador. Al terminar, cada uno escribe un informe con tres secciones (bugs de CASTLE, rarezas de diseño, experiencia de juego) y el moderador añade su crónica, sus decisiones de reglas y un resumen ejecutivo.

## Cómo funciona

- **Jugadores:** Sonnet. **Moderador:** Opus. Configurable.
- Cada agente usa su propia cuenta de staging y solo ve lo que su potencia vería: su mano, el mapa público y el diario.
- Los agentes conocen las reglas de Here I Stand (PDF oficial de 2023, descargado al arrancar) y la ayuda de jugador de PIP v5.7 (incluida aquí), que prevalece sobre HIS.
- **Cada jugador aplica las reglas él mismo**: mueve unidades, paga los CP, tira dados, aplica los eventos. El moderador revisa cada impulso, corrige y anota cada decisión de reglas.
- **Diplomacia secreta:** las negociaciones limitadas del Turno 1 se hacen por un canal privado entre las dos partes; luego el anunciante publica los términos en CASTLE y el destinatario los acepta o rechaza, como en la interfaz.
- El arnés hace lo que normalmente haría el navegador: siembra el mapa inicial y las potencias menores, y recalcula los puntos de victoria tras cada cambio del mapa.

Fases cubiertas: Batalla de Civitate, diplomacia limitada 1, Dinastía Macedonia, diplomacia limitada 2, despliegue de primavera, edictos, fase de acciones e invierno (incluidos Cónclave y Romano IV si se abren).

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

Opcionales: `PLAYTEST_BOT_PASSWORD`, `PLAYTEST_PLAYER_MODEL` (por defecto `claude-sonnet-5-5`), `PLAYTEST_MODERATOR_MODEL` (por defecto `claude-opus-5-5`), `PLAYTEST_REVIEW_IMPULSES` (`1` por defecto; `0` para que el moderador no revise cada impulso y gastar menos), `PLAYTEST_MAX_TOTAL_TOKENS` (tope de gasto en tokens ponderados, 30 millones por defecto), `PLAYTEST_MAX_USD` (tope en dólares estimados con la tarifa de cada modelo; por ejemplo `15`; sin tope si no se define), `PLAYTEST_NEGOTIATION_ROUNDS` (4), `PLAYTEST_REPORT_LANGUAGE`, `PLAYTEST_BOT_EMAIL_BASE`, `PLAYTEST_HIS_FULL` (`1` para dar a los agentes el reglamento de HIS completo; por defecto se omiten los capítulos que PIP no usa: cartas de potencia, Reforma, Nuevo Mundo, potencias mayores y menores de HIS y victoria, lo que reduce en un tercio el contexto que se relee en cada llamada).

5. Despliega. El servicio crea las cuentas de los bots (como `tu+pipbot-seljuk@...`, sin enviar correos), crea la partida, juega y publica los informes. Al terminar se detiene solo.

En el diario de la partida quedan también los dictámenes del moderador (⚖️ RULING) y, al final, un recuento de errores (🧮 Error tally): revisiones con problema, consultas al moderador y acciones que el servidor rechazó, por jugador.

Para otra partida: cambia `PLAYTEST_GAME_NAME` y vuelve a desplegar.

## Seguridad

- No arranca sin `PLAYTEST_ENABLED=1`, y se niega a jugar contra producción (`hereistand.app`).
- Si la partida ya existe, no hace nada: un reinicio o un redespliegue nunca lanza una segunda partida de pago.
- Antes de crear nada, comprueba la clave de la API y los modelos.
- Si una fase no se puede completar, para y pasa directamente a los informes en vez de dar vueltas.
- Tope de tokens (`PLAYTEST_MAX_TOTAL_TOKENS`), de dólares estimados (`PLAYTEST_MAX_USD`) y de turnos de agente (`PLAYTEST_MAX_FLOOR_CALLS`). El informe final da el coste estimado por asiento, y el transcript registra el consumo de cada llamada.

## Límites conocidos

- Los agentes comparten modelo y por tanto puntos ciegos: sus informes son hipótesis que hay que contrastar.
- Las automatizaciones del navegador que el arnés **no** replica (entrada y salida de líderes según la tabla de rotación, recolocar al Papa en Roma, renombrar fichas de gobernantes) quedan a cargo del moderador.
- La influencia inicial de las potencias menores se toma de `castle-app.js`, donde está marcada como estimación.

## Prueba sin gastar tokens

`PLAYTEST_FAKE_LLM=1` sustituye el modelo por un guion que recorre todo el Turno 1 contra un CASTLE local; sirve para comprobar la fontanería, no para jugar.
