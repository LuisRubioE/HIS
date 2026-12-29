/* Imperial Elegy board for CASTLE.
 *
 * Like the TM board: the printed map is one picture with invisible click
 * targets over its spaces, naval boxes and tracks, and the module's counter
 * art stacked on top. Pan and zoom are the PIP board's.
 *
 * window.IeBoard.render(container, def, opts) → { setMarkers, select, targets, focus, place, artOf }
 *   opts.markers        the ie_markers list
 *   opts.onPlaceClick(placeId)
 * window.IeBoard.renderPanel(container, panel, def, opts) → { setMarkers, select, highlight }
 *   opts.onSlotClick(slotId), opts.onPieceClick(marker)
 */
(function () {
  'use strict';
  const NS = 'http://www.w3.org/2000/svg';
  const ART = '/castle/static/img/ie/';
  const IMG = '/castle/static/img/';
  let _cleanup = null;

  function svg(tag, attrs, parent) {
    const e = document.createElementNS(NS, tag);
    for (const k in attrs) if (attrs[k] != null) e.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(e);
    return e;
  }
  // Counter art, held in memory and asked for again if a load fails (see tm-board.js).
  const _held = new Map();
  const _RETRY_MS = [500, 1500, 4000, 10000, 20000, 30000];
  function art(attrs, parent) {
    if (!_held.has(attrs.href)) { const i = new Image(); i.src = attrs.href; _held.set(attrs.href, i); }
    const im = svg('image', attrs, parent);
    let tries = 0;
    im.addEventListener('error', () => {
      if (tries >= _RETRY_MS.length) { im.dataset.broken = '1'; return; }
      const wait = _RETRY_MS[tries++];
      setTimeout(() => im.setAttribute('href', `${attrs.href}${attrs.href.includes('?') ? '&' : '?'}r=${tries}`), wait);
    });
    im.addEventListener('load', () => { delete im.dataset.broken; });
    return im;
  }
  function retryBroken(root) {
    (root || document).querySelectorAll('image[data-broken]').forEach(im => {
      delete im.dataset.broken;
      const h = (im.getAttribute('href') || '').replace(/[?&]r=\d+$/, '');
      im.setAttribute('href', `${h}${h.includes('?') ? '&' : '?'}r=${Date.now() % 100000}`);
    });
  }

  // Everything a counter can stand on on the main map.
  function places(def) {
    const out = {};
    def.spaces.forEach(s => { out[s.id] = { id: s.id, name: s.name, x: s.x, y: s.y, w: s.w, h: s.h, kind: 'space' }; });
    def.seas.forEach(z => { out[z.id] = { id: z.id, name: z.name, x: z.x, y: z.y, w: z.w, h: z.h, kind: 'sea' }; });
    def.boxes.forEach(b => { out[b.id] = { id: b.id, name: b.name, x: b.x, y: b.y, w: b.w, h: b.h, kind: b.kind === 'track' || b.kind === 'alliance' ? 'track' : 'box' }; });
    return out;
  }

  // Drawn size of a counter (board units), by what it is.
  const SIZE = { army: [104, 104], ec: [96, 96], naval: [122, 73], ef: [84, 84], influence: [86, 86], diplomacy: [86, 86],
    minor_control: [86, 86], occupied: [86, 86], fort: [92, 83], flashpoint: [92, 92], track: [92, 92], mpit: [92, 92] };
  function artOf(def, m) {
    const pc = (def.pieces || {})[m.type]; if (!pc) return null;
    const f = pc.faces[Math.min(m.face || 0, pc.faces.length - 1)];
    const [w, h] = SIZE[pc.group] || [84, 84];
    return { src: ART + f, w, h, group: pc.group };
  }
  // Under the units: who holds the space and what is going on there.
  const FLAT = new Set(['influence', 'diplomacy', 'minor_control', 'occupied', 'imp', 'pacification', 'woi', 'fort']);

  function render(container, def, opts = {}) {
    if (_cleanup) { _cleanup(); _cleanup = null; }
    container.innerHTML = '';
    container.style.position = 'relative';
    const vb = def.viewBox;
    const [vx, vy, vw, vh] = vb.split(/\s+/).map(Number);
    container.style.setProperty('--map-ratio', String(vw / vh));   // the frame keeps the map's proportions (castle.css)
    container.closest('.tm-shell-grid')?.style.setProperty('--map-ratio', String(vw / vh));
    const root = svg('svg', { class: 'pip-board-svg tm-board-svg', viewBox: vb, preserveAspectRatio: 'xMidYMid meet',
      width: '100%', style: 'display:block;background:#d8c7a6;cursor:grab' }, container);
    const P = places(def);
    const small = (container.clientWidth || 0) * (window.devicePixelRatio || 1) < 1800;
    const map = svg('image', { href: IMG + (small ? def.image.small : def.image.full), x: vx, y: vy, width: vw, height: vh,
      preserveAspectRatio: 'none', 'pointer-events': 'none' }, root);

    let down = null, moved = false;
    root.addEventListener('mousedown', e => { down = [e.clientX, e.clientY]; moved = false; });
    root.addEventListener('mousemove', e => { if (down && Math.hypot(e.clientX - down[0], e.clientY - down[1]) > 6) moved = true; });
    const click = (id) => { if (!moved && opts.onPlaceClick) opts.onPlaceClick(id); };

    const hits = svg('g', { class: 'tm-hits' }, root);
    const hit = (p, cls) => {
      const r = svg('rect', { x: p.x - p.w / 2, y: p.y - p.h / 2, width: p.w, height: p.h, rx: 12, class: 'tm-hit ' + cls }, hits);
      r.dataset.place = p.id;
      svg('title', {}, r).textContent = p.name;
      r.addEventListener('click', () => click(p.id));
    };
    def.seas.forEach(z => hit(P[z.id], 'tm-hit-sea'));
    def.boxes.forEach(b => hit(P[b.id], 'tm-hit-box'));
    def.spaces.forEach(s => hit(P[s.id], 'tm-hit-space'));

    const layer = svg('g', { class: 'tm-markers' }, root);
    const sel = svg('g', { class: 'tm-selection', 'pointer-events': 'none' }, root);

    function drawMarkers(list) {
      layer.innerHTML = '';
      const by = {};
      (list || []).forEach(m => { if (P[m.space]) (by[m.space] = by[m.space] || []).push(m); });
      Object.entries(by).forEach(([pid, ms]) => {
        const p = P[pid];
        const g = svg('g', { class: 'tm-stack', 'data-place': pid }, layer);
        g.addEventListener('click', () => click(pid));
        const sorted = ms.slice().sort((a, b) => String(a.type).localeCompare(String(b.type)));
        if (p.kind !== 'space') {
          // boxes and tracks: counters side by side, in rows if they do not fit
          const items = sorted.map(m => artOf(def, m)).filter(Boolean);
          const n = items.length;
          const sz = p.kind === 'track' ? Math.min(92, p.w * 0.8, p.h * 0.8) : 92;
          const perRow = Math.max(1, Math.floor((p.w - 10) / (sz * 0.55)));
          const step = n > 1 ? Math.min(sz * 1.05, (p.w - sz) / Math.max(1, Math.min(n, perRow) - 1)) : 0;
          items.forEach((a, i) => {
            const r = Math.floor(i / perRow), c = i % perRow, k = Math.min(n, perRow);
            const s = sz / Math.max(a.w, a.h);
            const w = a.w * s, h = a.h * s;
            const x = p.x - (k - 1) * step / 2 + c * step - w / 2;
            const y = (p.kind === 'track' ? p.y : p.y - p.h / 2 + sz * 0.62) + r * sz * 0.5 - h / 2 - (p.kind === 'track' ? (Math.ceil(n / perRow) - 1) * sz * 0.25 : 0);
            art({ href: a.src, x, y, width: w, height: h, class: 'tm-ctr' }, g);
          });
          svg('title', {}, g).textContent = `${p.name}: ${n} counter${n === 1 ? '' : 's'}`;
          return;
        }
        const flat = sorted.filter(m => FLAT.has(def.pieces[m.type]?.group));
        const naval = sorted.filter(m => def.pieces[m.type]?.group === 'naval');
        const land = sorted.filter(m => !flat.includes(m) && !naval.includes(m));
        flat.forEach((m, i) => {
          const a = artOf(def, m); if (!a) return;
          art({ href: a.src, x: p.x - a.w / 2 - 30 + i * 30, y: p.y - a.h / 2 + 10 + i * 6, width: a.w, height: a.h, class: 'tm-ctr' }, g);
        });
        const step = land.length > 6 ? 10 : 15;
        land.forEach((m, i) => {
          const a = artOf(def, m); if (!a) return;
          art({ href: a.src, x: p.x + p.w * 0.18 + i * step - a.w / 2, y: p.y - p.h * 0.2 - i * step - a.h / 2, width: a.w, height: a.h, class: 'tm-ctr' }, g);
        });
        naval.forEach((m, i) => {
          const a = artOf(def, m); if (!a) return;
          art({ href: a.src, x: p.x - p.w * 0.45 - i * 12 - a.w / 2, y: p.y + p.h * 0.42 + i * 9 - a.h / 2, width: a.w, height: a.h, class: 'tm-ctr' }, g);
        });
        svg('title', {}, g).textContent = `${p.name}: ${ms.length} counter${ms.length === 1 ? '' : 's'}`;
      });
    }
    drawMarkers(opts.markers || []);

    function highlight(ids, cls) {
      sel.querySelectorAll('.' + cls).forEach(e => e.remove());
      (ids || []).forEach(id => {
        const p = P[id]; if (!p) return;
        svg('rect', { x: p.x - p.w / 2 - 10, y: p.y - p.h / 2 - 10, width: p.w + 20, height: p.h + 20, rx: 16, class: cls }, sel);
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
    window.PipBoard.addZoomControls(container, root, ctrl);
    return {
      root,
      setMarkers: drawMarkers,
      select: (id) => highlight(id ? [id] : [], 'tm-sel'),
      targets: (ids) => highlight(ids, 'tm-target'),
      focus: (id) => { const p = P[id]; if (p) ctrl.centerOn(p.x, p.y); },
      place: (id) => P[id],
      centerOn: (x, y) => ctrl.centerOn(x, y),
      artOf: (m) => artOf(def, m),
    };
  }

  // ── the other boards: a picture, its boxes, and the pieces in them ───────
  function renderPanel(container, panel, def, opts = {}) {
    if (container._ieCleanup) { container._ieCleanup(); container._ieCleanup = null; }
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
    (panel.slots || []).forEach(b => {
      slots[b.id] = b;
      const r = svg('rect', { x: b.x - b.w / 2, y: b.y - b.h / 2, width: b.w, height: b.h, rx: 8, class: 'tm-hit tm-hit-box' }, hits);
      r.dataset.slot = b.id;
      svg('title', {}, r).textContent = b.name;
      r.addEventListener('click', () => { if (!moved && opts.onSlotClick) opts.onSlotClick(b.id); });
    });
    const layer = svg('g', { class: 'tm-markers' }, root);
    const sel = svg('g', { class: 'tm-selection', 'pointer-events': 'none' }, root);
    let picked = null, last = opts.markers || [];
    function draw(list) {
      layer.innerHTML = ''; sel.innerHTML = '';
      const by = {};
      (list || []).forEach(m => { if (slots[m.space]) (by[m.space] = by[m.space] || []).push(m); });
      Object.entries(by).forEach(([sid, ms]) => {
        const b = slots[sid];
        // A player display's track box prints a line under its number (MP=3 under the keys,
        // "-1 card" under stability, "4 cards" under industry...): the counter sits in the
        // top of the box so that line stays readable (Georgios, 15 Dec).
        const band = b.accept === 'track' && /^pd\./.test(sid) ? b.h * 0.68 : 0;
        const size = band ? Math.min(b.w * 0.84, band * 0.94) : Math.max(54, Math.min(120, Math.min(b.w, b.h) * 0.84));
        const cy = band ? b.y - b.h / 2 + band / 2 + 2 : b.y;
        const n = ms.length;
        const perRow = Math.max(1, Math.min(n, Math.floor(b.w / (size * 0.5))));
        const rows = Math.ceil(n / perRow);
        const st = perRow > 1 ? Math.min(size * 1.04, (b.w - size) / (perRow - 1)) : 0;
        ms.forEach((m, i) => {
          const a = artOf(def, m); if (!a) return;
          const r = Math.floor(i / perRow), c = i % perRow;
          const w = a.w / Math.max(a.w, a.h) * size, h = a.h / Math.max(a.w, a.h) * size;
          const x = b.x - (perRow - 1) * st / 2 + c * st - w / 2;
          const y = cy - (rows - 1) * size * 0.3 + r * size * 0.6 - h / 2;
          const im = art({ href: a.src, x, y, width: w, height: h, class: 'tm-ctr' }, layer);
          svg('title', {}, im).textContent = def.pieces[m.type]?.name || m.type;
          im.addEventListener('click', (ev) => { ev.stopPropagation(); if (!moved && opts.onPieceClick) opts.onPieceClick(m); else if (!moved && opts.onSlotClick) opts.onSlotClick(sid); });
          if (picked && m === picked) svg('rect', { x: x - 5, y: y - 5, width: w + 10, height: h + 10, rx: 8, class: 'tm-sel', fill: 'none' }, sel);
        });
      });
    }
    draw(last);
    const ctrl = window.PipBoard.enablePanZoom(root, vb);
    container._ieCleanup = ctrl.cleanup;
    window.PipBoard.addZoomControls(container, root, ctrl);
    return {
      root,
      setMarkers: (list) => { last = list; draw(list); },
      select: (m) => { picked = m || null; draw(last); },
      highlight: (ids) => {
        sel.querySelectorAll('.tm-target').forEach(e => e.remove());
        (ids || []).forEach(id => { const b = slots[id]; if (b) svg('rect', { x: b.x - b.w / 2, y: b.y - b.h / 2, width: b.w, height: b.h, rx: 10, class: 'tm-target' }, sel); });
      },
    };
  }

  window.IeBoard = { render, renderPanel, places, artOf, retryBroken };
})();
