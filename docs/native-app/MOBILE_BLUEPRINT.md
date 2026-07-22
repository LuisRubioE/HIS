# CASTLE Mobile — Boceto de arquitectura (UX nativa móvil-first)

> App nativa iOS + Android como **front alternativo** de CASTLE, contra el backend
> existente (`/api/castle`, sin cambios de reglas). Referencia de endpoints:
> [`API_INVENTORY.md`](./API_INVENTORY.md). Este documento es el boceto a aprobar
> **antes de escribir código**.

---

## 1. Principios de diseño

1. **Thumb-first**: toda acción frecuente alcanzable con el pulgar — tab bar inferior, bottom sheets, FAB contextual. Nada de paneles laterales de escritorio.
2. **"¿Qué me toca?" en 2 segundos**: al abrir la app, lo primero es qué partidas esperan una acción mía (Grand Vizier pendiente, propuesta diplomática, es mi turno de fase).
3. **El log es un feed, no una tabla**: tarjetas por acción, agrupadas por turno, con los dados y eventos renderizados con identidad visual.
4. **Push → deep link**: cada notificación abre directamente la pantalla/hoja donde se responde (no la home).
5. **Un solo código, dos plataformas**: misma UI en iOS y Android; solo divergen push/haptics/safe-areas por plataforma.
6. **El moderador es un modo, no otra app**: mismas pantallas con un conmutador "actuar como facción X" (la convención `?faction=` del backend) y herramientas extra en un panel propio.

## 2. Stack propuesto

| Capa | Elección | Por qué |
|---|---|---|
| Framework | **React Native + Expo (SDK actual), TypeScript** | Un código para ambas tiendas; el equipo ya vive en JS; EAS resuelve builds y push |
| Navegación | `expo-router` (stacks + tabs + modales file-based) | Deep links de push casi gratis |
| Datos/caché | **TanStack Query** | Polling con refetch-on-focus, caché offline-lite, optimistic updates |
| Auth storage | `expo-secure-store` | JWT en Keychain (iOS) / EncryptedSharedPreferences (Android) |
| Push | `expo-notifications` + **Expo Push Service** | Un solo token unifica FCM y APNs → el backend habla con UNA API |
| Listas largas | FlashList | El log no está paginado; virtualización obligatoria |
| Gestos/sheets | Reanimated + `@gorhom/bottom-sheet` | Las hojas de acción son el patrón central de la app |
| Tablero PIP | `react-native-svg` + pinch/pan (Reanimated) | Reutiliza la geometría de `pip-board.json` |
| Capa API | Cliente TS fino espejo de `castle-api.js` (134 métodos tipados) | El contrato ya existe y está probado en producción |

**Ubicación del código**: carpeta **`mobile/`** en este mismo monorepo (comparte docs, issues y versionado con el backend; evita drift de contrato).

## 3. Identidad visual

Se hereda la paleta real de `castle.css` (dark-first, misma en ambas plataformas):

| Token | Valor | Uso |
|---|---|---|
| `bg` / `bg-card` / `bg-panel` | `#12131a` / `#1c1e2e` / `#1a1d2e` | Fondos |
| `accent` | `#e05260` | CTA primaria, "te toca" |
| `accent2` / `accent3` | `#7b5ea7` / `#3b82f6` | Diplomacia / información |
| `success` / `warning` | `#4caf79` / `#f0a500` | Confirmaciones / pendientes |
| `text` / `text-muted` | `#dde3f0` / `#7a8aaa` | Tipografía |

- Colores por facción: reutilizar el mapeo del front web (chips y bordes de tarjeta del log).
- Modo claro: fase 2; el juego se usa mayormente de noche y la web ya es dark.

## 4. Mapa de navegación

