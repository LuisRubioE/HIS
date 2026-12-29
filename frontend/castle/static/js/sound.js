// CASTLE's sound (the owner, 26 Dec 2026): the player of the files listed in
// /castle/static/audio/manifest.json, on the Web Audio API. After the owner's Twilight Struggle site.
//
//   - On until the reader turns it off (the owner, 29 Dec 2026), and silent until a click, a tap or a key:
//     the audio context is made then, never before, as browsers ask. What sounded before that is dropped,
//     but for the winner's pieces of a finished game, which wait for it.
//   - Two channels, music and effects, each with its switch and volume; the music goes down under an effect.
//   - The music never lays two pieces over each other but in a crossfade. Each scene (sound-cues.js) is a
//     list of pieces taken in turn; going back to a scene goes on from where it was left.
//   - An effect at a time: one asked while another sounds waits for it, the weightier of two stays, and
//     one that has waited too long is dropped.
//   - A hidden tab fades its music out. Of several tabs of CASTLE only one sounds (`holder`).
//   - Only files in the manifest are ever asked for: a piece still to come makes no request.
//
// This file has no DOM in it: what it needs of the browser comes in `env` (sound-ui.js; the tests give a fake).

export const CROSSFADE_S = 4;          // from one piece to the next, and from one scene to another
export const LEAVE_S = 1.5;            // music that stops: the tab hidden, the sound turned off, a fanfare coming
const BREATH_S = 1.2;                  // between two of the winner's pieces
const PREPARE_S = 25;                  // the next piece is fetched when this is left of the one playing
const RESUME_S = 25;                   // a piece left with less than this to go is not taken up again
const FX_GAP_S = .15, FX_WAIT_S = 8;   // between two effects; how long one may wait
const FX_LATE_S = 2;                   // an effect whose file took longer than this to come is not played
const DUCK = .45, DUCK_IN = .06, DUCK_OUT = .5;
const TICK_MS = 400;

export const DEFAULTS = { on: true, music: { on: true, volume: .5 }, effects: { on: true, volume: .7 } };
// Whatever was stored, as a whole and valid choice
export function cleanPrefs(v) {
  const p = v && typeof v === 'object' ? v : {};
  const ch = (k) => {
    const c = p[k] && typeof p[k] === 'object' ? p[k] : {};
    const n = typeof c.volume === 'number' && Number.isFinite(c.volume) ? Math.min(1, Math.max(0, c.volume)) : DEFAULTS[k].volume;
    return { on: typeof c.on === 'boolean' ? c.on : DEFAULTS[k].on, volume: n };
  };
  return { on: typeof p.on === 'boolean' ? p.on : DEFAULTS.on, music: ch('music'), effects: ch('effects') };
}
// A slider's half is heard as half: the ear is not linear
const loud = (v) => v * v;

export class SoundManager {
  // env: { createContext(), fetchBytes(url), base, setTimeout, clearTimeout }
  constructor(env, manifest = null) {
    this.env = env;
    this.man = manifest;
    this.prefs = cleanPrefs(null);
    this.ctx = null;
    this.hidden = false;
    this.holder = true;
    this.scene = null;                 // { key, list }
    this.track = null;                 // the piece playing: { id, key, src, gain, at, offset, len, fade }
    this.fading = [];                  // pieces on their way out
    this.places = new Map();           // scene key -> { n, offset }: which piece of its list, and where it was left
    this.buffers = new Map();          // url -> Promise of the decoded file
    this.bad = new Set();              // files that could not be played: not asked again
    this.loading = null;
    this.fanfare = null;               // { id, track } while the winner's pieces play
    this.due = null;                   // () => their names, until they can sound
    this.fx = null; this.fxNext = null; this.fxTimer = null;
    this.timer = null;
  }

