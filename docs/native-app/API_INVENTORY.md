# CASTLE — Inventario de API (spec de integración para la app nativa)

> **Fuente**: `frontend/castle/static/js/castle-api.js` (v7) cruzado con los routers reales de
> `backend/app/castle/routers/` y `backend/app/routers/{auth,push}.py`.
> **Total**: **134 rutas** bajo `/api/castle` + **6** de auth (`/api/auth`) + **5** de push (`/api/push`).
> Fecha del snapshot: 2026-07-22.

---

## 0. Convenciones transversales (léelas primero)

| Tema | Detalle |
|---|---|
| **Base URL** | `https://hereistand.app` (producción, Railway). Todas las rutas de juego cuelgan de `/api/castle`. |
| **Auth nativa** | `Authorization: Bearer <JWT>`. El backend también acepta cookie `his_session`, pero **en la app nativa se usa solo Bearer** (sin CORS ni SameSite que gestionar). |
| **Vida del token** | JWT de **7 días** (`ACCESS_TOKEN_EXPIRE_SECONDS`). Lleva claim `tv` (token_version): un `logout-all` lo revoca en todos los dispositivos. No hay refresh token hoy. |
| **Modo moderador ("act-as")** | Convención transversal: muchos endpoints aceptan `?faction=XXX` para que el moderador actúe **en nombre de una facción**. Un jugador normal lo omite (el backend infiere su facción). La app debe modelar esto como un "selector de facción activa" en modo moderador. |
| **Errores** | JSON `{ "detail": "..." }` con status HTTP estándar (401 sesión inválida/caducada, 403 sin permiso, 404, 409/400 reglas de juego). `204` = éxito sin cuerpo. |
| **Rate limit** | `slowapi`; p. ej. login: **10/min**. La app debe tratar 429 con backoff. |
| **Paginación** | No hay: las listas devuelven todo (log incluido). El feed de log en la app debe virtualizar en cliente. |
| **game_type_code** | `tm` (Tanto Monta) · `vq` (Virgin Queen) · `pip` · `ie` (Imperial Elegy). Muchas rutas son específicas de un tipo (prefijos `tm/`, `vq/`, `pip/`, `ie/`). |
| **IDs de carta** | `natural_id` = id de catálogo (p. ej. `VQ-063`); `instance_id` = copia concreta dentro de una partida. Las acciones de juego usan siempre `instance_id`. |
| **Tiempo real** | No hay WebSocket/SSE. El cliente web refresca bajo demanda; la app usará polling con focus + push. |

---

## 1. Auth y sesión — `/api/auth` (6)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| POST | `/api/auth/login` | `{email, password}` | Devuelve `{access_token, token_type}` (y setea cookie, irrelevante en nativo). Rate limit 10/min. |
| POST | `/api/auth/logout` | — | Borra cookie. En nativo basta con descartar el token local, pero conviene llamarlo. |
| POST | `/api/auth/logout-all` | — | **Bump de `token_version`** → revoca TODOS los tokens emitidos (todos los dispositivos). |
| GET | `/api/auth/me` | — | Perfil HIS del usuario autenticado. |
| POST | `/api/auth/forgot-password` | `{email}` | Envía email con token de reset (caduca 1 h). |
| POST | `/api/auth/reset-password` | `{token, new_password}` | Consuma el reset. |

## 2. Identidad y usuarios — `/api/castle` (2)

| Método | Ruta | Payload/Query | Descripción |
|---|---|---|---|
| GET | `/me` | — | Perfil en contexto CASTLE (flags de admin, etc.). Primera llamada tras abrir la app. |
| GET | `/users?q=` | query de búsqueda | Buscador de usuarios (crear partida, reemplazos, añadir moderador). |

## 3. Partidas: ciclo de vida (9)

| Método | Ruta | Payload/Query | Descripción |
|---|---|---|---|
| POST | `/games` | config completa (tipo, nombre, jugadores/facción…) | Crea partida. Valida nombre único por tipo; fuerza `max_turns` por tipo; en `pip` asigna VP iniciales. **[mod]** |
| GET | `/games` | — | Mis partidas. |
| GET | `/games/all` | — | Todas las partidas visibles. |
| GET | `/games/{id}` | — | Estado completo (`CastleGameOut`: status, turno, `game_variables`, jugadores…). **La pantalla principal vive de esta llamada.** |
| POST | `/games/{id}/start` | — | Arranca la partida (reparto inicial). **[mod]** |
| PATCH | `/games/{id}/rename` | `{name}` | Renombrar. **[mod]** |
| DELETE | `/games/{id}` | — | Borrado (lógico: recuperable 30 días). **[mod]** |
| PATCH | `/games/{id}/players/{faction}` | `{new_user_id}` | Reemplazar al jugador de una facción. **[mod]** |
| POST | `/games/{id}/moderator` | `{new_user_id}` | Añadir co-moderador. **[mod]** |

