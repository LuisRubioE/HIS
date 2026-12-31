# Imperial Elegy (IE): rules-enforcement research catalogue for CASTLE

**Rulebook v1.1 (March 2026) applies since 31 December 2026**, in every game: what it changed is listed in the design
document, "Reglamento 1.1". Where a row below differs, that list prevails.

Annex to `docs/CASTLE_IE_REGLAS_DISENO.md` (21 December 2026). It is the research input of that design;
the design document decides, this file lists. Rule IDs (A-1, H-17, ...) and ambiguity numbers are cited from there.
Sources: the IE rulebook text (read end to end; the text itself is not in the repo),
the CASTLE code on `develop` (`backend/app/castle/...`, `frontend/castle/static/js/ie-map.js`),
`docs/CASTLE_FASE2_DISENO.md` §§2, 9, 15, 30, 34, 37, 44 and 47, and the git history of TM and IE.
File:line references are to the repo as of commit a606071; they drift as the code changes.

---

## Executive summary (about 300 words)

IE has a 4-phase turn (Prep, Diplomacy, Action, End) over 7 decades. Two nested sub-games sit inside it:
**wars** (a 7-step "wartime SoP" that runs inside the Action Phase whenever someone declares war, 12.17.2)
and the **Great War** (its own SoP of up to six GW turns, 24.1, set off by the Crisis Table when World
Tension reaches 5). Most of the rules a server could check are in the Action Phase (14 CP actions, 12.1)
and in wars (6 wartime actions, 15.2).

CASTLE today automates the **bookkeeping around the edges**: hand sizes, key and power-projection tracks,
the Prep discard, card draws from Diplomacy deals, the End Phase steps (forts, manpower, truces, WoIs,
tension), Industrialization, Alliance Resolution, land battles and naval battles started by hand, lasting
event effects, National Goal draws, and a manual "detonate the Great War" button. Almost none of the
**Action Phase is enforced**: no impulse order, no CP ledger, and no server action for recruitment,
movement, influence, pacification, forts, minor alliances, the MPIT or declaring war. The map is a free
sandbox (`ie-map.js:372`). The wartime SoP, LoC, displacement, Italy, the Crisis Table and almost all of
the Great War are not modelled at all.

The catalogue below has 257 rows: 56 done, 43 partial, 157 none (1 n/a). The
rulebook leaves about 45 points ambiguous or contradictory, including 19.1 against 19.8, Italy's
controller (15.4.1 against 22.4), 16.2.3 "attacker", the "maximum industry" in 29.1, and the CP Chain cap.
Several tables live outside this text and must be supplied: the Crisis Table, the player displays and the
flashpoint thresholds. So must the card texts: the IE card catalogue is not in the repo.

TM's first enforcement version had a few recurring kinds of bug:
- rules enforced in the menu but not at the endpoint;
- the server's own default plans breaking its own rules, so the game got stuck;
- refusals that came too late, or landed on the wrong player;
- incomplete friend/enemy tables;
- card exceptions not modelled, so legal plays were refused;
- choices asked at the wrong time;
- state left over after a turn;
- crashes on empty cases;
- board data errors;
- leaks of hidden information.

Each has a concrete safeguard in section 4. The main ones:
- one validator shared by the menu and the action;
- an exceptions registry built from the cards before any check;
- an explicit phase and war state machine with a cleanup list;
- warn before enforce;
- a moderator override for every check;
- an IE audit bot with replay cases for each phase.

---

## 0. Sources missing from the rulebook text (needed before coding)

| Missing | Where the rulebook points | Why it matters |
|---|---|---|
| Crisis Table (incidents, rows per inciting event, step 1/2, `**` special results, Balkan State table) | "on the back of the playbook" (23.0) | GW outbreak (23.x) cannot be automated without it |
| Player displays: manpower tables, stability effects (card ±, battle modifiers, VP penalty), auto-victory key counts, colonial-key card bonus | 7.0–7.4, 2.2.4 | Partly copied into code already (`games/ie/end_phase.py:37-48`, `games/ie/battle.py:40-42`, `hand_sizes.py:58`); the auto-victory thresholds are not |
| Flashpoint Track thresholds and the per-flashpoint card bonus | 3.3, PAC p.2 | Domination is manual today |
| PAC p.2 special map indicators (circled numbers 1–4) | 3.4.7 | Only "4" (Endless Space) is described in the text |
| PAC p.3: Italian tables | 22.1, 22.3.1 | The tables are also in the rulebook; check that they match |
| Card texts (action, home, mandatory, response, combat, GW, NG) | 9.0 and passim | The catalogue is imported by CSV and is not versioned (design doc §2.4). Card exceptions can only be listed where the rulebook names a card |
| Scenario set-ups (1870, 1880) | 2.4, 20.11 note | Starting NGs, AU's 9th NG |
| Bot PAC | 34.x | Out of scope unless bots are wanted |

---

## 1. Sequence of play

### 1.1 Game turn (2.1, 10.0–20.12): turns 1–7 (1850s–1910s)

1. **Prep Phase (10.0)**
   1. add the new decade's cards (10.1)
   2. reshuffle the discard pile into the deck: always, every turn (10.1)
   3. deal cards per industry, flashpoints, ±card markers, stability, India, TSRR, City of Light and so on, never fewer than 3 (10.2)
   4. ±card markers come off once the cards are dealt (10.3)
   5. optional: discard a random non-mandatory card for +1 stability, once; the UK may instead flip India to stable (10.4)
   - Also in this phase: the Zouaves are rebuilt free (33.3); Dual Monarchy goes to AU on turn 2 (33.4).
2. **Diplomacy Phase (11.0)**
   1. make deals, which are non-binding except card draws
   2. announce card draws in turn order; the other side confirms; the draws are made at the end of the phase (11.1)
   3. each player selects one of their two home cards (11.2)
   - Turn 1 only: Metternich's Legacy, AU allies with two minors at the end of Diplomacy (33.4).
3. **Action Phase (12.0)**: impulses in turn order GE, UK, FR, AU, RU, OT (4.3). An impulse is one of:
   - a card for CP (12.1: a list of 14 actions with costs);
   - a card for its event (mandatory events give both event and CP, 9.1.4);
   - a pass, allowed only with ≤1 card (UK ≤2) and no home or mandatory card. There is no hard pass.

   The phase ends when everyone has passed consecutively or no one has cards left.
   - **Wars (12.17)**: a "declare war" action switches to the **wartime SoP (12.17.2)**, a mini-turn inside the Action Phase:
     1. War Aim Step (13.0): aim and targets; the defender may surrender (13.6) or play a card for budget (13.7)
     2. Alliance Step (14.0): calls to allies (or non-player Seeking Aid, 13.4.2); minors and Italy join at the primary belligerent's discretion
     3. Alliance Shift Step (14.2)
     4. Initiative and War Budget Step (14.3): budget = card CP + industry
     5. Maneuver Step (15.0): special naval battles and the UK's free naval move first (15.1); then 1-CP actions in initiative order; a pass is allowed only with a budget ≤2; it ends when everyone passes consecutively, a capital falls, someone surrenders, or the sides agree a negotiated or white peace (15.5)
     6. Victory Step (16.0): victory type, treaty options, harsh-terms shifts; exchange truces (16.3)
     7. Demobilization Step (17.0): blockade check (17.1), reserves home, displacement, a free redeploy then a free naval move (the winners first)

     Normal play then resumes. Where the impulse order resumes is unclear (see A-15).
   - **Alliance Resolution in the Action Phase**: the Shifting Alliances and Alliance System events (8.6).
   - **Crisis roll**: whenever World Tension reaches 5 (4.9.3, 23.0). The inciting event's text before the +WTT is resolved; then the roll; if the GW breaks out, the rest of the text is ignored (23.1).
   - CP Chain cards are discarded at the end of the Action Phase (12.14).
4. **End Phase (20.0)**, in this order:
   1. Militarism: one army step, or keep a fort from degrading (20.1)
   2. degrade forts (20.2)
   3. non-player builds: Italy rebuilds and redeploys; the End Phase Build Box; Poland gets 2 steps (20.3, 22.4, 22.5)
   4. naval units go to port (20.4)
   5. set manpower and eliminate excess armies (20.5)
   6. Industrialization (20.6)
   7. progress truces (20.7)
   8. progress WoIs (20.8)
   9. Alliance Resolution (20.9 → 8.6); France's Third Republic gets 2 free MPIT CP at its start (33.3)
   10. World Tension −1 (20.10)
   11. National Goals: on turns 1, 3 and 5, draw 3 and keep 1; anyone with more than 3 returns one (20.11). On turn 1, Blood and Iron may replace the draw (33.1).
   12. advance the turn, or end the game after turn 7 (20.12)

   Also in the End Phase: one-time manpower bonuses (33.1 Imperial Germany, 33.4 A New Way Forward); Indian armies displace to India or Bengal (33.2).

### 1.2 Great War (24.1–31.0): GW turns 0–5

- **Outbreak Step** (once, 25.0):
  1. discard all action cards, home cards included (25.1)
  2. alliances join; neutrals stay out; the US chit goes in the neutral box unless the CSA won or the Civil War is ongoing (25.2); minors join only through Crisis Table results or the Minor Power Entry card (25.2.1); a fallback applies if an alliance is empty (25.2.2)
  3. Italy's joining roll (25.3)
  4. a player at 0 stability goes to 1 (25.4)
  5. reveal and score NGs, topping up to 3 NGs first (25.5)
  6. National Will Step: ECs and track boosts by VP, in turn order; UK special; then remove all pacification markers (25.6)
  7. set the GW turn order: alternating alliances, secret and simultaneous, with bonus impulses (25.7)

  Rebel spaces: player units displace out (21.5/32.5).
- **Each GW turn**:
  1. **Planning Step (26.0)**:
     1. reshuffle the GW discard; deal 1 GW card each (neutrals too); hand limit 1; a player who holds a card skips the draw
     2. flip face-down GW combat cards, which may then be given to allies (26.1)
     3. CP budget = industry, minimum 2; Italy 2, the US 4; colonial-war bonus CP; France's Second Empire +1 (26.2, 29.2.1, 33.3)
     4. each player may give 1 CP to an ally it can trace a LoC to
     5. on GW turn 1 only, UK "Join Your Country's Army" armies go to London (33.2)
  2. **Maneuver Step (27.0)**: in GW turn order, each player takes ≤1 CP of action, plus an optional GW card (as a bonus action or for its event), or passes (only with a budget ≤2 and no Exhaustion in hand); then the US, then Italy (26.3); then neutrals play GW card events in turn order (27.4). The step ends when everyone passes consecutively or all budgets are at 0 (27.7). Trenches are in all keys from GW turn 1 (28.1).
  3. **Winter Step (29.0)**:
     1. blockade: −1 maximum industry, not on GW turn 0; the US check in the North Atlantic (29.1)
     2. Colonial War rolls for Africa and Asia, with stability effects and bonus CP (29.2)
     3. neutral players may join an alliance or give 1 CP (29.3)
     4. back to the Planning Step
- **Elimination** (30.1) and **non-player surrender** (30.2) are immediate.
- **GW end** (31.0): an alliance is defeated, or the end of GW turn 5. The winner is decided by 2.2.2 or 2.2.3.

### 1.3 Game end (2.2)
End of turn 7 (2.2.1); an alliance wins the GW (2.2.2); the end of GW turn 5 (2.2.3); auto-victory (2.2.4).
Ties: everyone tied wins (2.3).

