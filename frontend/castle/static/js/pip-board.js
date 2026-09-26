/*
 * PIP board renderer — schematic, vector (SVG) map for Primus Inter Pares.
 *
 * Pure static rendering for now: cities (circle = space, square = key,
 * 8-point star = fortress), single or dual (top/bottom) power colors, solid
 * or dashed (pass) edges, ports onto sea zones, and sea-zone areas. The
 * interactive layer (placing/moving control & pieces, persisted per game) is
 * a later phase — this just draws the board from a definition object.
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
    crusade:       { label: 'CRUSADE',       w: 250, h: 150, fill: 'rgba(123,77,150,.10)', stroke: 'rgba(180,150,210,.7)', ink: 'rgba(205,178,228,.95)', cols: 5, dx: 46, dy: 42, mx: 92, my: 30 },
    foreign_war_1: { label: 'FOREIGN WAR 1', w: 230, h: 120, fill: 'rgba(180,90,70,.10)',  stroke: 'rgba(214,140,120,.7)', ink: 'rgba(235,180,165,.95)', cols: 4, dx: 48, dy: 40, mx: 84, my: 24 },
    foreign_war_2: { label: 'FOREIGN WAR 2', w: 230, h: 120, fill: 'rgba(180,90,70,.10)',  stroke: 'rgba(214,140,120,.7)', ink: 'rgba(235,180,165,.95)', cols: 4, dx: 48, dy: 40, mx: 84, my: 24 },
    turn_track:    { label: 'TURN TRACK',    w: 250, h: 120, fill: 'rgba(70,130,180,.12)', stroke: 'rgba(120,170,210,.75)', ink: 'rgba(170,205,235,.95)', cols: 5, dx: 46, dy: 40, mx: 92, my: 24 },
  };
  const SEA_FILL = 'rgba(70,130,180,.16)';
  const COAST_STROKE = 'rgba(120,170,210,.7)';
  const PAGE_BG = '#0e1320';

  function svg(tag, attrs, parent) {
    const n = document.createElementNS(SVGNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }

  // --- polygon geometry (used to place ports in the sea) ---
  function _parsePoly(str) {
    return str.trim().split(/\s+/).map(p => { const [x, y] = p.split(',').map(Number); return { x, y }; });
  }
  function _closestOnSeg(p, a, b) {
    const dx = b.x - a.x, dy = b.y - a.y, L = dx * dx + dy * dy;
    let t = L ? ((p.x - a.x) * dx + (p.y - a.y) * dy) / L : 0;
    t = Math.max(0, Math.min(1, t));
    return { x: a.x + t * dx, y: a.y + t * dy };
  }
  function _closestOnPoly(p, poly) {
    let best = null, bd = Infinity;
    for (let i = 0; i < poly.length; i++) {
      const c = _closestOnSeg(p, poly[i], poly[(i + 1) % poly.length]);
      const d = Math.hypot(p.x - c.x, p.y - c.y);
      if (d < bd) { bd = d; best = c; }
    }
    return best;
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

  function renderCity(g, city, def) {
    const r = 22;
    // Holding boxes (Crusade, Foreign War 1/2): empty placeholder boxes where
    // off-map units are parked.
    const box = HOLDING_BOXES[city.id];
    if (box) {
      const node = svg('g', { class: 'pip-city', transform: `translate(${city.x},${city.y})` }, g);
      node.dataset.cityId = city.id;
      const w = box.w, h = box.h;
      svg('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 10,
        fill: box.fill, stroke: box.stroke, 'stroke-width': 2.5, 'stroke-dasharray': '8 6' }, node);
      svg('text', { x: 0, y: -h / 2 + 22, 'text-anchor': 'middle', fill: box.ink,
        'font-size': 20, 'font-weight': 800, 'letter-spacing': 3 }, node).textContent = box.label;
      return node;
    }
    const shape = city.shape || 'space';
    const isRegion = shape === 'region';
    const colors = (city.colors && city.colors.length ? city.colors : ['grey'])
      .map(c => def.powers[c] || DEFAULT_POWER_COLOR);
    const { make, cover } = shapeGeom(shape, r);

    const node = svg('g', { class: 'pip-city', transform: `translate(${city.x},${city.y})` }, g);
    node.dataset.cityId = city.id;

    if (colors.length === 1) {
      const fill = make();
      fill.setAttribute('fill', colors[0]);
      fill.setAttribute('stroke', '#1a1a1a');
      fill.setAttribute('stroke-width', '2');
      node.appendChild(fill);
    } else {
      // Dual color: clip two stacked rects (top / bottom) to the shape outline.
      const clipId = `pipclip-${city.id}`;
      const defs = svg('defs', {}, node);
      const clip = svg('clipPath', { id: clipId }, defs);
      clip.appendChild(make());
      svg('rect', { x: -cover, y: -cover, width: cover * 2, height: cover, fill: colors[0], 'clip-path': `url(#${clipId})` }, node);
      svg('rect', { x: -cover, y: 0, width: cover * 2, height: cover, fill: colors[1], 'clip-path': `url(#${clipId})` }, node);
      const outline = make();
      outline.setAttribute('fill', 'none');
      outline.setAttribute('stroke', '#1a1a1a');
      outline.setAttribute('stroke-width', '2');
      node.appendChild(outline);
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
        class: 'pip-port', transform: `translate(${px},${py})`, stroke: '#cfe6f5',
        'stroke-width': 1.8, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
      }, node);
      svg('circle', { cx: 0, cy: -8.5, r: 2.6 }, anc);
      svg('line', { x1: 0, y1: -6, x2: 0, y2: 8.5 }, anc);
      svg('line', { x1: -6, y1: -3.5, x2: 6, y2: -3.5 }, anc);
      svg('path', { d: 'M -7 2.5 Q -6.2 8.6 0 9 Q 6.2 8.6 7 2.5' }, anc);
      svg('path', { d: 'M -7 2.5 L -9.6 3.4 M -7 2.5 L -5.4 5.2' }, anc);
      svg('path', { d: 'M 7 2.5 L 9.6 3.4 M 7 2.5 L 5.4 5.2' }, anc);
      svg('title', {}, anc).textContent = `Port → ${sea ? sea.name : p.sea}`;
    });

    // Label: inside the box for a region; below the shape for a city, but
    // moved above when a port sits below (so the port marker never overlaps it).
    const portBelow = portPys.some(v => v > r * 0.45);
    const portAbove = portPys.some(v => v < -r * 0.45);
    const labelY = isRegion ? 5 : (portBelow && !portAbove ? -(r + 8) : r + 18);
    // Per-city label nudges (labelDx / labelDy / labelAnchor) let crowded clusters
    // move their names off neighbouring cities. Absolute offsets from the centre.
    const lx = (city.labelDx != null) ? city.labelDx : 0;
    const ly = (city.labelDy != null) ? city.labelDy : labelY;
    // Capitals are marked by writing their whole name in CAPITALS (with a touch
    // of letter-spacing), so a glance at the map tells a capital from a key.
    const isCapital = !!city.capital;
    const label = svg('text', {
      x: lx, y: ly, 'text-anchor': city.labelAnchor || 'middle', class: 'pip-city-label',
      fill: isRegion ? '#ffffff' : (isCapital ? '#ffffff' : '#e8e8e8'),
      'font-size': isRegion ? 14 : 13,
      'font-weight': (isRegion || isCapital) ? 700 : 600,
    }, node);
    if (isCapital) label.setAttribute('letter-spacing', 1);
    label.textContent = isCapital ? city.name.toUpperCase() : city.name;
    svg('title', {}, node).textContent = isCapital ? `${city.name} (capital)` : city.name;
    return node;
  }

  let _activeCleanup = null;   // tear down the previous board's window listeners

  function render(container, def, opts = {}) {
    if (_activeCleanup) { _activeCleanup(); _activeCleanup = null; }
    container.innerHTML = '';
    container.style.position = 'relative';
    const vb = def.viewBox || '0 0 1200 800';
    const root = svg('svg', {
      class: 'pip-board-svg', viewBox: vb, preserveAspectRatio: 'xMidYMid meet',
      width: '100%', style: 'display:block;background:#0e1320;border-radius:8px;cursor:grab',
    }, container);

    const byId = Object.fromEntries((def.cities || []).map(c => [c.id, c]));
    // Marker locations also include sea zones (positioned at their label) so
    // naval units (ships / naval leaders) can sit at sea, not only in ports.
    const locById = { ...byId };
    (def.seas || []).forEach(s => {
      if (s.label) locById[s.id] = { id: s.id, name: s.name, x: s.label[0], y: s.label[1], isSea: true };
    });

    // 1) Water bodies — one continuous coastline each (water fill + coast line).
    const seaG = svg('g', { class: 'pip-seas' }, root);
    (def.waters || []).forEach(w => {
      if (!w.points) return;
      const poly = svg('polygon', { points: w.points, fill: SEA_FILL, stroke: COAST_STROKE, 'stroke-width': 2.5, 'stroke-linejoin': 'round' }, seaG);
      svg('title', {}, poly).textContent = w.id;
    });
    // 1b) Dividers between adjacent seas (white dashed straits), coast-to-coast.
    (def.seaDivisions || []).forEach(b => {
      if (!b.points) return;
      const ln = svg('polyline', {
        points: b.points, fill: 'none', stroke: 'rgba(235,242,255,.92)',
        'stroke-width': 5, 'stroke-linecap': 'round', 'stroke-dasharray': '4 7',
      }, seaG);
      if (b.between) svg('title', {}, ln).textContent = `${b.between[0]} | ${b.between[1]}`;
    });
    // 1c) Islands — land over the water AND over the dividers, so a line that
    //     crosses an island is visually interrupted there.
    (def.islands || []).forEach(is => {
      if (!is.points) return;
      svg('polygon', { points: is.points, fill: PAGE_BG, stroke: COAST_STROKE, 'stroke-width': 2, 'stroke-linejoin': 'round' }, seaG);
    });
    // 1d) Sea name labels.
    (def.seas || []).forEach(s => {
      if (!s.label) return;
      const t = svg('text', {
        x: s.label[0], y: s.label[1], 'text-anchor': 'middle',
        fill: 'rgba(150,190,230,.85)', 'font-size': 16, 'font-style': 'italic', 'font-weight': 600,
      }, seaG);
      t.textContent = s.name;
    });

    // 1e) HRE stem-duchy / kingdom regions: a tinted background per group.
    const regionG = svg('g', { class: 'pip-regions' }, root);
    (def.regions || []).forEach(rg => {
      if (!rg.points) return;
      const poly = svg('polygon', {
        points: rg.points, fill: rg.color, 'fill-opacity': 0.14,
        stroke: rg.color, 'stroke-opacity': 0.5, 'stroke-width': 2, 'stroke-linejoin': 'round',
      }, regionG);
      svg('title', {}, poly).textContent = rg.name;
      if (rg.label) {
        const t = svg('text', {
          x: rg.label[0], y: rg.label[1], 'text-anchor': 'middle', fill: rg.color,
          'fill-opacity': 0.85, 'font-size': 17, 'font-weight': 700, 'letter-spacing': 2,
        }, regionG);
        t.textContent = rg.name.toUpperCase();
      }
    });

    // 2) Edges (under cities). Dashed = pass.
    const edgeG = svg('g', { class: 'pip-edges' }, root);
    (def.edges || []).forEach(e => {
      const a = byId[e.from], b = byId[e.to];
      if (!a || !b) return;
      const isPass = e.type === 'pass';
      const stroke = isPass ? '#caa45a' : '#6b7280';
      const sw = isPass ? 3 : 3.5;
      let ln;
      if (e.via && e.via.length) {
        // route through waypoints (used to keep land links off the sea)
        const pts = [[a.x, a.y], ...e.via, [b.x, b.y]].map(p => `${p[0]},${p[1]}`).join(' ');
        ln = svg('polyline', { points: pts, fill: 'none', stroke, 'stroke-width': sw, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, edgeG);
      } else {
        ln = svg('line', { x1: a.x, y1: a.y, x2: b.x, y2: b.y, stroke, 'stroke-width': sw, 'stroke-linecap': 'round' }, edgeG);
      }
      if (isPass) ln.setAttribute('stroke-dasharray', '9 7');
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

    // 4) "Spend N CP to cross" double-headed arrows between seas (topmost).
    const cpG = svg('g', { class: 'pip-cp' }, root);
    (def.cpArrows || []).forEach(ar => {
      const pts = ar.points;
      if (!pts || pts.length < 2) return;
      const col = '#e8c14f';
      svg('polyline', { points: pts.map(p => p.join(',')).join(' '), fill: 'none', stroke: col,
        'stroke-width': 6, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: 0.92 }, cpG);
      [[pts[0], pts[1]], [pts[pts.length - 1], pts[pts.length - 2]]].forEach(([tip, from]) => {
        const dx = tip[0] - from[0], dy = tip[1] - from[1], L = Math.hypot(dx, dy) || 1;
        const ux = dx / L, uy = dy / L, s = 22, w = 13;
        const b1 = `${tip[0] - ux * s - uy * w},${tip[1] - uy * s + ux * w}`;
        const b2 = `${tip[0] - ux * s + uy * w},${tip[1] - uy * s - ux * w}`;
        svg('polygon', { points: `${tip[0]},${tip[1]} ${b1} ${b2}`, fill: col }, cpG);
      });
      const mid = pts[Math.floor(pts.length / 2)];
      svg('rect', { x: mid[0] - 32, y: mid[1] - 16, width: 64, height: 32, rx: 6, fill: '#15100a', stroke: col, 'stroke-width': 2 }, cpG);
      const t = svg('text', { x: mid[0], y: mid[1] + 7, 'text-anchor': 'middle', fill: col, 'font-size': 19, 'font-weight': 800 }, cpG);
      t.textContent = ar.label;
    });

    const ctrl = _enablePanZoom(root, vb);
    _activeCleanup = ctrl.cleanup;
    _addZoomControls(container, root, ctrl);
    return {
      root,
      setMarkers: (list) => drawMarkers(list),
      showMarkers: (show) => { markersG.style.display = show ? '' : 'none'; },
      focusCity: (id) => { const c = byId[id]; if (c) ctrl.centerOn(c.x, c.y); },
      cityById: (id) => byId[id],
    };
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