  // ── what the page says ──
  setManifest(m) { this.man = m; this.sync(); }
  setPrefs(p) {
    this.prefs = cleanPrefs(p);
    if (!this.prefs.on && this.fx) this._stopFx();
    this._levels();
    this._power();
    this.sync();
  }
  // A click, a tap or a key: the browser lets a page sound from here on
  gesture() {
    if (!this.prefs.on) return;
    if (!this.ctx) {
      this.ctx = this.env.createContext();
      if (!this.ctx) return;
      const g = () => this.ctx.createGain();
      this.duck = g(); this.musicBus = g(); this.fxBus = g();
      this.musicBus.connect(this.duck); this.duck.connect(this.ctx.destination); this.fxBus.connect(this.ctx.destination);
      this.musicBus.gain.value = loud(this.prefs.music.volume); this.fxBus.gain.value = loud(this.prefs.effects.volume);
    }
    this._power();
    this.sync();
  }
  setHidden(h) { this.hidden = !!h; if (!h) this._power(); this.sync(); }
  setHolder(h) {
    if (this.holder === !!h) return;
    this.holder = !!h;
    if (!h) this._stopFx();
    this.sync();
  }
  // list: ids of the manifest's music in the order they are played; the missing ones are passed over
  setScene(scene) { this.scene = scene; this.sync(); }
  has(id) { return !!(this.man && this.man.music && this.man.music[id]); }
  get hasMusic() { return !!(this.man && Object.keys(this.man.music || {}).length); }

  // ── the music ──
  _ready() { return !!(this.ctx && this.ctx.state === 'running' && this.prefs.on && this.holder); }
  _musicOn() { return this._ready() && this.prefs.music.on && !this.hidden; }
  _usable(id) { return this.has(id) && !this.bad.has(this.man.music[id].file); }

  // What should be sounding, against what is
  sync() {
    if (this.due && !this.fanfare) this._winner();
    if (this.fanfare) { if (!this._musicOn()) this._endFanfare(); else { this._tick(); return; } }
    const sc = this._musicOn() && this.scene && this.scene.list.some(id => this._usable(id)) ? this.scene : null;
    if (!sc) { this.loading = null; this._leave(LEAVE_S); this._tick(); return; }
    if (!(this.track && this.track.key === sc.key)) {
      const left = this.places.get(sc.key);
      if (left && left.offset != null && this._usable(sc.list[left.n])) this._bring(left.n, left.offset, CROSSFADE_S);
      else this._bring(this._next(sc), 0, CROSSFADE_S);
    }
    this._tick();
  }
  // Where in the scene's list the next piece is: the one after the last played, missing ones passed over
  _next(sc) {
    const last = this.places.get(sc.key), from = last ? last.n : -1, len = sc.list.length;
    for (let k = 1; k <= len; k++) if (this._usable(sc.list[(from + k) % len])) return (from + k) % len;
    return -1;
  }
  // Fetch a piece and bring it in over the one playing, if it is still wanted by then
  async _bring(n, offset, fade) {
    const { key, list } = this.scene, id = list[n], tag = `${key}|${n}`;
    if (this.loading === tag) return;
    this.loading = tag;
    const buf = await this._buffer(this.man.music[id].file);
    if (this.loading !== tag) return;
    this.loading = null;
    if (!buf) { this.sync(); return; }                    // it cannot be played: the next one
    if (!this._musicOn() || !this.scene || this.scene.key !== key || this.fanfare) return;
    this._leave(fade);
    const tr = this.track = this._start(buf, id, Math.min(offset, buf.duration), offset || this.fading.length ? fade : .05);
    tr.key = key; tr.n = n;
    this.places.set(key, { n, offset: null });
    this._forget();
    this._tick();
  }
  _start(buf, id, offset, fade) {
    const c = this.ctx, t = c.currentTime, src = c.createBufferSource(), gain = c.createGain();
    src.buffer = buf; src.connect(gain); gain.connect(this.musicBus);
    const tr = { id, src, gain, at: t, offset, len: buf.duration, file: this.man.music[id].file, fade: { t, d: 0, from: 0, to: 0 } };
    this._fade(tr, 1, fade);
    src.onended = () => { try { gain.disconnect(); } catch (_) { /* gone */ } this.fading = this.fading.filter(x => x !== tr); if (this.track === tr) { this.track = null; this.sync(); } };
    src.start(t, offset);
    return tr;
  }
  // The level of a piece now (its fade is ours to compute: an AudioParam's value is not to be trusted midway)
  _level(tr) {
    const f = tr.fade, k = f.d ? Math.min(1, Math.max(0, (this.ctx.currentTime - f.t) / f.d)) : 1;
    return f.to > f.from ? f.from + (f.to - f.from) * Math.sin(k * Math.PI / 2) : f.to + (f.from - f.to) * Math.cos(k * Math.PI / 2);
  }
  // Equal power: of two pieces crossing, neither a hole nor a bump in the middle
  _fade(tr, to, d) {
    const t = this.ctx.currentTime, from = this._level(tr), g = tr.gain.gain, N = 12;
    tr.fade = { t, d, from, to };
    g.cancelScheduledValues(t); g.setValueAtTime(from, t);
    for (let k = 1; k <= N; k++) {
      const x = k / N;
      g.linearRampToValueAtTime(to > from ? from + (to - from) * Math.sin(x * Math.PI / 2) : to + (from - to) * Math.cos(x * Math.PI / 2), t + d * x);
    }
  }
  _leave(d) {
    const tr = this.track;
    // one already on its way out goes at once: never three pieces together
    if (tr) this.fading.forEach(x => { if (!x.cut) { x.cut = true; this._fade(x, 0, .25); x.src.stop(this.ctx.currentTime + .3); } });
    if (!tr) return;
    this.track = null;
    const at = tr.offset + this.ctx.currentTime - tr.at;
    this.places.set(tr.key, { n: tr.n, offset: tr.len - at > RESUME_S ? at : null });
    this._fade(tr, 0, d);
    tr.src.stop(this.ctx.currentTime + d + .05);
    this.fading.push(tr);
  }
  // While music plays: the next piece fetched in time, and brought in over the end of this one
  _tick() {
    if (this.timer) { this.env.clearTimeout(this.timer); this.timer = null; }
    const tr = this.track;
    if (!tr || this.fanfare || !this.scene || tr.key !== this.scene.key) return;
    const left = tr.len - tr.offset - (this.ctx.currentTime - tr.at);
    const n = left <= PREPARE_S ? this._next(this.scene) : -1;
    if (n >= 0) {
      if (left <= CROSSFADE_S) this._bring(n, 0, Math.max(.3, left));
      else this._buffer(this.man.music[this.scene.list[n]].file);
    }
    this.timer = this.env.setTimeout(() => { this.timer = null; this._tick(); }, TICK_MS);
  }