## 4. Estado, turno y gobernantes (6)

| Método | Ruta | Payload/Query | Descripción |
|---|---|---|---|
| PATCH | `/games/{id}/variables[?faction=]` | dict parcial de variables | Actualiza `game_variables` (VP, recursos, contadores…). Con `?faction=` el mod actúa por esa facción. |
| POST | `/games/{id}/rulers/{faction}/rip` | `{successor?, renounce?}` | Muerte de gobernante (con sucesor o renuncia). |
| POST | `/games/{id}/rulers/{faction}/revive` | — | Revertir la muerte. |
| POST | `/games/{id}/end-turn[?faction=]` | — | La facción pasa. En `ie` con `great_war` y en `pip` hay lógica especial (hooks de fin de turno). |
| POST | `/games/{id}/unpass[?faction=]` | — | Deshacer el pase. |
| POST | `/games/{id}/advance-turn[?faction=]` | — | Avanzar el turno global. **[mod]** |

## 5. Log, mensajes y dados (4)

| Método | Ruta | Payload/Query | Descripción |
|---|---|---|---|
| GET | `/games/{id}/log` | — | Action log completo (tipado por `action_type` + `data` JSON). Es la columna vertebral del feed. |
| POST | `/games/{id}/actions` | `{action_type, data…}` | Registrar acción genérica/manual. |
| POST | `/games/{id}/message` | `{message, faction?}` | Mensaje de chat al log. (El backend filtra fugas PIP en partidas no-PIP.) |
| POST | `/games/{id}/dice` | `{sides, count, comment?, faction?}` | Tirada de dados auditada por el servidor. |

## 6. Mano, mazos y pilas (7)

| Método | Ruta | Payload/Query | Descripción |
|---|---|---|---|
| GET | `/games/{id}/hand[?faction=&include_committed=]` | — | Mano propia (o de la facción, si mod). |
| GET | `/games/{id}/deck-state` | — | Contadores de cada mazo (robadas/restantes). |
| GET | `/games/{id}/deck-cards?deck_type=` | — | Contenido visible de un mazo. **[mod]** |
| POST | `/games/{id}/draw[?faction=]` | `{deck_type}` | Robar carta. |
| GET | `/games/{id}/discard[?deck_type=&faction=]` | — | Pila de descarte. |
| GET | `/games/{id}/hc-discard[?faction=]` | — | Descarte de home cards. |
| GET | `/games/{id}/removed` | — | Cartas eliminadas de la partida. |

## 7. Acciones de carta (11)

| Método | Ruta | Payload/Query | Descripción |
|---|---|---|---|
| POST | `/games/{id}/cards/{iid}/play[?faction=]` | `{play_type, notes?, pip_disposition?, pip_target?}` | Jugar carta (evento/OPs/…). |
| POST | `/games/{id}/cards/{iid}/discard-hand[?notes=]` | — | Descartar desde la mano. |
| POST | `/games/{id}/cards/{iid}/secret-discard` | — | Descarte secreto (home cards). |
| POST | `/games/{id}/cards/random-discard[?faction=]` | `{deck_type}` | Descarte aleatorio. |
| POST | `/games/{id}/cards/{iid}/retrieve[?faction=]` | — | Recuperar del descarte. |
| POST | `/games/{id}/cards/{iid}/return-to-deck[?faction=]` | — | Devolver al mazo. |
| POST | `/games/{id}/cards/give` | `{to_faction, random?, card_instance_id?, from_faction?, deck_type?, notes?}` | Dar carta (concreta o aleatoria) a otra facción. |
| POST | `/games/{id}/cards/{iid}/take-to-hand[?faction=]` | — | Tomar a la mano (tesoros del tablero, etc.). |
| POST | `/games/{id}/cards/{iid}/show[?faction=]` | `{to_faction, notes?}` | Enseñar una carta a otra facción. |
| POST | `/games/{id}/show-hand[?faction=]` | `{to_faction, notes?}` | Enseñar la mano entera. |
| GET | `/games/{id}/shown-to-me[?faction=]` | — | Cartas que me han enseñado. |

