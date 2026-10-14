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
  const LAND      = '#e6d9b3';
  const SEA       = '#6f9cc4';
  const SHELF     = '#a9cae4';
  const COAST     = '#24323f';
  const INK       = '#1d1710';
  const ROAD      = '#241c13';
  const PASS      = '#7a2618';
  const HALO      = '#f6efdc';
  const RIVER     = '#4f80ad';
  const GOLD      = '#9a6a12';
  const SERIF     = "'EB Garamond', Garamond, Georgia, serif";
  const SANS      = "'Source Sans 3', 'Source Sans Pro', system-ui, sans-serif";
  const TEX_LAND  = '/castle/static/img/pip-land.webp';
  const TEX_SEA   = '/castle/static/img/pip-sea.webp';

  // ── Geography (lon, lat), projected like the cities: x=(lon-20)*82, y=(44-lat)*110
  const proj = ([lon, lat]) => [(lon - 20) * 82, (44 - lat) * 110];
  const RIVERS = [
    [[8.5,48.0],[9.9,48.4],[11.4,48.75],[12.1,49.0],[13.4,48.57],[14.3,48.3],[16.37,48.2],[17.1,48.1],[18.8,47.8],[19.05,47.5],[18.9,46.4],[18.9,45.9],[20.3,45.2],[21.4,44.75],[22.6,44.6],[23.4,43.8],[24.9,43.65],[26.0,43.85],[27.6,44.1],[28.0,44.9],[28.3,45.4],[29.5,45.25],[29.7,45.2]], // Danube
    [[9.6,47.55],[8.6,47.6],[7.6,47.57],[7.75,48.6],[8.45,49.5],[8.27,50.0],[7.6,50.35],[7.0,50.95],[6.6,51.5],[6.1,51.85],[5.0,51.9],[4.1,51.95]], // Rhine
    [[6.6,46.4],[6.1,46.2],[5.7,45.95],[4.83,45.76],[4.82,45.0],[4.75,44.2],[4.65,43.6]], // Rhône
    [[7.2,44.9],[7.7,45.05],[8.6,45.1],[9.7,45.1],[10.8,45.0],[11.8,44.95],[12.5,44.95]], // Po
    [[4.1,48.3],[3.2,48.4],[2.4,48.8],[1.6,49.1],[0.9,49.35],[0.1,49.45]], // Seine
    [[4.0,46.0],[3.1,46.9],[2.4,47.3],[1.5,47.5],[0.7,47.4],[-0.5,47.4],[-2.1,47.25]], // Loire
    [[-1.9,51.7],[-1.2,51.6],[-0.3,51.45],[0.7,51.5]], // Thames
    [[15.5,50.4],[14.4,50.6],[13.7,51.05],[12.6,51.85],[11.6,52.2],[11.0,53.0],[10.0,53.55],[8.9,53.9]], // Elbe
    [[17.7,49.85],[17.9,50.7],[17.0,51.1],[16.0,51.8],[14.6,52.4],[14.4,53.1],[14.3,53.75]], // Oder
    [[19.0,49.8],[19.9,50.05],[21.6,50.7],[21.4,51.6],[21.0,52.25],[19.1,52.9],[18.6,53.4],[18.8,54.35]], // Vistula
    [[30.8,51.6],[30.5,50.45],[31.5,49.6],[33.5,49.0],[35.0,48.45],[35.1,47.8],[34.4,47.4],[33.5,46.8],[32.6,46.6],[31.9,46.6]], // Dnieper
    [[23.5,49.4],[25.0,49.0],[26.5,48.5],[28.0,48.0],[29.0,47.3],[29.8,46.6],[30.2,46.2]], // Dniester
    [[24.0,42.2],[24.75,42.15],[25.6,41.95],[26.55,41.7],[26.3,41.2],[26.05,40.75]], // Hebrus
    [[21.4,41.9],[21.9,41.4],[22.6,40.6]], // Axios
    [[12.2,43.0],[12.4,42.4],[12.48,41.9],[12.25,41.72]], // Tiber
    [[31.25,29.6],[31.25,30.05],[31.1,30.5],[30.6,31.0],[30.4,31.47]], // Nile, Rosetta branch
    [[31.1,30.5],[31.4,31.0],[31.8,31.47]], // Nile, Damietta branch
    [[38.8,39.6],[38.5,38.4],[38.0,37.0],[38.3,36.3],[39.0,35.95],[40.1,35.3],[41.0,34.45],[42.0,34.3],[43.3,33.4],[44.3,32.5]], // Euphrates
    [[40.2,38.0],[41.0,37.5],[42.2,37.3],[43.1,36.35],[43.6,35.2],[44.4,33.3]], // Tigris
    [[-3.6,42.9],[-2.5,42.5],[-1.3,41.9],[0.0,41.4],[0.6,41.0],[0.85,40.7]], // Ebro
  ];
  const RANGES = [
    { snow: true, pts: [[5.8,44.2],[6.6,45.0],[7.0,45.8],[7.9,46.0],[8.7,46.5],[9.8,46.5],[10.8,46.8],[12.0,46.9],[13.0,47.1],[14.5,47.3],[15.8,47.6]] }, // Alps
    { snow: true, pts: [[-1.6,43.1],[-0.6,42.85],[0.6,42.7],[1.6,42.55],[2.8,42.45]] }, // Pyrenees
    { pts: [[8.8,44.5],[10.0,44.3],[11.2,44.0],[12.2,43.6],[13.0,42.9],[13.8,42.2],[14.6,41.5],[15.4,40.9],[16.0,40.2],[16.2,39.3]] }, // Apennines
    { pts: [[17.5,48.9],[19.0,49.4],[20.5,49.3],[22.0,49.0],[23.5,48.3],[24.8,47.7],[25.6,46.8],[25.9,45.9],[25.0,45.5],[23.5,45.4],[22.5,45.2]] }, // Carpathians
    { pts: [[14.5,45.6],[15.6,45.0],[16.6,44.3],[17.6,43.7],[18.6,43.1],[19.6,42.6],[20.3,42.0]] }, // Dinarides
    { pts: [[22.6,43.3],[23.8,43.0],[25.0,42.85],[26.2,42.75],[27.3,42.7]] }, // Haemus
    { pts: [[23.5,41.8],[24.5,41.6],[25.5,41.5]] }, // Rhodope
    { pts: [[20.8,40.4],[21.2,39.6],[21.6,38.9]] }, // Pindus
    { pts: [[29.5,37.0],[31.0,37.0],[32.5,36.9],[34.0,37.2],[35.5,37.6],[37.0,38.0],[38.5,38.3]] }, // Taurus
    { pts: [[32.5,41.2],[34.5,40.9],[36.5,40.6],[38.5,40.5],[40.5,40.7],[41.8,41.0]] }, // Pontic
    { snow: true, pts: [[37.5,44.6],[39.5,43.8],[41.0,43.3],[42.5,42.9],[44.0,42.6]] }, // Caucasus
    { pts: [[35.8,33.6],[36.1,34.2],[36.4,34.7]] }, // Lebanon
    { pts: [[12.5,50.3],[13.8,50.7],[15.0,50.8],[16.4,50.4],[17.0,50.0]] }, // Ore & Sudetes
    { pts: [[12.4,49.6],[13.4,48.9],[14.4,48.6]] }, // Bohemian Forest
    { pts: [[7.0,47.9],[7.2,48.4],[7.3,48.9]] }, // Vosges
    { pts: [[5.8,46.3],[6.5,46.8],[7.3,47.3]] }, // Jura
    { pts: [[41.5,40.0],[43.0,39.7],[44.2,39.6]] }, // Armenian highlands
  ];

  function svg(tag, attrs, parent) {
    const n = document.createElementNS(SVGNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
  }

  // Deterministic jitter, so the board looks the same every time.
  function _rng(seed) { let s = seed >>> 0; return () => ((s = (s * 1664525 + 1013904223) >>> 0) / 4294967296); }

  // --- polygon geometry ---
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
  function _inPoly(p, poly) {
    let inside = false;
    for (let i = 0, j = poly.length - 1; i < poly.length; j = i++) {
      const a = poly[i], b = poly[j];
      if (((a.y > p.y) !== (b.y > p.y)) && (p.x < (b.x - a.x) * (p.y - a.y) / (b.y - a.y) + a.x)) inside = !inside;
    }
    return inside;
  }
  function _segDist(p, a, b) { const c = _closestOnSeg(p, a, b); return Math.hypot(p.x - c.x, p.y - c.y); }

  // Smooth a polyline into a cubic path (Catmull–Rom).
  function _smoothPath(pts) {
    if (pts.length < 3) return 'M ' + pts.map(p => p.join(' ')).join(' L ');
    let d = `M ${pts[0][0]} ${pts[0][1]}`;
    for (let i = 0; i < pts.length - 1; i++) {
      const p0 = pts[i - 1] || pts[i], p1 = pts[i], p2 = pts[i + 1], p3 = pts[i + 2] || p2;
      const c1 = [p1[0] + (p2[0] - p0[0]) / 6, p1[1] + (p2[1] - p0[1]) / 6];
      const c2 = [p2[0] - (p3[0] - p1[0]) / 6, p2[1] - (p3[1] - p1[1]) / 6];
      d += ` C ${c1[0].toFixed(1)} ${c1[1].toFixed(1)} ${c2[0].toFixed(1)} ${c2[1].toFixed(1)} ${p2[0].toFixed(1)} ${p2[1].toFixed(1)}`;
    }
    return d;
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
    const waterPolys = (def.waters || []).filter(w => w.points).map(w => _parsePoly(w.points));
    const islandPolys = (def.islands || []).filter(w => w.points).map(w => _parsePoly(w.points));
    const onWater = (p) => waterPolys.some(w => _inPoly(p, w)) && !islandPolys.some(w => _inPoly(p, w));

    // ── definitions: textures, gradients, masks ──────────────────────────────
    const defs = svg('defs', {}, root);
    const landPat = svg('pattern', { id: 'pip-tex-land', width: 640, height: 640, patternUnits: 'userSpaceOnUse' }, defs);
    svg('image', { href: TEX_LAND, width: 640, height: 640, preserveAspectRatio: 'none' }, landPat);
    const seaPat = svg('pattern', { id: 'pip-tex-sea', width: 900, height: 900, patternUnits: 'userSpaceOnUse' }, defs);
    svg('image', { href: TEX_SEA, width: 900, height: 900, preserveAspectRatio: 'none' }, seaPat);
    const wp = svg('pattern', { id: 'pip-waves', width: 72, height: 40, patternUnits: 'userSpaceOnUse' }, defs);
    const wv = { fill: 'none', stroke: '#e8f1f8', 'stroke-width': 1.4, 'stroke-linecap': 'round', opacity: 0.22 };
    svg('path', { ...wv, d: 'M 4 14 q 7 -7 14 0 q 7 7 14 0' }, wp);
    svg('path', { ...wv, d: 'M 40 34 q 7 -7 14 0 q 7 7 14 0' }, wp);
    const vig = svg('radialGradient', { id: 'pip-vignette', cx: '50%', cy: '50%', r: '72%' }, defs);
    svg('stop', { offset: '62%', 'stop-color': '#3a2608', 'stop-opacity': 0 }, vig);
    svg('stop', { offset: '100%', 'stop-color': '#3a2608', 'stop-opacity': 0.28 }, vig);
    const landMask = svg('mask', { id: 'pip-land-mask', maskUnits: 'userSpaceOnUse', x: vx - vw, y: vy - vh, width: vw * 3, height: vh * 3 }, defs);
    svg('rect', { x: vx - vw, y: vy - vh, width: vw * 3, height: vh * 3, fill: '#fff' }, landMask);
    (def.waters || []).forEach(w => { if (w.points) svg('polygon', { points: w.points, fill: '#000' }, landMask); });
    (def.islands || []).forEach(w => { if (w.points) svg('polygon', { points: w.points, fill: '#fff' }, landMask); });
    const waterClip = svg('clipPath', { id: 'pip-water-clip' }, defs);
    (def.waters || []).forEach(w => { if (w.points) svg('polygon', { points: w.points }, waterClip); });

    // ── 0) the land: painted texture, political wash, vignette ───────────────
    const landG = svg('g', { class: 'pip-land', 'pointer-events': 'none' }, root);
    svg('rect', { x: vx, y: vy, width: vw, height: vh, fill: LAND }, landG);
    svg('rect', { x: vx, y: vy, width: vw, height: vh, fill: 'url(#pip-tex-land)' }, landG);
    // Each power's printed home territory, washed in its colour like a painted
    // board: soft discs around every city, kept to the land.
    const washG = svg('g', { mask: 'url(#pip-land-mask)', opacity: 0.42 }, landG);
    const gradFor = {};
    const washGrad = (key) => {
      if (gradFor[key]) return gradFor[key];
      const col = def.powers[key] || DEFAULT_POWER_COLOR;
      const id = `pip-wash-${key}`;
      const gr = svg('radialGradient', { id }, defs);
      svg('stop', { offset: '0%', 'stop-color': col, 'stop-opacity': 0.75 }, gr);
      svg('stop', { offset: '55%', 'stop-color': col, 'stop-opacity': 0.42 }, gr);
      svg('stop', { offset: '100%', 'stop-color': col, 'stop-opacity': 0 }, gr);
      return (gradFor[key] = id);
    };
    (def.cities || []).forEach(c => {
      if (HOLDING_BOXES[c.id] || (c.shape === 'region')) return;
      const keys = (c.colors || []).filter(k => k !== 'grey');
      keys.forEach((k, i) => {
        svg('circle', { cx: c.x + (keys.length > 1 ? (i ? 22 : -22) : 0), cy: c.y, r: keys.length > 1 ? 130 : 150, fill: `url(#${washGrad(k)})`, opacity: keys.length > 1 ? 0.7 : 1 }, washG);
      });
    });

    // ── 1) relief: rivers, then mountain ranges and mountain passes ──────────
    const reliefG = svg('g', { class: 'pip-relief', 'pointer-events': 'none' }, root);
    RIVERS.forEach(rv => {
      const d = _smoothPath(rv.map(proj));
      svg('path', { d, fill: 'none', stroke: '#eef4f8', 'stroke-width': 7, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', opacity: 0.55 }, reliefG);
      svg('path', { d, fill: 'none', stroke: RIVER, 'stroke-width': 3.4, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, reliefG);
    });
    const cityPts = (def.cities || []).map(c => ({ x: c.x, y: c.y }));
    const edgeSegs = [];
    (def.edges || []).forEach(e => {
      const a = byId[e.from], b = byId[e.to]; if (!a || !b) return;
      const pts = [[a.x, a.y], ...(e.via || []), [b.x, b.y]];
      for (let i = 0; i < pts.length - 1; i++) edgeSegs.push([{ x: pts[i][0], y: pts[i][1] }, { x: pts[i + 1][0], y: pts[i + 1][1] }]);
    });
    const peaks = [];
    const clearOf = (p, cityGap, edgeGap) =>
      !cityPts.some(c => Math.hypot(c.x - p.x, c.y - p.y) < cityGap) &&
      !edgeSegs.some(([a, b]) => _segDist(p, a, b) < edgeGap) &&
      !peaks.some(q => Math.hypot(q.x - p.x, q.y - p.y) < 11) &&
      !onWater(p);
    const rnd = _rng(1053);
    // Each range is laid as a chain: a spine of tall peaks with a lower,
    // staggered row on either side, so it reads as a ridge, not a scatter.
    RANGES.forEach(rg => {
      const pts = rg.pts.map(proj);
      for (let i = 0; i < pts.length - 1; i++) {
        const [x1, y1] = pts[i], [x2, y2] = pts[i + 1];
        const L = Math.hypot(x2 - x1, y2 - y1), n = Math.max(1, Math.round(L / 19));
        const nx = -(y2 - y1) / L, ny = (x2 - x1) / L;
        for (let k = 0; k < n; k++) {
          [[0, 1], [-15, 0.72], [15, 0.72]].forEach(([band, scale], bi) => {
            if (bi && rnd() < 0.35) return;
            const t = (k + (bi ? 0.5 : 0) + (rnd() - 0.5) * 0.5) / n, off = band + (rnd() - 0.5) * 8;
            const p = { x: x1 + (x2 - x1) * t + nx * off, y: y1 + (y2 - y1) * t + ny * off, s: (26 + rnd() * 16) * scale, snow: !!rg.snow && !bi };
            if (clearOf(p, 40, 12)) peaks.push(p);
          });
        }
      }
    });
    // Painted peaks, back to front: a lit western face, a shaded eastern
    // face with a ridge line, a snow cap on the high ranges.
    peaks.sort((a, b) => a.y - b.y).forEach(p => {
      const s = p.s, w = s * 0.82, k = (s % 7) / 7;   // slight asymmetry per peak
      const tx = (k - 0.5) * w * 0.35;
      const g = svg('g', { transform: `translate(${p.x.toFixed(1)},${p.y.toFixed(1)})` }, reliefG);
      svg('ellipse', { cx: w * 0.25, cy: 1.5, rx: w * 1.2, ry: s * 0.14, fill: 'rgba(70,50,20,.22)' }, g);
      svg('polygon', { points: `${-w},0 ${tx},${-s} ${tx * 0.4 + w * 0.12},0`, fill: '#e3d3a8' }, g);
      svg('polygon', { points: `${tx},${-s} ${w},0 ${tx * 0.4 + w * 0.12},0`, fill: '#a3845a' }, g);
      svg('path', { d: `M ${tx} ${-s} L ${tx * 0.4 + w * 0.12} 0`, stroke: 'rgba(92,69,39,.55)', 'stroke-width': 0.9, fill: 'none' }, g);
      if (p.snow) svg('polygon', { points: `${tx - w * 0.3},${-s * 0.66} ${tx},${-s} ${tx + w * 0.3},${-s * 0.66} ${tx + w * 0.08},${-s * 0.58} ${tx - w * 0.1},${-s * 0.7}`, fill: '#fbf8f0' }, g);
      svg('polyline', { points: `${-w},0 ${tx},${-s} ${w},0`, fill: 'none', stroke: '#5c4527', 'stroke-width': 1.2, 'stroke-linejoin': 'round' }, g);
    });

    // ── 2) the sea ───────────────────────────────────────────────────────────
    const seaG = svg('g', { class: 'pip-seas' }, root);
    (def.waters || []).forEach(w => {
      if (!w.points) return;
      const poly = svg('polygon', { points: w.points, fill: SEA, stroke: 'none' }, seaG);
      svg('title', {}, poly).textContent = w.id;
    });
    const seaPaint = svg('g', { 'clip-path': 'url(#pip-water-clip)', 'pointer-events': 'none' }, seaG);
    svg('rect', { x: vx - vw, y: vy - vh, width: vw * 3, height: vh * 3, fill: 'url(#pip-tex-sea)', opacity: 0.85 }, seaPaint);
    svg('rect', { x: vx - vw, y: vy - vh, width: vw * 3, height: vh * 3, fill: 'url(#pip-waves)' }, seaPaint);
    // Continental shelf: a lit band along every shore, then engraved ripples
    const coasts = [...(def.waters || []), ...(def.islands || [])].filter(x => x.points);
    coasts.forEach(c => svg('polygon', { points: c.points, fill: 'none', stroke: SHELF, 'stroke-width': 64, opacity: 0.35, 'stroke-linejoin': 'round' }, seaPaint));
    coasts.forEach(c => svg('polygon', { points: c.points, fill: 'none', stroke: SHELF, 'stroke-width': 30, opacity: 0.45, 'stroke-linejoin': 'round' }, seaPaint));
    [[52, 0.35], [36, 0.45], [20, 0.6]].forEach(([w, op]) => {
      coasts.forEach(c => svg('polygon', { points: c.points, fill: 'none', stroke: '#f2f7fb', 'stroke-width': w, opacity: op * 0.5, 'stroke-linejoin': 'round', 'stroke-dasharray': '1 0' }, seaPaint));
      coasts.forEach(c => svg('polygon', { points: c.points, fill: 'none', stroke: 'rgba(140,182,214,.0)', 'stroke-width': w - 3, 'stroke-linejoin': 'round' }, seaPaint));
    });
    // Coastline: dark ink with a pale surf line just inside the water
    coasts.forEach(c => svg('polygon', { points: c.points, fill: 'none', stroke: '#eaf3f9', 'stroke-width': 7, opacity: 0.85, 'stroke-linejoin': 'round' }, seaPaint));
    (def.waters || []).forEach(w => {
      if (w.points) svg('polygon', { points: w.points, fill: 'none', stroke: COAST, 'stroke-width': 2.8, 'stroke-linejoin': 'round', 'pointer-events': 'none' }, seaG);
    });
    // 2b) Dividers between adjacent seas (white dashed), coast-to-coast.
    (def.seaDivisions || []).forEach(b => {
      if (!b.points) return;
      const ln = svg('polyline', {
        points: b.points, fill: 'none', stroke: 'rgba(255,255,255,.85)',
        'stroke-width': 3.6, 'stroke-linecap': 'round', 'stroke-dasharray': '14 9',
      }, seaG);
      if (b.between) svg('title', {}, ln).textContent = `${b.between[0]} | ${b.between[1]}`;
    });
    // 2c) Islands — land over the water AND over the dividers.
    (def.islands || []).forEach(is => {
      if (!is.points) return;
      svg('polygon', { points: is.points, fill: 'url(#pip-tex-land)', stroke: COAST, 'stroke-width': 2.4, 'stroke-linejoin': 'round' }, seaG);
    });
    // Islands carry their owners' wash too
    const islWash = svg('g', { 'pointer-events': 'none', opacity: 0.42 }, seaG);
    const islClip = svg('clipPath', { id: 'pip-island-clip' }, defs);
    (def.islands || []).forEach(is => { if (is.points) svg('polygon', { points: is.points }, islClip); });
    islWash.setAttribute('clip-path', 'url(#pip-island-clip)');
    washG.querySelectorAll('circle').forEach(c => islWash.appendChild(c.cloneNode()));
    // 2d) Sea names: spaced white capitals, the board's sea lettering.
    (def.seas || []).forEach(s => {
      if (!s.label) return;
      const t = svg('text', {
        x: s.label[0], y: s.label[1], 'text-anchor': 'middle',
        fill: '#ffffff', 'fill-opacity': 0.92, stroke: 'rgba(36,71,107,.55)', 'stroke-width': 3, 'paint-order': 'stroke',
        'font-family': SERIF, 'font-size': 27, 'font-style': 'italic', 'font-weight': 500, 'letter-spacing': 5,
        'pointer-events': 'none',
      }, seaG);
      t.textContent = s.name.toUpperCase();
    });

    // ── 3) HRE stem-duchy / kingdom regions ──────────────────────────────────
    const regionG = svg('g', { class: 'pip-regions' }, root);
    (def.regions || []).forEach(rg => {
      if (!rg.points) return;
      const poly = svg('polygon', {
        points: rg.points, fill: rg.color, 'fill-opacity': 0.07,
        stroke: _shade(rg.color, 0.7), 'stroke-opacity': 0.9, 'stroke-width': 3, 'stroke-dasharray': '12 5 3 5', 'stroke-linejoin': 'round',
      }, regionG);
      svg('title', {}, poly).textContent = rg.name;
      if (rg.label) {
        const t = svg('text', {
          x: rg.label[0], y: rg.label[1], 'text-anchor': 'middle', fill: _shade(rg.color, 0.45),
          stroke: HALO, 'stroke-width': 5, 'paint-order': 'stroke', 'stroke-linejoin': 'round',
          'font-family': SERIF, 'font-size': 24, 'font-weight': 600, 'letter-spacing': 6,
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

    // 6) The board's furniture: vignette, compass rose, cartouche, frame.
    const furn = svg('g', { class: 'pip-furniture', 'pointer-events': 'none' }, root);
    svg('rect', { x: vx, y: vy, width: vw, height: vh, fill: 'url(#pip-vignette)' }, furn);
    _drawCompassRose(furn, vx + vw * 0.085, vy + vh * 0.835, 150);
    _drawCartouche(furn, vx + vw * 0.79, vy + vh * 0.085);
    _drawFrame(furn, vx, vy, vw, vh);
    // Markers stay above the furniture
    root.appendChild(markersG);

    // Re-fit the name banners once the board's typefaces are in
    _banners.forEach(_fitBanner);
    if (document.fonts && document.fonts.ready) document.fonts.ready.then(() => _banners.forEach(_fitBanner));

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