```mermaid
flowchart TD
    Gate[Gate / Splash<br/>token en SecureStore → /me] -->|sin sesión| Login
    Gate -->|con sesión| Tabs
    Login --> Forgot[Recuperar contraseña]
    Login --> Tabs

    subgraph Tabs[Tab bar inferior]
        T1[🎲 Partidas]
        T2[⚡ Pendientes]
        T3[👤 Perfil]
    end

    T1 --> GL[Lista: Mis partidas / Todas<br/>segmented control]
    GL --> NewGame[➕ Crear partida - wizard mod]
    GL --> Game

    subgraph Game[Shell de partida]
        G0[Ahora - dashboard]
        G1[Mano]
        G2[Mesa]
        G3[Diplomacia]
        G4[Log]
        GM[🛡 Moderación - solo mods]
    end

    G0 -.push deep link.-> Sheets
    Game --> Sheets{{Hojas y wizards modales:<br/>jugar carta · dados · Grand Vizier ·<br/>PIP T1 · Cónclave · Edictos ·<br/>Headlines TM · Nostradamus ·<br/>Elección polaca · NG de IE · Boabdil}}
    G2 --> PIPBoard[Tablero PIP<br/>pan + zoom]
```

## 5. Pantallas

### 5.1 Gate / Splash
- Lee JWT de SecureStore → `GET /api/castle/me`. 401 → Login. OK → Tabs.
- Muestra caché de la última lista de partidas al instante mientras revalida.

### 5.2 Login / Recuperación
- Email + contraseña → `POST /api/auth/login`; token a SecureStore.
- "¿Olvidaste tu contraseña?" → `forgot-password` (aviso: el reset llega por email).
- Maneja 429 (rate limit) con cuenta atrás visible.

### 5.3 Tab **Partidas**
- Segmented: **Mis partidas** (`GET /games`) / **Todas** (`GET /games/all`).
- Tarjeta por partida: tipo (badge `TM/VQ/PIP/IE`), nombre, turno, mi facción, y **punto rojo si hay algo pendiente de mí**.
- Pull-to-refresh; orden: pendientes primero.
- FAB "➕" (si el usuario puede moderar) → wizard de creación.

### 5.4 Crear partida (wizard, mod)
- Pasos: tipo de juego → nombre → asignar jugadores por facción (`GET /users?q=` con buscador incremental) → confirmar → `POST /games` → pantalla de partida con CTA "Start" (`POST /games/{id}/start`).

### 5.5 Tab **Pendientes**
- Agregado transversal: todo lo que espera acción mía en cualquier partida (derivado de `GET /games` + estado por partida: vizier pendiente, propuesta diplomática abierta, fase que me bloquea).
- Cada ítem deep-linkea a su hoja de resolución. Es la misma lista que alimentan los push.

### 5.6 Shell de partida (tabs internas)
Header compacto y fijo: nombre, turno `N/max`, chips de facciones (quién pasó, gobernante muerto ☠️), botón moderación si aplica.

#### 5.6a **Ahora** (dashboard de partida)
- La pantalla por defecto al entrar. Responde "¿qué está pasando y qué puedo hacer?".
- Bloques: CTA contextual grande (p. ej. "Responder Grand Vizier", "Tu fase de edictos"), resumen de variables clave (VP, recursos — de `game_variables`), últimas 5 entradas del log, accesos a fases activas del tipo de juego.
- Acciones rápidas: **End Turn / Unpass** (`end-turn`, `unpass`) con confirmación háptica; dados (hoja con `POST /dice`).
- Fuente: `GET /games/{id}` + `GET /games/{id}/log` (compartida con la tab Log).

#### 5.6b **Mano**
- Grid 2-col de cartas (texto del catálogo `GET /cards?game_type=`); `GET /hand`.
- Tap en carta → **bottom sheet de acciones**: Jugar (con selector `play_type`), Descartar, Enseñar a…, Dar a…, Devolver al mazo, Descarte secreto (HC). Cada una su endpoint de §7 del inventario.
- Sub-secciones colapsables: "Me han enseñado" (`shown-to-me`), robar (`draw` por mazo con contadores de `deck-state`).

