/* ============================================================
   Here I Stand – Main SPA controller
   ============================================================ */

// ---- Multi-game configuration ----
const GAME_CONFIG = {
  his: {
    name: "Here I Stand", shortName: "HIS", playerCount: 6,
    factions: ["ottoman", "hapsburg", "england", "france", "papacy", "protestant"],
    factionNames: {
      ottoman: "Ottomans", hapsburg: "Hapsburg", england: "England",
      france: "France", papacy: "Papacy", protestant: "Protestants",
    },
    factionColorKey: {
      ottoman: "ottoman", hapsburg: "hapsburg", england: "england",
      france: "france", papacy: "papacy", protestant: "protestant",
    },
    eloField: "elo_rating", playedField: "games_played", wonField: "games_won",
    maxTurn: 9,
    victoryTypes: ["standard", "military", "religious", "domination", "time_limit"],
  },
  vq: {
    name: "Virgin Queen", shortName: "VQ", playerCount: 6,
    factions: ["ottoman", "spain", "england", "france", "hre", "protestant"],
    factionNames: {
      ottoman: "Ottomans", spain: "Spain", england: "England",
      france: "France", hre: "HRE", protestant: "Protestants",
    },
    factionColorKey: {
      ottoman: "ottoman", spain: "spain", england: "england",
      france: "france", hre: "hre", protestant: "protestant-vq",
    },
    eloField: "elo_rating_vq", playedField: "games_played_vq", wonField: "games_won_vq",
    maxTurn: 7,
    victoryTypes: ["standard", "military", "religious", "domination", "time_limit", "catholic_rebellion"],
  },
  tm: {
    name: "Tanto Monta", shortName: "TM", playerCount: 4,
    factions: ["muslim", "portugal", "spain", "france"],
    factionNames: {
      muslim: "Muslims", portugal: "Portugal", spain: "Spain", france: "France",
    },
    factionColorKey: {
      muslim: "muslim", portugal: "portugal", spain: "spain", france: "france",
    },
    eloField: "elo_rating_tm", playedField: "games_played_tm", wonField: "games_won_tm",
    maxTurn: 7,
    victoryTypes: ["standard", "military", "domination", "time_limit"],
  },
};

// Legacy aliases for code that references FACTIONS / FACTION_NAMES directly
const FACTIONS = GAME_CONFIG.his.factions;
const FACTION_NAMES = GAME_CONFIG.his.factionNames;

const ALL_VICTORY_TYPES = {
  standard:           "🥇 Standard",
  military:           "⚔️ Military",
  religious:          "✝️ Religious",
  domination:         "👑 Domination",
  time_limit:         "⏳ Time Limit",
  catholic_rebellion: "🙏 Catholic Rebellion",
};
const VICTORY_LABEL = ALL_VICTORY_TYPES;

function victoryOptsForGame(gt) {
  const types = GAME_CONFIG[gt]?.victoryTypes || Object.keys(ALL_VICTORY_TYPES);
  return types.map(v => `<option value="${v}">${ALL_VICTORY_TYPES[v]}</option>`).join("");
}

function victoryFilterOptsForGame(gt, current) {
  const types = GAME_CONFIG[gt]?.victoryTypes || Object.keys(ALL_VICTORY_TYPES);
  return types.map(v =>
    `<option value="${v}" ${current === v ? "selected" : ""}>${ALL_VICTORY_TYPES[v]}</option>`
  ).join("");
}

function turnOptsForGame(gt) {
  const max = GAME_CONFIG[gt]?.maxTurn || 9;
  return Array.from({length: max}, (_, i) => i + 1)
    .map(t => `<option value="${t}">Turn ${t}</option>`).join("");
}

function ordinal(n) { return ["st","nd","rd","th","th","th"][n - 1] || "th"; }

const COUNTRIES = [
  ["AC","Ascension Island"],["AD","Andorra"],["AE","United Arab Emirates"],
  ["AF","Afghanistan"],["AG","Antigua and Barbuda"],["AI","Anguilla"],
  ["AL","Albania"],["AM","Armenia"],["AO","Angola"],["AQ","Antarctica"],
  ["AR","Argentina"],["AS","American Samoa"],["AT","Austria"],["AU","Australia"],
  ["AW","Aruba"],["AX","Åland Islands"],["AZ","Azerbaijan"],
  ["BA","Bosnia and Herzegovina"],["BB","Barbados"],["BD","Bangladesh"],
  ["BE","Belgium"],["BF","Burkina Faso"],["BG","Bulgaria"],["BH","Bahrain"],
  ["BI","Burundi"],["BJ","Benin"],["BM","Bermuda"],["BN","Brunei"],
  ["BO","Bolivia"],["BR","Brazil"],["BS","Bahamas"],["BT","Bhutan"],
  ["BW","Botswana"],["BY","Belarus"],["BZ","Belize"],["BZH","Brittany"],
  ["CA","Canada"],["CAT","Catalonia"],["CC","Cocos Islands"],
  ["CD","Democratic Republic of Congo"],["CF","Central Africa"],["CG","Congo"],
  ["CH","Switzerland"],["CI","Ivory Coast"],["CK","Cook Islands"],["CL","Chile"],
  ["CM","Cameroon"],["CN","People's Republic of China"],["CO","Colombia"],
  ["CR","Costa Rica"],["CU","Cuba"],["CV","Cape Verde"],["CW","Curaçao"],
  ["CX","Christmas Islands"],["CY","Cyprus"],["CYMRU","Wales"],
  ["CZ","Czech Republic"],["DE","Germany"],["DJ","Djibouti"],["DK","Denmark"],
  ["DM","Dominica"],["DO","Dominican Republic"],["DZ","Algeria"],
  ["EC","Ecuador"],["EE","Estonia"],["EG","Egypt"],["ER","Eritrea"],
  ["ES","Spain"],["ET","Ethiopia"],["EUS","Basque Country"],
  ["FI","Finland"],["FJ","Fiji"],["FK","Falkland Islands"],["FM","Micronesia"],
  ["FO","Faroe Islands"],["FR","France"],["FRL","Friesland"],
  ["GA","Gabon"],["GAL","Galicia"],["GD","Grenada"],["GE","Georgia"],
  ["GF","French Guiana"],["GG","Guernsey"],["GH","Ghana"],["GI","Gibraltar"],
  ["GL","Greenland"],["GM","Gambia"],["GN","Guinea"],["GP","Guadeloupe"],
  ["GQ","Equatorial Guinea"],["GR","Greece"],
  ["GS","South Georgia and South Sandwich Islands"],
  ["GT","Guatemala"],["GU","Guam"],["GW","Guinea-Bissau"],["GY","Guyana"],
  ["HK","Hong Kong"],["HM","Heard Island and McDonald Islands"],
  ["HN","Honduras"],["HR","Croatia"],["HT","Haiti"],["HU","Hungary"],
  ["ID","Indonesia"],["IE","Ireland"],["IL","Israel"],["IM","Isle of Man"],
  ["IN","India"],["IO","British Indian Ocean Territory"],["IQ","Iraq"],
  ["IR","Iran"],["IS","Iceland"],["IT","Italy"],
  ["JE","Jersey"],["JM","Jamaica"],["JO","Jordan"],["JP","Japan"],
  ["KE","Kenya"],["KG","Kyrgyzstan"],["KH","Cambodia"],["KI","Kiribati"],
  ["KM","Comoros"],["KN","Saint Kitts and Nevis"],["KP","North Korea"],
  ["KR","South Korea"],["KRD","Kurdistan"],["KW","Kuwait"],
  ["KY","Cayman Islands"],["KZ","Kazakhstan"],
  ["LA","Laos"],["LB","Lebanon"],["LC","Saint Lucia"],["LI","Liechtenstein"],
  ["LK","Sri Lanka"],["LR","Liberia"],["LS","Lesotho"],["LT","Lithuania"],
  ["LU","Luxembourg"],["LV","Latvia"],["LY","Libya"],
  ["MA","Morocco"],["MC","Monaco"],["MD","Moldova"],["ME","Montenegro"],
  ["MG","Madagascar"],["MH","Marshall Islands"],["MK","North Macedonia"],
  ["ML","Mali"],["MM","Myanmar"],["MN","Mongolia"],["MO","Macau"],
  ["MP","Northern Mariana Islands"],["MQ","Martinique"],["MR","Mauritania"],
  ["MS","Montserrat"],["MT","Malta"],["MU","Mauritius"],["MV","Maldives"],
  ["MW","Malawi"],["MX","Mexico"],["MY","Malaysia"],["MZ","Mozambique"],
  ["NA","Namibia"],["NC","New Caledonia"],["NE","Niger"],["NF","Norfolk Island"],
  ["NG","Nigeria"],["NI","Nicaragua"],["NL","Netherlands"],["NO","Norway"],
  ["NP","Nepal"],["NR","Nauru"],["NU","Niue"],["NZ","New Zealand"],
  ["OM","Oman"],
  ["PA","Panama"],["PE","Peru"],["PF","French Polynesia"],
  ["PG","Papua New Guinea"],["PH","Philippines"],["PK","Pakistan"],
  ["PL","Poland"],["PM","Saint Pierre and Miquelon"],["PN","Pitcairn Islands"],
  ["PR","Puerto Rico"],["PS","Palestine"],["PT","Portugal"],["PW","Palau"],
  ["PY","Paraguay"],["QA","Qatar"],["QUEBEC","Quebec"],
  ["RE","Reunion"],["RO","Romania"],["RS","Serbia"],["RU","Russia"],["RW","Rwanda"],
  ["SA","Saudi Arabia"],["SB","Solomon Islands"],["SC","Seychelles"],
  ["SCOT","Scotland"],["SD","Sudan"],["SE","Sweden"],["SG","Singapore"],
  ["SH","Saint Helena"],["SI","Slovenia"],["SK","Slovakia"],
  ["SL","Sierra Leone"],["SM","San Marino"],["SN","Senegal"],["SO","Somalia"],
  ["SR","Suriname"],["SS","South Sudan"],["ST","Sao Tome and Principe"],
  ["SV","El Salvador"],["SX","Sint Maarten"],["SY","Syria"],["SZ","Eswatini"],
  ["TC","Turks and Caicos Islands"],["TD","Chad"],
  ["TF","French Southern and Antarctic Lands"],["TG","Togo"],["TH","Thailand"],
  ["TJ","Tajikistan"],["TK","Tokelau"],["TL","East Timor"],
  ["TM","Turkmenistan"],["TN","Tunisia"],["TO","Tonga"],["TR","Turkey"],
  ["TT","Trinidad and Tobago"],["TV","Tuvalu"],["TW","Taiwan"],["TZ","Tanzania"],
  ["UA","Ukraine"],["UG","Uganda"],["UK","United Kingdom"],
  ["US","United States of America"],["UY","Uruguay"],["UZ","Uzbekistan"],
  ["VA","Vatican City"],["VC","Saint Vincent and the Grenadines"],
  ["VE","Venezuela"],["VG","British Virgin Island"],["VI","US Virgin Island"],
  ["VN","Vietnam"],["VU","Vanuatu"],
  ["WF","Wallis and Futuna"],["WS","Samoa"],
  ["YE","Yemen"],["YT","Mayotte"],
  ["ZA","South Africa"],["ZM","Zambia"],["ZW","Zimbabwe"],
];

// Country dial codes (ITU-T E.164), keyed by country code in COUNTRIES.
// Non-sovereign regions map to their parent country's code.
const DIAL_CODES = {
  AC:"247",  AD:"376",  AE:"971",  AF:"93",   AG:"1",    AI:"1",    AL:"355",  AM:"374",
  AO:"244",  AQ:"672",  AR:"54",   AS:"1",    AT:"43",   AU:"61",   AW:"297",  AX:"358",
  AZ:"994",  BA:"387",  BB:"1",    BD:"880",  BE:"32",   BF:"226",  BG:"359",  BH:"973",
  BI:"257",  BJ:"229",  BM:"1",    BN:"673",  BO:"591",  BR:"55",   BS:"1",    BT:"975",
  BW:"267",  BY:"375",  BZ:"501",  BZH:"33",  CA:"1",    CAT:"34",  CC:"61",   CD:"243",
  CF:"236",  CG:"242",  CH:"41",   CI:"225",  CK:"682",  CL:"56",   CM:"237",  CN:"86",
  CO:"57",   CR:"506",  CU:"53",   CV:"238",  CW:"599",  CX:"61",   CY:"357",  CYMRU:"44",
  CZ:"420",  DE:"49",   DJ:"253",  DK:"45",   DM:"1",    DO:"1",    DZ:"213",  EC:"593",
  EE:"372",  EG:"20",   ER:"291",  ES:"34",   ET:"251",  EUS:"34",  FI:"358",  FJ:"679",
  FK:"500",  FM:"691",  FO:"298",  FR:"33",   FRL:"31",  GA:"241",  GAL:"34",  GD:"1",
  GE:"995",  GF:"594",  GG:"44",   GH:"233",  GI:"350",  GL:"299",  GM:"220",  GN:"224",
  GP:"590",  GQ:"240",  GR:"30",   GS:"500",  GT:"502",  GU:"1",    GW:"245",  GY:"592",
  HK:"852",  HM:"672",  HN:"504",  HR:"385",  HT:"509",  HU:"36",   ID:"62",   IE:"353",
  IL:"972",  IM:"44",   IN:"91",   IO:"246",  IQ:"964",  IR:"98",   IS:"354",  IT:"39",
  JE:"44",   JM:"1",    JO:"962",  JP:"81",   KE:"254",  KG:"996",  KH:"855",  KI:"686",
  KM:"269",  KN:"1",    KP:"850",  KR:"82",   KRD:"964", KW:"965",  KY:"1",    KZ:"7",
  LA:"856",  LB:"961",  LC:"1",    LI:"423",  LK:"94",   LR:"231",  LS:"266",  LT:"370",
  LU:"352",  LV:"371",  LY:"218",  MA:"212",  MC:"377",  MD:"373",  ME:"382",  MG:"261",
  MH:"692",  MK:"389",  ML:"223",  MM:"95",   MN:"976",  MO:"853",  MP:"1",    MQ:"596",
  MR:"222",  MS:"1",    MT:"356",  MU:"230",  MV:"960",  MW:"265",  MX:"52",   MY:"60",
  MZ:"258",  NA:"264",  NC:"687",  NE:"227",  NF:"672",  NG:"234",  NI:"505",  NL:"31",
  NO:"47",   NP:"977",  NR:"674",  NU:"683",  NZ:"64",   OM:"968",  PA:"507",  PE:"51",
  PF:"689",  PG:"675",  PH:"63",   PK:"92",   PL:"48",   PM:"508",  PN:"64",   PR:"1",
  PS:"970",  PT:"351",  PW:"680",  PY:"595",  QA:"974",  QUEBEC:"1",RE:"262",  RO:"40",
  RS:"381",  RU:"7",    RW:"250",  SA:"966",  SB:"677",  SC:"248",  SCOT:"44", SD:"249",
  SE:"46",   SG:"65",   SH:"290",  SI:"386",  SK:"421",  SL:"232",  SM:"378",  SN:"221",
  SO:"252",  SR:"597",  SS:"211",  ST:"239",  SV:"503",  SX:"1",    SY:"963",  SZ:"268",
  TC:"1",    TD:"235",  TF:"262",  TG:"228",  TH:"66",   TJ:"992",  TK:"690",  TL:"670",
  TM:"993",  TN:"216",  TO:"676",  TR:"90",   TT:"1",    TV:"688",  TW:"886",  TZ:"255",
  UA:"380",  UG:"256",  UK:"44",   US:"1",    UY:"598",  UZ:"998",  VA:"379",  VC:"1",
  VE:"58",   VG:"1",    VI:"1",    VN:"84",   VU:"678",  WF:"681",  WS:"685",  YE:"967",
  YT:"262",  ZA:"27",   ZM:"260",  ZW:"263",
};

// ---- Name auto-capitalisation ----
// Applies title-case only when the entire name is ALL-CAPS or all-lowercase.
// Mixed case (e.g. "Javier del Pino") is left untouched.
function _nameAutoCase(str) {
  if (!str) return str;
  const letters = str.replace(/[^A-Za-zÀ-ÿ]/g, "");
  if (!letters) return str;
  if (letters !== letters.toUpperCase() && letters !== letters.toLowerCase()) return str;
  // Title-case each word segment (split on spaces, hyphens, apostrophes)
  return str.split(/([\s\-']+)/).map(seg =>
    /^[\s\-']+$/.test(seg) ? seg : seg.charAt(0).toUpperCase() + seg.slice(1).toLowerCase()
  ).join("");
}

// ---- Phone helpers ----
// Build sorted <option> list for the phone prefix dropdown.
// Deduplicated by dial code, sorted numerically, shows only "+XX".
// The option value IS the dial code (e.g. "34", "1"), so no lookup needed later.
function _phonePrefixOptions(selectedDialCode) {
  const seen = new Set();
  Object.values(DIAL_CODES).forEach(d => seen.add(d));
  // Lexicographic sort so +1, +20, +211, +27, ..., +7 are grouped naturally
  const sorted = [...seen].sort();
  const opts = sorted.map(d =>
    `<option value="${escHtml(d)}"${selectedDialCode === d ? " selected" : ""}>+${escHtml(d)}</option>`
  ).join("");
  return opts;
}

// Format local phone digits into WhatsApp-style grouping.
function _formatLocalPhoneDigits(prefix, digits) {
  if (!digits) return "";
  if (prefix === "1") {
    // Strip accidental leading country code (11 digits starting with 1)
    let d = (digits.length === 11 && digits[0] === "1") ? digits.slice(1) : digits;
    d = d.slice(0, 10);
    // Progressive NANP: (NXX) NXX-XXXX — always add parens/hyphen wherever we are
    if (d.length <= 3) return `(${d}`;
    if (d.length <= 6) return `(${d.slice(0, 3)}) ${d.slice(3)}`;
    return `(${d.slice(0, 3)}) ${d.slice(3, 6)}-${d.slice(6)}`;
  }
  // Generic: groups of 3, merging a trailing 1-2 into the last group
  const groups = [];
  let i = 0;
  while (i < digits.length) {
    const rem = digits.length - i;
    if (groups.length > 0 && rem <= 4) { groups.push(digits.slice(i)); break; }
    groups.push(digits.slice(i, i + 3));
    i += 3;
  }
  return groups.join(" ");
}

// ---- App state ----
let currentUser = null;
let allUsers = [];
let allTournaments = [];
let fullRanking = [];
let pendingKarmaForms = [];
let karmaVotes = {};
let currentKarmaGameId = null;
let _navPollInterval = null;
let allGames = [];
let communityPlayers = [];
let _lobbyUsers = [];
let _lobbyUsersByName = {};
let _lobbyCreateInvites = [];  // [{id, name}]
let gamesStatusFilter = "completed";
let gamesFactionFilter = "";
let currentTournamentFilter = null; // {id, name} or null
let gamesVictoryFilter = "";
let gamesTurnFilter = "";
let gamesSortOrder = "newest";
let gamesPlayerFilter = [];   // array of {id, name}
let gamesSkilledFilter = false;       // only show "skilled tables"
let gamesSkilledMinRating = 5000;     // min CURRENT rating every player must exceed
const _ratingsByGame = {};            // { his: {userId: currentRating}, vq:{...}, tm:{...} }
let gamesPage = 1;
const GAMES_PAGE_SIZE = 20;
let currentGame = "his";   // active game type: his | vq | tm
let newGameType = "his";   // game type selector in the "new game" form

// Pages that require login
const PROTECTED_PAGES = ["page-dashboard", "page-new-game", "page-admin", "page-log", "page-lobby", "page-profile", "page-registrations", "page-birthdays", "page-map", "page-admin-tools"];

// ---- Utility ----
function el(id) { return document.getElementById(id); }

function showAlert(containerId, msg, type = "error") {
  const c = el(containerId);
  if (!c) return;
  c.innerHTML = `<div class="alert alert-${type}">${escHtml(msg)}</div>`;
}
function clearAlert(id) { const c = el(id); if (c) c.innerHTML = ""; }

function escHtml(str) {
  return String(str ?? "")
    .replace(/&/g,"&amp;").replace(/</g,"&lt;").replace(/>/g,"&gt;").replace(/"/g,"&quot;");
}

// Map non-standard or aliased codes to flag-icons library codes (null = use direct URL or nothing)
// Maps non-standard codes to flag-icons CSS classes (verified working in flag-icons 7.x)
const FLAG_ICON_MAP = {
  UK:     'gb',
  CYMRU:  'gb-wls',   // Wales
  SCOT:   'gb-sct',   // Scotland
  EUS:    'es-pv',    // Basque Country
  CAT:    'es-ct',    // Catalonia
  GAL:    'es-ga',    // Galicia
};

// Direct image URLs for flags absent from flag-icons or needing a specific variant
const FLAG_DIRECT_URL = {
  KRD:    'https://commons.wikimedia.org/w/index.php?title=Special:Redirect/file/Flag_of_Kurdistan.svg&width=64',
  FRL:    'https://commons.wikimedia.org/w/index.php?title=Special:Redirect/file/Flag_of_Friesland.svg&width=64',
  QUEBEC: 'https://commons.wikimedia.org/w/index.php?title=Special:Redirect/file/Flag_of_Quebec.svg&width=64',
  BZH:    'https://commons.wikimedia.org/w/index.php?title=Special:Redirect/file/Gwenn_ha_du.svg&width=64',
  AC:     'https://commons.wikimedia.org/w/index.php?title=Special:Redirect/file/Flag_of_Ascension_Island.svg&width=64',
  PM:     'https://commons.wikimedia.org/w/index.php?title=Special:Redirect/file/Flag_of_Saint-Pierre_and_Miquelon.svg&width=64',
};

function flagImg(code) {
  if (!code) return '';
  const u = code.toUpperCase();

  // Direct image fallback (e.g. Kurdistan)
  if (FLAG_DIRECT_URL[u]) {
    return `<img class="flag-img-direct" src="${FLAG_DIRECT_URL[u]}" alt="${escHtml(u)}" loading="lazy" onerror="this.style.display='none'">`;
  }

  // flag-icons CSS library
  const mapped = FLAG_ICON_MAP[u];
  const cls = mapped !== undefined ? mapped : (code.length === 2 ? code.toLowerCase() : null);
  if (!cls) return '';
  return `<span class="fi fi-${cls} flag-img" title="${escHtml(u)}"></span>`;
}

// Larger flag for the ranking table
function flagLgImg(code) {
  if (!code) return `<span class="flag-lg-placeholder"></span>`;
  const u = code.toUpperCase();
  if (FLAG_DIRECT_URL[u]) {
    return `<img class="flag-img-direct flag-lg" src="${FLAG_DIRECT_URL[u]}" alt="${escHtml(u)}" loading="lazy" onerror="this.style.display='none'">`;
  }
  const mapped = FLAG_ICON_MAP[u];
  const cls = mapped !== undefined ? mapped : (code.length === 2 ? code.toLowerCase() : null);
  if (!cls) return `<span class="flag-lg-placeholder"></span>`;
  return `<span class="fi fi-${cls} flag-lg" title="${escHtml(u)}"></span>`;
}

function countryName(code) {
  if (!code) return "";
  const c = COUNTRIES.find(([k]) => k === code.toUpperCase());
  return c ? c[1] : code;
}

function factionBadge(faction, gameType) {
  // Resolve config: try provided gameType, then search all configs for fallback
  const cfg = GAME_CONFIG[gameType];
  const name = cfg?.factionNames[faction]
    || Object.values(GAME_CONFIG).find(c => c.factionNames[faction])?.factionNames[faction]
    || faction;
  const colorKey = cfg?.factionColorKey[faction] || faction;
  return `<span class="faction-${colorKey}"><span class="faction-dot dot-${colorKey}"></span>${escHtml(name)}</span>`;
}

function roleBadge(role) {
  if (role === "admin")     return `<span class="badge badge-admin">Admin</span>`;
  if (role === "moderator") return `<span class="badge badge-mod">Mod</span>`;
  return `<span class="badge badge-player">Player</span>`;
}

function statusBadge(status) {
  const map = {
    in_progress: ["badge-in-progress","In progress"],
    completed:   ["badge-completed","Completed"],
    pending:     ["badge-in-progress","Pending"],
    cancelled:   ["badge-completed","Cancelled"],
    upcoming:    ["badge-player","Upcoming"],
  };
  const [cls, label] = map[status] || ["badge-completed", status];
  return `<span class="badge ${cls}">${label}</span>`;
}

function eloChange(before, after) {
  if (before == null || after == null) return "";
  const delta = Math.round(after - before);
  const cls = delta >= 0 ? "up" : "down";
  return `<span class="elo-delta ${cls}">${delta >= 0 ? "+" : ""}${delta}</span>`;
}

function karmaDisplay(score) {
  if (score == null) return `<span style="color:var(--text-muted)">—</span>`;
  const s = Math.round(score) + "%";
  if (score <= 50) return `<span class="karma-score karma-red">${s}</span>`;
  if (score <= 80) return `<span class="karma-score karma-yellow">${s}</span>`;
  return `<span class="karma-score">${s}</span>`;
}

function formatDate(isoString) {
  if (!isoString) return "—";
  // Only assume UTC when the ISO string carries NO timezone info at all.
  // Strings emitted by our own backend now include an offset like "+00:00",
  // and appending "Z" on top of that would break Date parsing.
  const hasTz = /[Zz]|[+-]\d\d:?\d\d$/.test(isoString);
  const d = new Date(hasTz ? isoString : isoString + "Z");
  const months = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
  const now = new Date();
  const day = d.getDate();
  const month = months[d.getMonth()];
  const year = d.getFullYear();
  return year !== now.getFullYear()
    ? `${month} ${day}, ${year}`
    : `${month} ${day}`;
}

// ---- Game type tab bar ----
function gameTabs(onClickFn) {
  return Object.entries(GAME_CONFIG).map(([key, cfg]) =>
    `<button class="game-tab${currentGame === key ? " active" : ""}" onclick="${onClickFn}('${key}')">${cfg.shortName}</button>`
  ).join("");
}

function setCurrentGame(game) {
  currentGame = game;
  gamesFactionFilter = "";   // reset faction filter when switching game
  // Reload the currently-active page
  const activePage = document.querySelector(".page.active");
  if (activePage?.id === "page-ranking")  loadRanking();
  if (activePage?.id === "page-games")    loadGames();
  if (activePage?.id === "page-lobby")    loadLobby();
  if (activePage && GAME_AWARE_PAGES.includes(activePage.id))
    _syncUrl(location.pathname + _gameQuery(activePage.id), { replace: true });
}

function avatarInitials(user) {
  return ((user.first_name?.[0] || "") + (user.last_name?.[0] || "")).toUpperCase() || "?";
}

function countrySelectOptions(selected) {
  const sorted = [...COUNTRIES].sort((a, b) => a[1].localeCompare(b[1]));
  const opts = sorted.map(([code, name]) =>
    `<option value="${code}"${selected === code ? " selected" : ""}>${escHtml(name)}</option>`
  ).join("");
  return `<option value="">— Country —</option>${opts}`;
}

// ---- Nav ----
function updateNav() {
  const loggedIn = !!currentUser;
  const isAdmin = currentUser?.role === "admin";
  const isPrivileged = isAdmin || currentUser?.role === "moderator";
  el("nav-signin").style.display      = loggedIn ? "none" : "";
  el("nav-user-menu").style.display   = loggedIn ? "" : "none";
  el("nav-admin-dropdown").style.display = isAdmin ? "" : "none";
  // Administrators reach the log, the requests and the birthdays from the
  // admin area's own bar; moderators keep the log and the birthdays here.
  el("nav-log-dropdown").style.display   = isPrivileged && !isAdmin ? "" : "none";
  const navReg = el("nav-registrations-dropdown");
  if (navReg) navReg.style.display = "none";
  const navBd = el("nav-birthdays-dropdown");
  if (navBd) navBd.style.display = isPrivileged && !isAdmin ? "" : "none";
  if (!loggedIn) {
    const ki = el("nav-karma-indicator");  if (ki) ki.style.display = "none";
    const ii = el("nav-invite-indicator"); if (ii) ii.style.display = "none";
    const ni = el("nav-notif-indicator");  if (ni) ni.style.display = "none";
    const pt = el("nav-push-toggle");      if (pt) pt.style.display = "none";
  }
  if (el("games-new-btn"))   el("games-new-btn").style.display   = isPrivileged ? "" : "none";
  if (el("games-lobby-btn")) el("games-lobby-btn").style.display = loggedIn ? "" : "none";
  if (loggedIn) {
    el("nav-username").textContent = currentUser.display_name || currentUser.email;
    const av = el("nav-user-avatar");
    if (av) av.textContent = avatarInitials(currentUser);
    refreshPushUI();
  }
}

function toggleUserMenu() {
  const dd = el("nav-user-dropdown");
  dd.classList.toggle("open");
}

document.addEventListener("click", e => {
  const menu = el("nav-user-menu");
  if (menu && !menu.contains(e.target)) {
    el("nav-user-dropdown")?.classList.remove("open");
  }
});

// ---- Routing ----
// Every page has its own address, so any screen can be bookmarked, shared or
// opened in a new tab. Pages map to paths here; detail views (a game, a player,
// a tournament, an achievement) are full pages with an id in the path.
const PAGE_PATHS = {
  "page-home":          "/",
  "page-ranking":       "/ranking",
  "page-games":         "/games",
  "page-new-game":      "/games/new",
  "page-lobby":         "/lobby",
  "page-tournaments":   "/tournaments",
  "page-stats":         "/stats",
  "page-map":           "/map",
  "page-achievements":  "/achievements",
  "page-help":          "/help",
  "page-info":          "/links",
  "page-dashboard":     "/me",
  "page-profile":       "/profile",
  "page-register":      "/join",
  "page-admin":         "/admin",
  "page-admin-tools":   "/admin/tools",
  "page-log":           "/log",
  "page-registrations": "/registrations",
  "page-birthdays":     "/birthdays",
};

const PAGE_TITLES = {
  "page-home":          "",
  "page-ranking":       "Ranking",
  "page-games":         "Games",
  "page-new-game":      "Register new game",
  "page-lobby":         "Find a game",
  "page-tournaments":   "Tournaments",
  "page-stats":         "Statistics",
  "page-map":           "Players map",
  "page-achievements":  "Achievements",
  "page-help":          "Help & game guide",
  "page-info":          "Links",
  "page-dashboard":     "My stats",
  "page-profile":       "My profile",
  "page-register":      "Join the federation",
  "page-admin":         "Admin dashboard",
  "page-admin-tools":   "Maintenance",
  "page-log":           "Activity log",
  "page-registrations": "Registration requests",
  "page-birthdays":     "Birthdays",
  "page-game":          "Game",
  "page-player":        "Player",
  "page-tournament":    "Tournament",
  "page-achievement":   "Achievement",
};

// Detail pages light up their parent section in the nav.
const PAGE_NAV_PARENT = {
  "page-game":        "page-games",
  "page-new-game":    "page-games",
  "page-lobby":       "page-games",
  "page-player":      "page-ranking",
  "page-tournament":  "page-tournaments",
  "page-achievement": "page-achievements",
};

// Pages whose content follows the HIS / VQ / TM selector carry it in ?game=
const GAME_AWARE_PAGES = ["page-ranking", "page-games", "page-lobby", "page-player"];

const SITE_TITLE = "Here I Stand Series – Community Hub | IHISF";

// How many in-app entries sit behind the current one (survives a reload).
let _routeDepth = history.state?.his ? (history.state.depth || 0) : 0;
let _pendingRoute = null;     // protected path requested while signed out
let _hasRouted = false;       // false until the first page has been shown

function setPageTitle(label) {
  document.title = label ? `${label} · IHISF` : SITE_TITLE;
}

function _isPageActive(pageId) {
  return !!el(pageId)?.classList.contains("active");
}

function _gameQuery(pageId) {
  return GAME_AWARE_PAGES.includes(pageId) && currentGame !== "his" ? `?game=${currentGame}` : "";
}

// Point the address bar at `path`. Same address → nothing (re-renders such as
// switching a tab inside a page don't pile up history entries).
function _syncUrl(path, { replace = false } = {}) {
  // A password-reset link keeps its token in the address until it is used.
  if (replace && new URLSearchParams(location.search).has("reset_token")) return false;
  const current = location.pathname + location.search + location.hash;
  if (current === path) return false;
  if (replace) {
    history.replaceState({ his: true, depth: _routeDepth }, "", path);
  } else {
    _routeDepth += 1;
    history.pushState({ his: true, depth: _routeDepth }, "", path);
  }
  return true;
}

function showPage(pageId) {
  document.querySelectorAll(".page").forEach(p => p.classList.remove("active"));
  const page = el(pageId);
  if (page) page.classList.add("active");
  const navId = PAGE_NAV_PARENT[pageId] || pageId;
  document.querySelectorAll(".nav-links a[data-page]").forEach(a =>
    a.classList.toggle("active-link", a.dataset.page === navId)
  );
  document.body.dataset.page = pageId;
  _hasRouted = true;
}

// Show a detail page (game / player / tournament / achievement) at its own URL.
function _showDetailPage(pageId, path, opts = {}) {
  el("nav-links")?.classList.remove("open");
  const wasActive = _isPageActive(pageId);
  showPage(pageId);
  const moved = opts.fromPop ? false : _syncUrl(path, opts);
  if (moved || !wasActive) window.scrollTo(0, 0);
  setPageTitle(PAGE_TITLES[pageId]);
}

// "Back" on a detail page: step back through history when we came from inside
// the site, otherwise (a shared link opened cold) go to the parent section.
function goBack(fallbackPageId) {
  if (_routeDepth > 0) history.back();
  else navigate(fallbackPageId || "page-home");
}

// Route the current address to a page. Used on boot and on back / forward.
function routeFromLocation({ initial = false, fromPop = false } = {}) {
  const path = location.pathname.replace(/\/+$/, "") || "/";
  const params = new URLSearchParams(location.search);
  const game = params.get("game");
  if (game && GAME_CONFIG[game]) currentGame = game;
  else if (GAME_AWARE_PAGES.some(p => PAGE_PATHS[p] === path) || path.startsWith("/players/")) currentGame = "his";
  const opts = { fromPop, replace: initial };

  let m;
  if ((m = path.match(/^\/games\/(\d+)$/)))        return showGameDetail(+m[1], opts);
  if ((m = path.match(/^\/players\/(\d+)$/)))      return showPlayerProfile(+m[1], opts);
  if ((m = path.match(/^\/tournaments\/(\d+)$/)))  return viewTournamentDetail(+m[1], opts);
  if ((m = path.match(/^\/achievements\/(\d+)$/))) return showAchievementDetail(+m[1], opts);
  if (path === "/help" || (m = path.match(/^\/help\/(learn|glossary)$/))) {
    // A shared help link may carry a deep anchor (#g-…, #learn-…).
    const anchor = location.hash.slice(1);
    const mode = m ? m[1] : (_helpResolveAnchorMode(anchor) || "chooser");
    _helpGame = "his";
    _helpMode = { his: mode, vq: "chooser", tm: "chooser" };
    if (anchor) _helpPendingScroll = anchor;
    const helpPath = (mode === "chooser" ? "/help" : `/help/${mode}`) + location.hash;
    return navigate("page-help", { ...opts, keepHelp: true, path: helpPath });
  }
  if (path === "/login") {
    navigate(currentUser ? "page-dashboard" : "page-home", { replace: true });
    if (!currentUser) openLoginModal();
    return;
  }
  if (path === "/") {
    // Signed-in members land on their own stats, as before.
    return navigate(initial && currentUser ? "page-dashboard" : "page-home", { ...opts, replace: initial || opts.replace });
  }
  if (path === "/register") return navigate("page-register", { ...opts, replace: true });
  // The log keeps its filters in the address (/log?kind=game&actor=12).
  if (path === "/log") return navigate("page-log", { ...opts, path: "/log" + location.search });
  const pageId = Object.keys(PAGE_PATHS).find(k => PAGE_PATHS[k] === path);
  if (pageId) return navigate(pageId, opts);
  return navigate("page-home", { replace: true });
}

window.addEventListener("popstate", e => {
  _routeDepth = e.state?.depth || 0;
  // Overlays belong to the page they were opened on.
  document.querySelectorAll(".modal-overlay").forEach(o => {
    if (o.id !== "login-modal-overlay") o.style.display = "none";
  });
  routeFromLocation({ fromPop: true });
});

// Internal links (<a href="/ranking" data-nav>) route without a reload but
// stay real links: middle-click, "open in new tab" and "copy link" all work.
document.addEventListener("click", e => {
  const a = e.target.closest("a");
  if (!a) return;
  const href = a.getAttribute("href");
  if (href === "#") { e.preventDefault(); return; }   // JS-only actions
  if (!a.hasAttribute("data-nav")) return;
  if (e.defaultPrevented || e.button !== 0 || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  e.preventDefault();
  const url = new URL(a.href, location.origin);
  const target = Object.keys(PAGE_PATHS).find(k => PAGE_PATHS[k] === url.pathname);
  if (target && PROTECTED_PAGES.includes(target) && !currentUser) {
    navigate(target);   // asks them to sign in, then takes them there
    return;
  }
  if (url.pathname + url.search !== location.pathname + location.search) {
    _routeDepth += 1;
    history.pushState({ his: true, depth: _routeDepth }, "", url.pathname + url.search);
  }
  el("nav-links")?.classList.remove("open");
  routeFromLocation({ fromPop: true });
});

if ("scrollRestoration" in history) history.scrollRestoration = "manual";

function toggleMobileNav() {
  const open = el("nav-links").classList.toggle("open");
  el("nav-hamburger")?.setAttribute("aria-expanded", open ? "true" : "false");
}

// ---- Extra global state ----
let _statsGame    = "his";
let _statsSkilled = false;     // restrict stats to "skilled tables"
let _statsMinRating = 5000;    // min CURRENT rating every player must exceed
let _helpGame     = "his";
let _helpMode     = { his: "chooser", vq: "chooser", tm: "chooser" };
let _citiesCache  = null;
let _statsCharts  = {};

function navigate(pageId, opts = {}) {
  // Close mobile nav on navigation
  el("nav-links")?.classList.remove("open");
  el("nav-hamburger")?.setAttribute("aria-expanded", "false");
  if (PROTECTED_PAGES.includes(pageId) && !currentUser) {
    // Remember where they were going; signing in takes them there.
    _pendingRoute = opts.path || PAGE_PATHS[pageId];
    if (!_hasRouted) navigate("page-home", { replace: true });   // a cold members-only link
    openLoginModal();
    return;
  }
  const wasActive = _isPageActive(pageId);
  showPage(pageId);
  const path = opts.path || ((PAGE_PATHS[pageId] || "/") + _gameQuery(pageId));
  const moved = opts.fromPop ? false : _syncUrl(path, opts);
  if (moved || !wasActive || opts.fromPop) window.scrollTo(0, 0);
  setPageTitle(PAGE_TITLES[pageId]);
  if (pageId === "page-home")        loadHome();
  if (pageId === "page-dashboard")   loadDashboard();
  if (pageId === "page-ranking")     loadRanking();
  if (pageId === "page-games")       loadGames();
  if (pageId === "page-new-game")    loadNewGame();
  if (pageId === "page-tournaments") loadTournaments();
  if (pageId === "page-stats")       loadStats();
  if (pageId === "page-map")         loadPlayersMap();
  if (pageId === "page-achievements") loadAchievements();
  if (pageId === "page-help") {
    // Each entry to Help resets to the chooser — no anchoring to last view —
    // unless the address itself names a section (/help/learn, /help/glossary).
    if (!opts.keepHelp) {
      _helpGame = "his";
      _helpMode = { his: "chooser", vq: "chooser", tm: "chooser" };
    }
    loadHelp();
  }
  if (pageId === "page-admin")         loadAdmin();
  if (pageId === "page-admin-tools")   loadAdminTools();
  _renderAdminBar(pageId);
  if (pageId === "page-log")           loadLog();
  if (pageId === "page-lobby")         loadLobby();
  if (pageId === "page-profile")       loadProfile();
  if (pageId === "page-register")      loadRegisterPage();
  if (pageId === "page-birthdays")     loadBirthdays();
  if (pageId === "page-registrations") {
    loadRegistrations();
    // Mark all pending registration notifications as read
    API.notifications.readAll().then(() => {
      const ni = el("nav-notif-indicator");
      if (ni) ni.style.display = "none";
    }).catch(() => {});
  }
}

// ---- Auth views (inside the login modal) ----
function showAuthView(view) {
  el("auth-login").style.display  = view === "login"  ? "" : "none";
  el("auth-forgot").style.display = view === "forgot" ? "" : "none";
  el("auth-reset").style.display  = view === "reset"  ? "" : "none";
}

// ---- Login modal ----
function openLoginModal() {
  showAuthView("login");
  el("login-modal-overlay").style.display = "flex";
}

function closeLoginModal() {
  el("login-modal-overlay").style.display = "none";
  // Dismissed a sign-in that a members-only address asked for: the address
  // should match the page actually on screen again.
  if (_pendingRoute && !currentUser && location.pathname === _pendingRoute.split("?")[0]) {
    history.replaceState({ his: true, depth: _routeDepth }, "", "/");
  }
  _pendingRoute = null;
}

// ---- Boot ----
async function checkAuth() {
  // Handle password reset link
  const params = new URLSearchParams(window.location.search);
  const resetToken = params.get("reset_token");
  if (resetToken) {
    el("reset-form").dataset.token = resetToken;
    showAuthView("reset");
    el("login-modal-overlay").style.display = "flex";
  }

  // Try to restore session
  const token = getToken();
  if (token) {
    try {
      currentUser = await API.auth.me();
    } catch {
      clearToken();
      currentUser = null;
    }
  }

  updateNav();
  if (currentUser) {
    if (window.HISTheme) HISTheme.sync(currentUser.theme_pref);
    refreshNavIndicators();
    _startNavPoll();
    if (!currentUser.city) _autoFillCityFromIP();   // fire-and-forget
  }

  // Open whatever the address names. "/" is the landing page for guests and
  // the member's own stats when signed in.
  routeFromLocation({ initial: true });
}

// ---- Login ----
async function handleLogin(e) {
  e.preventDefault();
  clearAlert("login-alert");
  const btn = el("login-btn");
  btn.disabled = true; btn.textContent = "Signing in...";
  try {
    const data = await API.auth.login({
      email: el("login-email").value.trim(),
      password: el("login-password").value,
    });
    setToken(data.access_token);
    currentUser = await API.auth.me();
    if (window.HISTheme) HISTheme.sync(currentUser.theme_pref);
    updateNav();
    refreshNavIndicators();
    _startNavPoll();
    if (!currentUser.city) _autoFillCityFromIP();   // fire-and-forget
    const target = _pendingRoute;
    closeLoginModal();
    if (target) {
      _syncUrl(target);
      routeFromLocation({ fromPop: true });
    } else {
      navigate("page-dashboard");
    }
  } catch (err) {
    showAlert("login-alert", err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Sign in";
  }
}

// ---- Forgot password ----
async function handleForgot(e) {
  e.preventDefault();
  clearAlert("forgot-alert");
  const btn = el("forgot-btn");
  btn.disabled = true; btn.textContent = "Sending...";
  try {
    const res = await API.auth.forgotPassword({ email: el("forgot-email").value.trim() });
    showAlert("forgot-alert", res.message, "success");
    btn.textContent = "Sent";
    // Keep disabled on success to prevent duplicate sends
  } catch (err) {
    showAlert("forgot-alert", err.message);
    btn.disabled = false; btn.textContent = "Send reset link";
  }
}

// ---- Reset password ----
async function handleReset(e) {
  e.preventDefault();
  clearAlert("reset-alert");
  const pw  = el("reset-password").value;
  const pw2 = el("reset-password2").value;
  if (pw !== pw2) { showAlert("reset-alert", "Passwords do not match."); return; }
  const token = el("reset-form").dataset.token;
  const btn = el("reset-btn");
  btn.disabled = true; btn.textContent = "Saving...";
  try {
    const res = await API.auth.resetPassword({ token, new_password: pw });
    window.history.replaceState({}, "", "/");
    showAlert("reset-alert", res.message + " You can now sign in.", "success");
    setTimeout(() => showAuthView("login"), 2000);
  } catch (err) {
    showAlert("reset-alert", err.message);
  } finally {
    btn.disabled = false; btn.textContent = "Set new password";
  }
}

function handleLogout() {
  API.auth.logout().catch(() => {});   // clear the server-side session cookie
  clearToken();
  currentUser = null;
  pendingKarmaForms = [];
  karmaVotes = {};
  currentKarmaGameId = null;
  _stopNavPoll();
  updateNav();
  navigate("page-ranking");
}

async function logoutAllDevices() {
  if (!confirm("Sign out of all devices? You'll need to sign in again everywhere.")) return;
  try {
    await API.auth.logoutAll();
  } catch (err) {
    alert(err.message || "Could not sign out of all devices.");
    return;
  }
  handleLogout();
  alert("Signed out of all devices.");
}

// ---- Home / Landing ----
async function loadHome() {
  // Hide "Sign in" button if already logged in
  const signinBtn = el("home-signin-btn");
  if (signinBtn) signinBtn.style.display = currentUser ? "none" : "";

  // Fire the news block right away so it isn't blocked by any early returns below.
  loadHomeNews();

  const grid = el("home-flags");
  if (!grid) return;

  try {
    const players = await API.users.community();
    communityPlayers = players;   // store globally for profile lookups
    if (!players.length) {
      grid.innerHTML = `<p style="color:var(--text-muted);font-size:0.9rem">No games recorded yet — be the first!</p>`;
      return;
    }
    // Deduplicate by country code — just show one flag per country
    const seen = new Set();
    const countries = [];
    for (const p of players) {
      const code = (p.country || "").toLowerCase();
      if (code && !seen.has(code)) {
        seen.add(code);
        countries.push(code);
      }
    }
    const statPlayers = el("home-stat-players");
    if (statPlayers) statPlayers.textContent = players.length;
    const statCountries = el("home-stat-countries");
    if (statCountries) statCountries.textContent = countries.length || "—";
    if (!countries.length) {
      grid.innerHTML = `<p style="color:var(--text-muted);font-size:0.9rem">Player countries not set yet.</p>`;
      return;
    }
    grid.innerHTML = countries.map(code => {
      const upper = code.toUpperCase();
      if (FLAG_DIRECT_URL[upper]) {
        return `<img class="home-flag-big" src="${FLAG_DIRECT_URL[upper]}" alt="${upper}" loading="lazy" onerror="this.style.display='none'" title="${upper}">`;
      }
      const cls = FLAG_ICON_MAP[upper] ?? code;
      return `<span class="fi fi-${cls} home-flag-big" title="${upper}"></span>`;
    }).join("");
  } catch (_) {
    grid.innerHTML = `<p style="color:var(--text-muted);font-size:0.9rem">Could not load community data.</p>`;
  }
}

// Fills the "Latest news" section under Our Global Community with today's
// birthdays (if any) and the most recent activities across games and
// tournaments. The section is always shown — there's basically always
// SOMETHING to surface, and the placeholder covers cold-start / API failure.
async function loadHomeNews() {
  const section = el("home-news-section");
  const list    = el("home-news-list");
  if (!section || !list) return;

  section.style.display = "";
  list.innerHTML = `<div class="home-news-loading" style="text-align:center;color:var(--text-muted);font-size:0.9rem;padding:0.6rem 0">Loading…</div>`;

  // Track errors surfaced so we can show a helpful message (instead of a bare
  // "nothing here") when the endpoint is actually unreachable.
  const errors = [];
  const [todays, recent] = await Promise.all([
    API.birthdays.today().catch(err => { console.warn("birthdays.today failed", err); errors.push(`birthdays: ${err.message || err}`); return []; }),
    API.activity.recent(3).catch(err => { console.warn("activity.recent failed", err); errors.push(`activity: ${err.message || err}`); return []; }),
  ]);

  const bdHtml = (todays || []).map(b => `
    <div class="home-news-item home-news-birthday clickable" onclick="showPlayerProfile(${b.id})">
      <div class="home-news-cake">🎂</div>
      <div class="home-news-flag">${flagLgImg(b.country)}</div>
      <div class="home-news-body">
        <div class="home-news-title">${escHtml(b.name)}</div>
        <div class="home-news-sub">Turns <strong>${b.age_turning}</strong> today!</div>
      </div>
    </div>`).join("");

  const actHtml = (recent || []).map(_renderHomeActivityItem).join("");

  if (!bdHtml && !actHtml) {
    if (errors.length) {
      list.innerHTML = `<div style="text-align:center;color:#e67e22;font-size:0.85rem;padding:0.6rem 0">Couldn't load news — ${escHtml(errors.join(" · "))}</div>`;
    } else {
      list.innerHTML = `<div style="text-align:center;color:var(--text-muted);font-size:0.9rem;padding:0.6rem 0">No recent activity yet.</div>`;
    }
    return;
  }
  list.innerHTML = bdHtml + actHtml;
}

function _renderHomeActivityItem(a) {
  const cfg = GAME_CONFIG[a.game_type] || {};
  const shortName = (cfg.shortName || a.game_type || "").toUpperCase();
  const badge = shortName ? `<span class="game-type-badge">${shortName}</span>` : "";
  const when = _relativeTime(a.at);
  let icon = "•", title = "", sub = "", onclick = "";

  if (a.type === "game_started") {
    icon = "🎲";
    title = `New game started — <strong>${escHtml(a.label)}</strong>`;
    sub = `${shortName} · ${when}`;
    onclick = `showGameDetail(${a.entity_id})`;
  } else if (a.type === "game_completed") {
    icon = "🏆";
    const winner = a.winner_name ? escHtml(a.winner_name) : "—";
    const flag   = a.winner_country
      ? `<span class="home-news-winner-flag">${flagLgImg(a.winner_country)}</span>`
      : " ";
    const faction = a.winning_faction
      ? factionBadge(a.winning_faction, a.game_type)
      : "";
    const ratingBit = (a.winner_rating != null && a.winner_rank != null)
      ? ` <span style="color:var(--gold-light);font-size:0.82rem">· rating ${a.winner_rating} (#${a.winner_rank})</span>`
      : "";
    title = `Game <strong>${escHtml(a.label)}</strong> reported — Winner: ${faction}${flag}${winner}${ratingBit}`;
    sub = `${shortName} · ${when}`;
    onclick = `showGameDetail(${a.entity_id})`;
  } else if (a.type === "tournament_started") {
    icon = "🚩";
    title = `Tournament started — <strong>${escHtml(a.label)}</strong>`;
    sub = `${shortName} · ${when}`;
    onclick = `viewTournamentDetail(${a.entity_id})`;
  } else if (a.type === "tournament_ended") {
    icon = "🏁";
    title = `Tournament ended — <strong>${escHtml(a.label)}</strong>`;
    sub = `${shortName} · ${when}`;
    onclick = `viewTournamentDetail(${a.entity_id})`;
  } else if (a.type === "achievement_earned") {
    icon = "🏅";
    const who  = a.user_name ? escHtml(a.user_name) : "—";
    const flag = a.user_country
      ? `<span class="home-news-winner-flag">${flagLgImg(a.user_country)}</span>`
      : " ";
    const gameLink = a.game_id
      ? ` <span style="color:var(--gold-light);font-size:0.82rem">· <a href="#" onclick="event.stopPropagation();showGameDetail(${a.game_id});return false" style="color:inherit;text-decoration:underline">at game #${a.game_id}</a></span>`
      : "";
    title = `🏅 Achievement <strong>${escHtml(a.label)}</strong> earned by ${flag}${who}${gameLink}`;
    sub = `${shortName} · ${when}`;
    onclick = `showAchievementDetail(${a.entity_id})`;
  } else {
    // Debug fallback: surface any type we don't know how to render so we can
    // see it instead of showing an empty row. Should not fire in production.
    title = `<em style="color:var(--text-muted)">Unknown event type: ${escHtml(a.type || "(null)")}</em>`;
    console.warn("Unknown activity type:", a);
  }

  return `<div class="home-news-item clickable" onclick="${onclick}">
    <div class="home-news-icon">${icon}</div>
    <div class="home-news-body">
      <div class="home-news-title">${title}</div>
      <div class="home-news-sub">${badge} <span style="color:var(--text-muted);font-size:0.82rem">${when}</span></div>
    </div>
  </div>`;
}

function _relativeTime(iso) {
  if (!iso) return "";
  const then = new Date(iso).getTime();
  if (isNaN(then)) return "";
  const diff = Math.max(0, Date.now() - then);
  const min = Math.round(diff / 60000);
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  const hr = Math.round(min / 60);
  if (hr < 24) return `${hr} h ago`;
  const day = Math.round(hr / 24);
  if (day < 7) return `${day} d ago`;
  return formatDate(iso);
}

// ---- Dashboard (My stats) ----
async function loadDashboard() {
  el("dash-stats").innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  el("dash-active").innerHTML = "";
  el("dash-recent").innerHTML = "";
  if (currentUser && !currentUser.city) _autoFillCityFromIP();
  try {
    const isPrivileged = currentUser?.role === "admin" || currentUser?.role === "moderator";
    const [activeAsPlayer, activeAsMod, recentCompleted, ranking] = await Promise.all([
      API.games.list(0, 100, null, currentUser.id, null, "in_progress"),
      // Any member can moderate a table: their tables are theirs to report.
      API.games.list(0, 100, null, null, null, "in_progress", currentUser.id),
      API.games.list(0, 5, null, currentUser.id, null, "completed"),
      API.users.ranking(),
    ]);

    // Merge active games (player + moderator), deduplicate
    const seenActive = new Set(activeAsPlayer.map(g => g.id));
    const activeGames = [...activeAsPlayer, ...activeAsMod.filter(g => !seenActive.has(g.id))];
    activeGames.sort((a, b) => new Date(b.created_at) - new Date(a.created_at));

    const myRank = ranking.findIndex(u => u.id === currentUser.id) + 1;
    const me = ranking.find(u => u.id === currentUser.id);
    el("dash-stats").innerHTML = `
      <div class="stats-grid">
        <div class="stat-card">
          <div class="stat-value elo-badge">${Math.round(currentUser.elo_rating)}</div>
          <div class="stat-label">HIS Rating</div>
        </div>
        <div class="stat-card">
          <div class="stat-value elo-badge">${Math.round(currentUser.elo_rating_vq || 5000)}</div>
          <div class="stat-label">VQ Rating</div>
        </div>
        <div class="stat-card">
          <div class="stat-value elo-badge">${Math.round(currentUser.elo_rating_tm || 5000)}</div>
          <div class="stat-label">TM Rating</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${myRank > 0 ? "#" + myRank : "—"}</div>
          <div class="stat-label">HIS Ranking</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${(currentUser.games_played||0) + (currentUser.games_played_vq||0) + (currentUser.games_played_tm||0)}</div>
          <div class="stat-label">Games played</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${(currentUser.games_won||0) + (currentUser.games_won_vq||0) + (currentUser.games_won_tm||0)}</div>
          <div class="stat-label">Total wins</div>
        </div>
        <div class="stat-card">
          <div class="stat-value">${me?.karma_score != null ? Math.round(me.karma_score) + "%" : "—"}</div>
          <div class="stat-label">Karma</div>
        </div>
      </div>`;

    // Games still in progress come first, each with its own Report button:
    // reporting the result is the one thing a player comes here to do.
    el("dash-active").innerHTML = activeGames.length ? `
      <section class="await-card">
        <h3>Games awaiting a result <span class="await-count">${activeGames.length}</span></h3>
        <p class="await-hint">When a game ends, any of its players or its table moderator can report the final result.</p>
        <div class="await-list">
          ${activeGames.map(g => {
            const canReport = isPrivileged || g.table_moderator_id === currentUser.id || g.players.some(p => p.user_id === currentUser.id);
            const idLabel = g.external_id ? escHtml(g.external_id) : `#${g.id}`;
            const type = (GAME_CONFIG[g.game_type]?.shortName || g.game_type || "HIS").toUpperCase();
            return `<div class="await-game" onclick="showGameDetail(${g.id})">
              <div class="await-info">
                <div class="await-title"><span class="game-type-badge">${type}</span> <strong>${idLabel}</strong>
                  <span class="await-date">started ${formatDate(g.created_at)}</span></div>
                <div class="await-players">${g.players.map(p => escHtml(p.name)).join(", ")}</div>
              </div>
              ${canReport ? `<button class="btn btn-primary await-btn" onclick="event.stopPropagation();openReportResult(${g.id})">Report result</button>` : ""}
            </div>`;
          }).join("")}
        </div>
      </section>` : "";

    let dashHtml = "";

    // Recent completed games
    if (recentCompleted.length > 0) {
      dashHtml += `
        <h3 style="margin-bottom:0.8rem">Recent games</h3>
        <div class="table-wrap"><table>
          <thead><tr><th>Date</th><th>Winner</th><th>Players</th></tr></thead>
          <tbody>
            ${recentCompleted.map(g => `
              <tr class="clickable" onclick="showGameDetail(${g.id})">
                <td>${formatDate(g.completed_at ?? g.created_at)}</td>
                <td>${g.winning_faction ? factionBadge(g.winning_faction, g.game_type) : "—"}</td>
                <td>${g.players.map(p => escHtml(p.name)).join(", ")}</td>
              </tr>`).join("")}
          </tbody>
        </table></div>`;
    }

    if (!dashHtml && !activeGames.length) {
      dashHtml = `<div class="loader">No games recorded yet.</div>`;
    }

    el("dash-recent").innerHTML = dashHtml;
    el("dash-recent").style.display = dashHtml ? "" : "none";
  } catch (err) {
    el("dash-stats").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// ---- My Profile ----
// Silently detect city from IP and save it if user has none.
async function _geolocateByIP() {
  // Ask ipapi.co with no IP arg — it detects the browser's real IP directly,
  // bypassing any server-side proxy issues.
  try {
    const r = await fetch("https://ipapi.co/json/", { signal: AbortSignal.timeout(5000) });
    const d = await r.json();
    if (d.latitude != null && d.longitude != null && !d.error) {
      return [parseFloat(d.latitude), parseFloat(d.longitude)];
    }
  } catch { /* try fallback */ }
  // Fallback: ipinfo.io
  try {
    const r = await fetch("https://ipinfo.io/json", { signal: AbortSignal.timeout(5000) });
    const d = await r.json();
    if (d.loc) {
      const [lat, lon] = d.loc.split(",").map(Number);
      if (!isNaN(lat) && !isNaN(lon)) return [lat, lon];
    }
  } catch { /* give up */ }
  return null;
}

async function _autoFillCityFromIP() {
  try {
    const coords = await _geolocateByIP();
    const data = coords
      ? await API.cities.nearMe(coords[0], coords[1])
      : await API.cities.nearMe();
    const top = data.nearest?.[0];
    if (!top) return;
    const updated = await API.users.updateMyProfile({ city_id: top.id });
    currentUser = updated;
  } catch { /* silent — non-critical */ }
}

async function loadProfile() {
  const c = el("profile-content");
  if (!c) return;

  const u = currentUser;
  const cityVal    = u.city || "";
  const tzVal      = u.timezone || "";
  const tzIanaVal  = u.timezone_iana || "";
  const bioVal     = u.bio || "";
  const bdVal      = u.birth_date ? u.birth_date.split("T")[0] : "";

  c.innerHTML = `
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:1rem;align-items:start;flex-wrap:wrap">
      <!-- LEFT: Bio & Profile -->
      <div>
        <div class="card">
          <h3 style="margin-bottom:1rem">Public profile</h3>
          <div id="profile-info-alert"></div>
          <div class="form-group">
            <label>Bio <span style="color:var(--text-muted);font-size:0.8rem">(visible to everyone)</span></label>
            <textarea id="profile-bio" rows="4" maxlength="500" readonly onfocus="this.removeAttribute('readonly')"
              placeholder="Tell the community a bit about yourself…">${escHtml(bioVal)}</textarea>
          </div>
          <h4 style="margin:1rem 0 0.6rem">Location &amp; timezone</h4>
          <p style="color:var(--text-muted);font-size:0.82rem;margin-bottom:0.6rem">
            Visible to logged-in users on your profile. Your city also places you on the
            <a href="/map" data-nav>players map</a>, at the city's centre: never a more precise location.
          </p>
          <div class="form-group" id="city-picker-section">
            <label>City of residence</label>
            <p style="color:var(--text-muted);font-size:0.82rem;margin:0.2rem 0 0.4rem">
              Detecting nearest cities…
            </p>
          </div>
          <div class="form-group">
            <label>Timezone <span style="color:var(--text-muted);font-size:0.8rem">(from selected city)</span></label>
            <input id="profile-timezone" type="text" readonly value="${escHtml(tzVal)}"
              style="background:var(--bg-input-disabled,var(--bg-card));color:var(--text-muted)">
            <input id="profile-timezone-iana" type="hidden" value="${escHtml(tzIanaVal)}">
          </div>
          <div id="profile-local-time" style="font-size:0.85rem;color:var(--text-muted);margin-bottom:0.8rem"></div>
          <div class="form-group">
            <label>Date of birth <span style="color:var(--text-muted);font-size:0.8rem">(visible to logged-in users)</span></label>
            <input id="profile-birthdate" type="date" value="${escHtml(bdVal)}" max="${new Date().toISOString().split('T')[0]}">
          </div>
          <button class="btn btn-primary" onclick="saveProfileInfo()">Save profile info</button>
        </div>
      </div>
      <!-- RIGHT: Password -->
      <div>
        <div class="card">
          <h3 style="margin-bottom:1rem">Change password</h3>
          <div id="profile-pw-alert"></div>
          <div class="form-group"><label>Current password</label><input type="password" id="profile-pw-current" autocomplete="current-password"></div>
          <div class="form-group"><label>New password</label><input type="password" id="profile-pw-new" minlength="6" autocomplete="new-password"></div>
          <div class="form-group"><label>Confirm new password</label><input type="password" id="profile-pw-confirm" autocomplete="new-password"></div>
          <button class="btn btn-primary" onclick="changeProfilePassword()">Update password</button>
        </div>

        <div class="card" style="margin-top:1rem">
          <h3 style="margin-bottom:0.5rem">Appearance</h3>
          <p style="color:var(--text-muted);font-size:0.85rem;margin-bottom:1rem">
            Light or dark pages, here and in CASTLE. Auto follows your device. Boards and maps keep their parchment.
          </p>
          <div class="theme-choice" role="radiogroup" aria-label="Colour scheme">
            ${[['auto', 'Auto'], ['light', 'Light'], ['dark', 'Dark']].map(([v, t]) => `
              <label class="theme-choice-opt"><input type="radio" name="profile-theme" value="${v}"
                ${(window.HISTheme ? HISTheme.get() : 'auto') === v ? 'checked' : ''} onchange="setThemeFromProfile(this.value)">
                <span>${t}</span></label>`).join('')}
          </div>
          <div id="profile-theme-result" style="margin-top:0.6rem;font-size:0.85rem;color:var(--text-muted)"></div>
        </div>

        <div class="card" style="margin-top:1rem">
          <h3 style="margin-bottom:0.5rem">Browser notifications</h3>
          <p style="color:var(--text-muted);font-size:0.85rem;margin-bottom:1rem">
            Get a push notification on this device when something happens in a CASTLE game you're part of.
          </p>
          <div id="profile-push-status" style="margin-bottom:0.8rem;font-size:0.9rem">Loading…</div>
          <div style="display:flex;gap:0.6rem;flex-wrap:wrap">
            <button id="profile-push-toggle-btn" class="btn btn-primary" onclick="togglePushFromProfile()" style="display:none">Enable notifications</button>
            <button class="btn btn-ghost" onclick="testPushFromProfile()">Send test notification</button>
          </div>
          <div id="profile-push-result" style="margin-top:0.8rem;font-size:0.85rem"></div>
        </div>

        <div class="card" style="margin-top:1rem">
          <h3 style="margin-bottom:0.5rem">Security</h3>
          <p style="color:var(--text-muted);font-size:0.85rem;margin-bottom:1rem">
            Sign out everywhere if you think someone else may have access to your account. You'll be signed out on every device and need to sign in again.
          </p>
          <button class="btn btn-danger" onclick="logoutAllDevices()">Sign out of all devices</button>
        </div>
      </div>
    </div>`;

    refreshPushUI();

  // Start clock if timezone already saved
  if (tzVal) startLocalTimeClock(tzVal, tzIanaVal);

  // Load nearest-cities picker asynchronously
  _loadCityPicker(cityVal, tzVal, tzIanaVal);
}

async function setThemeFromProfile(pref) {
  if (window.HISTheme) HISTheme.set(pref);
  const out = el("profile-theme-result");
  try {
    currentUser = await API.users.updateMyProfile({ theme_pref: pref });
    if (out) out.textContent = "Saved. It applies on every device you sign in on.";
  } catch (err) {
    if (out) out.textContent = "Applied on this device; could not save to your account (" + err.message + ").";
  }
}

async function _loadCityPicker(savedCity, savedTz, savedTzIana) {
  const section = el("city-picker-section");
  if (!section) return;

  let nearest = [];
  try {
    const coords = await _geolocateByIP();
    const data = coords
      ? await API.cities.nearMe(coords[0], coords[1])
      : await API.cities.nearMe();
    nearest = data.nearest || [];
  } catch { /* geolocation unavailable */ }

  const showKeep   = !!savedCity;
  const candidates = showKeep ? nearest.filter(c => c.name !== savedCity) : nearest;

  let opts = "";
  if (showKeep) {
    opts += `<option value="_keep" selected>${escHtml(savedCity)} — keep current</option>`;
  }
  candidates.forEach((c, i) => {
    const sel = !showKeep && i === 0 ? " selected" : "";
    opts += `<option value="${escHtml(JSON.stringify(c))}"${sel}>${escHtml(c.name)}, ${escHtml(c.region)}</option>`;
  });
  if (!opts) {
    opts = `<option value="_keep" selected>${showKeep ? escHtml(savedCity) + " — keep current" : "No location detected"}</option>`;
  }

  const hint = nearest.length
    ? "5 nearest cities detected from your IP"
    : (showKeep ? "Could not detect location — keeping saved value" : "Could not detect your location");

  section.innerHTML = `
    <label>City of residence</label>
    <p style="color:var(--text-muted);font-size:0.78rem;margin:0.2rem 0 0.4rem">${hint}</p>
    <select id="city-pick-select" onchange="_onCitySelectChange(this)">${opts}</select>`;

  // Initialise clock for the pre-selected option
  const sel = section.querySelector('#city-pick-select');
  if (sel && sel.value !== "_keep") {
    try { _applyCitySelection(JSON.parse(sel.value)); } catch { /* ignore */ }
  }
}

function _applyCitySelection(city) {
  const tz    = el("profile-timezone");
  const tzIana = el("profile-timezone-iana");
  if (tz)     tz.value     = city.tz      || "";
  if (tzIana) tzIana.value = city.tz_iana || "";
  startLocalTimeClock(city.tz, city.tz_iana);
}

function _onCitySelectChange(sel) {
  if (sel.value === "_keep") return;
  try { _applyCitySelection(JSON.parse(sel.value)); } catch { /* ignore */ }
}

function onCityInput(val) {
  const d = el("city-suggestions");
  if (!d || !_citiesCache) return;
  const q = val.trim().toLowerCase();
  if (!q || q.length < 2) { d.style.display = "none"; return; }
  const matches = _citiesCache
    .filter(c => c.name.toLowerCase().includes(q))
    .slice(0, 10);
  if (!matches.length) { d.style.display = "none"; return; }
  d.innerHTML = matches.map(c =>
    `<div class="city-suggest-item" onclick="selectCity(${JSON.stringify(JSON.stringify(c))})">
      <strong>${escHtml(c.name)}</strong>
      <span style="color:var(--text-muted);font-size:0.8rem"> ${c.region ? escHtml(c.region) + ", " : ""}${escHtml(c.country)}</span>
    </div>`
  ).join("");
  d.style.display = "block";
}

function selectCity(cityJson) {
  const city    = JSON.parse(cityJson);
  const inp     = el("profile-city-input");
  const tz      = el("profile-timezone");
  const tzIana  = el("profile-timezone-iana");
  const d       = el("city-suggestions");
  if (inp)    inp.value    = city.name;
  if (tz)     tz.value     = city.tz      || "";
  if (tzIana) tzIana.value = city.tz_iana || "";
  if (d)      d.style.display = "none";
  startLocalTimeClock(city.tz, city.tz_iana);
}

// Parse UTC offset in hours from strings like "Los_Angeles: UTC-8(-7)", "UTC+5.5", "UTC±0"
function _parseUtcOffset(tzStr) {
  if (!tzStr) return null;
  const m = tzStr.match(/UTC([+\-±])(\d+(?:\.\d+)?)/i);
  if (!m) return null;
  if (m[1] === "±") return 0;
  return (m[1] === "+" ? 1 : -1) * parseFloat(m[2]);
}

function _utcOffsetClock(offsetHours) {
  const d = new Date(Date.now() + offsetHours * 3600000);
  const hh = String(d.getUTCHours()).padStart(2, "0");
  const mm = String(d.getUTCMinutes()).padStart(2, "0");
  const ss = String(d.getUTCSeconds()).padStart(2, "0");
  return `${hh}:${mm}:${ss}`;
}

let _localTimeInterval = null;
function startLocalTimeClock(tz, tzIana) {
  if (_localTimeInterval) clearInterval(_localTimeInterval);
  if (!tz) return;

  if (tzIana) {
    // Accurate clock via IANA — handles DST correctly
    const fmt = new Intl.DateTimeFormat("en-GB", {
      timeZone: tzIana, hour: "2-digit", minute: "2-digit", second: "2-digit",
    });
    const show = () => {
      const timeEl = el("profile-local-time");
      if (!timeEl) { clearInterval(_localTimeInterval); return; }
      timeEl.textContent = `🕐 Local time: ${fmt.format(new Date())}`;
    };
    show();
    _localTimeInterval = setInterval(show, 1000);
  } else {
    // Fallback: derive time from UTC offset in display string
    const offsetHours = _parseUtcOffset(tz);
    if (offsetHours === null) return;
    const hasDst = /\([-+]?\d/.test(tz);
    const show = () => {
      const timeEl = el("profile-local-time");
      if (!timeEl) { clearInterval(_localTimeInterval); return; }
      timeEl.textContent = `🕐 Local time: ${_utcOffsetClock(offsetHours)}${hasDst ? " (approx.)" : ""}`;
    };
    show();
    _localTimeInterval = setInterval(show, 1000);
  }
}

async function saveProfileInfo() {
  const bio = el("profile-bio")?.value?.trim() || null;
  const bd  = el("profile-birthdate")?.value || null;

  // Resolve city_id from select picker
  let city_id = currentUser.city_id || null;
  const pickedSel = el("city-pick-select");
  if (pickedSel && pickedSel.value !== "_keep") {
    try {
      const picked = JSON.parse(pickedSel.value);
      city_id = picked.id || null;
    } catch { /* ignore parse error */ }
  }

  try {
    const updated = await API.users.updateMyProfile({
      bio,
      city_id,
      birth_date: bd || null,
    });
    currentUser = updated;
    showAlert("profile-info-alert", "Profile updated successfully.", "success");
  } catch (err) {
    showAlert("profile-info-alert", err.message);
  }
}

async function changeProfilePassword() {
  const current = el("profile-pw-current")?.value;
  const newPw   = el("profile-pw-new")?.value;
  const confirm = el("profile-pw-confirm")?.value;
  const alertEl = el("profile-pw-alert");
  if (!current || !newPw || !confirm) { showAlert("profile-pw-alert", "All fields are required."); return; }
  if (newPw !== confirm) { showAlert("profile-pw-alert", "New passwords do not match."); return; }
  if (newPw.length < 6)  { showAlert("profile-pw-alert", "Password must be at least 6 characters."); return; }
  try {
    await API.auth.changePassword({ current_password: current, new_password: newPw });
    el("profile-pw-current").value = "";
    el("profile-pw-new").value     = "";
    el("profile-pw-confirm").value = "";
    if (alertEl) alertEl.innerHTML = `<div class="alert alert-success">Password updated successfully.</div>`;
  } catch (err) {
    showAlert("profile-pw-alert", err.message);
  }
}

// ---- Ranking ----
async function loadRanking() {
  const cont = el("ranking-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    fullRanking = await API.users.ranking(currentGame);
    if (fullRanking.length === 0) {
      cont.innerHTML = `<div class="game-tabs">${gameTabs("setCurrentGame")}</div><div class="loader">No players yet.</div>`; return;
    }

    const usedCountries = [...new Set(
      fullRanking.filter(u => u.country).map(u => u.country.toUpperCase())
    )].sort((a, b) => countryName(a).localeCompare(countryName(b)));

    const countryOpts = usedCountries.map(code =>
      `<option value="${code}">${escHtml(countryName(code))}</option>`
    ).join("");

    cont.innerHTML = `
      <div class="game-tabs">${gameTabs("setCurrentGame")}</div>
      <div class="ranking-filters">
        <input id="rank-search" type="text" inputmode="search" name="rs-q" placeholder="Search by name…" autocomplete="off" autocorrect="off" autocapitalize="none" spellcheck="false" data-lpignore="true" data-form-type="other" data-1p-ignore="true" oninput="filterRanking()" onfocus="this.removeAttribute('readonly')" readonly>
        <select id="rank-country" onchange="filterRanking()">
          <option value="">All countries</option>
          ${countryOpts}
        </select>
        <select id="rank-active-since" onchange="filterRanking()">
          <option value="">All time</option>
          <option value="6">Active last 6 months</option>
          <option value="12">Active last year</option>
          <option value="24">Active last 2 years</option>
        </select>
      </div>
      <div class="table-wrap">
        <table>
          <thead>
            <tr>
              <th class="col-rank">#</th>
              <th>Player</th>
              <th>Rating</th>
              <th>Games</th>
              <th>Wins</th>
              <th>Win %</th>
              <th>Last game</th>
              <th>Karma</th>
            </tr>
          </thead>
          <tbody id="ranking-tbody"></tbody>
        </table>
      </div>`;

    renderRankingRows(fullRanking);
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function filterRanking() {
  const search      = (el("rank-search")?.value || "").toLowerCase();
  const country     = (el("rank-country")?.value || "").toUpperCase();
  const activeSince = parseInt(el("rank-active-since")?.value || "0") || 0;
  const cutoff      = activeSince ? new Date(Date.now() - activeSince * 30.44 * 24 * 3600 * 1000) : null;
  const filtered = fullRanking.filter(u => {
    if (search && !(u.display_name || "").toLowerCase().includes(search)) return false;
    if (country && (u.country || "").toUpperCase() !== country) return false;
    if (cutoff) {
      if (!u.last_game_at) return false;
      if (new Date(u.last_game_at) < cutoff) return false;
    }
    return true;
  });
  renderRankingRows(filtered);
}

// Gold, silver and bronze by a name: its podiums in tournaments that have
// finished; the tooltip names them.
function honourMedals(honours) {
  if (!honours || !honours.length) return "";
  return `<span class="honour-medals">${[1, 2, 3].map(pos => {
    const won = honours.filter(h => h.position === pos);
    if (!won.length) return "";
    const tip = won.map(h => h.name).join(" · ");
    return `<span class="honour-medal" title="${escHtml(tip)}">${POSITION_MEDAL[pos]}${won.length > 1 ? `<small>×${won.length}</small>` : ""}</span>`;
  }).join("")}</span>`;
}

function renderRankingRows(players) {
  const tbody = el("ranking-tbody");
  if (!tbody) return;
  if (players.length === 0) {
    tbody.innerHTML = `<tr><td colspan="8" style="text-align:center;padding:2rem;color:var(--text-muted)">No players found.</td></tr>`;
    return;
  }
  const cfg = GAME_CONFIG[currentGame];
  tbody.innerHTML = players.map(u => {
    const rank    = fullRanking.indexOf(u) + 1;
    const played  = u[cfg.playedField] || 0;
    const won     = u[cfg.wonField] || 0;
    const elo     = u[cfg.eloField] || 0;
    const winRate = played > 0 ? Math.round(won / played * 100) : 0;
    const isMe    = currentUser && u.id === currentUser.id;
    const lastGame = u.last_game_at ? formatDate(u.last_game_at) : `<span style="color:var(--text-muted)">—</span>`;
    return `<tr class="clickable" onclick="showPlayerProfile(${u.id})"${isMe ? ' style="background:rgba(200,168,75,0.08)"' : ""}>
      <td class="col-rank"><span class="rank-num${rank <= 3 ? ` rank-top rank-n${rank}` : ""}">${rank}</span></td>
      <td>
        <div class="player-name-cell">
          ${flagLgImg(u.country)}
          <span><strong>${escHtml(u.display_name)}</strong>${isMe ? ' <small>(you)</small>' : ""}${honourMedals(u.honours)}</span>
        </div>
      </td>
      <td style="white-space:nowrap"><span class="elo-badge">${Math.round(elo)}</span></td>
      <td style="white-space:nowrap">${played}</td>
      <td style="white-space:nowrap">${won}</td>
      <td style="white-space:nowrap">${winRate}%</td>
      <td style="white-space:nowrap;font-size:0.82rem;color:var(--text-muted)">${lastGame}</td>
      <td style="white-space:nowrap">${karmaDisplay(u.karma_score)}</td>
    </tr>`;
  }).join("");
}

// ---- Player profile modal ----
async function showPlayerProfile(userId, opts = {}) {
  _showDetailPage("page-player", `/players/${userId}${_gameQuery("page-player")}`, opts);
  el("profile-modal-body").innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const p = await API.users.profile(userId, currentGame);
    const u = p.user;
    let achEntries = [];
    try { achEntries = await API.achievements.byUser(userId); } catch { /* non-fatal */ }
    const cfg     = GAME_CONFIG[currentGame];
    const played  = u[cfg.playedField] || 0;
    const won     = u[cfg.wonField] || 0;
    const elo     = u[cfg.eloField] || 0;
    const winRate = played > 0 ? Math.round(won / played * 100) : 0;

    const factionWinsHtml = cfg.factions.map(f => {
      const wins  = p.wins_by_faction[f]  || 0;
      const games = p.games_by_faction[f] || 0;
      const pct   = games > 0 ? Math.round(wins / games * 100) : null;
      return `<div class="faction-win-card">
        <div>${factionBadge(f, currentGame)}</div>
        <div class="wins">${wins}</div>
        <div style="color:var(--text-muted);font-size:0.75rem">${games > 0 ? `${games} games · ${pct}% win` : "wins"}</div>
      </div>`;
    }).join("");

    const gamesHtml = p.recent_games.length === 0
      ? `<div class="loader">No completed ${cfg.shortName} games yet.</div>`
      : `<div class="table-wrap"><table>
          <thead><tr><th>ID</th><th>Date</th><th>Faction</th><th style="text-align:center">Pos.</th><th>VP</th><th>Rating</th></tr></thead>
          <tbody>
            ${p.recent_games.map(g => {
              const pos1 = g.final_position === 1;
              const posCell = g.final_position != null
                ? (pos1 ? `<strong style="color:var(--gold-light)">🥇 1st</strong>` : `<strong>#${g.final_position}</strong>`)
                : "—";
              const idLabel = g.external_id ? escHtml(g.external_id) : `#${g.game_id}`;
              return `<tr class="clickable" onclick="closeProfileModal();showGameDetail(${g.game_id})">
                <td style="font-size:0.8rem;color:var(--text-muted)">${idLabel}</td>
                <td>${formatDate(g.played_at)}</td>
                <td>${factionBadge(g.faction, g.game_type)}</td>
                <td style="text-align:center">${posCell}</td>
                <td>${g.victory_points != null ? g.victory_points : "—"}</td>
                <td>${g.elo_after != null ? Math.round(g.elo_after) + eloChange(g.elo_before, g.elo_after) : "—"}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table></div>`;

    // Build profile info rows (logged-in users only)
    const profileInfoRows = currentUser ? (() => {
      const rows = [];
      const row = (icon, html) => `<div style="display:flex;align-items:center;gap:0.4rem;font-size:0.85rem;color:var(--text-muted)">${icon}<span>${html}</span></div>`;
      if (u.country)
        rows.push(row(flagImg(u.country), `<span class="country-name">${escHtml(countryName(u.country))}</span>`));
      if (u.email)
        rows.push(row(`<svg xmlns="http://www.w3.org/2000/svg" width="13" height="13" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round"><rect x="2" y="4" width="20" height="16" rx="2"/><path d="m22 7-8.97 5.7a1.94 1.94 0 0 1-2.06 0L2 7"/></svg>`, `<a href="mailto:${escHtml(u.email)}" style="color:inherit">${escHtml(u.email)}</a>`));
      if (u.phone)
        rows.push(row(`<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" width="13" height="13" fill="#25d366"><path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z"/></svg>`, `<a href="https://wa.me/${u.phone.replace(/\D/g,'')}" target="_blank" rel="noopener" style="color:#25d366">${escHtml(u.phone)}</a>`));
      if (u.city) {
        const cityLabel = u.city_region ? `${escHtml(u.city)}, ${escHtml(u.city_region)}` : escHtml(u.city);
        rows.push(row(`📍`, cityLabel));
      }
      if (u.timezone) {
        let localTime = "";
        if (u.timezone_iana) {
          try {
            localTime = new Intl.DateTimeFormat("en-GB", {
              timeZone: u.timezone_iana, hour: "2-digit", minute: "2-digit",
            }).format(new Date());
          } catch { /* ignore */ }
        } else {
          const off = _parseUtcOffset(u.timezone);
          const hasDst = /\([-+]?\d/.test(u.timezone);
          if (off !== null) localTime = `${_utcOffsetClock(off).slice(0,5)}${hasDst ? " (approx.)" : ""}`;
        }
        rows.push(row(`🕐`, `${escHtml(u.timezone)}${localTime ? " · " + localTime : ""}`));
      }
      if (u.birth_date) {
        const bd = new Date(u.birth_date);
        const age = Math.floor((new Date() - bd) / (365.25 * 24 * 3600 * 1000));
        rows.push(row(`🎂`, `${bd.toLocaleDateString("en-GB", {day:"numeric",month:"long",year:"numeric"})} (${age} years old)`));
      }
      if (!rows.length) return "";
      return `<div style="margin-top:0.5rem;display:flex;flex-direction:column;gap:0.25rem">${rows.join("")}</div>`;
    })() : "";

    el("profile-modal-title").textContent = u.display_name;
    if (_isPageActive("page-player")) setPageTitle(u.display_name);
    el("profile-modal-body").innerHTML = `
      <div class="profile-header">
        <div class="profile-avatar">${avatarInitials(u)}</div>
        <div>
          <div class="profile-name">${escHtml(u.display_name)}</div>
          ${profileInfoRows}
        </div>
      </div>
      ${currentUser && p.bio ? `<blockquote class="player-bio">${escHtml(p.bio)}</blockquote>` : ""}
      <div class="game-tabs" style="margin-bottom:0.8rem">${profileGameTabs(userId)}</div>
      <div class="stats-grid" style="margin-bottom:1rem">
        <div class="stat-card"><div class="stat-value elo-badge">${Math.round(elo)}</div><div class="stat-label">${cfg.shortName} Rating</div></div>
        <div class="stat-card"><div class="stat-value">${played}</div><div class="stat-label">Games</div></div>
        <div class="stat-card"><div class="stat-value">${won}</div><div class="stat-label">Wins</div></div>
        <div class="stat-card"><div class="stat-value">${winRate}%</div><div class="stat-label">Win rate</div></div>
        ${p.avg_victory_points != null ? `<div class="stat-card"><div class="stat-value">${p.avg_victory_points}</div><div class="stat-label">Avg VP</div></div>` : ""}
        ${u.karma_score != null ? `<div class="stat-card"><div class="stat-value">${karmaDisplay(u.karma_score)}</div><div class="stat-label">Karma</div></div>` : ""}
      </div>
      ${(() => {
        const honours = (p.tournaments || []).filter(t => t.final_position && t.final_position <= 3 && !t.disqualified);
        if (!honours.length) return "";
        return `<div class="profile-honours">
          ${honours.map(t => {
            const medal = POSITION_MEDAL[t.final_position];
            const label = t.final_position === 1 ? "Winner" : t.final_position === 2 ? "Runner-up" : "3rd place";
            const tname = t.series_name || t.tournament_name;
            const season = t.season ? ` S${t.season}` : "";
            return `<div class="honour-badge">
              <span class="honour-medal">${medal}</span>
              <div>
                <div class="honour-label">${label}</div>
                <div class="honour-tournament">${escHtml(tname)}${season} <span class="game-type-badge" style="font-size:0.65rem;padding:0.1rem 0.3rem">${(t.game_type||"his").toUpperCase()}</span></div>
              </div>
            </div>`;
          }).join("")}
        </div>`;
      })()}
      <h3 style="margin-bottom:0.6rem">Wins by faction (${cfg.shortName})</h3>
      <div class="faction-wins-grid">${factionWinsHtml}</div>
      <h3 style="margin:1rem 0 0.6rem">Recent ${cfg.shortName} games</h3>
      ${gamesHtml}
      ${p.tournaments && p.tournaments.length > 0 ? `
        <h3 style="margin:1.2rem 0 0.6rem">Tournament history</h3>
        <div class="table-wrap"><table>
          <thead><tr><th>Tournament</th><th>Season</th><th>Game</th><th>Games</th><th>Victories</th><th>Position</th></tr></thead>
          <tbody>
            ${p.tournaments.map(t => {
              const medal = POSITION_MEDAL[t.final_position] || "";
              const pos = t.disqualified ? `<span style="color:var(--error)">DQ</span>`
                : (t.final_position ? `<strong style="color:var(--gold-light)">${medal} ${t.final_position}</strong>`
                : (t.status === "in_progress" ? `<span style="color:var(--text-muted)">Active</span>` : "—"));
              return `<tr class="clickable" onclick="closeProfileModal();viewTournamentDetail(${t.tournament_id})">
                <td><strong>${escHtml(t.series_name || t.tournament_name)}</strong></td>
                <td>${t.season ? "S"+t.season : "—"}</td>
                <td><span class="game-type-badge">${(t.game_type||"his").toUpperCase()}</span></td>
                <td>${t.games_count || 0}</td>
                <td>${t.wins_count || 0}</td>
                <td>${pos}</td>
              </tr>`;
            }).join("")}
          </tbody>
        </table></div>` : ""}
      ${renderProfileAchievements(achEntries.filter(e => e.game_type === currentGame))}`;
  } catch (err) {
    el("profile-modal-body").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}
// Kept for the links that "close" the profile before opening another page;
// the profile is a page now, so there is nothing to hide.
function closeProfileModal() {}

async function openProfileByName(name) {
  let players = communityPlayers;
  if (!players.length) {
    try { players = communityPlayers = await API.users.community(); } catch { return; }
  }
  const p = players.find(p => p.name === name);
  if (p) showPlayerProfile(p.id);
}

// Switching game tabs inside the profile modal re-fetches profile for that game type
function switchProfileGame(userId, game) {
  currentGame = game;
  showPlayerProfile(userId, { replace: true });
}

function profileGameTabs(userId) {
  return Object.entries(GAME_CONFIG).map(([key, cfg]) =>
    `<button class="game-tab${currentGame === key ? " active" : ""}" onclick="switchProfileGame(${userId},'${key}')">${cfg.shortName}</button>`
  ).join("");
}

// ============================================================
//  Achievements
// ============================================================
let _achGame = "his";          // phase 1: only HIS has content
let _achList = [];
const _achImgVersion = {};     // achievement id -> cache-buster after image upload
let _achGrantGames = [];       // cached games for the player selected in the grant form

function isPrivileged() {
  return currentUser && (currentUser.role === "admin" || currentUser.role === "moderator");
}

function achImgVer(id) {
  return _achImgVersion[id] ? `?v=${_achImgVersion[id]}` : "";
}

// Image (or placeholder medallion when no image uploaded yet)
function achImg(a, className) {
  if (a.has_image) {
    return `<img src="${API.achievements.imageUrl(a.id)}${achImgVer(a.id)}" alt="${escHtml(a.name)}"
              class="${className}" loading="lazy">`;
  }
  return `<div class="${className} ach-placeholder"><span>🏅</span><small>${escHtml(a.code)}</small></div>`;
}

function achGameTabs() {
  const tabs = [
    { key: "his", label: "HIS", ready: true },
    { key: "vq",  label: "VQ",  ready: false },
    { key: "tm",  label: "TM",  ready: false },
  ];
  return tabs.map(t => t.ready
    ? `<button class="game-tab${_achGame === t.key ? " active" : ""}" onclick="switchAchGame('${t.key}')">${t.label}</button>`
    : `<button class="game-tab ach-tab-soon" title="Coming soon" disabled>${t.label} <span class="ach-soon-pill">soon</span></button>`
  ).join("");
}

function switchAchGame(game) {
  if (game !== "his") return;   // VQ / TM are "coming soon" in phase 1
  _achGame = game;
  loadAchievements();
}

async function loadAchievements() {
  const cont = el("achievements-content");
  if (!cont) return;
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    _achList = _achGame === "his" ? await API.achievements.list("his") : [];

    const newBtn = isPrivileged()
      ? `<button class="btn btn-primary" onclick="openAchievementEditor(null)">+ New achievement</button>`
      : "";

    const grid = _achList.length === 0
      ? `<div class="loader">No achievements yet${isPrivileged() ? " — create the first one." : "."}</div>`
      : `<div class="ach-grid">${_achList.map(a => `
          <div class="ach-card" onclick="showAchievementDetail(${a.id})">
            ${achImg(a, "ach-card-img")}
            ${isPrivileged() ? `<button class="ach-card-edit" title="Edit name, description and image"
                 onclick="event.stopPropagation();openAchievementEditor(${a.id})">✏️</button>` : ""}
            <div class="ach-card-body">
              <div class="ach-card-code">${escHtml(a.code)}</div>
              <div class="ach-card-name">${escHtml(a.name)}</div>
              <div class="ach-card-count">${a.award_count} ${a.award_count === 1 ? "player" : "players"}</div>
            </div>
          </div>`).join("")}</div>`;

    cont.innerHTML = `
      <p style="color:var(--text-muted);margin-bottom:0.8rem">
        Community achievements for our games. Tap any badge to see who earned it.
      </p>
      <div class="game-tabs" style="margin-bottom:1rem">${achGameTabs()}</div>
      <div style="display:flex;justify-content:flex-end;margin-bottom:0.8rem">${newBtn}</div>
      ${grid}`;
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function closeAchievementModal() {}

async function showAchievementDetail(id, opts = {}) {
  _showDetailPage("page-achievement", `/achievements/${id}`, opts);
  el("achievement-modal-body").innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const a = await API.achievements.get(id);
    el("achievement-modal-title").textContent = `${a.code} · ${a.name}`;
    if (_isPageActive("page-achievement")) setPageTitle(a.name);

    const awardsHtml = a.awards.length === 0
      ? `<div class="loader" style="padding:1rem">No one has earned this yet.</div>`
      : `<div class="table-wrap"><table>
          <thead><tr><th>Player</th><th>Table</th><th>Date</th>${isPrivileged() ? "<th></th>" : ""}</tr></thead>
          <tbody>
            ${a.awards.map(aw => {
              const mesaLabel = aw.game_external_id ? escHtml(aw.game_external_id) : (aw.game_id ? `#${aw.game_id}` : "—");
              const mesaCell = aw.game_id
                ? `<a href="#" onclick="closeAchievementModal();showGameDetail(${aw.game_id});return false;">${mesaLabel}</a>`
                : "—";
              return `<tr>
                <td><a href="#" onclick="closeAchievementModal();showPlayerProfile(${aw.user_id});return false;">${flagImg(aw.country)} ${escHtml(aw.user_name)}</a></td>
                <td>${mesaCell}</td>
                <td>${aw.awarded_date ? formatDate(aw.awarded_date) : "—"}</td>
                ${isPrivileged() ? `<td style="text-align:right"><button class="btn btn-ghost btn-sm" title="Revoke" onclick="revokeAward(${aw.id}, ${a.id})">✕</button></td>` : ""}
              </tr>`;
            }).join("")}
          </tbody>
        </table></div>`;

    // Editing sits next to the title, not at the foot of the modal: buried under
    // a long "Earned by" table it read as unavailable, and "Edit / image" made
    // it sound like an image-only action.
    const editRow = isPrivileged() ? `
      <div class="ach-admin-row" style="margin:0.8rem 0 0">
        <button class="btn btn-ghost btn-sm" onclick="openAchievementEditor(${a.id})">✏️ Edit name / description / image</button>
        <button class="btn btn-ghost btn-sm" style="color:var(--error)" onclick="deleteAchievement(${a.id})">Delete</button>
      </div>` : "";

    const adminTools = isPrivileged() ? `
      <div class="ach-admin-tools">
        <h4 style="margin:0 0 0.5rem">Grant to a player</h4>
        <div id="ach-grant-alert"></div>
        <div class="form-group">
          <label>Player</label>
          <select id="ach-grant-player" onchange="achLoadPlayerGames(${a.id})">
            <option value="">— Select player —</option>
          </select>
        </div>
        <div class="form-group">
          <label>Table (a game the player took part in)</label>
          <select id="ach-grant-game" onchange="achSyncGrantDate()" disabled>
            <option value="">— Select a player first —</option>
          </select>
        </div>
        <div class="form-group">
          <label>Date achieved</label>
          <input type="date" id="ach-grant-date" max="${new Date().toISOString().split("T")[0]}">
        </div>
        <button class="btn btn-primary" onclick="submitGrant(${a.id})">Grant achievement</button>
      </div>` : "";

    el("achievement-modal-body").innerHTML = `
      <div class="ach-detail-head">
        ${achImg(a, "ach-detail-img")}
        <div>
          <div class="ach-detail-code">${escHtml(a.code)} <span class="game-type-badge">${a.game_type.toUpperCase()}</span></div>
          <div class="ach-detail-name">${escHtml(a.name)}</div>
          ${a.description ? `<p class="ach-detail-desc">${escHtml(a.description)}</p>` : ""}
        </div>
      </div>
      ${editRow}
      <h4 style="margin:1rem 0 0.5rem">Earned by (${a.award_count})</h4>
      ${awardsHtml}
      ${adminTools}`;

    if (isPrivileged()) await _achFillPlayerSelect();
  } catch (err) {
    el("achievement-modal-body").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function _achFillPlayerSelect() {
  const sel = el("ach-grant-player");
  if (!sel) return;
  let players = communityPlayers;
  if (!players || !players.length) {
    try { players = communityPlayers = await API.users.community(); } catch { players = []; }
  }
  const sorted = [...players].sort((a, b) => a.name.localeCompare(b.name));
  sel.innerHTML = `<option value="">— Select player —</option>` +
    sorted.map(p => `<option value="${p.id}">${escHtml(p.name)}</option>`).join("");
}

async function achLoadPlayerGames(achId) {
  const userId = parseInt(el("ach-grant-player").value, 10);
  const gameSel = el("ach-grant-game");
  el("ach-grant-date").value = "";
  if (!userId) {
    gameSel.disabled = true;
    gameSel.innerHTML = `<option value="">— Select a player first —</option>`;
    return;
  }
  gameSel.disabled = true;
  gameSel.innerHTML = `<option value="">Loading tables…</option>`;
  try {
    _achGrantGames = await API.games.list(0, 500, _achGame, userId);
    if (!_achGrantGames.length) {
      gameSel.innerHTML = `<option value="">No ${_achGame.toUpperCase()} tables for this player</option>`;
      return;
    }
    gameSel.innerHTML = `<option value="">— Select table —</option>` +
      _achGrantGames.map(g => {
        const label = g.external_id ? g.external_id : `#${g.id}`;
        const when  = g.completed_at || g.created_at;
        return `<option value="${g.id}">${escHtml(label)} — ${formatDate(when)}</option>`;
      }).join("");
    gameSel.disabled = false;
  } catch (err) {
    gameSel.innerHTML = `<option value="">${escHtml(err.message)}</option>`;
  }
}

function achSyncGrantDate() {
  const gid = parseInt(el("ach-grant-game").value, 10);
  const g = _achGrantGames.find(x => x.id === gid);
  if (g) {
    const when = g.completed_at || g.created_at;
    if (when) el("ach-grant-date").value = when.split("T")[0];
  }
}

async function submitGrant(achId) {
  const userId = parseInt(el("ach-grant-player").value, 10);
  const gameId = parseInt(el("ach-grant-game").value, 10);
  const dateVal = el("ach-grant-date").value;
  if (!userId)  { showAlert("ach-grant-alert", "Select a player.");  return; }
  if (!gameId)  { showAlert("ach-grant-alert", "Select a table where the player took part.");  return; }
  try {
    await API.achievements.grant(achId, {
      user_id: userId, game_id: gameId,
      awarded_date: dateVal || null,
    });
    await showAchievementDetail(achId);   // refresh modal
    loadAchievements();                   // refresh grid counts
  } catch (err) {
    showAlert("ach-grant-alert", err.message);
  }
}

async function revokeAward(awardId, achId) {
  if (!confirm("Revoke this achievement from the player?")) return;
  try {
    await API.achievements.revoke(awardId);
    await showAchievementDetail(achId);
    loadAchievements();
  } catch (err) {
    showAlert("ach-grant-alert", err.message);
  }
}

// ---- Catalogue editor (mod/admin) ----
function closeAchievementEditModal() { el("achievement-edit-modal-overlay").style.display = "none"; }

function openAchievementEditor(id) {
  const a = id ? _achList.find(x => x.id === id) : null;
  el("achievement-edit-modal-title").textContent = a ? `Edit ${a.code}` : "New achievement";
  // If editing and not in the cached list (e.g. opened from detail), fetch fresh
  const render = (ach) => {
    const imgBlock = id ? `
      <div class="form-group">
        <label>Image</label>
        <div class="ach-edit-img-row">
          ${ach && ach.has_image
            ? `<img src="${API.achievements.imageUrl(id)}${achImgVer(id)}" class="ach-edit-thumb" alt="">`
            : `<div class="ach-edit-thumb ach-placeholder"><span>🏅</span></div>`}
          <div>
            <input type="file" id="ach-edit-file" accept="image/png,image/jpeg,image/webp,image/gif">
            <button class="btn btn-ghost btn-sm" onclick="uploadAchievementImage(${id})">Upload image</button>
            <p style="color:var(--text-muted);font-size:0.8rem;margin-top:0.3rem">PNG/JPG/WebP/GIF, max 2 MB.</p>
          </div>
        </div>
      </div>` : `<p style="color:var(--text-muted);font-size:0.85rem">Save first, then you can upload an image.</p>`;

    el("achievement-edit-modal-body").innerHTML = `
      <div id="ach-edit-alert"></div>
      <div class="form-group">
        <label>Code</label>
        <input type="text" id="ach-edit-code" maxlength="20" value="${ach ? escHtml(ach.code) : ""}" placeholder="H001">
      </div>
      <div class="form-group">
        <label>Name</label>
        <input type="text" id="ach-edit-name" maxlength="120" value="${ach ? escHtml(ach.name) : ""}">
      </div>
      <div class="form-group">
        <label>Description</label>
        <textarea id="ach-edit-desc" rows="3">${ach ? escHtml(ach.description || "") : ""}</textarea>
      </div>
      ${imgBlock}
      <div style="display:flex;gap:0.8rem;margin-top:1rem">
        <button class="btn btn-primary" onclick="submitAchievementEditor(${id || "null"})">Save</button>
        <button class="btn btn-ghost" onclick="closeAchievementEditModal()">Cancel</button>
      </div>`;
  };

  el("achievement-edit-modal-overlay").style.display = "flex";
  if (id && !a) {
    API.achievements.get(id).then(render).catch(() => render(null));
  } else {
    render(a);
  }
}

async function submitAchievementEditor(id) {
  const code = el("ach-edit-code").value.trim();
  const name = el("ach-edit-name").value.trim();
  const description = el("ach-edit-desc").value;
  if (!code) { showAlert("ach-edit-alert", "Code is required."); return; }
  if (!name) { showAlert("ach-edit-alert", "Name is required."); return; }
  try {
    if (id) {
      await API.achievements.update(id, { code, name, description });
      // The grid patch caches descriptions; drop the cache or the card would
      // keep showing the text from before this edit.
      if (typeof achDescCacheReset === "function") achDescCacheReset();
    } else {
      const created = await API.achievements.create({ code, name, description, game_type: _achGame });
      id = created.id;
      if (typeof achDescCacheReset === "function") achDescCacheReset();
      // re-open editor in edit mode so the user can upload an image
      await loadAchievements();
      openAchievementEditor(id);
      return;
    }
    closeAchievementEditModal();
    loadAchievements();
    if (_isPageActive("page-achievement")) showAchievementDetail(id);
  } catch (err) {
    showAlert("ach-edit-alert", err.message);
  }
}

async function uploadAchievementImage(id) {
  const fileInput = el("ach-edit-file");
  const file = fileInput && fileInput.files[0];
  if (!file) { showAlert("ach-edit-alert", "Choose an image file first."); return; }
  try {
    await API.achievements.uploadImage(id, file);
    _achImgVersion[id] = Date.now();
    openAchievementEditor(id);      // re-render with new image
    loadAchievements();
    if (_isPageActive("page-achievement")) showAchievementDetail(id);
  } catch (err) {
    showAlert("ach-edit-alert", err.message);
  }
}

async function deleteAchievement(id) {
  const a = _achList.find(x => x.id === id);
  const label = a ? `${a.code} · ${a.name}` : `#${id}`;
  if (!confirm(`Delete achievement ${label}? This also removes it from every player who earned it. This cannot be undone.`)) return;
  try {
    await API.achievements.delete(id);
    if (_isPageActive("page-achievement")) navigate("page-achievements", { replace: true });
    else loadAchievements();
  } catch (err) {
    alert(err.message);
  }
}

// Renders a player's earned achievements as a row of badges (used in the profile modal).
function renderProfileAchievements(entries) {
  if (!entries || !entries.length) return "";
  return `
    <h3 style="margin:1.2rem 0 0.6rem">Achievements (${entries.length})</h3>
    <div class="ach-profile-row">
      ${entries.map(e => {
        const imgSrc = e.has_image ? `${API.achievements.imageUrl(e.achievement_id)}${achImgVer(e.achievement_id)}` : "";
        const badge = e.has_image
          ? `<img src="${imgSrc}" class="ach-profile-img" alt="${escHtml(e.name)}">`
          : `<div class="ach-profile-img ach-placeholder"><span>🏅</span></div>`;
        return `<div class="ach-profile-item" title="${escHtml(e.name)}" onclick="closeProfileModal();showAchievementDetail(${e.achievement_id})">
          ${badge}
          <div class="ach-profile-name">${escHtml(e.name)}</div>
        </div>`;
      }).join("")}
    </div>`;
}

// ---- Games list ----
async function loadGames() {
  const cont = el("games-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const primaryUserId = gamesPlayerFilter.length > 0 ? gamesPlayerFilter[0].id : null;
    const tid = currentTournamentFilter?.id || null;
    if (primaryUserId || tid) {
      allGames = await API.games.list(0, 2000, tid ? null : currentGame, primaryUserId, tid);
    } else {
      // Fetch completed games (filtered by game type) + ALL in_progress games (no type filter)
      // so lobby games like F001/F002 are never excluded by the active tab
      const [completedGames, inProgressGames] = await Promise.all([
        API.games.list(0, 200, currentGame, null, null, "completed"),
        API.games.list(0, 500, null, null, null, "in_progress"),
      ]);
      const seen = new Set(completedGames.map(g => g.id));
      allGames = [...completedGames, ...inProgressGames.filter(g => !seen.has(g.id))];
    }
    // Load current ratings for the "skilled tables" filter (per game type present)
    const gameTypes = [...new Set(allGames.map(g => g.game_type))];
    await Promise.all(gameTypes.map(_ensureRatings));
    renderGamesPage();
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// Fetch and cache the CURRENT rating of every ranked player for a game type.
// Used by the "skilled tables" filter — players with no completed games of that
// type are absent from the ranking and treated as the default 5000 rating.
async function _ensureRatings(gt) {
  if (_ratingsByGame[gt]) return;
  const field = GAME_CONFIG[gt]?.eloField || "elo_rating";
  try {
    const users = await API.users.ranking(gt);
    const map = {};
    for (const u of users) map[u.id] = u[field];
    _ratingsByGame[gt] = map;
  } catch {
    _ratingsByGame[gt] = {};
  }
}

// A game is a "skilled table" when every player's CURRENT rating exceeds the threshold.
function _isSkilledGame(g) {
  if (!g.players || g.players.length === 0) return false;
  const map = _ratingsByGame[g.game_type] || {};
  return g.players.every(p => (map[p.user_id] ?? 5000) > gamesSkilledMinRating);
}

// Collect unique players from current allGames for the player filter dropdown
function _gamesUniquePlayers() {
  const seen = new Set();
  const out = [];
  for (const g of allGames) {
    for (const p of g.players) {
      if (!seen.has(p.user_id)) { seen.add(p.user_id); out.push({id: p.user_id, name: p.name}); }
    }
  }
  return out.sort((a, b) => a.name.localeCompare(b.name));
}

function addPlayerFilter(userId, name) {
  const uid = parseInt(userId);
  if (!uid || gamesPlayerFilter.length >= 6) return;
  if (gamesPlayerFilter.some(p => p.id === uid)) return;
  gamesPlayerFilter.push({id: uid, name});
  loadGames();  // re-fetch server-side filtered by primary player
}

function removePlayerFilter(userId) {
  gamesPlayerFilter = gamesPlayerFilter.filter(p => p.id !== parseInt(userId));
  loadGames();  // re-fetch with updated primary player (or all games if empty)
}

function renderGamesPage() {
  const cont = el("games-content");
  const cfg  = GAME_CONFIG[currentGame];
  let filtered = allGames.filter(g => {
    // Filter by active game-type tab (skip when tournament filter is active — that already scopes it)
    if (!currentTournamentFilter && g.game_type !== currentGame) return false;
    if (gamesStatusFilter && g.status !== gamesStatusFilter) return false;
    if (gamesFactionFilter && g.winning_faction !== gamesFactionFilter) return false;
    if (gamesVictoryFilter && g.victory_type !== gamesVictoryFilter) return false;
    if (gamesTurnFilter && String(g.turn_ended) !== gamesTurnFilter) return false;
    if (gamesPlayerFilter.length > 0) {
      if (!gamesPlayerFilter.every(fp => g.players.some(p => p.user_id === fp.id))) return false;
    }
    if (gamesSkilledFilter && !_isSkilledGame(g)) return false;
    return true;
  });
  if (gamesSortOrder === "oldest") {
    filtered = [...filtered].sort((a, b) => new Date(a.completed_at ?? a.created_at) - new Date(b.completed_at ?? b.created_at));
  } else {
    filtered = [...filtered].sort((a, b) => new Date(b.completed_at ?? b.created_at) - new Date(a.completed_at ?? a.created_at));
  }

  // Pagination
  const totalPages = Math.max(1, Math.ceil(filtered.length / GAMES_PAGE_SIZE));
  if (gamesPage > totalPages) gamesPage = totalPages;
  const pageSlice = filtered.slice((gamesPage - 1) * GAMES_PAGE_SIZE, gamesPage * GAMES_PAGE_SIZE);

  const uniquePlayers = _gamesUniquePlayers();
  const chipsHtml = gamesPlayerFilter.map(p =>
    `<span class="player-chip">${escHtml(p.name)}<span class="chip-remove" onclick="removePlayerFilter(${p.id})">×</span></span>`
  ).join("");
  const playerSelectOpts = uniquePlayers
    .filter(p => !gamesPlayerFilter.some(fp => fp.id === p.id))
    .map(p => `<option value="${p.id}">${escHtml(p.name)}</option>`).join("");

  const maxTurnForFilter = GAME_CONFIG[currentGame]?.maxTurn || 9;

  const tableHtml = filtered.length === 0
    ? `<div class="loader">No games match the selected filters.</div>`
    : `<div class="table-wrap"><table>
        <thead><tr><th>ID</th><th>Date</th><th>Winning faction</th><th>Winner</th><th>Turn</th><th>Result</th><th>Tournament</th></tr></thead>
        <tbody>
          ${pageSlice.map(g => {
            const winnerPlayer = g.players.find(p => p.final_position === 1);
            const isPrivileged = currentUser && (currentUser.role === "admin" || currentUser.role === "moderator");
            const canReport = currentUser && g.status === "in_progress" &&
              (isPrivileged || g.table_moderator_id === currentUser.id || g.players.some(p => p.user_id === currentUser.id));
            return `<tr class="clickable" onclick="showGameDetail(${g.id})" style="cursor:pointer">
              <td style="font-size:0.8rem;color:var(--text-muted)">${g.external_id ? escHtml(g.external_id) : `#${g.id}`}</td>
              <td>${formatDate(g.completed_at ?? g.created_at)}</td>
              <td>${g.winning_faction ? factionBadge(g.winning_faction, g.game_type)
                : canReport ? `<button class="btn btn-primary btn-sm" onclick="event.stopPropagation();openReportResult(${g.id})">Report result</button>`
                : g.status === "in_progress" ? '<span style="color:var(--text-muted)">In progress</span>' : "—"}</td>
              <td>${winnerPlayer ? `${winnerPlayer.country ? flagLgImg(winnerPlayer.country) + " " : ""}<strong>${escHtml(winnerPlayer.name)}</strong>` : "—"}</td>
              <td>${g.turn_ended != null ? `T${g.turn_ended}` : "—"}</td>
              <td style="font-size:0.85rem">${g.victory_type ? (VICTORY_LABEL[g.victory_type] || g.victory_type) : "—"}</td>
              <td>${g.tournament_name ? escHtml(g.tournament_name) : '<span style="color:var(--text-muted)">Friendly</span>'}</td>
            </tr>`;
          }).join("")}
        </tbody>
      </table></div>
      ${totalPages > 1 ? `
      <div class="games-pagination">
        <button class="btn btn-ghost" onclick="gamesPage--; renderGamesPage()" ${gamesPage <= 1 ? "disabled" : ""}>← Prev</button>
        <span style="color:var(--text-muted);font-size:0.9rem">Page ${gamesPage} of ${totalPages} &nbsp;·&nbsp; ${filtered.length} games</span>
        <button class="btn btn-ghost" onclick="gamesPage++; renderGamesPage()" ${gamesPage >= totalPages ? "disabled" : ""}>Next →</button>
      </div>` : `<div style="font-size:0.82rem;color:var(--text-muted);margin-top:0.5rem;text-align:right">${filtered.length} games</div>`}`;

  const tournBanner = currentTournamentFilter
    ? `<div style="display:flex;align-items:center;gap:0.7rem;margin-bottom:0.8rem;padding:0.5rem 0.8rem;background:var(--bg-card);border:1px solid var(--gold-dark);border-radius:var(--radius);font-size:0.9rem">
        <strong style="color:var(--gold-light)">🏆 ${escHtml(currentTournamentFilter.name)}</strong>
        <button class="btn btn-ghost btn-sm" style="font-size:0.8rem;padding:0.15rem 0.5rem" onclick="currentTournamentFilter=null;loadGames()">✕ Clear filter</button>
       </div>`
    : "";

  cont.innerHTML = `
    ${currentTournamentFilter ? "" : `<div class="game-tabs" style="margin-bottom:0.8rem">${gameTabs("switchGamesGame")}</div>`}
    ${tournBanner}
    <div class="games-filters">
      <select onchange="gamesStatusFilter=this.value; gamesPage=1; renderGamesPage()">
        <option value="" ${!gamesStatusFilter ? "selected" : ""}>All statuses</option>
        <option value="in_progress" ${gamesStatusFilter==="in_progress" ? "selected" : ""}>In progress</option>
        <option value="completed" ${gamesStatusFilter==="completed" ? "selected" : ""}>Completed</option>
      </select>
      <select onchange="gamesFactionFilter=this.value; gamesPage=1; renderGamesPage()">
        <option value="" ${!gamesFactionFilter ? "selected" : ""}>All winning powers</option>
        ${cfg.factions.map(f => `<option value="${f}" ${gamesFactionFilter===f ? "selected" : ""}>${cfg.factionNames[f]}</option>`).join("")}
      </select>
      <select onchange="gamesVictoryFilter=this.value; gamesPage=1; renderGamesPage()">
        <option value="" ${!gamesVictoryFilter ? "selected" : ""}>All victory types</option>
        ${victoryFilterOptsForGame(currentGame, gamesVictoryFilter)}
      </select>
      <select onchange="gamesTurnFilter=this.value; gamesPage=1; renderGamesPage()">
        <option value="" ${!gamesTurnFilter ? "selected" : ""}>All turns</option>
        ${Array.from({length: maxTurnForFilter}, (_,i) => i+1).map(t => `<option value="${t}" ${gamesTurnFilter===String(t) ? "selected" : ""}>Turn ${t}</option>`).join("")}
      </select>
      <select onchange="gamesSortOrder=this.value; gamesPage=1; renderGamesPage()">
        <option value="newest" ${gamesSortOrder==="newest" ? "selected" : ""}>Newest first</option>
        <option value="oldest" ${gamesSortOrder==="oldest" ? "selected" : ""}>Oldest first</option>
      </select>
      <label class="skilled-filter" title="Only show games where every player's current rating is above the threshold">
        <input type="checkbox" ${gamesSkilledFilter ? "checked" : ""} onchange="toggleSkilledFilter(this.checked)">
        Skilled tables
        <input type="number" step="100" value="${gamesSkilledMinRating}"
          ${gamesSkilledFilter ? "" : "disabled"}
          onchange="setSkilledMinRating(this.value)"
          title="Minimum current rating every player must exceed">
      </label>
    </div>
    <div class="games-player-filter">
      <select onchange="addPlayerFilter(this.value, this.options[this.selectedIndex].text); this.value=''" ${uniquePlayers.length === 0 ? "disabled" : ""}>
        <option value="">+ Filter by player…</option>
        ${playerSelectOpts}
      </select>
      <div class="player-chips-row">${chipsHtml}</div>
    </div>
    ${tableHtml}`;
}

function toggleSkilledFilter(on) {
  gamesSkilledFilter = on;
  gamesPage = 1;
  renderGamesPage();
}

function setSkilledMinRating(v) {
  const n = parseInt(v, 10);
  gamesSkilledMinRating = Number.isNaN(n) ? 5000 : n;
  gamesPage = 1;
  renderGamesPage();
}

function switchGamesGame(game) {
  currentGame = game;
  gamesFactionFilter = "";
  gamesVictoryFilter = "";
  gamesTurnFilter = "";
  gamesPlayerFilter = [];
  gamesPage = 1;
  currentTournamentFilter = null;
  loadGames();
}

// ---- New game ----
async function loadNewGame() {
  const cont = el("new-game-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading players...</div>`;
  try {
    [allUsers, allTournaments] = await Promise.all([API.users.listAll(), API.tournaments.list()]);
    newGameType = currentGame;  // default to current game context
    renderNewGameForm();
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function onNewGameTypeChange() {
  newGameType = el("new-game-type-select").value;
  renderNewGameForm();
}

function renderNewGameForm() {
  const cfg = GAME_CONFIG[newGameType];

  // Build user options sorted alphabetically
  const userOptions = allUsers
    .sort((a, b) => a.display_name.localeCompare(b.display_name))
    .map(u => {
      const elo = Math.round(u[cfg.eloField] || 5000);
      return `<option value="${u.id}">${escHtml(u.display_name)} (${cfg.shortName} rating: ${elo})</option>`;
    }).join("");

  // Filter tournaments compatible with this game type
  const activeTournaments = allTournaments.filter(
    t => t.status === "in_progress" && (t.game_type === newGameType || t.game_type === "multigame")
  );
  const tournamentOptions = activeTournaments.length === 0
    ? ""
    : activeTournaments.map(t => `<option value="${t.id}">${escHtml(t.name)}</option>`).join("");

  const playerSlots = cfg.factions.map((faction, i) => `
    <div class="player-slot">
      <div class="player-slot-title">${factionBadge(faction, newGameType)}</div>
      <select id="slot-user-${i}" required>
        <option value="">— Select player —</option>
        ${userOptions}
      </select>
    </div>`).join("");

  el("new-game-content").innerHTML = `
    <div id="new-game-alert"></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.8rem;margin-bottom:1rem">
      <div class="form-group" style="margin-bottom:0">
        <label>Game</label>
        <select id="new-game-type-select" onchange="onNewGameTypeChange()">
          ${Object.entries(GAME_CONFIG).map(([key, c]) =>
            `<option value="${key}" ${newGameType === key ? "selected" : ""}>${c.name} (${c.shortName})</option>`
          ).join("")}
        </select>
      </div>
      <div class="form-group" style="margin-bottom:0">
        <label>Tournament (optional)</label>
        <select id="game-tournament">
          <option value="">Friendly game</option>
          ${tournamentOptions}
        </select>
      </div>
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.8rem;margin-bottom:1rem">
      <div class="form-group" style="margin-bottom:0">
        <label>Game code</label>
        <input id="game-ext-id" placeholder='e.g. "Table 109" or "L045"' maxlength="40" required>
      </div>
      <div class="form-group" style="margin-bottom:0">
        <label>Stage <span style="color:var(--text-muted);font-size:0.8rem">(tournament round or group)</span></label>
        <input id="game-stage" list="stage-suggestions" placeholder='e.g. "Round 1a", "Group 2", "Final"' maxlength="40">
        ${_stageDatalist()}
      </div>
    </div>
    <p style="margin-bottom:1rem;color:var(--text-muted)">Assign a player to each faction.</p>
    <div class="players-grid">${playerSlots}</div>
    <div class="form-group" style="margin-top:1rem">
      <label>Table moderator <span style="color:var(--text-muted);font-size:0.8rem">(optional — a 7th person who moderates but doesn't play)</span></label>
      <select id="game-table-mod">
        <option value="">— None —</option>
        ${userOptions}
      </select>
    </div>
    <div class="form-group">
      <label>Notes (optional)</label>
      <textarea id="game-notes" rows="4" readonly onfocus="this.removeAttribute('readonly')" placeholder='e.g. "Async game", "Live session on June 19 at 15:00 London", "Newbie-friendly, 2+ moves/day"'></textarea>
    </div>
    <button class="btn btn-primary" onclick="submitNewGame()">Register game</button>`;
}

function _stageDatalist() {
  const names = ["Round 1a", "Round 1b", "Round 2a", "Round 2b", "Round 3a", "Round 3b", "Round 1", "Round 2", "Round 3",
    "Group 1", "Group 2", "Group 3", "Group 4", "Group 5", "Group 6", "Group 7", "Play-In", "Semifinals A", "Semifinals B", "Final"];
  return `<datalist id="stage-suggestions">${names.map(n => `<option value="${n}">`).join("")}</datalist>`;
}

async function submitNewGame() {
  clearAlert("new-game-alert");
  const cfg = GAME_CONFIG[newGameType];
  const players = cfg.factions.map((faction, i) => ({
    user_id: parseInt(el(`slot-user-${i}`).value),
    faction,
  }));
  if (players.some(p => isNaN(p.user_id))) {
    showAlert("new-game-alert", "You must assign a player to every faction."); return;
  }
  if (new Set(players.map(p => p.user_id)).size !== cfg.playerCount) {
    showAlert("new-game-alert", "Each player can only control one faction — no duplicates."); return;
  }
  const extId = el("game-ext-id").value.trim();
  if (!extId) { showAlert("new-game-alert", "Game code is required."); return; }
  const tournamentId = el("game-tournament").value ? parseInt(el("game-tournament").value) : null;
  const tmId = el("game-table-mod")?.value ? parseInt(el("game-table-mod").value) : null;
  try {
    const game = await API.games.create({
      game_type: newGameType,
      players,
      tournament_id: tournamentId,
      external_id: extId,
      stage: el("game-stage")?.value.trim() || null,
      notes: el("game-notes").value || null,
      table_moderator_id: tmId || null,
    });
    showAlert("new-game-alert", `Game #${game.id} registered successfully.`, "success");
    setTimeout(() => navigate("page-games"), 1200);
  } catch (err) {
    showAlert("new-game-alert", err.message);
  }
}

// ---- Report result modal ----
let reportingGameId = null;
let reportingGame = null;
let isEditMode = false;

async function openReportResult(gameId) {
  reportingGameId = gameId;
  isEditMode = false;
  try {
    reportingGame = await API.games.get(gameId);
    renderReportModal();
    el("report-modal-overlay").style.display = "flex";
  } catch (err) { alert("Error loading game: " + err.message); }
}

async function openEditResult(gameId) {
  reportingGameId = gameId;
  isEditMode = true;
  try {
    reportingGame = await API.games.get(gameId);
    renderReportModal();
    el("report-modal-overlay").style.display = "flex";
  } catch (err) { alert("Error loading game: " + err.message); }
}

function renderReportModal() {
  const g = reportingGame;
  const gt  = g.game_type || "his";
  const cfg = GAME_CONFIG[gt] || GAME_CONFIG.his;
  const n   = cfg.playerCount;

  el("report-modal-title").textContent = isEditMode
    ? `Edit result – Game #${g.id} (${cfg.shortName})`
    : `Report result – Game #${g.id} (${cfg.shortName})`;

  const playerOpts = g.players.map(p =>
    `<option value="${p.user_id}">${(cfg.factionNames[p.faction] || p.faction)} – ${escHtml(p.name)}</option>`
  ).join("");

  const posRows = Array.from({length: n}, (_, idx) => idx + 1).map(pos => `
    <tr>
      <td style="text-align:center"><strong>${pos}<sup>${ordinal(pos)}</sup></strong></td>
      <td>
        <select id="pos-player-${pos}" style="font-size:0.88rem">
          <option value="">— Select —</option>
          ${playerOpts}
        </select>
      </td>
      <td><input type="number" id="pos-vp-${pos}" min="0" max="99" step="1" placeholder="VP" required style="width:64px"></td>
    </tr>`).join("");

  const turnOpts = turnOptsForGame(gt);
  const victoryOpts = victoryOptsForGame(gt);

  el("report-modal-body").innerHTML = `
    <div id="report-alert"></div>
    <div class="report-meta-grid">
      <div class="form-group">
        <label>Turn ended</label>
        <select id="report-turn">${turnOpts}</select>
      </div>
      <div class="form-group">
        <label>Victory type</label>
        <select id="report-victory-type" onchange="onVictoryTypeChange()">${victoryOpts}</select>
      </div>
    </div>
    <label style="display:block;color:var(--gold-light);font-size:0.9rem;margin-bottom:0.5rem">
      Final standings &nbsp;<small style="color:var(--text-muted)">(1st = winner · VPs optional)</small>
    </label>
    <div class="table-wrap" style="margin-bottom:1rem">
      <table>
        <thead><tr><th style="width:3.5rem;text-align:center">Pos.</th><th>Player / Faction</th><th style="width:4.5rem">VP</th></tr></thead>
        <tbody>${posRows}</tbody>
      </table>
    </div>
    <div class="form-group">
      <label>Notes (optional)</label>
      <textarea id="report-notes" rows="2"></textarea>
    </div>`;

  // Pre-fill existing values when editing
  if (isEditMode) {
    g.players.forEach(p => {
      if (p.final_position == null) return;
      const sel = el(`pos-player-${p.final_position}`);
      if (sel) sel.value = p.user_id;
      if (p.victory_points != null) {
        const vp = el(`pos-vp-${p.final_position}`);
        if (vp) vp.value = p.victory_points;
      }
    });
    if (g.turn_ended)   el("report-turn").value = g.turn_ended;
    if (g.victory_type) { el("report-victory-type").value = g.victory_type; onVictoryTypeChange(); }
    if (g.notes)        el("report-notes").value = g.notes;
  }
}

function onVictoryTypeChange() {
  const type = el("report-victory-type").value;
  const turnSel = el("report-turn");
  const gt = reportingGame?.game_type || "his";
  const maxTurn = GAME_CONFIG[gt]?.maxTurn || 9;
  if (type === "time_limit") {
    turnSel.value = String(maxTurn);
    turnSel.disabled = true;
  } else {
    turnSel.disabled = false;
    if (type === "domination" && parseInt(turnSel.value) < 4) turnSel.value = "4";
  }
}

async function submitReport() {
  clearAlert("report-alert");
  const turn = parseInt(el("report-turn").value);
  const victoryType = el("report-victory-type").value;
  const gt  = reportingGame?.game_type || "his";
  const cfg = GAME_CONFIG[gt] || GAME_CONFIG.his;
  const n   = cfg.playerCount;

  // Client-side validation
  if (victoryType === "domination" && turn < 4) {
    showAlert("report-alert", "Domination victory requires turn 4 or later."); return;
  }
  const maxTurn = GAME_CONFIG[gt]?.maxTurn || 9;
  if (victoryType === "time_limit" && turn !== maxTurn) {
    showAlert("report-alert", `Time Limit victory can only occur on turn ${maxTurn}.`); return;
  }

  const player_results = [];
  const usedIds = new Set();
  const vps = {};
  for (let pos = 1; pos <= n; pos++) {
    const val = el(`pos-player-${pos}`).value;
    if (!val) { showAlert("report-alert", `Position ${pos} has no player assigned.`); return; }
    const userId = parseInt(val);
    if (usedIds.has(userId)) { showAlert("report-alert", "Each player can only appear once."); return; }
    usedIds.add(userId);
    const vpVal = el(`pos-vp-${pos}`).value;
    if (vpVal === "") { showAlert("report-alert", `Enter VP for position ${pos}.`); return; }
    vps[pos] = parseInt(vpVal);
    if (vps[pos] > 99) { showAlert("report-alert", `VP for position ${pos} is too high.`); return; }
    player_results.push({ user_id: userId, final_position: pos, victory_points: vps[pos] });
  }

  // VP validations
  const ORD = ["1st","2nd","3rd","4th","5th","6th"];
  // Victory types where 1st place must have >= VP than 2nd
  const vpRankedTypes = ["standard", "domination", "time_limit"];

  // Standard: minimum VP threshold (TM: 48, all others: 25)
  if (victoryType === "standard") {
    const minVP = gt === "tm" ? 48 : 25;
    if (vps[1] != null && vps[1] < minVP) {
      showAlert("report-alert", `Standard victory: winner must have ≥${minVP} VP.`); return;
    }
  }

  // Domination: winner must lead 2nd by a margin (TM: 7, all others: 5)
  if (victoryType === "domination" && vps[1] != null && vps[2] != null) {
    const minGap = gt === "tm" ? 7 : 5;
    if ((vps[1] - vps[2]) < minGap) {
      showAlert("report-alert", `Domination victory: winner must lead 2nd place by ≥${minGap} VP.`); return;
    }
  }

  // VP ordering:
  // - 1st vs 2nd: only applies for standard/domination/time_limit (not military/religious/catholic_rebellion)
  // - 2nd and below: always non-increasing (2nd >= 3rd >= 4th…)
  for (let pos = 1; pos < n; pos++) {
    if (vps[pos] == null || vps[pos + 1] == null) continue;
    if (pos === 1 && !vpRankedTypes.includes(victoryType)) continue;
    if (vps[pos] < vps[pos + 1]) {
      showAlert("report-alert", `${ORD[pos-1]} place cannot have fewer VP than ${ORD[pos]} place.`); return;
    }
  }

  const payload = { player_results, turn_ended: turn, victory_type: victoryType, notes: el("report-notes").value || null };
  try {
    if (isEditMode) {
      await API.games.editResult(reportingGameId, payload);
    } else {
      await API.games.reportResult(reportingGameId, payload);
    }
    closeReportModal();
    navigate("page-games");
    if (currentUser) refreshNavIndicators();
  } catch (err) { showAlert("report-alert", err.message); }
}
function closeReportModal() {
  el("report-modal-overlay").style.display = "none";
  reportingGameId = null; reportingGame = null; isEditMode = false;
}

// ---- Game detail modal ----
async function showGameDetail(gameId, opts = {}) {
  _showDetailPage("page-game", `/games/${gameId}`, opts);
  el("detail-modal-body").innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const isAdmin = currentUser?.role === "admin";
    const [g, allUsers] = await Promise.all([
      API.games.get(gameId),
      isAdmin ? API.users.listAll() : Promise.resolve([]),
    ]);
    const idLabel = g.external_id ? `${escHtml(g.external_id)} <span style="color:var(--text-muted);font-size:0.8em">(#${g.id})</span>` : `#${g.id}`;
    el("detail-modal-title").innerHTML = `Game ${idLabel}`;
    if (_isPageActive("page-game")) setPageTitle(`Game ${g.external_id || "#" + g.id}`);
    const isPrivilegedUser = currentUser?.role === "admin" || currentUser?.role === "moderator";
    const canEditResult = isPrivilegedUser && g.status === "completed";
    const canSubstitute = currentUser?.role === "admin" && g.status === "in_progress";
    const canReport = currentUser && g.status === "in_progress" &&
      (isPrivilegedUser || g.table_moderator_id === currentUser.id || g.players.some(p => p.user_id === currentUser.id));
    const reportHtml = g.status !== "in_progress" ? "" : `
      <div class="report-callout${canReport ? "" : " is-quiet"}">
        <div><strong>This game is in progress.</strong>
          <span>${canReport ? "When it ends, report the final result here." : "Its result has not been reported yet."}</span></div>
        ${canReport ? `<button class="btn btn-primary" onclick="openReportResult(${g.id})">Report result</button>` : ""}
      </div>`;

    // Substitution history section
    const subsHtml = g.substitutions && g.substitutions.length > 0
      ? `<div style="margin-top:0.9rem">
           <strong style="font-size:0.9rem">Substitutions</strong>
           <div class="table-wrap" style="margin-top:0.4rem"><table>
             <thead><tr><th>#</th><th>Faction</th><th>Out</th><th>In</th><th>When</th>${isPrivilegedUser ? "<th></th>" : ""}</tr></thead>
             <tbody>
               ${g.substitutions.map(s => `<tr>
                 <td>${s.seq}</td>
                 <td>${factionBadge(s.faction, g.game_type)}</td>
                 <td>${escHtml(s.out_user_name)}</td>
                 <td>${escHtml(s.in_user_name)}</td>
                 <td style="font-size:0.8rem;color:var(--text-muted)">${formatDate(s.created_at)}</td>
                 ${isPrivilegedUser ? `<td><button class="btn btn-ghost" style="padding:0.1rem 0.4rem;font-size:0.75rem;color:#e74c3c" onclick="removeSubstitution(${g.id},${s.id})">✕</button></td>` : ""}
               </tr>`).join("")}
             </tbody>
           </table></div>
         </div>`
      : "";

    // Add-substitution form (for in-progress games, privileged users only)
    const eligibleUsers = allUsers
      .sort((a, b) => a.display_name.localeCompare(b.display_name));
    const cfg = GAME_CONFIG[g.game_type] || GAME_CONFIG["his"];
    const factionOpts = cfg.factions
      .map(f => `<option value="${f}">${f}</option>`)
      .join("");
    const userOpts = eligibleUsers
      .map(u => `<option value="${u.id}">${escHtml(u.display_name)}</option>`)
      .join("");
    const addSubHtml = canSubstitute ? `
      <div style="margin-top:1rem;padding:0.8rem;background:var(--bg-card);border-radius:6px;border:1px solid var(--border)">
        <strong style="font-size:0.9rem">Record substitution</strong>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.5rem;margin-top:0.5rem">
          <div class="form-group" style="margin:0">
            <label style="font-size:0.8rem">Faction</label>
            <select id="sub-faction-${g.id}">${factionOpts}</select>
          </div>
          <div class="form-group" style="margin:0">
            <label style="font-size:0.8rem">New player</label>
            <select id="sub-user-${g.id}">
              <option value="">— Select player —</option>
              ${userOpts}
            </select>
          </div>
        </div>
        <div id="sub-alert-${g.id}" style="margin-top:0.4rem"></div>
        <button class="btn btn-primary" style="margin-top:0.5rem;font-size:0.85rem" onclick="submitSubstitution(${g.id})">Add substitution</button>
      </div>` : "";

    el("detail-modal-body").innerHTML = `
      ${reportHtml}
      <div style="display:flex;flex-wrap:wrap;gap:0.5rem 1.2rem;align-items:center;margin-bottom:0.5rem">
        <span class="game-type-badge">${(GAME_CONFIG[g.game_type]?.shortName || g.game_type || "HIS").toUpperCase()}</span>
        ${g.tournament_name ? `<a href="#" class="clickable-link" onclick="closeDetailModal();viewTournamentDetail(${g.tournament_id});return false"><strong>${escHtml(g.tournament_name)}</strong></a>` : `<span style="color:var(--text-muted)">Friendly</span>`}
        <span style="color:var(--text-muted)">${formatDate(g.completed_at ?? g.created_at)}</span>
        ${g.turn_ended ? `<span style="color:var(--text-muted)">Turn ${g.turn_ended}</span>` : ""}
        ${g.victory_type ? `<span style="color:var(--text-muted)">${VICTORY_LABEL[g.victory_type] || g.victory_type}</span>` : ""}
      </div>
      ${g.table_moderator_name ? `<div style="margin-bottom:0.5rem;font-size:0.9rem;display:flex;align-items:center;gap:0.4rem"><span title="Table moderator" style="font-size:1rem">🛡</span><span>Table moderator: <strong>${escHtml(g.table_moderator_name)}</strong></span></div>` : ""}
      ${g.notes ? `<p style="font-style:italic;margin-bottom:0.8rem">${escHtml(g.notes)}</p>` : ""}
      <div class="table-wrap"><table>
        <thead><tr><th style="width:3rem">Pos.</th><th>Player</th><th>Faction</th><th>VP</th><th>Rating before</th><th>Rating after</th></tr></thead>
        <tbody>
          ${g.players.map(p => {
            const pos1 = p.final_position === 1;
            const posCell = p.final_position != null
              ? (pos1 ? `<strong style="color:var(--gold-light)">🥇</strong>` : `<strong>#${p.final_position}</strong>`)
              : "—";
            // If player was subbed IN and their faction didn't win, ELO belongs to original player
            const isNonWinningSub = (g.substitutions || []).some(
              s => s.in_user_id === p.user_id && s.faction === p.faction && p.faction !== g.winning_faction
            );
            const eloBefore = isNonWinningSub ? "—" : (p.elo_before != null ? Math.round(p.elo_before) : "—");
            const eloAfterStr = isNonWinningSub ? `<span style="color:var(--text-muted);font-size:0.8rem" title="ELO credited to original player">—</span>`
              : (p.elo_after != null ? Math.round(p.elo_after) + eloChange(p.elo_before, p.elo_after) : "—");
            return `<tr>
              <td style="text-align:center">${posCell}</td>
              <td>
                <span class="clickable-link" onclick="closeDetailModal();showPlayerProfile(${p.user_id})">
                  ${p.country ? flagLgImg(p.country) + " " : ""}${escHtml(p.name)}
                </span>
              </td>
              <td>${factionBadge(p.faction, g.game_type)}</td>
              <td>${p.victory_points != null ? p.victory_points : "—"}</td>
              <td>${eloBefore}</td>
              <td>${eloAfterStr}</td>
            </tr>`;
          }).join("")}
        </tbody>
      </table></div>
      ${subsHtml}
      ${addSubHtml}
      <div style="margin-top:0.9rem;font-size:0.82rem;color:var(--text-muted);display:flex;flex-direction:column;gap:0.2rem">
        ${g.reported_by_name ? `<span>Reported by <strong>${escHtml(g.reported_by_name)}</strong> · ${formatDate(g.reported_at)}</span>` : ""}
        ${g.edited_by_name   ? `<span>Edited by <strong>${escHtml(g.edited_by_name)}</strong> · ${formatDate(g.edited_at)}</span>` : ""}
      </div>
      ${isPrivilegedUser ? `
<div style="display:flex;gap:0.6rem;flex-wrap:wrap;margin-top:1rem">
  ${canEditResult ? `<button class="btn btn-ghost" onclick="closeDetailModal();openEditResult(${g.id})">✏️ Edit result</button>` : ""}
  ${canEditResult ? `<button class="btn btn-ghost" onclick="reopenGame(${g.id})">↩ Reopen game</button>` : ""}
  <button class="btn btn-ghost" onclick="openPatchGame(${g.id})">✏️ Edit details</button>
  <button class="btn btn-ghost" style="color:#e74c3c" onclick="deleteGame(${g.id}, '${g.external_id ? escHtml(g.external_id) : '#'+g.id}')">🗑 Delete game</button>
</div>` : ""}`;
  } catch (err) {
    el("detail-modal-body").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}
function closeDetailModal() {}

async function submitSubstitution(gameId) {
  const faction = el(`sub-faction-${gameId}`)?.value;
  const inUserId = parseInt(el(`sub-user-${gameId}`)?.value || "0");
  const alertEl = el(`sub-alert-${gameId}`);
  if (!faction) { if (alertEl) alertEl.innerHTML = `<div class="alert alert-error">Select a faction.</div>`; return; }
  if (!inUserId) { if (alertEl) alertEl.innerHTML = `<div class="alert alert-error">Select a player.</div>`; return; }
  if (alertEl) alertEl.innerHTML = "";
  try {
    await API.games.addSubstitution(gameId, { faction, in_user_id: inUserId });
    showGameDetail(gameId);
  } catch (err) {
    if (alertEl) alertEl.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function removeSubstitution(gameId, subId) {
  if (!confirm("Remove this substitution? The previous player will be restored as the active player for that faction.")) return;
  try {
    await API.games.removeSubstitution(gameId, subId);
    showGameDetail(gameId);
  } catch (err) { alert(err.message); }
}

async function reopenGame(gameId) {
  if (!confirm("Reopen this game? The result will be cancelled and it will return to In Progress.")) return;
  try {
    await API.games.reopen(gameId);
    showGameDetail(gameId);
  } catch (err) { alert(err.message); }
}

async function deleteGame(gameId, label) {
  if (!confirm(`Delete game ${label}? This cannot be undone.`)) return;
  if (!confirm("Second confirmation: all results and ratings for this game will be removed. Continue?")) return;
  try {
    await API.games.delete(gameId);
    if (_isPageActive("page-game")) navigate("page-games", { replace: true });
    else if (_isPageActive("page-games")) loadGames();
  } catch (err) { alert(err.message); }
}

let _patchGameId = null;
let _patchGameType = null;

async function openPatchGame(gameId) {
  _patchGameId = gameId;
  closeDetailModal();   // close the game detail modal so the edit form isn't buried behind it
  el("patch-game-alert").innerHTML = "";
  el("patch-game-body").innerHTML = `<div class="loader"><div class="spinner"></div> Loading…</div>`;
  el("patch-game-modal-overlay").style.display = "";
  try {
    const [g, users, tournaments] = await Promise.all([
      API.games.get(gameId),
      API.users.listAll(),
      API.tournaments.list(),
    ]);
    _patchGameType = g.game_type || "his";
    const cfg = GAME_CONFIG[_patchGameType];
    const eligible = users
      .sort((a, b) => a.display_name.localeCompare(b.display_name));
    const factionToUser = {};
    g.players.forEach(p => { factionToUser[p.faction] = p.user_id; });

    const playerSlots = cfg.factions.map(faction => {
      const cur = factionToUser[faction] || "";
      const opts = eligible.map(u => {
        const elo = Math.round(u[cfg.eloField] || 5000);
        return `<option value="${u.id}" ${u.id == cur ? "selected" : ""}>${escHtml(u.display_name)} (${elo})</option>`;
      }).join("");
      return `<div class="player-slot">
        <div class="player-slot-title">${factionBadge(faction, _patchGameType)}</div>
        <select id="patch-slot-${faction}">
          <option value="">— Select player —</option>
          ${opts}
        </select>
      </div>`;
    }).join("");

    const activeTournaments = tournaments.filter(
      t => t.status === "in_progress" && (t.game_type === _patchGameType || t.game_type === "multigame")
    );
    const tOpts = activeTournaments.map(t =>
      `<option value="${t.id}" ${g.tournament_id === t.id ? "selected" : ""}>${escHtml(t.name)}</option>`
    ).join("");

    const tmOpts = eligible.map(u =>
      `<option value="${u.id}" ${g.table_moderator_id === u.id ? "selected" : ""}>${escHtml(u.display_name)}</option>`
    ).join("");

    el("patch-modal-title").textContent = `Edit game ${g.external_id || "#" + g.id}`;
    el("patch-game-body").innerHTML = `
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.8rem;margin-bottom:0.8rem">
        <div class="form-group" style="margin:0">
          <label>External ID</label>
          <input id="patch-ext-id" value="${escHtml(g.external_id || "")}">
        </div>
        <div class="form-group" style="margin:0">
          <label>Tournament</label>
          <select id="patch-tournament">
            <option value="0" ${!g.tournament_id ? "selected" : ""}>Friendly game</option>
            ${tOpts}
          </select>
        </div>
        <div class="form-group" style="margin:0">
          <label>Stage</label>
          <input id="patch-stage" list="stage-suggestions" value="${escHtml(g.stage || "")}" placeholder='e.g. "Round 1a", "Group 2", "Final"' maxlength="40">
          ${_stageDatalist()}
        </div>
      </div>
      <div class="form-group">
        <label>Table moderator <span style="color:var(--text-muted);font-size:0.8rem">(optional 7th person, not a player)</span></label>
        <select id="patch-table-mod">
          <option value="0">— None —</option>
          ${tmOpts}
        </select>
      </div>
      <div class="form-group">
        <label>Players</label>
        <div class="players-grid">${playerSlots}</div>
      </div>
      <div class="form-group">
        <label>Notes</label>
        <textarea id="patch-notes" rows="2">${escHtml(g.notes || "")}</textarea>
      </div>`;
  } catch (err) {
    el("patch-game-body").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function closePatchModal() {
  el("patch-game-modal-overlay").style.display = "none";
}

async function submitPatchGame() {
  clearAlert("patch-game-alert");
  const cfg = GAME_CONFIG[_patchGameType];
  const players = cfg.factions.map(faction => ({
    user_id: parseInt(el(`patch-slot-${faction}`)?.value || "0"),
    faction,
  }));
  if (players.some(p => !p.user_id)) {
    showAlert("patch-game-alert", "Please assign a player to every faction.");
    return;
  }
  const tmVal = parseInt(el("patch-table-mod")?.value || "0");
  const payload = {
    notes:              el("patch-notes").value,
    external_id:        el("patch-ext-id").value.trim() || null,
    stage:              el("patch-stage")?.value.trim() ?? null,
    tournament_id:      parseInt(el("patch-tournament").value || "0") || -1,
    table_moderator_id: tmVal > 0 ? tmVal : -1,
    players,
  };
  try {
    await API.games.patch(_patchGameId, payload);
    closePatchModal();
    showGameDetail(_patchGameId);
    loadGames();
  } catch (err) { showAlert("patch-game-alert", err.message); }
}

// ---- Tournaments ----
const POSITION_MEDAL = { 1: "🥇", 2: "🥈", 3: "🥉" };

async function loadTournaments() {
  const cont = el("tournaments-content");
  cont.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const list = await API.tournaments.list();
    const isStaff = currentUser && (currentUser.role === "admin" || currentUser.role === "moderator");

    const completed  = list.filter(t => t.status === "completed");
    const active     = list.filter(t => t.status === "in_progress");
    const upcoming   = list.filter(t => t.status === "upcoming");

    // Hall of Fame
    let palmaresHtml = "";
    if (completed.length > 0) {
      const podiumMedals = ["🥇","🥈","🥉"];
      palmaresHtml = `<h3 style="margin-bottom:1rem">🏆 Hall of Fame</h3>
        <div style="display:flex;flex-wrap:wrap;gap:1.2rem;margin-bottom:2rem">
          ${completed.map(t => {
            const podiumHtml = t.top_players && t.top_players.length > 0
              ? t.top_players.map((p, i) => `
                  <div style="display:flex;align-items:center;gap:0.45rem;margin-top:${i===0?"0.7":"0.3"}rem">
                    <span style="font-size:${i===0?"1.5":"1.1"}rem">${podiumMedals[i]}</span>
                    ${p.country ? `<span style="font-size:${i===0?"18":"14"}px;flex-shrink:0">${flagLgImg(p.country)}</span>` : ""}
                    <span style="${i===0?"font-size:1.05rem;font-weight:700;color:var(--gold-light)":"font-size:0.9rem;color:var(--text-muted)"}"
                      class="clickable-link" onclick="event.stopPropagation();showPlayerProfile(${p.user_id})">
                      ${escHtml(p.user_name)}
                    </span>
                  </div>`).join("")
              : `<div style="color:var(--text-muted);font-size:0.85rem;margin-top:0.5rem">No ranking yet</div>`;
            return `
            <div class="card clickable hof-card" onclick="viewTournamentDetail(${t.id})">
              <div style="display:flex;align-items:center;gap:0.5rem;margin-bottom:0.3rem">
                <span class="game-type-badge">${(t.game_type||"his").toUpperCase()}</span>
                <span style="font-size:0.8rem;color:var(--text-muted)">${t.series_code ? escHtml(t.series_code) : ""} ${t.season ? "S"+t.season : ""}</span>
                <span style="font-size:0.8rem;color:var(--text-muted);margin-left:auto">${formatDate(t.ended_at||t.created_at)}</span>
              </div>
              <div style="font-size:1.1rem;font-weight:700">${escHtml(t.series_name || t.name)}</div>
              ${podiumHtml}
            </div>`;
          }).join("")}
        </div>`;
    }

    // Active + Upcoming combined
    const liveList = [...active, ...upcoming];
    let liveHtml = "";
    if (liveList.length > 0) {
      liveHtml = `<h3 style="margin-bottom:0.8rem">Active &amp; Upcoming</h3>
        <div class="card" style="margin-bottom:2rem"><div class="table-wrap"><table>
          <thead><tr><th>Name</th><th>Series</th><th>Game</th><th>Status</th><th>Players</th><th></th></tr></thead>
          <tbody>
            ${liveList.map(t => {
              const canSelfReg = currentUser && t.status === "upcoming";
              return `<tr class="clickable" onclick="viewTournamentDetail(${t.id})">
                <td><strong>${escHtml(t.name)}</strong></td>
                <td style="color:var(--text-muted);font-size:0.85rem">${t.series_code ? escHtml(t.series_code) : "—"}</td>
                <td><span class="game-type-badge">${(t.game_type||"his").toUpperCase()}</span></td>
                <td>${statusBadge(t.status)}</td>
                <td>${t.player_count}</td>
                <td onclick="event.stopPropagation()">
                  ${isStaff && t.status === "upcoming"
                    ? `<button class="btn btn-primary btn-sm" onclick="startTournament(${t.id})">Start</button>` : ""}
                  ${isStaff && t.status === "in_progress"
                    ? `<button class="btn btn-warning btn-sm" onclick="viewTournamentDetail(${t.id})">Manage</button>` : ""}
                  ${canSelfReg && t.status === "upcoming"
                    ? `<button class="btn btn-sm" onclick="selfRegisterTournament(${t.id},this)">Register</button>` : ""}
                </td>
              </tr>`;
            }).join("")}
          </tbody>
        </table></div></div>`;
    }

    // Create form (admin/mod)
    let createHtml = "";
    if (isStaff) {
      let seriesList = [];
      try { seriesList = await API.series.list(); } catch {}
      const seriesOpts = seriesList.length === 0
        ? `<option value="">— no series yet —</option>`
        : seriesList.map(s => `<option value="${s.id}">[${escHtml(s.code)}] ${escHtml(s.name)}</option>`).join("");
      createHtml = `
        <h3 style="margin-bottom:0.8rem">New tournament edition</h3>
        <div class="card" style="margin-bottom:2rem">
          <div id="tournament-create-alert"></div>
          <div class="form-group">
            <label>Series</label>
            <select id="t-series">${seriesOpts}</select>
          </div>
          <div class="form-group"><label>Name</label><input id="t-name" placeholder="e.g. IHISL Season 3"></div>
          <div class="form-group"><label>Season #</label><input id="t-season" type="number" min="1" placeholder="optional"></div>
          <div class="form-group"><label>Description</label><textarea id="t-desc" rows="2"></textarea></div>
          <button class="btn btn-primary" onclick="createTournament()">Create</button>
        </div>`;
    }

    if (list.length === 0 && !isStaff) {
      cont.innerHTML = `<div class="loader">No tournaments yet.</div>`;
      return;
    }
    cont.innerHTML = palmaresHtml + liveHtml + createHtml;
  } catch (err) {
    cont.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function createTournament() {
  clearAlert("tournament-create-alert");
  const seriesId = parseInt(el("t-series")?.value);
  const name = el("t-name").value.trim();
  if (!seriesId) { showAlert("tournament-create-alert", "Select a series."); return; }
  if (!name) { showAlert("tournament-create-alert", "Name is required."); return; }
  try {
    await API.tournaments.create({
      series_id: seriesId,
      name,
      season: el("t-season")?.value ? parseInt(el("t-season").value) : null,
      description: el("t-desc")?.value || null,
    });
    showAlert("tournament-create-alert", "Tournament created.", "success");
    setTimeout(() => loadTournaments(), 800);
  } catch (err) { showAlert("tournament-create-alert", err.message); }
}

async function startTournament(id) {
  try { await API.tournaments.start(id); loadTournaments(); } catch (err) { alert(err.message); }
}

async function selfRegisterTournament(id, btn) {
  btn.disabled = true;
  try {
    await API.tournaments.addPlayer(id, null);
    loadTournaments();
  } catch (err) { alert(err.message); btn.disabled = false; }
}

// ---- Tournament Detail Modal ----
let _tournDetailId = null;
let _pendingCloseRankings = null;
let _tournEditMode = false;   // staff-only: reveal per-row editing controls

async function viewTournamentDetail(id, opts = {}) {
  _tournDetailId = id;
  _tournEditMode = false;   // always open in the clean, read-only view
  if (opts.tab) _tournTab = opts.tab; else if (!opts.keepTab) _tournTab = "standings";
  _showDetailPage("page-tournament", `/tournaments/${id}`, opts);
  el("tourn-detail-body").innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  await _renderTournamentDetail(id);
}

function _toggleTournEdit() {
  _tournEditMode = !_tournEditMode;
  if (_tournDetailId != null) _renderTournamentDetail(_tournDetailId);
}

let _tournTab = "standings";  // Standings | Schedule | Players | Rules

function _setTournTab(k) {
  _tournTab = k;
  if (_tournDetailId != null) _renderTournamentDetail(_tournDetailId);
}

// "Round 1a" → "R1a", "Group 2" → "G2", "Semifinals A" → "SF A", "Play-In" → "PI"
function _stageShort(name) {
  const s = String(name || "").trim();
  let m;
  if ((m = s.match(/^round\s*(.+)$/i))) return "R" + m[1].replace(/\s+/g, "");
  if ((m = s.match(/^group\s*(.+)$/i))) return "G" + m[1].replace(/\s+/g, "");
  if ((m = s.match(/^semi[- ]?finals?\s*(.*)$/i))) return ("SF " + m[1]).trim();
  if (/^play[- ]?in/i.test(s)) return "PI";
  return s;
}

// League: one standings card per group, play-in and final (as in the sheet)
function _tournStageTables(t) {
  return `<div class="tourn-stage-grid">${(t.stage_tables || []).map(tb => { const showF = tb.rows.some(r => r.faults); return `
    <div class="tourn-stage-card">
      <div class="tourn-stage-head"><strong>${escHtml(tb.stage)}</strong>
        <span style="color:var(--text-muted);font-size:0.8rem">${tb.completed}/${tb.games} played</span></div>
      <div class="table-wrap"><table class="standings-table tourn-mini">
        <thead><tr><th class="pos">#</th><th>Player</th><th class="num">G</th><th class="num">Pts</th><th class="num">VP</th><th class="num">W</th>${showF ? `<th class="num" title="Faults (abandoned or replaced)">F</th>` : ""}</tr></thead>
        <tbody>${tb.rows.map((r, i) => `<tr class="${i < 3 && r.games ? `rank-${i + 1}` : ""}">
          <td class="pos">${i + 1}</td>
          <td onclick="closeTournamentDetail();showPlayerProfile(${r.user_id})" style="cursor:pointer"><span class="clickable-link">${r.country ? flagImg(r.country) : ""}${escHtml(r.user_name)}</span>${(r.carries || []).length ? `<div class="tourn-carries" title="Took over the slot, with its record">↳ ${escHtml(r.carries.join(", "))}</div>` : ""}</td>
          <td class="num">${r.games}</td>
          <td class="num"><strong>${(r.points || 0).toLocaleString()}</strong></td>
          <td class="num">${r.total_vp || 0}</td>
          <td class="num">${r.wins || 0}</td>
          ${showF ? `<td class="num ${r.faults ? "tourn-cell-disq" : ""}">${r.faults || ""}</td>` : ""}
        </tr>`).join("")}</tbody>
      </table></div>
    </div>`; }).join("")}</div>`;
}

function _ordinal(n) {
  const s = ["th", "st", "nd", "rd"], v = n % 100;
  return n + (s[(v - 20) % 10] || s[v] || s[0]);
}

// Every table by stage, unplayed ones included: seats, result, turn, date, moderator
function _tournScheduleHtml(t) {
  const sched = t.schedule || [];
  if (!sched.length) return `<p style="color:var(--text-muted)">No tables scheduled yet.</p>`;
  const groups = [];
  for (const g of sched) {
    const k = g.stage || "Unassigned";
    let grp = groups.find(x => x.k === k);
    if (!grp) groups.push(grp = { k, games: [] });
    grp.games.push(g);
  }
  return groups.map(grp => `
    <h4 style="margin:1rem 0 0.4rem">${escHtml(grp.k)}
      <span style="color:var(--text-muted);font-weight:normal;font-size:0.8rem">· ${grp.games.filter(g => g.status === "completed").length}/${grp.games.length} played</span></h4>
    <div class="tourn-sched">${grp.games.map(g => {
      const done = g.status === "completed";
      const seats = g.players.map(p => {
        const sub = (g.substitutions || []).find(sb => sb.faction === p.faction);
        return `<div class="tourn-seat ${done && p.position === 1 ? "is-winner" : ""}">
          <span class="tourn-seat-fac">${factionBadge(p.faction, g.game_type)}</span>
          <span class="tourn-seat-name">${p.country ? flagImg(p.country) : ""}${escHtml(p.name)}${sub ? ` <span class="tourn-sub" title="Replaced ${escHtml(sub.out || "?")}${sub.turn ? ` in turn ${sub.turn}` : ""}">⇄</span>` : ""}</span>
          <span class="tourn-seat-res">${done ? `${p.position ? _ordinal(p.position) : "—"} · ${p.vp ?? 0} VP` : ""}</span>
        </div>`;
      }).join("");
      const meta = [
        done && g.victory_type ? (VICTORY_LABEL[g.victory_type] || escHtml(g.victory_type)) : "",
        done && g.turn ? `Turn ${g.turn}` : "",
        done && g.completed_at ? formatDate(g.completed_at) : "",
        g.moderator ? `Mod: ${escHtml(g.moderator)}` : "",
      ].filter(Boolean).join(" · ");
      return `<div class="tourn-sched-card" onclick="closeTournamentDetail();showGameDetail(${g.id})">
        <div class="tourn-sched-head"><strong>${escHtml(g.code)}</strong> ${statusBadge(g.status)}</div>
        ${seats}
        ${meta ? `<div class="tourn-sched-meta">${meta}</div>` : ""}
      </div>`;
    }).join("")}</div>`).join("");
}

// Roster: competing players, waiting list and withdrawals, with license, cards and notes
function _tournPlayersHtml(t, canEdit) {
  const isStaff = canEdit && _tournEditMode;   // inputs only while editing
  const by = { active: [], waiting: [], withdrawn: [] };
  [...t.players].sort((a, b) => (b.elo ?? 0) - (a.elo ?? 0))
    .forEach(p => (by[p.status || "active"] || by.active).push(p));
  const showLic = t.players.some(p => p.license) || isStaff;
  const showCards = t.players.some(p => p.yellow_cards) || isStaff;
  const showNotes = t.players.some(p => p.notes || (p.replaces || []).length) || isStaff;
  const nameOf = Object.fromEntries(t.players.map(p => [p.user_id, p.user_name]));
  const repNames = p => (p.replaces || []).map(id => nameOf[id] || `#${id}`).join(", ");
  const row = (p, i) => `<tr>
    <td class="pos">${i + 1}</td>
    <td onclick="closeTournamentDetail();showPlayerProfile(${p.user_id})" style="cursor:pointer"><span class="clickable-link">${p.country ? flagImg(p.country) : ""}${escHtml(p.user_name)}</span>${p.disqualified ? ` <span class="tourn-cell-disq">DQ</span>` : ""}</td>
    <td class="num">${p.elo != null ? Math.round(p.elo) : "—"}</td>
    ${showLic ? `<td>${isStaff ? `<input class="tourn-inp" value="${escHtml(p.license || "")}" onchange="_patchTournPlayer(${t.id},${p.user_id},{license:this.value})">` : escHtml(p.license || "")}</td>` : ""}
    ${showCards ? `<td class="num">${isStaff ? `<input class="tourn-inp" type="number" min="0" style="width:48px" value="${p.yellow_cards || 0}" onchange="_patchTournPlayer(${t.id},${p.user_id},{yellow_cards:parseInt(this.value)||0})">` : (p.yellow_cards ? "🟨".repeat(Math.min(p.yellow_cards, 5)) : "")}</td>` : ""}
    ${showNotes ? `<td>${isStaff
      ? `<input class="tourn-inp tourn-inp-wide" value="${escHtml(p.notes || "")}" placeholder="e.g. Substitute of …" onchange="_patchTournPlayer(${t.id},${p.user_id},{notes:this.value})">
         <input class="tourn-inp tourn-inp-wide" style="margin-top:0.2rem" value="${escHtml(repNames(p))}" placeholder="Replaces (League slot): names, comma-separated" onchange="_patchTournReplaces(${t.id},${p.user_id},this.value)">`
      : `<span class="tourn-notes">${escHtml(p.notes || "")}${(p.replaces || []).length ? `${p.notes ? "<br>" : ""}Replaces ${escHtml(repNames(p))}` : ""}</span>`}</td>` : ""}
    ${isStaff ? `<td><select class="tourn-inp" onchange="_patchTournPlayer(${t.id},${p.user_id},{status:this.value})">
      ${["active", "waiting", "withdrawn"].map(s => `<option value="${s}" ${(p.status || "active") === s ? "selected" : ""}>${s === "active" ? "Playing" : s === "waiting" ? "Waiting list" : "Withdrawn"}</option>`).join("")}
    </select></td>` : ""}
  </tr>`;
  const table = (list, title) => list.length ? `
    <h4 style="margin:1rem 0 0.4rem">${title} <span style="color:var(--text-muted);font-weight:normal;font-size:0.8rem">(${list.length})</span></h4>
    <div class="table-wrap"><table class="standings-table">
      <thead><tr><th class="pos">#</th><th>Player</th><th class="num">Rating</th>${showLic ? "<th>License</th>" : ""}${showCards ? `<th class="num">Cards</th>` : ""}${showNotes ? "<th>Notes</th>" : ""}${isStaff ? "<th>Status</th>" : ""}</tr></thead>
      <tbody>${list.map(row).join("")}</tbody>
    </table></div>` : "";
  const html = table(by.active, "Registered players") + table(by.waiting, "Waiting list") + table(by.withdrawn, "Withdrawn");
  const btn = canEdit ? `<div style="display:flex;justify-content:flex-end"><button class="btn btn-ghost btn-sm" onclick="_toggleTournEdit()">${_tournEditMode ? "✓ Done" : "✎ Edit"}</button></div>` : "";
  return btn + (html || `<p style="color:var(--text-muted)">No players registered yet.</p>`);
}

// "Replaces" takes names of players of this tournament; unknown names are refused
async function _patchTournReplaces(tid, uid, text) {
  const t = await API.tournaments.get(tid);
  const norm = s => s.normalize("NFKD").replace(/[\u0300-\u036f]/g, "").trim().toLowerCase();
  const byName = Object.fromEntries(t.players.map(p => [norm(p.user_name), p.user_id]));
  const names = text.split(",").map(s => s.trim()).filter(Boolean);
  const bad = names.filter(n => !byName[norm(n)]);
  if (bad.length) { alert(`Not in this tournament: ${bad.join(", ")}`); return; }
  await _patchTournPlayer(tid, uid, { replaces: names.map(n => byName[norm(n)]) });
}

async function _patchTournPlayer(tid, uid, body) {
  try {
    await API.tournaments.patchPlayer(tid, uid, body);
    if ("status" in body || "replaces" in body) _renderTournamentDetail(tid);
  } catch (err) { alert(err.message || "Could not save."); }
}

// Rules text of this edition (staff can edit it in place)
function _tournRulesHtml(t, isStaff) {
  const view = t.rules
    ? `<div class="tourn-rules">${escHtml(t.rules)}</div>`
    : `<p style="color:var(--text-muted)">No rules published yet.</p>`;
  if (!isStaff) return view;
  return `${view}
    <details style="margin-top:0.8rem"><summary style="cursor:pointer">✎ Edit rules</summary>
      <textarea id="tourn-rules-${t.id}" rows="16" style="width:100%;margin-top:0.5rem;font-size:0.9rem">${escHtml(t.rules || "")}</textarea>
      <div style="display:flex;gap:0.5rem;align-items:center;margin-top:0.4rem">
        <button class="btn btn-primary btn-sm" onclick="_saveTournRules(${t.id})">Save rules</button>
        <label style="font-size:0.85rem;color:var(--text-muted)">Format
          <select id="tourn-format-${t.id}" style="margin-left:0.3rem">
            ${[["", "Auto (from series)"], ["cup", "Cup"], ["league", "League"], ["swiss", "Swiss"]].map(([v, l]) => `<option value="${v}" ${(t.format || "") === v ? "selected" : ""}>${l}</option>`).join("")}
          </select>
        </label>
      </div>
    </details>`;
}

async function _saveTournRules(tid) {
  try {
    await API.tournaments.patch(tid, {
      rules: el(`tourn-rules-${tid}`).value,
      format: el(`tourn-format-${tid}`).value,
    });
    _renderTournamentDetail(tid);
  } catch (err) { alert(err.message || "Could not save the rules."); }
}

// Admin: one-off import of stages, moderators, notes, rules… from the old Google Sheet.
// The first call is a dry run; "Apply" writes exactly what the preview listed.
async function _tournBackfill(tid, apply = false) {
  const box = el(`tourn-backfill-${tid}`);
  if (!box) return;
  box.innerHTML = `<div class="tourn-bf"><div class="loader"><div class="spinner"></div> ${apply ? "Applying…" : "Comparing with the sheet…"}</div></div>`;
  let r;
  try { r = await API.tournaments.backfill(tid, apply); }
  catch (err) { box.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`; return; }
  const LABEL = { "game stage": "Game stage", "game moderator": "Table moderator", "player notes": "Player notes",
    "player license": "License", "player round": "Cup round", "player status": "Status", "player disqualified": "DISQ",
    "player registered": "Added to the waiting list", "player replaces": "Replaces (League slot)", "substitution turn": "Substitution turn",
    "substitution created": "Substitution recorded",
    "tournament format": "Format", "tournament rules": "Rules" };
  const groups = {};
  r.changes.forEach(c => (groups[`${c.kind} ${c.field}`] ||= []).push(c));
  const val = v => v == null || v === "" ? `<span style="color:var(--text-muted)">—</span>` : escHtml(String(v));
  const list = (title, items, open) => items.length ? `<details ${open ? "open" : ""}><summary><strong>${title}</strong> (${items.length})</summary>
      <ul class="tourn-bf-list">${items.map(x => `<li>${escHtml(x)}</li>`).join("")}</ul></details>` : "";
  const head = r.applied
    ? `<strong>✓ Applied ${r.changes.length} change${r.changes.length !== 1 ? "s" : ""} from ${escHtml(r.sheet)}.</strong>`
    : r.changes.length
      ? `<strong>${r.changes.length} change${r.changes.length !== 1 ? "s" : ""} from ${escHtml(r.sheet)}</strong> — nothing has been written yet.`
      : `<strong>The site already matches ${escHtml(r.sheet)}.</strong>`;
  box.innerHTML = `<div class="tourn-bf">
    <div style="display:flex;justify-content:space-between;align-items:center;gap:0.5rem;flex-wrap:wrap">
      <div>${head}</div>
      <div style="display:flex;gap:0.4rem">
        ${!r.applied && r.changes.length ? `<button class="btn btn-primary btn-sm" onclick="if(confirm('Apply ${r.changes.length} changes from the sheet?'))_tournBackfill(${tid}, true)">Apply ${r.changes.length} changes</button>` : ""}
        <button class="btn btn-ghost btn-sm" onclick="el('tourn-backfill-${tid}').innerHTML=''">Close</button>
      </div>
    </div>
    ${Object.entries(groups).map(([k, cs]) => `<details><summary>${escHtml(LABEL[k] || k)} (${cs.length})</summary>
      <div class="table-wrap"><table class="standings-table tourn-mini"><tbody>
        ${cs.map(c => `<tr><td>${escHtml(c.target)}</td><td>${val(c.old)}</td><td>→</td><td>${val(c.new)}</td></tr>`).join("")}
      </tbody></table></div></details>`).join("")}
    ${list("Results on the site that differ from the sheet (not changed)", r.checks, true)}
    ${list("Could not be matched or applied", r.warnings, false)}
  </div>`;
  if (r.applied) {
    const keep = box.innerHTML;
    await _renderTournamentDetail(tid);
    const nb = el(`tourn-backfill-${tid}`);
    if (nb) nb.innerHTML = keep.replace(/<button class="btn btn-primary[^>]*>[^<]*<\/button>/, "");
  }
}

async function _renderTournamentDetail(id) {
  try {
    const [t, allUsers] = await Promise.all([
      API.tournaments.get(id),
      currentUser ? API.users.list().catch(()=>[]) : Promise.resolve([]),
    ]);
    const isStaff = currentUser && (currentUser.role === "admin" || currentUser.role === "moderator");
    const isAdmin = currentUser && currentUser.role === "admin";
    const editMode = isStaff && _tournEditMode;   // show inline editing controls
    const myId = currentUser?.id;

    el("tourn-detail-title").textContent = t.name;
    if (_isPageActive("page-tournament")) setPageTitle(t.name);

    // Players table
    const registeredIds = new Set(t.players.map(p => p.user_id));
    const standingsMap = Object.fromEntries((t.standings || []).map(s => [s.user_id, s]));
    const showStandingCols = t.status !== "upcoming";
    const hasRanking = t.players.some(p => p.final_position != null);
    const seriesCode = (t.series_code || "").toUpperCase();
    // Determine column set based on series code (only for unranked in-progress tournaments)
    let colSet = "all";
    if (!hasRanking && t.status === "in_progress") {
      const _f = { cup: "IHISC", league: "IHISL", swiss: "IHIST" }[t.format];
      if (_f) colSet = _f;
      else if (seriesCode === "IHISC") colSet = "IHISC";
      else if (seriesCode === "IHISL") colSet = "IHISL";
      else if (seriesCode === "IHIST") colSet = "IHIST";
    }
    const showRound     = isAdmin && t.status === "in_progress" && colSet !== "IHIST" && editMode;
    // Each series shows exactly 3 cols (+ Round when applicable):
    // IHISC: Round(admin), AvgPts, AvgVP
    // IHISL: Round(admin), TotalPts, TotalVP
    // IHIST: TotalPts, Buchholtz, TotalVP
    // all:   Round(admin), TotalPts, AvgPts, Buchholtz, TotalVP, AvgVP
    const showRoundCol    = showStandingCols && colSet !== "IHIST";
    const showTotalPtsCol = showStandingCols && (colSet === "IHISL" || colSet === "IHIST" || colSet === "all");
    const showAvgPtsCol   = showStandingCols && (colSet === "IHISC" || colSet === "all");
    const showBuchholtzCol= showStandingCols && (colSet === "IHIST" || colSet === "all");
    const showTotalVPCol  = showStandingCols && (colSet === "IHISL" || colSet === "IHIST" || colSet === "all");
    const showAvgVPCol    = showStandingCols && (colSet === "IHISC" || colSet === "all");

    const standingHeaders = showStandingCols ? [
      showRoundCol     ? `<th class="num">Round</th>`    : "",
      showTotalPtsCol  ? `<th class="num">Points</th>`   : "",
      showAvgPtsCol    ? `<th class="num">Avg Pts</th>`  : "",
      showBuchholtzCol ? `<th class="num">Buchholtz</th>`: "",
      showTotalVPCol   ? `<th class="num">Total VP</th>` : "",
      showAvgVPCol     ? `<th class="num">Avg VP</th>`   : "",
    ].join("") : "";
    // Per-round table codes (BYE / DISQ) and notes, like the sheets (Cup and Swiss)
    const fmt = t.format || "";
    const stageCols = showStandingCols && (fmt === "cup" || fmt === "swiss") ? (t.stages || []) : [];
    const showNotes = showStandingCols && (t.standings || []).some(s => s.notes);
    const showRating = showStandingCols && fmt === "swiss";
    const extraHeaders = (showRating ? `<th class="num">Rating</th>` : "")
      + stageCols.map(st => `<th class="num tourn-stage-col">${escHtml(_stageShort(st))}</th>`).join("")
      + (showNotes ? `<th>Notes</th>` : "");
    const extraCells = (st) => (showRating ? `<td class="num">${st?.rating != null ? Math.round(st.rating) : "—"}</td>` : "")
      + stageCols.map(sn => {
          const v = st?.cells?.[sn] || "";
          const cls = v === "DISQ" ? "tourn-cell-disq" : v === "BYE" ? "tourn-cell-bye" : "";
          return `<td class="num tourn-stage-col ${cls}">${v ? escHtml(v) : "—"}</td>`;
        }).join("")
      + (showNotes ? `<td class="tourn-notes">${st?.notes ? escHtml(st.notes) : ""}</td>` : "");
    const compPlayers = t.players.filter(p => (p.status || "active") !== "waiting");
    const playersHtml = compPlayers.length === 0
      ? `<p style="color:var(--text-muted)">No players registered yet.</p>`
      : `<div class="standings-scroll"><div class="table-wrap standings-wrap"><table class="standings-table">
          <thead><tr><th class="pos">#</th><th>Player</th><th class="num">Games</th><th class="num">Victories</th>${standingHeaders}${extraHeaders}${editMode ? "<th></th>" : ""}</tr></thead>
          <tbody>
            ${(hasRanking
                ? [...compPlayers].sort((a, b) => (a.final_position ?? 9999) - (b.final_position ?? 9999))
                : showStandingCols && t.standings?.length
                  ? (() => {
                      const order = Object.fromEntries(t.standings.map((s, i) => [s.user_id, i]));
                      return [...compPlayers].sort((a, b) => (order[a.user_id] ?? 9999) - (order[b.user_id] ?? 9999));
                    })()
                  : compPlayers
              ).map((p, _idx) => {
              const medal = POSITION_MEDAL[p.final_position] || "";
              const pos = p.final_position ? `${medal} ${p.final_position}` : (p.disqualified ? "DQ" : "—");
              const statusStyle = p.disqualified ? "color:var(--error)" : (p.final_position ? "color:var(--gold-light)" : "");
              const st = standingsMap[p.user_id];
              // Podium accent for the top 3 (by final ranking, or live standing order)
              const _rank = hasRanking ? p.final_position : (showStandingCols ? _idx + 1 : null);
              const _rowCls = [
                !p.disqualified && _rank >= 1 && _rank <= 3 ? `rank-${_rank}` : "",
                p.user_id === myId ? "is-me" : "",
              ].filter(Boolean).join(" ");
              const roundCell = showRoundCol
                ? `<td class="num">${showRound
                    ? `<input type="number" min="1" value="${st?.round ?? 1}" id="round-${p.user_id}" data-orig="${st?.round ?? 1}" style="width:56px;text-align:center">`
                    : (st?.round ?? 1)}</td>`
                : "";
              const standingCells = showStandingCols ? `
                ${roundCell}
                ${showTotalPtsCol  ? `<td class="num"><strong>${(st?.points ?? 0).toLocaleString()}</strong></td>` : ""}
                ${showAvgPtsCol    ? `<td class="num">${(st?.avg_points ?? 0).toLocaleString("en-US", { maximumFractionDigits: 1 })}</td>` : ""}
                ${showBuchholtzCol ? `<td class="num">${(st?.buchholtz ?? 0).toLocaleString()}</td>`               : ""}
                ${showTotalVPCol   ? `<td class="num">${(st?.total_vp ?? 0).toLocaleString()}</td>`                : ""}
                ${showAvgVPCol     ? `<td class="num">${(st?.avg_vp ?? 0).toFixed(2)}</td>`                        : ""}
              ` : "";
              return `<tr class="${_rowCls}">
                <td class="pos" style="${statusStyle}">${pos}</td>
                <td onclick="closeTournamentDetail();showPlayerProfile(${p.user_id})" style="cursor:pointer">
                  <div class="clickable-link">${p.country ? flagLgImg(p.country) : ""}${escHtml(p.user_name)}</div>
                </td>
                <td class="num">${p.games_count||0}</td>
                <td class="num">${p.wins_count||0}</td>
                ${standingCells}
                ${extraCells(st)}
                ${editMode ? `<td>
                  ${t.status === "upcoming"
                    ? `<button class="btn btn-danger btn-sm" onclick="_removePlayerFromTournament(${t.id},${p.user_id})">Remove</button>`
                    : t.status === "in_progress"
                      ? p.disqualified
                        ? `<button class="btn btn-sm" onclick="_undisqualifyPlayer(${t.id},${p.user_id})">Un-DQ</button>`
                        : `<button class="btn btn-danger btn-sm" onclick="_removePlayerFromTournament(${t.id},${p.user_id})">DQ</button>`
                      : ""}
                </td>` : ""}
              </tr>`;
            }).join("")}
          </tbody>
        </table></div></div>`;

    // Add player form (staff only, while editing, in_progress or upcoming)
    let addPlayerHtml = "";
    if (editMode && t.status !== "completed") {
      const eligibleUsers = allUsers.filter(u => !registeredIds.has(u.id));
      const opts = eligibleUsers.map(u => `<option value="${u.id}">${escHtml(u.display_name || (u.first_name+" "+u.last_name))}</option>`).join("");
      addPlayerHtml = `
        <div style="margin-top:0.8rem;display:flex;gap:0.5rem;align-items:center;flex-wrap:wrap">
          <select id="tourn-add-user" style="flex:1;min-width:160px">
            <option value="">— select player —</option>${opts}
          </select>
          <button class="btn btn-primary btn-sm" onclick="_addPlayerToTournament(${t.id})">Add player</button>
        </div>`;
    }

    // Self-registration (upcoming)
    let selfRegHtml = "";
    if (currentUser && t.status === "upcoming" && !registeredIds.has(myId)) {
      selfRegHtml = `<button class="btn btn-sm" style="margin-top:0.6rem" onclick="_selfRegDetail(${t.id})">Register myself</button>`;
    }
    if (currentUser && t.status === "upcoming" && registeredIds.has(myId)) {
      selfRegHtml = `<button class="btn btn-danger btn-sm" style="margin-top:0.6rem" onclick="_removePlayerFromTournament(${t.id},${myId})">Unregister</button>`;
    }

    // Games list
    const gamesHtml = t.game_count === 0
      ? `<p style="color:var(--text-muted)">No games yet.</p>`
      : `<p style="color:var(--text-muted)">${t.game_count} game${t.game_count!==1?"s":""} (${t.completed_game_count} completed)</p>
         <button class="btn btn-sm" onclick="currentTournamentFilter={id:${t.id},name:${escHtml(JSON.stringify(t.series_name||t.name))}};closeTournamentDetail();navigate('page-games')">View games</button>`;

    // Close form (staff + in_progress + all games completed)
    let closeFormHtml = "";
    if (isStaff && t.status === "in_progress" && t.game_count > 0 && t.game_count === t.completed_game_count) {
      const autoRankings = (t.standings || [])
        .filter(s => !s.disqualified)
        .map((s, i) => ({ user_id: s.user_id, final_position: i + 1 }));
      _pendingCloseRankings = autoRankings;
      const rankingPreview = autoRankings.map(r => {
        const s = (t.standings || []).find(s => s.user_id === r.user_id);
        return `<li>${escHtml(s?.user_name || r.user_id)}</li>`;
      }).join("");
      closeFormHtml = `
        <div style="margin-top:1.5rem;border-top:1px solid var(--border);padding-top:1rem">
          <h4 style="margin-bottom:0.5rem">Close tournament</h4>
          <p style="color:var(--text-muted);font-size:0.9rem;margin-bottom:0.6rem">Final ranking based on current standings:</p>
          <ol style="margin:0 0 0.8rem 1.2rem;padding:0;font-size:0.9rem">${rankingPreview}</ol>
          <button class="btn btn-danger" onclick="_submitCloseTournament(${t.id})">Close tournament</button>
        </div>`;
    }

    // Reopen (admin + completed)
    let reopenHtml = "";
    if (isAdmin && t.status === "completed") {
      reopenHtml = `<button class="btn btn-warning btn-sm" style="margin-top:1rem" onclick="_reopenTournament(${t.id})">Reopen tournament</button>`;
    }

    const editDescHtml = isStaff ? `
      <div id="tourn-edit-desc-panel-${t.id}" style="display:none;margin:0.8rem 0;padding:0.75rem;border:1px solid var(--border);border-radius:6px;background:var(--bg-card2)">
        <div id="tourn-edit-desc-alert-${t.id}"></div>
        <textarea id="tourn-edit-desc-${t.id}" rows="3" style="width:100%;font-size:0.9rem;margin-bottom:0.5rem" autocomplete="off" placeholder="Tournament description…">${escHtml(t.description || '')}</textarea>
        <div style="display:flex;gap:0.5rem">
          <button class="btn btn-primary btn-sm" onclick="_saveTournamentDesc(${t.id})">Save</button>
          <button class="btn btn-ghost btn-sm" onclick="document.getElementById('tourn-edit-desc-panel-${t.id}').style.display='none'">Cancel</button>
        </div>
      </div>` : "";

    // Tabs: Standings | Schedule | Players | Rules (the sheets' tabs)
    const tab = _tournTab || "standings";
    const tabs = [["standings", "Standings"], ["schedule", "Schedule"], ["players", `Players (${t.players.filter(p => (p.status || "active") !== "waiting").length})`], ["rules", "Rules"]];
    const leagueHtml = fmt === "league" && (t.stage_tables || []).length ? _tournStageTables(t) : "";
    let paneHtml;
    if (tab === "schedule") paneHtml = _tournScheduleHtml(t, isStaff);
    else if (tab === "players") paneHtml = _tournPlayersHtml(t, isStaff) + addPlayerHtml + selfRegHtml;
    else if (tab === "rules") paneHtml = _tournRulesHtml(t, isStaff);
    else paneHtml = `${leagueHtml}
      <div style="display:flex;align-items:center;justify-content:space-between;gap:0.5rem;margin:${leagueHtml ? "1.2rem" : "0"} 0 0.5rem">
        <h4 style="margin:0">${leagueHtml ? "Overall" : "Standings"}</h4>
        ${isStaff && t.status !== "completed" ? `<button class="btn btn-ghost btn-sm" onclick="${_tournEditMode ? `_saveTournEdits(${t.id})` : "_toggleTournEdit()"}">${_tournEditMode ? "✓ Done" : "✎ Edit"}</button>` : ""}
      </div>
      ${playersHtml}
      <h4 style="margin:1.2rem 0 0.5rem">Games</h4>
      ${gamesHtml}
      ${closeFormHtml}
      ${reopenHtml}`;

    el("tourn-detail-body").innerHTML = `
      <div style="margin-bottom:0.5rem;color:var(--text-muted);font-size:0.85rem">
        ${t.series_code ? `<strong>${escHtml(t.series_code)}</strong> ` : ""}
        ${t.season ? `Season ${t.season} &nbsp;·&nbsp; ` : ""}
        <span class="game-type-badge">${(t.game_type||"his").toUpperCase()}</span>
        &nbsp;·&nbsp; ${statusBadge(t.status)}
        ${t.game_count ? ` &nbsp;·&nbsp; ${t.completed_game_count}/${t.game_count} games played` : ""}
        ${isStaff ? `<button class="btn btn-ghost btn-sm" style="margin-left:0.5rem;font-size:0.78rem" onclick="document.getElementById('tourn-edit-desc-panel-${t.id}').style.display='block'">✎ Edit description</button>` : ""}
        ${isAdmin && ["IHISC", "IHISL", "IHIST"].includes(seriesCode) ? `<button class="btn btn-ghost btn-sm" style="margin-left:0.3rem;font-size:0.78rem" onclick="_tournBackfill(${t.id})">⇪ Import from sheet</button>` : ""}
      </div>
      <div id="tourn-backfill-${t.id}"></div>
      ${t.description ? `<p style="margin-bottom:0.5rem;white-space:pre-line">${escHtml(t.description)}</p>` : ""}
      ${editDescHtml}
      <div class="tourn-tabs">${tabs.map(([k, l]) => `<button class="tourn-tab ${k === tab ? "active" : ""}" onclick="_setTournTab('${k}')">${escHtml(l)}</button>`).join("")}</div>
      ${paneHtml}`;

    _initStandingsScroll();
  } catch (err) {
    el("tourn-detail-body").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// Show a right-edge fade + enable it whenever the standings table overflows
// horizontally, so it's clear there are more columns to scroll to.
function _initStandingsScroll() {
  const wrap = el("tourn-detail-body").querySelector(".standings-wrap");
  if (!wrap) return;
  const scroller = wrap.closest(".standings-scroll");
  if (!scroller) return;
  const update = () => {
    const more = wrap.scrollWidth - wrap.clientWidth - wrap.scrollLeft > 1;
    scroller.classList.toggle("can-scroll-right", more);
  };
  wrap.addEventListener("scroll", update, { passive: true });
  update();
}

// Save all edited round values at once, then leave edit mode (no per-row save).
async function _saveTournEdits(tid) {
  const inputs = el("tourn-detail-body").querySelectorAll('input[id^="round-"]');
  const changes = [];
  inputs.forEach(inp => {
    const uid  = parseInt(inp.id.replace("round-", ""), 10);
    const val  = parseInt(inp.value, 10);
    const orig = parseInt(inp.dataset.orig, 10);
    if (!isNaN(val) && val >= 1 && val !== orig) changes.push({ uid, val });
  });
  try {
    for (const ch of changes) {
      await API.tournaments.patchPlayer(tid, ch.uid, { round: ch.val });
    }
  } catch (err) {
    alert(err.message || "Could not save changes.");
    return;
  }
  _tournEditMode = false;
  _renderTournamentDetail(tid);
}

function closeTournamentDetail() {
  _tournDetailId = null;
}

async function _updatePlayerRound(tournId, userId, value) {
  const round = parseInt(value, 10);
  if (isNaN(round) || round < 1) return;
  try {
    await API.tournaments.patchPlayer(tournId, userId, { round });
  } catch (err) {
    alert(err.message);
    await _renderTournamentDetail(tournId);
  }
}

async function _addPlayerToTournament(tid) {
  const uid = parseInt(el("tourn-add-user")?.value);
  if (!uid) return;
  try {
    await API.tournaments.addPlayer(tid, uid);
    await _renderTournamentDetail(tid);
  } catch (err) { alert(err.message); }
}

async function _selfRegDetail(tid) {
  try {
    await API.tournaments.addPlayer(tid, null);
    await _renderTournamentDetail(tid);
    loadTournaments();
  } catch (err) { alert(err.message); }
}

async function _removePlayerFromTournament(tid, uid) {
  try {
    await API.tournaments.removePlayer(tid, uid);
    await _renderTournamentDetail(tid);
    loadTournaments();
  } catch (err) { alert(err.message); }
}

async function _undisqualifyPlayer(tid, uid) {
  try {
    await API.tournaments.undisqualify(tid, uid);
    await _renderTournamentDetail(tid);
  } catch (err) { alert(err.message); }
}

async function _saveTournamentDesc(tid) {
  const alertEl = document.getElementById(`tourn-edit-desc-alert-${tid}`);
  const textarea = document.getElementById(`tourn-edit-desc-${tid}`);
  if (!textarea) return;
  try {
    await API.tournaments.patch(tid, { description: textarea.value.trim() || null });
    await _renderTournamentDetail(tid);
  } catch (err) {
    if (alertEl) alertEl.innerHTML = `<div class="alert alert-error" style="font-size:0.85rem">${escHtml(err.message)}</div>`;
  }
}

async function _submitCloseTournament(tid) {
  if (!confirm("Close tournament and set final ranking based on current standings?")) return;
  const rankings = _pendingCloseRankings || [];
  try {
    await API.tournaments.close(tid, { rankings });
    _pendingCloseRankings = null;
    await _renderTournamentDetail(tid);
    loadTournaments();
  } catch (err) { alert(err.message); }
}

async function _reopenTournament(tid) {
  if (!confirm("Reopen this tournament? Rankings will be cleared.")) return;
  try {
    await API.tournaments.reopen(tid);
    await _renderTournamentDetail(tid);
    loadTournaments();
  } catch (err) { alert(err.message); }
}

// ---- Admin ----
async function recalculateRatings() {
  const btn = el("recalc-btn");
  const msg = el("recalc-msg");
  if (!btn) return;
  btn.disabled = true; btn.textContent = "Recalculating…";
  if (msg) msg.textContent = "";
  try {
    await API.games.recalculate();
    if (msg) { msg.textContent = "Done!"; msg.style.color = "var(--gold-light)"; }
    setTimeout(() => loadAdminTools(), 800);
  } catch (err) {
    if (msg) { msg.textContent = err.message; msg.style.color = "#e74c3c"; }
  } finally {
    btn.disabled = false; btn.textContent = "↻ Recalculate ratings";
  }
}

// ============================================================
// The admin area, modelled on the Admin tab of Twilight Struggle's /play:
// a bar of its own (Dashboard · Registrations · Birthdays · Activity log ·
// Maintenance), a dashboard with three numbers, the requests waiting with
// Approve / Reject at hand, who was seen lately and every account in one
// table; each account opens an editor with its latest changes.
// "Online now" = seen in the last 5 minutes (users.last_seen_at, written by
// every signed-in request at most once a minute).
// ============================================================
const ADMIN_PAGES = [
  ["page-admin", "/admin", "Dashboard"],
  ["page-registrations", "/registrations", "Registrations"],
  ["page-birthdays", "/birthdays", "Birthdays"],
  ["page-log", "/log", "Activity log"],
  ["page-admin-tools", "/admin/tools", "Maintenance"],
];
let _adm = { users: [], sort: { key: "name", dir: 1 }, q: "", status: "", timer: null, pending: 0 };

function _renderAdminBar(pageId) {
  const bar = document.querySelector(`#${pageId} [data-adm-bar]`);
  if (!bar) return;
  if (currentUser?.role !== "admin") { bar.hidden = true; return; }
  bar.hidden = false;
  bar.innerHTML = ADMIN_PAGES.map(([id, path, label]) =>
    `<a href="${path}" data-nav class="adm-bar-link${id === pageId ? " is-on" : ""}"${id === pageId ? ' aria-current="page"' : ""}>${label}${
      id === "page-registrations" && _adm.pending ? ` <span class="adm-bar-count">${_adm.pending}</span>` : ""}</a>`).join("");
}

function _isoDate(s) {
  if (!s) return null;
  return new Date(/[Zz]|[+-]\d\d:?\d\d$/.test(s) ? s : s + "Z");
}

// "just now", "12 min ago", "3 h ago", "5 days ago", then the date.
function _ago(iso) {
  const d = _isoDate(iso);
  if (!d) return "—";
  const s = (Date.now() - d.getTime()) / 1000;
  if (s < 60) return "just now";
  if (s < 3600) return `${Math.floor(s / 60)} min ago`;
  if (s < 86400) return `${Math.floor(s / 3600)} h ago`;
  if (s < 86400 * 14) return `${Math.floor(s / 86400)} day${s < 86400 * 2 ? "" : "s"} ago`;
  return _day(iso);
}

function _day(iso) {
  const d = _isoDate(iso);
  return d ? d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "—";
}

function _dayTime(iso) {
  const d = _isoDate(iso);
  return d ? d.toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" }) : "—";
}

function _admSeen(p) {
  if (p.online) return `<span class="adm-seen adm-seen-on">online now</span>`;
  if (p.last_seen_at) return `<span class="adm-seen" title="${escHtml(_dayTime(p.last_seen_at))}">${escHtml(_ago(p.last_seen_at))}</span>`;
  return `<span class="adm-seen adm-seen-never">never</span>`;
}

function _admPerson(p) {
  return `<button type="button" class="adm-person" data-edit="${p.id}">${p.country ? flagImg(p.country) : ""}<span>${escHtml(p.name)}</span></button>`;
}

function _admStatus(active) {
  return `<span class="adm-status adm-status-${active ? "on" : "off"}">${active ? "Active" : "Suspended"}</span>`;
}

function _admRole(role) {
  return role && role !== "player" ? ` ${roleBadge(role)}` : "";
}

async function loadAdmin() {
  if (!currentUser || currentUser.role !== "admin") { navigate("page-ranking"); return; }
  const cont = el("admin-content");
  if (!cont.querySelector(".adm")) {
    cont.innerHTML = `
      <div class="adm">
        <div class="adm-stats" id="adm-stats"><div class="loader"><div class="spinner"></div> Loading…</div></div>
        <div class="adm-row">
          <section class="card adm-panel" id="adm-queue-box" aria-labelledby="adm-queue-h">
            <div class="adm-panel-head"><h2 id="adm-queue-h">Waiting for approval <span class="adm-count" id="adm-queue-count" hidden></span></h2>
              <a href="/registrations" data-nav class="adm-more">All requests →</a></div>
            <div id="adm-queue"><div class="loader"><div class="spinner"></div></div></div>
          </section>
          <section class="card adm-panel" aria-labelledby="adm-recent-h">
            <div class="adm-panel-head"><h2 id="adm-recent-h">Recently active</h2></div>
            <div id="adm-recent"></div>
          </section>
        </div>
        <section class="card adm-panel" aria-labelledby="adm-members-h">
          <div class="adm-panel-head">
            <h2 id="adm-members-h">Players <span class="adm-count" id="adm-members-count" hidden></span></h2>
            <button class="btn btn-ghost btn-sm" onclick="openUserModal(null)">+ Create account</button>
          </div>
          <div class="adm-tools-row">
            <label class="adm-search"><span class="sr-only">Search players</span>
              <input type="search" id="adm-q" placeholder="Search by name, email, phone, flag or city" autocomplete="off"></label>
            <label><span class="sr-only">Status</span><select id="adm-status">
              <option value="">All statuses</option><option value="active">Active</option><option value="suspended">Suspended</option>
              <option value="staff">Admins and moderators</option></select></label>
            <p class="adm-note adm-themes" id="adm-themes"></p>
          </div>
          <div class="table-wrap"><table class="adm-table">
            <thead><tr>
              <th data-col="name"><button type="button">Name</button></th>
              <th data-col="country"><button type="button">Flag</button></th>
              <th data-col="email"><button type="button">Email</button></th>
              <th data-col="status"><button type="button">Status</button></th>
              <th data-col="rating" class="adm-num"><button type="button">HIS rating</button></th>
              <th data-col="games" class="adm-num"><button type="button">Games</button></th>
              <th data-col="seen"><button type="button">Last active</button></th>
              <th data-col="created"><button type="button">Registered</button></th>
            </tr></thead>
            <tbody id="adm-rows"><tr><td colspan="8"><div class="loader"><div class="spinner"></div> Loading…</div></td></tr></tbody>
          </table></div>
          <p class="adm-shown" id="adm-shown" aria-live="polite"></p>
        </section>
      </div>`;
    el("adm-q").addEventListener("input", e => { _adm.q = e.target.value; _admRenderRows(); });
    el("adm-status").addEventListener("change", e => { _adm.status = e.target.value; _admRenderRows(); });
    cont.querySelectorAll(".adm-table th[data-col] button").forEach(b => b.addEventListener("click", () => {
      const key = b.parentElement.dataset.col;
      // Again: the other way round. First: the highest and most recent first, names A→Z.
      _adm.sort = _adm.sort.key === key ? { key, dir: -_adm.sort.dir }
        : { key, dir: ["rating", "games", "seen", "created"].includes(key) ? -1 : 1 };
      _admRenderRows();
    }));
    cont.addEventListener("click", async e => {
      const ed = e.target.closest("[data-edit]");
      if (ed) { openAccountEditor(+ed.dataset.edit); return; }
      if (e.target.closest("[data-to-queue]")) {
        e.preventDefault();
        el("adm-queue-box").scrollIntoView({ behavior: "smooth", block: "start" });
        return;
      }
      const dec = e.target.closest("[data-decide]");
      if (dec) {
        dec.disabled = true;
        if (await _admDecide(+dec.dataset.id, dec.dataset.decide)) _admRefresh();
        else dec.disabled = false;
      }
    });
  }
  el("adm-q").value = _adm.q;
  el("adm-status").value = _adm.status;
  _admRefresh();
  clearInterval(_adm.timer);
  // The numbers keep up while the page is open.
  _adm.timer = setInterval(() => {
    if (_isPageActive("page-admin") && !document.hidden) _admLoadOverview();
  }, 30000);
}

function _admRefresh() { return Promise.all([_admLoadOverview(), _admLoadUsers(), _admLoadQueue()]); }

async function _admLoadOverview() {
  let o;
  try { o = await API.adminDashboard.overview(); }
  catch (err) { el("adm-stats").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`; return; }
  _adm.pending = o.pending.length;
  _renderAdminBar("page-admin");
  const names = o.online.slice(0, 8).map(_admPerson).join(", ");
  el("adm-stats").innerHTML = `
    <div class="adm-stat adm-stat-ink">
      <span class="adm-stat-label"><span class="adm-dot adm-dot-on" aria-hidden="true"></span>Online now</span>
      <span class="adm-stat-value">${o.online.length}</span>
      ${names ? `<span class="adm-stat-names">${names}${o.online.length > 8 ? ` +${o.online.length - 8}` : ""}</span>` : ""}
      <span class="adm-stat-hint">Online: seen in the last ${o.online_window_minutes} minutes.</span>
    </div>
    <div class="adm-stat">
      <span class="adm-stat-label">Players</span>
      <span class="adm-stat-value">${o.members.active}</span>
      <span class="adm-stat-hint">Active accounts; ${o.members.total} in all. ${o.members.seen_30d} seen in the last 30 days.</span>
    </div>
    <a class="adm-stat adm-stat-link${o.pending.length ? " adm-stat-hot" : ""}" href="#adm-queue-box" data-to-queue>
      <span class="adm-stat-label">Waiting for approval</span>
      <span class="adm-stat-value">${o.pending.length}</span>
      <span class="adm-stat-hint">${o.pending.length ? "Registrations to approve or reject." : "Nobody is waiting."}</span>
    </a>`;
  el("adm-recent").innerHTML = o.recent.length
    ? `<ol class="adm-list">${o.recent.map(p => `<li${p.online ? ' class="is-on"' : ""}>
        <span class="adm-dot${p.online ? " adm-dot-on" : ""}" aria-hidden="true"></span>${_admPerson(p)}${_admSeen(p)}</li>`).join("")}</ol>`
    : `<p class="adm-empty">Nobody has been seen yet.</p>`;
}

async function _admLoadQueue() {
  let regs;
  try { regs = await API.registrations.list("pending"); }
  catch (err) { el("adm-queue").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`; return; }
  const cnt = el("adm-queue-count");
  cnt.hidden = !regs.length; cnt.textContent = regs.length;
  el("adm-queue").innerHTML = regs.length ? `<ul class="adm-queue">${regs.map(r => `
    <li class="adm-req">
      <div class="adm-req-who">
        <b>${r.country ? flagImg(r.country) : ""}${escHtml(r.first_name + " " + r.last_name)}</b>
        <span>${escHtml(r.email)}${r.phone ? ` · <span class="nowrap">${escHtml(r.phone)}</span>` : ""}</span>
        <span>${[r.country ? escHtml(countryName(r.country)) : "", r.city ? escHtml(r.city + (r.city_region ? ", " + r.city_region : "")) : "",
                 r.birth_date ? `<span class="nowrap">born ${escHtml(r.birth_date)}</span>` : ""].filter(Boolean).join(" · ")}</span>
        <span class="adm-muted">Asked ${escHtml(_day(r.created_at))}${r.ip_address ? ` · from ${escHtml(r.ip_address)}` : ""}</span>
        ${r.bio ? `<q>${escHtml(r.bio)}</q>` : ""}
      </div>
      <div class="adm-req-actions">
        <button class="btn btn-primary btn-sm" data-decide="approve" data-id="${r.id}">Approve</button>
        <button class="btn btn-ghost btn-sm" data-decide="reject" data-id="${r.id}">Reject</button>
      </div>
    </li>`).join("")}</ul>` : `<p class="adm-empty">Nobody is waiting.</p>`;
}

// Approve, or reject with a reason (it goes to the log). True if done.
async function _admDecide(regId, action) {
  let body = { action };
  if (action === "reject") {
    const reason = prompt("Reason for rejecting (kept in the activity log; leave empty for none):", "");
    if (reason === null) return false;
    body.admin_notes = reason.trim() || null;
  }
  try {
    await API.registrations.review(regId, body);
    return true;
  } catch (err) {
    alert(err.message);
    return false;
  }
}

async function _admLoadUsers() {
  try { _adm.users = await API.adminDashboard.users(); }
  catch (err) { el("adm-rows").innerHTML = `<tr><td colspan="8"><div class="alert alert-error">${escHtml(err.message)}</div></td></tr>`; return; }
  const c = el("adm-members-count"); c.hidden = false; c.textContent = _adm.users.length;
  const act = _adm.users.filter(u => u.is_active);
  const dark = act.filter(u => u.theme_pref === "dark").length, light = act.filter(u => u.theme_pref === "light").length;
  el("adm-themes").textContent = `Appearance of the active players: ${dark} dark, ${light} light, ${act.length - dark - light} auto.`;
  _admRenderRows();
}

function _admFold(s) { return (s || "").normalize("NFD").replace(/[̀-ͯ]/g, "").toLowerCase(); }

function _admRenderRows() {
  const want = _admFold(_adm.q.trim());
  const st = _adm.status;
  let rows = _adm.users.filter(u => !st || (st === "active" && u.is_active) || (st === "suspended" && !u.is_active)
    || (st === "staff" && (u.role === "admin" || u.role === "moderator")));
  if (want) rows = rows.filter(u => _admFold([u.name, u.email, u.phone, u.city, u.country, u.country ? countryName(u.country) : ""].join(" ")).includes(want));
  const t = s => (_isoDate(s)?.getTime() ?? -Infinity);
  const { key, dir } = _adm.sort;
  const cn = u => (u.country ? countryName(u.country) : "");
  const by = {
    name: (a, b) => a.name.localeCompare(b.name),
    country: (a, b) => (!a.country === !b.country ? cn(a).localeCompare(cn(b)) : a.country ? -dir : dir),
    email: (a, b) => (a.email || "").localeCompare(b.email || ""),
    status: (a, b) => (a.is_active === b.is_active ? 0 : a.is_active ? -1 : 1),
    rating: (a, b) => a.ratings.his - b.ratings.his,
    games: (a, b) => a.games_total - b.games_total,
    seen: (a, b) => (a.online === b.online ? t(a.last_seen_at) - t(b.last_seen_at) : a.online ? 1 : -1),
    created: (a, b) => t(a.created_at) - t(b.created_at),
  };
  rows = [...rows].sort((a, b) => dir * by[key](a, b) || a.name.localeCompare(b.name) || a.id - b.id);
  document.querySelectorAll(".adm-table th[data-col]").forEach(th => {
    if (th.dataset.col === key) th.setAttribute("aria-sort", dir > 0 ? "ascending" : "descending");
    else th.removeAttribute("aria-sort");
  });
  el("adm-shown").textContent = `${rows.length} of ${_adm.users.length} accounts`;
  el("adm-rows").innerHTML = rows.length ? rows.map(u => `
    <tr class="${u.is_active ? "" : "adm-inactive"}">
      <td><div class="adm-name"><button type="button" class="adm-edit" data-edit="${u.id}" aria-label="Edit ${escHtml(u.name)}">${escHtml(u.name)}</button>${_admRole(u.role)}</div></td>
      <td class="adm-flag">${u.country ? flagImg(u.country) + escHtml(countryName(u.country)) : "–"}${u.city ? `<small>${escHtml(u.city)}</small>` : ""}</td>
      <td class="adm-email">${escHtml(u.email)}</td>
      <td>${_admStatus(u.is_active)}</td>
      <td class="adm-num">${u.games.his ? u.ratings.his : "–"}</td>
      <td class="adm-num" title="HIS ${u.games.his} · VQ ${u.games.vq} · TM ${u.games.tm}">${u.games_total}</td>
      <td>${_admSeen(u)}</td>
      <td class="adm-date">${escHtml(_day(u.created_at))}</td>
    </tr>`).join("") : `<tr><td colspan="8" class="adm-empty">No player matches the search.</td></tr>`;
}

// ---- the account editor ----------------------------------------------------
const _ADM_FIELD = { first_name: "First name", last_name: "Last name", email: "Email", phone: "Phone", country: "Flag",
                     birth_date: "Date of birth", bio: "Bio", role: "Role", city: "City" };

function _admEditsHtml(edits) {
  if (!edits.length) return `<p class="adm-note">No changes yet.</p>`;
  const val = (f, v) => v === null || v === undefined || v === "" ? `<i class="adm-muted">(empty)</i>`
    : f === "country" ? `${flagImg(v)}${escHtml(v)}` : `<span>${escHtml(String(v))}</span>`;
  const what = e => {
    const d = e.details || {};
    if (d.field) return d.field === "bio" ? `<b>Bio</b> changed` : `<b>${escHtml(_ADM_FIELD[d.field] || d.field)}</b>: ${val(d.field, d.from)} → ${val(d.field, d.to)}`;
    return { suspended: "Account suspended", reactivated: "Account reactivated", user_created: "Account created",
             approved: "Registration approved",
             password_set: d.via === "admin" ? "Password set by an administrator" : d.via === "reset" ? "Password set with a reset link" : "Password changed in My profile",
           }[e.event] || escHtml(e.event);
  };
  return `<ol class="adm-edits">${edits.map(e => `<li>
      <span class="adm-edits-meta"><time title="${escHtml(_dayTime(e.at))}">${escHtml(_ago(e.at))}</time> · ${e.by_self ? "by the player" : e.by ? escHtml(e.by) : "System"}</span>
      <span>${what(e)}</span></li>`).join("")}</ol>`;
}

function _admEditorOverlay() {
  let ov = el("adm-editor-overlay");
  if (!ov) {
    ov = document.createElement("div");
    ov.id = "adm-editor-overlay"; ov.className = "modal-overlay"; ov.style.display = "none";
    ov.innerHTML = `<div class="modal-box adm-editor-box" role="dialog" aria-modal="true" aria-labelledby="adm-editor-h">
      <div class="modal-header"><h3 id="adm-editor-h">Edit player</h3>
        <button class="btn btn-ghost" type="button" data-close aria-label="Close">✕</button></div>
      <div id="adm-editor-body"></div></div>`;
    document.body.appendChild(ov);
    ov.addEventListener("click", e => { if (e.target === ov || e.target.closest("[data-close]")) ov.style.display = "none"; });
    document.addEventListener("keydown", e => { if (e.key === "Escape" && ov.style.display !== "none") ov.style.display = "none"; });
  }
  return ov;
}

async function openAccountEditor(id) {
  let data;
  try { data = await API.adminDashboard.user(id); }
  catch (err) { alert(err.message); return; }
  const u = data.user;
  const ov = _admEditorOverlay();
  const me = currentUser && currentUser.id === u.id;
  const today = new Date().toISOString().slice(0, 10);
  const field = (name, label, input, hint = "") =>
    `<label class="form-group adm-field"><span>${label}${hint ? ` <small>${hint}</small>` : ""}</span>${input}</label>`;
  const radio = (v, label) => `<label class="adm-choice"><input type="radio" name="role" value="${v}"${u.role === v ? " checked" : ""}${me ? " disabled" : ""}> ${label}</label>`;
  el("adm-editor-body").innerHTML = `
    <div class="adm-editor">
      <div class="adm-editor-who">
        <span class="adm-editor-flag">${u.country ? flagLgImg(u.country) : ""}</span>
        <div><b class="adm-editor-name">${escHtml(u.name)}</b>${_admRole(u.role)}
          <span class="adm-editor-meta">${_admStatus(u.is_active)} · Registered ${escHtml(_day(u.created_at))} ·
            ${u.online ? "online now" : u.last_seen_at ? "last active " + escHtml(_ago(u.last_seen_at)) : "never active"}</span>
          <span class="adm-editor-meta">Ratings HIS <b>${u.ratings.his}</b> · VQ <b>${u.ratings.vq}</b> · TM <b>${u.ratings.tm}</b> ·
            games ${u.games.his + u.games.vq + u.games.tm} · tournaments ${u.tournaments}</span>
          <span class="adm-editor-meta"><a href="/players/${u.id}" data-nav data-close>View profile</a> ·
            <a href="/log?user=${u.id}" data-nav data-close>Activity log</a>${u.registration?.ip ? ` · registration sent from ${escHtml(u.registration.ip)}` : ""}${u.theme_pref !== "auto" ? ` · ${u.theme_pref} pages` : ""}</span>
        </div>
      </div>
      <form class="adm-editor-form" id="adm-editor-form" novalidate>
        <div class="alert alert-error" id="adm-editor-alert" hidden></div>
        <div class="adm-editor-grid">
          ${field("first_name", "First name", `<input name="first_name" maxlength="50" value="${escHtml(u.first_name || "")}">`)}
          ${field("last_name", "Last name", `<input name="last_name" maxlength="50" value="${escHtml(u.last_name || "")}">`)}
          ${field("email", "Email", `<input name="email" type="email" value="${escHtml(u.email)}">`, "(used to sign in)")}
          ${field("phone", "Phone", `<input name="phone" type="tel" maxlength="30" value="${escHtml(u.phone || "")}">`)}
          <label class="form-group adm-field"><span>Flag</span>
            <span class="adm-country"><span id="adm-editor-flag">${u.country ? flagLgImg(u.country) : ""}</span>
              <select name="country"><option value="">— Choose a flag —</option>${_countryOptions(u.country || "")}</select></span></label>
          <div class="form-group adm-field"><span>City of residence <small>(the player's own: not edited here)</small></span>
            <p class="adm-readonly">${u.city ? escHtml(u.city + (u.city_region ? ", " + u.city_region : "")) : "–"}${u.timezone ? ` <small>· ${escHtml(u.timezone)}</small>` : ""}</p></div>
          ${field("birth_date", "Date of birth", `<input name="birth_date" type="date" min="1900-01-01" max="${today}" value="${escHtml(u.birth_date || "")}">`)}
          <label class="form-group adm-field adm-wide"><span>Bio</span><textarea name="bio" rows="3" maxlength="2000">${escHtml(u.bio || "")}</textarea></label>
        </div>
        <fieldset class="adm-role"><legend>Role</legend>
          <div class="adm-choices">${radio("player", "Player")}${radio("moderator", "Moderator")}${radio("admin", "Administrator")}</div>
          <p class="adm-note">${me ? "You cannot change your own role." : "A moderator registers games and runs tournaments; an administrator also has this admin area."}</p>
        </fieldset>
        <p class="adm-note">The city, the ratings, the games and the password are not edited here.</p>
        <div class="adm-editor-actions">
          <button type="submit" class="btn btn-primary">Save changes</button>
          <button type="button" class="btn btn-ghost" data-close>Cancel</button>
        </div>
      </form>
      ${me ? "" : `<div class="adm-editor-status"><span>Account: ${_admStatus(u.is_active)}</span>
        <button type="button" class="btn btn-ghost btn-sm" id="adm-editor-toggle">${u.is_active ? "Suspend" : "Reactivate"}</button></div>`}
      <section class="adm-editor-history"><h4>Recent changes</h4>${_admEditsHtml(data.edits)}</section>
    </div>`;
  ov.style.display = "flex";
  const form = el("adm-editor-form");
  const alertBox = el("adm-editor-alert");
  form.country.addEventListener("change", () => { el("adm-editor-flag").innerHTML = form.country.value ? flagLgImg(form.country.value) : ""; });
  ["first_name", "last_name"].forEach(n => form[n].addEventListener("blur", () => { form[n].value = _nameAutoCase(form[n].value.trim()); }));
  form.addEventListener("submit", async e => {
    e.preventDefault();
    alertBox.hidden = true;
    // Only what changed goes.
    const body = {};
    for (const n of ["first_name", "last_name", "email", "phone", "country", "birth_date", "bio"]) {
      const v = (form[n].value || "").trim();
      if (v !== (u[n] || "")) body[n] = v || null;
    }
    const role = form.querySelector("[name=role]:checked")?.value;
    if (role && role !== u.role) body.role = role;
    if (!Object.keys(body).length) { alertBox.textContent = "Nothing has changed."; alertBox.hidden = false; return; }
    if ("first_name" in body && !body.first_name || "last_name" in body && !body.last_name || "email" in body && !body.email) {
      alertBox.textContent = "The name and the email cannot be empty."; alertBox.hidden = false; return;
    }
    try {
      await API.users.update(u.id, body);
      ov.style.display = "none";
      _admAfterEdit();
    } catch (err) { alertBox.textContent = err.message; alertBox.hidden = false; }
  });
  el("adm-editor-toggle")?.addEventListener("click", async () => {
    if (u.is_active && !confirm(`Suspend ${u.name}? They will not be able to sign in until reactivated.`)) return;
    try {
      await API.users.update(u.id, { is_active: !u.is_active });
      ov.style.display = "none";
      _admAfterEdit();
    } catch (err) { alertBox.textContent = err.message; alertBox.hidden = false; }
  });
}

function _admAfterEdit() {
  if (_isPageActive("page-admin")) _admRefresh();
  if (_isPageActive("page-log")) _logLoad(false);
}

// ---- Maintenance (/admin/tools) ------------------------------------------------
async function loadAdminTools() {
  if (!currentUser || currentUser.role !== "admin") { navigate("page-ranking"); return; }
  const c = el("admin-tools-content");
  c.innerHTML = `
    <div class="adm">
      <section class="card adm-panel" aria-labelledby="adm-ratings-h">
        <div class="adm-panel-head"><h2 id="adm-ratings-h">Ratings</h2></div>
        <div id="adm-ratings-check"><div class="loader"><div class="spinner"></div></div></div>
        <div>
          <button class="btn btn-ghost" id="recalc-btn" onclick="recalculateRatings()">↻ Recalculate ratings</button>
          <span id="recalc-msg" class="adm-note"></span>
          <p class="adm-note">Replays every recorded game in order and rebuilds the ratings of the three titles.</p>
        </div>
      </section>
      <section class="card adm-panel" aria-labelledby="adm-backup-h">
        <div class="adm-panel-head"><h2 id="adm-backup-h">Backup</h2></div>
        <div class="adm-maint-btns">
          <button class="btn btn-ghost" onclick="downloadBackup()">⬇ Download backup</button>
          <label class="btn btn-ghost" style="cursor:pointer">⬆ Restore from backup
            <input type="file" accept=".json" style="display:none" onchange="restoreBackup(this)"></label>
        </div>
        <span id="backup-msg" class="adm-note"></span>
        <p class="adm-note">🔒 Backups are always encrypted with the server's backup key; restoring decrypts automatically and replaces all the data.</p>
      </section>
    </div>`;
  try {
    const r = (await API.adminDashboard.overview()).ratings;
    const row = (k, label) => {
      const ok = r[k] == null || Math.abs(r[k] - 5000) <= 1;
      return `<li class="${ok ? "adm-ok" : "adm-warn"}"><b>${label}</b> ${r[k] ?? "—"} <span>${ok ? "✓" : "⚠ off balance"}</span></li>`;
    };
    el("adm-ratings-check").innerHTML = `<p class="adm-note">The ratings are zero-sum: the average over all ${r.users} accounts must stay at 5000.</p>
      <ul class="adm-checks">${row("his", "HIS")}${row("vq", "VQ")}${row("tm", "TM")}</ul>`;
  } catch (err) { el("adm-ratings-check").innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`; }
}

// ---- CSV Import helpers ----
async function deletePlayer(userId, displayName) {
  if (!confirm(`Delete player "${displayName}"?\n\nThis cannot be undone.`)) return;
  try {
    await API.users.delete(userId);
    loadAdmin();
  } catch (err) {
    alert(err.message);
  }
}

// ============================================================
// Activity log (/log), modelled on the User log of /play: every entry with
// when, what (an icon and its name), whom it concerns (an account opens its
// editor), who did it (a member, the system, the player themselves) and the
// details (a field before → after, a reason, a registration as sent).
// Filtered by event, by account, by who did it and by dates; 50 at a time and
// "Show more". The filters live in the address (/log?user=12&type=rejected),
// so an account's editor opens straight on its history.
// ============================================================
const LOG_TYPES = [
  ["registration_requested", "📝", "Registration requested"],
  ["approved", "✅", "Registration approved"],
  ["rejected", "⛔", "Registration rejected"],
  ["welcome_sent", "✉️", "Welcome email"],
  ["user_created", "➕", "Account created"],
  ["profile_edited", "✏️", "Profile edited"],
  ["flag_changed", "🏳️", "Flag changed"],
  ["role_changed", "🛡️", "Role changed"],
  ["suspended", "⏸️", "Account suspended"],
  ["reactivated", "▶️", "Account reactivated"],
  ["deleted", "🗑️", "Account deleted"],
  ["password_reset_requested", "🔁", "Password reset requested"],
  ["password_set", "🔑", "Password set"],
  ["game", "🎲", "Games"],
  ["tournament", "🏆", "Tournaments"],
  ["lobby_table", "🪑", "Find a game"],
  ["achievement", "🏅", "Achievements"],
  ["import", "📥", "Imports"],
  ["user", "👤", "Accounts (older entries)"],
  ["pending_registration", "📝", "Registrations (older entries)"],
];
const LOG_PAGE = 50;
const LOG_KEYS = ["type", "user", "actor", "from", "to"];
let _log = { q: {}, offset: 0 };

function _logType(t) {
  const x = LOG_TYPES.find(([k]) => k === t);
  return x ? { icon: x[1], label: x[2] } : { icon: "•", label: t === "other" ? "Other" : t };
}

function _logVal(field, v) {
  if (v === null || v === undefined || v === "") return `<i class="adm-muted">(empty)</i>`;
  if (field === "country") return `<span class="log-val">${flagImg(v)}${escHtml(v)}</span>`;
  return `<span class="log-val">${escHtml(String(v))}</span>`;
}

function _logRegHtml(r) {
  if (!r) return "";
  const rows = [["First name", r.first_name], ["Last name", r.last_name], ["Email", r.email], ["Phone", r.phone],
    ["Flag", r.country ? flagImg(r.country) + escHtml(r.country) : ""], ["City", r.city], ["Date of birth", r.birth_date],
    ["Bio", r.bio], ["IP address", r.ip]].filter(([, v]) => v);
  if (!rows.length) return "";
  return `<details class="log-reg"><summary>The registration as sent</summary><dl>${rows.map(([k, v]) =>
    `<dt>${k}</dt><dd>${k === "Flag" ? v : escHtml(String(v))}</dd>`).join("")}</dl></details>`;
}

// What an entry says besides its type.
function _logDetails(e) {
  const d = e.details || {};
  const parts = [];
  let block = "";
  switch (e.event) {
    case "registration_requested": block = _logRegHtml(d.registration); break;
    case "rejected": parts.push(d.reason ? `Reason: <q>${escHtml(d.reason)}</q>` : `<i>no reason given</i>`); break;
    case "welcome_sent": parts.push(d.sent ? "Sent, with the link to set a password" : "Could not be sent"); break;
    case "password_set": parts.push(d.via === "admin" ? "Set by an administrator" : d.via === "reset" ? "With a reset link" : "Changed in My profile"); break;
    case "password_reset_requested": parts.push(d.sent === false ? "The email could not be sent" : "A reset link was emailed"); break;
    case "user_created": parts.push(`As ${escHtml(d.role || "player")}`); break;
    case "role_changed": case "flag_changed": case "profile_edited":
      if (d.field === "bio") parts.push(`<b>Bio</b> changed`);
      else if (d.field) parts.push(`<b>${escHtml(_ADM_FIELD[d.field] || d.field)}</b>: ${_logVal(d.field, d.from)} → ${_logVal(d.field, d.to)}`);
      break;
    case null: case undefined:
      parts.push(escHtml(e.action));   // the older and the non-account entries: their sentence
      break;
  }
  const line = parts.filter(Boolean).join(" · ");
  return (line ? `<span class="log-line">${line}</span>` : "") + block;
}

function _logSubject(e) {
  const s = e.subject;
  if (!s) return `<span class="adm-muted">—</span>`;
  const name = escHtml(s.name || `#${s.id}`);
  if (s.type === "user" && s.id && s.name) return `${s.country ? flagImg(s.country) : ""}<button type="button" class="adm-edit" data-edit="${s.id}">${name}</button>`;
  return `${s.country ? flagImg(s.country) : ""}${s.link ? `<a href="${s.link}" data-nav>${name}</a>` : name}`;
}

function _logActor(e) {
  if (e.actor) return `<button type="button" class="adm-edit" data-edit="${e.actor.id}">${escHtml(e.actor.name)}</button>`;
  if (e.details?.by === "self") return `<i>the person themselves</i>${e.actor_name ? ` (${escHtml(e.actor_name)})` : ""}`;
  return e.actor_name ? `<i>${escHtml(e.actor_name)}</i>` : `<i>System</i>`;
}

function _logRow(e) {
  const { icon, label } = _logType(e.type);
  return `<li class="log-row log-row-${escHtml(e.type)}">
      <time class="log-at" datetime="${escHtml(e.at)}">${escHtml(_dayTime(e.at))}</time>
      <span class="log-type"><span class="log-icon" aria-hidden="true">${icon}</span>${escHtml(label)}</span>
      <span class="log-subject">${_logSubject(e)}</span>
      <span class="log-actor">by ${_logActor(e)}</span>
      <span class="log-details">${_logDetails(e)}</span>
    </li>`;
}

function _logQueryOf() {
  const p = new URLSearchParams(location.search);
  const q = {};
  LOG_KEYS.forEach(k => { const v = (p.get(k) || "").trim(); if (v) q[k] = v; });
  return q;
}

function _logPath(q) {
  const p = new URLSearchParams();
  LOG_KEYS.forEach(k => { if (q[k]) p.set(k, q[k]); });
  const s = p.toString();
  return "/log" + (s ? "?" + s : "");
}

async function loadLog() {
  const cont = el("log-content");
  _log.q = _logQueryOf();
  if (!cont.querySelector(".log")) {
    cont.innerHTML = `
      <section class="card adm-panel log">
        <form class="log-filters" id="log-filters" novalidate>
          <label class="log-field"><span>Event</span>
            <select name="type"><option value="">All events</option>
              <optgroup label="Accounts">${LOG_TYPES.slice(0, 13).map(([k, i, l]) => `<option value="${k}">${i} ${l}</option>`).join("")}</optgroup>
              <optgroup label="The rest">${LOG_TYPES.slice(13).map(([k, i, l]) => `<option value="${k}">${i} ${l}</option>`).join("")}</optgroup>
            </select></label>
          <label class="log-field"><span>Account</span><input type="search" name="user" placeholder="Name, email or number" autocomplete="off"></label>
          <label class="log-field"><span>Done by</span><input type="search" name="actor" placeholder="Name, email, or “system”" autocomplete="off"></label>
          <label class="log-field log-field-date"><span>From</span><input type="date" name="from"></label>
          <label class="log-field log-field-date"><span>To</span><input type="date" name="to"></label>
          <div class="log-buttons">
            <button type="submit" class="btn btn-primary btn-sm">Filter</button>
            <button type="button" class="btn btn-ghost btn-sm" id="log-clear">Clear</button>
          </div>
        </form>
        <p class="log-summary" id="log-summary" aria-live="polite"></p>
        <ol class="log-list" id="log-list"></ol>
        <p class="log-more"><button type="button" class="btn btn-ghost btn-sm" id="log-more" hidden>Show more</button></p>
      </section>`;
    const form = el("log-filters");
    const fromForm = () => {
      const q = {};
      const fd = new FormData(form);
      LOG_KEYS.forEach(k => { const v = String(fd.get(k) || "").trim(); if (v) q[k] = v; });
      return q;
    };
    const apply = () => {
      _log.q = fromForm();
      history.replaceState({ his: true, depth: _routeDepth }, "", _logPath(_log.q));
      _logLoad(false);
    };
    form.addEventListener("submit", e => { e.preventDefault(); apply(); });
    // The menu and the dates filter at once; the searches on Enter or "Filter".
    form.querySelectorAll("select, input[type=date]").forEach(x => x.addEventListener("change", apply));
    el("log-clear").addEventListener("click", () => { form.reset(); apply(); });
    el("log-more").addEventListener("click", () => _logLoad(true));
    cont.addEventListener("click", e => {
      const b = e.target.closest("[data-edit]");
      if (b && currentUser?.role === "admin") openAccountEditor(+b.dataset.edit);
      else if (b) showPlayerProfile(+b.dataset.edit);
    });
  }
  const form = el("log-filters");
  LOG_KEYS.forEach(k => { form[k].value = _log.q[k] || ""; });
  _logLoad(false);
}

async function _logLoad(append) {
  const list = el("log-list"), more = el("log-more");
  if (!list) return;
  if (!append) { _log.offset = 0; list.innerHTML = `<li class="adm-empty">Loading…</li>`; }
  more.disabled = true;
  try {
    const r = await API.adminLog.list({ ..._log.q, limit: LOG_PAGE, offset: _log.offset });
    _log.offset += r.entries.length;
    const html = r.entries.map(_logRow).join("");
    if (append) list.insertAdjacentHTML("beforeend", html);
    else list.innerHTML = html || `<li class="adm-empty">No event matches these filters.</li>`;
    more.hidden = !r.has_more;
    const filtered = Object.keys(_log.q).length > 0;
    el("log-summary").textContent = r.total
      ? `${r.total} event${r.total === 1 ? "" : "s"}${filtered ? (r.total === 1 ? " matches" : " match") + " the filters" : ""} · showing ${_log.offset}` : "";
  } catch (err) {
    if (!append) list.innerHTML = `<li class="adm-empty">${escHtml(err.message)}</li>`;
  } finally {
    more.disabled = false;
  }
}

async function downloadBackup() {
  try {
    const res = await API.adminImport.backup();
    const blob = await res.blob();
    const cd = res.headers.get("Content-Disposition") || "";
    const fn = cd.match(/filename="([^"]+)"/)?.[1] || "his_backup.json";
    const url = URL.createObjectURL(blob);
    const a = document.createElement("a"); a.href = url; a.download = fn;
    document.body.appendChild(a); a.click(); a.remove(); URL.revokeObjectURL(url);
  } catch (err) { alert("Backup failed: " + err.message); }
}

async function restoreBackup(input) {
  const file = input.files[0];
  if (!file) return;
  if (!confirm("⚠ This will REPLACE ALL DATA in the database with the backup file.\n\nAre you sure?")) { input.value = ""; return; }
  if (!confirm("Second confirmation: all current data will be permanently replaced. Continue?")) { input.value = ""; return; }
  const msg = document.getElementById("backup-msg");
  if (msg) { msg.style.color = "var(--text-muted)"; msg.textContent = "Uploading backup…"; }
  try {
    const start = await API.adminImport.restore(file);
    // Legacy synchronous response (no background job): show it and finish.
    if (!start || !start.job_id) {
      if (msg) { msg.textContent = (start && start.message) || "Restored!"; msg.style.color = "var(--gold-light)"; }
      setTimeout(() => loadAdminTools(), 1200);
      input.value = "";
      return;
    }
    // Poll the background restore job until it finishes.
    const jobId = start.job_id;
    while (true) {
      await new Promise(r => setTimeout(r, 2500));
      let st;
      try { st = await API.adminImport.restoreStatus(jobId); }
      catch (e) { continue; }   // transient poll error → keep trying
      if (st.status === "running") {
        if (msg) msg.textContent = st.message || "Restoring…";
        continue;
      }
      if (st.status === "done") {
        if (msg) { msg.textContent = st.message || "Restored!"; msg.style.color = "var(--gold-light)"; }
        setTimeout(() => loadAdminTools(), 1500);
      } else {
        if (msg) { msg.textContent = "Error: " + (st.message || "restore failed"); msg.style.color = "#e74c3c"; }
      }
      break;
    }
  } catch (err) {
    if (msg) { msg.textContent = "Error: " + err.message; msg.style.color = "#e74c3c"; }
  }
  input.value = "";
}

async function resetForReimport() {
  if (!confirm("⚠ This will delete ALL players, games, seasons and series.\nAdmin accounts (luis@rubio.pt) are preserved.\n\nAre you sure?")) return;
  if (!confirm("Second confirmation: this action cannot be undone.\nAll non-admin data will be permanently deleted. Continue?")) return;

  const resultDiv = el("import-results");
  resultDiv.innerHTML = `<div class="alert" style="background:var(--bg-card)">
    <div class="spinner" style="display:inline-block;margin-right:0.5rem"></div> Resetting…</div>`;

  try {
    const data = await API.adminImport.reset();
    const d = data.deleted || {};
    const lines = Object.entries(d).map(([k, v]) => `<li>${escHtml(k)}: ${v} deleted</li>`).join("");
    resultDiv.innerHTML = `<div class="alert alert-success">
      <strong>Reset complete.</strong>
      <ul style="margin:0.4rem 0 0 1rem;font-size:0.9rem">${lines}</ul>
      <p style="margin-top:0.5rem;font-size:0.85rem">You can now reimport data from scratch.</p>
    </div>`;
    loadAdmin();
  } catch (err) {
    resultDiv.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function runImport(type, gameType) {
  let inputId, label;
  if (type === "series") {
    inputId = "import-series-file"; label = "series";
  } else if (type === "seasons") {
    inputId = "import-seasons-file"; label = "seasons";
  } else if (type === "players") {
    inputId = "import-players-file"; label = "players";
  } else {
    inputId = `import-${gameType}-file`; label = `${gameType.toUpperCase()} games`;
  }

  const fileInput = el(inputId);
  const resultDiv = el("import-results");

  if (!fileInput || !fileInput.files.length) {
    resultDiv.innerHTML = `<div class="alert alert-error">Please select a CSV file first.</div>`;
    return;
  }

  resultDiv.innerHTML = `<div class="alert" style="background:var(--bg-card)">
    <div class="spinner" style="display:inline-block;margin-right:0.5rem"></div> Importing…</div>`;

  try {
    let data;
    if (type === "series")         data = await API.adminImport.importSeries(fileInput.files[0]);
    else if (type === "seasons")   data = await API.adminImport.importSeasons(fileInput.files[0]);
    else if (type === "players")   data = await API.adminImport.importPlayers(fileInput.files[0]);
    else                           data = await API.adminImport.importGames(fileInput.files[0], gameType);

    let html = `<div class="alert alert-success">
      <strong>${data.imported} ${escHtml(label)} imported successfully.</strong>`;

    if (data.note) html += `<br><small>${escHtml(data.note)}</small>`;

    const withPasswords = (data.results || []).filter(r => r.temp_password);
    if (withPasswords.length) {
      html += `<details style="margin-top:0.8rem">
        <summary style="cursor:pointer;font-weight:600">
          Temp passwords for ${withPasswords.length} new player(s) — click to expand
        </summary>
        <div style="margin-top:0.5rem;font-family:monospace;font-size:0.85rem">
          ${withPasswords.map(r =>
            `<div>[${r.sequential}] <strong>${escHtml(r.name)}</strong>`
            + ` &lt;${escHtml(r.email)}&gt; → <code>${escHtml(r.temp_password)}</code></div>`
          ).join("")}
        </div>
        <p style="font-size:0.8rem;margin-top:0.4rem;color:var(--text-muted)">
          Save these now — they will not be shown again.
        </p>
      </details>`;
    }

    if (data.warnings && data.warnings.length) {
      html += `<details style="margin-top:0.8rem">
        <summary style="cursor:pointer;color:var(--warning)">${data.warnings.length} warning(s)</summary>
        <ul style="margin:0.4rem 0 0 1rem;font-size:0.85rem">
          ${data.warnings.map(w => `<li>${escHtml(w)}</li>`).join("")}
        </ul>
      </details>`;
    }

    html += `</div>`;
    resultDiv.innerHTML = html;
    fileInput.value = "";
    loadAdmin();
  } catch (err) {
    resultDiv.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function recalcRatings() {
  const resultDiv = el("import-results");
  resultDiv.innerHTML = `<div class="alert" style="background:var(--bg-card)">
    <div class="spinner" style="display:inline-block;margin-right:0.5rem"></div> Recalculating…</div>`;
  try {
    const data = await API.games.recalculate();
    resultDiv.innerHTML = `<div class="alert alert-success">${escHtml(data.message)}</div>`;
  } catch (err) {
    resultDiv.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

// ---- User modal (create / edit) ----
let editingUserId = null;

async function openUserModal(userId) {
  editingUserId = userId;
  el("user-modal-title").textContent = userId ? "Edit user" : "Create user";
  el("user-modal-overlay").style.display = "flex";

  let user = null;
  if (userId) {
    try { user = await API.users.get(userId); }
    catch (err) { alert(err.message); return; }
  }

  el("user-modal-body").innerHTML = `
    <div id="user-modal-alert"></div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.8rem">
      <div class="form-group">
        <label>First name</label>
        <input id="um-fname" value="${escHtml(user?.first_name || "")}" required>
      </div>
      <div class="form-group">
        <label>Last name</label>
        <input id="um-lname" value="${escHtml(user?.last_name || "")}" required>
      </div>
    </div>
    <div class="form-group">
      <label>Email</label>
      <input id="um-email" type="email" value="${escHtml(user?.email || "")}" required>
    </div>
    <div class="form-group">
      <label>${userId ? "New password (leave blank to keep)" : "Password"}</label>
      <input id="um-password" type="password" placeholder="${userId ? "Leave blank to keep current" : "At least 6 characters"}" ${userId ? "" : "required"} minlength="6">
    </div>
    <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.8rem">
      <div class="form-group">
        <label>Phone (optional)</label>
        <input id="um-phone" value="${escHtml(user?.phone || "")}">
      </div>
      <div class="form-group">
        <label>Country</label>
        <select id="um-country">${countrySelectOptions(user?.country || "")}</select>
      </div>
    </div>
    <div class="form-group">
      <label>Role</label>
      <select id="um-role">
        <option value="player" ${(!user || user.role === "player") ? "selected" : ""}>Player</option>
        <option value="moderator" ${user?.role === "moderator" ? "selected" : ""}>Moderator</option>
        <option value="admin" ${user?.role === "admin" ? "selected" : ""}>Admin</option>
      </select>
    </div>
    <div style="display:flex;gap:0.8rem;margin-top:1rem">
      <button class="btn btn-primary" onclick="submitUserModal()">Save</button>
      <button class="btn btn-ghost" onclick="closeUserModal()">Cancel</button>
    </div>`;
}

async function submitUserModal() {
  clearAlert("user-modal-alert");
  const body = {
    first_name: el("um-fname").value.trim(),
    last_name:  el("um-lname").value.trim(),
    email:      el("um-email").value.trim(),
    phone:      el("um-phone").value.trim() || null,
    country:    el("um-country").value || null,
    role:       el("um-role").value,
  };
  const pw = el("um-password").value;
  if (pw) body.password = pw;

  if (!body.first_name || !body.last_name || !body.email) {
    showAlert("user-modal-alert", "First name, last name and email are required."); return;
  }
  if (!editingUserId && !pw) {
    showAlert("user-modal-alert", "Password is required for new users."); return;
  }

  try {
    if (editingUserId) {
      await API.users.update(editingUserId, body);
    } else {
      await API.users.create(body);
    }
    closeUserModal();
    loadAdmin();
  } catch (err) { showAlert("user-modal-alert", err.message); }
}

function closeUserModal() {
  el("user-modal-overlay").style.display = "none";
  editingUserId = null;
}

// ---- Change password ----
async function changePassword() {
  clearAlert("pw-change-alert");
  const cur = el("pw-current").value;
  const nw  = el("pw-new").value;
  const cfm = el("pw-confirm").value;
  if (!cur || !nw) { showAlert("pw-change-alert", "All fields are required."); return; }
  if (nw !== cfm)  { showAlert("pw-change-alert", "New passwords do not match."); return; }
  if (nw.length < 6) { showAlert("pw-change-alert", "New password must be at least 6 characters."); return; }
  try {
    const res = await API.auth.changePassword({ current_password: cur, new_password: nw });
    showAlert("pw-change-alert", res.message, "success");
    el("pw-current").value = el("pw-new").value = el("pw-confirm").value = "";
  } catch (err) {
    showAlert("pw-change-alert", err.message);
  }
}

// ---- Karma ----
function _startNavPoll() {
  if (_navPollInterval) return;
  _navPollInterval = setInterval(refreshNavIndicators, 60_000);
}
function _stopNavPoll() {
  if (_navPollInterval) { clearInterval(_navPollInterval); _navPollInterval = null; }
}

async function refreshNavIndicators() {
  if (!currentUser) return;
  // Karma and lobby are fetched independently so a failure in one doesn't hide the other
  try {
    const karma = await API.karma.pending();
    pendingKarmaForms = karma;
    const ki = el("nav-karma-indicator");
    if (ki) { ki.textContent = `Karma (${karma.length})`; ki.style.display = karma.length > 0 ? "" : "none"; }
  } catch (err) {
    console.warn("[karma] pending fetch failed:", err.message);
    const ki = el("nav-karma-indicator");
    if (ki) { ki.textContent = `Karma (?)`; ki.style.display = ""; ki.title = err.message; }
  }
  try {
    const lobby = await API.lobby.list();
    const inviteCount = (lobby.my_seats || []).filter(t => t.seats?.some(s => s.user_id === currentUser.id && s.status === "invited")).length;
    const ii = el("nav-invite-indicator");
    if (ii) { ii.textContent = `Invite (${inviteCount})`; ii.style.display = inviteCount > 0 ? "" : "none"; }
  } catch (err) {
    console.warn("[lobby] list fetch failed:", err.message);
  }
  try {
    const ni = el("nav-notif-indicator");
    if (ni && currentUser?.role === "admin") {
      const counts = await API.notifications.count();
      const n = counts.unread_notifications || 0;
      ni.textContent = n === 1 ? "1 notification" : `${n} notifications`;
      ni.style.display = n > 0 ? "" : "none";
    } else if (ni) {
      ni.style.display = "none";
    }
  } catch (err) {
    console.warn("[notifications] count fetch failed:", err.message);
  }
}

async function diagKarma() {
  try {
    const [pending, debug] = await Promise.all([
      API.karma.pending(),
      apiFetch("/api/karma/debug"),
    ]);
    const lines = [`Karma pending: ${pending.length}`, ""];
    for (const g of debug.slice(0, 15)) {
      let reason = "✅ in pending";
      if (!g.in_pending) {
        if (g.status !== "completed")    reason = `❌ status=${g.status}`;
        else if (g.pre_migration)        reason = "❌ pre_migration=true";
        else if (g.already_voted)        reason = "✅ already voted";
        else if (!g.has_interval)        reason = "❌ no interval";
        else                             reason = "❌ unknown";
      }
      lines.push(`Game #${g.game_id}: ${reason}`);
    }
    alert(lines.join("\n"));
  } catch (err) {
    alert(`Diag error: ${err.message}`);
  }
}

function openKarmaModal() {
  if (pendingKarmaForms.length === 0) return;
  karmaVotes = {};
  currentKarmaGameId = pendingKarmaForms[0].game_id;
  renderKarmaForm(pendingKarmaForms[0]);
  el("karma-modal-overlay").style.display = "flex";
}

function renderKarmaForm(form) {
  const karmaGameLabel = form.external_id ? form.external_id : `#${form.game_id}`;
  el("karma-modal-title").textContent = `Karma – ${karmaGameLabel}`;
  const remaining = pendingKarmaForms.length;
  el("karma-modal-body").innerHTML = `
    <p style="color:var(--text-muted);font-size:0.88rem;margin-bottom:1rem">
      Would you play again with these players? (${remaining} game${remaining !== 1 ? "s" : ""} pending)
    </p>
    ${form.players.map(p => `
      <div class="karma-row" id="karma-row-${p.id}">
        <div class="karma-avatar">${p.name.split(" ").map(w => w[0] || "").join("").slice(0,2).toUpperCase()}</div>
        <div class="karma-name">${escHtml(p.name)}</div>
        <div class="karma-btns">
          <button class="karma-btn karma-yes-btn" id="karma-yes-${p.id}" onclick="setKarmaVote(${p.id}, true)">👍 Yes</button>
          <button class="karma-btn karma-no-btn"  id="karma-no-${p.id}"  onclick="setKarmaVote(${p.id}, false)">👎 No</button>
        </div>
      </div>`).join("")}`;
}

function setKarmaVote(targetId, value) {
  karmaVotes[targetId] = value;
  const yesBtn = el(`karma-yes-${targetId}`);
  const noBtn  = el(`karma-no-${targetId}`);
  if (yesBtn) yesBtn.classList.toggle("selected", value === true);
  if (noBtn)  noBtn.classList.toggle("selected",  value === false);
}

async function submitKarmaForm() {
  const form = pendingKarmaForms.find(f => f.game_id === currentKarmaGameId);
  if (!form) { closeKarmaModal(); return; }

  // Ensure all 5 players are voted on
  const unvoted = form.players.filter(p => karmaVotes[p.id] === undefined);
  if (unvoted.length > 0) {
    showAlert("karma-modal-body", `Please vote for all players (${unvoted.length} remaining).`);
    // Highlight unvoted rows
    unvoted.forEach(p => {
      const row = el(`karma-row-${p.id}`);
      if (row) row.style.outline = "1px solid #e74c3c";
    });
    return;
  }

  const votes = form.players.map(p => ({ target_id: p.id, would_play_again: karmaVotes[p.id] }));
  try {
    await API.karma.submit(currentKarmaGameId, { votes });
    // Remove this form from pending and show next if any
    pendingKarmaForms = pendingKarmaForms.filter(f => f.game_id !== currentKarmaGameId);
    karmaVotes = {};
    if (pendingKarmaForms.length > 0) {
      currentKarmaGameId = pendingKarmaForms[0].game_id;
      renderKarmaForm(pendingKarmaForms[0]);
    } else {
      closeKarmaModal();
    }
    const ki = el("nav-karma-indicator");
    if (ki) { ki.textContent = `Karma (${pendingKarmaForms.length})`; ki.style.display = pendingKarmaForms.length > 0 ? "" : "none"; }
    // Refresh ranking so updated karma scores show immediately
    loadRanking();
  } catch (err) {
    alert("Error submitting karma: " + err.message);
  }
}

function closeKarmaModal() {
  el("karma-modal-overlay").style.display = "none";
  karmaVotes = {};
  currentKarmaGameId = null;
}

// ============================================================
// NOTIFICATIONS
// ============================================================


// ============================================================
// LOBBY
// ============================================================

const LOBBY_FACTION_OPTIONS = (gameType, selected = "") => {
  const cfg = GAME_CONFIG[gameType] || GAME_CONFIG["his"];
  return `<option value="" ${!selected ? "selected" : ""}>— Any faction —</option>` +
    cfg.factions.map(f => `<option value="${f}" ${f === selected ? "selected" : ""}>${f.charAt(0).toUpperCase()+f.slice(1)}</option>`).join("");
};

async function loadLobby() {
  const c = el("lobby-content");
  c.innerHTML = `<div style="color:var(--text-muted)">Loading…</div>`;
  try {
    const [data, users] = await Promise.all([API.lobby.list(), API.users.list()]);
    const eligibleUsers = (users || [])
      .sort((a,b) => a.display_name.localeCompare(b.display_name));
    _lobbyUsers = eligibleUsers;
    _lobbyUsersByName = {};
    _lobbyCreateInvites = [];
    eligibleUsers.forEach(u => { _lobbyUsersByName[u.display_name] = u.id; });

    const gt = currentGame || "his";
    const mySeats      = (data.my_seats      || []).filter(t => t.game_type === gt);
    const available    = (data.available     || []).filter(t => t.game_type === gt);
    const staffVisible = (data.staff_visible || []).filter(t => t.game_type === gt);

    c.innerHTML = `
      <div class="game-tabs" style="margin-bottom:1rem">${gameTabs("setCurrentGame")}</div>
      ${renderMyLobbyTables(mySeats)}
      ${renderAvailableTables(available, gt)}
      ${renderStaffVisibleTables(staffVisible)}
      ${renderCreateTableForm(eligibleUsers)}
    `;
  } catch (err) {
    c.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function renderLobbyTable(t, showActions, joinable = true) {
  const cfg = GAME_CONFIG[t.game_type] || GAME_CONFIG["his"];
  const confirmedSeats = t.seats.filter(s => s.status === "confirmed");
  const invitedSeats   = t.seats.filter(s => s.status === "invited");
  const filled = confirmedSeats.length + invitedSeats.length;
  const myConfirmed = t.seats.find(s => s.user_id === currentUser?.id && s.status === "confirmed");
  const myInvited   = t.seats.find(s => s.user_id === currentUser?.id && s.status === "invited");
  const isStaffUser = currentUser?.role === "admin" || currentUser?.role === "moderator";

  const seatRows = t.seats.map(s => {
    const isMe = s.user_id === currentUser?.id;
    const canRemove = !isMe && t.status === "open" && (
      isStaffUser || (myConfirmed && s.status === "invited")
    );
    return `
    <div style="display:flex;align-items:center;gap:0.5rem;padding:0.25rem 0">
      ${s.faction ? factionBadge(s.faction, t.game_type) : `<span style="color:var(--text-muted);font-size:0.8rem">Any faction</span>`}
      <span class="clickable-link" onclick="showPlayerProfile(${s.user_id})" title="View profile">${escHtml(s.user_name)}</span>
      <span class="badge" style="font-size:0.7rem;background:${s.status==='confirmed'?'#27ae60':'#e67e22'};color:#fff;padding:0.1rem 0.4rem;border-radius:4px">${s.status}</span>
      ${canRemove ? `<button class="btn btn-ghost" style="font-size:0.7rem;padding:0.1rem 0.4rem;color:#e74c3c;margin-left:auto" onclick="lobbyKickSeat(${t.id},${s.user_id})" title="Remove player from table">✕ Remove</button>` : ""}
    </div>`;
  }).join("");

  const emptySlots = t.total_seats - filled;
  const emptyHtml  = emptySlots > 0
    ? `<div style="color:var(--text-muted);font-size:0.85rem;padding:0.2rem 0">${emptySlots} open slot${emptySlots!==1?'s':''}</div>`
    : "";

  const reqs = [];
  if (t.min_karma  != null) reqs.push(`Karma ≥ ${t.min_karma}%`);
  if (t.min_rating != null) reqs.push(`Rating ≥ ${t.min_rating}`);

  const seatedIds = new Set(t.seats.filter(s => s.status !== "declined").map(s => s.user_id));
  const invitableUsers = _lobbyUsers.filter(u => !seatedIds.has(u.id));
  const inviteDatalistOpts = invitableUsers.map(u => `<option value="${escHtml(u.display_name)}"></option>`).join("");

  const staffEditPanel = isStaffUser && t.status === "open" ? `
    <div id="lobby-edit-panel-${t.id}" style="display:none;margin-top:0.75rem;padding:0.75rem;border:1px solid var(--border);border-radius:6px;background:var(--bg-card2)">
      <div id="lobby-edit-alert-${t.id}"></div>
      <div style="font-size:0.85rem;font-weight:600;margin-bottom:0.4rem">Edit table</div>
      <div style="display:grid;gap:0.5rem">
        <label style="font-size:0.85rem">Description
          <input id="lobby-edit-desc-${t.id}" type="text" class="input" autocomplete="off" style="width:100%;font-size:0.85rem;margin-top:0.2rem" value="${escHtml(t.description || '')}" placeholder="Table description…">
        </label>
        <div style="display:flex;gap:0.75rem;flex-wrap:wrap">
          <label style="font-size:0.85rem">Min karma %
            <input id="lobby-edit-karma-${t.id}" type="number" class="input" style="width:80px;font-size:0.85rem;margin-top:0.2rem;display:block" value="${t.min_karma ?? ''}" placeholder="—" min="0" max="100">
          </label>
          <label style="font-size:0.85rem">Min rating
            <input id="lobby-edit-rating-${t.id}" type="number" class="input" style="width:90px;font-size:0.85rem;margin-top:0.2rem;display:block" value="${t.min_rating ?? ''}" placeholder="—" min="0">
          </label>
        </div>
        <div style="display:flex;gap:0.5rem;margin-top:0.1rem">
          <button class="btn btn-primary" style="font-size:0.85rem" onclick="lobbyEditSave(${t.id})">Save</button>
          <button class="btn btn-ghost" style="font-size:0.85rem" onclick="lobbyToggleEdit(${t.id})">Cancel</button>
        </div>
      </div>
      ${invitableUsers.length > 0 ? `
      <hr style="margin:0.75rem 0;border-color:var(--border)">
      <div style="font-size:0.85rem;font-weight:600;margin-bottom:0.4rem">Invite player</div>
      <div id="lobby-invite-alert-${t.id}"></div>
      <div style="display:flex;gap:0.5rem;flex-wrap:wrap;align-items:center">
        <input id="lobby-invite-user-${t.id}" type="text" list="lobby-invite-list-${t.id}" class="input"
          style="font-size:0.85rem;padding:0.35rem;flex:1;min-width:140px" placeholder="Type a name…" autocomplete="off">
        <datalist id="lobby-invite-list-${t.id}">${inviteDatalistOpts}</datalist>
        <button class="btn btn-primary" style="font-size:0.85rem" onclick="lobbyInvitePlayer(${t.id})">Invite</button>
      </div>` : `<p style="font-size:0.82rem;color:var(--text-muted);margin:0.5rem 0 0">All eligible players are already seated.</p>`}
    </div>` : "";

  let actionsHtml = "";
  if (showActions) {
    if (myInvited) {
      actionsHtml = `
        <div id="lobby-respond-alert-${t.id}"></div>
        <div style="display:flex;gap:0.5rem;flex-wrap:wrap;margin-top:0.5rem">
          <select id="lobby-respond-faction-${t.id}" style="font-size:0.85rem;padding:0.3rem">${LOBBY_FACTION_OPTIONS(t.game_type, myInvited.faction || "")}</select>
          <button class="btn btn-primary" style="font-size:0.85rem" onclick="lobbyRespond(${t.id},true)">✓ Accept</button>
          <button class="btn btn-ghost"   style="font-size:0.85rem;color:#e74c3c" onclick="lobbyRespond(${t.id},false)">✗ Decline</button>
        </div>`;
    } else if (myConfirmed) {
      actionsHtml = `<button class="btn btn-ghost" style="margin-top:0.5rem;font-size:0.85rem;color:#e74c3c" onclick="lobbyLeave(${t.id})">↩ Leave table</button>`;
    } else if (joinable && t.status === "open" && filled < t.total_seats) {
      actionsHtml = `
        <div id="lobby-join-alert-${t.id}"></div>
        <div style="display:flex;gap:0.5rem;flex-wrap:wrap;margin-top:0.5rem;align-items:center">
          <select id="lobby-join-faction-${t.id}" style="font-size:0.85rem;padding:0.3rem">${LOBBY_FACTION_OPTIONS(t.game_type)}</select>
          <button class="btn btn-primary" style="font-size:0.85rem" onclick="lobbyJoin(${t.id})">Join</button>
        </div>`;
    }
    if (isStaffUser && t.status === "open") {
      actionsHtml += `
        <div style="margin-top:0.5rem;display:flex;gap:0.5rem;flex-wrap:wrap">
          <button class="btn btn-ghost" style="font-size:0.8rem" onclick="lobbyToggleEdit(${t.id})">✎ Edit table</button>
          <button class="btn btn-ghost" style="font-size:0.8rem;color:#e74c3c" onclick="lobbyCancel(${t.id})">✕ Cancel table</button>
        </div>
        ${staffEditPanel}`;
    }
  }

  return `<div class="card" style="margin-bottom:1rem;padding:1rem">
    <div style="display:flex;flex-wrap:wrap;gap:0.5rem;align-items:center;margin-bottom:0.5rem">
      <span class="game-type-badge">${(cfg.shortName||t.game_type).toUpperCase()}</span>
      <strong>${escHtml(t.code)}</strong>
      <span style="color:var(--text-muted);font-size:0.85rem">by ${escHtml(t.created_by_name)}</span>
      <span style="color:var(--text-muted);font-size:0.82rem">${formatDate(t.created_at)}</span>
      ${t.status !== "open" ? `<span class="badge" style="background:#555;color:#fff;font-size:0.75rem;padding:0.1rem 0.4rem;border-radius:4px">${t.status}</span>` : ""}
    </div>
    ${t.description ? `<p style="font-style:italic;margin:0.3rem 0;font-size:0.88rem">${escHtml(t.description)}</p>` : ""}
    ${reqs.length ? `<p style="font-size:0.82rem;color:var(--text-muted);margin:0.2rem 0">Requirements: ${reqs.join(" · ")}</p>` : ""}
    <div style="margin:0.5rem 0">${seatRows}${emptyHtml}</div>
    ${t.game_id ? `<a href="#" onclick="closeNotifPanel();showGameDetail(${t.game_id})" style="font-size:0.85rem">▶ View started game</a>` : ""}
    ${actionsHtml}
  </div>`;
}

function renderMyLobbyTables(tables) {
  if (!tables.length) return "";
  return `<h3 style="margin-bottom:0.5rem">Your tables</h3>
    ${tables.map(t => renderLobbyTable(t, true)).join("")}`;
}

function _lobbyAsyncNote(gameType) {
  const tool = gameType === "his" ? "ACTS" : "CASTLE";
  return `<div style="margin-bottom:1rem;padding:0.6rem 0.9rem;background:var(--bg-card2);border-left:3px solid var(--gold-dark);border-radius:4px;font-size:0.88rem;color:var(--text-muted)">
  🎮 Games are played <strong>asynchronously</strong> via <strong>WhatsApp + ${tool} + Vassal</strong> unless the table description says otherwise.
</div>`;
}

function renderAvailableTables(tables, gameType) {
  const gtLabel = (GAME_CONFIG[gameType]?.shortName || gameType || "").toUpperCase();
  const note = _lobbyAsyncNote(gameType);
  if (!tables.length) return `${note}<div class="card" style="margin-bottom:1.5rem;padding:1rem;color:var(--text-muted)">No more ${gtLabel} tables available right now. Create one below!</div>`;
  return `${note}<h3 style="margin-bottom:0.5rem">Open tables</h3>
    ${tables.map(t => renderLobbyTable(t, true)).join("")}`;
}

// Visible only to admins/moderators: open tables you can't join (full or below
// karma/rating bar). Staff still see edit/cancel/invite via renderLobbyTable.
function renderStaffVisibleTables(tables) {
  if (!tables.length) return "";
  return `<h3 style="margin-bottom:0.5rem;color:var(--gold-light)">Other open tables <span style="font-size:0.75rem;color:var(--text-muted);font-weight:normal">— staff view</span></h3>
    ${tables.map(t => renderLobbyTable(t, true, false)).join("")}`;
}

function renderCreateTableForm(eligibleUsers) {
  const gt = currentGame || "his";
  const gtLabel = (GAME_CONFIG[gt]?.name || gt.toUpperCase());
  const userOpts = eligibleUsers.map(u =>
    `<option value="${escHtml(u.display_name)}"></option>`
  ).join("");

  return `<h3 style="margin-bottom:0.5rem">Create a new ${gtLabel} table</h3>
  <div class="card" style="padding:1rem">
    <div id="lobby-create-alert"></div>
    <div style="display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:0.8rem">
      <div class="form-group" style="margin:0">
        <label>Your faction (optional)</label>
        <select id="lobby-create-faction">${LOBBY_FACTION_OPTIONS(gt)}</select>
      </div>
      <div class="form-group" style="margin:0">
        <label>Min karma score (%)</label>
        <input id="lobby-create-min-karma" type="number" min="0" max="100" placeholder="e.g. 70" style="width:100%">
      </div>
      <div class="form-group" style="margin:0">
        <label>Min rating</label>
        <input id="lobby-create-min-rating" type="number" min="0" placeholder="e.g. 4800" style="width:100%">
      </div>
    </div>
    <div class="form-group" style="margin-top:0.8rem">
      <label>Description / comments</label>
      <input id="lobby-create-desc" type="text" autocomplete="off" readonly onfocus="this.removeAttribute('readonly')" placeholder='e.g. "Async game", "Live session on June 19 at 15:00 London", "Newbie-friendly, 2+ moves/day"' style="width:100%">
    </div>
    <div class="form-group" style="margin-top:0.8rem">
      <label>Invite players (optional)</label>
      <div id="lobby-invite-chips" style="display:flex;flex-wrap:wrap;gap:0.4rem;margin-bottom:0.4rem"></div>
      <input type="text" id="lobby-create-invite-input" list="lobby-create-invite-list"
        placeholder="Type a name and select…" autocomplete="off" readonly onfocus="this.removeAttribute('readonly')"
        style="width:100%;font-size:0.88rem" oninput="onLobbyInviteInput()">
      <datalist id="lobby-create-invite-list">${userOpts}</datalist>
    </div>
    <button class="btn btn-primary" style="margin-top:0.8rem" onclick="lobbyCreate()">🎯 Create table</button>
  </div>`;
}

function onLobbyInviteInput() {
  const input = el("lobby-create-invite-input");
  if (!input) return;
  const name = input.value;
  const userId = _lobbyUsersByName[name];
  if (!userId) return;
  if (!_lobbyCreateInvites.find(u => u.id === userId)) {
    _lobbyCreateInvites.push({ id: userId, name });
    renderLobbyCreateChips();
    updateLobbyCreateDatalist();
  }
  input.value = "";
}

function removeLobbyCreateInvite(userId) {
  _lobbyCreateInvites = _lobbyCreateInvites.filter(u => u.id !== userId);
  renderLobbyCreateChips();
  updateLobbyCreateDatalist();
}

function renderLobbyCreateChips() {
  const container = el("lobby-invite-chips");
  if (!container) return;
  container.innerHTML = _lobbyCreateInvites.map(u =>
    `<span style="display:inline-flex;align-items:center;gap:0.3rem;background:var(--gold-dark);color:var(--bg-dark);border-radius:20px;padding:0.2rem 0.6rem;font-size:0.82rem;font-weight:600">
      ${escHtml(u.name)}
      <button onclick="removeLobbyCreateInvite(${u.id})" style="background:none;border:none;cursor:pointer;color:inherit;padding:0;font-size:1rem;line-height:1;opacity:0.7" title="Remove">×</button>
    </span>`
  ).join("");
}

function updateLobbyCreateDatalist() {
  const dl = document.getElementById("lobby-create-invite-list");
  if (!dl) return;
  const selectedIds = new Set(_lobbyCreateInvites.map(u => u.id));
  dl.innerHTML = _lobbyUsers
    .filter(u => !selectedIds.has(u.id))
    .map(u => `<option value="${escHtml(u.display_name)}"></option>`)
    .join("");
}

async function lobbyCreate() {
  const gt       = currentGame || "his";
  const faction  = el("lobby-create-faction")?.value || null;
  const minKarma = el("lobby-create-min-karma")?.value ? parseFloat(el("lobby-create-min-karma").value) : null;
  const minRating= el("lobby-create-min-rating")?.value ? parseFloat(el("lobby-create-min-rating").value) : null;
  const desc    = el("lobby-create-desc")?.value?.trim() || null;
  const invites = _lobbyCreateInvites.map(u => u.id);

  try {
    await API.lobby.create({ game_type: gt, faction, min_karma: minKarma, min_rating: minRating, description: desc, invited_user_ids: invites });
    loadLobby();
    refreshNavIndicators();
  } catch (err) {
    const alertEl = el("lobby-create-alert");
    if (alertEl) alertEl.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function lobbyJoin(tableId) {
  const faction  = el(`lobby-join-faction-${tableId}`)?.value || null;
  const alertEl  = el(`lobby-join-alert-${tableId}`);
  try {
    await API.lobby.join(tableId, { faction });
    loadLobby();
    refreshNavIndicators();
  } catch (err) {
    if (alertEl) alertEl.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function lobbyRespond(tableId, accept) {
  const faction  = el(`lobby-respond-faction-${tableId}`)?.value || null;
  const alertEl  = el(`lobby-respond-alert-${tableId}`);
  try {
    await API.lobby.respond(tableId, { accept, faction: accept ? faction : null });
    loadLobby();
    refreshNavIndicators();
  } catch (err) {
    if (alertEl) alertEl.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

async function lobbyLeave(tableId) {
  if (!confirm("Leave this table? If you're the last player, the table will be cancelled.")) return;
  try {
    await API.lobby.leave(tableId);
    loadLobby();
  } catch (err) { alert(err.message); }
}

async function lobbyKickSeat(tableId, userId) {
  try {
    await API.lobby.kickSeat(tableId, userId);
    loadLobby();
    refreshNavIndicators();
  } catch (err) { alert(err.message); }
}

async function lobbyCancel(tableId) {
  if (!confirm("Cancel this table? All players will be removed.")) return;
  try {
    await API.lobby.cancel(tableId);
    loadLobby();
    refreshNavIndicators();
  } catch (err) { alert(err.message); }
}

function lobbyToggleEdit(tableId) {
  const panel = document.getElementById(`lobby-edit-panel-${tableId}`);
  if (panel) panel.style.display = panel.style.display === "none" ? "block" : "none";
}

async function lobbyEditSave(tableId) {
  const alertEl = document.getElementById(`lobby-edit-alert-${tableId}`);
  const descEl  = document.getElementById(`lobby-edit-desc-${tableId}`);
  const karmaEl = document.getElementById(`lobby-edit-karma-${tableId}`);
  const ratingEl = document.getElementById(`lobby-edit-rating-${tableId}`);
  if (!descEl) return;
  const body = {
    description: descEl.value.trim() || null,
    min_karma:   karmaEl.value !== "" ? parseFloat(karmaEl.value) : null,
    min_rating:  ratingEl.value !== "" ? parseFloat(ratingEl.value) : null,
  };
  try {
    await API.lobby.edit(tableId, body);
    loadLobby();
  } catch (err) {
    if (alertEl) alertEl.innerHTML = `<div class="alert alert-error" style="font-size:0.85rem">${escHtml(err.message)}</div>`;
  }
}

async function lobbyInvitePlayer(tableId) {
  const alertEl = document.getElementById(`lobby-invite-alert-${tableId}`);
  const input = document.getElementById(`lobby-invite-user-${tableId}`);
  if (!input) return;
  const typed = input.value.trim();
  if (!typed) { if (alertEl) alertEl.innerHTML = `<div class="alert alert-error" style="font-size:0.85rem">Please type a player name.</div>`; return; }
  const userId = _lobbyUsersByName[typed];
  if (!userId) { if (alertEl) alertEl.innerHTML = `<div class="alert alert-error" style="font-size:0.85rem">No player found with that name. Select from the suggestions.</div>`; return; }
  try {
    await API.lobby.invite(tableId, { user_id: userId });
    loadLobby();
    refreshNavIndicators();
  } catch (err) {
    if (alertEl) alertEl.innerHTML = `<div class="alert alert-error" style="font-size:0.85rem">${escHtml(err.message)}</div>`;
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// STATS PAGE
// ─────────────────────────────────────────────────────────────────────────────

// Charts speak the site's typography and ink.
if (window.Chart) {
  Chart.defaults.font.family = "'Source Sans 3', system-ui, sans-serif";
  Chart.defaults.color = "#4f463a";
  Chart.defaults.borderColor = "rgba(33, 28, 22, 0.10)";
}

const _FACTION_COLORS = {
  ottoman:    "#009d4c", hapsburg:   "#fbe559", england:    "#e54640",
  france:     "#0090cf", papacy:     "#7b4d96", protestant: "#a0744f",
  spain:      "#fbe559", hre:        "#2b2620",
  muslim:     "#009d4c", portugal:   "#992d5f",
  "protestant-vq": "#f7941d",
};

function _factionColor(f) {
  const key = GAME_CONFIG[_statsGame]?.factionColorKey?.[f] || f;
  return _FACTION_COLORS[key] || _FACTION_COLORS[f] || "#888";
}

function _statsGameTabs(active) {
  return ["his","vq","tm"].map(gt => {
    const cfg = GAME_CONFIG[gt];
    return `<button class="game-tab${active === gt ? " active" : ""}"
      onclick="setStatsGame('${gt}')">${cfg.shortName}</button>`;
  }).join("");
}

function setStatsGame(gt) {
  _statsGame = gt;
  loadStats();
}

function _statsSkilledControls() {
  return `<div class="skilled-filter stats-skilled-filter" title="Only count games where every player's current rating is above the threshold">
    <input type="checkbox" ${_statsSkilled ? "checked" : ""} onchange="toggleStatsSkilled(this.checked)">
    Skilled tables only
    <input type="number" step="100" value="${_statsMinRating}"
      ${_statsSkilled ? "" : "disabled"}
      onchange="setStatsMinRating(this.value)"
      title="Minimum current rating every player must exceed">
  </div>`;
}

function toggleStatsSkilled(on) {
  _statsSkilled = on;
  loadStats();
}

function setStatsMinRating(v) {
  const n = parseInt(v, 10);
  _statsMinRating = Number.isNaN(n) ? 5000 : n;
  if (_statsSkilled) loadStats();
}

let _statsData = null;   // cached for drill-down

async function loadStats() {
  const cont = el("stats-content");
  if (!cont) return;
  cont.innerHTML = `<div class="card"><div class="game-tabs">${_statsGameTabs(_statsGame)}</div>${_statsSkilledControls()}<div class="loader"><div class="spinner"></div> Loading…</div></div>`;
  Object.values(_statsCharts).forEach(ch => { try { ch.destroy(); } catch {} });
  _statsCharts = {};
  _statsData = null;

  try {
    const data = await API.stats.get(_statsGame, _statsSkilled, _statsMinRating);
    _statsData  = data;
    const cfg   = GAME_CONFIG[_statsGame];

    if (data.total_games === 0) {
      cont.innerHTML = `<div class="card"><div class="game-tabs">${_statsGameTabs(_statsGame)}</div>${_statsSkilledControls()}
        <p style="color:var(--text-muted);margin-top:1rem">${_statsSkilled ? `No ${cfg.name} games match the skilled-tables filter (rating > ${_statsMinRating}).` : `No completed ${cfg.name} games yet.`}</p></div>`;
      return;
    }

    const factionNamesArr  = cfg.factions.map(f => cfg.factionNames[f] || f);
    const factionColorsArr = cfg.factions.map(f => _factionColor(f));
    const vtTypes  = data.victory_type_stats.map(v => v.type);
    const vtLabels = vtTypes.map(vt => ALL_VICTORY_TYPES[vt] || vt);
    const vtData   = data.victory_type_stats.map(v => v.count);
    const vtColors = ["#24507a","#a3241c","#6b3d6e","#b88a2e","#2f6b3a","#8a7a62"];
    const turnNums    = data.turn_stats.map(t => t.turn);
    const turnLabels  = turnNums.map(t => `Turn ${t}`);
    const turnData    = data.turn_stats.map(t => t.count);

    cont.innerHTML = `
      <div class="card">
        <div class="game-tabs">${_statsGameTabs(_statsGame)}</div>
        ${_statsSkilledControls()}
        <p style="color:var(--text-muted);margin:0.5rem 0 1.2rem;font-size:0.9rem">
          Based on <strong>${data.total_games}</strong> completed ${cfg.name} games${_statsSkilled ? ` on skilled tables (all players rated > ${_statsMinRating})` : ""}.
          <span style="font-size:0.8rem;margin-left:0.5rem;color:var(--gold-light)">Click any bar or segment to drill down.</span>
        </p>
        <div class="stats-charts-grid">
          <div class="stats-chart-card">
            <h4>Faction win rate</h4>
            <canvas id="chart-faction" height="220"></canvas>
          </div>
          <div class="stats-chart-card">
            <h4>Victory type distribution</h4>
            <canvas id="chart-vtype" height="220"></canvas>
          </div>
          <div class="stats-chart-card">
            <h4>Turn when game ended</h4>
            <canvas id="chart-turn" height="220"></canvas>
          </div>
        </div>
        <div id="stats-detail" style="margin-top:1.2rem"></div>
      </div>`;

    requestAnimationFrame(() => {
      const fc = el("chart-faction");
      if (fc) {
        _statsCharts.faction = new Chart(fc, {
          type: "bar",
          data: {
            labels: factionNamesArr,
            datasets: [{ label: "Wins",
              data: cfg.factions.map(f => data.faction_stats.find(fs=>fs.faction===f)?.wins||0),
              backgroundColor: factionColorsArr, borderRadius: 4 }]
          },
          options: {
            indexAxis: "y",
            onClick: (_, items) => { if (items.length) _statsShowDetail("faction", cfg.factions[items[0].index], data, cfg); },
            plugins: { legend: { display: false },
              tooltip: { callbacks: { label: ctx => ` ${ctx.raw} wins (${data.faction_stats[ctx.dataIndex]?.win_pct||0}%)` }}},
            scales: { x: { beginAtZero: true, ticks: { precision: 0 } } },
          }
        });
      }

      const vc = el("chart-vtype");
      if (vc && vtData.length) {
        _statsCharts.vtype = new Chart(vc, {
          type: "doughnut",
          data: { labels: vtLabels, datasets: [{ data: vtData, backgroundColor: vtColors, borderWidth: 2, borderColor: "#fffcf5" }] },
          options: {
            onClick: (_, items) => { if (items.length) _statsShowDetail("vtype", vtTypes[items[0].index], data, cfg); },
            plugins: {
              legend: { position: "bottom", labels: { font: { size: 11 }, boxWidth: 14 } },
              tooltip: { callbacks: { label: ctx => ` ${ctx.raw} games (${data.victory_type_stats[ctx.dataIndex]?.pct||0}%)` }},
            }
          }
        });
      }

      const tc = el("chart-turn");
      if (tc && turnData.length) {
        _statsCharts.turn = new Chart(tc, {
          type: "bar",
          data: { labels: turnLabels,
            datasets: [{ label: "Games", data: turnData, backgroundColor: "#a3241c", borderRadius: 3 }] },
          options: {
            onClick: (_, items) => { if (items.length) _statsShowDetail("turn", turnNums[items[0].index], data, cfg); },
            plugins: { legend: { display: false },
              tooltip: { callbacks: { label: ctx => ` ${ctx.raw} games (${data.turn_stats[ctx.dataIndex]?.pct||0}%)` }}},
            scales: { y: { beginAtZero: true, ticks: { precision: 0 } } },
          }
        });
      }
    });

  } catch (err) {
    cont.innerHTML = `<div class="card"><div class="game-tabs">${_statsGameTabs(_statsGame)}</div>
      <div class="alert alert-error" style="margin-top:1rem">${escHtml(err.message)}</div></div>`;
  }
}

function _statsShowDetail(type, key, data, cfg) {
  const panel = el("stats-detail");
  if (!panel) return;

  const pct = (n, total) => total ? Math.round(n / total * 100) : 0;
  const bar = (n, max, color) => max
    ? `<div style="display:inline-block;width:${Math.round(n/max*120)}px;height:10px;background:${color};border-radius:3px;vertical-align:middle;margin-right:4px"></div>`
    : "";

  let html = "";

  if (type === "faction") {
    const fStats  = data.faction_stats.find(fs => fs.faction === key) || {};
    const fByV    = data.faction_by_victory[key] || {};
    const fByT    = data.faction_by_turn[key]?.distribution || {};
    const wins    = fStats.wins || 0;
    const avgT    = data.faction_avg_turn?.[key];
    const name    = cfg.factionNames[key] || key;

    const vtRows = data.victory_type_stats.map(v => {
      const n = fByV[v.type] || 0;
      return `<tr>
        <td>${ALL_VICTORY_TYPES[v.type] || v.type}</td>
        <td>${bar(n, wins, _factionColor(key))}<strong>${n}</strong></td>
        <td style="color:var(--muted)">${pct(n, wins)}%</td>
      </tr>`;
    }).join("");

    const turnRows = Object.entries(fByT).sort((a,b)=>a[0]-b[0]).map(([t,n]) =>
      `<tr><td>Turn ${t}</td><td>${bar(n, wins, _factionColor(key))}<strong>${n}</strong></td><td style="color:var(--muted)">${pct(n,wins)}%</td></tr>`
    ).join("");

    html = `<div class="stats-detail-panel">
      <div class="stats-detail-header">${factionBadge(key, _statsGame)} ${escHtml(name)} — ${wins} win${wins!==1?"s":""} out of ${data.total_games} games (${fStats.win_pct||0}%)${avgT!=null?` · avg ending turn: ${avgT}`:""}
        <button class="btn btn-ghost" style="float:right;padding:0.2rem 0.6rem;font-size:0.8rem" onclick="el('stats-detail').innerHTML=''">✕</button>
      </div>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:1rem;margin-top:0.8rem">
        <div>
          <h5 style="color:var(--gold-light);margin-bottom:0.4rem">By victory type</h5>
          <table class="stats-detail-table"><tbody>${vtRows}</tbody></table>
        </div>
        <div>
          <h5 style="color:var(--gold-light);margin-bottom:0.4rem">By turn</h5>
          <table class="stats-detail-table"><tbody>${turnRows || "<tr><td colspan='3' style='color:var(--muted)'>No data</td></tr>"}</tbody></table>
        </div>
      </div>
    </div>`;

  } else if (type === "vtype") {
    const vtStat  = data.victory_type_stats.find(v => v.type === key) || {};
    const total   = vtStat.count || 0;
    const label   = ALL_VICTORY_TYPES[key] || key;
    const fRows   = cfg.factions.map(f => {
      const n = (data.faction_by_victory[f] || {})[key] || 0;
      return { f, n };
    }).sort((a,b)=>b.n-a.n).map(({f,n}) =>
      `<tr>
        <td>${factionBadge(f, _statsGame)} ${cfg.factionNames[f]||f}</td>
        <td>${bar(n, total, _factionColor(f))}<strong>${n}</strong></td>
        <td style="color:var(--muted)">${pct(n,total)}%</td>
      </tr>`
    ).join("");

    html = `<div class="stats-detail-panel">
      <div class="stats-detail-header">${escHtml(label)} — ${total} game${total!==1?"s":""} (${vtStat.pct||0}% of all games)
        <button class="btn btn-ghost" style="float:right;padding:0.2rem 0.6rem;font-size:0.8rem" onclick="el('stats-detail').innerHTML=''">✕</button>
      </div>
      <h5 style="color:var(--gold-light);margin:0.8rem 0 0.4rem">Wins by faction</h5>
      <table class="stats-detail-table"><tbody>${fRows}</tbody></table>
    </div>`;

  } else if (type === "turn") {
    const turnStat = data.turn_stats.find(t => t.turn === key) || {};
    const total    = turnStat.count || 0;
    const fRows    = cfg.factions.map(f => {
      const n = (data.faction_by_turn[f]?.distribution || {})[key] || 0;
      return { f, n };
    }).sort((a,b)=>b.n-a.n).map(({f,n}) =>
      `<tr>
        <td>${factionBadge(f, _statsGame)} ${cfg.factionNames[f]||f}</td>
        <td>${bar(n, total, _factionColor(f))}<strong>${n}</strong></td>
        <td style="color:var(--muted)">${pct(n,total)}%</td>
      </tr>`
    ).join("");

    html = `<div class="stats-detail-panel">
      <div class="stats-detail-header">Turn ${key} — ${total} game${total!==1?"s":""} ended here (${turnStat.pct||0}% of all games)
        <button class="btn btn-ghost" style="float:right;padding:0.2rem 0.6rem;font-size:0.8rem" onclick="el('stats-detail').innerHTML=''">✕</button>
      </div>
      <h5 style="color:var(--gold-light);margin:0.8rem 0 0.4rem">Wins by faction</h5>
      <table class="stats-detail-table"><tbody>${fRows || "<tr><td colspan='3' style='color:var(--muted)'>No data</td></tr>"}</tbody></table>
    </div>`;
  }

  panel.innerHTML = html;
  panel.scrollIntoView({ behavior: "smooth", block: "nearest" });
}


// ─────────────────────────────────────────────────────────────────────────────
// HELP PAGE
//
// MIGRATION (refactor of the old single-document Help):
//   • Old: /page-help rendered a single linear HTML block per game tab,
//     mixing onboarding ("Quick Start") and reference. Built with inline
//     `style="…"` attributes and a hardcoded Hapsburg color (#c8a800).
//   • New: each game tab leads to a per-game two-mode interface — a
//     chooser screen, a "Learn to play" mode (chapters with sidebar /
//     scroll-spy / prev–next), and a "Glossary & Quick Reference" mode
//     (live search + copy-anchor buttons + always-visible reference
//     tables). HIS now ships full content (intro + 11 chapters + ~107
//     glossary entries + action and combat reference tables); VQ and TM
//     render an "in preparation" placeholder.
//   • State (last game tab + per-game last mode) is persisted in
//     localStorage. Reading progress is intentionally NOT persisted.
//   • All inline styles in the help markup were removed and replaced by
//     CSS classes; the Hapsburg accent color now uses var(--hapsburg).
//   • Cross-mode anchor links (e.g. a glossary entry pointing at a
//     LEARN chapter) automatically switch mode and then scroll. Direct
//     URL hashes like /#g-cp deep-link into the right mode on first
//     open.
//   • Removed: the old _helpContent(gt) per-game "Quick Start" block
//     (replaced by the chapter / glossary architecture).
// ─────────────────────────────────────────────────────────────────────────────

let _helpScrollObserver = null;
let _helpPendingScroll  = null;

function _helpGameTabs(active) {
  const ready = { his: true, vq: false, tm: false };
  return ["his","vq","tm"].map(gt => {
    const cfg = GAME_CONFIG[gt];
    return ready[gt]
      ? `<button class="game-tab${active === gt ? " active" : ""}" type="button"
          onclick="setHelpGame('${gt}')">${cfg.shortName}</button>`
      : `<button class="game-tab ach-tab-soon" type="button" title="Coming soon" disabled>${cfg.shortName} <span class="ach-soon-pill">soon</span></button>`;
  }).join("");
}

function setHelpGame(gt) {
  if (gt !== "his") return;   // VQ / TM help sections are still in the works
  _helpGame = gt;
  loadHelp();
}

function setHelpMode(mode) {
  if (!["chooser","learn","glossary"].includes(mode)) return;
  _helpMode[_helpGame] = mode;
  if (_isPageActive("page-help")) {
    _syncUrl(mode === "chooser" ? "/help" : `/help/${mode}`);
    window.scrollTo(0, 0);
  }
  loadHelp();
}

function loadHelp() {
  const cont = el("help-content");
  if (!cont) return;
  const tabs = `<div class="game-tabs">${_helpGameTabs(_helpGame)}</div>`;
  const body = _helpBody(_helpGame, _helpMode[_helpGame] || "chooser");
  cont.innerHTML = `<div class="card help-card">${tabs}<div class="help-fade">${body}</div></div>`;
  _helpHydrate();
}

function _helpBody(gt, mode) {
  if (gt === "vq" || gt === "tm") {
    const name = gt === "vq" ? "Virgin Queen" : "Tanto Monta";
    return `
      <div class="help-placeholder-card">
        <h3>${escHtml(name)}</h3>
        <p>We're working on a Help section for <em>${escHtml(name)}</em>,
           modeled on the one for Here I Stand. Until it's ready, the GMT
           rulebook is your best companion.</p>
      </div>`;
  }
  // HIS
  if (mode === "learn")    return _helpLearnShell();
  if (mode === "glossary") return _helpGlossaryShell();
  return _helpChooser();
}

function _helpChooser() {
  return `
    <div class="help-mode-chooser">
      <button class="help-mode-card" type="button" onclick="setHelpMode('learn')">
        <div class="help-mode-icon" aria-hidden="true">📚</div>
        <h3 class="help-mode-card-title">Learn to play</h3>
        <p class="help-mode-card-sub">20–25 min · first time playing? Start here.</p>
      </button>
      <button class="help-mode-card" type="button" onclick="setHelpMode('glossary')">
        <div class="help-mode-icon" aria-hidden="true">🔍</div>
        <h3 class="help-mode-card-title">Glossary &amp; Quick Reference</h3>
        <p class="help-mode-card-sub">Glossary, quick combat tables, and reference
          tables for online play, diplomacy, debaters, the New World, Henry's
          wives, chateaux, and Forced Mandatory Cards.</p>
      </button>
    </div>`;
}

function _helpModeHeader(currentMode) {
  const otherMode  = currentMode === "learn" ? "glossary" : "learn";
  const otherLabel = currentMode === "learn"
    ? "Glossary &amp; Quick Reference"
    : "Learn to play";
  const title = currentMode === "learn"
    ? "📚 Learn to play"
    : "🔍 Glossary &amp; Quick Reference";
  return `
    <div class="help-mode-header">
      <button class="btn btn-ghost help-header-btn" type="button"
              onclick="setHelpMode('chooser')">← Back to chooser</button>
      <span class="help-mode-title">${title} · Here I Stand</span>
      <button class="btn btn-ghost help-header-btn" type="button"
              onclick="setHelpMode('${otherMode}')">${otherLabel} →</button>
    </div>`;
}

function _helpLearnShell() {
  return `
    ${_helpModeHeader("learn")}
    <div class="help-learn">
      <div class="help-learn-content" id="help-learn-chapters">
        ${_helpLearnHIS()}
      </div>
    </div>`;
}

function _helpGlossaryShell() {
  return `
    ${_helpModeHeader("glossary")}
    <div class="help-glossary">
      ${_helpReferenceTablesHIS()}
      <div class="help-glossary-tables" id="help-glossary-tables">
        ${_helpGlossaryTablesHIS()}
      </div>
      <section id="glossary-terms" class="help-glossary-entries-section">
        <h3>Glossary</h3>
        <div class="help-glossary-search">
          <input id="help-glossary-search"
                 type="text" inputmode="search"
                 placeholder="Search terms (e.g. CP, electorate, siege)…"
                 name="hgs-q" autocomplete="off" autocorrect="off"
                 autocapitalize="none" spellcheck="false"
                 data-lpignore="true" data-form-type="other"
                 data-1p-ignore="true"
                 readonly onfocus="this.removeAttribute('readonly')">
        </div>
        <div class="help-glossary-empty" id="help-glossary-empty" hidden>
          No matching terms.
        </div>
        <dl class="glossary" id="help-glossary-entries">
          ${_helpGlossaryEntriesHIS()}
        </dl>
      </section>
    </div>`;
}

// ── post-render wiring ──────────────────────────────────────────────────────

function _helpHydrate() {
  if (_helpScrollObserver) {
    try { _helpScrollObserver.disconnect(); } catch {}
    _helpScrollObserver = null;
  }

  _helpHydrateLearn();
  _helpHydrateGlossary();
  _helpWrapTables();

  // Single delegated click handler at the help-card level for any
  // internal anchor link (#xxx) that isn't already wired with data-target.
  // Handles cross-mode jumps automatically.
  const card = document.querySelector(".help-card");
  if (card) {
    card.addEventListener("click", _helpOnCardClick);
  }

  if (_helpPendingScroll) {
    const id = _helpPendingScroll;
    _helpPendingScroll = null;
    requestAnimationFrame(() =>
      requestAnimationFrame(() => _helpScrollToAnchor(id))
    );
  }
}

function _helpResolveAnchorMode(id) {
  if (!id) return null;
  if (id.startsWith("learn-")) return "learn";
  if (id.startsWith("g-") || id.startsWith("glossary-") || id.startsWith("quick-")
      || id.startsWith("ref-") || id === "reference-tables") return "glossary";
  return null;
}

function _helpOnCardClick(e) {
  const a = e.target.closest('a[href^="#"]');
  if (!a) return;
  if (a.dataset.target) return; // handled by specialized handler
  const href = a.getAttribute("href");
  if (!href || href === "#") return;
  const id = href.slice(1);
  if (!_helpResolveAnchorMode(id)) return;
  e.preventDefault();
  _helpHandleAnchorNav(id);
}

function _helpHandleAnchorNav(id) {
  const t = document.getElementById(id);
  if (t) {
    _helpScrollToAnchor(id);
    return;
  }
  const mode = _helpResolveAnchorMode(id);
  if (mode && _helpGame === "his" && _helpMode.his !== mode) {
    _helpPendingScroll = id;
    setHelpMode(mode);
  }
}

function _helpWrapTables() {
  document.querySelectorAll(".help-card .action-table, .help-card .reference-table").forEach(t => {
    if (t.parentElement && t.parentElement.classList.contains("help-table-wrap")) return;
    const w = document.createElement("div");
    w.className = "help-table-wrap";
    t.parentNode.insertBefore(w, t);
    w.appendChild(t);
  });
}

function _helpHydrateLearn() {
  const wrap = document.getElementById("help-learn-chapters");
  if (!wrap) return;

  // Only sections whose direct child is an <h3> are treated as numbered chapters
  // for prev/next navigation. The intro section (with <h2>) is rendered but
  // excluded from chapter navigation.
  const chapters = Array.from(wrap.querySelectorAll("section[id]"))
    .filter(s => s.querySelector(":scope > h3"));
  if (!chapters.length) return;

  chapters.forEach((sec, i) => {
    if (sec.querySelector(".help-chapter-nav")) return;
    const prev = chapters[i - 1];
    const next = chapters[i + 1];
    const navHtml = `
      <div class="help-chapter-nav">
        ${prev
          ? `<a class="help-chapter-prev" href="#${prev.id}" data-target="${prev.id}">← Previous chapter</a>`
          : `<span class="help-chapter-spacer"></span>`}
        ${next
          ? `<a class="help-chapter-next" href="#${next.id}" data-target="${next.id}">Next chapter →</a>`
          : `<span class="help-chapter-spacer"></span>`}
      </div>`;
    sec.insertAdjacentHTML("beforeend", navHtml);
  });

  // Smooth-scroll for prev/next chapter links.
  document.querySelectorAll(
    "#help-learn-chapters a[data-target]"
  ).forEach(a => {
    a.addEventListener("click", (e) => {
      e.preventDefault();
      _helpScrollToAnchor(a.dataset.target);
    });
  });
}

function _helpScrollToAnchor(id) {
  const t = document.getElementById(id);
  if (!t) return;
  t.scrollIntoView({ behavior: "smooth", block: "start" });
}

function _helpHydrateGlossary() {
  const dl = document.getElementById("help-glossary-entries");
  if (dl) {
    dl.querySelectorAll("dt[id]").forEach(dt => {
      if (dt.querySelector(".help-anchor-btn")) return;
      const btn = document.createElement("button");
      btn.type = "button";
      btn.className = "help-anchor-btn";
      btn.title = "Copy link to this term";
      btn.setAttribute("aria-label", "Copy link to this term");
      btn.dataset.targetId = dt.id;
      btn.textContent = "🔗";
      dt.prepend(btn);
    });
    dl.addEventListener("click", _helpOnAnchorClick);
  }

  const search = document.getElementById("help-glossary-search");
  if (search) {
    search.addEventListener("input", _helpOnGlossarySearch);
  }
}

function _helpOnAnchorClick(e) {
  const btn = e.target.closest(".help-anchor-btn");
  if (!btn) return;
  e.preventDefault();
  e.stopPropagation();
  const id = btn.dataset.targetId;
  const url = `${location.origin}${location.pathname}#${id}`;
  const showCopied = () => {
    btn.classList.add("copied");
    setTimeout(() => btn.classList.remove("copied"), 1400);
  };
  if (navigator.clipboard && navigator.clipboard.writeText) {
    navigator.clipboard.writeText(url).then(showCopied, () => {
      _helpFallbackCopy(url);
      showCopied();
    });
  } else {
    _helpFallbackCopy(url);
    showCopied();
  }
}

function _helpFallbackCopy(text) {
  const ta = document.createElement("textarea");
  ta.value = text;
  ta.setAttribute("readonly", "");
  ta.style.position = "absolute";
  ta.style.left = "-9999px";
  document.body.appendChild(ta);
  ta.select();
  try { document.execCommand("copy"); } catch {}
  document.body.removeChild(ta);
}

function _helpOnGlossarySearch(e) {
  const q = (e.target.value || "").trim().toLowerCase();
  const dl = document.getElementById("help-glossary-entries");
  const empty = document.getElementById("help-glossary-empty");
  if (!dl) return;

  let anyMatch = false;
  let currentMatch = false;
  Array.from(dl.children).forEach(node => {
    if (node.tagName === "DT") {
      const term = (node.textContent || "").toLowerCase();
      currentMatch = !q || term.includes(q);
      node.hidden = !currentMatch;
      if (currentMatch) anyMatch = true;
    } else if (node.tagName === "DD") {
      node.hidden = !currentMatch;
    }
  });

  if (empty) {
    const hasEntries = !!dl.querySelector("dt");
    empty.hidden = !q || anyMatch || !hasEntries;
  }
}

// ── Here I Stand: LEARN content ─────────────────────────────────────────────

function _helpLearnHIS() {
  return `
<section id="learn-intro">
  <h2>Learn to Play Here I Stand</h2>
  <p class="lede">
    Welcome. This guide teaches you Here I Stand from scratch. If you have
    never played a wargame before, you are in the right place. Read each
    chapter in order, and by the end you will be ready to sit down for your
    first game with confidence.
  </p>
  <p>
    Reading time: roughly 20 to 25 minutes.
  </p>
  <p class="note">
    <strong>A note on editions and setup.</strong> All Here I Stand games
    organized through this site use the
    <strong>500th Anniversary Edition</strong> (GMT, 2024), the
    <strong>full 1517 scenario</strong>, and the
    <strong>six-player configuration</strong>. The rulebook does describe
    variants for three to five players (and even a two-player variant in
    the Scenario Book), which can be useful if you are playing
    face-to-face with a smaller group. Those variants are not used here.
    If you are coming from the original 2006 edition, most rules are
    unchanged, but a few numbers and timings have been adjusted. When in
    doubt, the 500th Anniversary rulebook is the source of truth.
  </p>
  <p class="note">
    <strong>How to actually play.</strong> This site does not run the
    game itself — it is for organizing matches, tracking results, and
    running tournaments. Most online play happens through
    <strong>Vassal + ACTS</strong>. Face-to-face play uses the physical
    GMT boxed game. The rules below apply to both.
  </p>
</section>

<section id="learn-ch1">
  <h3>Chapter 1 — What is Here I Stand?</h3>
  <p>
    Here I Stand is a six-player game about Europe between 1517 and 1555 —
    the years of the Protestant Reformation, the rise of the Ottoman Empire
    under Suleiman, the dynastic chaos of Henry VIII, and the first
    European voyages to the New World.
  </p>
  <p>
    Each player controls one of the six <term>Major Powers</term>:
    the <strong>Ottomans</strong>, the <strong>Hapsburgs</strong>,
    <strong>England</strong>, <strong>France</strong>,
    the <strong>Papacy</strong>, and the <strong>Protestants</strong>.
    You play that power for the entire game. There is no team play in the
    formal sense, but alliances form and break every turn, and no one wins
    alone for long.
  </p>
  <p>
    A full game lasts up to nine turns, each covering about four years of
    history. Turn 1 covers 1517 to 1523; Turn 9 ends in 1555. Most games
    end before Turn 9 because someone reaches a winning condition first.
  </p>
  <p>
    A real game runs five to eight hours face-to-face, longer online. This
    is a long, deep, social game — closer to a diplomatic dinner party with
    dice than to a chess match.
  </p>
  <h4>What makes Here I Stand different</h4>
  <p>
    Three things set Here I Stand apart from other wargames:
  </p>
  <ul>
    <li>
      <strong>It is asymmetric.</strong> Each power has its own goals,
      strengths, and special rules. The Ottomans pirate the Mediterranean.
      The Papacy excommunicates kings and burns books. The Protestants do
      not even fight militarily for the first few turns — they fight with
      sermons and translations.
    </li>
    <li>
      <strong>It is card-driven.</strong> Every turn you receive a hand of
      cards, and almost every action you take comes from playing a card —
      either for its historical event or for its <term>Command Points</term>
      (CP) value. Hand management is the single most important skill in
      this game.
    </li>
    <li>
      <strong>Diplomacy is half the game.</strong> Before every Action
      Phase there is a Diplomacy Phase where players negotiate in private,
      form alliances, declare wars, and trade cards and territory. Deals
      made in private are binding only when they change the board state
      immediately. Promises about the future are not enforceable. This is
      not a bug — it is the heart of the game.
    </li>
  </ul>
</section>

<section id="learn-ch2">
  <h3>Chapter 2 — The turn loop</h3>
  <p>
    Every turn of Here I Stand follows the same sequence of phases. Most
    of the action happens in three of them: Diplomacy, Action, and Victory
    Determination. The others are short.
  </p>
  <h4>The nine phases of a turn</h4>
  <ol>
    <li>
      <strong>Luther's 95 Theses</strong> — Turn 1 only. The Protestant
      player triggers the Reformation.
    </li>
    <li>
      <strong>Card Draw</strong> — New leaders, debaters, and reformers
      enter play. Cards are dealt for the turn.
    </li>
    <li>
      <strong>Diplomacy</strong> — Private negotiations, alliances, peace
      treaties, declarations of war. The most political phase of the game.
    </li>
    <li>
      <strong>Diet of Worms</strong> — Turn 1 only. Hapsburg, Papacy, and
      Protestant clash over Luther's fate.
    </li>
    <li>
      <strong>Spring Deployment</strong> — Each power may move one stack of
      troops out of its capital, free of charge.
    </li>
    <li>
      <strong>Action Phase</strong> — The longest phase. Powers take turns
      playing cards one at a time until everyone passes. This is where
      battles, sieges, religious conversions, and exploration happen.
    </li>
    <li>
      <strong>Winter</strong> — Armies return to fortified spaces, units
      that cannot reach safety suffer attrition, and each capital gains one
      new regular.
    </li>
    <li>
      <strong>New World</strong> — Voyages of exploration and conquest are
      resolved.
    </li>
    <li>
      <strong>Victory Determination</strong> — Check if anyone has won. If
      not, advance the turn marker and go again.
    </li>
  </ol>
  <p>
    Phases 1 and 4 only happen on Turn 1. From Turn 2 onward, every turn
    runs through phases 2, 3, 5, 6, 7, 8, and 9 in order.
  </p>
  <p class="callout">
    <strong>The key insight:</strong> roughly 80% of the time you spend
    playing Here I Stand is inside the Diplomacy Phase and the Action
    Phase. Master those two and you have mastered the game.
  </p>
</section>

<section id="learn-ch3">
  <h3>Chapter 3 — How to win</h3>
  <p>
    Here I Stand offers <strong>five ways to win</strong>. Two of them end
    the game instantly the moment they trigger. The other three are checked
    at the end of each turn during the Victory Determination Phase. You
    need to know all five — partly to pursue them, and partly to stop
    others from achieving them.
  </p>

  <h4>Standard Victory — the most common</h4>
  <p>
    At the end of any turn, if at least one power has 25 or more Victory
    Points (VP), the player with the highest VP total wins. Most games end
    this way.
  </p>
  <p>
    Tiebreaker: if two powers tie at the end, the one with the higher VP
    total in the previous turn wins. If they were tied then too, go back
    further.
  </p>

  <h4>Domination Victory — the squeeze play</h4>
  <p>
    From Turn 4 onward, if your VP total is below 25 but at least 5 ahead
    of <em>every</em> other power at the end of a turn, you win. This is
    rare but very real — a power running away with the game can win without
    ever crossing 25 VP. It is also the main reason coalitions form against
    leaders.
  </p>

  <h4>Time Limit Victory — the long haul</h4>
  <p>
    If nobody wins by the end of Turn 9, whoever has the most VP wins.
    Same tiebreaker rule as Standard Victory.
  </p>

  <h4>Military Victory — the conqueror</h4>
  <p>
    Every power except the Protestants has a row of squares on its
    <term>power card</term> labeled with key counts. The rightmost square
    is the "Auto Win" space. If, <strong>during the Action Phase</strong>,
    you control enough enemy keys that this Auto Win square is uncovered
    by your own square markers and none of those keys are in unrest, you
    win immediately.
  </p>
  <p>
    The Action Phase requirement matters. If during the Diplomacy Phase
    you temporarily meet the condition (because of an alliance or a peace
    deal) but you no longer meet it when the Action Phase begins, no win.
    The condition must hold at the moment the Action Phase actually starts.
  </p>
  <p>
    Military Victory is hard. It usually requires a Hapsburg or Ottoman
    juggernaut and the other powers asleep at the wheel. But the threat
    of it shapes diplomacy from Turn 1.
  </p>

  <h4>Religious Victory — the Protestants only</h4>
  <p>
    If the Protestant power ever has 50 or more spaces under Protestant
    religious influence, with none of those spaces in unrest, the
    Protestants win the game on the spot.
  </p>
  <p>
    Note the unrest clause. The Papacy can deny a Religious Victory by
    placing unrest markers (through events like
    <em>Cloth Prices Fluctuate</em> or excommunication) on Protestant
    spaces. Watch for this if you play the Protestants.
  </p>

  <h4>Where do VP come from?</h4>
  <p>
    Three sources:
  </p>
  <ul>
    <li>
      <strong>Base VP</strong> — Mostly from controlling keys. Each power
      has a chart on its power card showing how many VP it earns from each
      key it controls. The Protestants are the exception: they earn 2 base
      VP per electorate they control both politically and religiously.
    </li>
    <li>
      <strong>Special VP</strong> — Each power has unique VP sources tied
      to its identity. England earns big VP for producing a male heir.
      France earns VP for building chateaux. The Papacy earns VP for
      building St. Peter's. The Ottomans earn VP for piracy. And so on.
    </li>
    <li>
      <strong>Bonus VP</strong> — One-off rewards from winning wars,
      successful voyages, burning Protestant debaters, disgracing Papal
      debaters, completing Bible translations, and triggering specific
      events.
    </li>
  </ul>
  <p>
    Your power card shows you all three categories at a glance. Look at it
    often.
  </p>
</section>

<section id="learn-ch4">
  <h3>Chapter 4 — The map in 60 seconds</h3>
  <p>
    The Here I Stand map shows Europe, North Africa, and a small slice of
    the Atlantic. Cities and towns are represented as
    <term>spaces</term> connected by lines. Land units move from space to
    space along those connections. Naval units move through
    <term>sea zones</term> — the blue regions between coasts.
  </p>

  <h4>Four shapes of space</h4>
  <ul>
    <li>
      <strong>Squares = Keys.</strong> The most valuable spaces. Controlling
      keys gives you VP and extra cards. London, Paris, Vienna, Rome,
      Istanbul, and Valladolid are the six capitals (double-bordered
      squares). Most games are decided by who controls which keys.
    </li>
    <li>
      <strong>Hexagons = Electorates.</strong> Six special German cities
      whose princes vote for the Holy Roman Emperor. Electorates are not
      keys, but they are the central battleground of the religious struggle
      in Germany. Hapsburgs, Papacy, and Protestants all want them.
    </li>
    <li>
      <strong>Eight-pointed stars = Fortresses.</strong> Walled towns with
      no economic value — they grant no VP and no cards. But they are
      fortified, so an enemy must besiege them rather than walk in.
    </li>
    <li>
      <strong>Circles = Unfortified spaces.</strong> Most spaces on the
      map. Anyone can take them with a single Control action; no siege
      required.
    </li>
  </ul>
  <p>
    A space is either <strong>fortified</strong> (squares, hexagons,
    stars) or <strong>unfortified</strong> (circles). Fortified spaces
    require a siege followed by an assault to capture; unfortified spaces
    fall to a 1 CP Control action.
  </p>

  <h4>Religion on the map</h4>
  <p>
    Every non-Ottoman space starts the game Catholic. As the Reformation
    spreads, spaces flip to Protestant. Religion is shown by the
    <term>religious marker</term> on the space:
  </p>
  <ul>
    <li>Solid color marker (or no marker on a Catholic home space) = Catholic.</li>
    <li>Marker with white interior = Protestant.</li>
  </ul>
  <p>
    A space's religion and its political control are tracked separately.
    Magdeburg can be Protestant in religion while under Hapsburg political
    control. The two are independent variables, and both matter for VP.
  </p>

  <h4>Home colors</h4>
  <p>
    Each power's home spaces are tinted in that power's color: dark green
    for Ottomans, yellow for Hapsburgs, red for England, dark blue for
    France, purple for Papacy, brown-and-white for Protestants. Gray
    spaces are independent. Minor powers (Genoa, Hungary-Bohemia,
    Scotland, Venice) have their own colors.
  </p>

  <h4>Language zones</h4>
  <p>
    The map background is also color-coded by language: English, French,
    German, Italian, Spanish. Language zones matter for the religious
    struggle — debates and Bible translations happen in specific language
    zones, and many Reformation attempts must target spaces inside the
    relevant zone.
  </p>

  <h4>Passes</h4>
  <p>
    Some connections between spaces are dashed lines — those are
    <term>passes</term>, mostly through the Pyrenees, Alps, and Balkans.
    Moving over a pass costs 2 CP instead of 1, and passes block several
    things: spring deployment, interception, religious influence at
    distance. Passes are a defensive blessing and an offensive headache.
  </p>
</section>

<section id="learn-ch5">
  <h3>Chapter 5 — Your hand of cards</h3>
  <p>
    The card deck is the engine of Here I Stand. Almost everything you do
    in the Action Phase comes from playing a card. Understanding how cards
    work is the difference between flailing and playing.
  </p>

  <h4>Card anatomy</h4>
  <p>
    Every card has two things in its top-left corner: a number in a shield
    (the <term>CP value</term>, from 1 to 5) and a name. Below that is the
    event text — what happens if you play the card for its event instead
    of its CP.
  </p>

  <h4>The two ways to play a card</h4>
  <ul>
    <li>
      <strong>For its CP.</strong> You ignore the event text and use the
      CP value to take actions: move troops, build units, control spaces,
      assault fortifications, translate scripture, and so on. CP are spent
      one action at a time and cannot be saved between impulses.
    </li>
    <li>
      <strong>For its event.</strong> You execute the historical effect
      printed on the card. Some events are huge — they reshape the war,
      kill a leader, flip ten spaces, or hand you a free military victory.
      Many events also give you a small CP allowance after the event
      resolves.
    </li>
  </ul>
  <p>
    Most cards can be played either way. The choice is always agonizing,
    and that agony is the game.
  </p>

  <h4>Card types</h4>
  <ul>
    <li>
      <strong>Home Cards.</strong> Each power has one (the Papacy has two).
      Home cards are powerful, and they start in your hand every turn —
      they do not need to be drawn. Once played, they go on your power
      card until next turn. <em>You may not pass while a Home card is
      still in your hand.</em>
    </li>
    <li>
      <strong>Mandatory Events.</strong> Marked in red. Must be played
      during the turn they are drawn. The event always resolves; you then
      get 2 CP to spend. <em>You may not pass while you hold a Mandatory
      card.</em>
    </li>
    <li>
      <strong>Response Cards.</strong> Marked in blue. Can be played out
      of turn to interrupt another player's action — for example,
      <em>Foul Weather</em> can disrupt an enemy move.
    </li>
    <li>
      <strong>Combat Cards.</strong> Marked with a sword icon. Played only
      during a battle, assault, or naval combat, to add dice or change the
      result.
    </li>
    <li>
      <strong>Event Cards.</strong> Everything else. Played as events
      during your impulse, or for CP if you prefer.
    </li>
  </ul>

  <h4>How many cards you get</h4>
  <p>
    For every power except the Protestants, your hand size is determined
    by how many keys you control (shown on your power card). Lose keys,
    lose cards. Add keys, add cards. The Protestants instead draw based on
    how many electorates they control religiously and politically.
  </p>
  <p>
    Your <strong>ruler</strong> can also grant a card bonus: an extra card
    per turn if your ruler is exceptionally resourceful.
  </p>

  <h4>The fundamental tension</h4>
  <p>
    A 5 CP card is gold for an action turn. But played as an event, it
    might also win you the game. Every turn you will hold a card that is
    fantastic both ways and have to choose. There is no right answer —
    only context.
  </p>
</section>

<section id="learn-ch6">
  <h3>Chapter 6 — Actions: what you can do with CP</h3>
  <p>
    Once you decide to play a card for its CP, you spend those points on
    <term>actions</term>. Each action costs a fixed number of CP. You can
    do the same action multiple times in one impulse if you have the CP
    and the situation allows.
  </p>
  <p>
    Below is the full list of actions. Some are available to all powers;
    others are restricted. Your power card has a quick summary of which
    actions you can take. Numbers show CP cost; a dash means the action
    is not available to that power.
  </p>

  <table class="action-table">
    <thead>
      <tr>
        <th>Action</th>
        <th>Ott</th><th>Hap</th><th>Eng</th><th>Fra</th><th>Pap</th><th>Pro</th>
      </tr>
    </thead>
    <tbody>
      <tr><td>Move formation in clear</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td></tr>
      <tr><td>Move formation over pass</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td></tr>
      <tr><td>Naval move</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>—</td></tr>
      <tr><td>Buy mercenary</td><td>—</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td></tr>
      <tr><td>Raise regular troop</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td></tr>
      <tr><td>Raise cavalry</td><td>1</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td></tr>
      <tr><td>Build naval squadron</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>—</td></tr>
      <tr><td>Build corsair</td><td>1</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td></tr>
      <tr><td>Assault</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td></tr>
      <tr><td>Control unfortified space</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td></tr>
      <tr><td>Initiate piracy</td><td>2</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td></tr>
      <tr><td>Explore (New World)</td><td>—</td><td>2</td><td>2</td><td>2</td><td>—</td><td>—</td></tr>
      <tr><td>Colonize</td><td>—</td><td>2</td><td>3</td><td>3</td><td>—</td><td>—</td></tr>
      <tr><td>Conquer (New World)</td><td>—</td><td>4</td><td>4</td><td>4</td><td>—</td><td>—</td></tr>
      <tr><td>Translate scripture</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>1</td></tr>
      <tr><td>Publish treatise</td><td>—</td><td>—</td><td>3</td><td>—</td><td>—</td><td>2</td></tr>
      <tr><td>Call theological debate</td><td>—</td><td>—</td><td>—</td><td>—</td><td>3</td><td>3</td></tr>
      <tr><td>Build St. Peter's</td><td>—</td><td>—</td><td>—</td><td>—</td><td>1</td><td>—</td></tr>
      <tr><td>Burn books</td><td>—</td><td>—</td><td>—</td><td>—</td><td>2</td><td>—</td></tr>
      <tr><td>Found Jesuit university</td><td>—</td><td>—</td><td>—</td><td>—</td><td>3</td><td>—</td></tr>
    </tbody>
  </table>

  <p>
    <strong>Two important rules of CP spending:</strong>
  </p>
  <ul>
    <li>
      You spend CP one action at a time. You resolve the action fully
      before deciding what to do with the rest. No pre-planning required.
    </li>
    <li>
      You cannot save CP between impulses. Whatever you do not spend on
      the impulse where the card was played is lost.
    </li>
  </ul>
  <p>
    A few actions (Explore, Colonize, Conquer) can only be taken once per
    turn per power.
  </p>
</section>

<section id="learn-ch7">
  <h3>Chapter 7 — Combat and siege</h3>
  <p>
    War in Here I Stand happens in three flavors: <strong>field
    battles</strong> (in the open), <strong>sieges and assaults</strong>
    (against fortified spaces), and <strong>naval combat</strong> (at sea
    or in port). The mechanics are similar across all three: each side
    rolls a pile of dice, every 5 or 6 is a hit, the side with more hits
    wins.
  </p>

  <h4>Field battles</h4>
  <p>
    A field battle happens when you move into a space that contains enemy
    units who do not retreat into a fortification or avoid battle, or when
    an enemy successfully intercepts your move.
  </p>
  <p>
    Each side rolls dice as follows:
  </p>
  <ul>
    <li>1 die for each land unit in the battle.</li>
    <li>1 die per Battle Rating point of the highest-rated leader present.</li>
    <li>The defender gets <strong>1 extra die</strong>.</li>
  </ul>
  <p>
    Both sides may play Combat Cards before rolling — these can swing the
    fight dramatically. Then both sides roll. Hits are 5s and 6s. Each hit
    eliminates one enemy land unit. The side that scored more hits wins;
    ties go to the defender.
  </p>
  <p>
    The loser retreats one space (with restrictions — see the glossary
    entries on retreat and avoid battle for full details). If the loser
    was inside a fortified space, up to 4 of their units may withdraw
    inside the fortifications instead, putting them under siege.
  </p>

  <h4>Worked example: Suleiman attacks Vienna</h4>
  <p>
    Suleiman, Ibrahim Pasha, 7 regulars, and 1 cavalry move from Pressburg
    to Vienna. Charles V and 8 Hapsburg regulars are in adjacent Graz; they
    intercept successfully, joining the defense.
  </p>
  <ul>
    <li>
      <strong>Ottoman dice:</strong> 8 (units) + 2 (Suleiman's Battle
      Rating of 2) = <strong>10 dice</strong>.
    </li>
    <li>
      <strong>Hapsburg dice:</strong> 10 (units) + 2 (Charles's Battle
      Rating of 2) + 1 (defender) = <strong>13 dice</strong>.
    </li>
  </ul>
  <p>
    The Ottomans roll 10 dice and score 3 hits. The Hapsburgs roll 13 and
    score 5. The Ottomans lose: they remove 5 land units of their choice
    (1 cavalry, 4 regulars). The Hapsburgs lose 3 regulars. Suleiman,
    Ibrahim, and the surviving 3 Ottoman regulars retreat to Pressburg.
    Vienna holds.
  </p>

  <h4>Sieges and assaults</h4>
  <p>
    To capture a fortified space (key, electorate, or fortress), you cannot
    just walk in. You must:
  </p>
  <ol>
    <li>
      <strong>Move</strong> into the space with more units than the
      defender has inside the walls. The space is now <em>under siege</em>.
    </li>
    <li>
      <strong>Wait until your next impulse.</strong> You cannot assault on
      the same impulse you placed the siege (with rare card exceptions).
    </li>
    <li>
      <strong>Spend 1 CP for an Assault</strong> in a later impulse. Roll
      dice and try to break the defenders.
    </li>
  </ol>
  <p>
    Assault dice work differently from field battles. If the fortification
    is empty (only walls, no defenders), you roll 1 die per attacking unit.
    If there are defenders inside, you roll <strong>1 die for every 2
    attacking units</strong> (round up) — walls cut your firepower in half.
    The defender rolls 1 die per unit, plus leader, plus 1 for being the
    defender.
  </p>
  <p>
    If you score at least one hit and eliminate every defending land unit
    while keeping at least one of your own alive, the space falls. If you
    fail, you may have to assault again next turn — or relief forces
    arrive and the situation gets messy.
  </p>
  <p class="callout">
    <strong>Why sieges matter:</strong> capitals and other key keys are
    almost always fortified. Capturing them takes at least two impulses
    (siege + assault), often more, and gives the defender time to bring
    relief. Plan campaigns around this rhythm.
  </p>

  <h4>Naval combat</h4>
  <p>
    Naval combat happens when fleets of warring powers occupy the same sea
    zone or port. Roll dice as follows:
  </p>
  <ul>
    <li>2 dice per naval squadron.</li>
    <li>1 die per corsair.</li>
    <li>1 die per Battle Rating point of the highest-rated naval leader.</li>
    <li>Defender gets 1 extra die <em>only if</em> the combat is in a port.</li>
  </ul>
  <p>
    Hits at sea work in pairs: every 2 hits eliminates one naval squadron.
    Odd hits against the loser eliminate one extra squadron; odd hits
    against the winner are wasted. After combat, one side retreats to an
    adjacent location.
  </p>
  <p>
    Naval combat is decisive in two regions: the Mediterranean (where
    Ottoman corsairs prey on the Hapsburgs) and the English Channel /
    North Sea (where England and France clash). The Atlantic matters for
    New World voyages.
  </p>
</section>

<section id="learn-ch8">
  <h3>Chapter 8 — Diplomacy</h3>
  <p>
    The Diplomacy Phase happens once per turn, before the Action Phase.
    From Turn 2 onward it is where alliances are built, peace deals are
    cut, wars are declared, and players gang up on whoever is winning. Do
    not skip this chapter — diplomacy is half of Here I Stand, and skipping
    it is the fastest way to lose.
  </p>

  <h4>The five segments of the Diplomacy Phase</h4>
  <ol>
    <li>
      <strong>Negotiation.</strong> Private discussions away from the
      table. Players make deals, form alliances, exchange cards or
      mercenaries, hand over territory.
    </li>
    <li>
      <strong>Peace.</strong> Powers losing a war may sue for peace.
    </li>
    <li>
      <strong>Ransom.</strong> Captured leaders can be bought back for one
      card.
    </li>
    <li>
      <strong>Excommunication.</strong> Excommunicated rulers can be
      reconciled with the Papacy by paying a card.
    </li>
    <li>
      <strong>War.</strong> Powers declare war for the next Action Phase.
    </li>
  </ol>

  <h4>Negotiation: what is binding and what is not</h4>
  <p>
    This is the single most important rule in diplomacy:
    <strong>only changes to the current game state are binding.</strong>
    Promises about the future — "I will not attack you next turn",
    "I will play this card as an event", "I will support you in Italy"
    — are <em>not</em> enforceable. Players can break them with no
    in-game consequence.
  </p>
  <p>
    What <em>is</em> binding (because it changes the game state
    immediately) includes:
  </p>
  <ul>
    <li>Forming an alliance for the current turn.</li>
    <li>Loaning naval squadrons to an ally.</li>
    <li>Ending a war by mutual agreement (a "white peace").</li>
    <li>Ceding control of a space (with restrictions).</li>
    <li>Giving an opponent up to two random card draws from your hand.</li>
    <li>Giving an opponent up to four mercenaries.</li>
    <li>Returning a captured army leader.</li>
    <li>The Papacy granting Henry VIII his divorce.</li>
    <li>The Papacy lifting an excommunication.</li>
  </ul>
  <p>
    Negotiations happen simultaneously, in private. A typical limit in
    face-to-face play is 10 minutes; online play allows longer. When
    negotiations end, each power announces in turn order the deals it has
    accepted. The other side must confirm. If they do not confirm
    everything, <em>none</em> of it takes effect.
  </p>

  <h4>Alliances</h4>
  <p>
    Alliances last <strong>one turn only</strong>. They cannot be created
    between two powers currently at war (unless they are also ending the
    war as part of the same deal). The Papacy and Ottomans can never
    ally. The benefits:
  </p>
  <ul>
    <li>
      You can move and retreat through your ally's spaces as if they were
      your own.
    </li>
    <li>
      You can loan naval squadrons (not corsairs) to your ally for the
      turn.
    </li>
    <li>
      If you are attacked together in the same space, both armies defend
      jointly.
    </li>
  </ul>
  <p>
    But: alliances do <em>not</em> let you move armies together, conduct
    sieges together, or share a state of war with your ally's enemies.
    Alliances are quieter than they sound.
  </p>

  <h4>Declaring war</h4>
  <p>
    Wars are declared in the War Segment of the Diplomacy Phase, costing
    CP from the declaring power. The cost depends on the target —
    declaring on a major power has a CP cost printed on the Diplomatic
    Status Display; declaring on a minor power costs 1 or 2 CP.
  </p>
  <p>
    Once at war, you stay at war until either side sues for peace in a
    later Diplomacy Phase or both agree to a white peace. Wars between
    Hapsburg-Protestant and Papacy-Protestant triggered by the
    Schmalkaldic League event can never be ended — those wars run to the
    end of the game.
  </p>

  <h4>The diplomatic mindset</h4>
  <p>
    The strongest player in any given turn becomes everyone's target.
    Coalitions form to bleed leaders, not to enrich allies. If you sprint
    out to 18 VP on Turn 4, expect every other power to ally against you
    on Turn 5. Pace yourself. Hide your VP gains when you can. Make
    yourself useful to two or three powers so that none of them want to
    burn you.
  </p>
</section>

<section id="learn-ch9">
  <h3>Chapter 9 — The religious struggle</h3>
  <p>
    Here I Stand is, at its heart, a game about the Reformation. Half the
    map will change religion before Turn 9. Even if you play a power that
    does not seem to care about religion (say, France or the Ottomans),
    the religious struggle decides who controls Germany, whether England
    becomes Anglican, whether the Papacy can build St. Peter's, and
    whether the Protestants can win outright.
  </p>

  <h4>The four religious mechanics</h4>
  <p>
    Religion changes through four kinds of action:
  </p>
  <ul>
    <li>
      <strong>Reformation attempts</strong> — the Protestants flip Catholic
      spaces to Protestant.
    </li>
    <li>
      <strong>Counter-Reformation attempts</strong> — the Papacy flips
      Protestant spaces back to Catholic.
    </li>
    <li>
      <strong>Theological debates</strong> — Papal and Protestant debaters
      duel; the winner flips spaces and may burn or disgrace the loser.
    </li>
    <li>
      <strong>Bible translation</strong> — the Protestants advance markers
      on three language tracks (German, English, French); finishing a
      track triggers six free Reformation attempts.
    </li>
  </ul>

  <h4>How a Reformation attempt works</h4>
  <p>
    The Protestant player picks a Catholic space adjacent to (or
    containing) a Protestant element — another Protestant space, a
    reformer, or a Protestant army. Both sides then roll dice based on
    nearby religious presence:
  </p>
  <ul>
    <li>
      <strong>Protestant dice:</strong> 1 per adjacent Protestant space,
      1 per adjacent reformer, 1 per adjacent Protestant army stack, 2 if
      a reformer or Protestant army is in the target space, plus bonus
      dice from events and committed debaters.
    </li>
    <li>
      <strong>Papal dice:</strong> 1 per adjacent Catholic space, 1 per
      adjacent Jesuit university, 1 per adjacent Catholic army stack, 2
      if a university or Catholic army is in the target space.
    </li>
  </ul>
  <p>
    Both sides roll. The <em>highest single die</em> on each side is what
    matters — not the total number of hits. If the Protestant high beats
    the Papal high, the space flips. The Protestants automatically win on
    a 6 if the space is in the target language zone. Ties go to whoever
    is in their target language zone — Protestants in their target zone,
    Papacy elsewhere.
  </p>
  <p>
    Counter-Reformation works the same way in reverse. The Papacy needs
    Paul III or Julius III as ruler to win on an automatic 6.
  </p>

  <h4>Theological debates</h4>
  <p>
    Both Papacy and Protestant can spend 3 CP to call a debate in a
    language zone. A random uncommitted debater is chosen for each side.
    The attacker rolls (debater value + 3) dice; the defender rolls
    (debater value + 1 or +2) depending on whether they were already
    committed. Hits are 5s and 6s. The winner flips spaces equal to the
    hit difference.
  </p>
  <p>
    If the win is bigger than the loser's debate value, the loser is
    <strong>burned</strong> (Protestant) or <strong>disgraced</strong>
    (Papacy), giving the winner VP equal to the loser's debate value.
    This is one of the highest VP-per-action plays in the game.
  </p>

  <h4>Bible translation</h4>
  <p>
    The Protestant power can spend 1 CP per CP advancement on the
    Translate Scripture action, advancing markers on the German, English,
    or French translation tracks. Each track has a New Testament half (6
    spaces) and a Full Bible half (10 spaces). When you finish a New
    Testament, you get 6 free Reformation attempts in that language.
    When you finish a Full Bible, you get 6 more attempts <em>with +1 to
    every Protestant die</em>, plus 1 bonus VP.
  </p>
  <p>
    Translation is the Protestant power's slow, grinding engine of
    victory.
  </p>
</section>

<section id="learn-ch10">
  <h3>Chapter 10 — Your first turn, by power</h3>
  <p>
    Below are six walkthroughs, one per power, sketching what your Turn 1
    typically looks like for an experienced field. These are not optimal
    plays in every game — they are sane defaults, the lines you reach for
    when you do not have a clear reason to deviate.
  </p>

  <article class="walkthrough">
    <h4>Ottoman: Belgrade first, set up piracy, keep Janissaries flexible</h4>
    <p>
      You start at war with Hungary-Bohemia, with Suleiman and Ibrahim
      Pasha leading a strong army. Your Home card,
      <em>Janissaries</em>, is a 5 CP card that also lets you roll extra
      dice in any one battle (land or naval) you fight this turn — a huge
      tempo weapon when you commit to a fight.
    </p>
    <p>
      Turn 1 priority: <strong>Belgrade</strong>. Move Suleiman's
      formation north and besiege Belgrade. It sits on the road into
      Hungary and gives you a forward base for the next two turns. Buda
      comes later, once your siege strength is built up and Belgrade is
      secured.
    </p>
    <p>
      <em>Janissaries</em> is unusual: it has three distinct uses. You
      can spend it as a normal 5 CP card, or use it to build 4 regulars
      in one impulse (the equivalent of 8 CP for that action — by far
      the strongest tempo build in the game), or save it as a battle
      lifeline. Its battle ability lets you roll extra dice
      <em>after</em> a combat is resolved — which means you can wait
      until you see how badly things went and then play it to claw back
      a losing fight. Few cards in the game are this versatile.
    </p>
    <p>
      A common Turn 1 line: spend <em>Janissaries</em> for 5 CP, move
      Suleiman's formation toward Belgrade, and raise four cavalry — one
      at each Ottoman key. That single play unlocks regulars at those
      keys to return to Istanbul during Winter, consolidating your core
      while still pushing on the Balkan front. It is one of the
      strongest opening tempos in the game.
    </p>
    <p>
      Once <em>Barbary Pirates</em> triggers (mandatory by Turn 3), build
      corsairs and start pirating the Hapsburgs. Piracy is a steady VP
      drip — up to 10 VP across the game — and it bleeds Hapsburg cards
      while you bleed Hungarian keys.
    </p>
    <p>
      Diplomatically: France usually wants to ally — the natural
      Franco-Ottoman alignment against the Hapsburgs. Take it when
      offered. Stay out of Italy on Turn 1.
    </p>
  </article>

  <article class="walkthrough">
    <h4>Hapsburg: Metz, hold Tunis, do not invite trouble</h4>
    <p>
      You are the largest power on the map, with two capitals and the most
      starting territory. Your Home card,
      <em>Holy Roman Emperor</em>, lets Charles V teleport between
      Hapsburg home spaces — a unique strategic asset that lets you
      respond to crises anywhere in your empire.
    </p>
    <p>
      Turn 1 priority: <strong>Metz</strong>. The independent key of Metz
      sits between France and your Imperial holdings; taking it on Turn 1
      cements your western flank and denies it to France. Beyond Metz,
      keep an eye on Tunis (do not let it fall to the Ottomans through
      neglect) and on Vienna (an over-ambitious Ottoman could push past
      Hungary faster than expected).
    </p>
    <p>
      Your real enemies on Turn 1 are the Ottomans and France. The
      Protestants are not yet your enemy — that only happens when the
      Schmalkaldic League event triggers. Until then, ignore them
      militarily and focus on managing the two real fronts.
    </p>
    <p>
      You cannot fight France and the Ottomans at the same time. Divide
      and conquer: cut a generous deal with one of them and concentrate
      your forces against the other. The diplomacy phase decides the war
      before the war begins.
    </p>
    <p>
      Italy is not a Turn 1 priority unless you have <em>Andrea Doria</em>
      in hand. From Turn 2 onward, Italy opens up as a serious theater.
    </p>
    <p>
      The Diet of Worms is largely a non-event for you. Commit a low-CP
      card; the religious struggle is not your fight yet, and you need
      every CP for the real battles.
    </p>
  </article>

  <article class="walkthrough">
    <h4>England: get a key, marry forward, explore if you can</h4>
    <p>
      Henry VIII rules, married to Catherine of Aragon, who will not
      produce a male heir. Your Home card,
      <em>Six Wives of Henry VIII</em>, drives Henry through successive
      wives in pursuit of Edward VI — your single biggest VP source in
      the game.
    </p>
    <p>
      Turn 1 priority: <strong>get a key</strong>. England is the only
      power that does not start with enough keys to draw a healthy hand,
      so adding one quickly compounds for the rest of the game. Two
      realistic targets:
    </p>
    <ul>
      <li>
        <strong>Edinburgh</strong>, by negotiating with France (Scotland
        is a French-aligned minor) or by going to war for it. The war is
        difficult unless the Hapsburgs pressure France elsewhere and the
        cards and dice cooperate.
      </li>
      <li>
        <strong>Antwerp</strong>, by negotiating a purchase from the
        Hapsburgs.
      </li>
    </ul>
    <p>
      You negotiate <em>before</em> anyone else on Turn 1 — a special
      English privilege baked into the Diplomacy Phase. Use it to lock
      down the deal that gives you that key.
    </p>
    <p>
      If you have CP left over after the key push, spend on
      <em>Explore</em>. New World VP are essential for England — they
      cover the gap when other VP sources fall short, and that gap always
      shows up by mid-game.
    </p>
    <p>
      From Turn 2 onward, your overriding priority is producing Edward —
      sick or healthy, with the divorce or without. Five VP for a male
      heir, two for Elizabeth, are non-negotiable benchmarks.
    </p>
  </article>

  <article class="walkthrough">
    <h4>France: most cards, most fronts, choose where to push</h4>
    <p>
      Francis I is your ruler — a strong leader at court and in the field.
      Your Home card, <em>Patron of the Arts</em>, builds chateaux for VP
      and is also a 5 CP workhorse for action turns.
    </p>
    <p>
      You start Turn 1 with the largest hand of any power and full
      control of Milan. That is the good news. The bad news: you almost
      always face three fronts at once.
    </p>
    <ul>
      <li>
        <strong>The Papacy</strong> may push for Florence (independent at
        start). Usually the Papacy gets it — but if your hand is loaded
        with Italian-friendly cards, contesting Florence is viable.
      </li>
      <li>
        <strong>The Hapsburgs</strong> almost always take Metz on Turn 1,
        and Metz sits dangerously close to Paris.
      </li>
      <li>
        <strong>England</strong> is fighting you over Scotland.
      </li>
    </ul>
    <p>
      France is the most versatile power in the game — and the most
      stretched. Turn 1, you cannot win all three fronts. Pick where you
      want to push hard, and accept losses elsewhere.
    </p>
    <p>
      The strongest French play often emerges in Turn 2: <strong>buy
      peace on every front possible</strong>, especially if the Ottomans
      are slow to reach Buda and pressure Vienna. Then pivot to chateau
      VP, New World voyages, and Genoa. France that diversifies its VP
      sources beats France that fights everyone.
    </p>
  </article>

  <article class="walkthrough">
    <h4>Papacy: bind Charles to you, take Florence, set up debates</h4>
    <p>
      Leo X is your starting Pope. You face two simultaneous fights — the
      political/military fight in Italy, and the rearguard action against
      Luther in Germany — but the deepest truth of Papal play is this:
      <strong>without a loyal Hapsburg ally, you lose</strong>. A Charles
      V invading Rome is the Papal nightmare and the Protestant dream.
      Win Charles over, and he defends you against France and the
      Ottomans while you focus on your real game: St. Peter's, debates,
      and the Counter-Reformation.
    </p>
    <p>
      Turn 1 priority: <strong>take Florence</strong>. It is the most
      contested independent key in Italy, and you are the natural taker.
      If CP allows after Florence, start spending on St. Peter's — every
      CP into the basilica is a step toward 5 VP — and consider buying
      mercenaries you can later negotiate away as bargaining chips.
    </p>
    <p>
      You can argue to your alliance partners that burning books is
      premature without Paul IV (his bonus makes it powerful), so you are
      "saving CP" for later. In reality, you are stockpiling for St.
      Peter's and theological debates. Use the cover.
    </p>
    <p>
      <em>Leipzig Debate</em> is your strongest religious weapon early —
      especially in an Eck-versus-Tyndale matchup. Save it for the right
      moment.
    </p>
    <p>
      Turns 2 and 3 are about <strong>Venice</strong> (sometimes through
      a risky phony war with the Hapsburgs), granting Henry VIII his
      divorce, building St. Peter's, and steady debating. The Protestant
      will not run away from you in the early turns — and if they do,
      the Schmalkaldic League is your safety net. If it triggers before
      Turn 4, that is a gift: use Charles's appetite for control to push
      him into reclaiming the electorates while you focus on
      Counter-Reformation and St. Peter's.
    </p>
  </article>

  <article class="walkthrough">
    <h4>Protestant: translations, restraint, Printing Press explosion</h4>
    <p>
      You are unlike any other power. Until the Schmalkaldic League event
      triggers (mandatory by the end of Turn 4, sometimes earlier), you
      cannot move or build any military units. Your entire early game is
      religious.
    </p>
    <p>
      Turn 1 priority: <strong>translations and discipline</strong>.
      Luther's 95 Theses gives you 5 free Reformation attempts at the
      start of Turn 1, with one extra die each. Use them to flip key
      adjacencies. After that, spend CP on
      <em>Translate Scripture</em> to push the German New Testament
      track.
    </p>
    <p>
      The most important strategic discipline of Protestant play is
      <strong>restraint</strong>. Stay around 10–11 Protestant German
      spaces through Turn 3 — including all six electorates and ideally a
      North Sea port. Going above 12 triggers the Schmalkaldic League
      early, and you usually want that delayed: more time to build
      translations and debaters before the Hapsburgs can attack you.
    </p>
    <p>
      <em>Printing Press</em> deserves special attention. It has two
      distinct uses. The first: if you draw it (or retrieve it via
      <em>Here I Stand</em>) on Turn 1, 2, or 3, play it as soon as you
      can use it — its event gives every Reformation attempt one extra
      die for the rest of the turn, and that bonus stacks with the bonus
      attempts from finishing a translation. Combine the two and you can
      flip more spaces in one impulse than the Papacy can defend.
    </p>
    <p>
      The second, deeper use: hold three translations
      <em>almost</em> complete — one space short on the German, English,
      and French New Testament tracks — through Turn 3. On Turn 4, with
      <em>Printing Press</em> in play, finish all three translations in
      a single turn. Each completion gives you 6 free Reformation
      attempts in its language zone, all rolling with Printing Press's
      extra die. That is up to 18 attempts in one turn, with a die
      bonus, hitting three different language zones. It can flip the
      table. The setup takes restraint — you are deliberately
      under-converting in earlier turns to maximize the explosion later
      — but no other Protestant strategy threatens an instant Religious
      Victory the way this one does.
    </p>
  </article>
</section>

<section id="learn-ch11">
  <h3>Chapter 11 — Are you ready?</h3>
  <p>
    Test yourself against these ten questions. If you can answer most of
    them, you are ready to play. If a question stumps you, click through
    to the relevant chapter for a refresher.
  </p>

  <ol class="self-check">
    <li>
      What are the five ways to win Here I Stand, and which one is
      restricted to the Protestant power? <a href="#learn-ch3">→ Chapter 3</a>
    </li>
    <li>
      What is the difference between a key, an electorate, and a fortress?
      <a href="#learn-ch4">→ Chapter 4</a>
    </li>
    <li>
      What are the two ways to play a card, and why is the choice usually
      hard? <a href="#learn-ch5">→ Chapter 5</a>
    </li>
    <li>
      How much CP does it cost to move a formation? To assault a
      fortified space? To control an unfortified space?
      <a href="#learn-ch6">→ Chapter 6</a>
    </li>
    <li>
      In a field battle, how many dice does the defender roll for being
      the defender? <a href="#learn-ch7">→ Chapter 7</a>
    </li>
    <li>
      To capture a fortified key, how many separate impulses do you
      typically need at minimum? <a href="#learn-ch7">→ Chapter 7</a>
    </li>
    <li>
      In the Diplomacy Phase, what kinds of agreements are
      <em>binding</em>, and what kinds are not?
      <a href="#learn-ch8">→ Chapter 8</a>
    </li>
    <li>
      What does the Schmalkaldic League event change for the Protestant
      power? <a href="#learn-ch9">→ Chapter 9</a>
    </li>
    <li>
      In a Reformation attempt, do you count <em>total hits</em> or only
      the <em>highest single die</em> on each side?
      <a href="#learn-ch9">→ Chapter 9</a>
    </li>
    <li>
      What is your Home card for the power you are playing, and what does
      it do? <a href="#learn-ch5">→ Chapter 5</a>
    </li>
  </ol>

  <p class="callout">
    If you got most of these right, you are ready. Sit down to your first
    game knowing two things: you will make mistakes, and you will have
    fun anyway. That is how everyone learns Here I Stand.
  </p>
</section>
  `;
}

// ── Here I Stand: GLOSSARY content ──────────────────────────────────────────

function _helpGlossaryTablesHIS() {
  return `
<section id="glossary-intro">
  <h2>Glossary &amp; Quick Reference</h2>
  <p class="lede">
    A lookup of every term used in this Help and on the Here I Stand
    map, plus quick-reference tables for combat and actions. For exact
    rule wordings, edge cases, and official errata, consult the official
    GMT rulebook — a download link is on the Links tab.
  </p>
  <p class="note">
    Tip: use the search bar at the top to jump to any term. Each entry
    has a copyable anchor, so you can share a definition with another
    player.
  </p>
</section>

<section id="glossary-action-table">
  <h3>Action table</h3>
  <p>
    Every action you can take during the Action Phase, with its CP cost
    by power. A dash means the action is not available. Numbers on the
    left of each row are the CP cost; on the right is the rulebook
    section for the full rule.
  </p>
  <table class="action-table">
    <thead>
      <tr>
        <th>Action</th>
        <th>Ott</th><th>Hap</th><th>Eng</th><th>Fra</th><th>Pap</th><th>Pro</th>
        <th>§</th>
      </tr>
    </thead>
    <tbody>
      <tr><td>Move formation in clear</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>13</td></tr>
      <tr><td>Move formation over pass</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>13</td></tr>
      <tr><td>Naval move</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>—</td><td>16</td></tr>
      <tr><td>Buy mercenary</td><td>—</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>17</td></tr>
      <tr><td>Raise regular troop</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>17</td></tr>
      <tr><td>Raise cavalry (Sipahi)</td><td>1</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>17</td></tr>
      <tr><td>Build naval squadron</td><td>2</td><td>2</td><td>2</td><td>2</td><td>2</td><td>—</td><td>17</td></tr>
      <tr><td>Build corsair</td><td>1</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>17</td></tr>
      <tr><td>Assault / foreign war</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>17</td></tr>
      <tr><td>Control unfortified space</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>1</td><td>12</td></tr>
      <tr><td>Initiate piracy in sea zone</td><td>2</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>16</td></tr>
      <tr><td>Explore</td><td>—</td><td>2</td><td>2</td><td>2</td><td>—</td><td>—</td><td>20</td></tr>
      <tr><td>Colonize</td><td>—</td><td>2</td><td>3</td><td>3</td><td>—</td><td>—</td><td>20</td></tr>
      <tr><td>Conquer</td><td>—</td><td>4</td><td>4</td><td>4</td><td>—</td><td>—</td><td>20</td></tr>
      <tr><td>Translate scripture</td><td>—</td><td>—</td><td>—</td><td>—</td><td>—</td><td>1</td><td>18</td></tr>
      <tr><td>Publish treatise</td><td>—</td><td>—</td><td>3</td><td>—</td><td>—</td><td>2</td><td>18</td></tr>
      <tr><td>Call theological debate</td><td>—</td><td>—</td><td>—</td><td>—</td><td>3</td><td>3</td><td>18</td></tr>
      <tr><td>Build St. Peter's</td><td>—</td><td>—</td><td>—</td><td>—</td><td>1</td><td>—</td><td>18</td></tr>
      <tr><td>Burn books</td><td>—</td><td>—</td><td>—</td><td>—</td><td>2</td><td>—</td><td>18</td></tr>
      <tr><td>Found Jesuit university</td><td>—</td><td>—</td><td>—</td><td>—</td><td>3</td><td>—</td><td>18</td></tr>
    </tbody>
  </table>
  <p class="note">
    Three actions are limited to once per turn per power: Explore,
    Colonize, Conquer. All other actions can be repeated within the same
    impulse.
  </p>
</section>

<section id="glossary-quick-tables">
  <h3>Quick combat reference</h3>

  <h4 id="quick-field-battle">Field battle dice</h4>
  <ul>
    <li><strong>Attacker:</strong> 1 die per land unit + best leader's Battle Rating.</li>
    <li><strong>Defender:</strong> 1 die per land unit + best leader's Battle Rating + 1 (defender bonus).</li>
    <li><strong>Hits:</strong> 5 or 6.</li>
    <li><strong>Tie:</strong> defender wins.</li>
  </ul>

  <h4 id="quick-assault">Assault dice</h4>
  <ul>
    <li><strong>Attacker, vs empty fortification:</strong> 1 die per unit + leader Battle Rating. Cavalry ignored.</li>
    <li><strong>Attacker, vs defended fortification:</strong> 1 die per <em>2</em> units (round up) + leader Battle Rating. Cavalry ignored.</li>
    <li><strong>Defender:</strong> 1 die per unit + leader Battle Rating + 1 (defender bonus). Cavalry ignored.</li>
    <li><strong>Hits:</strong> 5 or 6. Cavalry can take losses here.</li>
    <li><strong>Win condition:</strong> attacker scored ≥1 hit, all defending land units eliminated, ≥1 attacker survived.</li>
  </ul>

  <h4 id="quick-naval">Naval combat dice</h4>
  <ul>
    <li><strong>Each squadron:</strong> 2 dice.</li>
    <li><strong>Each corsair:</strong> 1 die.</li>
    <li><strong>Best naval leader:</strong> +1 die per Battle Rating point.</li>
    <li><strong>Defender bonus:</strong> +1 die <em>only</em> if combat is in a port.</li>
    <li><strong>Casualties:</strong> 1 squadron eliminated per <em>2</em> hits. Odd hits against loser eliminate one extra squadron; odd hits against winner are wasted.</li>
  </ul>

  <h4 id="quick-intercept-avoid">Intercept &amp; Avoid Battle</h4>
  <ul>
    <li><strong>Roll:</strong> 2d6 + best leader's Battle Rating.</li>
    <li><strong>Success:</strong> modified result of 9 or higher.</li>
    <li><strong>Ottoman cavalry modifier:</strong> +1 if attempting with cavalry; opponents −1 against Ottoman stack containing cavalry.</li>
    <li><strong>No interception across a pass.</strong></li>
  </ul>

  <h4 id="quick-reformation">Reformation &amp; Counter-Reformation</h4>
  <ul>
    <li>Compare <em>highest single die</em>, not total hits.</li>
    <li>Protestant ≥6 = automatic success in target language zone.</li>
    <li>Papal ≥6 = automatic success in target language zone, but only if Paul III or Julius III is the current Pope.</li>
    <li>Ties: go to whichever side is in the target language zone (Protestant in their target; Papacy elsewhere).</li>
  </ul>
</section>
  `;
}

function _helpGlossaryEntriesHIS() {
  return `
<dt id="g-action-phase">Action Phase</dt>
<dd>The sixth phase of each turn. Powers take impulses in <a href="#g-impulse-order">Impulse Order</a> until all six pass consecutively. The longest phase of every turn.</dd>

<dt id="g-active-power">Active power</dt>
<dd>The power currently taking an impulse, action, or initiating an event. Used throughout the rules to designate who plays.</dd>

<dt id="g-administrative-rating">Administrative Rating</dt>
<dd>A ruler attribute. Indicates how many cards a power may hold from one turn to the next. A power with too many cards must play down to this number before passing.</dd>

<dt id="g-allied">Allied</dt>
<dd>A one-turn pact between two major powers. Allows shared movement spaces and naval loans, but not combined offensive operations. See <a href="#learn-ch8">LEARN Chapter 8</a>.</dd>

<dt id="g-army-leader">Army leader</dt>
<dd>A leader counter that affects land combat. Has a Battle Rating (extra dice in field battle, intercept, assault, avoid battle) and a Command Rating (max units in a formation).</dd>

<dt id="g-assault">Assault</dt>
<dd>A 1 CP action to attempt capture of a fortified space already under siege. Cannot be performed in the same impulse the siege began (with rare event exceptions).</dd>

<dt id="g-attrition">Attrition</dt>
<dd>Loss of half a stack's units (rounded up) during the Winter Phase if the stack cannot trace a clear path home through friendly-controlled spaces free of unrest.</dd>

<dt id="g-auto-win">Auto Win space</dt>
<dd>The rightmost square on a power card's "Cards and VP Per Key" track. If all squares to its left are uncovered (i.e., your power controls enough enemy keys, none in unrest) <em>at the start of an Action Phase</em>, you win a Military Victory immediately.</dd>

<dt id="g-avoid-battle">Avoid Battle</dt>
<dd>An attempt by enemy units in a Move action's destination space to flee to an adjacent space before combat. 2d6 + leader Battle Rating ≥ 9 succeeds.</dd>

<dt id="g-base-vp">Base VP</dt>
<dd>VP from controlling keys (or, for the Protestants, electorates controlled both religiously and politically). Tracked on the power card.</dd>

<dt id="g-battle-rating">Battle Rating</dt>
<dd>Top number on a leader counter. Adds dice in field battles, assaults, naval combat, and intercept/avoid battle attempts.</dd>

<dt id="g-bonus-vp">Bonus VP</dt>
<dd>One-off VP from winning wars, foreign wars, successful exploration/conquest, burning Protestant debaters, disgracing Papal debaters, completing Bible translations, and certain events.</dd>

<dt id="g-burn-books">Burn Books</dt>
<dd>A 2 CP Papal action. Initiates 2 Counter-Reformation attempts in a single language zone.</dd>

<dt id="g-burnt-debater">Burnt at the stake</dt>
<dd>A Protestant debater eliminated in a theological debate they lost decisively (Papal hits exceeded the Protestant's debate value). Awards the Papacy VP equal to the debater's debate value.</dd>

<dt id="g-capital">Capital</dt>
<dd>A double-bordered key. Each major power has one capital (Hapsburgs have two: Valladolid and Vienna; Protestants have none). Capitals enable Spring Deployment and gain 1 free regular each Winter.</dd>

<dt id="g-card-bonus">Card Bonus</dt>
<dd>A ruler attribute. Grants +1 card per turn during the Card Draw Phase if your current ruler has it.</dd>

<dt id="g-card-draw-phase">Card Draw Phase</dt>
<dd>The second phase of each turn. New leaders, debaters, and reformers enter; new cards are added to the deck; the deck is reshuffled; cards are dealt.</dd>

<dt id="g-cavalry">Cavalry (Sipahi)</dt>
<dd>Ottoman-only land unit type. 1 CP to raise. Helps in interception and avoid battle (+1 modifier). Ineffective in sieges (cavalry ignored when counting assault dice).</dd>

<dt id="g-combat-card">Combat card</dt>
<dd>Card type playable as event only during a battle, assault, or naval combat in which the owner's units participate. May also be played for CP normally.</dd>

<dt id="g-command-rating">Command Rating</dt>
<dd>Bottom number on an army leader counter (in a yellow box). Maximum number of land units the leader can include in a formation.</dd>

<dt id="g-committed-debater">Committed debater</dt>
<dd>A debater flipped to the gray side, having been used this turn (in a debate, an event, or to provide a bonus). Vulnerable in further debates. Flipped back to uncommitted in Winter.</dd>

<dt id="g-control">Control</dt>
<dd>The political owner of a space. Tracked by control markers. Default is the home power; changes via the Control Unfortified Space action, successful Assault, Negotiation, Suing for Peace, minor power activation, or Event card play.</dd>

<dt id="g-corsair">Corsair</dt>
<dd>Ottoman-only naval unit. Built at 1 CP after <em>Barbary Pirates</em> triggers. Rolls 1 die in naval combat. Required for piracy.</dd>

<dt id="g-counter-reformation">Counter-Reformation attempt</dt>
<dd>A Papal attempt to flip a Protestant space back to Catholic. Triggered by Burn Books action or specific events. Compare <em>highest single die</em> on each side.</dd>

<dt id="g-cp">CP (Command Points)</dt>
<dd>The number in the shield in a card's top-left corner (1 to 5). Spent on actions during your impulse. Cannot be saved across impulses.</dd>

<dt id="g-debater">Debater</dt>
<dd>A counter representing a religious thinker. Used in theological debates. Has a debate value and a unique special bonus printed on the front side. Protestant debaters are partitioned by language zone (German/English/French); Papal debaters can debate in any zone.</dd>

<dt id="g-debate-value">Debate value</dt>
<dd>Number in the middle of a debater's counter. Adds dice in theological debates and determines whether the loser is burnt or disgraced.</dd>

<dt id="g-defender-bonus">Defender bonus</dt>
<dd>+1 die awarded to the defending side in field battles and assaults, and in naval combat fought in a port. Not awarded in naval combat in a sea zone.</dd>

<dt id="g-diet-of-worms">Diet of Worms</dt>
<dd>The fourth phase of Turn 1 only. Hapsburg, Papacy, and Protestant secretly commit one card each. Protestant adds 4 to their card's CP value for dice; Hapsburg and Papacy combine their hits. Winner flips spaces in the German language zone equal to the hit difference.</dd>

<dt id="g-diplomacy-phase">Diplomacy Phase</dt>
<dd>The third phase of each turn. Five segments: Negotiation, Peace, Ransom, Excommunication, War. See <a href="#learn-ch8">LEARN Chapter 8</a>.</dd>

<dt id="g-disgraced-debater">Disgraced</dt>
<dd>A Papal debater eliminated in a theological debate they lost decisively (Protestant hits exceeded the Papal's debate value). Awards the Protestant VP equal to the debater's debate value.</dd>

<dt id="g-displacement">Displacement</dt>
<dd>When control of a space changes via negotiation, peace, intervention, or events, units of the previous owner are moved to the nearest fortified space they control (land) or port (naval).</dd>

<dt id="g-domination">Domination Victory</dt>
<dd>From Turn 4 onward, a power wins if its VP total is below 25 but at least 5 ahead of every other power at end of turn.</dd>

<dt id="g-dow">DOW (Declaration of War)</dt>
<dd>Declaring war on a major or minor power. Costs CP shown on the Diplomatic Status Display (major) or 1–2 CP (minor). Mostly happens in the War Segment of the Diplomacy Phase, but five events trigger DOW during the Action Phase.</dd>

<dt id="g-electorate">Electorate</dt>
<dd>A hexagonal fortified space in Germany. Six total. Each represents a Holy Roman Emperor elector. Critical for Hapsburg and Protestant VP. LOC cannot pass through electorates until <em>Schmalkaldic League</em> triggers.</dd>

<dt id="g-enemy">Enemy</dt>
<dd>Any element controlled by a power currently at war with the active power. Papal and Protestant debaters are always considered enemies of each other, regardless of the war state.</dd>

<dt id="g-excommunication">Excommunication</dt>
<dd>Papal action via the <em>Papal Bull</em> Home card. Targets a reformer or ruler. Reformer: removed from map for the rest of the turn. Ruler: −1 card per turn until lifted, plus 2 unrest markers in their Catholic home spaces.</dd>

<dt id="g-explore">Explore</dt>
<dd>2 CP action for England, France, or Hapsburg. Sends an explorer to the New World; the voyage is resolved during the New World Phase. Once per turn per power.</dd>

<dt id="g-field-battle">Field battle</dt>
<dd>Combat in a non-fortified space, or outside the walls of a fortified space, between active formation and defenders. See <a href="#quick-field-battle">field battle dice</a>.</dd>

<dt id="g-foreign-wars">Foreign Wars</dt>
<dd>Off-map conflicts triggered by events (<em>Revolt in Egypt</em>, <em>Revolt in Ireland</em>, <em>War in Persia</em>). Force the Ottoman or English player to commit units off-map until the foreign army is destroyed. Costs −1 card per turn while ongoing.</dd>

<dt id="g-formation">Formation</dt>
<dd>A stack of land units in one space, optionally with army leaders, that moves and fights as one entity. Size limited by Command Rating of leaders present.</dd>

<dt id="g-fortified-space">Fortified space</dt>
<dd>A space with walls. Three types: <a href="#g-key">key</a> (square), <a href="#g-electorate">electorate</a> (hexagon), <a href="#g-fortress">fortress</a> (eight-pointed star). Requires siege + assault to capture.</dd>

<dt id="g-fortress">Fortress</dt>
<dd>An eight-pointed star fortified space. No VP, no card bonus, but its walls force a siege. Defensive value only.</dd>

<dt id="g-friendly">Friendly</dt>
<dd>Any element controlled by the active power or its current ally.</dd>

<dt id="g-home-card">Home card</dt>
<dd>A power-specific card that starts in hand every turn. Powerful and identity-defining. Once played, goes on the power card (not the discard pile). You may not pass while it is unplayed in your hand.</dd>

<dt id="g-home-space">Home space</dt>
<dd>A space colored to match a power's color on the map. The default controller is that power. A power's "home" includes all its colored spaces.</dd>

<dt id="g-impulse">Impulse</dt>
<dd>A single turn within the Action Phase: one power plays one card (for CP or as event) or passes. The Action Phase consists of many impulses cycling in Impulse Order.</dd>

<dt id="g-impulse-order">Impulse Order</dt>
<dd>The fixed turn order: Ottoman → Hapsburg → England → France → Papacy → Protestant.</dd>

<dt id="g-independent">Independent</dt>
<dd>A space (gray) or unit not controlled by any major or minor power. Independent units never count as friendly or enemy for any rule. Independent spaces can be entered freely.</dd>

<dt id="g-independent-key">Independent key</dt>
<dd>One of four keys starting independent: Metz, Milan, Florence, Tunis. (In the 1517 scenario, Milan starts under French control and Tunis under Hapsburg control — only Metz and Florence are truly independent at start.) Can be besieged by any power without a DOW.</dd>

<dt id="g-interception">Interception</dt>
<dd>An enemy attempt to insert units adjacent to a Move action's destination into the destination space. 2d6 + leader Battle Rating ≥ 9 succeeds.</dd>

<dt id="g-janissaries">Janissaries</dt>
<dd>The Ottoman Home card. Three uses: 5 CP, build 4 regulars in one impulse (effectively 8 CP equivalent), or roll extra dice in a battle <em>after</em> seeing the result — a powerful combat lifeline.</dd>

<dt id="g-jesuit-university">Jesuit university</dt>
<dd>A Papal religious asset. Two appear when <em>Society of Jesus</em> triggers; more can be founded for 3 CP. Adds 2 dice in adjacent Reformation/Counter-Reformation attempts when in target space, 1 die in adjacent spaces.</dd>

<dt id="g-key">Key</dt>
<dd>A square fortified space. The most valuable space type — controlling keys yields VP and additional cards. Six are capitals (double-bordered). Most games are decided by who controls which keys.</dd>

<dt id="g-language-zone">Language zone</dt>
<dd>A region of the map color-coded by language: English (pale red), French (pale blue), German (gray), Italian (pale purple), Spanish (pale yellow). Some spaces (tan background) lie outside all zones. Determines target zones for religious actions.</dd>

<dt id="g-leader">Leader</dt>
<dd>A counter representing a notable person. Two types: army leader (lands) and naval leader (sea). Both have a Battle Rating; army leaders also have a Command Rating.</dd>

<dt id="g-loc">LOC (Line of Communication)</dt>
<dd>A traceable path from a friendly fortified home space to a target space, free of enemy units, unrest, and (until <em>Schmalkaldic League</em>) electorates. Required for Assault and Control Unfortified Space actions.</dd>

<dt id="g-major-power">Major power</dt>
<dd>One of six powers controlled by a player: Ottoman, Hapsburg, England, France, Papacy, Protestant. Each has a power card.</dd>

<dt id="g-mandatory-event">Mandatory Event</dt>
<dd>Card type with red title. Must be played during the turn drawn. Event resolves first, then 2 CP. Cannot be retrieved from discard. Cannot be chosen by the player when discarding.</dd>

<dt id="g-mercenary">Mercenary</dt>
<dd>A land unit. 1 CP to buy. Cheaper than regulars but may desert at key moments. All powers except Ottoman can build them. May be transferred between powers via diplomacy (up to 4 per turn between two powers).</dd>

<dt id="g-military-victory">Military Victory</dt>
<dd>An automatic win during the Action Phase when a power (not Protestant) controls enough enemy keys to uncover the Auto Win space on its power card, with none in unrest. Must hold at the moment Action Phase begins.</dd>

<dt id="g-minor-power">Minor power</dt>
<dd>One of four non-player powers: Genoa, Hungary-Bohemia, Scotland, Venice. May be activated as an ally of a major power (with restrictions) or remain inactive.</dd>

<dt id="g-naval-leader">Naval leader</dt>
<dd>A leader counter for naval combat. Blue background. Battle Rating affects naval combat, naval intercept, naval avoid battle. Ottoman naval leaders Barbarossa and Dragut also have a Piracy rating.</dd>

<dt id="g-naval-squadron">Naval squadron</dt>
<dd>A naval unit with white sails. 2 CP to build. Rolls 2 dice in naval combat; eliminated by 2 hits. Required for blockade conditions and naval transport. Only the Protestants cannot build squadrons.</dd>

<dt id="g-naval-transport">Naval transport</dt>
<dd>A special variant of Move Formation in Clear, allowing up to 5 land units (plus leaders) to cross sea zones via friendly naval units. 1 CP per sea zone crossed plus 1 CP for entering the destination port.</dd>

<dt id="g-new-world-phase">New World Phase</dt>
<dd>The eighth phase of each turn. Resolves voyages of exploration first, then voyages of conquest.</dd>

<dt id="g-passing">Passing</dt>
<dd>Skipping an impulse. Forbidden while you hold a Home card or Mandatory Event, or while you have more cards than your Administrative Rating. Action Phase ends when all six powers pass consecutively.</dd>

<dt id="g-pass">Pass (terrain)</dt>
<dd>A dashed connection between spaces, mostly in the Pyrenees, Alps, and Balkans. Costs 2 CP to move over (instead of 1). Blocks Spring Deployment, blocks interception, slows religious spread, inhibits adjacency for control.</dd>

<dt id="g-phony-war">Phony War</dt>
<dd>A −1 VP marker for a power that DOWs Scotland or Venice and triggers French or Papal intervention. Removed when actual combat occurs against the minor or the intervening major. Becomes permanent if peace is made before any combat.</dd>

<dt id="g-piracy">Piracy</dt>
<dd>Ottoman-only 2 CP action. Targets a major power's adjacent port. Hits result in eliminated squadrons, stolen cards, or VP for the Ottoman. Capped at 10 piracy VP per game and 4 piracy actions per turn.</dd>

<dt id="g-piracy-rating">Piracy rating</dt>
<dd>The "P" number on certain Ottoman naval leader counters (Barbarossa P1, Dragut P2). Adds extra piracy dice when present in the targeted sea zone.</dd>

<dt id="g-port">Port</dt>
<dd>A space with one or more anchor symbols, providing access to one or two sea zones. Naval units launch and dock at ports.</dd>

<dt id="g-power-card">Power card</dt>
<dd>The reference card for each major power. Tracks ruler, hand size, base VP, special VP tracks, and bonus VP. The Papacy and Protestant power cards also track religious progression.</dd>

<dt id="g-publish-treatise">Publish Treatise</dt>
<dd>Protestant action (2 CP) or English action (3 CP). Initiates 2 Reformation attempts in a chosen language zone (English-only for English).</dd>

<dt id="g-ransom">Ransom</dt>
<dd>Recovering a captured army leader by giving the capturing power a random card draw. Done in the Ransom Segment of the Diplomacy Phase or via negotiation.</dd>

<dt id="g-reformation-attempt">Reformation attempt</dt>
<dd>A Protestant (or English, when publishing treatises) attempt to flip a Catholic space to Protestant. Compare <em>highest single die</em> on each side. See <a href="#quick-reformation">Reformation quick reference</a>.</dd>

<dt id="g-reformer">Reformer</dt>
<dd>An immobile Protestant counter on the map (Luther in Wittenberg, Zwingli in Zürich, Calvin in Geneva, Cranmer in London). Adds Protestant dice to nearby religious attempts: 2 in own space, 1 in adjacent.</dd>

<dt id="g-regular">Regular</dt>
<dd>A standard land unit. 2 CP to raise. All powers (major and minor) have regulars. Stripe across the bottom shows the power's color.</dd>

<dt id="g-religious-influence">Religious influence</dt>
<dd>The dominant Christian denomination of a space (Catholic or Protestant). Tracked by the side of the control marker showing. Ottoman home spaces are immune.</dd>

<dt id="g-religious-victory">Religious Victory</dt>
<dd>An automatic win for the Protestant power if at any moment 50+ spaces are under Protestant religious influence with none in unrest.</dd>

<dt id="g-renegade-leader">Renegade Leader</dt>
<dd>An extra army leader brought into play by the <em>Charles Bourbon</em> event. Removed during Winter.</dd>

<dt id="g-response-card">Response card</dt>
<dd>Card type with blue title. Played as event during another player's impulse, battle, or event play. Can interrupt. May also be played for CP normally.</dd>

<dt id="g-ruler">Ruler</dt>
<dd>The current monarch / sultan / pope of a major power. Has Administrative Rating and Card Bonus. English and Papal rulers also affect religious resolution. Hapsburg ruler is always Charles V; Ottoman ruler is always Suleiman I; the other four powers' rulers change via Mandatory Events.</dd>

<dt id="g-schmalkaldic-league">Schmalkaldic League</dt>
<dd>The pivotal Mandatory Event that lifts the Protestant's restrictions: they can now build, move, gain control of spaces, and be DOW'd. Mandatory by end of Turn 4 if not played earlier. Triggers automatic state of war: Hapsburg vs Protestant, Papacy vs Protestant. These wars cannot be ended.</dd>

<dt id="g-sea-zone">Sea zone</dt>
<dd>A blue region between coasts. Naval units operate here. The map has 14 sea zones. Some sea zones connect to others (North Sea / Irish Sea, North Sea / Baltic Sea); others are separated by two-zone ports (Messina, Gibraltar, Istanbul).</dd>

<dt id="g-siege">Siege</dt>
<dd>A state where attacker units in a fortified space outnumber defenders inside the walls. Begins automatically when defenders withdraw inside or attackers win a field battle in a fortified space with more units than withdrew. Units under siege cannot move, intercept, or avoid battle.</dd>

<dt id="g-space">Space</dt>
<dd>A city or town on the map, represented by a square (key), hexagon (electorate), eight-pointed star (fortress), or circle (unfortified). Spaces are connected by lines for movement.</dd>

<dt id="g-special-vp">Special VP</dt>
<dd>VP from power-specific sources (Henry's male heir for England, chateaux for France, St. Peter's for Papacy, piracy for Ottoman, electorates for Hapsburg, Protestant spaces for Papacy and Protestant, English Protestant spaces for England).</dd>

<dt id="g-spring-deployment">Spring Deployment</dt>
<dd>The fifth phase of each turn. Each power (not Protestant) may move one formation from its capital to a friendly-controlled space, free of CP cost. Subject to path restrictions; the event <em>Spring Preparations</em> bypasses some.</dd>

<dt id="g-st-peters">St. Peter's</dt>
<dd>The Papal building project. Each CP spent advances a marker; reaching the rightmost space scores 1 VP and resets the marker. Maximum 5 VP per game.</dd>

<dt id="g-standard-victory">Standard Victory</dt>
<dd>The most common win. At end of any turn, if any power has 25+ VP, the highest VP total wins. Tiebreaker: previous turn's VP totals.</dd>

<dt id="g-suing-for-peace">Suing for peace</dt>
<dd>The losing side in a war voluntarily ending it during the Peace Segment of the Diplomacy Phase. Costs control of home spaces, 2 units, and per-key/leader/space-pair payment to recover anything. Awards the winner War Winner VP.</dd>

<dt id="g-theological-debate">Theological debate</dt>
<dd>A 3 CP action by Papacy or Protestant. Random debater attacks; defender chosen from committed or uncommitted enemy debaters. Hits roll with debater value + situational dice. Decisive losers are burnt or disgraced.</dd>

<dt id="g-time-limit">Time Limit Victory</dt>
<dd>End of Turn 9 fallback. If no one has won, highest VP total wins. Tiebreaker: previous turn.</dd>

<dt id="g-translate-scripture">Translate Scripture</dt>
<dd>Protestant 1 CP action. Advances a Bible translation marker (German, English, or French) one space on either the New Testament track (6 spaces to complete) or the Full Bible track (10 spaces). Completing tracks awards 6 free Reformation attempts and (for Full Bible) 1 VP plus +1 die modifier.</dd>

<dt id="g-uncommitted-debater">Uncommitted debater</dt>
<dd>A debater on its white-background side, available to use a bonus or defend with full dice. Flipped to committed when used. Reset to uncommitted in Winter.</dd>

<dt id="g-unfortified-space">Unfortified space</dt>
<dd>A circular space. Captured by 1 CP via the Control Unfortified Space action — no siege required.</dd>

<dt id="g-unrest">Unrest</dt>
<dd>A status marker on a space, placed by certain events, excommunication, or Carlstadt's bonus. Disables LOC, spring deployment, retreat, avoid battle, religious adjacency contribution, and VP for that space. Removed via the Control Unfortified Space action.</dd>

<dt id="g-victory-determination">Victory Determination Phase</dt>
<dd>The ninth and final phase of each turn. Check for Standard, Domination, and Time Limit victories. If no winner, advance the turn marker.</dd>

<dt id="g-vp">VP (Victory Points)</dt>
<dd>The currency of victory. Sum of base, special, and bonus VP. Tracked on each power card and on the VP track on the map.</dd>

<dt id="g-war-winner-vp">War Winner VP</dt>
<dd>A bonus VP marker awarded to the victor of a war ended by suing for peace. 1 VP, +1 if the Ottoman was a participant.</dd>

<dt id="g-white-peace">White peace</dt>
<dd>A war ended by mutual agreement during the Negotiation Segment. No War Winner VP awarded. Cannot end Schmalkaldic-triggered Hapsburg/Papacy vs Protestant wars.</dd>

<dt id="g-winter-phase">Winter Phase</dt>
<dd>The seventh phase of each turn. Loaned squadrons return; Renegade Leader removed; naval and land units return home (with attrition if no clear path); alliances dissolve; +1 regular per friendly capital; piracy markers removed; debaters reset; overdue Mandatory Events resolve.</dd>

<dt id="g-withdraw">Withdraw into fortifications</dt>
<dd>An optional defensive action when an active formation enters a fortified space the defender controls and has 4 or fewer units present. Defenders go inside the walls, possibly placing the space under siege.</dd>
  `;
}

// ── Here I Stand: REFERENCE TABLES content ──────────────────────────────────

function _helpReferenceTablesHIS() {
  return `
<section id="reference-tables">
  <header id="reference-tables-header">
    <h3>Reference Tables</h3>
    <p>
      Game-specific lookups — online play, declarations of war, debaters,
      the New World, Henry's wives, chateaux, and the Forced Mandatory
      Cards schedule.
    </p>
  </header>

  <section id="ref-online-tips">
    <h3>Online Play Tips</h3>

    <h4>How to retrieve a specific card in Vassal</h4>
    <p>
      Right-click on the deck and choose "Move all cards to the
      right". Then right-click on the cards displayed and choose the
      one you want.
    </p>

    <h4>Henry's Heir Status indicator in ACTS</h4>
    <p>
      ACTS does not natively model Henry's heir succession. Use the
      following indicator values to track which heir cards should be
      added to the deck:
    </p>
    <table class="reference-table">
      <thead>
        <tr>
          <th>Indicator</th>
          <th>Action</th>
          <th>When to set</th>
        </tr>
      </thead>
      <tbody>
        <tr>
          <td>1</td>
          <td>Next turn Anne Boleyn cards are added to the deck</td>
          <td>In Turn 3 (unless Henry is not married to Anne Boleyn)</td>
        </tr>
        <tr>
          <td>2</td>
          <td>Next turn Edward VI is added to the deck</td>
          <td>In Turn 5 (unless Edward isn't born)</td>
        </tr>
        <tr>
          <td>3</td>
          <td>Next turn Mary I is added to the deck</td>
          <td>Just after Edward is played if he is sick (or in Turn 5 if he wasn't born)</td>
        </tr>
        <tr>
          <td>4</td>
          <td>Next turn Elizabeth I is added to the deck</td>
          <td>Just after Mary is played</td>
        </tr>
      </tbody>
    </table>
  </section>

  <section id="ref-diplomacy-tables">
    <h3>Diplomacy</h3>

    <h4>Declaration of War — CP cost matrix</h4>
    <p>
      The CP cost to declare war on another power. The cost is
      symmetric (declarer = declared), so the matrix is shown as an
      upper triangle: read the row as "this power declares on...",
      and the column as "the target power". Empty cells in the
      lower-left triangle mirror the cell on the other side of the
      diagonal.
    </p>
    <p>
      Notation: numbers are CP costs; "WAR with SL" means the war
      is automatic when the Schmalkaldic League event triggers
      (Hapsburg–Protestant and Papacy–Protestant only); "N/A" means
      the declaration is not allowed; "Natural Ally" / "start at War"
      are pre-existing relationships. The Protestants cannot declare
      any war before the Schmalkaldic League; after it, they can DOW
      minor powers (cost 2). Where two numbers appear (e.g. "3 / 1"),
      the first is the standard cost and the second is the discounted
      cost — the Hapsburg's first DOW on England is reduced by 2 CP
      after Henry VIII marries Anne Boleyn.
    </p>

    <table class="reference-table dow-table">
      <thead>
        <tr>
          <th>Declarer ↓ / Target →</th>
          <th>Hapsburg</th>
          <th>England</th>
          <th>France</th>
          <th>Papacy</th>
          <th>Protestant</th>
          <th>Genoa</th>
          <th>Hungary</th>
          <th>Scotland</th>
          <th>Venice</th>
        </tr>
      </thead>
      <tbody>
        <tr class="row-ottoman">
          <th>Ottoman</th>
          <td>2</td><td>2</td><td>2</td><td>2</td><td>2</td>
          <td>1</td><td>N/A (start at War)</td><td>N/A</td><td>1</td>
        </tr>
        <tr class="row-hapsburg">
          <th>Hapsburg</th>
          <td class="diag" colspan="1"></td>
          <td>3 / 1</td><td>3</td><td>4</td><td>WAR with SL</td>
          <td>2</td><td>N/A (Natural Ally)</td><td>1</td><td>2</td>
        </tr>
        <tr class="row-england">
          <th>England</th>
          <td class="diag" colspan="2"></td>
          <td>3</td><td>2</td><td>N/A</td>
          <td>1</td><td>N/A</td><td>1</td><td>N/A</td>
        </tr>
        <tr class="row-france">
          <th>France</th>
          <td class="diag" colspan="3"></td>
          <td>3</td><td>2</td>
          <td>1</td><td>N/A</td><td>2 (Natural Ally)</td><td>1</td>
        </tr>
        <tr class="row-papacy">
          <th>Papacy</th>
          <td class="diag" colspan="4"></td>
          <td>WAR with SL</td>
          <td>2</td><td>N/A</td><td>N/A</td><td>2 (Natural Ally)</td>
        </tr>
        <tr class="row-protestant">
          <th>Protestant</th>
          <td class="diag" colspan="5"></td>
          <td>2</td><td>N/A</td><td>N/A</td><td>2</td>
        </tr>
      </tbody>
    </table>

    <p class="note">
      Source: GMT rulebook Diplomatic Status Display. For the full
      rules of declarations of war, see the rulebook.
    </p>
  </section>

  <section id="ref-debaters-table">
    <h3>Debaters</h3>

    <h4>Debaters — values, effects, language zones</h4>
    <p>
      Each debater's value is the number of dice they roll in
      theological debates (modified by attacker/defender bonuses). The
      superpower text describes the debater's special bonus — usable
      once per turn while the debater is uncommitted. Background color
      indicates the debater's language zone for Protestants;
      Papal debaters can debate in any zone.
    </p>

    <table class="reference-table debaters-table">
      <thead>
        <tr>
          <th>Debater</th>
          <th>Value</th>
          <th>Superpower</th>
          <th>Power</th>
          <th>Turn</th>
          <th>Language</th>
        </tr>
      </thead>
      <tbody>
        <tr class="row-papacy"><th>Eck</th><td>3</td><td>+1 die in debate attacks</td><td>Papacy</td><td>1</td><td>All</td></tr>
        <tr class="row-papacy"><th>Campeggio</th><td>2</td><td>If 5, 6 in 1 die, no losing spaces</td><td>Papacy</td><td>1</td><td>All</td></tr>
        <tr class="row-papacy"><th>Aleander</th><td>2</td><td>Debate winner flips 1 extra space</td><td>Papacy</td><td>1</td><td>All</td></tr>
        <tr class="row-papacy"><th>Tetzel</th><td>1</td><td>1 CP to St Peter's with burn books</td><td>Papacy</td><td>1</td><td>All</td></tr>
        <tr class="row-papacy"><th>Cajetan</th><td>1</td><td>Target 3 spaces in 1 zone with burn books</td><td>Papacy</td><td>1</td><td>All</td></tr>
        <tr class="row-papacy"><th>Contarini</th><td>2</td><td>+1 die near Charles V</td><td>Papacy</td><td>2</td><td>All</td></tr>
        <tr class="row-papacy"><th>Pole</th><td>3</td><td>+1 die at Council of Trent</td><td>Papacy</td><td>5</td><td>All</td></tr>
        <tr class="row-papacy"><th>Caraffa</th><td>2</td><td>Target 3 spaces in ALL zones with burn books</td><td>Papacy</td><td>5</td><td>All</td></tr>
        <tr class="row-papacy"><th>Loyola</th><td>4</td><td>University with 2 CP's</td><td>Papacy</td><td>6</td><td>All</td></tr>
        <tr class="row-papacy"><th>Faber</th><td>3</td><td>+2 dice in electorates</td><td>Papacy</td><td>6</td><td>All</td></tr>
        <tr class="row-papacy"><th>Canisius</th><td>3</td><td>+1 die near Regensburg</td><td>Papacy</td><td>6</td><td>All</td></tr>
        <tr class="row-papacy"><th>Gardiner</th><td>3</td><td>+1 die in debate attacks in English</td><td>Papacy</td><td>7</td><td>All</td></tr>

        <tr class="zone-german"><th>Luther</th><td>4</td><td>+1 to German Translation</td><td>Protestant</td><td>1</td><td>German</td></tr>
        <tr class="zone-german"><th>Melanchthon</th><td>3</td><td>+1 to German Translation</td><td>Protestant</td><td>1</td><td>German</td></tr>
        <tr class="zone-german"><th>Bucer</th><td>2</td><td>+1 die near Strasburg</td><td>Protestant</td><td>1</td><td>German</td></tr>
        <tr class="zone-german"><th>Carlstadt</th><td>1</td><td>Target 3 spaces in German. Unrest if failed</td><td>Protestant</td><td>1</td><td>German</td></tr>
        <tr class="zone-german"><th>Zwingli</th><td>3</td><td>+1 die near Zurich</td><td>Protestant</td><td>2</td><td>German</td></tr>
        <tr class="zone-german"><th>Oekolampadius</th><td>2</td><td>+1 die near Basel</td><td>Protestant</td><td>2</td><td>German</td></tr>
        <tr class="zone-german"><th>Bullinger</th><td>2</td><td>Substitute 2nd round debater (any zone)</td><td>Protestant</td><td>3</td><td>German</td></tr>

        <tr class="zone-english"><th>Tyndale</th><td>2</td><td>+1 to English Translation</td><td>Protestant</td><td>2</td><td>English</td></tr>
        <tr class="zone-english"><th>Cranmer</th><td>3</td><td>+1 die near London</td><td>Protestant</td><td>4*</td><td>English</td></tr>
        <tr class="zone-english"><th>Coverdale</th><td>2</td><td>+1 to English Translation</td><td>Protestant</td><td>4*</td><td>English</td></tr>
        <tr class="zone-english"><th>Latimer</th><td>2</td><td>+1 die in England</td><td>Protestant</td><td>4*</td><td>English</td></tr>
        <tr class="zone-english"><th>Wishart</th><td>1</td><td>+1 die in Scotland</td><td>Protestant</td><td>6</td><td>English</td></tr>
        <tr class="zone-english"><th>Knox</th><td>3</td><td>+1 die in England or Scotland</td><td>Protestant</td><td>6</td><td>English</td></tr>

        <tr class="zone-french"><th>Calvin</th><td>4</td><td>Target 3 French speaking spaces</td><td>Protestant</td><td>4</td><td>French</td></tr>
        <tr class="zone-french"><th>Farel</th><td>2</td><td>+1 die near Geneva</td><td>Protestant</td><td>4</td><td>French</td></tr>
        <tr class="zone-french"><th>Cop</th><td>2</td><td>+1 die near Paris</td><td>Protestant</td><td>4</td><td>French</td></tr>
        <tr class="zone-french"><th>Olivetan</th><td>1</td><td>+1 to French Translation</td><td>Protestant</td><td>4</td><td>French</td></tr>
      </tbody>
    </table>

    <p class="note">
      Whenever a superpower says <em>"near"</em>, it means within a
      maximum of 2 spaces of distance. *English-zone Protestant
      debaters marked Turn 4 enter on the turn after Henry VIII
      marries Anne Boleyn (Turn 4 if marriage happens earlier).
    </p>
  </section>

  <section id="ref-newworld-tables">
    <h3>New World</h3>

    <h4>Explorers, Conquistadors and Colonies</h4>
    <p>
      Numeric value (where present) is the modifier added to the
      voyage roll for that figure. Markers labeled "0 Marker" are
      generic conquest markers for England and France (those powers
      do not have named conquistadors; they roll generic conquests).
    </p>

    <table class="reference-table newworld-table">
      <thead>
        <tr>
          <th>Name</th>
          <th>Modifier</th>
          <th>Type</th>
          <th>Power</th>
        </tr>
      </thead>
      <tbody>
        <tr class="row-england"><th>Willoughby</th><td>0</td><td>Explorer</td><td>England</td></tr>
        <tr class="row-england"><th>Chancellor</th><td>1</td><td>Explorer</td><td>England</td></tr>
        <tr class="row-england"><th>Rut</th><td>1</td><td>Explorer</td><td>England</td></tr>

        <tr class="row-france"><th>Roberval</th><td>0</td><td>Explorer</td><td>France</td></tr>
        <tr class="row-france"><th>Verrazano</th><td>2</td><td>Explorer</td><td>France</td></tr>
        <tr class="row-france"><th>Cartier</th><td>3</td><td>Explorer</td><td>France</td></tr>

        <tr class="row-hapsburg"><th>Narváez</th><td>−1</td><td>Explorer</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>De Vaca</th><td>0</td><td>Explorer</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Leon</th><td>1</td><td>Explorer</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>De Soto</th><td>2</td><td>Explorer</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Orellana</th><td>3</td><td>Explorer</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Magellan</th><td>4</td><td>Explorer</td><td>Hapsburg</td></tr>

        <tr class="row-england"><th>Marker</th><td>0</td><td>Conquistador</td><td>England</td></tr>
        <tr class="row-england"><th>Marker</th><td>0</td><td>Conquistador</td><td>England</td></tr>

        <tr class="row-france"><th>Marker</th><td>0</td><td>Conquistador</td><td>France</td></tr>
        <tr class="row-france"><th>Marker</th><td>0</td><td>Conquistador</td><td>France</td></tr>

        <tr class="row-hapsburg"><th>Cordova</th><td>1</td><td>Conquistador</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Coronado</th><td>1</td><td>Conquistador</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Montejo</th><td>2</td><td>Conquistador</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Pizarro</th><td>3</td><td>Conquistador</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Cortez</th><td>4</td><td>Conquistador</td><td>Hapsburg</td></tr>

        <tr class="row-england"><th>Roanoke Island</th><td>—</td><td>Colony</td><td>England</td></tr>
        <tr class="row-england"><th>Jamestown</th><td>—</td><td>Colony</td><td>England</td></tr>

        <tr class="row-france"><th>Montreal</th><td>—</td><td>Colony</td><td>France</td></tr>
        <tr class="row-france"><th>Charlebourg Royal</th><td>—</td><td>Colony</td><td>France</td></tr>

        <tr class="row-hapsburg"><th>Cuba</th><td>—</td><td>Colony</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Puerto Rico</th><td>—</td><td>Colony</td><td>Hapsburg</td></tr>
        <tr class="row-hapsburg"><th>Hispaniola</th><td>—</td><td>Colony</td><td>Hapsburg</td></tr>
      </tbody>
    </table>

    <h4>Voyage Resolution Tables</h4>

    <p>
      Each turn during the New World Phase, voyages of exploration
      are resolved before voyages of conquest. Explorers are selected
      randomly from the active power's pool; conquest order is fixed.
    </p>

    <p><strong>Order of resolution:</strong></p>
    <ul>
      <li>Exploration: random selection per power. Resolution order: 1. England, 2. France, 3. Hapsburg.</li>
      <li>Conquest: random selection for Hapsburg. Resolution order: 1. Hapsburg, 2. England, 3. France.</li>
    </ul>

    <p><strong>Modifiers applied to all voyage rolls:</strong></p>
    <ul>
      <li>+X, where X is the explorer's or conquistador's numeric value.</li>
      <li>+2 if <em>Mercator's Map</em> was played to initiate this voyage.</li>
      <li>−1 if the "Exploration Underway" marker for this power is on the Uncharted side (no previous explorer trips this game).</li>
    </ul>

    <h4>Exploration Table</h4>
    <table class="reference-table">
      <thead>
        <tr><th>Modified roll</th><th>Result</th></tr>
      </thead>
      <tbody>
        <tr><td>4 or less</td><td>KILLED. Explorer removed from game.</td></tr>
        <tr><td>5 or 6</td><td>Return without success. Explorer returned to pool.</td></tr>
        <tr><td>7</td><td>St Lawrence (1 VP) — also possible with 8 or 9.</td></tr>
        <tr><td>8</td><td>Great Lakes (1 VP) — also possible with 9.</td></tr>
        <tr><td>9</td><td>Mississippi River (1 VP).</td></tr>
        <tr><td>10 or higher</td>
            <td>
              Choose one:
              <ul>
                <li>Pacific Strait (1 VP) and attempt circumnavigation.</li>
                <li>Amazon River (2 VP).</li>
                <li>Treat as 7, 8 or 9 result.</li>
              </ul>
            </td>
        </tr>
      </tbody>
    </table>

    <h4>Circumnavigation Table</h4>
    <table class="reference-table">
      <thead>
        <tr><th>Modified roll</th><th>Result</th></tr>
      </thead>
      <tbody>
        <tr><td>9 or less</td><td>KILLED.</td></tr>
        <tr><td>10 or 11</td><td>Circumnavigation success (3 VP).</td></tr>
        <tr><td>12 or higher</td><td>Circumnavigation success (3 VP) + draw 1 card immediately.</td></tr>
      </tbody>
    </table>

    <h4>Conquest Table</h4>
    <table class="reference-table">
      <thead>
        <tr><th>Modified roll</th><th>Result</th></tr>
      </thead>
      <tbody>
        <tr><td>6 or less</td><td>KILLED.</td></tr>
        <tr><td>7 or 8</td><td>Return without success.</td></tr>
        <tr><td>9</td><td>Maya (1 VP).</td></tr>
        <tr><td>10</td><td>Aztec (2 VP).</td></tr>
        <tr><td>11 or higher</td><td>Inca (2 VP).</td></tr>
      </tbody>
    </table>
  </section>

  <section id="ref-henry-tables">
    <h3>Henry's Wives</h3>

    <h4>Wives and consequences</h4>
    <table class="reference-table">
      <thead>
        <tr>
          <th>Wife</th>
          <th>When</th>
          <th>Consequences</th>
        </tr>
      </thead>
      <tbody>
        <tr><th>Catherine of Aragon</th><td>Initial</td><td>Starting wife.</td></tr>
        <tr><th>Ask for Divorce</th><td>From Turn 2</td><td>If granted by Papacy: 2 CP discount on next Hapsburg DOW against England.</td></tr>
        <tr><th>Anne Boleyn</th><td>From Turn 3</td><td>Reformation of England starts; Cranmer, Coverdale, Latimer enter play; English-zone Protestant debaters (turn 4*) become available.</td></tr>
        <tr><th>Jane Seymour</th><td>—</td><td>+1 on her Pregnancy roll.</td></tr>
        <tr><th>Anne of Cleves</th><td>—</td><td>If England and Protestant are allied at marriage, both draw 1 card after the Pregnancy roll.</td></tr>
        <tr><th>Kathryn Howard</th><td>—</td><td>England draws 1 card after the Pregnancy roll.</td></tr>
        <tr><th>Katherine Parr</th><td>—</td><td>No additional bonus, but ensures both Edward and Elizabeth are born.</td></tr>
      </tbody>
    </table>

    <h4>Pregnancy roll table</h4>
    <p>
      Each time Henry marries a new wife, roll 1d6 (with applicable
      modifier from the wife's special). Result determines the heir
      (or lack thereof) for that marriage:
    </p>
    <table class="reference-table">
      <thead>
        <tr><th>Roll</th><th>Result</th></tr>
      </thead>
      <tbody>
        <tr><td>1</td><td>FAIL — no heir.</td></tr>
        <tr><td>2</td><td>FAIL — no heir.</td></tr>
        <tr><td>3</td><td>When England next passes, advance the Marital Status marker and re-roll.</td></tr>
        <tr><td>4</td><td>Elizabeth I (eventual heir if no male heir is born).</td></tr>
        <tr><td>5</td><td>Sick Edward.</td></tr>
        <tr><td>6</td><td>Healthy Edward.</td></tr>
      </tbody>
    </table>
    <ul>
      <li>If England rolls a 6 or rolls a 4 and a 5, stop rolling — both an Edward and Elizabeth are now established.</li>
      <li>If England rolls a result that has already occurred for a previous wife, treat it as the next available higher result.</li>
    </ul>
  </section>

  <section id="ref-chateaux-table">
    <h3>Chateaux</h3>

    <h4>Chateaux roll table</h4>
    <p>
      Each time France plays <em>Patron of the Arts</em> as an event,
      roll 1d6 modified per the table. Result determines VP gained
      and card draws/discards.
    </p>
    <table class="reference-table">
      <thead>
        <tr><th>Modified roll</th><th>Result</th></tr>
      </thead>
      <tbody>
        <tr><td>8 or higher</td><td>Gain 1 VP and draw 2 cards, then discard any 1 card.</td></tr>
        <tr><td>5 to 7</td><td>Gain 1 VP and draw 1 card.</td></tr>
        <tr><td>3 or 4</td><td>Gain 1 VP and draw 1 card, then discard any 1 card.</td></tr>
        <tr><td>2 or less</td><td>Gain no VP and draw 2 cards, then discard any 1 card.</td></tr>
      </tbody>
    </table>

    <h4>Modifiers</h4>
    <ul>
      <li>+2 if French controls Milan</li>
      <li>+1 if French controls Florence</li>
      <li>+2 if French controls 3 keys in Italy</li>
      <li>−1 if a French home space is controlled by another power</li>
      <li>−2 if enemy troops are in a French home space</li>
    </ul>

    <p class="note">
      Maximum 6 VP from chateaux per game. Once 6 are accrued,
      <em>Patron of the Arts</em> can no longer be played as event —
      only as a 5 CP card.
    </p>
  </section>

  <section id="ref-mandatory-cards">
    <h3>Forced Mandatory Cards</h3>

    <h4>Deadlines for Forced Mandatory Cards</h4>
    <p>
      The following Mandatory Event cards must occur by the end of
      the indicated turn. If not played voluntarily by then, they
      resolve automatically during the Winter Phase of the deadline
      turn (with the 2 CP that normally accompanies them ignored).
    </p>
    <table class="reference-table">
      <thead>
        <tr><th>Event</th><th>Deadline</th></tr>
      </thead>
      <tbody>
        <tr><td>Clement VII</td><td>Winter of Turn 2</td></tr>
        <tr><td>Barbary Pirates</td><td>Winter of Turn 3</td></tr>
        <tr><td>Schmalkaldic League</td><td>Winter of Turn 4</td></tr>
        <tr><td>Paul III</td><td>Winter of Turn 4</td></tr>
        <tr><td>Society of Jesus</td><td>Winter of Turn 6</td></tr>
      </tbody>
    </table>
  </section>
</section>
  `;
}




// ─────────────────────────────────────────────────────────────────────────────
// Registration request (public page)
// ─────────────────────────────────────────────────────────────────────────────

function _countryOptions(selected) {
  const sorted = [...COUNTRIES].sort((a, b) => a[1].localeCompare(b[1]));
  return sorted.map(([code, name]) =>
    `<option value="${escHtml(code)}"${selected === code ? " selected" : ""}>${escHtml(name)}</option>`
  ).join("");
}

async function loadRegisterPage() {
  const c = el("register-content");
  if (!c) return;

  if (currentUser) {
    c.innerHTML = `
      <div class="card" style="max-width:560px;margin:2rem auto;text-align:center">
        <h2 style="margin-bottom:1rem">You are already a member</h2>
        <p>You are signed in as <strong>${escHtml(currentUser.display_name)}</strong>.</p>
        <p style="margin-top:1rem"><a href="#" onclick="navigate('page-home')">Back to home</a></p>
      </div>`;
    return;
  }

  c.innerHTML = `
    <div class="card" style="max-width:600px;margin:2rem auto">
      <h2 style="margin-bottom:0.25rem">Request access</h2>
      <p style="color:var(--text-muted);font-size:0.9rem;margin-bottom:1.5rem">
        Fill in the form below. An administrator will review your request and send you an email to confirm.
      </p>

      <div id="reg-alert"></div>

      <!-- Block 1: Public info -->
      <div style="background:rgba(255,255,255,0.04);border:1px solid var(--border);border-radius:8px;padding:1rem;margin-bottom:1rem">
        <p style="font-size:0.75rem;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--gold-light);margin:0 0 0.75rem">
          🌍 Visible to everyone
        </p>
        <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.75rem">
          <div class="form-group" style="margin:0">
            <label>First name <span style="color:var(--danger)">*</span></label>
            <input id="reg-fname" type="text" maxlength="50" placeholder="First name" autocomplete="given-name"
              onblur="this.value=_nameAutoCase(this.value)">
            <div id="reg-fname-err" class="field-error"></div>
          </div>
          <div class="form-group" style="margin:0">
            <label>Last name <span style="color:var(--danger)">*</span></label>
            <input id="reg-lname" type="text" maxlength="50" placeholder="Last name" autocomplete="family-name"
              onblur="this.value=_nameAutoCase(this.value)">
            <div id="reg-lname-err" class="field-error"></div>
          </div>
        </div>
      </div>

      <!-- Block 2: Where you live, then the flag (chosen freely: it need not match the city) -->
      <div style="background:rgba(255,255,255,0.04);border:1px solid var(--border);border-radius:8px;padding:1rem;margin-bottom:1rem">
        <p style="font-size:0.75rem;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--text-muted);margin:0 0 0.75rem">
          📍 Where you live <span style="text-transform:none;letter-spacing:0;font-weight:400">(visible only to registered members)</span>
        </p>
        <div class="form-group" id="reg-city-picker-section">
          <label>City of residence</label>
          <p style="color:var(--text-muted);font-size:0.82rem;margin:0.2rem 0 0.4rem">Detecting nearest cities…</p>
          <p class="reg-map-note">Your city will also place you on the <strong>players map</strong>, so members near you can find you. Only the city is used, shown at the city's centre: never your address or exact location.</p>
        </div>
        <div class="form-group">
          <label>Timezone <span style="color:var(--text-muted);font-size:0.8rem">(from selected city)</span></label>
          <div style="display:flex;align-items:center;gap:0.75rem">
            <input id="reg-timezone" type="text" readonly value="" style="flex:1;background:var(--bg-input-disabled,var(--bg-card));color:var(--text-muted)">
            <span id="reg-tz-local-time" style="color:var(--text-muted);font-size:0.9rem;white-space:nowrap;min-width:3.5rem;text-align:right"></span>
          </div>
          <input id="reg-timezone-iana" type="hidden" value="">
          <input id="reg-city-id" type="hidden" value="">
        </div>
        <p style="font-size:0.75rem;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--gold-light);margin:1rem 0 0.5rem;padding-top:0.75rem;border-top:1px solid var(--border)">
          🌍 Your flag <span style="text-transform:none;letter-spacing:0;font-weight:400">(visible to everyone)</span>
        </p>
        <div class="form-group" style="margin-bottom:0">
          <label>Country <span style="color:var(--danger)">*</span></label>
          <p style="color:var(--text-muted);font-size:0.78rem;margin:0.2rem 0 0.4rem">The flag shown next to your name. Choose it freely: it does not have to match the city where you live.</p>
          <div style="display:flex;align-items:center;gap:0.6rem">
            <span id="reg-country-flag" style="flex:0 0 29px;width:29px;height:22px;display:inline-flex;align-items:center"></span>
            <select id="reg-country" onchange="_onRegCountryChange(this)" style="flex:0 1 200px;min-width:0">
              <option value="">— Select country —</option>
              ${_countryOptions("")}
            </select>
          </div>
          <div id="reg-country-err" class="field-error"></div>
        </div>
      </div>

      <!-- Block 3: Private info -->
      <div style="background:rgba(255,255,255,0.04);border:1px solid var(--border);border-radius:8px;padding:1rem;margin-bottom:1rem">
        <p style="font-size:0.75rem;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--text-muted);margin:0 0 0.75rem">
          🔒 Visible only to registered members
        </p>
        <div class="form-group">
          <label>Email <span style="color:var(--danger)">*</span></label>
          <input id="reg-email" type="email" placeholder="your@email.com" autocomplete="email">
          <div id="reg-email-err" class="field-error"></div>
        </div>
        <div class="form-group">
          <label>Phone <span style="color:var(--danger)">*</span></label>
          <div style="display:flex;gap:0.5rem">
            <select id="reg-phone-prefix" style="flex:0 0 auto;width:72px" onchange="this.dataset.touched=1;_onRegPrefixChange()">
              ${_phonePrefixOptions("")}
            </select>
            <input id="reg-phone-number" type="tel" placeholder="612 345 678" style="flex:1;min-width:0"
              onblur="_onRegPhoneBlur()">
          </div>
          <div style="color:var(--text-muted);font-size:0.78rem;margin-top:0.3rem;line-height:1.4">
            <strong>We very strongly recommend using a number with WhatsApp.</strong>
            99% of games are coordinated through WhatsApp (groups, diplomacy, scheduling).
            If you don't have it yet, please install it before your first game.
          </div>
          <div id="reg-phone-err" class="field-error"></div>
        </div>
        <div class="form-group">
          <label>Date of birth</label>
          <input id="reg-birthdate" type="date" max="${new Date().toISOString().split('T')[0]}">
        </div>
        <div class="form-group" style="margin-bottom:0">
          <label>Bio <span style="color:var(--text-muted);font-size:0.8rem">(tell us about yourself)</span></label>
          <textarea id="reg-bio" rows="3" maxlength="500" placeholder="How did you discover Here I Stand? Where do you play?"></textarea>
        </div>
      </div>

      <!-- Submission notice -->
      <p style="font-size:0.85rem;color:var(--text-muted);margin-bottom:1rem">
        Your request will be reviewed by an administrator. You will receive a confirmation email —
        <strong>please check your spam folder</strong> during the next 48 hours.
      </p>

      <button class="btn btn-primary" onclick="submitRegistration()">Submit request</button>
      <p style="margin-top:0.75rem;font-size:0.85rem">
        Already a member? <a href="#" onclick="openLoginModal()">Sign in</a>
      </p>
    </div>`;

  _loadRegisterCityPicker();
}

async function _loadRegisterCityPicker() {
  const section = el("reg-city-picker-section");
  if (!section) return;

  let nearest = [];
  try {
    const coords = await _geolocateByIP();
    const data = coords
      ? await API.cities.nearest(coords[0], coords[1])
      : await API.cities.nearest();
    nearest = data.nearest || [];
  } catch { /* geolocation unavailable */ }

  let opts = "";
  if (!nearest.length) {
    opts = `<option value="">— No location detected —</option>`;
  } else {
    nearest.forEach((c, i) => {
      opts += `<option value="${escHtml(JSON.stringify(c))}"${i === 0 ? " selected" : ""}>${escHtml(c.name)}, ${escHtml(c.region || c.country)}</option>`;
    });
  }

  const hint = nearest.length
    ? "5 nearest cities detected from your IP"
    : "Could not detect your location";

  section.innerHTML = `
    <label>City of residence</label>
    <p style="color:var(--text-muted);font-size:0.78rem;margin:0.2rem 0 0.4rem">${hint}</p>
    <select id="reg-city-select" onchange="_onRegCityChange(this)">${opts}</select>
    <p class="reg-map-note">Your city will also place you on the <strong>players map</strong>, so members near you can find you. Only the city is used, shown at the city's centre: never your address or exact location.</p>`;

  if (nearest.length) {
    _applyRegCityData(nearest[0]);
  }
}

function _onRegCityChange(sel) {
  if (!sel.value) {
    const tz = el("reg-timezone"); if (tz) tz.value = "";
    const tzIana = el("reg-timezone-iana"); if (tzIana) tzIana.value = "";
    const cid = el("reg-city-id"); if (cid) cid.value = "";
    _updateRegLocalTime();
    return;
  }
  try {
    _applyRegCityData(JSON.parse(sel.value));
  } catch { /* ignore */ }
}

// Applies city data (timezone, city id, local time, suggested phone prefix) to the register form.
function _applyRegCityData(city) {
  const tz    = el("reg-timezone");     if (tz)   tz.value   = city.tz      || "";
  const tzI   = el("reg-timezone-iana"); if (tzI)  tzI.value  = city.tz_iana || "";
  const cid   = el("reg-city-id");       if (cid)  cid.value  = city.id      || "";
  // The city never changes the flag: where someone lives and the flag they
  // play under are separate choices. It only suggests a phone prefix while
  // the member has not picked one.
  const psel = el("reg-phone-prefix");
  if (city.country && psel && !psel.dataset.touched) {
    psel.value = DIAL_CODES[city.country] || ""; _onRegPrefixChange();
  }
  _updateRegLocalTime();
}

function _onRegCountryChange(sel) {
  _updateRegCountryFlag(sel.value);
}

function _onRegPrefixChange() {
  const dialCode = el("reg-phone-prefix")?.value || "";
  const numEl = el("reg-phone-number");
  if (numEl) numEl.placeholder = dialCode === "1" ? "(661) 706-4575" : "612 345 678";
}

function _updateRegCountryFlag(code) {
  const flagEl = el("reg-country-flag");
  if (flagEl) flagEl.innerHTML = code ? flagLgImg(code) : "";
}

function _updateRegLocalTime() {
  const tzIana = el("reg-timezone-iana")?.value;
  const span   = el("reg-tz-local-time");
  if (!span) return;
  if (!tzIana) { span.textContent = ""; return; }
  try {
    span.textContent = new Date().toLocaleTimeString("en-GB", {
      timeZone: tzIana, hour: "2-digit", minute: "2-digit", hour12: false,
    });
  } catch { span.textContent = ""; }
}

function _onRegPhoneBlur() {
  const numEl = el("reg-phone-number");
  if (!numEl || !numEl.value.trim()) return;
  const digits = numEl.value.replace(/[^0-9]/g, "");
  if (!digits) return;
  const dialCode = el("reg-phone-prefix")?.value || "";
  numEl.value = _formatLocalPhoneDigits(dialCode, digits);
}

function _setRegFieldError(fieldId, msg) {
  const el2 = el(fieldId);
  if (el2) el2.textContent = msg;
}

function _clearRegFieldErrors() {
  ["reg-fname-err","reg-lname-err","reg-email-err","reg-phone-err","reg-country-err"].forEach(id => {
    const e = el(id); if (e) e.textContent = "";
  });
}

async function submitRegistration() {
  _clearRegFieldErrors();
  clearAlert("reg-alert");

  const fname      = (el("reg-fname")?.value || "").trim();
  const lname      = (el("reg-lname")?.value || "").trim();
  const email      = (el("reg-email")?.value || "").trim();
  const dialCode   = el("reg-phone-prefix")?.value || "";
  const phoneLocal = (el("reg-phone-number")?.value || "").trim();
  const country    = el("reg-country")?.value || "";
  const cityId     = el("reg-city-id")?.value || "";
  const bdate      = el("reg-birthdate")?.value || "";
  const bio        = (el("reg-bio")?.value || "").trim();

  let hasError = false;

  if (!fname) { _setRegFieldError("reg-fname-err", "First name is required."); hasError = true; }
  else if (fname.length > 50) { _setRegFieldError("reg-fname-err", "Cannot exceed 50 characters."); hasError = true; }

  if (!lname) { _setRegFieldError("reg-lname-err", "Last name is required."); hasError = true; }
  else if (lname.length > 50) { _setRegFieldError("reg-lname-err", "Cannot exceed 50 characters."); hasError = true; }

  if (!email) { _setRegFieldError("reg-email-err", "Email is required."); hasError = true; }
  else if (!/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(email)) { _setRegFieldError("reg-email-err", "Enter a valid email address."); hasError = true; }

  if (!dialCode) {
    _setRegFieldError("reg-phone-err", "Please select a country prefix."); hasError = true;
  } else {
    const phoneDigits = phoneLocal.replace(/[^0-9]/g, "");
    if (phoneDigits.length < 6) {
      _setRegFieldError("reg-phone-err", "Enter at least 6 digits for the phone number."); hasError = true;
    } else if (phoneDigits.length > 15) {
      _setRegFieldError("reg-phone-err", "Phone number is too long (max 15 digits)."); hasError = true;
    }
  }

  if (hasError) return;

  // Format and combine: "+34 657 13 62 39"
  const phoneDigits = phoneLocal.replace(/[^0-9]/g, "");
  const formattedLocal = _formatLocalPhoneDigits(dialCode, phoneDigits);
  const phone = `+${dialCode} ${formattedLocal}`;

  const body = { first_name: fname, last_name: lname, email, phone };
  if (country) body.country = country;
  if (cityId)  body.city_id = parseInt(cityId, 10);
  if (bdate)   body.birth_date = bdate;
  if (bio)     body.bio = bio;

  const btn = document.querySelector("#register-content .btn-primary");
  if (btn) { btn.disabled = true; btn.textContent = "Submitting…"; }

  try {
    await API.registrations.submit(body);
    // Show success screen
    const c = el("register-content");
    if (c) {
      c.innerHTML = `
        <div class="card" style="max-width:560px;margin:2rem auto;text-align:center">
          <div style="font-size:3rem;margin-bottom:0.5rem">✅</div>
          <h2 style="margin-bottom:0.75rem">Request submitted!</h2>
          <p>Your registration request has been submitted successfully.</p>
          <p style="margin-top:0.5rem;color:var(--text-muted)">
            An administrator will review it shortly. Please check your inbox (and spam folder)
            in the next 48 hours for our confirmation email.
          </p>
          <p style="margin-top:1.5rem;font-size:0.9rem">
            <a href="#" onclick="navigate('page-home')">Back to home</a>
          </p>
        </div>`;
    }
  } catch (err) {
    if (btn) { btn.disabled = false; btn.textContent = "Submit request"; }
    showAlert("reg-alert", err.message || "Submission failed. Please try again.");
  }
}


// ─────────────────────────────────────────────────────────────────────────────
// Registrations admin page
// ─────────────────────────────────────────────────────────────────────────────

async function loadBirthdays() {
  const c = el("birthdays-content");
  if (!c) return;
  c.innerHTML = `<div class="loader"><div class="spinner"></div> Loading...</div>`;
  try {
    const list = await API.birthdays.upcoming(5);
    if (!list.length) {
      c.innerHTML = `<p style="color:var(--text-muted)">No birthdays on record yet.</p>`;
      return;
    }
    const rows = list.map(b => {
      const today = new Date(); today.setHours(0,0,0,0);
      const next  = new Date(b.next_birthday + "T00:00:00");
      const diff  = Math.round((next - today) / 86400000);
      const when  = diff === 0 ? "🎂 Today!" : diff === 1 ? "Tomorrow" : `In ${diff} days`;
      const [,mm,dd] = b.birth_date.split("-");
      const monthNames = ["Jan","Feb","Mar","Apr","May","Jun","Jul","Aug","Sep","Oct","Nov","Dec"];
      const dateStr = `${monthNames[parseInt(mm,10)-1]} ${parseInt(dd,10)}`;
      return `<tr>
        <td><strong>${b.name}</strong></td>
        <td>${dateStr}</td>
        <td>Turns ${b.age_turning}</td>
        <td style="color:var(--gold-light);font-weight:600">${when}</td>
      </tr>`;
    }).join("");
    c.innerHTML = `
      <table class="table" style="max-width:600px">
        <thead><tr><th>Player</th><th>Date</th><th>Age</th><th>When</th></tr></thead>
        <tbody>${rows}</tbody>
      </table>`;
  } catch (err) {
    c.innerHTML = `<p class="alert alert-error">${err.message}</p>`;
  }
}

let _regCurrentTab = "pending";

async function loadRegistrations() {
  const c = el("registrations-content");
  if (!c) return;
  c.innerHTML = `
    <div style="margin-bottom:1rem">
      <button class="btn${_regCurrentTab==="pending"  ? " btn-primary":""}" onclick="switchRegTab('pending')">Pending</button>
      <button class="btn${_regCurrentTab==="approved" ? " btn-primary":""}" style="margin-left:0.5rem" onclick="switchRegTab('approved')">Approved</button>
      <button class="btn${_regCurrentTab==="rejected" ? " btn-primary":""}" style="margin-left:0.5rem" onclick="switchRegTab('rejected')">Rejected</button>
    </div>
    <div id="reg-list-content"><p style="color:var(--text-muted)">Loading…</p></div>
    <div id="reg-detail-modal-overlay" class="modal-overlay" style="display:none">
      <div class="modal-box" style="max-width:640px;max-height:90vh;overflow-y:auto">
        <div id="reg-detail-modal-body"></div>
      </div>
    </div>`;
  _fetchRegList();
}

function switchRegTab(tab) {
  _regCurrentTab = tab;
  loadRegistrations();
}

async function _fetchRegList() {
  const lc = el("reg-list-content");
  if (!lc) return;
  try {
    const regs = await API.registrations.list(_regCurrentTab);
    if (!regs.length) {
      lc.innerHTML = `<p style="color:var(--text-muted)">No ${_regCurrentTab} registrations.</p>`;
      return;
    }
    lc.innerHTML = `
      <div style="overflow-x:auto">
        <table>
          <thead>
            <tr>
              <th>Date</th><th>Name</th><th>Email</th><th>Phone</th>
              <th>City</th><th>Country</th><th>Status</th>
            </tr>
          </thead>
          <tbody>
            ${regs.map(r => `
              <tr style="cursor:pointer" onclick="openRegDetail(${r.id})">
                <td>${formatDate(r.created_at)}</td>
                <td>${escHtml(r.first_name + " " + r.last_name)}</td>
                <td>${escHtml(r.email)}</td>
                <td>${escHtml(r.phone)}</td>
                <td>${r.city ? escHtml(r.city) + (r.city_region ? ", " + escHtml(r.city_region) : "") : "—"}</td>
                <td>${r.country ? (flagImg(r.country) + " " + escHtml(countryName(r.country))) : "—"}</td>
                <td>${statusBadge(r.status)}</td>
              </tr>`).join("")}
          </tbody>
        </table>
      </div>`;
    // Store regs for modal lookup
    window._regData = regs;
  } catch (err) {
    lc.innerHTML = `<div class="alert alert-error">${escHtml(err.message)}</div>`;
  }
}

function openRegDetail(id) {
  const reg = (window._regData || []).find(r => r.id === id);
  if (!reg) return;

  const overlay = el("reg-detail-modal-overlay");
  const body = el("reg-detail-modal-body");
  if (!overlay || !body) return;

  const isPending = reg.status === "pending";
  const infoRows = [
    ["ID", reg.id],
    ["Submitted", formatDate(reg.created_at)],
    ["City", reg.city ? escHtml(reg.city) + (reg.city_region ? ", " + escHtml(reg.city_region) : "") : "—"],
    ["Birth date", reg.birth_date ? escHtml(reg.birth_date) : "—"],
    ["IP address", reg.ip_address ? escHtml(reg.ip_address) : "—"],
    ["Status", statusBadge(reg.status)],
    ...(!isPending ? [
      ["Admin notes", reg.admin_notes ? escHtml(reg.admin_notes) : "—"],
      ["Reviewed at", reg.reviewed_at ? formatDate(reg.reviewed_at) : "—"],
    ] : []),
  ].map(([k, v]) => `<tr><td style="color:var(--text-muted);white-space:nowrap;padding-right:1rem;padding-bottom:0.3rem">${k}</td><td>${v}</td></tr>`).join("");

  const approveSection = isPending ? `
    <div style="border-top:1px solid var(--border);margin-top:1rem;padding-top:1rem">
      <p style="font-size:0.8rem;font-weight:600;text-transform:uppercase;letter-spacing:0.05em;color:var(--gold-light);margin:0 0 0.75rem">Review &amp; approve</p>
      <p style="font-size:0.82rem;color:var(--text-muted);margin-bottom:0.75rem">Edit any field before approving.</p>
      <div style="display:grid;grid-template-columns:1fr 1fr;gap:0.6rem;margin-bottom:0.6rem">
        <div class="form-group" style="margin:0">
          <label style="font-size:0.82rem">First name</label>
          <input id="ra-fname" type="text" value="${escHtml(reg.first_name)}">
        </div>
        <div class="form-group" style="margin:0">
          <label style="font-size:0.82rem">Last name</label>
          <input id="ra-lname" type="text" value="${escHtml(reg.last_name)}">
        </div>
      </div>
      <div class="form-group" style="margin-bottom:0.6rem">
        <label style="font-size:0.82rem">Email</label>
        <input id="ra-email" type="email" value="${escHtml(reg.email)}">
      </div>
      <div class="form-group" style="margin-bottom:0.6rem">
        <label style="font-size:0.82rem">Phone</label>
        <input id="ra-phone" type="tel" value="${escHtml(reg.phone)}">
      </div>
      <div class="form-group" style="margin-bottom:0.6rem">
        <label style="font-size:0.82rem">Country</label>
        <select id="ra-country">
          <option value="">— None —</option>
          ${_countryOptions(reg.country || "")}
        </select>
      </div>
      <div class="form-group" style="margin-bottom:0.75rem">
        <label style="font-size:0.82rem">Bio</label>
        <textarea id="ra-bio" rows="3" maxlength="500">${escHtml(reg.bio || "")}</textarea>
      </div>
      <div style="display:flex;gap:0.75rem;flex-wrap:wrap">
        <button class="btn btn-primary" onclick="_regApprove(${reg.id})">Approve</button>
        <button class="btn" style="background:var(--danger,#e74c3c);color:#fff" onclick="_regShowReject(${reg.id})">Reject</button>
      </div>
      <div id="reg-reject-form" style="display:none;margin-top:1rem">
        <div class="form-group">
          <label>Reason for rejection (optional)</label>
          <textarea id="reg-reject-notes" rows="3" maxlength="500" placeholder="Explain the reason (optional)…"></textarea>
        </div>
        <button class="btn" style="background:var(--danger,#e74c3c);color:#fff" onclick="_regRejectConfirm(${reg.id})">Confirm rejection</button>
        <button class="btn" style="margin-left:0.5rem" onclick="el('reg-reject-form').style.display='none'">Cancel</button>
      </div>
    </div>` : "";

  body.innerHTML = `
    <h3 style="margin-bottom:1rem">Registration #${reg.id}</h3>
    <table style="width:100%;margin-bottom:0.5rem;border-collapse:collapse"><tbody>${infoRows}</tbody></table>
    <div id="reg-modal-alert"></div>
    ${approveSection}
    <p style="margin-top:1rem"><a href="#" onclick="closeRegDetail()">Close</a></p>`;

  overlay.style.display = "flex";
}

function closeRegDetail() {
  const overlay = el("reg-detail-modal-overlay");
  if (overlay) overlay.style.display = "none";
}

function _regShowReject(id) {
  const rf = el("reg-reject-form");
  if (rf) rf.style.display = "";
}

async function _regApprove(id) {
  clearAlert("reg-modal-alert");
  const btn = document.querySelector("#reg-detail-modal-body .btn-primary");
  if (btn) { btn.disabled = true; btn.textContent = "Approving…"; }

  const overrides = { action: "approve" };
  const fname   = (el("ra-fname")?.value   || "").trim();
  const lname   = (el("ra-lname")?.value   || "").trim();
  const email   = (el("ra-email")?.value   || "").trim();
  const phone   = (el("ra-phone")?.value   || "").trim();
  const country = el("ra-country")?.value  || "";
  const bio     = (el("ra-bio")?.value     ?? "").trim();
  if (fname)   overrides.first_name = fname;
  if (lname)   overrides.last_name  = lname;
  if (email)   overrides.email      = email;
  if (phone)   overrides.phone      = phone;
  if (country) overrides.country    = country;
  overrides.bio = bio || null;

  try {
    await API.registrations.review(id, overrides);
    closeRegDetail();
    _fetchRegList();
  } catch (err) {
    if (btn) { btn.disabled = false; btn.textContent = "Approve"; }
    showAlert("reg-modal-alert", err.message || "Approval failed.");
  }
}

async function _regRejectConfirm(id) {
  clearAlert("reg-modal-alert");
  const notes = (el("reg-reject-notes")?.value || "").trim();
  const btn = document.querySelector("#reg-reject-form .btn");
  if (btn) { btn.disabled = true; btn.textContent = "Rejecting…"; }
  try {
    await API.registrations.review(id, { action: "reject", admin_notes: notes || null });
    closeRegDetail();
    _fetchRegList();
  } catch (err) {
    if (btn) { btn.disabled = false; btn.textContent = "Confirm rejection"; }
    showAlert("reg-modal-alert", err.message || "Rejection failed.");
  }
}


// ─────────────────────────────────────────────────────────────────────────────
// Web Push UI
// ─────────────────────────────────────────────────────────────────────────────

async function _pushState() {
  if (!window.Push || !Push.isSupported()) {
    return { kind: "unsupported" };
  }
  if (Push.isIOSWithoutPWA()) {
    return { kind: "ios_needs_pwa" };
  }
  if (Push.permission() === "denied") {
    return { kind: "denied" };
  }
  try {
    const sub = await Push.getSubscription();
    return { kind: sub ? "subscribed" : "unsubscribed" };
  } catch (e) {
    return { kind: "error", message: e.message };
  }
}

async function refreshPushUI() {
  const state = await _pushState();
  const navIcon = el("nav-push-toggle");
  const statusBox = el("profile-push-status");
  const profileBtn = el("profile-push-toggle-btn");

  // Nav icon
  if (navIcon) {
    if (!currentUser) {
      navIcon.style.display = "none";
    } else if (state.kind === "subscribed") {
      navIcon.style.display = "";
      navIcon.textContent = "🔔";
      navIcon.title = "Browser notifications: ON (click to disable)";
    } else {
      navIcon.style.display = "";
      navIcon.textContent = "🔕";
      navIcon.title = "Browser notifications: OFF (click to enable)";
    }
  }

  // Profile section (only present on profile page)
  if (statusBox && profileBtn) {
    let label, btnText, btnShow = true, btnDisabled = false;
    switch (state.kind) {
      case "unsupported":
        label = "<span style='color:var(--text-muted)'>This browser doesn't support push notifications.</span>";
        btnShow = false; break;
      case "ios_needs_pwa":
        label = "<span style='color:#e67e22'>iPhone: add this site to your Home Screen first, then come back and enable.</span>";
        btnShow = false; break;
      case "denied":
        label = "<span style='color:#e74c3c'>You blocked notifications for this site. Re-enable them in your browser's site settings, then reload.</span>";
        btnShow = false; break;
      case "subscribed":
        label = "<span style='color:#27ae60'>✓ Notifications are enabled on this device.</span>";
        btnText = "Disable notifications"; break;
      case "unsubscribed":
        label = "<span style='color:var(--text-muted)'>Notifications are off on this device.</span>";
        btnText = "Enable notifications"; break;
      default:
        label = "<span style='color:#e74c3c'>" + escHtml(state.message || "Error") + "</span>";
        btnShow = false;
    }
    statusBox.innerHTML = label;
    profileBtn.style.display = btnShow ? "" : "none";
    if (btnText) profileBtn.textContent = btnText;
    profileBtn.disabled = btnDisabled;
  }
}

async function _doToggle(resultEl) {
  const setMsg = (html) => { if (resultEl) resultEl.innerHTML = html; };
  const state = await _pushState();
  try {
    if (state.kind === "subscribed") {
      await Push.unsubscribe();
      setMsg("<span style='color:var(--text-muted)'>Notifications disabled on this device.</span>");
    } else if (state.kind === "unsubscribed") {
      await Push.subscribe();
      setMsg("<span style='color:#27ae60'>✓ Notifications enabled.</span>");
    } else if (state.kind === "ios_needs_pwa") {
      alert("On iPhone: tap the Share icon in Safari and choose 'Add to Home Screen'. Open the app from your Home Screen and try again.");
    } else if (state.kind === "denied") {
      alert("Notifications are blocked for this site in your browser settings. Please re-enable them and reload.");
    } else if (state.kind === "unsupported") {
      alert("Push notifications are not supported in this browser.");
    }
  } catch (err) {
    setMsg("<span style='color:#e74c3c'>" + escHtml(err.message || "Error") + "</span>");
  }
  await refreshPushUI();
}

function togglePushFromNav()     { _doToggle(null); }
function togglePushFromProfile() { _doToggle(el("profile-push-result")); }

async function testPushFromProfile() {
  const resultEl = el("profile-push-result");
  resultEl.innerHTML = "<span style='color:var(--text-muted)'>Sending…</span>";
  try {
    const r = await Push.sendTest();
    if (r.delivered > 0) {
      resultEl.innerHTML = `<span style='color:#27ae60'>✓ Test push delivered to ${r.delivered} device(s). Check your notifications.</span>`;
    } else {
      resultEl.innerHTML = `<span style='color:#e67e22'>No active subscription on this device — enable notifications first.</span>`;
    }
  } catch (err) {
    resultEl.innerHTML = `<span style='color:#e74c3c'>${escHtml(err.message || "Error")}</span>`;
  }
}

// ─────────────────────────────────────────────────────────────────────────────
// Bootstrap
// ─────────────────────────────────────────────────────────────────────────────

// ---- Bootstrap ----
document.addEventListener("DOMContentLoaded", () => {
  el("login-form").addEventListener("submit", handleLogin);
  el("forgot-form").addEventListener("submit", handleForgot);
  el("reset-form").addEventListener("submit", handleReset);
  if (window.Push && Push.isSupported()) {
    Push.registerSW().catch(() => { /* not critical */ });
  }
  _applyEnvBanner();
  checkAuth();
});

// Non-production environments get a loud maroon theme + "TESTING ENVIRONMENT"
// title so it's always obvious this isn't the live site.
async function _applyEnvBanner() {
  try {
    const cfg = await fetch("/api/config").then(r => r.ok ? r.json() : null);
    if (cfg && cfg.is_production === false) {
      document.body.classList.add("env-testing");
      const label = (cfg.environment || "testing").toUpperCase();
      const sub = document.querySelector(".nav-brand-sub");
      if (sub) sub.textContent = `🚧 ${label} ENVIRONMENT`;
      const header = document.querySelector(".site-header");
      if (header && !document.querySelector(".env-ribbon")) {
        const ribbon = document.createElement("div");
        ribbon.className = "env-ribbon";
        ribbon.textContent = `${label} ENVIRONMENT · not the live site`;
        header.prepend(ribbon);
      }
    }
  } catch { /* if the check fails, assume production styling */ }
}

// ============================================================
// Players map (/map, members only): every member in the city of their profile.
// A player is drawn at the centre of their city and the map stops at a zoom
// where whole cities are told apart, so it never reaches street level.
// Nearby cities merge into one numbered circle until there is room for them.
// ============================================================
const PMAP_CDN = "https://cdnjs.cloudflare.com/ajax/libs/";
const PMAP_MAX_ZOOM = 10;   // the level of a metropolitan area; streets begin around 13
let _pmap = null;           // { map, cluster, markers: {cityId: marker}, ring, data }
let _pmapLibs = null;

function _pmapLoadLibs() {
  if (_pmapLibs) return _pmapLibs;
  const css = href => new Promise(res => {
    const l = document.createElement("link");
    l.rel = "stylesheet"; l.href = href; l.crossOrigin = "anonymous";
    l.onload = l.onerror = res;
    document.head.appendChild(l);
  });
  const js = src => new Promise((res, rej) => {
    const s = document.createElement("script");
    s.src = src; s.crossOrigin = "anonymous";
    s.onload = res; s.onerror = () => rej(new Error("Could not load the map library"));
    document.head.appendChild(s);
  });
  _pmapLibs = Promise.all([
    css(PMAP_CDN + "leaflet/1.9.4/leaflet.min.css"),
    css(PMAP_CDN + "leaflet.markercluster/1.5.3/MarkerCluster.min.css"),
  ]).then(() => js(PMAP_CDN + "leaflet/1.9.4/leaflet.min.js"))
    .then(() => js(PMAP_CDN + "leaflet.markercluster/1.5.3/leaflet.markercluster.min.js"))
    .catch(e => { _pmapLibs = null; throw e; });
  return _pmapLibs;
}

function _pmapKm(a, b) {
  const R = 6371, r = Math.PI / 180;
  const dLat = (b.lat - a.lat) * r, dLon = (b.lon - a.lon) * r;
  const h = Math.sin(dLat / 2) ** 2 + Math.cos(a.lat * r) * Math.cos(b.lat * r) * Math.sin(dLon / 2) ** 2;
  return 2 * R * Math.asin(Math.min(1, Math.sqrt(h)));
}

function _pmapPinSize(n) { return Math.round(26 + 7 * Math.sqrt(n - 1)); }

function _pmapIcon(n, many) {
  const d = _pmapPinSize(n) + (many ? 6 : 0);
  return L.divIcon({
    className: "",
    html: `<span class="pmap-pin${many ? " pmap-pin-many" : ""}" style="width:${d}px;height:${d}px">${n}</span>`,
    iconSize: [d, d], iconAnchor: [d / 2, d / 2], popupAnchor: [0, -d / 2],
  });
}

function _pmapPlace(c) {
  return c.region && c.region !== c.name ? `${c.name}, ${c.region}` : c.name;
}

function _pmapPlayersHtml(c) {
  return `<div class="pmap-chips">${(c.players || []).map(p =>
    `<a class="pmap-chip" href="/players/${p.id}" data-nav>${escHtml(p.name)}</a>`).join("")}</div>`;
}

async function loadPlayersMap() {
  const box = el("pmap-map");
  if (!box) return;
  let data;
  try {
    [data] = await Promise.all([API.users.map(), _pmapLoadLibs()]);
  } catch (e) {
    box.innerHTML = `<div class="alert alert-error" style="margin:1rem">${escHtml(e.message || "Could not load the map")}</div>`;
    return;
  }
  const n = data.cities.length;
  el("pmap-sub").innerHTML = `<b>${data.total} player${data.total === 1 ? "" : "s"}</b> in <b>${n} cit${n === 1 ? "y" : "ies"}</b>. ` +
    `Everyone appears in the city of their profile, at the city's centre: never a more precise location.`;

  if (!_pmap) {
    box.innerHTML = "";
    const map = L.map(box, {
      minZoom: 2, maxZoom: PMAP_MAX_ZOOM, worldCopyJump: true,
      maxBounds: [[-75, -200], [85, 200]], maxBoundsViscosity: 0.8,
    }).setView([30, 0], 2);
    map.attributionControl.setPrefix('<a href="https://leafletjs.com" target="_blank" rel="noopener">Leaflet</a>');
    L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
      maxZoom: PMAP_MAX_ZOOM,
      attribution: '&copy; <a href="https://www.openstreetmap.org/copyright" target="_blank" rel="noopener">OpenStreetMap</a> contributors',
    }).addTo(map);
    const cluster = L.markerClusterGroup({
      maxClusterRadius: 48, showCoverageOnHover: false, spiderfyOnMaxZoom: true,
      iconCreateFunction: cl => _pmapIcon(cl.getAllChildMarkers().reduce((a, m) => a + m.options.count, 0), true),
    });
    map.addLayer(cluster);
    _pmap = { map, cluster, markers: {}, ring: null, data: null };
    el("pmap-center").addEventListener("change", () => _pmapNear(true));
    el("pmap-radius").addEventListener("change", () => _pmapNear(true));
  } else {
    _pmap.map.invalidateSize();
  }

  _pmap.data = data;
  _pmap.cluster.clearLayers();
  _pmap.markers = {};
  data.cities.forEach(c => {
    const m = L.marker([c.lat, c.lon], { icon: _pmapIcon(c.count, false), count: c.count, title: _pmapPlace(c), keyboard: true });
    m.bindPopup(() => `<div class="pmap-pop"><strong>${escHtml(_pmapPlace(c))}</strong>${_pmapPlayersHtml(c)}</div>`, { maxWidth: 280 });
    m.on("click", () => { const s = el("pmap-center"); if (s) { s.value = String(c.id); _pmapNear(false); } });
    _pmap.markers[c.id] = m;
    _pmap.cluster.addLayer(m);
  });

  const sel = el("pmap-center");
  const prev = sel.value;
  sel.innerHTML = `<option value="">Choose a city…</option>` + data.cities.slice()
    .sort((a, b) => a.name.localeCompare(b.name))
    .map(c => `<option value="${c.id}">${escHtml(_pmapPlace(c))} (${c.count})</option>`).join("");
  const mine = data.cities.find(c => c.id === data.my_city_id);
  sel.value = prev && data.cities.some(c => String(c.id) === prev) ? prev : (mine ? String(mine.id) : "");
  _pmapNear(true);
  setTimeout(() => _pmap && _pmap.map.invalidateSize(), 0);
}

function _pmapNear(fly) {
  if (!_pmap) return;
  const { map, data } = _pmap;
  const id = +el("pmap-center").value;
  const r = +el("pmap-radius").value;
  if (_pmap.ring) { map.removeLayer(_pmap.ring); _pmap.ring = null; }
  const c = data.cities.find(x => x.id === id);
  if (!c) {
    el("pmap-summary").textContent = "Choose a city, or click one on the map, to see who lives nearby.";
    el("pmap-results").innerHTML = "";
    if (fly && data.cities.length) map.fitBounds(L.latLngBounds(data.cities.map(x => [x.lat, x.lon])), { padding: [30, 30], maxZoom: 4 });
    return;
  }
  const hits = data.cities.map(x => ({ x, d: _pmapKm(c, x) })).filter(h => h.d <= r).sort((a, b) => a.d - b.d);
  const total = hits.reduce((a, h) => a + h.x.count, 0);
  el("pmap-summary").innerHTML = `<b>${total} player${total === 1 ? "" : "s"}</b> within ${r} km of ${escHtml(c.name)}, in ${hits.length} cit${hits.length === 1 ? "y" : "ies"}.`;
  el("pmap-results").innerHTML = hits.map(h => `
    <div class="pmap-res">
      <div class="pmap-res-h"><button type="button" class="pmap-res-city" onclick="_pmapShowCity(${h.x.id})">${escHtml(_pmapPlace(h.x))}</button>
        <span class="pmap-km">${h.d < 1 ? "here" : Math.round(h.d) + " km"}</span></div>
      ${_pmapPlayersHtml(h.x)}
    </div>`).join("");
  _pmap.ring = L.circle([c.lat, c.lon], { radius: r * 1000, className: "pmap-ring", interactive: false }).addTo(map);
  if (fly) map.fitBounds(_pmap.ring.getBounds(), { padding: [20, 20] });
}

function _pmapShowCity(id) {
  const m = _pmap && _pmap.markers[id];
  if (!m) return;
  _pmap.cluster.zoomToShowLayer(m, () => m.openPopup());
  el("pmap-map")?.scrollIntoView({ behavior: "smooth", block: "nearest" });
}
