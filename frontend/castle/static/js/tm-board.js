/* Tanto Monta board for CASTLE.
 *
 * The printed map already carries every space, line, port and name, so this
 * draws no geography: the board art is one picture, with invisible click
 * targets over its spaces, seas and boxes, and the game's own counter art
 * stacked on top. Pan and zoom are the PIP board's.
 *
 * window.TmBoard.render(container, def, opts) → { setMarkers, focus, place }
 *   opts.markers   the tm_markers list
 *   opts.onPlaceClick(placeId, clickEvent)
 */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const ART = '/castle/static/img/tm/';
  const IMG = '/castle/static/img/';
  let _cleanup = null;

  function svg(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  // A counter's art. Every file is also held by an Image() so redraws find it
  // in memory, and an image whose load fails (a redraw can cancel it half way,
  // and some browsers then keep showing it as broken) is asked for again.
  const _held = new Map();
  function art(attrs, parent) {
    if (!_held.has(attrs.href)) { const i = new Image(); i.src = attrs.href; _held.set(attrs.href, i); }
    const im = svg('image', attrs, parent);
    let tries = 0;
    // A phone on a slow or patchy connection can drop many image requests at
    // once; retry with a growing pause (about a minute in all), then leave the
    // image marked so retryBroken() can try again when its board is shown.
    im.addEventListener('error', () => {
      if (tries >= _RETRY_MS.length) { im.dataset.broken = '1'; return; }
      const wait = _RETRY_MS[tries++];
      setTimeout(() => im.setAttribute('href', `${attrs.href}${attrs.href.includes('?') ? '&' : '?'}r=${tries}`), wait);
    });
    im.addEventListener('load', () => { delete im.dataset.broken; });
    return im;
  }
  const _RETRY_MS = [500, 1500, 4000, 10000, 20000, 30000];
  // Reload every image under `root` that gave up (see art()).
  function retryBroken(root) {
    (root || document).querySelectorAll('image[data-broken]').forEach(im => {
      delete im.dataset.broken;
      const h = (im.getAttribute('href') || '').replace(/[?&]r=\d+$/, '');
      im.setAttribute('href', `${h}${h.includes('?') ? '&' : '?'}r=${Date.now() % 100000}`);
    });
  }

  // Everything a counter can stand on, with the point its stack grows from.
  function places(def) {
    const out = {};
    def.spaces.forEach(s => {
      out[s.id] = s.box
        ? { id: s.id, name: s.name, x: (s.box[0] + s.box[2]) / 2, y: s.box[3] - 70, r: 70, kind: 'space' }
        : { id: s.id, name: s.name, x: s.x, y: s.y, r: s.r, kind: 'space' };
    });
    def.seas.forEach(z => { if (z.label) out[z.id] = { id: z.id, name: z.name, x: z.label[0], y: z.label[1] - 90, r: 60, kind: 'sea' }; });
    def.boxes.forEach(b => { out[b.id] = { id: b.id, name: b.name, x: b.x, y: b.y, r: 50, kind: 'box', w: b.w, h: b.h }; });
    (def.settlements || []).forEach(t => { out[t.id] = { id: t.id, name: t.name, x: t.x, y: t.y, r: t.r, kind: 'settlement' }; });
    return out;
  }

  // How one marker looks: its art file and drawn size (board units).
  function artOf(def, m) {
    if (m.img) return { src: IMG + m.img, w: m.w || 76, h: m.h || 76 };   // a picture named by the marker (a resource face)
    if (m.kind === 'unit') {
      const c = def.catalog[m.ctype]; if (!c) return null;
      const f = c.faces.find(f => (m.face ? f.face === m.face : f.v === m.v)) || c.faces.find(f => f.v === m.v) || c.faces[0];
      return { src: ART + f.img, w: c.unit === 'ns' ? 132 : 84, h: c.unit === 'ns' ? 66 : 84 };
    }
    if (m.kind === 'leader') {
      const l = def.leaders.find(l => l.id === m.id); if (!l) return null;
      return { src: ART + l.img, w: 88, h: 80 };
    }
    if (m.kind === 'nao') {
      const n = def.naos.find(n => n.id === m.id); if (!n) return null;
      return { src: ART + (m.damaged ? n.img_d : n.img), w: 84, h: 84 };
    }
    if (m.kind === 'control') {
      const set = def.control[m.power] || {};
      const f = (m.special && set[m.shape + '_special']) || set[m.shape] || set.square || set.hex;
      return f ? { src: ART + f, w: 92, h: m.shape === 'hex' ? 104 : 92 } : null;
    }
    if (m.kind === 'status') {
      const f = def.markers[m.type];
      return f ? { src: ART + f, w: 76, h: 76 } : null;
    }
    if (m.kind === 'mesta') return { src: ART + def.markers.mesta, w: 76, h: 76 };
    if (m.kind === 'piece') {
      const pc = (def.pieces || {})[m.type]; if (!pc) return null;
      return { src: ART + (m.face === 'back' && pc.back ? pc.back : pc.img), w: 76, h: 76 };
    }
    return null;
  }

  // A card laid over a printed one (a new ruler on a Power Board, a new Pope on the
  // map) while there is no picture of it: parchment, an optional portrait (a counter
  // of the same person) and lines of text. r: the printed card's rectangle.
  // m.lines: [{ t, s (size, a share of the width), b (bold), i (italic) }]
  function drawCard(def, parent, r, m) {
    const g = svg('g', { class: 'tm-card-over' }, parent);
    if (m.card) {                      // the card itself (img/tm-cards), over the printed one
      art({ href: IMG + 'tm-cards/' + m.card + '.webp', x: r.x, y: r.y, width: r.w, height: r.h, preserveAspectRatio: 'xMidYMid meet' }, g);
      if (m.title) svg('title', {}, g).textContent = m.title;
      return g;
    }
    svg('rect', { x: r.x, y: r.y, width: r.w, height: r.h, rx: r.w * 0.03, fill: '#f4ecd8', stroke: '#5b4a2e', 'stroke-width': Math.max(2, r.w / 110) }, g);
    svg('rect', { x: r.x + r.w * 0.035, y: r.y + r.w * 0.035, width: r.w * 0.93, height: r.h - r.w * 0.07, rx: r.w * 0.02, fill: 'none', stroke: '#8a744c', 'stroke-width': Math.max(1, r.w / 260) }, g);
    let y = r.y + r.h * 0.07;
    const a = m.portrait ? artOf(def, m.portrait) : null;
    if (a) {
      const side = Math.min(r.w * 0.5, r.h * 0.36);
      art({ href: a.src, x: r.x + (r.w - side) / 2, y, width: side, height: side }, g);
      y += side + r.w * 0.1;
    } else if (m.glyph) {
      const fs = r.w * 0.26;
      svg('text', { x: r.x + r.w / 2, y: y + fs * 0.9, 'text-anchor': 'middle', 'font-size': fs, fill: '#8b1a1a' }, g).textContent = m.glyph;
      y += fs * 1.25;
    }
    (m.lines || []).forEach(l => {
      const fs = r.w * (l.s || 0.065), per = Math.max(8, Math.floor(r.w * 0.86 / (fs * 0.5)));
      const words = String(l.t).split(/\s+/), rows = [];
      words.forEach(w => { const last = rows[rows.length - 1]; if (last && (last + ' ' + w).length <= per) rows[rows.length - 1] = last + ' ' + w; else rows.push(w); });
      rows.forEach(t => {
        y += fs * 1.15;
        svg('text', { x: r.x + r.w / 2, y, 'text-anchor': 'middle', 'font-size': fs, 'font-family': 'Georgia, serif', fill: '#2a1f12',
          'font-weight': l.b ? 'bold' : 'normal', 'font-style': l.i ? 'italic' : 'normal' }, g).textContent = t;
      });
      y += fs * (l.gap || 0.35);
    });
    if (m.title) svg('title', {}, g).textContent = m.title;
    return g;
  }

  // Draw order inside a stack: control under everything, then units by owner,
  // leaders on top; ships fan from the other side.
  const ORDER = { control: 0, status: 1, mesta: 1, unit: 2, nao: 3, leader: 4 };

  function render(container, def, opts = {}) {
    if (_cleanup) { _cleanup(); _cleanup = null; }
    container.innerHTML = '';
    container.style.position = 'relative';
    const vb = def.viewBox;
    const [vx, vy, vw, vh] = vb.split(/\s+/).map(Number);
    container.style.setProperty('--map-ratio', String(vw / vh));   // the frame keeps the map's proportions (castle.css)
    container.closest('.tm-shell-grid')?.style.setProperty('--map-ratio', String(vw / vh));
    const root = svg('svg', { class: 'pip-board-svg tm-board-svg', viewBox: vb, preserveAspectRatio: 'xMidYMid meet',
      width: '100%', style: 'display:block;background:#d9c9a3;cursor:grab' }, container);
    const P = places(def);

    const small = (container.clientWidth || 0) * (window.devicePixelRatio || 1) < 1800;
    const map = svg('image', { href: IMG + (small ? def.image.small : def.image.full), x: vx, y: vy, width: vw, height: vh,
      preserveAspectRatio: 'none', 'pointer-events': 'none' }, root);

    let down = null, moved = false;
    root.addEventListener('mousedown', e => { down = [e.clientX, e.clientY]; moved = false; });
    root.addEventListener('mousemove', e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) moved = true; });
    const click = (id, ev) => { if (!moved && opts.onPlaceClick) opts.onPlaceClick(id, ev); };   // ev: where the click was (the radial menu)

    // the page's own card on a place under the pointer (opts.onHover), in place of the browser's one-line title
    const own = opts.onHover && typeof matchMedia === 'function' && matchMedia('(hover: hover)').matches;
    const name = (el, t) => { if (own) el.setAttribute('aria-label', t); else svg('title', {}, el).textContent = t; };
    if (own) {
      let at = null;
      root.addEventListener('mousemove', e => {
        const id = down ? null : e.target.closest?.('[data-place]')?.dataset.place || null;
        if (id !== at || id) { at = id; opts.onHover(id, e); }
      });
      root.addEventListener('mouseleave', () => { at = null; down = null; opts.onHover(null); });
      root.addEventListener('mouseup', () => { down = null; });
    }
    // click targets: seas under spaces, boxes, spaces on top
    const hits = svg('g', { class: 'tm-hits' }, root);
    def.seas.forEach(z => z.polygons.forEach(poly => {
      const p = svg('polygon', { points: poly.map(q => q.join(',')).join(' '), class: 'tm-hit tm-hit-sea' }, hits);
      p.dataset.place = z.id;
      name(p, z.name);
      p.addEventListener('click', (ev) => click(z.id, ev));
    }));
    def.boxes.forEach(b => {
      if (b.kind === 'turn') return;          // the Turn marker's places: drawn from the game, nothing to click
      const r = svg('rect', { x: b.x - b.w / 2, y: b.y - b.h / 2, width: b.w, height: b.h, rx: 8, class: 'tm-hit tm-hit-box' }, hits);
      r.dataset.place = b.id;
      r.dataset.place = b.id;
      name(r, b.name);
      r.addEventListener('click', (ev) => click(b.id, ev));
    });
    (def.settlements || []).forEach(st => {
      const c = svg('circle', { cx: st.x, cy: st.y, r: st.r + 6, class: 'tm-hit tm-hit-space' }, hits);
      c.dataset.place = st.id;
      name(c, `${st.name} (settlement, Ocean Zone ${st.ocean})`);
      c.addEventListener('click', (ev) => click(st.id, ev));
    });
    def.spaces.forEach(s => {
      const t = s.box
        ? svg('rect', { x: s.box[0], y: s.box[1], width: s.box[2] - s.box[0], height: s.box[3] - s.box[1], rx: 12, class: 'tm-hit tm-hit-space' }, hits)
        : svg('circle', { cx: s.x, cy: s.y, r: s.r + 6, class: 'tm-hit tm-hit-space' }, hits);
      t.dataset.place = s.id;
      name(t, s.name);
      t.addEventListener('click', (ev) => click(s.id, ev));
    });

    const layer = svg('g', { class: 'tm-markers' }, root);
    const sel = svg('g', { class: 'tm-selection', 'pointer-events': 'none' }, root);

    function drawMarkers(list) {
      layer.innerHTML = '';
      const by = {};
      (list || []).forEach(m => { if (m.kind === 'card' && m.rect) drawCard(def, layer, m.rect, m); });
      (list || []).forEach(m => { if (m.kind !== 'card' && P[m.space]) (by[m.space] = by[m.space] || []).push(m); });
      Object.entries(by).forEach(([pid, ms]) => {
        const p = P[pid];
        const isShip = m => m.kind === 'nao' || (m.kind === 'unit' && def.catalog[m.ctype]?.unit === 'ns');
        const sorted = ms.slice().sort((a, b) => (ORDER[a.kind] - ORDER[b.kind])
          || String(a.ctype || a.id || '').localeCompare(String(b.ctype || b.id || '')) || (b.v || 0) - (a.v || 0));
        const flat = sorted.filter(m => m.kind === 'control' || m.kind === 'status' || m.kind === 'mesta');
        const land = sorted.filter(m => !flat.includes(m) && !isShip(m));
        const ships = sorted.filter(isShip);
        const g = svg('g', { class: 'tm-stack', 'data-place': pid }, layer);
        g.addEventListener('click', (ev) => click(pid, ev));
        // control and status markers sit on the space, side by side
        flat.forEach((m, i) => {
          const a = artOf(def, m); if (!a) return;
          const x = p.x - a.w / 2 + (i - (flat.length - 1) / 2) * 40, y = p.y - a.h / 2;
          art({ href: a.src, x, y, width: a.w, height: a.h, class: 'tm-ctr' }, g);
        });
        // land units fan up and to the right from the space's corner
        const bx = p.kind === 'space' ? p.x + p.r * 0.35 : p.x, by0 = p.kind === 'space' ? p.y - p.r * 0.55 : p.y;
        const step = land.length > 8 ? 9 : 13;
        land.forEach((m, i) => {
          const a = artOf(def, m); if (!a) return;
          art({ href: a.src, x: bx + i * step - a.w / 2, y: by0 - i * step - a.h / 2, width: a.w, height: a.h, class: 'tm-ctr', 'data-u': m.kind === 'unit' || m.kind === 'leader' ? 1 : null }, g);
        });
        // ships fan down and to the left
        ships.forEach((m, i) => {
          const a = artOf(def, m); if (!a) return;
          const sx = p.kind === 'space' ? p.x - p.r * 0.9 : p.x - 40, sy = p.kind === 'space' ? p.y + p.r * 0.6 : p.y + 70;
          art({ href: a.src, x: sx - i * 12 - a.w / 2, y: sy + i * 10 - a.h / 2, width: a.w, height: a.h, class: 'tm-ctr', 'data-u': 1 }, g);
          // 9.2: a squadron on loan keeps its counter and carries the receiver's small Loaned marker
          const loan = m.lent_to && (def.pieces || {})['loan_' + m.lent_to];
          if (loan) art({ href: ART + loan.img, x: sx - i * 12 - 22, y: sy + i * 10 - a.h / 2 - 24, width: 44, height: 44, class: 'tm-ctr tm-loan', 'data-u': 1 }, g);
        });
        plates(g, p, land, ships);
        const n = land.length + ships.length;
        name(g, `${p.name}: ${n} counter${n === 1 ? '' : 's'}`);
      });
    }
    // From afar a counter is 14 pixels wide and its number cannot be read: one plate per power
    // says instead how many units it has there, a star for its leaders, an anchor for its ships
    // (25 Dec 2026, after the Twilight Struggle page: a map that reads at a glance).
    function plates(g, p, land, ships) {
      const by = {};
      const of = (pw) => (by[pw] = by[pw] || { pw, n: 0, l: 0, s: 0 });
      land.forEach(m => {
        if (m.kind === 'unit') of(def.catalog[m.ctype]?.power).n += Number(m.v) || 1;
        else if (m.kind === 'leader') of(def.leaders.find(l => l.id === m.id)?.power).l++;
      });
      ships.forEach(m => { of(m.kind === 'nao' ? def.naos.find(n => n.id === m.id)?.power : def.catalog[m.ctype]?.power).s++; });
      const all = Object.values(by).filter(x => x.n || x.l || x.s).sort((a, b) => b.n - a.n);
      if (!all.length) return;
      const x0 = p.kind === 'space' ? p.x + p.r * 0.35 : p.x, y0 = p.kind === 'space' ? p.y - p.r * 0.45 : p.y;
      const wrap = svg('g', { class: 'tm-plates', style: `transform:translate(${x0}px,${y0}px) scale(var(--tm-k,6))` }, g);
      let y = -8;
      all.slice(0, 3).forEach(x => {
        const col = (def.powers[x.pw] || {}).color || '#8a857a';
        const lum = [1, 3, 5].map(i => parseInt(col.slice(i, i + 2), 16)).reduce((a, v, i) => a + v * [0.299, 0.587, 0.114][i], 0);
        const ink = lum > 140 ? '#1c140b' : '#fff';
        const b = svg('g', {}, wrap), rect = svg('rect', { x: 0, y: 0, height: 16, rx: 4, fill: col, class: 'tm-plate' }, b);
        let cx = 4;
        const txt = (t, w) => { svg('text', { x: cx, y: 12.2, class: 'tm-plate-t', fill: ink }, b).textContent = t; cx += w; };
        if (x.n) txt(String(x.n), String(x.n).length * 7);
        if (x.l) txt('★', 10);
        if (x.s) {                     // a sail over its hull
          if (x.n || x.l) cx += 3;
          svg('path', { d: `M${cx + 5} 2.5v7h-4.5zM${cx + 6.2} 4v5.5h3.6zM${cx} 10.6h10.5l-1.8 3h-6.9z`, fill: ink }, b);
          cx += 11.5;
          if (x.s > 1) txt(String(x.s), 7);
        }
        const w = cx + 4;
        rect.setAttribute('width', w); b.setAttribute('transform', `translate(${-w / 2},${y})`);
        y += 17;
      });
    }
    drawMarkers(opts.markers || []);
    let _wpx = 0, _plain = false;
    try { _plain = localStorage.getItem('castle.tm.counters') === '1'; } catch (_) { /* private mode */ }
    function rescale() {
      _wpx = _wpx || root.getBoundingClientRect().width;
      const w = Number((root.getAttribute('viewBox') || '').split(/\s+/)[2]);
      if (!_wpx || !w) return;
      const k = Math.max(w / _wpx, 1);
      root.style.setProperty('--tm-k', (k * (_wpx < 560 ? 0.72 : 1)).toFixed(3));
      root.classList.toggle('is-far', !_plain && k > 2.6);      // a counter under 32 pixels
    }

    // a veil over the map with a hole at each place that may be chosen
    let _dimN = 0;
    function dim(ids) {
      sel.querySelectorAll('.tm-dim, mask').forEach(e => e.remove());
      const ps = (ids || []).map(id => P[id]).filter(Boolean);
      if (!ps.length) return;
      const id = `tm-dim-${++_dimN}`, [x, y, w, h] = vb.split(/\s+/).map(Number);
      const m = svg('mask', { id, maskUnits: 'userSpaceOnUse', x, y, width: w, height: h }, sel);
      svg('rect', { x, y, width: w, height: h, fill: '#fff' }, m);
      ps.forEach(p => p.kind === 'box' ? svg('rect', { x: p.x - p.w / 2 - 8, y: p.y - p.h / 2 - 8, width: p.w + 16, height: p.h + 16, rx: 12, fill: '#000' }, m)
        : svg('circle', { cx: p.x, cy: p.kind === 'sea' ? p.y + 90 : p.y, r: (p.r || 60) + 40, fill: '#000' }, m));
      const r = svg('rect', { x, y, width: w, height: h, class: 'tm-dim', mask: `url(#${id})` }, sel);
      sel.prepend(m, r);
    }
    function highlight(ids, cls) {
      sel.querySelectorAll('.' + cls).forEach(e => e.remove());
      (ids || []).forEach(id => {
        const p = P[id]; if (!p) return;
        if (p.kind === 'box') svg('rect', { x: p.x - p.w / 2 - 8, y: p.y - p.h / 2 - 8, width: p.w + 16, height: p.h + 16, rx: 12, class: cls }, sel);
        else svg('circle', { cx: p.x, cy: p.kind === 'sea' ? p.y + 90 : p.y, r: (p.r || 60) + 18, class: cls }, sel);
      });
    }

    const ctrl = window.PipBoard.enablePanZoom(root, vb);
    _cleanup = ctrl.cleanup;
    if (small && typeof MutationObserver === 'function') {
      const mo = new MutationObserver(() => {
        const w = Number((root.getAttribute('viewBox') || '').split(/\s+/)[2]);
        if (w && w < vw / 1.5) { map.setAttribute('href', IMG + def.image.full); mo.disconnect(); }
      });
      mo.observe(root, { attributes: true, attributeFilter: ['viewBox'] });
      const prev = _cleanup; _cleanup = () => { mo.disconnect(); prev && prev(); };
    }
    if (typeof MutationObserver === 'function') {
      const mo = new MutationObserver(rescale); mo.observe(root, { attributes: true, attributeFilter: ['viewBox'] });
      const ro = typeof ResizeObserver === 'function' ? new ResizeObserver(() => { _wpx = 0; rescale(); }) : null; ro?.observe(root);
      const prev = _cleanup; _cleanup = () => { mo.disconnect(); ro?.disconnect(); prev && prev(); };
    }
    rescale();
    const zc = window.PipBoard.addZoomControls(container, root, ctrl);
    const cb = document.createElement('button');
    const cbPaint = () => { cb.textContent = _plain ? '⑤' : '♟'; cb.title = _plain ? 'From afar: the number of units instead of the counters' : 'From afar: the counters instead of the number of units'; };
    cb.type = 'button'; cb.className = 'tm-counters-btn'; cbPaint();
    cb.addEventListener('click', () => { _plain = !_plain; try { localStorage.setItem('castle.tm.counters', _plain ? '1' : '0'); } catch (_) { /* private mode */ } cbPaint(); rescale(); });
    zc?.appendChild(cb);
    return {
      root,
      setMarkers: drawMarkers,
      select: (id) => highlight(id ? [id] : [], 'tm-sel'),
      // fight: the lit places where the move starts a battle, a siege or a naval combat (a second ring)
      // the rest of the map dims while there is a place to choose (not when only peeking at them)
      targets: (ids, fight, o) => { dim((o && o.peek) ? [] : ids); highlight(ids, 'tm-target'); highlight(fight || [], 'tm-target-fight'); },
      focus: (id) => { const p = P[id]; if (p) ctrl.centerOn(p.x, p.y); },
      place: (id) => P[id],
      artOf: (m) => artOf(def, m),
    };
  }

  // ── the other boards: a picture, its boxes, and the pieces in them ───────
  // renderPanel(container, panel, def, opts) → { setMarkers, select, root }
  //   opts.onSlotClick(slotId), opts.onPieceClick(marker)
  function renderPanel(container, panel, def, opts = {}) {
    if (container._tmCleanup) { container._tmCleanup(); container._tmCleanup = null; }
    container.innerHTML = '';
    container.style.position = 'relative';
    const vb = panel.viewBox, [vx, vy, vw, vh] = vb.split(/\s+/).map(Number);
    const root = svg('svg', { class: 'pip-board-svg tm-board-svg tm-panel-svg', viewBox: vb, preserveAspectRatio: 'xMidYMid meet',
      width: '100%', style: 'display:block;background:#efe4c8;cursor:grab' }, container);
    svg('image', { href: IMG + panel.image.file, x: vx, y: vy, width: vw, height: vh, preserveAspectRatio: 'none', 'pointer-events': 'none' }, root);
    let down = null, moved = false;
    root.addEventListener('mousedown', e => { down = [e.clientX, e.clientY]; moved = false; });
    root.addEventListener('mousemove', e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) moved = true; });
    const slots = {};
    const hits = svg('g', { class: 'tm-hits' }, root);
    panel.slots.forEach(b => {
      slots[b.id] = b;
      const r = svg('rect', { x: b.x - b.w / 2, y: b.y - b.h / 2, width: b.w, height: b.h, rx: 8, class: 'tm-hit tm-hit-box' }, hits);
      r.dataset.slot = b.id;
      svg('title', {}, r).textContent = b.name;
      r.addEventListener('click', () => { if (!moved && opts.onSlotClick) opts.onSlotClick(b.id); });
    });
    const layer = svg('g', { class: 'tm-markers' }, root);
    const sel = svg('g', { class: 'tm-selection', 'pointer-events': 'none' }, root);
    let picked = null;
    function draw(list) {
      layer.innerHTML = ''; sel.innerHTML = '';
      const by = {};
      (list || []).forEach(m => { if (slots[m.space] && m.kind !== 'label' && m.kind !== 'card') (by[m.space] = by[m.space] || []).push(m); });
      (list || []).forEach(m => {         // a new ruler over the printed one
        const b = slots[m.space]; if (!b || m.kind !== 'card') return;
        drawCard(def, layer, { x: b.x - b.w / 2, y: b.y - b.h / 2, w: b.w, h: b.h }, m);
      });
      // a word on a box (the Power Boards: a Home Card in hand or played)
      (list || []).forEach(m => {
        const b = slots[m.space]; if (!b || m.kind !== 'label') return;
        const fs = m.size || 24, tw = Math.min(b.w - 6, String(m.text).length * fs * 0.58 + fs), y = b.y + (m.dy || 0);
        const g = svg('g', { class: 'tm-label ' + (m.cls || '') }, layer);
        svg('rect', { x: b.x - tw / 2, y: y - fs * 0.85, width: tw, height: fs * 1.7, rx: 6 }, g);
        svg('text', { x: b.x, y: y + fs * 0.35, 'text-anchor': 'middle', 'font-size': fs }, g).textContent = m.text;
        if (m.title) svg('title', {}, g).textContent = m.title;
      });
      Object.entries(by).forEach(([sid, ms]) => {
        const b = slots[sid];
        const size = b.piece || Math.max(54, Math.min(108, Math.min(b.w, b.h) * 0.84));   // b.piece: a fixed counter size (Power Boards)
        const n = ms.length;
        if (b.piece) {             // a box that holds counters side by side, in rows (the Power Boards)
          const gap = size * 1.08, cols = Math.max(1, Math.floor((b.w - 8) / gap)), rws = Math.ceil(n / cols);
          const rstep = rws > 1 ? Math.min(gap, (b.h - size) / (rws - 1)) : 0;
          ms.forEach((m, i) => {
            const a = artOf(def, m); if (!a) return;
            const r = Math.floor(i / cols), c = i % cols, inRow = Math.min(cols, n - r * cols);
            const w = a.w / Math.max(a.w, a.h) * size, h = a.h / Math.max(a.w, a.h) * size;
            const x = b.x - (inRow - 1) * gap / 2 + c * gap - w / 2, y = b.y - (rws - 1) * rstep / 2 + r * rstep - h / 2;
            const im = art({ href: a.src, x, y, width: w, height: h, class: 'tm-ctr' + (m.derived && !m.solid ? ' tm-derived' : '') }, layer);
            if (m.title) svg('title', {}, im).textContent = m.title;
          });
          return;
        }
        const step = n > 1 ? Math.min(size * 1.04, (b.w - size) / (n - 1)) : 0;
        const rows = step < size * 0.34 && n > 2 ? 2 : 1;          // crowded: two rows
        const perRow = Math.ceil(n / rows);
        const st = perRow > 1 ? Math.min(size * 1.04, (b.w - size) / (perRow - 1)) : 0;
        ms.forEach((m, i) => {
          const a = artOf(def, m); if (!a) return;
          const r = Math.floor(i / perRow), c = i % perRow;
          const w = a.w / Math.max(a.w, a.h) * size, h = a.h / Math.max(a.w, a.h) * size;
          const x = b.x - (perRow - 1) * st / 2 + c * st - w / 2;
          const y = b.y - (rows - 1) * size * 0.32 + r * size * 0.64 - h / 2;
          const im = art({ href: a.src, x, y, width: w, height: h, class: 'tm-ctr' + (m.derived && !m.solid ? ' tm-derived' : '') }, layer);
          if (m.title) svg('title', {}, im).textContent = m.title;
          if (!m.derived) im.addEventListener('click', (ev) => { ev.stopPropagation(); if (!moved && opts.onPieceClick) opts.onPieceClick(m); });
          if (picked && m === picked) svg('rect', { x: x - 5, y: y - 5, width: w + 10, height: h + 10, rx: 8, class: 'tm-sel', fill: 'none' }, sel);
        });
      });
    }
    let last = opts.markers || [], lastKey = null;
    const keyOf = (list) => JSON.stringify((list || []).map(m => [m.kind, m.type, m.id, m.space, m.face, m.power, m.shape, m.title, m.text, m.cls, m.lines]));
    draw(last);
    const ctrl = window.PipBoard.enablePanZoom(root, vb);
    container._tmCleanup = ctrl.cleanup;
    window.PipBoard.addZoomControls(container, root, ctrl);
    return {
      root,
      setMarkers: (list) => {   // the same pieces again: leave the drawing as it is
        const k = keyOf(list);
        // (read-only boards only: clickable pieces must carry the current objects)
        if (!opts.onPieceClick && k === lastKey && list.length === last.length) { last = list; return; }
        lastKey = k; last = list; draw(list);
      },
      select: (m) => { picked = m || null; draw(last); },
      highlight: (ids) => {
        sel.querySelectorAll('.tm-target').forEach(e => e.remove());
        (ids || []).forEach(id => { const b = slots[id]; if (b) svg('rect', { x: b.x - b.w / 2, y: b.y - b.h / 2, width: b.w, height: b.h, rx: 10, class: 'tm-target' }, sel); });
      },
    };
  }

  window.TmBoard = { render, renderPanel, places, artOf, retryBroken };
})();