#### 5.6c **Mesa**
- Todo lo público/compartido, en secciones según `game_type_code`:
  - Común: pilas (descarte / removed / HC-descarte como visores modales), eventos activos (`active-events` + hoja de resolución).
  - **TM**: colonias y océanos (grid con acciones por colonia — §16), tablero portugués, botín (`stored-loot*`).
  - **VQ**: tesoros del tablero, tablero español (proteger/distribuir), capitanes de botín.
  - **PIP**: acceso al **tablero PIP** (pantalla propia, pan+zoom sobre SVG con la geometría de `pip-board.json`).
  - **IE**: estado de la Gran Guerra + National Goals.

#### 5.6d **Diplomacia**
- Feed de propuestas (`GET /diplomacy`): recibidas arriba con **Aceptar / Rechazar** (swipe o botones → `respond`), enviadas con estado.
- Composer para proponer (`propose`); "Cerrar mi ronda" (`end-round`) como acción destacada al fondo.
- Modo mod: editar (`PATCH proposals/{id}`) y añadir acuerdos (`mod-add`).

#### 5.6e **Log**
- Feed virtualizado (FlashList) de `GET /log`, agrupado por turno con separadores pegajosos.
- Tarjetas tipadas por `action_type` (mismos formatters que la web: dados con resultado grande, diplomacia en violeta, eventos con icono).
- Filtros: por facción / tipo. Composer de mensajes al fondo (`POST /message`).

### 5.7 Hojas y wizards modales (por juego)
Cada flujo multi-paso del backend se modela como wizard modal a pantalla completa, lanzable desde "Ahora" o desde push:

| Flujo | Endpoints (inventario) | Nota UX |
|---|---|---|
| **Grand Vizier** | §10 `grand-vizier-response` | Hoja de 1 decisión (usar/no usar) — llega por push, se responde en 5 s |
| Witchcraft / TM-090 / Boabdil | §10, §14 | Hojas de 1-2 decisiones |
| PIP Turno 1 | §11 (announce/respond/close, macedonia, Civitate) | Wizard con progreso por facción |
| PIP Cónclave | §12 | Wizard con pasos choose→declare→roll; resultado de dados animado |
| PIP Edictos | §13 | Cola visible de sumisiones; mod resuelve play/discard |
| TM Headlines | §15 | Selector doble (titular + apoyo) desde la mano |
| Nostradamus (VQ-063) | §10 | Preview del mazo como abanico de cartas |
| Elección polaca (VQ-086) | §10 | Puja secreta con estado "esperando a X" |
| National Goals (IE) | §18 | draw→select→reveal como pasos |
| HRE preference | §10 | Selección secreta + revelación |

### 5.8 Moderación (panel `🛡`)
- **Conmutador "actuar como"**: selector de facción persistente que inyecta `?faction=` en todas las llamadas act-as. Banner permanente mientras esté activo ("Actuando como OTTOMAN") para evitar errores.
- Herramientas: editar variables (formulario sobre `PATCH /variables`), gobernantes (rip/revive con selector de sucesor), reemplazar jugador, añadir co-mod, renombrar, avanzar turno, mover carta (`admin/move-card` con picker de estado destino), rebarajar, borrar/restaurar partida.
- Admin global (si `me` lo permite): catálogo de cartas (import/delete), partidas borradas, pip-leak-cleanup.

### 5.9 Perfil
- Datos de `me`; **notificaciones** (toggle push del dispositivo + lista de dispositivos vía `GET /api/push/subscriptions` + prueba); **Cerrar sesión** y **Cerrar sesión en todos los dispositivos** (`logout-all`); versión/soporte.

## 6. Push nativo

**Pipeline**: el `push_dispatcher` actual ya convierte cada entrada del action log en un texto humano (`_describe()`) y lo envía por Web Push. Se añade:

1. Endpoint nuevo `POST /api/push/native-token` (registro de Expo Push Token + plataforma, ligado al user igual que `PushSubscription`).
2. Rama en el dispatcher: además de `pywebpush`, envío a la **Expo Push API** (una sola integración cubre FCM y APNs).
3. Payload con `game_id` + `action_type` → la app enruta el deep link.

| Evento (action_type) | Deep link |
|---|---|
| `grand_vizier_pending` (soy otomano) | Hoja Grand Vizier de esa partida |
| `diplomacy_proposal_sent` (soy destinatario) | Tab Diplomacia |
| Fase iniciada que me bloquea (edictos, headlines, elección…) | Wizard correspondiente |
| Turno avanzado / "todos pasaron menos tú" | Pantalla "Ahora" |
| Mensaje en el log que me menciona | Tab Log |

## 7. Datos, caché y refresco

- **TanStack Query** con: refetch al enfocar la app/pantalla, polling suave (30–60 s) **solo** en la partida abierta, invalidación tras cada mutación (los POST devuelven `CastleGameOut` actualizado → se escribe directo a la caché, ahorrando un GET).
- **Offline-lite**: última respuesta persistida (AsyncStorage) → la app siempre abre con contenido; las mutaciones fallan explícitas si no hay red (no hay cola offline: el juego exige orden).
- Recepción de push con la app abierta → invalida la partida afectada (pseudo-tiempo-real sin WebSocket).

## 8. Fases de entrega

| Fase | Alcance | Resultado |
|---|---|---|
| **F1 — MVP jugable** | Gate/Login, listas, shell de partida con **Ahora + Mano + Log**, dados, end-turn/unpass, hojas de carta básicas (jugar/descartar/dar/enseñar), push nativo con deep links (incl. Grand Vizier) | Se puede jugar una partida real desde el móvil |
| **F2 — Mesa completa** | Diplomacia, pilas/visores, tesoros y botín VQ/TM, colonias TM, pendientes (tab), perfil completo | Paridad funcional de jugador con la web |
| **F3 — Fases y wizards** | PIP T1 + Cónclave + Edictos + tablero PIP, Headlines TM, eventos VQ (Nostradamus, elección polaca), IE NG | Paridad total de jugador |
| **F4 — Moderación** | Modo act-as, panel mod completo, admin global, crear partida | La web queda como opción, no necesidad |

Cada fase termina con build EAS instalable (Android APK + TestFlight iOS).

## 9. Decisiones abiertas (no bloquean el boceto)

1. **Sesión**: mantener JWT 7 días + re-login (MVP) vs añadir refresh token. Propuesta: MVP con 7 días (ya existe revocación por `token_version`); refresh en F2 si molesta.
2. **Base URL**: apuntar a producción con cuentas de prueba vs entorno staging en Railway. Propuesta: variable de build (`EXPO_PUBLIC_API_URL`), dev contra staging si existe.
3. **Modo claro**: fase 2 o nunca.
4. **Nombre y bundle id**: propuesta `CASTLE` / `app.hereistand.castle`.

## 10. Prerrequisitos antes de programar

**Del usuario (decisiones):** confirmar stack (RN+Expo), monorepo `mobile/`, nombre + bundle id, base URL de desarrollo.

**Del usuario (cuentas — ninguna bloquea el arranque):**
- *Para probar en tu móvil desde el día 1*: app **Expo Go** (gratis, App Store/Play) + Node LTS en tu máquina para `npx expo start` (o builds EAS en la nube).
- *Cuenta Expo* (gratis): builds EAS y Expo Push.
- *Apple Developer Program* (99 $/año): imprescindible para **push real en iPhone**, TestFlight y App Store. Sin ella: la app corre en Expo Go pero sin push iOS.
- *Google Play Console* (25 $ una vez): solo para publicar; los APK de prueba no lo necesitan.

**Del backend (lo implemento yo con el arranque de F1):** endpoint de tokens nativos + rama Expo Push en el dispatcher (§6).

**Assets:** icono y splash (puedo derivarlos del `favicon.svg` de CASTLE como propuesta inicial).