---

## 2. Catalogue of enforceable or automatable rules

**Type**: L legality check · A automatic computation · B bookkeeping · H hidden information · P player-choice prompt.
**Status**: done / partial / none, with evidence. **Diff**: S/M/L. "Cards" lists only the exceptions the
**rulebook names**. Everything else is *unclear* until the card texts are available.

### A. Turn structure, cards and impulses

| ID | Rule | Statement | Phase | Type | CASTLE status (evidence) | Cards / exceptions named | Diff |
|---|---|---|---|---|---|---|---|
| A-1 | 2.1, 20.12 | Four phases per turn, 7 turns; the game ends after turn 7 | all | B | partial: turn advance and game end exist (`deck_engine.py:11729` advance_turn_manually; the NG gate in `routers/gameplay.py:538-543`); no IE phase state (Prep/Diplomacy/Action/End) | Scenarios end earlier | M |
| A-2 | 4.3, 12.0 | Impulses in turn order GE, UK, FR, AU, RU, OT | Action | L | none: players play in parallel (design doc §2.4; no `ie_impulse`) | Wartime initiative 14.3; GW order 25.7 | M |
| A-3 | 12.0 | An impulse = a card for CP, or for its event, or a pass | Action | L | partial: generic `play_card` (`deck_engine.py:7932`); no impulse record | — | M |
| A-4 | 12.0, 33.2 | Pass only with ≤1 card (UK ≤2) and no home or mandatory card | Action | L | done: `deck_engine.py:8598-8626` | British Banking (33.2). CASTLE also blocks passing while holding IE-047 Dual Monarchy (`:8605-8608`, commit 88bc758), which the rule text does not say (ruling needed) | S |
| A-5 | 12.0 | No hard pass; the phase ends when all pass consecutively or nobody holds cards | Action | A | partial: "everyone has passed" flags (`deck_engine.py:5452`); "consecutively" needs the impulse order | — | S |
| A-6 | 12.0, 33.2 | Each player may keep 1 card (UK 2) for next turn; never a home or mandatory card | Action→Prep | L | partial: follows from A-4; not checked at the deal | British Banking | S |
| A-7 | 9.0, 9.1.4 | A card is played for event or CP, never both; a mandatory event gives both, the event first | Action | L/A | partial: generic play types; IE mandatory CP not accounted (no CP ledger) | — | M |
| A-8 | 9.0 | Cards with two event options: one only (mandatory too) | Action | P | none | per card | S |
| A-9 | 9.0 | Remove symbol; "draw a card" after the event, never when played for CP; permanent-effect cards and event boxes (3.6) | Action | A/B | partial: lasting effects as switches (`games/ie/effects.py:26-67`, `deck_engine.py:6475`); remove and draw are manual | Machine Guns IE-080, Hydraulic Recoil IE-091, Berlin Conference IE-074, Dreadnought IE-099 and others (effects.py) | M |
| A-10 | 9.1.4 | A discarded mandatory event triggers at once; the discarder resolves it as active player; two in one impulse resolve in turn order | any | A/P | none | — | M |
| A-11 | 9.1.5 | Impulsive Ruler: a mandatory response; must be played when its conditions are met; draws a card instead of CP | any | L/P | none | Impulsive Ruler | M |
| A-12 | 9.1.2 | Combat cards only by a battle participant, before the battle | battle | L | partial: a free "other modifiers" field of ±6 with a note (`deck_engine.py:6215-6218`); no card link | New Rifles (18 example) | M |
| A-13 | 9.1.3 | Response cards need their printed conditions; some are played in another player's impulse | any | L/P | none: no response windows in IE | per card | L |
| A-14 | 9.1.1, 11.2 | Two home cards; select one in Diplomacy; it is returned at the end of the turn | Diplomacy | P/H | partial: home cards dealt each turn (`deck_engine.py:353`); the unused one goes by secret discard (`:8417`); nothing makes sure exactly one is kept before the Action Phase | — | S |
| A-15 | 9.1.1.1, 10.4 | Random discards never take the home card; Prep discards never take a mandatory card | any | L | done: `deck_engine.py:8341-8380` (exclude_mandatory) | IE-047 stays eligible (`:8378`) | S |
| A-16 | 10.1 | New-decade cards added; the discard pile reshuffled into the deck every turn | Prep | A | partial: cards enter by `available_from_turn` (`deck_engine.py:465`); IE's reshuffle every turn not verified | — | S |
| A-17 | 10.2 | Cards dealt: industry 3/4/5; stability ±; colonial keys (GE/FR 4, UK 14); flashpoint markers; India stable; TSRR; City of Light ≥4; ±card markers; minimum 3; halves rounded up (4.1.1) | Prep | A | done: `hand_sizes.py:99-125` | Master of the Caucasus (½), Influence of Sea Power (3.3.1), war reparations (16.2.3), blockade (17.1), Petition for Aid (22.1.2), Tsarist Repression (33.5), Unstable Situation (33.4) | S |
| A-18 | 10.3 | ±card markers discarded after the deal | Prep | B | done: `games/ie/winter.py:36`, `deck_engine.py:5365` | — | S |
| A-19 | 4.1.1 | Round up halves for the whole stack, cards too | any | A | done where computed (`battle.py:257`, `hand_sizes.py:125`) | — | S |

### B. Prep and Diplomacy

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| B-1 | 10.4, 7.1.1 | Discard a random non-mandatory card for +1 stability, once per Prep, up to 6 | Prep | L/A | done: `games/ie/prep.py:46-92`, `routers/gameplay.py:4653` | UK: flip India stable (33.2.2), done | S |
| B-2 | 33.3 | Zouaves rebuilt free in Algeria at the start of each Prep | Prep | A | IE-6: rebuilt at the start of each Prep when off the map (`end_db.zouaves`, with ie_seq) | — | S |
| B-3 | 33.4 | A Compromise Needed: Dual Monarchy goes to AU on turn 2 if not played on turn 1 | Prep | A | done: `deck_engine.py:6886` | IE-047 | S |
| B-4 | 11.0 | Deals are non-binding and do not touch the Alliance Track | Diplomacy | B | done: notes only | — | S |
| B-5 | 11.1 | Card draws: random, never a home card, announced in turn order, confirmed by the other side, made at the end of the phase in full view | Diplomacy | L/A/H | done: `games/ie/deals.py`, `deals_db.py`; design doc §47 | — | S |
| B-6 | 11.2 | Every player selects a home card before the Action Phase | Diplomacy | P | partial (A-14) | Bots 34.2 | S |
| B-7 | 33.4 | Metternich's Legacy: at the end of Diplomacy on turn 1, AU allies with 2 minors that hold no opponent's diplomacy marker | Diplomacy t1 | P/L | IE-6: a choice for AU when turn 1's Diplomacy closes (`end_db.metternich`, with ie_seq) | — | S |
| B-8 | 11.2 design note | Cap the Diplomacy phase in time (the designer's group uses 10 minutes) | Diplomacy | B | none (relevant to the moderator's clocks, design §11) | — | S |

### C. CP economy: CP Chain and Industrialization

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| C-1 | 12.1 | Action costs: Recruitment 1–4, Naval Move 1, Fleet 1–3, Influence/Diplomacy place 1 and remove 1, MPIT 1–4, Minor Alliance 3, Remove Alliance 4, EF 1–2, Pacification 1, Fort 1–2, CP Chain 1 card, Industrialize 1 card, Redeploy 1, Land Battle vs rebels 1, Declare War 1–4 | Action | L/A | none: no CP ledger (design doc §2.4) | Continental Focus and Continental Power: pacification costs 2 (33.1, 33.4); Naval Arms Race IE-092 discount (reminder only, `effects.py:63`); AU special actions 3 CP (33.4) | M |
| C-2 | 12.14 | CP Chain: at most 2 cards; spent in one action of ≤4 CP; never for Industrialization; a mandatory event in the chain still fires; discarded at the end of the Action Phase | Action | L/B | partial: the 2-card limit (`deck_engine.py:6532-6557`) and the reset (`games/ie/winter.py:14`, `deck_engine.py:6655`) are done; the CP amount is typed by the client and not tied to a card; the ≤4 single action is not checked | — | M |
| C-3 | 12.13 | Industrialize: at most 1 card per turn, face up, any CP; a mandatory event still fires; chained cards are not allowed | Action | L | partial: a running CP total that can be edited (`deck_engine.py:5762`); no 1-card limit and no card link | OT only through Modernization (12.13.1); Europeanization: OT cannot play its own card (33.6) | S |
| C-4 | 12.13.1 | OT Modernization: each player may offer a card, announcing its CP truthfully; OT accepts one and the giver draws; a mandatory event given is carried out by OT; with no offers OT uses the home card for 3 CP | Action | P/H | none: OT enters its CP by hand (`games/ie/industrialize.py:7-8`) | Modernization (OT home card) | M |
| C-5 | 20.6 | d6 + CP (+1 for dominating Power Projection) ≥5 (≥6 RU and OT); success: industry +1 | End | A | done: `games/ie/industrialize.py`, `deck_engine.py:5806` | Second Industrial Revolution IE-075 +2 for the others (`effects.py:137`); Agrarian (33.5); Europeanization (33.6) | S |
| C-6 | 12.13, 20.6 | Auto-industrialization chit after a failure; with it, any card industrializes next time | End | A/B | done: `deck_engine.py:5783`, `industrialize.py:52` | — | S |

### D. Peacetime movement

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| D-1 | 4.9.1 | In peacetime units enter only spaces the player controls, or uncontrolled spaces with its own influence | Action | L | none: free map (`ie-map.js:372-408`) | Rebel spaces may be entered (12.15) | M |
| D-2 | 12.15 | Redeploy 1 CP: all land units, unlimited distance by land through own controlled or influenced spaces; never through allied spaces in peacetime; units stop on entering a rebel space | Action | L | none | Special redeploy of ECs, elite colonial EFs and Zouaves through naval boxes if they end with a friendly army; free redeploy after a war (17.0), for a neutral in the GW (29.3), on joining the GW (29.3) | M |
| D-3 | 12.3 | Naval Move 1 CP: all naval units plus 1 land unit get 1 NMP; European waters cost 1 for any distance; entering or leaving a non-European box costs 1; entering a port from a box is free; leaving a port into European waters is part of that 1 (v1.1); one stack at a time; repeatable | Action/war | L/A | none | UK Rapid Deployment (33.2); Joint Naval Ops (15.2.2) | L |
| D-4 | 12.3 | The South Atlantic from the main map only from the North Atlantic or Western Med; the Indian Ocean only through Suez and only from the Eastern Med or Egypt | Action | L | none | Suez Canal event (3.4.3) | S |
| D-5 | 3.4.1 | Passing between the Black Sea and the Eastern Med goes through the Dardanelles with the permission of Istanbul's controller | any | P | none | — | M |
| D-6 | 3.4.3 | The Suez owner may deny the Eastern Med–Indian Ocean passage at any time, in peace and war | any | P | none | Suez Canal event | M |
| D-7 | 3.4.2 | While Denmark is at war, its controller may block North Atlantic–Baltic moves | war | P | none | — | S |
| D-8 | 3.2.8 | Armies never enter naval bases (naval units and EFs only) | any | L | IE-2a: aviso al reclutar (`games/ie/build.py`); el tablero libre sigue igual | — | S |
| D-9 | 12.10 | EF: build 2 CP, move 1 CP; teleports to a friendly controlled space or an uncontrolled space with own influence; no LoC | Action | L | IE-2a: construir y mover (`build.py`); el destino se lee con un ayudante local de control hasta IE-3 | Elite colonial EF rebuilt for 1 CP in a controlled colonial key (5.1.5) | S |
| D-10 | 5.1.3 | An EC starts and ends a move with an army; an EC left alone is eliminated | any | L/A | partial: lone ECs removed after battles (`battle.py:520`) | — | S |
| D-11 | 5.5.1, 33.6 | Stacking: 3 armies on the main map, 2 elsewhere, 2 in every OT home space; ECs and EFs unlimited; 1 fort per space | any | L | IE-2a: aviso al reclutar (`build.py`); el movimiento llega en IE-4 | Poor Infrastructure (33.6) | S |
| D-12 | 5.5.3 | Overstacking only during movement; overstacked by retreat → one step loss to the stack at the start of each owning player's impulse; when attacked, FP limited to the stacking limit | any | A | none | — | M |
| D-13 | 5.5.4 | Ports hold ≤4 naval units; attack a port with ≤4 | any | L | IE-2a: aviso al construir una flota (`build.py`); el ataque a un puerto, en IE-5 | — | S |
| D-14 | 5.7 | Displacement: land units to the closest friendly controlled space with a LoC; naval units to an adjacent box | any | A/P | none: by hand (`end_phase.py:23-24`) | — | M |
| D-15 | 5.6.3 | A broken LoC in peacetime displaces at once | any | A | none | — | M |
| D-16 | 21.1 | Units entering a space with rebels stop; not if enemy units are there in a war of liberation | any | L | none | — | S |

