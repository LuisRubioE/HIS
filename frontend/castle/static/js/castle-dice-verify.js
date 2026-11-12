// Checks the dice of a finished CASTLE game in the player's own browser,
// without trusting the server (docs/CASTLE_FASE0_DISENO.md, 4.3).
//
// The server's generator (backend/app/castle/rng.py) makes value n of a game
// as HMAC-SHA256(seed, "castle-rng/v1" | epoch | n). Once a game ends its seed
// is revealed; with it, this file makes every draw again from the position the
// server recorded and compares, and checks that the seed matches the seal
// (its SHA-256) published in the journal when the game started.
// Keep it in step with rng.py and verify_rng.py (tests/test_dice_verify_js.py).

const DOMAIN = new TextEncoder().encode('castle-rng/v1');
const TWO64 = 1n << 64n;

function hexToBytes(hex) {
  const out = new Uint8Array(hex.length / 2);
  for (let i = 0; i < out.length; i++) out[i] = parseInt(hex.substr(i * 2, 2), 16);
  return out;
}

async function sha256Hex(bytes) {
  const d = new Uint8Array(await crypto.subtle.digest('SHA-256', bytes));
  return Array.from(d, b => b.toString(16).padStart(2, '0')).join('');
}

export class GameRng {
  static async create(seedHex, epoch, counter) {
    const key = await crypto.subtle.importKey('raw', hexToBytes(seedHex),
      { name: 'HMAC', hash: 'SHA-256' }, false, ['sign']);
    return new GameRng(key, epoch, counter);
  }

  constructor(key, epoch, counter) {
    this.key = key;
    this.epoch = epoch;
    this.counter = BigInt(counter);
  }

  async next() {
    const msg = new Uint8Array(DOMAIN.length + 12);
    msg.set(DOMAIN);
    const view = new DataView(msg.buffer);
    view.setUint32(DOMAIN.length, this.epoch);              // big-endian, as in rng.py
    view.setBigUint64(DOMAIN.length + 4, this.counter);
    this.counter += 1n;
    const mac = new Uint8Array(await crypto.subtle.sign('HMAC', this.key, msg));
    return new DataView(mac.buffer).getBigUint64(0);
  }

  // Uniform integer in [0, n), rejecting values that would bias the modulo.
  async below(n) {
    const big = BigInt(n);
    const limit = TWO64 - (TWO64 % big);
    for (;;) {
      const x = await this.next();
      if (x < limit) return Number(x % big);
    }
  }
}

// Draw again what a command recorded: [why, kind, value] per draw.
export async function replayDraws(rng, draws) {
  const problems = [];
  for (const [why, kind, value] of draws || []) {
    let got = null;
    let m;
    if ((m = /^d(\d+)$/.exec(kind))) {
      got = 1 + await rng.below(Number(m[1]));
    } else if ((m = /^int\[(-?\d+),(-?\d+)\]$/.exec(kind))) {
      const a = Number(m[1]), b = Number(m[2]);
      got = a + await rng.below(b - a + 1);
    } else if ((m = /^choice\/(\d+)$/.exec(kind))) {
      got = await rng.below(Number(m[1]));
    } else if ((m = /^shuffle\/(\d+)$/.exec(kind))) {
      for (let i = Number(m[1]) - 1; i > 0; i--) await rng.below(i + 1);
    } else if ((m = /^sample\/(\d+)\/(\d+)$/.exec(kind))) {
      const k = Number(m[1]), n = Number(m[2]);
      for (let j = 0; j < k; j++) await rng.below(n - j);
    } else {
      problems.push(`'${why}': cannot check a draw of kind '${kind}'`);
      return problems;
    }
    if (value !== null && value !== undefined && got !== value) {
      problems.push(`'${why}': recorded ${value}, the seed gives ${got}`);
    }
  }
  return problems;
}

// The whole check, from GET /api/castle/games/{id}/dice-audit.
export async function verifyAudit(audit) {
  const problems = [];
  const epochs = new Map((audit.epochs || []).map(e => [e.epoch, e]));
  for (const e of epochs.values()) {
    if (e.revealed && await sha256Hex(hexToBytes(e.seed)) !== e.commitment) {
      problems.push(`series ${e.epoch}: the seed does not match the seal published at the start`);
    }
  }
  const lastTo = new Map();
  let draws = 0;
  for (const c of audit.commands || []) {
    const e = epochs.get(c.epoch);
    if (!e || !e.revealed) { problems.push(`action ${c.seq}: its seed has not been revealed`); continue; }
    if (lastTo.has(c.epoch) && c.from !== lastTo.get(c.epoch)) {
      problems.push(`action ${c.seq}: starts at ${c.from}, the previous one ended at ${lastTo.get(c.epoch)}`);
    }
    lastTo.set(c.epoch, c.to);
    const rng = await GameRng.create(e.seed, c.epoch, c.from);
    draws += (c.draws || []).length;
    for (const p of await replayDraws(rng, c.draws)) problems.push(`action ${c.seq} (${c.verb}): ${p}`);
    if (rng.counter !== BigInt(c.to)) {
      problems.push(`action ${c.seq} (${c.verb}): the draws end at ${rng.counter}, recorded ${c.to}`);
    }
  }
  for (const [ep, to] of lastTo) {
    const e = epochs.get(ep);
    if (e.counter !== null && e.counter !== undefined && e.counter !== to) {
      problems.push(`series ${ep}: the last roll ends at ${to}, the seed was used up to ${e.counter}`);
    }
  }
  return { commands: (audit.commands || []).length, draws, problems };
}