## 8. Eventos activos (2)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| GET | `/games/{id}/active-events` | — | Eventos en juego con efecto persistente. |
| POST | `/games/{id}/active-events/{iid}/resolve` | `{action, notes?}` | Resolver/cerrar un evento activo. |

## 9. Diplomacia (6)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| GET | `/games/{id}/diplomacy` | — | Estado de la fase (propuestas, rondas). |
| POST | `/games/{id}/diplomacy/propose` | propuesta | Enviar propuesta a otra facción. |
| POST | `/games/{id}/diplomacy/proposals/{pid}/respond` | `{accept}` | Aceptar/rechazar. |
| POST | `/games/{id}/diplomacy/end-round` | — | Cerrar mi ronda diplomática. |
| PATCH | `/games/{id}/diplomacy/proposals/{pid}` | `{text}` | Editar propuesta. **[mod]** |
| POST | `/games/{id}/diplomacy/mod-add` | propuesta | Insertar acuerdo manualmente. **[mod]** |

## 10. Eventos especiales por juego (11)

| Método | Ruta | Payload | Juego / Descripción |
|---|---|---|---|
| POST | `/games/{id}/hre-preference` | `{preference}` | Preferencia HRE en secreto. |
| POST | `/games/{id}/hre-preference/reveal` | — | Revelar preferencias HRE. |
| POST | `/games/{id}/events/grand-vizier-response` | `{use_vizier}` | VQ-001: el otomano decide si cancela la carta jugada. **Candidato nº 1 a push accionable.** |
| POST | `/games/{id}/events/witchcraft-response` | `{use, faction}` | Respuesta a Witchcraft. |
| POST | `/games/{id}/events/tm-090[?faction=]` | `{instance_id, target_faction, notes?}` | TM-090 "Ruler falls ill". |
| POST | `/games/{id}/events/nostradamus/start[?faction=]` | `{instance_id}` | VQ-063: inicia la profecía. |
| GET | `/games/{id}/events/nostradamus/preview[?faction=]` | — | Ver el top del mazo. |
| POST | `/games/{id}/events/nostradamus/pick[?faction=]` | `{card_instance_id}` | Elegir carta. |
| POST | `/games/{id}/events/polish-election/start[?faction=]` | `{instance_id}` | VQ-086: elección polaca. |
| POST | `/games/{id}/events/polish-election/submit[?faction=]` | `{card_instance_id?}` | Puja secreta (o pasar con `null`). |
| GET | `/games/{id}/events/polish-election/status` | — | Estado de la elección. |

## 11. PIP — Setup y Turno 1 (10)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| POST | `/games/{id}/pip/deal-minor-home[?faction=]` | `{minor_key}` | Repartir home de potencia menor. |
| POST | `/games/{id}/pip/deal-home` | `{}` | Reparto de home cards. |
| POST | `/games/{id}/pip/turn1/civitate` | `{outcome}` | Resolver Civitate. |
| POST | `/games/{id}/pip/turn1/announce` | `{faction, text}` | Anuncio diplomático T1. |
| POST | `/games/{id}/pip/turn1/respond` | `{faction, item_id, accept}` | Responder a un anuncio. |
| POST | `/games/{id}/pip/turn1/close-diplo` | `{faction}` | Cerrar diplomacia T1. |
| POST | `/games/{id}/pip/turn1/macedonian/commit` | `{faction, card_instance_id}` | Puja macedonia. |
| POST | `/games/{id}/pip/turn1/macedonian/tiebreak` | `{winner}` | Desempate. **[mod]** |
| GET | `/games/{id}/pip/turn1/gift-options` | — | Opciones de regalo. |
| POST | `/games/{id}/pip/turn1/macedonian/gift` | `{card_instance_id}` | Regalo macedonio. |

## 12. PIP — Cónclave (6)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| POST | `/games/{id}/pip/conclave/choose` | `{pope_key}` | Elegir candidato papal. |
| POST | `/games/{id}/pip/conclave/set-dice` | `{dice}` | Fijar dados. **[mod]** |
| POST | `/games/{id}/pip/conclave/roll` | — | Tirada. |
| POST | `/games/{id}/pip/conclave/pick` | `{power, candidate}` | Selección por potencia. |
| POST | `/games/{id}/pip/conclave/declare` | `{power, count}` | Declaración de apoyo. |
| POST | `/games/{id}/pip/conclave/reroll` | — | Repetir tirada. |