### E. Recruitment, builds, forces and limits

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| E-1 | 12.2 | Standing army 1 CP per step in a controlled home territorial key; reserve 1 CP per step into the holding box; EC 2 CP with an army that has a LoC; full armies allowed (2 CP) | Action | L | IE-2a: `build.py` (ejército, paso, reserva, CE); la LoC del CE queda para IE-3 | — | M |
| E-2 | 7.2, 12.2 | Peacetime on-map standing armies ≤ manpower (per manpower type for UK and OT) | Action/End | L | IE-2a: comprobado al reclutar (`build.py`, con `end_phase.standing_armies`) | Conquest of Central Asia IE-081 (an RU reserve on the Asia map outside the limit; reminder only) | S |
| E-3 | 7.3, 12.2 | Reserves ≤ min(industry, manpower) | Action | L | IE-2a: comprobado al reclutar reservas (`build.py`), con Steamroller y Extreme Militarism | Russian Steamroller +1 (33.5); Extreme Militarism IE-110 +1 (reminder); National Will bonus reserves may exceed (25.6) | S |
| E-4 | 12.2, 33.2 | UK: no reserves; before the GW only the British 1st Army; Indian armies in India or Bengal, at most the colonial manpower; the Commonwealth army only in the GW, in Australia/NZ or Canada | Action | L | IE-2a: `build.py` (sin reservas, solo el 1.er ejército antes de la GG, indios en India y Bengala); el lugar del ejército de la Commonwealth, sin comprobar | Professional Army, Indian Army (33.2) | S |
| E-5 | 12.2, 33.6 | OT: Turkish armies in keys with no minority nationality; Arab armies only in Arab keys (Egypt included); separate manpower | Action | L | IE-2a: `build.py` (lugar y reserva de mano de obra por tipo) | The Young Turks IE-106 (+1 Turkish manpower, done; 2 ECs, reminder) | S |
| E-6 | 12.8 | An allied player may build its minor's units beyond the Build Box, within the counter mix; one generic minor EC per minor | Action | L | none | — | S |
| E-7 | 4.2 | Counter limits: GE, AU and OT 2 squadrons and 2 dreadnoughts until events (NAR counters) | any | L | IE-2a: duro en el servidor (no hay ficha en la reserva); las fichas NAR y el tope alemán, aviso (`build.py`); Continental Focus, sin comprobar | Naval Arms Race IE-092; Continental Focus (33.1) | S |
| E-8 | 12.4 | Fleets: squadron 2 (reduced 1), dreadnought 3 (reduced 2); built in a controlled territorial home key with a port on the main map; refit 1 CP only in a friendly territorial home port, never in a box | Action | L | IE-2a: `build.py` (escuadra, dreadnought, reparación; descuento de Naval Arms Race) | Dreadnought IE-099 (dreadnoughts from then on); Ironclads IE-061 (unusable after IE-099) | S |
| E-9 | 12.12 | Fort: 1–2 CP for its level; upgrade +1 CP; main map only; 1 per space; ≤3 per player; level 3 only by Impregnable; no upgrade to 3 | Action | L | IE-2a: `build.py` (solo donde se controla, IE-R12; nivel 1 o 2; mejora a 2; máximo 3) | Impregnable; Indian Fort (33.2.3, UK home card, not by this action) | S |
| E-10 | 5.1.5, 33.3 | Elite colonial EF rebuilt for 1 CP in a controlled colonial key; Zouaves French only, rebuilt in Algeria (1 CP) | Action | L | IE-2a: `build.py` (sin saber si la ficha estuvo en juego: pregunta abierta) | — | S |
| E-11 | 20.3, 3.5, 22.5 | Non-player build step: Italy rebuilds everything at full strength and redeploys; each minor in the Build Box gains 1 step (never >1 army); Poland 2 steps | End | A | IE-6: done with ie_seq (`nonplayer.py`); Italy's redeployment IE-R33 under a switch | — | M |

### F. Colonization: influence and pacification

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| F-1 | 12.5 | Place influence or diplomacy, 1 CP, once per impulse | Action | L | done (IE-2b, `games/ie/influence.py`; IE-R9: one placement of either kind) | — | S |
| F-2 | 12.5.1 | Influence only in uncontrolled spaces, needs a LoC (may be traced through allied minors), one player per space | Action | L | partial: uncontrolled and one player a space done (IE-2b); the LoC is a hook for IE-3 (`influence.loc_problems`) | — | M |
| F-3 | 12.5.2 | ≤1 influence marker per player on the Africa submap until Berlin Conference (North Africa not included) | Action | L | done (IE-2b; the Berlin Conference read from `effects.py`) | Berlin Conference IE-074 | S |
| F-4 | 12.5.3 | Diplomacy only in minor-power spaces, one player per space; goes in the space named after the minor; never in Qing spaces; the South only during the American Civil War; Italy after unification uses the MPIT | Action | L | done (IE-2b; the Civil War read as a CSA control marker on the map) | American Civil War | S |
| F-5 | 12.6 | Remove influence or diplomacy, 1 CP; not influence in a space holding another player's unit; one influence removal per impulse | Action | L | done (IE-2b; IE-R9: one removal of either kind) | Berlin Conference: no removal of influence in Africa | S |
| F-6 | 12.11 | Pacification 1 CP: a land unit in the space; marker 0 placed on entry (2 in a naval base); 2d6 + marker (+1 with own naval unit in an adjacent box) ≥10 → control; failure +1; once per space per impulse; marker removed when the units leave | Action | A/L | none: the dice are the generic ones | Continental Focus and Continental Power (2 CP); elite colonial EF and Zouaves +1; Graveyard of Empires and Boers counters (12.11.2); rebels first (12.12.1) | M |
| F-7 | 12.11 | An event's pacification marker in a controlled space takes the key off the count until it is pacified (Algeria and Dagestan start with one) | any | A | done: `ie_tracks.py:113-117` | events | S |
| F-8 | 25.6.2 | All pacification markers removed after the National Will step | GW | A | none | — | S |

