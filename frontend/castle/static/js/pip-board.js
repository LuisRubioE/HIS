/*
 * PIP board renderer — vector (SVG) map for Primus Inter Pares.
 *
 * Drawn in the manner of a painted wargame board: textured land washed in
 * the colour of each power's home territory, real rivers and mountain ranges
 * (projected with the board's own geography), deep blue seas with a lit
 * continental shelf and engraved coastal ripples, firm black connections,
 * mountains where a pass crosses land, city names on small banners, and a
 * framed board with a compass rose and a title cartouche.
 *
 * The board's meaning is untouched: cities (circle = space, square = key,
 * 8-point star = fortress), single or dual (top/bottom) power colours, solid
 * or dashed (pass) edges, ports onto sea zones, sea zones and regions, and the
 * interactive layer (city / sea clicks, markers, holding boxes, pan & zoom,
 * the returned API) are exactly as before.
 *
 * Exposes window.PipBoard.render(container, def).
 */
(function () {
  const SVGNS = 'http://www.w3.org/2000/svg';
  const DEFAULT_POWER_COLOR = '#8a8a8a';
  // The antipope is a rival "shadow pope" with no controlling power — it carries
  // its own dedicated colour (a dark cardinal red, distinct from the Papacy's
  // purple and the HRE's bright red).
  const ANTIPOPE_COLOR = '#9b1c31';
  // Off-map "holding" boxes where units are parked (Crusade, Foreign Wars).
  // Each: label, box size, and the grid used to lay pieces out inside it.
  const HOLDING_BOXES = {
    crusade:       { label: 'Crusade',        w: 250, h: 150, band: '#5b3d7a', cols: 5, dx: 46, dy: 42, mx: 92, my: 30 },
    foreign_war_1: { label: 'Foreign War I',  w: 230, h: 120, band: '#8a2f1f', cols: 4, dx: 48, dy: 40, mx: 84, my: 24 },
    foreign_war_2: { label: 'Foreign War II', w: 230, h: 120, band: '#8a2f1f', cols: 4, dx: 48, dy: 40, mx: 84, my: 24 },
    turn_track:    { label: 'Turn Track',     w: 250, h: 120, band: '#24507a', cols: 5, dx: 46, dy: 40, mx: 92, my: 24 },
  };

  // ── Palette ────────────────────────────────────────────────────────────────
  const INK       = '#1d1710';
  const ROAD      = '#241c13';
  const PASS      = '#7a2618';
  const HALO      = '#f6efdc';
  const GOLD      = '#9a6a12';
  const SERIF     = "'EB Garamond', Garamond, Georgia, serif";
  const SANS      = "'Source Sans 3', 'Source Sans Pro', system-ui, sans-serif";
  const MAP_IMG    = '/castle/static/img/pip-board.webp?v=1';
  const MAP_IMG_SM = '/castle/static/img/pip-board-sm.webp?v=1';

  function svg(tag, attrs, parent) {
    const n = document.createElementNS(SVGNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }

  function _shade(hex, k) {
    const c = (hex || '#888888').replace('#', '');
    const ch = i => Math.max(0, Math.min(255, Math.round(parseInt(c.slice(i, i + 2), 16) * k))).toString(16).padStart(2, '0');
    return `#${ch(0)}${ch(2)}${ch(4)}`;
  }
  function _contrastInk(hex) {
    const c = (hex || '#888').replace('#', '');
    const r = parseInt(c.slice(0, 2), 16), g = parseInt(c.slice(2, 4), 16), b = parseInt(c.slice(4, 6), 16);
    return (0.299 * r + 0.587 * g + 0.114 * b) > 150 ? INK : '#ffffff';
  }

  // Geometry for a shape centered at (0,0). Returns { make, cover } where make
  // builds the outline element (also reused as a clip path) and cover is the
  // half-extent used to size the dual-color clip rects.
  function shapeGeom(shape, r) {
    if (shape === 'region') {
      const w = 132, h = 66;
      return { make: () => svg('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 9 }), cover: Math.max(w, h) / 2 };
    }
    if (shape === 'key') {
      const s = r * 1.7;
      return { make: () => svg('rect', { x: -s / 2, y: -s / 2, width: s, height: s, rx: 2 }), cover: s / 2 };
    }
    if (shape === 'fortress') {
      const outer = r * 1.5, inner = r * 0.62, pts = [];
      for (let i = 0; i < 16; i++) {
        const rad = (i % 2 === 0) ? outer : inner;
        const a = (Math.PI / 8) * i - Math.PI / 2;
        pts.push(`${(Math.cos(a) * rad).toFixed(2)},${(Math.sin(a) * rad).toFixed(2)}`);
      }
      return { make: () => svg('polygon', { points: pts.join(' ') }), cover: outer };
    }
    // default: space (circle)
    return { make: () => svg('circle', { r }), cover: r };
  }

  // Banner behind a city name: estimated now, re-fitted once the fonts load.
  const _banners = [];
  function _fitBanner(b) {
    try {
      const bb = b.text.getBBox();
      if (!bb.width) return;
      b.rect.setAttribute('x', bb.x - 6); b.rect.setAttribute('y', bb.y - 1.5);
      b.rect.setAttribute('width', bb.width + 12); b.rect.setAttribute('height', bb.height + 3);
    } catch (_) { /* not laid out yet */ }
  }

  function renderCity(g, city, def) {
    const r = 22;
    const box = HOLDING_BOXES[city.id];
    if (box) {
      // A framed box as printed on the board, with a coloured title band.
      const node = svg('g', { class: 'pip-city', transform: `translate(${city.x},${city.y})` }, g);
      node.dataset.cityId = city.id;
      const w = box.w, h = box.h;
      svg('rect', { x: -w / 2 + 5, y: -h / 2 + 6, width: w, height: h, rx: 4, fill: 'rgba(40,28,10,.30)' }, node);
      svg('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 4, fill: '#f6efdc', stroke: INK, 'stroke-width': 3 }, node);
      svg('rect', { x: -w / 2, y: -h / 2, width: w, height: 34, rx: 4, fill: box.band }, node);
      svg('rect', { x: -w / 2, y: -h / 2 + 30, width: w, height: 4, fill: box.band }, node);
      svg('text', { x: 0, y: -h / 2 + 24, 'text-anchor': 'middle', fill: '#fff',
        'font-family': SERIF, 'font-size': 20, 'font-weight': 600, 'letter-spacing': 3 }, node).textContent = box.label.toUpperCase();
      return node;
    }
    const shape = city.shape || 'space';
    const isRegion = shape === 'region';
    const colors = (city.colors && city.colors.length ? city.colors : ['grey'])
      .map(c => def.powers[c] || DEFAULT_POWER_COLOR);
    const { make, cover } = shapeGeom(shape, r);

    const node = svg('g', { class: 'pip-city', transform: `translate(${city.x},${city.y})` }, g);
    node.dataset.cityId = city.id;

    // Cast shadow: the counter sits on the board.
    const shadow = make();
    shadow.setAttribute('transform', 'translate(3,4)');
    shadow.setAttribute('fill', 'rgba(35,24,8,.35)');
    node.appendChild(shadow);

    if (colors.length === 1) {
      const fill = make();
      fill.setAttribute('fill', colors[0]);
      fill.setAttribute('stroke', INK);
      fill.setAttribute('stroke-width', '3');
      node.appendChild(fill);
    } else {
      // Dual color: clip two stacked rects (top / bottom) to the shape outline.
      const clipId = `pipclip-${city.id}`;
      const defs = svg('defs', {}, node);
      const clip = svg('clipPath', { id: clipId }, defs);
      clip.appendChild(make());
      svg('rect', { x: -cover, y: -cover, width: cover * 2, height: cover, fill: colors[0], 'clip-path': `url(#${clipId})` }, node);
      svg('rect', { x: -cover, y: 0, width: cover * 2, height: cover, fill: colors[1], 'clip-path': `url(#${clipId})` }, node);
      svg('line', { x1: -cover, y1: 0, x2: cover, y2: 0, stroke: 'rgba(29,23,16,.45)', 'stroke-width': 1.2, 'clip-path': `url(#${clipId})` }, node);
      const outline = make();
      outline.setAttribute('fill', 'none');
      outline.setAttribute('stroke', INK);
      outline.setAttribute('stroke-width', '3');
      node.appendChild(outline);
    }
    if (!isRegion) {
      // Bevel: a light ring inside the outline and a soft top-left gleam.
      const ring = shapeGeom(shape, r - 5).make();
      ring.setAttribute('fill', 'none');
      ring.setAttribute('stroke', 'rgba(255,255,255,.6)');
      ring.setAttribute('stroke-width', '1.6');
      node.appendChild(ring);
      if (shape === 'space') svg('ellipse', { cx: -6, cy: -8, rx: 8, ry: 5, fill: 'rgba(255,255,255,.28)', transform: 'rotate(-30 -6 -8)' }, node);
    }

    // Ports: an anchor sitting just offshore in the relevant sea (toward that
    // sea's label). No connector line — proximity ties it to the city.
    const portPys = [];
    (city.ports || []).forEach((p, i) => {
      const sea = (def.seas || []).find(s => s.id === p.sea);
      let px, py;
      if (p.off) {                                  // explicit anchor offset
        px = p.off[0]; py = p.off[1];
      } else if (sea && sea.label) {
        let dx = sea.label[0] - city.x, dy = sea.label[1] - city.y;
        const L = Math.hypot(dx, dy) || 1;
        const d = Math.min(L, 46);
        px = dx / L * d; py = dy / L * d;
      } else {
        const a = -Math.PI / 4 + i * (Math.PI / 4);
        px = Math.cos(a) * (r + 16); py = Math.sin(a) * (r + 16);
      }
      portPys.push(py);
      const anc = svg('g', {
        class: 'pip-port', transform: `translate(${px},${py})`, stroke: '#ffffff',
        'stroke-width': 2.1, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
      }, node);
      svg('circle', { r: 13, fill: '#24476b', stroke: '#f6efdc', 'stroke-width': 1.6 }, anc);
      svg('circle', { cx: 0, cy: -6.5, r: 2.2 }, anc);
      svg('line', { x1: 0, y1: -4.3, x2: 0, y2: 7 }, anc);
      svg('line', { x1: -5, y1: -2.3, x2: 5, y2: -2.3 }, anc);
      svg('path', { d: 'M -6 2.2 Q -5.2 7.3 0 7.6 Q 5.2 7.3 6 2.2' }, anc);
      svg('title', {}, anc).textContent = `Port → ${sea ? sea.name : p.sea}`;
    });

    // Label: inside the box for a region; below the shape for a city, but
    // moved above when a port sits below (so the port marker never overlaps it).
    const portBelow = portPys.some(v => v > r * 0.45);
    const portAbove = portPys.some(v => v < -r * 0.45);
    const labelY = isRegion ? 6 : (portBelow && !portAbove ? -(r + 12) : r + 23);
    const lx = (city.labelDx != null) ? city.labelDx : 0;
    const ly = (city.labelDy != null) ? city.labelDy : labelY;
    const isCapital = !!city.capital;
    const fs = isRegion ? 18 : (isCapital ? 16 : 16.5);
    const anchor = city.labelAnchor || 'middle';
    const labelG = svg('g', { class: 'pip-city-name' }, node);
    let rect = null;
    if (!isRegion) {
      // City banner: a small cartouche; capitals get a dark banner in spaced capitals.
      const name = isCapital ? city.name.toUpperCase() : city.name;
      const estW = name.length * fs * (isCapital ? 0.66 : 0.5) + 12;
      const x0 = anchor === 'middle' ? lx - estW / 2 : (anchor === 'end' ? lx - estW : lx - 6);
      rect = svg('rect', { x: x0, y: ly - fs * 0.82, width: estW, height: fs * 1.18, rx: 2.5,
        fill: isCapital ? INK : 'rgba(250,245,231,.94)', stroke: isCapital ? '#b88a2e' : 'rgba(29,23,16,.55)', 'stroke-width': isCapital ? 1.6 : 1 }, labelG);
    }
    const label = svg('text', {
      x: lx, y: ly, 'text-anchor': anchor, class: 'pip-city-label',
      fill: isRegion ? '#ffffff' : (isCapital ? '#f3dfa5' : INK),
      'font-family': SERIF, 'font-size': fs,
      'font-weight': (isRegion || isCapital) ? 600 : 500,
    }, labelG);
    if (isRegion) { label.setAttribute('stroke', 'rgba(29,23,16,.6)'); label.setAttribute('stroke-width', 3); label.setAttribute('paint-order', 'stroke'); }
    if (isCapital) label.setAttribute('letter-spacing', 1.8);
    label.textContent = isCapital ? city.name.toUpperCase() : city.name;
    if (rect) _banners.push({ rect, text: label });
    svg('title', {}, node).textContent = isCapital ? `${city.name} (capital)` : city.name;
    return node;
  }

  let _activeCleanup = null;   // tear down the previous board's window listeners

  function render(container, def, opts = {}) {
    if (_activeCleanup) { _activeCleanup(); _activeCleanup = null; }
    container.innerHTML = '';
    container.style.position = 'relative';
    _banners.length = 0;
    const vb = def.viewBox || '0 0 1200 800';
    const root = svg('svg', {
      class: 'pip-board-svg', viewBox: vb, preserveAspectRatio: 'xMidYMid meet',
      width: '100%', style: 'display:block;background:#2b2116;border-radius:2px;cursor:grab',
    }, container);
    const [vx, vy, vw, vh] = vb.split(/\s+/).map(Number);

    const byId = Object.fromEntries((def.cities || []).map(c => [c.id, c]));
    // Marker locations also include sea zones (positioned at their label) so
    // naval units (ships / naval leaders) can sit at sea, not only in ports.
    const locById = { ...byId };
    (def.seas || []).forEach(s => {
      if (s.label) locById[s.id] = { id: s.id, name: s.name, x: s.label[0], y: s.label[1], isSea: true };
    });

    // ── 0) the painted map: one baked image ─────────────────────────────────
    // Coasts, relief, rivers, sea depths, sea dividers and the HRE regions are
    // baked from real elevation and coastline data (scripts/pip_bake_board.py)
    // into a single picture, instead of thousands of SVG nodes.
    const small = (container.clientWidth || 0) < 900 || (window.devicePixelRatio || 1) * (container.clientWidth || 0) < 1400;
    const mapImg = svg('image', {
      class: 'pip-map', href: small ? MAP_IMG_SM : MAP_IMG,
      x: vx, y: vy, width: vw, height: vh, preserveAspectRatio: 'none', 'pointer-events': 'none',
    }, root);

    // ── 1) the sea: names in vector (crisp at any zoom) ──────────────────────
    const seaG = svg('g', { class: 'pip-seas' }, root);
    (def.seas || []).forEach(s => {
      if (!s.label) return;
      const t = svg('text', {
        x: s.label[0], y: s.label[1], 'text-anchor': 'middle',
        fill: '#ffffff', 'fill-opacity': 0.94, stroke: 'rgba(30,62,98,.6)', 'stroke-width': 3, 'paint-order': 'stroke',
        'font-family': SERIF, 'font-size': 27, 'font-style': 'italic', 'font-weight': 500, 'letter-spacing': 5,
        'pointer-events': 'none',
      }, seaG);
      t.textContent = s.name.toUpperCase();
    });

    // ── 2) HRE stem-duchy / kingdom regions: painted in the image; here only
    // the name and an invisible hover target with its title.
    const regionG = svg('g', { class: 'pip-regions' }, root);
    (def.regions || []).forEach(rg => {
      if (!rg.points) return;
      const poly = svg('polygon', { points: rg.points, fill: 'transparent', stroke: 'none' }, regionG);
      svg('title', {}, poly).textContent = rg.name;
      if (rg.label) {
        const t = svg('text', {
          x: rg.label[0], y: rg.label[1], 'text-anchor': 'middle', fill: _shade(rg.color, 0.38),
          stroke: HALO, 'stroke-width': 6, 'stroke-opacity': 0.9, 'paint-order': 'stroke', 'stroke-linejoin': 'round',
          'font-family': SERIF, 'font-size': 26, 'font-weight': 700, 'letter-spacing': 6,
          'pointer-events': 'none',
        }, regionG);
        t.textContent = rg.name.toUpperCase();
      }
    });

    // ── 4) Edges (under cities). Dashed = pass. ──────────────────────────────
    const edgeG = svg('g', { class: 'pip-edges' }, root);
    (def.edges || []).forEach(e => {
      const a = byId[e.from], b = byId[e.to];
      if (!a || !b) return;
      const isPass = e.type === 'pass';
      const pts = [[a.x, a.y], ...(e.via || []), [b.x, b.y]].map(p => `${p[0]},${p[1]}`).join(' ');
      // light casing so the line reads over any wash or texture
      svg('polyline', { points: pts, fill: 'none', stroke: HALO, 'stroke-width': 8, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: 0.7, 'pointer-events': 'none' }, edgeG);
      const ln = svg('polyline', { points: pts, fill: 'none', stroke: isPass ? PASS : ROAD, 'stroke-width': isPass ? 3.6 : 3.2, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, edgeG);
      if (isPass) ln.setAttribute('stroke-dasharray', '11 7');
      svg('title', {}, ln).textContent = isPass ? `${a.name} ↔ ${b.name} (pass)` : `${a.name} ↔ ${b.name}`;
    });

    // pointer-drag guard so panning doesn't fire spurious city clicks.
    let _downX = 0, _downY = 0, _moved = false;
    root.addEventListener('mousedown', e => { _downX = e.clientX; _downY = e.clientY; _moved = false; });
    root.addEventListener('mousemove', e => { if (Math.hypot(e.clientX - _downX, e.clientY - _downY) > 6) _moved = true; });
    const fireClick = (id) => { if (!_moved && typeof opts.onCityClick === 'function') opts.onCityClick(id); };

    // 3) Cities (on top).
    const cityG = svg('g', { class: 'pip-cities' }, root);
    (def.cities || []).forEach(c => {
      const node = renderCity(cityG, c, def);
      node.style.cursor = 'pointer';
      node.addEventListener('click', () => fireClick(c.id));
    });

    // 3c) Sea zones: a transparent clickable hit area at each label (kept under
    // the cities layer so it never blocks a city click) so naval units can be
    // moved onto the open sea.
    (def.seas || []).forEach(s => {
      if (!s.label) return;
      const hit = svg('circle', { cx: s.label[0], cy: s.label[1], r: 62, fill: 'transparent' }, seaG);
      hit.style.cursor = 'pointer';
      hit.addEventListener('click', (ev) => { ev.stopPropagation(); fireClick(s.id); });
    });

    // 3b) Control / status markers stacked on their cities (toggleable layer).
    const markersG = svg('g', { class: 'pip-markers' }, root);
    const _contrast = (hex) => {
      const c = (hex || '#888').replace('#', '');
      const r = parseInt(c.slice(0, 2), 16), g = parseInt(c.slice(2, 4), 16), b = parseInt(c.slice(4, 6), 16);
      return (0.299 * r + 0.587 * g + 0.114 * b) > 140 ? '#161616' : '#ffffff';
    };
    const _markerShape = (shape, R) => {
      if (shape === 'square') return svg('rect', { x: -R, y: -R, width: 2 * R, height: 2 * R, rx: 3 });
      const pts = [];
      for (let i = 0; i < 6; i++) { const a = (-90 + 60 * i) * Math.PI / 180; pts.push(`${(R * Math.cos(a)).toFixed(1)},${(R * Math.sin(a)).toFixed(1)}`); }
      return svg('polygon', { points: pts.join(' ') });
    };
    // first port anchor offset (relative to city centre) — where ships sit.
    function _firstPortOffset(city) {
      const p = (city.ports || [])[0];
      if (!p) return [0, -36];
      if (p.off) return [p.off[0], p.off[1]];
      const sea = (def.seas || []).find(s => s.id === p.sea);
      if (sea && sea.label) {
        let dx = sea.label[0] - city.x, dy = sea.label[1] - city.y;
        const L = Math.hypot(dx, dy) || 1, d = Math.min(L, 46);
        return [dx / L * d, dy / L * d];
      }
      return [0, -36];
    }
    // Status markers (not units): fixed presentation, no power except plunder.
    const _STATUS_SPEC = {
      unrest:    { col: '#8a8a8a', txt: 'UNR', label: 'Unrest' },
      plunder:   { col: null,      txt: 'PLD', label: 'Plunder' },  // col = power colour
      madrasa:   { col: '#0a9d54', txt: 'MAD', label: 'Madrasa' },
      cathedral: { col: '#e54640', txt: '✝',   label: 'Cathedral' },
      plague:    { col: '#8a8a8a', txt: '☠',   label: 'Plague' },
    };
    function _markerLabel(m) {
      if (m.kind === 'antipope') return 'Antipope';
      if (m.kind === 'troops') return `${m.count}${m.ttype} ${m.power}`;
      if (m.kind === 'ship') return `${m.count}${m.unit || 'SQ'} ship · ${m.power}${m.loanedTo ? ` (loaned to ${m.loanedTo})` : ''}`;
      if (m.kind === 'leader' || m.kind === 'naval_leader') {
        const s = [];
        const lead = (m.excom && m.lead != null) ? Math.floor(m.lead / 2) : m.lead;
        if (m.mil != null && m.lead != null) s.push(`${m.mil}/${lead}`);
        if (m.naval != null) s.push(`${m.naval} Nav`);
        return `${m.name}${s.length ? ' (' + s.join(', ') + ')' : ''} · ${m.power}${m.excom ? ' · EXCOMMUNICATED' : ''}`;
      }
      if (m.kind === 'fortification') return 'Fortification';
      if (_STATUS_SPEC[m.kind]) return _STATUS_SPEC[m.kind].label + (m.power ? ` · ${m.power}` : '');
      return `${m.power} control`;
    }
    function _drawOneMarker(g, m, col) {
      const ink = _contrast(col);
      if (m.kind === 'troops') {
        svg('circle', { r: 16, fill: col, stroke: '#15151a', 'stroke-width': 2 }, g);
        svg('text', { x: 0, y: 5, 'text-anchor': 'middle', 'font-size': 14, 'font-weight': 800, fill: ink }, g).textContent = `${m.count}${m.ttype}`;
      } else if (m.kind === 'ship') {
        const w = 40, h = 22;
        if (m.loanedTo) {   // on loan: borrower-coloured frame behind the owner's rect
          const borrow = def.powers[m.loanedTo] || DEFAULT_POWER_COLOR;
          svg('rect', { x: -w / 2 - 4, y: -h / 2 - 4, width: w + 8, height: h + 8, rx: 6, fill: borrow, stroke: '#15151a', 'stroke-width': 1.5 }, g);
        }
        svg('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 4, fill: col, stroke: '#15151a', 'stroke-width': 2 }, g);
        const boat = svg('g', { transform: 'translate(-11,1)', stroke: ink, 'stroke-width': 1.2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }, g);
        svg('path', { d: 'M -5 0 L 5 0 L 3 4 L -3 4 Z', fill: ink, stroke: 'none' }, boat);   // hull
        svg('line', { x1: 0, y1: 0, x2: 0, y2: -6 }, boat);                                    // mast
        svg('path', { d: 'M 0.5 -6 L 0.5 -0.5 L 5 -0.5 Z', fill: ink, stroke: 'none' }, boat); // sail
        svg('text', { x: 7, y: 5, 'text-anchor': 'middle', 'font-size': 12, 'font-weight': 800, fill: ink }, g).textContent = `${m.count}${m.unit || 'SQ'}`;
      } else if (m.kind === 'leader' || m.kind === 'naval_leader') {
        // Excommunicated leader: command halved (round down), drawn in red.
        const excom = !!m.excom;
        const lead = (excom && m.lead != null) ? Math.floor(m.lead / 2) : m.lead;
        const tink = excom ? '#e54640' : ink;
        svg('circle', { r: 19, fill: col, stroke: excom ? '#e54640' : '#15151a', 'stroke-width': excom ? 3 : 2 }, g);
        svg('circle', { r: 16, fill: 'none', stroke: excom ? '#e54640' : ink, 'stroke-width': 1, opacity: excom ? 0.9 : 0.5 }, g);
        const name = (m.name || '').slice(0, 10);
        const hasML = (m.mil != null && m.lead != null), hasNav = (m.naval != null);
        const txt = (y, fs, s) => svg('text', { x: 0, y, 'text-anchor': 'middle', 'font-size': fs, 'font-weight': 800, fill: tink }, g).textContent = s;
        if (hasML && hasNav) {            // amphibious (e.g. Guiscard)
          txt(-8, 6.5, name); txt(2, 9, `${m.mil}/${lead}`); txt(11, 7, `${m.naval}Nav`);
        } else if (hasML) {
          txt(-4, 7.5, name); txt(9, 11, `${m.mil}/${lead}`);
        } else if (hasNav) {              // naval leader (e.g. M. Maurex)
          txt(-4, 7.5, name); txt(9, 10, `${m.naval}Nav`);
        } else {                          // religious leader (Pope) — name only
          txt(4, 10, name);
        }
      } else if (m.kind === 'antipope') {
        // Rival pope: a religious-leader disc in the antipope colour, ringed in
        // gold with a patriarchal cross, so it never reads as the true Pope.
        svg('circle', { r: 19, fill: col, stroke: '#e8c14f', 'stroke-width': 2.5 }, g);
        svg('circle', { r: 15.5, fill: 'none', stroke: '#e8c14f', 'stroke-width': 1, opacity: 0.65 }, g);
        svg('text', { x: 0, y: -3, 'text-anchor': 'middle', 'font-size': 11, 'font-weight': 800, fill: '#ffffff' }, g).textContent = '☨';
        svg('text', { x: 0, y: 9, 'text-anchor': 'middle', 'font-size': 7.5, 'font-weight': 700, fill: '#ffffff' }, g).textContent = 'A-Pope';
      } else if (m.kind === 'fortification') {
        // 8-point gold star marking the space as fortified (turns a circular
        // space into a "fortress").
        const R = 19, r = 8.5, pts = [];
        for (let i = 0; i < 16; i++) { const a = Math.PI * i / 8 - Math.PI / 2; const rr = (i % 2) ? r : R; pts.push(`${(rr * Math.cos(a)).toFixed(1)},${(rr * Math.sin(a)).toFixed(1)}`); }
        svg('polygon', { points: pts.join(' '), fill: '#d9a520', stroke: '#15151a', 'stroke-width': 2 }, g);
      } else if (_STATUS_SPEC[m.kind]) {
        const spec = _STATUS_SPEC[m.kind];
        const fill = spec.col || col;   // plunder uses the power colour
        const w = 30, h = 18;
        svg('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 4, fill, stroke: '#15151a', 'stroke-width': 2 }, g);
        svg('text', { x: 0, y: 5, 'text-anchor': 'middle', 'font-size': 11, 'font-weight': 800, fill: _contrast(fill) }, g).textContent = spec.txt;
      } else { // control
        // A square CM sits on a KEY square (half ≈ 18.7); shrink it a touch so
        // the key's underlying colour shows as a thin ring around the marker.
        const sh = _markerShape(m.shape, m.shape === 'square' ? 14 : 17);
        sh.setAttribute('fill', col); sh.setAttribute('stroke', '#15151a'); sh.setAttribute('stroke-width', '2');
        g.appendChild(sh);
        svg('text', { x: 0, y: 5, 'text-anchor': 'middle', 'font-size': 14, 'font-weight': 800, fill: ink }, g).textContent = 'CM';
      }
    }
    const _LAND_ORDER = { fortification: -1, control: 0, troops: 1, leader: 2, antipope: 3 };
    const _NAVAL_ORDER = { ship: 0, naval_leader: 1 };
    const _STATUS_ORDER = { unrest: 0, plunder: 1, madrasa: 2, cathedral: 3, plague: 4 };
    function _placeMarker(city, m, ax, ay) {
      // The antipope is an HRE leader: it takes the HRE colour when it has a
      // power, falling back to its own cardinal red if none is set.
      const col = m.kind === 'antipope'
        ? (def.powers[m.power] || ANTIPOPE_COLOR)
        : (def.powers[m.power] || DEFAULT_POWER_COLOR);
      const g = svg('g', { class: 'pip-marker', transform: `translate(${ax},${ay})` }, markersG);
      g.style.cursor = 'pointer';
      _drawOneMarker(g, m, col);
      svg('title', {}, g).textContent = `${city.name} — ${_markerLabel(m)}`;
      g.addEventListener('click', (ev) => { ev.stopPropagation(); fireClick(city.id); });
    }
    function drawMarkers(list) {
      markersG.innerHTML = '';
      const byCity = {};
      (list || []).forEach(m => { (byCity[m.city] = byCity[m.city] || []).push(m); });
      Object.entries(byCity).forEach(([cid, ms]) => {
        const city = locById[cid]; if (!city) return;
        const hbox = HOLDING_BOXES[cid];
        if (hbox) {                              // lay out in a grid inside the box
          const cols = hbox.cols, dx = hbox.dx, dy = hbox.dy, x0 = city.x - hbox.mx, y0 = city.y - hbox.my;
          ms.forEach((m, i) => _placeMarker(city, m, x0 + (i % cols) * dx, y0 + Math.floor(i / cols) * dy));
          return;
        }
        // land markers stack up/right at the city; ships/naval leaders at the
        // port; status badges sit in a row below the city.
        const land = ms.filter(m => m.kind in _LAND_ORDER).sort((a, b) => _LAND_ORDER[a.kind] - _LAND_ORDER[b.kind]);
        const naval = ms.filter(m => m.kind in _NAVAL_ORDER).sort((a, b) => _NAVAL_ORDER[a.kind] - _NAVAL_ORDER[b.kind]);
        const status = ms.filter(m => m.kind in _STATUS_ORDER).sort((a, b) => _STATUS_ORDER[a.kind] - _STATUS_ORDER[b.kind]);
        land.forEach((m, i) => _placeMarker(city, m, city.x + i * 4, city.y - i * 4));
        if (naval.length) {
          const [opx, opy] = _firstPortOffset(city);
          naval.forEach((m, i) => _placeMarker(city, m, city.x + opx + i * 4, city.y + opy - i * 4));
        }
        const sx = city.x - (status.length - 1) * 17;
        status.forEach((m, i) => _placeMarker(city, m, sx + i * 34, city.y + 48));
      });
    }
    drawMarkers(opts.markers || []);
    if (opts.showMarkers === false) markersG.style.display = 'none';

    // 5) "Spend N CP to cross" double-headed arrows between seas (topmost).
    const cpG = svg('g', { class: 'pip-cp' }, root);
    (def.cpArrows || []).forEach(ar => {
      const pts = ar.points;
      if (!pts || pts.length < 2) return;
      const col = GOLD;
      svg('polyline', { points: pts.map(p => p.join(',')).join(' '), fill: 'none', stroke: HALO,
        'stroke-width': 12, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: 0.85 }, cpG);
      svg('polyline', { points: pts.map(p => p.join(',')).join(' '), fill: 'none', stroke: col,
        'stroke-width': 5.5, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'stroke-dasharray': '18 9' }, cpG);
      [[pts[0], pts[1]], [pts[pts.length - 1], pts[pts.length - 2]]].forEach(([tip, from]) => {
        const dx = tip[0] - from[0], dy = tip[1] - from[1], L = Math.hypot(dx, dy) || 1;
        const ux = dx / L, uy = dy / L, s = 24, w = 14;
        const b1 = `${tip[0] - ux * s - uy * w},${tip[1] - uy * s + ux * w}`;
        const b2 = `${tip[0] - ux * s + uy * w},${tip[1] - uy * s - ux * w}`;
        svg('polygon', { points: `${tip[0]},${tip[1]} ${b1} ${b2}`, fill: col, stroke: INK, 'stroke-width': 1.5 }, cpG);
      });
      const mid = pts[Math.floor(pts.length / 2)];
      svg('rect', { x: mid[0] - 40, y: mid[1] - 19, width: 80, height: 38, rx: 4, fill: '#f6efdc', stroke: INK, 'stroke-width': 2.4 }, cpG);
      const t = svg('text', { x: mid[0], y: mid[1] + 8, 'text-anchor': 'middle', fill: '#6e4a0c', 'font-family': SERIF, 'font-size': 23, 'font-weight': 600 }, cpG);
      t.textContent = ar.label;
    });

    // 6) The board's furniture: compass rose, cartouche, frame.
    const furn = svg('g', { class: 'pip-furniture', 'pointer-events': 'none' }, root);
    _drawCompassRose(furn, -1190, 560, 104);   // open water off the Balearics
    _drawCartouche(furn, vx + vw * 0.79, vy + vh * 0.085);
    _drawFrame(furn, vx, vy, vw, vh);
    // Markers stay above the furniture
    root.appendChild(markersG);

    // Re-fit the name banners once the board's typefaces are in
    _banners.forEach(_fitBanner);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => _banners.forEach(_fitBanner));

    const ctrl = _enablePanZoom(root, vb);
    _activeCleanup = ctrl.cleanup;
    // The light image serves the whole-board view; the full one is fetched
    // the first time the player zooms in.
    if (small && typeof MutationObserver === 'function') {
      const mo = new MutationObserver(() => {
        const w = Number((root.getAttribute('viewBox') || '').split(/\s+/)[2]);
        if (w && w < vw / 1.4) { mapImg.setAttribute('href', MAP_IMG); mo.disconnect(); }
      });
      mo.observe(root, { attributes: true, attributeFilter: ['viewBox'] });
      const prev = _activeCleanup;
      _activeCleanup = () => { mo.disconnect(); if (prev) prev(); };
    }
    _addZoomControls(container, root, ctrl);
    return {
      root,
      setMarkers: (list) => drawMarkers(list),
      showMarkers: (show) => { markersG.style.display = show ? '' : 'none'; },
      focusCity: (id) => { const c = byId[id]; if (c) ctrl.centerOn(c.x, c.y); },
      cityById: (id) => byId[id],
    };
  }

  // ── Board furniture ─────────────────────────────────────────────────────────
  function _drawFrame(g, x, y, w, h) {
    const f = svg('g', { fill: 'none' }, g);
    // Outer board edge (dark), then a gilt line and a fine inner rule
    svg('rect', { x: x + 9, y: y + 9, width: w - 18, height: h - 18, stroke: '#2b2116', 'stroke-width': 18 }, f);
    svg('rect', { x: x + 19, y: y + 19, width: w - 38, height: h - 38, stroke: '#b88a2e', 'stroke-width': 3 }, f);
    svg('rect', { x: x + 26, y: y + 26, width: w - 52, height: h - 52, stroke: '#2b2116', 'stroke-width': 1.2 }, f);
    // corner fleurons
    [[x + 26, y + 26, 0], [x + w - 26, y + 26, 90], [x + w - 26, y + h - 26, 180], [x + 26, y + h - 26, 270]].forEach(([cx, cy, rot]) => {
      const c = svg('g', { transform: `translate(${cx},${cy}) rotate(${rot})` }, f);
      svg('path', { d: 'M 0 0 L 46 0 M 0 0 L 0 46', stroke: '#b88a2e', 'stroke-width': 3 }, c);
      svg('rect', { x: 8, y: 8, width: 16, height: 16, transform: 'rotate(45 16 16)', fill: '#b88a2e', stroke: '#2b2116', 'stroke-width': 1.2 }, c);
    });
  }

  // A compass rose in the manner of the portolan charts.
  function _drawCompassRose(g, cx, cy, R) {
    const rose = svg('g', { transform: `translate(${cx},${cy})` }, g);
    svg('circle', { r: R * 1.02, cx: 4, cy: 6, fill: 'rgba(40,28,10,.22)' }, rose);
    svg('circle', { r: R * 1.02, fill: '#f6efdc', stroke: INK, 'stroke-width': 2.4 }, rose);
    svg('circle', { r: R * 0.9, fill: 'none', stroke: '#b88a2e', 'stroke-width': 1.6 }, rose);
    for (let i = 0; i < 32; i++) {
      const a = Math.PI * i / 16, r1 = R * 0.9, r2 = i % 4 ? R * 0.84 : R * 0.78;
      svg('line', { x1: Math.cos(a) * r1, y1: Math.sin(a) * r1, x2: Math.cos(a) * r2, y2: Math.sin(a) * r2, stroke: INK, 'stroke-width': 1.2 }, rose);
    }
    const point = (a, len, wid, dark, light) => {
      const ca = Math.cos(a), sa = Math.sin(a), cp = Math.cos(a + Math.PI / 2), sp = Math.sin(a + Math.PI / 2);
      const tip = [ca * len, sa * len], l = [cp * wid, sp * wid], r = [-cp * wid, -sp * wid];
      svg('polygon', { points: `0,0 ${tip.join(',')} ${l.join(',')}`, fill: dark, stroke: INK, 'stroke-width': 0.9 }, rose);
      svg('polygon', { points: `0,0 ${tip.join(',')} ${r.join(',')}`, fill: light, stroke: INK, 'stroke-width': 0.9 }, rose);
    };
    for (let i = 0; i < 16; i++) {
      const a = -Math.PI / 2 + Math.PI * i / 8;
      if (i % 4 === 2) point(a, R * 0.66, R * 0.08, '#24476b', '#9fc0dc');
      if (i % 2 === 1) point(a, R * 0.46, R * 0.055, '#7d5c17', '#e3c98a');
    }
    for (let i = 0; i < 4; i++) {
      const a = -Math.PI / 2 + Math.PI * i / 2;
      point(a, R * 0.88, R * 0.13, i === 0 ? '#8a1f15' : INK, i === 0 ? '#d9534a' : '#efe4c8');
    }
    svg('circle', { r: R * 0.075, fill: '#b88a2e', stroke: INK, 'stroke-width': 1.2 }, rose);
    svg('text', { x: 0, y: -R * 1.1, 'text-anchor': 'middle', fill: '#8a1f15', stroke: HALO, 'stroke-width': 4, 'paint-order': 'stroke', 'font-family': SERIF, 'font-size': R * 0.26, 'font-weight': 600 }, rose).textContent = 'N';
  }

  // Title cartouche in the empty north-east corner.
  function _drawCartouche(g, cx, cy) {
    const c = svg('g', { transform: `translate(${cx},${cy})` }, g);
    const W = 600, H = 186;
    svg('rect', { x: -W / 2 + 7, y: -H / 2 + 9, width: W, height: H, rx: 6, fill: 'rgba(40,28,10,.25)' }, c);
    svg('rect', { x: -W / 2, y: -H / 2, width: W, height: H, rx: 6, fill: '#f6efdc', stroke: INK, 'stroke-width': 3.5 }, c);
    svg('rect', { x: -W / 2 + 10, y: -H / 2 + 10, width: W - 20, height: H - 20, rx: 3, fill: 'none', stroke: '#b88a2e', 'stroke-width': 2 }, c);
    svg('rect', { x: -W / 2 + 10, y: -H / 2 + 10, width: W - 20, height: 44, fill: INK }, c);
    svg('text', { x: 0, y: -H / 2 + 41, 'text-anchor': 'middle', fill: '#e3c98a', 'font-family': SANS, 'font-size': 18, 'font-weight': 700, 'letter-spacing': 8 }, c).textContent = 'ANNO DOMINI MLIII – MXCIX';
    svg('text', { x: 0, y: 30, 'text-anchor': 'middle', fill: INK, 'font-family': SERIF, 'font-size': 60, 'font-weight': 500, 'letter-spacing': 2 }, c).textContent = 'Primus Inter Pares';
    svg('text', { x: 0, y: H / 2 - 26, 'text-anchor': 'middle', fill: '#7a2618', 'font-family': SERIF, 'font-size': 26, 'font-style': 'italic' }, c).textContent = 'Europe, Byzantium and the Levant';
  }

  // viewBox-based pan & zoom: mouse drag + wheel, one-finger drag + pinch on
  // touch. Returns { zoomAt, reset, cleanup }.
  function _enablePanZoom(root, vbStr) {
    const init = vbStr.split(/\s+/).map(Number);
    let vb = { x: init[0], y: init[1], w: init[2], h: init[3] };
    const home = { ...vb };
    const apply = () => root.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
    const scale = () => { const r = root.getBoundingClientRect(); return { r, sx: vb.w / r.width, sy: vb.h / r.height }; };
    const zoomAt = (cx, cy, factor) => {
      const { r } = scale();
      const mx = vb.x + (cx - r.left) / r.width * vb.w;
      const my = vb.y + (cy - r.top) / r.height * vb.h;
      vb.w *= factor; vb.h *= factor;
      vb.x = mx - (mx - vb.x) * factor;
      vb.y = my - (my - vb.y) * factor;
      apply();
    };

    let drag = null, pinch = null;
    const onDown = (e) => { drag = { x: e.clientX, y: e.clientY, vx: vb.x, vy: vb.y }; root.style.cursor = 'grabbing'; };
    const onUp = () => { drag = null; root.style.cursor = 'grab'; };
    const onMove = (e) => {
      if (!drag) return;
      const { sx, sy } = scale();
      vb.x = drag.vx - (e.clientX - drag.x) * sx;
      vb.y = drag.vy - (e.clientY - drag.y) * sy;
      apply();
    };
    const onWheel = (e) => { e.preventDefault(); zoomAt(e.clientX, e.clientY, e.deltaY < 0 ? 0.85 : 1.18); };
    const onDblClick = (e) => { e.preventDefault(); zoomAt(e.clientX, e.clientY, 0.6); };   // double-click = zoom in
    const onTStart = (e) => {
      if (e.touches.length === 1) { const t = e.touches[0]; drag = { x: t.clientX, y: t.clientY, vx: vb.x, vy: vb.y }; pinch = null; }
      else if (e.touches.length >= 2) { const [a, b] = e.touches; pinch = { d: Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY) }; drag = null; }
    };
    const onTMove = (e) => {
      e.preventDefault();
      if (e.touches.length === 1 && drag) {
        const t = e.touches[0], { sx, sy } = scale();
        vb.x = drag.vx - (t.clientX - drag.x) * sx;
        vb.y = drag.vy - (t.clientY - drag.y) * sy;
        apply();
      } else if (e.touches.length >= 2 && pinch) {
        const [a, b] = e.touches;
        const d = Math.hypot(a.clientX - b.clientX, a.clientY - b.clientY);
        if (d > 0) zoomAt((a.clientX + b.clientX) / 2, (a.clientY + b.clientY) / 2, pinch.d / d);
        pinch.d = d;
      }
    };
    const onTEnd = (e) => {
      if (e.touches.length === 0) { drag = null; pinch = null; }
      else if (e.touches.length === 1) { const t = e.touches[0]; drag = { x: t.clientX, y: t.clientY, vx: vb.x, vy: vb.y }; pinch = null; }
    };

    root.addEventListener('mousedown', onDown);
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    root.addEventListener('wheel', onWheel, { passive: false });
    root.addEventListener('dblclick', onDblClick);
    root.addEventListener('touchstart', onTStart, { passive: false });
    root.addEventListener('touchmove', onTMove, { passive: false });
    root.addEventListener('touchend', onTEnd);

    return {
      zoomAt, reset: () => { vb = { ...home }; apply(); },
      // recentre on a board point, but only when zoomed in (otherwise the whole
      // map is already visible and panning would just reveal empty space).
      centerOn: (x, y) => { if (vb.w >= home.w * 0.98) return; vb.x = x - vb.w / 2; vb.y = y - vb.h / 2; apply(); },
      cleanup: () => { window.removeEventListener('mousemove', onMove); window.removeEventListener('mouseup', onUp); },
    };
  }

  function _addZoomControls(container, root, ctrl) {
    const box = document.createElement('div');
    box.className = 'pip-zoom-controls';
    const center = (factor) => { const r = root.getBoundingClientRect(); ctrl.zoomAt(r.left + r.width / 2, r.top + r.height / 2, factor); };
    const mk = (label, title, fn) => {
      const b = document.createElement('button');
      b.type = 'button'; b.textContent = label; b.title = title;
      b.addEventListener('click', fn);
      box.appendChild(b);
    };
    mk('+', 'Zoom in', () => center(0.8));
    mk('−', 'Zoom out', () => center(1.25));
    mk('↺', 'Reset view', () => ctrl.reset());
    container.appendChild(box);
  }

  function _renderLegend() { /* legend removed — kept as no-op for back-compat */ }

  window.PipBoard = { render };
})();
