import { CastleAPI } from './castle-api.js?v=15';

// ── State ─────────────────────────────────────────────────────────────────────
let currentUser   = null;
let currentGameId = null;
let currentGame   = null;
let activeFaction = null;   // used when a user plays multiple factions
let isObserver    = false;  // true when viewing a game the user is not a player in
let _backScreen   = 'games'; // which list to go back to from game detail