### G. Alliance system and minor-power diplomacy

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| G-1 | 8.1.1, 8.1.2 | Neutral players cannot be invited into wars; players in an alliance cannot attack fellow members or minors allied to them or carrying their diplomacy marker | war | L | none | UK Maintaining the Status Quo (33.2) | S |
| G-2 | 8.1.3 | Committed goes to aligned before neutral | Alliance | A | done: `games/ie/alliances.py:80-106` | — | S |
| G-3 | 8.2 | A declaration of war shifts the defender away from the attacker; if both are neutral the defender chooses; a unified Italy attacked by a neutral without aid rolls 1–3 TE / 4–6 TA | war | A/P | none | Balance of Power: no shift for the UK or its joiners (14.2.1) | S |
| G-4 | 8.3, 16.2 | Harsh terms (2 options on the primary belligerent): both shift away; random if both neutral | war | A | none | — | S |
| G-5 | 8.4 | At most 3 players per alliance (the defender's forced shift and Italy excepted) | any | L | done in resolution (`alliances.py:88-89`); none for war shifts, the GW and 23.5 | — | S |
| G-6 | 8.5, 12.7 | MPIT 1–4 CP: add influence to any power's markers, any direction; add only; not removable by 12.6; not limited to once per impulse | Action | L/B | done (IE-2b, the action `mpit`); the free CP of 33.3 done 22 Dec (`national.py`, a choice before the Alliance Resolution, with ie_auto "nat"); 22.2 still by hand (text missing) | FR Third Republic 2 free CP (33.3, manual, design doc §34); Italy +2 free CP after unification (22.2) | S |
| G-7 | 8.5 | After each resolution: marker at the current position = 1, the others 0 | Alliance | A | done: `alliances.py:156-166` | — | S |
| G-8 | 8.6, 8.6.1 | Resolution: order by total influence, ties by turn order; one kind → automatic; else a die per kind + influence; tie → the player chooses (Italy rerolls); difference ≥10 → double shift; may run 3 times a turn | Action/End | A/P | done: `alliances.py:109-147`, `deck_engine.py:5972-6085`; ties asked, auto-rolled on turn advance | Shifting Alliances, Alliance System (`deck_engine.py:5968`) | S |
| G-9 | 12.8, 4.2.1 | Minor alliance 3 CP: needs own diplomacy marker; one player per minor; ≤5 minor allies per player | Action | L | done (IE-2b; the 5 allies are the 5 diplomacy counters) | Metternich (33.4); Liberation (13.1.1); Seeking Aid (13.4.2) | S |
| G-10 | 12.9, 12.9.1 | Remove a minor alliance, 4 CP (3 CP with naval supremacy): flip to the diplomacy side | Action | L | done (IE-2b; naval supremacy as IE-R13 proposes) | — | S |
| G-11 | 13.4.1 | Abandoning an attacked minor ally: −1 stability, shift away; Italy +10 neutral MPIT per player who refused | war | A | none | truce exception (14.0) | S |
| G-12 | 14.0 | Refusing a call to war: aligned +5 neutral MPIT; committed −1 stability and +10 neutral; no penalty if joining would break a truce | war | A | none | — | S |
| G-13 | 13.5, 16.3, 20.7 | Truces: 1 turn after a white peace, else 2; no attacking or joining against a truce partner; progressed in the End Phase | war/End | L/A | partial: progression done (`end_phase.py:190-206`); exchange and legality none | — | S |
| G-14 | 33.4 | AU Reforms 3 CP, Expand Citizenship 3 CP (≥3, +1 difficulty per citizenship, optional −1 stability for +2), Incorporate 3 CP | Action | L/A/P | done (IE-2b: Grant Rights, Expand Citizenship with its die, Incorporate; Unstable Situation N-3 rolled by IE-6 with ie_auto "end") | Hungarian Obstinacy IE-085 (checked, group influence) | M |

### H. Declaring war and the wartime SoP

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| H-1 | 12.17 | Declare war for any CP (the card's CP set initiative and budget) | Action | L | none | — | L |
| H-2 | 12.17.1 | No declaration by home card or CP when WTT ≥3; never against the US or the CSA | Action | L | none | Event wars exempt, e.g. Balkan Wars (#100) | S |
| H-3 | 13.0 | War aim (liberation, unification, conquest) and ≤2 target spaces, marked | war | P/L | none | — | M |
| H-4 | 13.1 | Liberation: defender-controlled spaces in rebellion (rebels plus a WoI) or the attacker's original home spaces; never dual home spaces | war | L | none | RU through the Russo-Turkish Wars home card (Balkans); AU Arbiter of Italy before unification (13.1.2, 33.4) | S |
| H-5 | 13.1.1, 21.2 | Liberated minors become independent and allied to the liberator; target rebels are friendly and may support and occupy | war | A | none | — | M |
| H-6 | 13.2 | Unification: GE against German spaces; AU against full-citizenship nationalities | war | L | none | — | S |
| H-7 | 13.2.1, 22.1.6 | Italian War of Unification: any player with a diplomacy or ally marker on Sardinia-Piedmont or the Two Sicilies; names the beneficiary and allies with it; ≤2 adjacent Italian spaces; on a win it must take territorial cession; then a unification roll | war | L/A | none | — | M |
| H-8 | 13.3, 13.3.1 | Conquest: WTT +1, then the attacker loses stability equal to the WTT; ≤2 spaces, ≤1 of them a key; no capitals or subcapitals | war | L/A | none | — | S |
| H-9 | 13.4 | Attacking a minor with a player ally = attacking that player; never attack your own allied or diplomacy minors, or those of your player allies | war | L | none | — | S |
| H-10 | 13.4.2, 13.4.3 | Seeking Aid: the diplomacy-marker holder first, then the Non-Player Alliance Table (roll-offs); the aider allies; the attacker and its allies excluded | war | P/A | none | — | M |
| H-11 | 13.6 | The defender may surrender → major victory, shift; minors alone never surrender | war | P | none | — | S |
| H-12 | 13.7, 14.0 | Defender and joining allies play a card for budget; never a mandatory card; minors alone get no budget | war | L | none | — | S |
| H-13 | 14.0 | The attacker first asks its allies; an ally needs a valid card; minors and Italy join at the primary belligerent's discretion | war | P | none | UK Maintaining the Status Quo; Balance of Power (UK home card, 14.1, 14.2.1) | M |
| H-14 | 14.1 | Primary belligerents; two defenders (GE or FR home cards) agree a primary, or the attacker decides | war | P | none | GE/FR home cards; Balance of Power | S |
| H-15 | 14.3 | Initiative: higher card CP first; ties GE, then higher industry, then a roll; Italy always last | war | A | none | Bewegungskrieg (33.1) | S |
| H-16 | 14.3 | War budget = card CP + industry; Italy 2; minors alone 0 | war | A | none | Second Empire +1 (33.3) | S |
| H-17 | 15.0 | Maneuver: 1 CP per impulse in initiative order; pass only with a budget ≤2; all pass consecutively → the war ends | war | L | none | GE Superior Staff Work free deploy in its first impulse (33.1) | M |
| H-18 | 15.1 | At the start: opposing units already in a naval box fight; then the UK's free naval move | war | A | none | Rapid Deployment (33.2) | S |
| H-19 | 15.2 | Only the wartime actions (no recruitment or refit) | war | L | done: moves (`war_loose.panel_move`), builds 22 Dec (`national.build_in_war`: recruit and refit refused, group war; forts, EFs, new ships warn) | — | S |
| H-20 | 15.2.1 | Wartime naval move: stop on entering a box with enemy units; occupy an empty enemy naval base, then 1 adjacent box and stop; a base with only EFs → EFs eliminated and the base occupied | war | L/A | none (the battle itself, K) | — | M |
| H-21 | 15.2.2 | Joint naval operations marker; leftover markers removed and their CP lost at the end of the war or GW turn | war | B | none | — | M |
| H-22 | 15.2.3 | Deploy reserves: ½ industry (min 1, max 3) into own (not ally's) controlled or occupied main-map space with a land-only LoC; they cannot attack, support or move that impulse | war | L | partial: a battle's attacker can hold back freshly deployed armies (`deck_engine.py:6205`); no deploy action | GE Superior Staff Work; Poland +1 reserve (22.5); Italy industry = 1 (15.4.1) | M |
| H-23 | 15.2.4 | March: all land units 2 spaces (clear) or 1 (difficult or severe); not into enemy land units, enemy forts or neutral spaces; through empty enemy spaces; enemy naval units there displaced; rebels stop the move | war | L | none | — | M |
| H-24 | 15.2.5 | Rail: ⌈industry/2⌉ armies, unlimited distance through friendly spaces; never along severe connections; attached ECs free; ECs and EFs alone count as armies | war | L | none | TSRR: 1 army per impulse for RU and allies (33.5) | M |
| H-25 | 15.2.6 | Land battle 1 CP: an adjacent space with enemy units or a fort; own unit in the attacking space (allied minors count) | war | L | partial: adjacency and own unit checked (`deck_engine.py:6146-6162`); at-war status, CP and impulse not | Rebels from the same space (12.16) | S |
| H-26 | 15.3 | Occupied, not controlled, until the war ends; the last power alone in a space occupies it; LoC through occupied spaces | war | A/B | partial: occupation markers exist and are read by retreats (`battle.py:472`); set by hand | — | M |
| H-27 | 15.4 | Minors move with their ally's march, rail and naval moves (they count against the limits); attack when an allied power with units in the space activates it | war | A | partial: battle sides (`battle.py:449`) | — | M |
| H-28 | 15.4.1, 22.4 | Italy at war: controlled by an allied player; its impulse last; budget 2; industry = 1 for rail and deploy; defending alone, deploys to the goal spaces | war | A/P | none | — | M |
| H-29 | 15.4.2 | Minors defending alone never move or attack; they may retreat | war | A | partial: the minor's battle declaration is automatic (`deck_engine.py:6226-6229`) | — | S |
| H-30 | 15.5 | The war ends: a primary belligerent's capital occupied (subcapitals do not count before the GW); all pass; surrender at the start or end of any impulse (the defender may refuse); negotiated or white peace | war | A/P | none | — | M |
| H-31 | 15.6 | Occupying a non-primary player's capital knocks it out: its allies' units in its territory displace; special treaty option | war | A | none | Italy (Rome); minors never | M |
| H-32 | 16.1 | Victory types: major, normal (all targets), defensive (occupies an attacker space or blockades), negotiated (binding), white, ally knockout | war | A/P | none | — | M |
| H-33 | 16.1.1, 7.1.1 | Major victory: 2 options; attacker +1 stability, defender −1; never against non-players | war | A | none | France becomes the Third Republic on losing a war (33.3) | S |
| H-34 | 16.2 | Treaty options, each at most once; the primary belligerent distributes the spoils | war | P/L | none | — | M |
| H-35 | 16.2.1 | Territorial cession: control or liberate the targets; compulsory in liberation and Italian unification wars | war | A | none | — | S |
| H-36 | 16.2.2 | Realignment: take one minor ally of the loser; GE in a unification war takes all the German minors allied to the loser | war | A/P | none | — | S |
| H-37 | 16.2.3 | War reparations: +1 card marker to the winner, −1 to the loser; requires occupying one home space of the loser; players only | war | L/A | none | — | S |
| H-38 | 16.2.4 | Righteous defense (defender only): one occupied enemy key or territory (no occupation needed after a major victory), or one of its own home spaces held by the attacker; may go to an ally; needs a LoC | war | L/P | none | — | S |
| H-39 | 16.2.5 | Colonial cession: one colonial key or naval base of the loser without occupying it; a colonial home space only if occupied | war | L/P | none | — | S |
| H-40 | 17.0 | Demobilization: blockade check; reserves home; displace units in enemy territory; free redeploy then free naval move, the winners first | war | A/P | none | Indian armies to India or Bengal (33.2); Jihad markers discarded (33.6) | M |
| H-41 | 17.1 | Blockade: no LoC from the capital to a box other than the Baltic or Black Sea → −1 card marker; enforcing it is optional; major victors exempt; RU reaches the Pacific only with the TSRR | war | A/P | none | TSRR | M |
| H-42 | 33.5 | Second Rome: RU occupying Istanbul at the end of a war it won takes control; Ankara becomes the OT capital | war | A | none | — | S |
| H-43 | 33.1 | German Confederation: after a won unification war, GE takes control of one German minor ally, which is removed | war | P | none | — | S |

### I. Land combat (18.0)

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| I-1 | 18.1 | Battle sequence: chit; main attacker and defender; BDRM; support; elite; combat cards; dice; CRT | war/peace | A/P | done: `deck_engine.py:6128-6470`, `games/ie/battle.py` | — | — |
| I-2 | 18.1.2 | The active player is the main attacker; the defenders choose the main defender; a non-player leads only with a majority of armies | battle | A/P | done: `battle.py:173-186` | — | S |
| I-3 | 18.2.1 | Modifiers: main-force FP; one elite +1 per side (in the main force); worst stability modifier (Indian armies only if India unstable; Arab rows; minors alone never); difficult or severe connection −1; only reduced armies −1 (not in a fort); amphibious −1; broken LoC −1; Jihad −1; manpower exhausted −1 | battle | A | partial: modifiers read from the map are done (`battle.py:189-210`); amphibious, LoC, Jihad and exhausted are typed in as "extra" ±6 (`deck_engine.py:6215`) | Prussian Military Tradition IE-041 and Dreyfus Affair IE-098 done (`effects.py:121-134`); British 1st Army +1 before the GW (33.2) **not** applied; New Rifles; Jihad (33.6) | S |
| I-4 | 18.3 | Support: ≤2 spaces per side; all armies of a space adjacent to both, else 1; none through red connections; halved once (difficult only; another power; a Russian home space; a trench battle in the GW) | battle | A/L | done except trenches: `battle.py:219-280` | Endless Space (33.5) | S |
| I-5 | 18.3.3 | Armies just deployed cannot support; forts never support | battle | L | partial (the hold list) | — | S |
| I-6 | 18.4 | CRT; Hydraulic Recoil `*` and `**` | battle | A | done: `battle.py:45-72` | Hydraulic Recoil IE-091 | S |
| I-7 | 18.5 | Machine Guns: non-rebel rolls of 1–2 count as 3 | battle | A | done: `battle.py:290-297` | Machine Guns IE-080 | S |
| I-8 | 18.6 | Losses: the attacker applies first; the first step in the main force; non-player units eliminated only once the player units in the stack are reduced | battle | L/P | done: `battle.py:356-423` | — | S |
| I-9 | 18.6.2, 5.3.1 | An EC dies with its army; after MG or HR, an EC whose bonus is used against a non-rebel army is eliminated | battle | A | done: `deck_engine.py:6418` | MG, HR | S |
| I-10 | 18.6.3 | EF losses (an EF-only force cannot eliminate armies; with armies, EFs lose one per army step; elite EFs act as ECs) | battle | L | done: `battle.py:379-408` | — | S |
| I-11 | 18.7 | Defenders retreat 1 space to a friendly controlled or occupied space; no space → eliminated; the fort falls; overstacking allowed | battle | L/P | done: `battle.py:464-504` | Trenches cancel retreats (28.1.1); forts cancel retreats before GW turn 1 (28.2) | S |
| I-12 | 18.7.1 | At least 1 main-force unit advances; supporters do not | battle | L/P | done: `battle.py:507-517` | — | S |
| I-13 | 18.8 | Decisive attacker win: advanced units take a free land battle or 1 extra space, once per impulse | battle | P | partial: a notice only (design doc §15, 7c-1b) | — | M |
| I-14 | 12.16 | Peacetime land battle against rebels, 1 CP, from an adjacent space or the same space | Action | L | partial: same-space rebels allowed (`deck_engine.py:6152-6154`); no CP | — | S |
| I-15 | 21.2, 21.3 | Rebels: never move or retreat; no MG; in peacetime they support only rebels of their nationality; allies may optionally support a fight against rebels | battle | A/L | partial: no retreat and no MG done (`battle.py:293, 493`); support rules none | — | S |
| I-16 | 21.4 | In a space with rebels and enemy units, fight the enemy first; no occupation until the rebels are gone (unless they are friendly liberation rebels) | war | L | none | — | S |
| I-17 | 5.5.3 | An overstacked defender's FP is capped at the stacking limit | battle | A | none | — | S |
| I-18 | 19.10, 19.10.1 | Amphibious assault (a land battle action): start the impulse in an adjacent box; ≥2× the defender's naval units in the port; ≤2 armies from the same box; an empty port is simply entered; −1; support only adjacent to the defender, 1 army per space | war | L/A | none (only the "extra" field) | — | M |
| I-19 | 3.4.1(4) | An amphibious landing via the Eastern Med lands in the Dardanelles before Istanbul | war | L | none | — | S |
| I-20 | 3.4.1(3) | A fort in Istanbul also counts in the Dardanelles while OT controls both | battle | A | none (`battle.py:117` reads the space's own fort) | — | S |
| I-21 | 7.1.1 | Losing a dreadnought: −1 stability | battle | A | none | — | S |

### J. Naval affairs (19.0)

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| J-1 | 19.1, 19.1.1 | Interception from adjacent enemy ports, one roll per port, ≥5 with modifiers; interceptors cannot be intercepted; winners in European waters may continue | war | A/P | done once the battle is started (`naval_db.py`, `naval.py:155-182`); "+1 only if they started the impulse in the box" approximated (design doc §15) | UK +1 in the North Atlantic | M |
| J-2 | 19.2 | Avoid battle ≥5 with modifiers; not after an interception; not through Gibraltar, the Dardanelles or a canal unless friendly; port stacking | war | A/P/L | done except the straits and stacking (`naval.py:184-209`) | — | S |
| J-3 | 19.4 | Mines in key ports: dice = game turn, 4+ a hit; may retreat after 2; most of the losses on dreadnoughts | war | A | done: `naval.py:295` | — | S |
| J-4 | 19.5 | Naval BDRM (FP with dreadnought halving, forts, stability, ports, only reduced, failed avoid, exhausted) | war | A | done: `naval.py:85-146`; exhausted manpower not modelled | — | S |
| J-5 | 19.6, 19.61 | Losses: majority on dreadnoughts; non-players last; land units at sea lost with their ships | war | L | done: `naval.py:211-273` | — | S |
| J-6 | 19.7 | Retreats: attackers to the box they came from; defenders to a friendly port or an enemy-free box, not that one | war | L/P | done: `naval.py:275` | — | S |
| J-7 | 19.8 | Winners may move units that fought into adjacent friendly ports (not in European waters) | war | P | none (on the map) | — | S |
| J-8 | 19.9 | A fort fights in its port; a defender losing in a port loses the fort; attackers go back to their box | war | A | done (design doc §15, 7c-2) | — | S |
| J-9 | 19.11 | Land units entering an enemy port with ships displace them; the displaced attack and may be intercepted; no avoid | war | A | none | — | M |
| J-10 | 19.0 | A naval battle starts by itself when units move into enemy units | war | A | none: started by a button (`naval_db.py:77`) | — | M |

### K. Supply, LoC, keys, control, flashpoints

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| K-1 | 5.6 | Armies' LoC: an unbroken chain of land connections and/or naval boxes to a supply source (a home key that traces to another home key); peacetime through own spaces, wartime through friendly spaces; boxes without enemy units; never through neutral spaces | any | A | none (`ie_tracks.land_reach`, `ie_tracks.py:86`, is a different key test) | — | L |
| K-2 | 5.6.1 | Non-player supply sources (any of their home keys; may use an allied player's); Italy as a player | any | A | none | — | M |
| K-3 | 5.6.2 | Broken LoC in war: one step loss to the stack at the start of each owner's impulse; −1; no support | war | A | none (−1 typed in) | — | M |
| K-4 | 3.2.1, 33.1, 33.2, 33.6 | Territorial and colonial keys; RU/AU/OT count all as territorial; OT Arab keys apart; Tunisia and Tripoli need a land LoC; GE unification spaces territorial; India = 2 colonial | any | A | done: `ie_tracks.py:108-134`, synced on every write (`:197-247`) | — | S |
| K-5 | 4.7, 21.1 | Control by colour or markers; a space with rebels cannot be controlled | any | A | done: `hand_sizes.py:78-96`, `ie_tracks.py:71-78` | — | S |
| K-6 | 4.7.1, 20.8 | Independent minor power marker | End/any | B | partial: `end_phase.py:230-244`, menu `ie-map.js:100-129`; several flags by hand | — | S |
| K-7 | 3.3, 3.3.2, 4.7.3 | Flashpoint domination when N spaces are controlled (allied minors' spaces count); ties → nobody; the marker taken immediately; Italy's flashpoint ends with unification (3.3.3) | any | A | none: markers moved by hand; the hand size reads them (`hand_sizes.py:113`) | — | M |
| K-8 | 3.3.1 | Power projection (per box 1 or 2; ≤3 European boxes; ≤2 × naval units including allied minors') | any | A | done: `ie_tracks.py:165-188` | — | S |
| K-9 | 3.3.1 | Power Projection domination (top two; a tie for 2nd → none); +1 Industrialization; card only through Influence of Sea Power; the UK only if highest and ≥2× the next | any | A | partial: dominance for Industrialization (`industrialize.py:31-49`); no card bonus (commit 427f81c) | Influence of Sea Power | S |
| K-10 | 3.4.3 | Suez built: Egypt a port on the Indian Ocean; becomes a flashpoint; the boxes connect; the owner may deny passage | any | A | none (board data static) | Suez Canal event | M |
| K-11 | 3.4.4 | The controller of Egypt controls Sinai and the Great Sand Sea; of Tripoli, Benghazi | any | A | none (not in server code) | — | S |
| K-12 | 3.2.5.1, 33.1.1 | German unification spaces GE takes become permanent GE home spaces; minors cease; GE unifies the instant it controls every German space (diplomacy and ally markers count) | any | A | partial: unification detected only for the manpower bonus (`end_phase.py:79-84`) | Unification! NG | M |
| K-13 | 3.2.5.2 | Dual home spaces (independence; Alsace-Lorraine; Lombardy) | any | B | none | — | S |

### L. Rebels, WoI, Italy and Poland

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| L-1 | 20.8 | WoI 0→+1; +1 → independence: units displaced, the loser −1 stability | End | A | IE-6: done with ie_seq (`end_steps.py`: control, −1 stability, displacement with choices) | — | S |
| L-2 | 21.1 | Rebels placed lower the keys; eliminating them under a WoI removes the marker and restores control | any | A | partial: keys done; removal by hand | Sepoy Mutiny; Zulu, Mahdi, Ethiopian and Boxer armies (always rebels, 21.0) | S |
| L-3 | 21.5, 32.5 | At GW start, player units in rebel spaces displace; rebels are hostile to all; no trenches there | GW | A | none | — | S |
| L-4 | 22.1 | Italy card (mandatory): Minor Power table (−2 DRM optional for the Italy flashpoint dominator); results 22.1.1–22.1.4 | Action | A/P | none | Italy (M) | M |
| L-5 | 22.1.5 | Unification roll ≥7 (+2 if no player controls a space in Italy; +1 per key of the largest Italian minor) | Action/war | A | none | — | S |
| L-6 | 22.2 | Unification effects (spaces, markers removed, armies, MPIT markers, redeployment, 2 free MPIT CP after a war) | any | A | none | — | M |
| L-7 | 22.3.1 | Kingdom of Italy table (+1 DRM from turn 5) | Action | A/P | none | — | M |
| L-8 | 22.4 | Italian redeployment; Italy defending alone | any | A | IE-6: the End Phase redeployment (`nonplayer.italy`); in wartime not yet | — | M |
| L-9 | 22.5 | Poland: armies = Polish spaces + 1; extra deploy; 2 steps | any | A/L | IE-6: the 2 steps and the limit in the End Phase (`nonplayer.py`); the extra deploy not yet | — | S |
| L-10 | 8.6 | Italy in Alliance Resolution | End | A | done: `alliances.py:45-51` | — | S |

### M. End Phase

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| M-1 | 20.1 | Militarism: one army step (a 1-CP recruitment, 12.2) or keep a level 1–2 fort | End | P/L | done for the choice (`deck_engine.py:5870-5917`, `end_phase.py:266-280`); the step is placed by hand, unchecked | Bots 34.2 | S |
| M-2 | 20.2 | Every fort −1; level 3 always; the Indian fort never | End | A | done: `end_phase.py:167-187` | Indian Fort (33.2.3) | S |
| M-3 | 20.3 | Non-player build step | End | A | IE-6: done with ie_seq (E-11) | — | M |
| M-4 | 20.4 | All naval and embarked land units go to the nearest friendly port (adjacent if possible); no port → eliminated | End | A/P | IE-6: done with ie_seq (`end_steps.py`, `loc.port_destinations`; ties: the owner's choice) | — | M |
| M-5 | 20.5 | Manpower from keys; excess standing armies eliminated (the player chooses) | End | A/P | IE-6: with ie_seq the owner chooses (`end_steps.py`); without it, listed as before | Imperial Germany, A New Way Forward (`end_phase.py:297-301`); The Young Turks (`effects.py:144`); France +1 with 6 colonial keys | S |
| M-6 | 20.6 | Industrialization | End | A | done (C-5) | — | S |
| M-7 | 20.7 | Truces | End | A | done | — | S |
| M-8 | 20.8 | WoIs | End | A | partial (L-1) | — | S |
| M-9 | 20.9 | Alliance Resolution | End | A/P | done (G-8) | Third Republic (33.3), none | S |
| M-10 | 20.10 | WTT −1 (not below 0) | End | A | done: `end_phase.py:247-254` | — | S |
| M-11 | 20.11 | NG draw on turns 1, 3, 5: keep 1; with more than 3, return one | End | P/H | done for the draw and selection (`deck_engine.py:5532-5660`, the turn gate `routers/gameplay.py:538`); the >3 return is unclear | New Administration IE-022 (`deck_engine.py:8052`); Blood and Iron (`:5692`) | S |
| M-12 | 33.2 | Indian armies displace to Bengal or India at the end of the turn | End | A | IE-6: at the end of the turn with ie_seq (`end_steps.py`); after a war not yet | — | S |
| M-13 | effects | Turn-long effects expire | End | B | done: `effects.py:78-89` | Wilhelm II IE-082: remove Otto von Bismarck at the end of the turn (reminder only) | S |
| M-14 | 12.14 | Chained CP lost; the Industrialization track goes back to 0 on every advance path | End | B | done: `deck_engine.py:6655-6700` | — | S |

### N. Stability

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| N-1 | 7.1 | Stability 0–6; the VP penalty only at scoring; stability 0 in the GW → revolution and elimination | any | B | IE-6: the server's own changes stay on the track (`stability.py`) | — | S |
| N-2 | 7.1.1 | Stability changes: WoI independence −1; conquest −WTT; major defeat −1, major victory +1; dreadnought lost −1 | any | A | none | — | S |
| N-3 | 33.4 | Unstable Situation: on each AU stability loss roll; +1 per nationality with rights; 6+ = no effect; else discard a random card or take a −1 card marker; not in the GW | any | A/P | IE-6: rolled on the AU losses the server makes (independence, Expand Citizenship); AU's choice | — | S |
| N-4 | 33.3 | France becomes the Third Republic on losing a war or at stability 1; never during the GW; the abilities change | any | A | IE-6: at stability ≤1 from the server's changes (`stability.py`); losing a war with IE-5 | — | S |
| N-5 | 25.4, 30.0 | Entering the GW at 0 → +1; the GW stability table | GW | A | none | Scorched Earth (33.5); Local Autonomy (33.6) | M |

### O. National Goals, VP, victory

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| O-1 | 2.4 | Each NG deck has 8 cards (AU 9, one for the 1870/1880 scenarios); reshuffle before every draw | End | B/H | done, but the comment at `deck_engine.py:5436` says "10-card": check the data | — | S |
| O-2 | 2.4.1 | NGs secret until the GW or the end of the game; players may lie about them | any | H | done: `secret=True` (`deck_engine.py:5483-5515`); revealed at the GW (`:6695`) and at game end (commit 6f8a00c) | "a card or national characteristic instructs" (Blood and Iron: face up) | S |
| O-3 | 2.4.2 | Achievement NG 3 or 4 VP; ranked NG 3/2/1 with tie-skipping; only the selector scores | end/GW | A | none (the NG's VP is shown from `ops_value`; scoring by hand) | Per-NG conditions (card texts; "the GW does not occur" NGs) | L |
| O-4 | 2.2.1 | End of turn 7: reveal and total VP (stability penalty, GE and RU special VP, event penalties) | end | A | partial: NGs revealed; no totals | Extreme Militarism −1 VP; Second Rome 2 VP | M |
| O-5 | 2.2.2 | An alliance wins the GW: with no neutral it wins as a team; else its best VP + (4 − GW turn) against the best neutral's; eliminated players lose | GW end | A | none | — | S |
| O-6 | 2.2.3, 31.0 | End of GW turn 5: the neutral with the most VP, else the highest stability | GW end | A | none (the game simply ends, `deck_engine.py:6838-6858`) | — | S |
| O-7 | 2.2.4 | Auto-victory on N territorial keys (from the display) | any | A | none (threshold data missing) | — | S |
| O-8 | 2.3 | Ties: everyone tied wins | end | A | none | — | S |

### P. World Tension and the Crisis Table

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| P-1 | 3.7, 4.9.3 | The WTT track; reaching 5 → crisis roll by the active player | Action | A | partial: a warning only, no roll (design doc §15, 7b-2) | many events raise the WTT | S |
| P-2 | 23.1 | Inciting event sequencing: text before +WTT applies; roll; GW → the rest is ignored | Action | A/P | none | — | M |
| P-3 | 23.2–23.4 | Crisis results: Balkan State table rerolls; `**` special results draw minors in; a "bordering nation" chosen by the active player; impossible results → a member of the opposing alliance is blamed | Action | A/P | done (28 Dec, `gw.py`, `gw_join.py`, with "gw" in `ie_auto`) | Assassination, Black Hand, Bosnian Crisis, Balkan Wars, Powder Keg, Moroccan Crisis, 'Urabi Revolt, Impulsive Leader, Naval Arms Race | L |
| P-4 | 23.5 | Neutral players drawn in by the crisis choose an alliance (not the one with more players, not 3), or by random if several | Action | P/L | done (28 Dec, `gw_join.py`, with "gw" in `ie_auto`) | — | S |
| P-5 | 13.3 | Wars of conquest raise the WTT | war | A | none | — | S |

### Q. Great War

| ID | Rule | Statement | Phase | Type | Status | Cards / exceptions | Diff |
|---|---|---|---|---|---|---|---|
| Q-1 | 25.1 | Discard every action card, home cards included | Outbreak | A | done: `deck_engine.py:6728-6761` | — | S |
| Q-2 | 25.2, 25.2.2 | Alliances join; neutrals do not; the US chit; the empty-alliance procedure | Outbreak | A/P | done (28 Dec, `gw_join.py`, with "gw" in `ie_auto`) | American Civil War / CSA | M |
| Q-3 | 25.2.1 | Minors join only through `**` crisis results or the Minor Power Entry GW card | Outbreak | L | done (28 Dec, `events_gw.py`, `gw_join.py`, with "gw" in `ie_auto`) | Minor Power Entry | S |
| Q-4 | 25.3 | Italy: aligned rolls 4+ to join, else goes neutral; committed joins; Italy blamed → joins | Outbreak | A | none | — | S |
| Q-5 | 25.5 | Score NGs; a player with fewer than 3 draws 3 and keeps 1 until it has 3 | Outbreak | A/P | partial: NGs revealed (`deck_engine.py:6695`); no top-up, no scoring | — | M |
| Q-6 | 25.6 | National Will: EC plus 0–3 track boosts by VP (not the same track twice; a maxed track gives a bonus reserve); UK special; in turn order | Outbreak | P/A | none | — | M |
| Q-7 | 25.7, 25.7.1 | GW turn order: alternating alliances; GE's alliance first (else UK, FR, AU, RU); secret and simultaneous; bonus impulses for the smaller alliance | Outbreak | H/P | done (28 Dec, `gw_db.py`, `gw_order.py`, with "gw" in `ie_auto`) | Bewegungskrieg | M |
| Q-8 | 26.0 | Planning: reshuffle the GW discard; 1 GW card each (neutrals too); hand limit 1; holding skips the draw | GW | A/L | partial: reshuffle and deck gating done (`deck_engine.py:6870-6882`, `:7659`); the deal is by hand | — | S |
| Q-9 | 26.1 | GW combat cards: placed face down in front of their target, never discarded; flipped at Planning; may be given to an ally; public | GW | B/H | none | Technological Terror (GW #4) and the other GW combat card | M |
| Q-10 | 26.2 | Budget = industry (min 2); Italy 2, US 4; transfer 1 CP to an ally with a LoC | GW | A/L | none | Second Empire +1 | S |
| Q-11 | 27.1 | Impulse: ≤1 CP action plus an optional GW card (a bonus action before, or an event after); the bonus action may not repeat the action nor be a land battle; pass only with a budget ≤2 and no Exhaustion in hand | GW | L | none | GE's free deploy is not counted (33.1) | M |
| Q-12 | 27.3 | Exhaustion must be played at some point in the turn, with an action, before the budget reaches 0 | GW | L | none | Exhaustion | S |
| Q-13 | 27.4 | Neutrals: only GW card events, after the belligerents, in turn order | GW | L | none | — | S |
| Q-14 | 27.5 | GW actions: wartime actions plus Refit 1, Draft 1 CP + 1 MP, EC 1, Refit Fleet 1 | GW | L | done (28 Dec, `gw_build.py`, with "gw" in `ie_auto`) | — | M |
| Q-15 | 27.5.2 | Draft: 2 reduced armies in controlled home keys, one per space, not in trench-battle spaces; an EF may replace one (colonial home key allowed), or an allied minor's army; UK JYCA armies come in reduced | GW | L | done (28 Dec, `gw_build.py`, with "gw" in `ie_auto`) | Elite colonial EF, Zouaves | M |
| Q-16 | 27.6 | Manpower 0 → exhausted: no builds; −1 in all battles | GW | A | done (28 Dec, `gw_build.py`, `gw_trench.py`, with "gw" in `ie_auto`) | — | S |
| Q-17 | 27.7 | The maneuver step ends when all pass consecutively or all budgets are 0 | GW | A | none | — | S |
| Q-18 | 28.1 | Trenches in all keys from GW turn 1 (never in rebel spaces); attacking needs a full-strength army; +1 loss to the attacker | GW | L/A | done (28 Dec, `war_left.py`, `gw_db.py`, with "gw" in `ie_auto`) | — | M |
| Q-19 | 28.1.1–28.1.5 | Trench battle markers and statuses; only units in the space attack; supporters halved; decisive only costs stability; march or rail in and out; naval moves into a port with a trench battle | GW | A/L | done (28 Dec, `war_left.py`, `gw_trench.py`, with "gw" in `ie_auto`) | — | L |
| Q-20 | 28.2 | Forts defend trench spaces alone; before GW turn 1 a fort may be removed to cancel a retreat (not the Indian fort); −1 after each battle | GW | A/P | done (28 Dec, `gw_trench.py`, with "gw" in `ie_auto`) | — | S |
| Q-21 | 29.1, 29.1.1 | Blockade each year (not GW turn 0): −1 max industry (not below 3); the US −1 stability if the North Atlantic holds enemies | GW | A | done (28 Dec, `gw_col.py`, with "gw" in `ie_auto`) | TSRR | S |
| Q-22 | 29.2, 29.2.1 | Colonial War rolls per continent (modifiers, results, a whole continent → the other side's roll is 0); UK and RU stability; bonus CP shared out | GW | A/P | done (28 Dec, `gw_col.py`, with "gw" in `ie_auto`) | — | M |
| Q-23 | 29.3 | Neutrals may join (roll for who chooses first; limits), get a free redeploy and deploy, a turn-order slot, bonus-impulse adjustments; or a free redeploy and 1 CP to a belligerent they can trace a LoC to | GW | P/L/A | done (28 Dec, `gw_join.py`, with "gw" in `ie_auto`) | — | M |
| Q-24 | 30.0 | GW stability changes (territorial or home colonial key lost or retaken; decisive defeat with ≥2 armies or ≥2 ships; dreadnought lost) | GW | A | done (24 Dec, `gw_db.py`, with "gw" in `ie_auto`) | Scorched Earth; Local Autonomy | M |
| Q-25 | 30.1 | Surrender at stability 0 or with the capital occupied (AU, RU, OT need capital and subcapital); minors reassigned; markers removed; bonus impulses; marching and railing through an eliminated power's spaces | GW | A/P | done (28 Dec, `gw_out.py`, `gw_order.py`, with "gw" in `ie_auto`) | Ankara becomes OT capital after the Second Rome | M |
| Q-26 | 30.2, 32.1, 32.2 | The US and Italy: stability 3, manpower 3, CP; surrender rules; the US enters through the South; Mexico and Canada first | GW | A | done (28 Dec, `events_gw.py`, `gw_out.py`, `gw_trench.py`, with "gw" in `ie_auto`) | — | M |
| Q-27 | 31.0 | GW end conditions | GW | A | none | — | S |
| Q-28 | 32.3, 32.4 | Neutral players cannot be attacked; attacking a neutral non-player → the opposing alliance places an ally marker; a neutral player with a marker there may join | GW | L/P | done (28 Dec, `gw_join.py`, with "gw" in `ie_auto`) | — | S |
| Q-29 | 33.2 | UK JYCA armies to London at GW turn 1 Planning, even if the UK is neutral | GW | A | none | — | S |
| Q-30 | 33.6 | Jihad: 3 markers at GW start; −1 to the opponent in battles in OT home, Caucasus or Great Game spaces | GW | P | none (manual "extra") | Jihad (OT home card) | S |
| Q-31 | 24.1 | The GW turn track 0–5, the deck switch, the game end | GW | B | done: `deck_engine.py:6764-6858`, `:6623-6652`, `:7650-7662` | — | — |

### R. National characteristics not covered above

| ID | Rule | Statement | Status | Diff |
|---|---|---|---|---|
| R-1 | 33.1 Continental Focus | Until unified, GE: 2 squadrons and 2 dreadnoughts; pacification 2 CP | done 22 Dec with ie_auto "nat" (`national.pacify_cost`, `german_naval_limit`; AU's Continental Power too) | S |
| R-2 | 33.2 Crown Jewel / India | Only the UK can control India. India independence: displace (not in the GW); eliminate the Indian fort and all Indian armies but 1; the limit becomes 1; India uncontrollable afterwards. India unstable: no +1 card, −1 for Indian armies | partial: the card and the −1 are done (`hand_sizes.py:115-117`, `battle.py:155-162`); the independence effects none; IE-6: independence by a WoI (20.8) eliminates the fort and all Indian armies but one (UK's choice); the limit of 1 and India uncontrollable done 22 Dec as warnings (`national.india_problems`, `india_army_problems`, with ie_auto "nat") | M |
| R-3 | 33.3 City of Light | Max 6 points; −1 each time Paris is occupied; +1 card at ≥4 | done: the card; the occupation loss 22 Dec (`national.city_of_light`, once per occupation, with ie_auto "nat"); the cap needs nothing (the track is 0 to 4) | S |
| R-4 | 33.5 TSRR | +1 card, +2 keys, rail 1 army along it | partial: the card and manpower done (`end_phase.py:72-75, 117-119`); key track? (unclear); rail none | S |
| R-5 | 33.5 Tsarist Repression | +1 card at stability 5 | done: `hand_sizes.py:110` | — |
| R-6 | 33.6 Europeanization | OT cannot industrialize with its own card | done (IE-6: the 12.13.1 warning and the 6 of its roll) | S |

### S. Hidden-information inventory

| ID | Rule | Item | Status |
|---|---|---|---|
| S-1 | 9.0 | Hands secret; showing them voluntarily allowed (11.0) | done generically; voluntary show unclear for IE |
| S-2 | 11.2 | The home card choice (the other is discarded secretly) | done: `deck_engine.py:8417` |
| S-3 | 2.4.1 | NG cards and NG decks | done |
| S-4 | 12.13.1 | Modernization offers: CP stated truthfully, card hidden until accepted | none |
| S-5 | 25.7 | GW turn order set secretly, revealed at the same time | none |
| S-6 | 26.1 | GW combat cards face down but public | none |
| S-7 | 11.1 | Deal draws: random "in full view", the card identity private to the receiver | done (journal does not name the cards, design doc §47) |
| S-8 | 10.4 | A Prep discard reveals the card (the discard is public) | done |
| S-9 | design | Response windows must not reveal who holds what (TM lessons 45fc148, 9f4a533) | n/a until IE has response windows |

### T. Bots (34.0)
Out of scope unless asked. CASTLE plays all six seats with humans. If wanted, the bot rules are loose by
design ("roll a die") and depend on the Bot PAC, which is not in the source.

---

## 3. Ambiguities and contradictions needing a human ruling

Quotes are short; § = rulebook section.

1. **19.1 against 19.8.** 19.1: units in European waters "that were intercepted may continuing moving if they won the battle". 19.8 Clarification: "units that fought in a naval battle in a European Waters naval box … may not continuing moving." These contradict each other.
2. **Who controls Italy at war.** 15.4.1: "controlled by their player ally who is the primary belligerent". 22.4: "controlled by the allied player who is earliest in the wartime initiative order".
3. **16.2.3 War reparations.** "The attacker must occupy at least one home [space] … controlled by the losing power." A defender that wins: can it impose reparations, and what must it occupy?
4. **16.1.2 Normal victory.** "the attacking side must control all … spaces they targeted", but 15.3 says spaces are only *occupied* during a war. Presumably this means occupy. Confirm.
5. **16.1.3 Defensive victory.** The text is garbled: "either: one occupies a space controlled by the attacker at the start of the war, or (2)…". Must the space be occupied at the end of the war?
6. **16.2.1 after a capital capture.** Does territorial cession give targets the winner did not occupy?
7. **29.1 Blockade.** "decrease the **maximum** industry level … by one. This cannot reduce a player's industry level below three." Is this a cap on the track, or −1 to the current industry?
8. **12.14 CP Chain.** "The spent CP can only be used to conduct a single action which cannot exceed 4 CP." Does the 4-CP cap include the CP of the card played with the chain? Is a series of 1-CP naval moves "a single action"?
9. **12.5 against 12.6.** 12.5: "Place Influence or Diplomacy … only once per impulse" (one placement of either kind?). 12.6: "can only remove 1 influence marker per impulse". Is diplomacy removal unlimited?
10. **12.5.1 LoC to an uncontrolled space.** The LoC passes only through *controlled* spaces in peacetime. Must the target be adjacent to one, or reachable through a port?
11. **12.11 Pacification without own influence.** A player's unit sits in an uncontrolled space where *another* player has influence (EF teleports need own influence, but war, retreats or events can put units there). Can it pacify?
12. **12.12 Fort placement.** "Forts can only be built on the main map". In any space, or only controlled or home spaces? Upgrading during war is excluded only by 15.2.
13. **12.9.1 Naval supremacy wording.** "in port spaces adjacent to a naval box where they have more naval units than the player allied to the minor power". Which port: one of the minor's ports?
14. **3.3.1 Power Projection with ties at the top.** Only "tied for second" is covered. CASTLE decided: 2 tied for first both dominate; 3 or more tied for first, nobody (`industrialize.py:31-49`).
15. **5.1.4 EF FP against a mixed enemy force** (armies and EFs): 2 or 0? CASTLE: 0 if any non-rebel army (`battle.py:140-142`).
16. **3.2.4 and 18.3.1.** Is the TSRR (red highlighted in yellow) a "red connection" that blocks support? CASTLE treats it as one (`battle.py:36`).
17. **8.2 Shift direction** when the attacker is neutral and the defender sits in an alliance box ("shift away from the attacker"). Towards committed, or no shift?
18. **8.6 One influence type ≥1** "automatically is shifted". Is a double shift (8.6.1) ever possible without rolls? And a tie the player "chooses" when one of the tied directions is blocked by 8.4?
19. **12.0 End of the Action Phase and resuming after a war.** "all players consecutively pass": consecutive in impulse order. After a war ("mini turn"), whose impulse is next: the player after the declarer?
20. **12.0 / 10.2 Held cards.** Is a card kept for next turn part of the next deal's count, or extra?
21. **9.1.1.1 and 2.1** say the Prep discard cannot take the home card, but home cards are chosen in Diplomacy, after Prep. Is either home card in hand during Prep?
22. **IE-047 Dual Monarchy blocks passing** in CASTLE (commit 88bc758). The rulebook (33.4) only says it is added to the hand on turn 2. Confirm.
23. **14.3 Initiative with 3 or more participants.** Descending card CP among all players who played a card (joining allies included)?
24. **15.0 / 27.1 Pass only with budget ≤2.** What if a player with a larger budget has no legal action?
25. **15.2.4 March "two spaces"** through an empty enemy space: does passing through occupy it (15.3, "last player to solely be in a space")? Must all units move together, or may each go its own way?
26. **18.7 Retreat** "to a friendly controlled or occupied space". May the destination hold enemy units? CASTLE refuses it (`battle.py:477-479`).
27. **5.5.3 Overstack loss** "at the beginning of their owning player's impulse". During a war, a wartime impulse or an Action-Phase impulse? A non-participant has no wartime impulses.
28. **5.6 Supply source** "home key … that can trace a LoC to at least one other of their home keys". Do colonial home spaces count? (They are not keys, 3.2.5.) And a player left with one home key?
29. **20.4 "nearest friendly port".** Do allied minors' ports count? Influence spaces do. And "If a power does not control a port": controlled, or friendly?
30. **20.8 / 4.7.1 Several flags.** Which nationality becomes the minor? CASTLE leaves it to the players (`end_phase.py:23-24`).
31. **20.5 / 33.1 / 33.4 "one time bonus".** Already ruled permanent by the table (`end_phase.py:11-13`). Keep it recorded as a ruling.
32. **22.1 Italian table DRM.** "The player who dominates the Italy Flashpoint may apply a −2 DRM". Even when that player is not the active player? The "≤0" result only exists with this DRM.
33. **22.4 Italian redeployment** "spaces that are adjacent to player controlled spaces (usually Piedmont and Lombardy)" is not deterministic. Which player? How many?
34. **13.4.2 Seeking Aid roll-off** when one of the two listed players is the attacker or allied to it. Does the other simply go first?
35. **13.6 Surrender = major victory.** May the attacker then impose harsh terms (two options)? 16.1.1 gives two options.
36. **33.3 "if FR loses a war".** Is it a defensive victory against France as attacker? An ally knockout? A negotiated peace in which France concedes?
37. **33.4 Unstable Situation** "On a roll of a 6 or higher AU passes". This reads as "succeeds", not as an impulse pass. Confirm.
38. **27.1 Bonus action restriction.** "not allowed to … (2) conduct a land battle action during their impulse". Does it mean the bonus action can't be a battle, or no battle at all in that impulse?
39. **28.1 Trenches.** "At the start of GW turn 1 all keys automatically contain trenches" against 3.2.1 "All keys will contain trenches during the GW" (GW turn 0?).
40. **28.1.1 Statuses.** After a Deadlock, does the next successful attack give advantage to whoever attacked? Can the Attacker be "forced to retreat" out of the space while holding the advantage?
41. **30.1** "surrenders … if their capital is occupied" when RU has taken Istanbul (Ankara becomes the capital, 33.5). Is OT's subcapital then still needed?
42. **25.7** "If the GE player is neutral the alliance with the UK always goes first …". What if the UK is neutral too, and who is placed first within the alliance?
43. **2.4 NG deck size.** 8 (AU 9) in the rulebook, against the CASTLE comment "10-card" (`deck_engine.py:5436`). Check the seeded data.
44. **Cross-reference typos** to confirm: 2.1 cites 12.16.2 (= 12.17.2); 4.8 cites [12.12] for pacification (= 12.11); 12.11 holds "12.12.1"; 13.2.1 cites 22.2.6 (= 22.1.5); 15.2.6 cites 19.9 (= 19.10); 17.0 cites [12.14] for redeployment (= 12.15); 22.2 cites [22.5] (= 22.4); 6.0 cites [33.22] (= 33.2.2).
45. **Card-driven ambiguities cannot be listed** without the card texts (response conditions, "the GW does not occur" NGs, the home cards' war effects, Balance of Power's "If the defender agrees"). This is the largest single risk.

---

## 4. Lessons from TM and safeguards for IE

TM history used: 85 commits touching `backend/app/castle/games/tm` (`git log -- backend/app/castle/games/tm`),
plus TM commits elsewhere and the audit sections of `docs/CASTLE_FASE2_DISENO.md` (§30, §37, §44).
TM's first enforcement wave ran from 20 Nov to 19 Dec 2026. It was followed by four audit rounds
(`tests/tm_audit.py`: full synthetic games, 100-game runs) that found most of the bugs below.

| # | Bug class | Concrete TM examples | Safeguard for IE |
|---|---|---|---|
| 1 | **The rule lived only in the menu or UI, not at the endpoint** (and players could PATCH state) | 4d8ae39: the action POST built a Nao before turn 3, a corsair for a non-Muslim, Consolidate for a non-French power; a Response card played for CP out of turn was accepted; players could rewrite `tm_impulse`, the VP record and sieges by PATCH. 7b403e0: impulse order enforced only later | **One validator per action**, called both to build the menu (`why_not`) and to accept the POST. A test asserts that every menu option the validator offers is accepted, and every one it refuses is refused. From day 1, IE game variables are writable by players only through actions; the moderator keeps free edit |
| 2 | **The server's own default or auto plans broke its own rules**, and the game got stuck | 6166100: the Winter 18.5 default plan sent units to elimination, then the server refused it. 562819a: the default plan put Castile and Aragon in Cagliari against 18.5. c8f6b61: a question to a minor power with no player "left the whole game waiting" | Every auto-plan (IE: loss suggestions `battle.py:426`, retreats, displacement, minors defending alone, Italy) is **generated through the same validator** and covered by an invariant test: "an auto-answer is always accepted". Any question to a power with no player is answered by the server at once |
| 3 | **Physical counter constraints made forced consequences refusable** | 8a366b9 and §30: a loss the counters could not show was refused, and the refusal fell on whoever answered next (a whole turn stopped). e145087: events placed units beyond the pool. 834481f: a class overdrawn by losses could not move | A **forced consequence (loss, elimination, displacement, End Phase step) is never refused**: it is applied, and any inconsistency (counter limits 4.2, minor counter mix 12.8, port stacking) becomes a journal warning. Only **choices** are validated |
| 4 | **A refusal came too late, or at a step where the player could no longer change the choice, or landed on the wrong player** | b6f2b1d: a split the counters cannot make, refused when the move starts rather than on entering. 834481f, 5bded6a: the formation limit checked at the destination step after the units were chosen. §30: a refusal "fell on whoever answered then (a card window, another player's headline)" | Validate at **the first step where the choosing player decides**; carry the validated plan through the sequence. In IE: war aims and targets at 13.0; support, elite and losses per battle step; joining a war at 14.0 |
| 5 | **The relations (friend, enemy, neutral) model was incomplete** | §13: the server's diplomacy table knew 5 majors, so Beltranejos and Catalonia were at war with nobody. 871c5ae: a minor's alliance read from one side only (Navarre refused entry to Paris). 02b968c: an enemy's ally alone barred or opened the way. 9685646: the move refusals had to be re-checked case by case | IE needs **one `relations(state, a, b, context)`** returning friendly, enemy, neutral or rebel-friendly for the cases 4.9.4, 8.1.2, 13.1.1/21.2 (liberation rebels), 15.4, 21.5, 32.3, with an **exhaustive pairwise test table**: players, minors with and without ally or diplomacy marker, Italy, the US and CSA, rebels and WoI, truces, occupied spaces. Every check uses it |
| 6 | **Card exceptions were not modelled, so legal plays were refused** (and the reverse) | 9685646: The Rise of France made Papal spaces allied but not the Papal units. 4e96d1d and 777dbdf: home card CP limited to its power; a Foreign War minimum takes the first recruits. 7b403e0: no Nao through Seed of an Empire before turn 3. c448f13 and 4f4bbe1: "the owner's rulings" on mandatory discards | **A card-exceptions table before any check.** Get the IE card texts into the repo first (an export, like TM's `data_tm_catalog.json` and the §17 workflow). For each rule in §2, list the cards that bend it. Checks consult an "exceptions in force" registry (extend `games/ie/effects.py`). Every card shows ⚙ auto / ⚙ partial (TM's REGISTRY pattern, design doc §17). Anything unmodelled is "warn" |
| 7 | **Choices asked at the wrong time** (too early, or blocking everyone) | a51fae9 (IE!): Militarism chosen before passing could be invalidated by a later attack, so it moved to after all passes. 0a86f44, 2af9540, 3d3dccd: windows asked every player on every move; the table waited for nothing. 3629611: any-moment cards needed a pause after each action | Model the **segment where each choice is legal** from §1 (12.17.2 steps, 18.1 order "attacker first"). Collect a choice at its **last legal moment**. Response windows per player: held, ask or never (TM `windows.py`), default never, so async play does not stall |
| 8 | **State not cleaned at the end of turn or war, or cleaned in the wrong order** | 743a23d: "18.4 before 18.7: the Loaned markers come off as the Winter starts" (the order was wrong). 48b203b: private settings silently voided the undo. 2edfa18: stale "warn only" label. IE today: chains and Industrialization reset on every advance path (`deck_engine.py:6655`) only after the fact | Write the **cleanup list per boundary** (end of impulse, war, Action Phase, turn, GW turn) from the rulebook: 12.14 chains; 15.2.2 joint ops CP lost; 17.0 reserves home; 15.3 occupation → control; Jihad markers; turn-long effects; 13.5 truces; Indian armies 33.2; pacification markers removed if units leave. Run it on **every** path (normal, moderator advance, war end, GW, game end) with one function, and test each path |
| 9 | **The moderator could not override or act for a player** | 9f46608: the free Combat form had to be moderator-only and fixed. 48b203b: "the moderator undoes for a player". 4d8ae39: "the moderator assaults with the warning". 9bfeeba: moves outside the phase refused for players, still allowed for the moderator | **Every check has a moderator bypass**, journaled "by hand" (G4). The moderator can **answer for any pending player** (battle, war step, window) and undo the last action. Each rule has a per-game switch: off, warn or enforce (G3, `tm_rules`-style) |
| 10 | **Rules enforced too hard (false positives) or too soft, and promoted without measurement** | 9685646: 13.1 moved from warn to refuse once the special cases were checked. 871c5ae: Navarre into Paris was a false positive. 02b968c: the earlier exception was too permissive | Start every new IE check in **warn**, journal it as "outside the rules", review on staging games, then promote it rule by rule (design doc G3). Keep a list of the promotions with the evidence |
| 11 | **Crashes on empty or edge cases** | e145087: a Surprise Attack with no hits → 500 (empty loss queue). 9bfeeba: a card giving a card back → server error (TM-127) | Property tests over random IE boards (as already done for the tracks, `tests/data_ie_tracks_browser.json`): zero losses, empty forces, no retreat space, no player on a side, all passes, budget 0 |
| 12 | **Board data errors** | c8f6b61: Seville's river port was in the data but nothing read it. 924ca2d: roads added and removed. IE: 592f842 (5 connections removed, 4 kinds fixed), ad22564, 548d119 | Before enforcing movement or LoC, **audit `ie-board.json`** against the map art (connections, kinds, ports, naval bases, flashpoint membership, home and nationality flags, special triangle spaces 3.4.4, the 3.4.7 indicators). Board tests must encode 3.2.9 sea connectivity and the 12.3 entry restrictions |
| 13 | **Hidden information leaks** | 45fc148: Witchcraft's intercept gate showed whether the card was still in the deck. 9f4a533: windows showed whom they waited for. Design doc §15: the journal named resources going to a hand | For each IE secret (§2 S-1 to S-9), a **scrub test** on the public game state and the journal. Windows and "waiting for" never reveal a hand. Also the GW turn-order secret (25.7) and the Modernization offers (12.13.1) |
| 14 | **Rulebook ambiguity resolved in code without a record** | c448f13, 4f4bbe1 ("four rulings"), 9bfeeba; IE `end_phase.py:11-17` (two rulings) and `alliances.py` (Italy ordering "a decision of ours") | A **rulings register** (section 3 of this file as its seed): each ambiguity has an ID, the owner's ruling, the date and the code that implements it. Tests cite the ruling ID |
| 15 | **No impulse model, so CP and the order were unenforceable**; added late and painfully | 7b403e0 (order enforced, a pass decided ahead), 231cc5a, 743e1d0, 29fc641: impulse plumbing added piecemeal after the actions | Build the **IE impulse and CP ledger first** (Phase 0 of the IE work): whose impulse it is (4.3), the card played and its CP (mandatory: event then CP), the CP spent per action (12.1), Chain (12.14), "once per impulse" counters (12.5, 12.6, 12.11), wartime budgets (14.3), GW budgets (26.2). Every later action spends from it. This is also what the moderator's clocks need |

### 4.1 Design safeguards in short (checklist for the IE design document)

1. **Card texts and the missing tables (Crisis, displays, flashpoint thresholds) into the repo first**, then a card-exceptions table per rule.
2. **A state machine** for Turn → Phase → Impulse, with nested War (7 steps) and GW (Outbreak + Planning, Maneuver and Winter × 6). Each pending prompt names who must answer.
3. **Shared validator** for the menu (`why_not`) and the action. Players never edit `ie_markers` directly once an action exists (keep the moderator's free edit).
4. **Relations, LoC and control as pure functions** with exhaustive tests. They are the base of movement, battles, blockade, influence, CP transfers and the Colonial War.
5. **Forced consequences never refused**; only choices are validated.
6. **Warn → enforce per rule**, a per-game switch, a moderator bypass, "answer for" and undo.
7. **A cleanup list per boundary**, one function, every path.
8. **An IE audit bot** (like `tests/tm_audit.py`): full synthetic games through the player API with invariants (no stuck prompt, every offered option accepted, no illegal action accepted, no leak). **Replay cases per phase**: extend `tests/replay_cases/ie_scripted_3turns.json` with a war, a naval battle, an Italy card, a crisis and a GW turn.
9. **The rulings register** (section 3) reviewed with the IE table before coding each phase.
10. **Rulebook examples as acceptance tests**: 8.7 (done), the Land Battle Example (done), the Naval Battle Example (done), the Amphibious Assault Example, the Trench Battle Example (Verdun), the 3.3.1 UK power-projection example (done), the 20.5 FR manpower example, the 23.3.3 Balkan example.

### 4.2 Suggested order of work (input to the design document's phases, from mechanical to interpretative)
1. Impulse order, CP ledger and passing (A-2 to A-7, C-1 to C-3). This also feeds the timers.
2. Peacetime CP actions that are pure checks: F-1 to F-5, E-1 to E-10, G-6, G-9, G-10, D-8 to D-11.
3. Relations, LoC and displacement (K-1 to K-3, D-14, D-15). These are needed by everything that follows.
4. Peacetime movement (D-1 to D-7) and pacification (F-6).
5. The wartime SoP as a state machine (H-1 to H-43), reusing the existing battles. Make naval battles start automatically (J-10).
6. End Phase gaps (M-3, M-4, M-5 excess, L-1 displacement), Italy and Poland (L-4 to L-9), stability automation (N-2 to N-4).
7. WTT, the Crisis Table and the GW (P, Q). These are the largest and depend on the missing tables.
8. VP and victory computation (O-3 to O-8).