## 13. PIP — Edictos (6)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| GET | `/games/{id}/pip/edicts` | — | Estado de la fase de edictos. |
| POST | `/games/{id}/pip/edicts/start[?faction=]` | — | Iniciar fase. |
| POST | `/games/{id}/pip/edicts/submit[?faction=]` | `{card_instance_id}` | Someter edicto. |
| POST | `/games/{id}/pip/edicts/cancel` | `{target_submission_id?, restore?}` | Cancelar sumisión. |
| POST | `/games/{id}/pip/edicts/play-current` | `{notes?}` | Jugar el edicto en curso. |
| POST | `/games/{id}/pip/edicts/discard-current` | `{notes?}` | Descartar el edicto en curso. |

## 14. TM — Fase, toggles y eventos (3)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| POST | `/games/{id}/tm/toggle/{toggle_name}[?faction=]` | `{value}` | Interruptores de estado TM. |
| POST | `/games/{id}/tm/apply-forced-events[?faction=]` | — | Aplicar eventos forzados. |
| POST | `/games/{id}/tm/boabdil[?faction=]` | `{decision}` | Decisión de Boabdil. |

## 15. TM — Headlines (5)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| GET | `/games/{id}/tm/headlines` | — | Estado de la fase de titulares. |
| POST | `/games/{id}/tm/headlines/submit[?faction=]` | `{headline_card_instance_id, support_card_instance_id}` | Someter titular + apoyo. |
| POST | `/games/{id}/tm/headlines/play-current` | `{notes?}` | Jugar titular en curso. |
| POST | `/games/{id}/tm/headlines/pick-minor-power` | `{minor_power}` | Elegir potencia menor. |
| POST | `/games/{id}/tm/headlines/admin-tradeoff` | `{accept}` | Tradeoff admin. **[mod]** |

## 16. TM — Colonias y caravanas (15)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| GET | `/games/{id}/tm/colonies[?faction=]` | — | Estado de colonias. |
| POST | `/games/{id}/tm/colonies/{colony}/owner[?faction=]` | `{owner}` | Cambiar dueño. |
| POST | `/games/{id}/tm/colonies/{colony}/refill[?faction=]` | — | Rellenar colonia. |
| POST | `/games/{id}/tm/colonies/{colony}/take-to-hand[?faction=]` | — | Tomar recurso a mano. |
| POST | `/games/{id}/tm/colonies/{colony}/discard[?faction=]` | — | Descartar recurso. |
| POST | `/games/{id}/tm/colonies/{colony}/send-to-loot[?faction=]` | `{target_faction, container?}` | Enviar a botín ajeno. |
| POST | `/games/{id}/tm/colonies/{colony}/send-to-hand[?faction=]` | `{target_faction}` | Enviar a mano ajena. |
| POST | `/games/{id}/tm/colonies/ocean/{ocean}/random-to-hand[?faction=]` | — | Aleatorio del océano → mano. |
| POST | `/games/{id}/tm/colonies/ocean/{ocean}/random-discard[?faction=]` | — | Aleatorio → descarte. |
| POST | `/games/{id}/tm/colonies/ocean/{ocean}/random-to-loot[?faction=]` | `{target_faction, container?}` | Aleatorio → botín. |
| POST | `/games/{id}/tm/draw-cp-resource[?faction=]` | — | Robar recurso CP. |
| POST | `/games/{id}/tm/draw-naval-to-loot[?faction=&container=]` | — | Robar naval → botín. |
| — | *(los 3 endpoints de "random naval+caravan pool" del TM van vía `tm/toggle` y `variables` según el commit `7a6849c`)* | | |

*(13 rutas de `colonies.py` + 2 de `gameplay.py`.)*

