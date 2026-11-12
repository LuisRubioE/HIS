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