  // The winner's pieces: the music goes, each plays once and whole, and then the scene's music comes back.
  // names: () => their names in the manifest, asked for when they can sound (the list loaded, the page touched)
  playFanfare(names) { this.due = names; return this._winner(); }
  async _winner() {
    if (!this.due || !this.man || !this._musicOn() || this.fanfare) return false;
    const list = this.due().filter(id => this._usable(id));
    this.due = null;
    if (!list.length) return false;
    const f = this.fanfare = { id: list[0], track: null };
    this.loading = null; this._stopFx(); this._leave(LEAVE_S);
    return this._piece(f, list, LEAVE_S + .5);
  }
  async _piece(f, [id, ...rest], wait) {
    const file = this.man.music[id].file, buf = await this._buffer(file);
    if (this.fanfare !== f) return false;
    const on = () => (rest.length ? this._piece(f, rest, BREATH_S) : (this.fanfare = null, this.sync(), false));
    if (!this._musicOn()) { this._endFanfare(); this.sync(); return false; }
    if (!buf) return on();
    this.env.setTimeout(() => {
      if (this.fanfare !== f) return;
      f.id = id; f.track = this._start(buf, id, 0, .05);
      f.track.src.onended = () => { this.buffers.delete(file); if (this.fanfare === f) { f.track = null; on(); } };
    }, wait * 1000);
    return true;
  }
  // The reader has left that game
  dropFanfare() { this.due = null; if (this.fanfare) { this._endFanfare(); this.sync(); } }
  _endFanfare() {
    const f = this.fanfare; this.fanfare = null;
    if (f && f.track) { this._fade(f.track, 0, LEAVE_S); f.track.src.stop(this.ctx.currentTime + LEAVE_S + .05); }
  }

