# CASTLE — Roadmap de features futuras

## 1. Artistas y Científicos ← _empezar por aquí_

### Concepto
Cada facción arranca con un set inicial de artistas y científicos propios.
Los italianos son compartidos y los puede patrocinar cualquier facción.

### Reglas de negocio
- Máximo **1 patrocinio de artista + 1 de científico por facción por turno**.
- **Patrocinar**: acción manual (o a veces disparada por evento), elige uno al azar de los disponibles del tipo correcto.
- **Italianos**: primer-en-llegar-primero-en-servirse — se asigna un italiano al azar de los disponibles; si ya no quedan, la acción falla limpiamente.
- **Al hacer End Turn**: se lanzan automáticamente **2d6 por cada patrocinado** de la facción.
  - Según el resultado: el patrón regresa sin nada, regresa con VP, o se va permanentemente con VP.
- Cada turno llegan nuevos artistas y científicos al pool disponible.

### Arquitectura sugerida
- Nueva tabla `castle_patrons` (catálogo): `id`, `game_type_code`, `name`, `type` (artist/scientist), `faction_origin` (null = italiano), `vp_table` (JSON con los resultados de dados).
- Nueva tabla `castle_patron_instances` (estado por partida): `id`, `game_id`, `patron_id`, `state` (available/sponsored/retired/permanent), `sponsored_by_faction`, `vp_awarded`.
- Hook en `end_turn` de `deck_engine.py`: lanzar dados automáticamente para todos los patrocinados de la facción antes de marcar `passed_current_turn = True`.
- Log entries nuevas: `patron_sponsored`, `patron_dice_roll`, `patron_returned`, `patron_retired`.

### Checklist de implementación
- [ ] Diseño de tablas + migración Alembic
- [ ] CSV de catálogo de artistas/científicos VQ + importador
- [ ] Endpoints: listar disponibles, patrocinar (propio / italiano), ver patrocinados
- [ ] Hook de End Turn: dados automáticos + resolución
- [ ] Frontend: sección en el panel de info (resumen de patrocinados + disponibles)
- [ ] Frontend: log formatters para los nuevos action types
- [ ] Moderador: vista admin de todos los patrones de la partida

---

## 2. Fases del turno

### Concepto
Cada turno se divide en fases secuenciales:
1. **Fase de Negociaciones**
2. **Fase de Primavera**
3. **Fase de Eventos**
4. **Fase de Invierno**

Cada fase habilita/restringe acciones distintas. La transición puede ser manual (moderador avanza) o automática (todos los jugadores han completado su acción de fase).

### Arquitectura sugerida
- Columna `current_phase` en `CastleGame` (Alembic migration) en vez de `game_variables`, para poder hacer queries eficientes.
- Guard en cada endpoint de acción que valide la fase actual.
- Frontend: mostrar la fase actual en el header del juego y deshabilitar visualmente las acciones no permitidas.

### Checklist de implementación
- [ ] Diseño de fases por game_type (VQ tiene sus propias fases)
- [ ] Migración: columna `current_phase` en `CastleGame`
- [ ] Endpoint para avanzar fase (moderador) + auto-avance cuando aplique
- [ ] Guards de fase en endpoints existentes
- [ ] Frontend: indicador de fase + acciones contextuales por fase
- [ ] Log entry: `phase_advanced`

---

## 3. Temporizadores

### Concepto
Ver quién lleva más tiempo sin mover en la fase actual. Aviso visual en la lista de juegos y dentro del juego.

### Dependencia
Requiere las **Fases del turno** para tener contexto de "a quién le toca".

### Arquitectura sugerida
- Guardar timestamp de inicio de fase en `game_variables` al avanzar fase.
- El frontend calcula el delta `Date.now() - phase_started_at` sin polling — solo al renderizar.
- Aviso visual: badge de color en el jugador que lleva más de N horas sin mover.
- (Fase 2 opcional) Notificación por email/push cuando un jugador lleva >X horas.

### Checklist de implementación
- [ ] Guardar `phase_started_at` en `game_variables` al avanzar fase
- [ ] Frontend: calcular y mostrar tiempo transcurrido por jugador en la vista de partida
- [ ] Frontend: badge de "tardando" en My Games y All Games
- [ ] (Opcional) Endpoint de notificación / webhook

---

## Orden recomendado
1. Artistas y Científicos — bien acotado, alto valor de gameplay
2. Fases del turno — columna vertebral, habilita los temporizadores
3. Temporizadores — fácil una vez que existen las fases