## 17. Tesoros y botín — VQ/TM (17)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| GET | `/games/{id}/board-treasures[?faction=]` | — | Tesoros en tablero. |
| POST | `/games/{id}/board/add-treasure` | — | Añadir tesoro al tablero. |
| GET | `/games/{id}/board-treasures/pt` | — | Tablero portugués. |
| POST | `/games/{id}/board-portuguese/steal[?faction=]` | — | Robar del tablero PT → mano. |
| POST | `/games/{id}/board-portuguese/steal-to-loot[?faction=&container=]` | — | Robar PT → botín. |
| POST | `/games/{id}/board-portuguese/discard[?faction=]` | — | Descartar del PT. |
| POST | `/games/{id}/board-portuguese/fill[?faction=]` | — | Rellenar tablero PT. |
| GET | `/games/{id}/stored-loot-counts` | — | Contadores de botín por facción. |
| GET | `/games/{id}/stored-loot[?faction=]` | — | Botín almacenado (detalle). |
| POST | `/games/{id}/stored-loot/{iid}/take-to-hand[?faction=]` | — | Botín → mano. |
| POST | `/games/{id}/stored-loot/{iid}/discard[?faction=]` | — | Botín → descarte. |
| POST | `/games/{id}/spain-board/protect` | `{instance_id}` | Proteger tesoro español. |
| POST | `/games/{id}/spain-board/unprotect` | `{instance_id}` | Desproteger. |
| POST | `/games/{id}/spain-board/take-random` | — | Tomar aleatorio del tablero español. |
| POST | `/games/{id}/spain-board/distribute` | `{target_faction, container?}` | Distribuir tablero español. |
| GET | `/games/{id}/vq/loot-captains` | — | Capitanes de botín VQ. |
| PUT | `/games/{id}/vq/loot-captains[?faction=]` | `{names}` | Fijar capitanes. |

## 18. IE — Imperial Elegy (6)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| POST | `/games/{id}/ie/detonate-war[?faction=]` | — | Detonar la Gran Guerra. |
| GET | `/games/{id}/ie/ng/hand[?faction=]` | — | Mano de National Goals. |
| POST | `/games/{id}/ie/ng/draw[?new_admin=&faction=]` | — | Robar NG. |
| POST | `/games/{id}/ie/ng/select[?faction=]` | `{keep_instance_id, return_from_hand_instance_id?}` | Elegir NG a quedarse. |
| POST | `/games/{id}/ie/ng/reveal[?faction=]` | `{instance_id}` | Revelar NG. |
| POST | `/games/{id}/ie/ng/take-unification[?faction=]` | — | Tomar carta de unificación. |

## 19. Catálogo de cartas y administración (8)

| Método | Ruta | Payload | Descripción |
|---|---|---|---|
| GET | `/cards?game_type=` | — | Catálogo de cartas por juego (texto, para el visor de cartas). |
| POST | `/admin/cards/import` | multipart `{game_type_code, file}` | Importar catálogo CSV. **[admin]** |
| DELETE | `/admin/cards/{game_type}/{natural_id}` | — | Borrar carta del catálogo. **[admin]** |
| POST | `/games/{id}/admin/move-card` | `{instance_id, target_state, target_faction?, container?}` | Mover carta a cualquier estado (corrección). **[mod]** |
| POST | `/games/{id}/admin/reshuffle[?deck_type=]` | — | Rebarajar mazo. **[mod]** |
| GET | `/admin/deleted-games?days=` | — | Partidas borradas recuperables. **[admin]** |
| POST | `/admin/deleted-games/{id}/restore` | — | Restaurar partida. **[admin]** |
| POST | `/admin/pip-leak-cleanup?apply=` | — | Limpieza de fugas PIP. **[admin]** |

## 20. Push — estado actual y hueco para nativo (5 + 1 nuevo)

| Método | Ruta | Descripción |
|---|---|---|
| GET | `/api/push/vapid-public-key` | Clave pública VAPID (Web Push). |
| POST | `/api/push/subscribe` | Alta de suscripción **Web Push** (`endpoint` + claves del navegador). |
| DELETE | `/api/push/subscribe` | Baja. |
| GET | `/api/push/subscriptions` | Mis dispositivos suscritos. |
| POST | `/api/push/test` | Notificación de prueba. |

> ⚠️ **Gap para la app nativa**: el modelo `PushSubscription` está pensado para Web Push
> (endpoint + claves VAPID). La app nativa necesita **un endpoint nuevo** para registrar
> **Expo Push Tokens** (Expo unifica FCM/Android y APNs/iOS) y una rama en
> `backend/app/castle/push_dispatcher.py` que envíe por la Expo Push API además de `pywebpush`.
> El dispatcher ya genera el texto humano por `action_type` (`_describe()`), así que la app
> hereda gratis todos los mensajes existentes (Grand Vizier pendiente, diplomacia, etc.).

---

## Cobertura del cliente actual

`castle-api.js` implementa métodos para prácticamente las 134 rutas (más login/logout/import
vía `fetch` directo). Ese archivo es la referencia de **formas de payload exactas**; este
inventario es el mapa. Ante cualquier duda de firma, el orden de verdad es:
**router del backend → castle-api.js → este documento**.