  // ── the effects ──
  // weight: which of two stays when only one can. Resolves when it is decided whether it sounds.
  async play(id, weight = 1) {
    const e = this.man && this.man.effects && this.man.effects[id];
    if (!e || !this._fxOn()) return false;
    const asked = this.ctx.currentTime, buf = await this._buffer(e.file);
    if (!buf || !this._fxOn() || this.ctx.currentTime - asked > FX_LATE_S) return false;
    if (!this.fx) { this._startFx(id, buf, weight); return true; }
    if (!this.fxNext || weight > this.fxNext.weight) this.fxNext = { id, buf, weight, asked };
    return this.fxNext.id === id;
  }
  _fxOn() { return this._ready() && this.prefs.effects.on && !this.fanfare; }
  _startFx(id, buf, weight) {
    const c = this.ctx, src = c.createBufferSource(), t = c.currentTime;
    src.buffer = buf; src.connect(this.fxBus); src.start(t);
    this.fx = { id, src, weight };
    this.duck.gain.cancelScheduledValues(t); this.duck.gain.setTargetAtTime(DUCK, t, DUCK_IN);
    this.fxTimer = this.env.setTimeout(() => {
      this.fx = null;
      const n = this.fxNext; this.fxNext = null;
      if (n && this._fxOn() && c.currentTime - n.asked <= FX_WAIT_S) this._startFx(n.id, n.buf, n.weight);
      else this._unduck();
    }, (buf.duration + FX_GAP_S) * 1000);
  }
  _unduck() { const g = this.duck.gain, t = this.ctx.currentTime; g.cancelScheduledValues(t); g.setTargetAtTime(1, t, DUCK_OUT); }
  _stopFx() {
    this.fxNext = null;
    if (!this.fx) return;
    try { this.fx.src.stop(this.ctx.currentTime + .05); } catch (_) { /* over */ }
    this.env.clearTimeout(this.fxTimer); this.fx = null; this._unduck();
  }
  // The effects a game may need, fetched before they are asked for
  prepare(ids) { if (this.ctx && this.prefs.on && this.prefs.effects.on) ids.forEach(id => { const e = (this.man && this.man.effects || {})[id]; if (e) this._buffer(e.file); }); }

  // ── the files ──
  _buffer(file) {
    if (this.bad.has(file)) return Promise.resolve(null);
    if (!this.buffers.has(file)) {
      this.buffers.set(file, this.env.fetchBytes(this.env.base + file).then(b => this.ctx.decodeAudioData(b))
        .catch(() => { this.bad.add(file); this.buffers.delete(file); return null; }));
    }
    return this.buffers.get(file);
  }
  // A decoded piece takes tens of MB: only the one playing is kept (and the effects, which are small)
  _forget() {
    const keep = new Set([this.track && this.track.file, ...Object.values((this.man && this.man.effects) || {}).map(e => e.file)]);
    for (const f of [...this.buffers.keys()]) if (!keep.has(f)) this.buffers.delete(f);
  }

  // ── the power and the levels ──
  _levels() {
    if (!this.ctx) return;
    const t = this.ctx.currentTime;
    this.musicBus.gain.setTargetAtTime(loud(this.prefs.music.volume), t, .05);
    this.fxBus.gain.setTargetAtTime(loud(this.prefs.effects.volume), t, .05);
  }
  // On: the context runs (a phone may have stopped it). Off: it rests, once the music has faded out
  _power() {
    const c = this.ctx;
    if (!c) return;
    if (this.prefs.on) {
      if (c.state !== 'running') Promise.resolve(c.resume()).then(() => this.sync(), () => { /* not yet: at the next click */ });
    } else this.env.setTimeout(() => { if (!this.prefs.on && c.state === 'running') Promise.resolve(c.suspend()).catch(() => { /* it stays silent */ }); }, (LEAVE_S + .3) * 1000);
  }

  // What is happening, for the tests and for looking into a report
  state() {
    return { context: this.ctx ? this.ctx.state : null, holder: this.holder, hidden: this.hidden, scene: this.scene && this.scene.key,
      music: this.track && this.track.id, leaving: this.fading.map(x => x.id), fanfare: this.fanfare && this.fanfare.id, effect: this.fx && this.fx.id };
  }
}
