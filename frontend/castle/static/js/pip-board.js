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
    turn_track:    { label: 'Turn Track',     w: 250, h: 120, band: '#24507a', cols: 5, dx: 46, dy: 40, mx: 92, my: 24 },
  };

  // ── Palette ────────────────────────────────────────────────────────────────
  const INK       = '#1d1710';
  const HALO      = '#f6efdc';
  const GOLD      = '#9a6a12';
  const SERIF     = "'EB Garamond', Garamond, Georgia, serif";
  const SANS      = "'Source Sans 3', 'Source Sans Pro', system-ui, sans-serif";
  const CAPS      = "'Cinzel', 'EB Garamond', Georgia, serif";
  const proj = ([lon, lat]) => [(lon - 20) * 82, (44 - lat) * 110];
  // The lands outside the Empire, in the Latin of the eleventh century:
  // [name, lon, lat, font size, rotation]
  const LANDS = [
    ['FRANCIA', 1.0, 45.3, 40], ['HISPANIA', -4.0, 40.3, 40], ['ANGLIA', -2.1, 52.98, 22],
    ['SCOTIA', -4.2, 56.7, 22], ['HIBERNIA', -7.2, 53.3, 22], ['DANIA', 9.15, 56.3, 22, -75],
    ['POLONIA', 19.4, 51.25, 34], ['HUNGARIA', 21.2, 46.35, 30], ['RUSSIA', 28.5, 54.0, 40],
    ['BULGARIA', 23.9, 44.0, 24], ['SYRIA', 38.6, 34.6, 28, -70], ['AEGYPTUS', 27.2, 29.75, 30],
    ['LIBYA', 17.5, 30.1, 34], ['AFRICA', 4.5, 33.0, 40], ['MAURETANIA', -4.5, 33.2, 30],
  ];
  const MAP_IMG    = '/castle/static/img/pip-board.webp?v=4';
  const MAP_IMG_SM = '/castle/static/img/pip-board-sm.webp?v=4';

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
  // Geometry for a shape centered at (0,0). Returns { make, cover } where make
  // builds the outline element (also reused as a clip path) and cover is the
  // half-extent used to size the dual-color clip rects.
  // Banner behind a city name: estimated now, re-fitted once the fonts load.
  const _banners = [];
  // Spaces, ports and counters are drawn at this multiple of their base size
  // (the board JSON's symbolScale): the print board sets it so a space and a
  // counter come out at their physical size.
  let SYM = 1;
  function _fitBanner(b) {
    try {
      const bb = b.text.getBBox();
      if (!bb.width) return;
      b.rect.setAttribute('x', bb.x - 6); b.rect.setAttribute('y', bb.y - 1.5);
      b.rect.setAttribute('width', bb.width + 12); b.rect.setAttribute('height', bb.height + 3);
    } catch (_) { /* not laid out yet */ }
  }

  // Enamel and gold, as on an Ottonian book cover: each power's colour is a
  // field of enamel with a light catching its upper left, set in gilt.
  const _GILT = '#c79a3a', _GILT_D = '#7a5418', _GILT_L = '#f2d98e', _PEARL = '#f7ecd0';
  function _mix(hex, k, to) {
    const c = (hex || '#888888').replace('#', ''), t = to.replace('#', '');
    const ch = i => Math.round(parseInt(c.slice(i, i + 2), 16) * (1 - k) + parseInt(t.slice(i, i + 2), 16) * k).toString(16).padStart(2, '0');
    return `#${ch(0)}${ch(2)}${ch(4)}`;
  }
  function _defsOf(g) {
    const root = g.ownerSVGElement || g;
    if (!root._pipDefs) { root._pipDefs = svg('defs', {}, root); root._pipGrads = {}; }
    return root;
  }
  function _enamel(g, hex) {
    const root = _defsOf(g), key = 'e' + hex.replace('#', '');
    if (!root._pipGrads[key]) {
      const gr = svg('radialGradient', { id: `pip-enamel-${key}`, cx: '38%', cy: '32%', r: '75%' }, root._pipDefs);
      svg('stop', { offset: '0%', 'stop-color': _mix(hex, 0.45, '#ffffff') }, gr);
      svg('stop', { offset: '45%', 'stop-color': hex }, gr);
      svg('stop', { offset: '100%', 'stop-color': _mix(hex, 0.38, '#1d1206') }, gr);
      root._pipGrads[key] = `url(#pip-enamel-${key})`;
    }
    return root._pipGrads[key];
  }
  function _gilt(g) {
    const root = _defsOf(g);
    if (!root._pipGrads.gilt) {
      const gr = svg('linearGradient', { id: 'pip-gilt', x1: '0', y1: '0', x2: '1', y2: '1' }, root._pipDefs);
      svg('stop', { offset: '0%', 'stop-color': _GILT_L }, gr);
      svg('stop', { offset: '50%', 'stop-color': _GILT }, gr);
      svg('stop', { offset: '100%', 'stop-color': _GILT_D }, gr);
      root._pipGrads.gilt = 'url(#pip-gilt)';
    }
    return root._pipGrads.gilt;
  }
  // lift a dark colour until it reads on a near-black banner
  function _legible(hex) {
    const c = hex.replace('#', '');
    const lum = 0.299 * parseInt(c.slice(0, 2), 16) + 0.587 * parseInt(c.slice(2, 4), 16) + 0.114 * parseInt(c.slice(4, 6), 16);
    return lum >= 150 ? hex : _mix(hex, Math.min(0.6, (150 - lum) / 190 + 0.12), '#ffffff');
  }
  function _pearls(pts, r) {
    return pts.map(([x, y]) => `M ${(x - r).toFixed(1)} ${y.toFixed(1)} a ${r} ${r} 0 1 0 ${2 * r} 0 a ${r} ${r} 0 1 0 ${-2 * r} 0`).join(' ');
  }

  function renderCity(g, city, def) {
    const r = 22;
    const box = HOLDING_BOXES[city.id];
    if (box) {
      // A vellum panel with a gilt rule and a coloured title band.
      const node = svg('g', { class: 'pip-city', transform: `translate(${city.x},${city.y}) scale(${SYM})` }, g);
      node.dataset.cityId = city.id;
      const w = box.w, h = box.h;
      svg('rect', { x: -w / 2 + 5, y: -h / 2 + 6, width: w, height: h, rx: 3, fill: 'rgba(30,18,6,.35)' }, node);
      svg('rect', { x: -w / 2, y: -h / 2, width: w, height: h, rx: 3, fill: '#f1e3c0', stroke: '#2a1a0e', 'stroke-width': 3 }, node);
      svg('rect', { x: -w / 2 + 5, y: -h / 2 + 5, width: w - 10, height: h - 10, rx: 2, fill: 'none', stroke: _GILT, 'stroke-width': 1.6 }, node);
      svg('rect', { x: -w / 2, y: -h / 2, width: w, height: 34, rx: 3, fill: box.band, stroke: '#2a1a0e', 'stroke-width': 3 }, node);
      svg('text', { x: 0, y: -h / 2 + 23, 'text-anchor': 'middle', fill: '#f6e7bf',
        'font-family': CAPS, 'font-size': 17, 'font-weight': 700, 'letter-spacing': 3 }, node).textContent = box.label.toUpperCase();
      return node;
    }
    const shape = city.shape || 'space';
    const isRegion = shape === 'region';
    const colors = (city.colors && city.colors.length ? city.colors : ['grey'])
      .map(c => def.powers[c] || DEFAULT_POWER_COLOR);

    const node = svg('g', { class: 'pip-city', transform: `translate(${city.x},${city.y})` }, g);
    node.dataset.cityId = city.id;
    const body = SYM === 1 ? node : svg('g', { transform: `scale(${SYM})` }, node);
    const gilt = _gilt(g);

    // The piece's outline at a given inset, and where its pearls sit.
    let outline, cover, pearls = [], pr = 1.7;
    if (isRegion) {
      const w = 132, h = 66;
      outline = (k) => svg('rect', { x: -w / 2 + k, y: -h / 2 + k, width: w - 2 * k, height: h - 2 * k, rx: Math.max(2, 8 - k) });
      cover = w / 2;
      pearls = [[-w / 2 + 4, -h / 2 + 4], [w / 2 - 4, -h / 2 + 4], [w / 2 - 4, h / 2 - 4], [-w / 2 + 4, h / 2 - 4]]; pr = 2.6;
    } else if (shape === 'key') {
      const S2 = r * 0.95;                            // half side: a touch larger, it is a key city
      outline = (k) => svg('rect', { x: -S2 + k, y: -S2 + k, width: 2 * (S2 - k), height: 2 * (S2 - k), rx: k ? 1 : 2.5 });
      cover = S2;
      pearls = [[-S2 + 3.4, -S2 + 3.4], [S2 - 3.4, -S2 + 3.4], [S2 - 3.4, S2 - 3.4], [-S2 + 3.4, S2 - 3.4],
                [0, -S2 + 3.4], [S2 - 3.4, 0], [0, S2 - 3.4], [-S2 + 3.4, 0]]; pr = 1.9;
    } else if (shape === 'fortress') {
      const star = (ro, ri) => {
        const pts = [];
        for (let i = 0; i < 16; i++) {
          const rad = i % 2 === 0 ? ro : ri, an = (Math.PI / 8) * i - Math.PI / 2;
          pts.push(`${(Math.cos(an) * rad).toFixed(2)},${(Math.sin(an) * rad).toFixed(2)}`);
        }
        return svg('polygon', { points: pts.join(' ') });
      };
      // two squares crossed: eight blunt bastions round a keep
      const ro = r * 1.34;
      outline = (k) => star(ro - k * 1.3, (ro - k * 1.3) * 0.765);
      cover = ro;
    } else {
      outline = (k) => svg('circle', { r: r - k });
      cover = r;
      for (let i = 0; i < 12; i++) { const an = Math.PI * i / 6; pearls.push([Math.cos(an) * (r - 2.6), Math.sin(an) * (r - 2.6)]); }
    }
    const inset = isRegion ? 6 : (shape === 'fortress' ? 5 : 5);

    // cast shadow, the gilt setting, then the enamel
    const sh = outline(0); sh.setAttribute('transform', 'translate(2.5,3.5)'); sh.setAttribute('fill', 'rgba(30,18,6,.4)'); body.appendChild(sh);
    const set = outline(0); set.setAttribute('fill', gilt); set.setAttribute('stroke', '#2a1a0e'); set.setAttribute('stroke-width', '2.2'); body.appendChild(set);
    if (colors.length === 1) {
      const f = outline(inset); f.setAttribute('fill', _enamel(g, colors[0]));
      f.setAttribute('stroke', 'rgba(40,24,8,.75)'); f.setAttribute('stroke-width', '1.2'); body.appendChild(f);
    } else {
      // two powers share it: the enamel is parted per fess, with a gilt line
      const clipId = `pipclip-${city.id}`;
      const clip = svg('clipPath', { id: clipId }, svg('defs', {}, body));
      clip.appendChild(outline(inset));
      svg('rect', { x: -cover, y: -cover, width: cover * 2, height: cover, fill: _enamel(g, colors[0]), 'clip-path': `url(#${clipId})` }, body);
      svg('rect', { x: -cover, y: 0, width: cover * 2, height: cover, fill: _enamel(g, colors[1]), 'clip-path': `url(#${clipId})` }, body);
      svg('line', { x1: -cover, y1: 0, x2: cover, y2: 0, stroke: _GILT, 'stroke-width': 2, 'clip-path': `url(#${clipId})` }, body);
      const o = outline(inset); o.setAttribute('fill', 'none'); o.setAttribute('stroke', 'rgba(40,24,8,.75)'); o.setAttribute('stroke-width', '1.2'); body.appendChild(o);
    }
    if (pearls.length) svg('path', { d: _pearls(pearls, pr), fill: _PEARL, stroke: 'rgba(60,40,10,.5)', 'stroke-width': 0.5 }, body);
    if (shape === 'fortress') _ICONS.tower(svg('g', { transform: 'scale(0.78)', opacity: 0.92 }, body), _GILT_L, '#2a1a0e');
    if (!isRegion && shape !== 'fortress') svg('ellipse', { cx: -5, cy: -7, rx: 6.5, ry: 3.6, fill: 'rgba(255,255,255,.32)', transform: 'rotate(-30 -5 -7)' }, body);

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
        class: 'pip-port', transform: `translate(${px},${py})`, stroke: '#f3e7c8',
        'stroke-width': 2.1, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round',
      }, body);
      svg('circle', { r: 13, fill: '#1f3a56', stroke: _GILT, 'stroke-width': 2 }, anc);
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
    const labelY = isRegion ? 6 * SYM : (portBelow && !portAbove ? -(r * SYM + 12) : r * SYM + 23);
    const lx = (city.labelDx != null) ? city.labelDx : 0;
    const ly = (city.labelDy != null) ? city.labelDy : labelY;
    const isCapital = !!city.capital;
    // a capital belongs to one power only: its name is written in that colour
    const capCol = def.powers[typeof city.capital === 'string' ? city.capital : (city.colors || [])[0]] || DEFAULT_POWER_COLOR;
    const fs = isRegion ? 18 : (isCapital ? 16 : 16.5);
    const anchor = city.labelAnchor || 'middle';
    const labelG = svg('g', { class: 'pip-city-name' }, node);
    let rect = null;
    if (!isRegion) {
      // City banner: a small cartouche; capitals get a dark banner in spaced capitals.
      const name = isCapital ? city.name.toUpperCase() : city.name;
      const estW = name.length * fs * (isCapital ? 0.74 : 0.5) + 12;
      const x0 = anchor === 'middle' ? lx - estW / 2 : (anchor === 'end' ? lx - estW : lx - 6);
      rect = svg('rect', { x: x0, y: ly - fs * 0.82, width: estW, height: fs * 1.18, rx: 2.5,
        fill: isCapital ? '#1f140a' : 'rgba(243,231,200,.95)', stroke: isCapital ? capCol : 'rgba(70,46,24,.7)', 'stroke-width': isCapital ? 2 : 1 }, labelG);
    }
    const label = svg('text', {
      x: lx, y: ly, 'text-anchor': anchor, class: 'pip-city-label',
      fill: isRegion ? '#ffffff' : (isCapital ? _legible(capCol) : INK),
      'font-family': isCapital ? CAPS : SERIF, 'font-size': isCapital ? 14 : fs,
      'font-weight': isCapital ? 700 : (isRegion ? 600 : 500),
    }, labelG);
    if (isRegion) { label.setAttribute('stroke', 'rgba(29,23,16,.6)'); label.setAttribute('stroke-width', 3); label.setAttribute('paint-order', 'stroke'); }
    if (isCapital) label.setAttribute('letter-spacing', 1.4);
    label.textContent = isCapital ? city.name.toUpperCase() : city.name;
    if (rect) _banners.push({ rect, text: label });
    svg('title', {}, node).textContent = isCapital ? `${city.name} (capital)` : city.name;
    return node;
  }

  // ── Counters ───────────────────────────────────────────────────────────────
  // Thick card chits in each power's enamel, with pictures in place of
  // letters: a kite shield and spear for regulars, sword and Dane axe for
  // mercenaries, a bridled horse for cavalry, a longship for squadrons.
  // Leaders are gilt medallions with their name on a ribbon; the Pope bears
  // Saint Peter's keys, the Antipope the patriarchal cross. Icons are drawn
  // in a 24-unit box centred on 0,0.
  const _ICONS = {
    // a Norman kite shield before a spear
    regular(g, c, k) {
      svg('path', { d: 'M -9 11 L 8 -10', stroke: c, 'stroke-width': 2, 'stroke-linecap': 'round' }, g);
      svg('path', { d: 'M 8 -10 l 3.5 -4 l -1 5 z', fill: c, stroke: c, 'stroke-width': 1, 'stroke-linejoin': 'round' }, g);
      svg('path', { d: 'M 0 -10 C 6 -10 7.5 -7 7.5 -3 C 7.5 4 3.5 8.5 0 12 C -3.5 8.5 -7.5 4 -7.5 -3 C -7.5 -7 -6 -10 0 -10 Z', fill: c, stroke: k, 'stroke-width': 0.9 }, g);
      svg('path', { d: 'M 0 -8 V 9 M -5.5 -4 H 5.5', stroke: k, 'stroke-width': 1.3, fill: 'none' }, g);
      svg('circle', { cx: 0, cy: -4, r: 1.8, fill: k }, g);
    },
    // a sword crossed with a Dane axe: men fighting for pay
    mercenary(g, c, k) {
      svg('path', { d: 'M -8 10 L 8 -10', stroke: c, 'stroke-width': 2.4, 'stroke-linecap': 'round' }, g);
      svg('path', { d: 'M -5.5 4 L -1.5 8 M -10 12 l 2 -2', stroke: c, 'stroke-width': 2.4, 'stroke-linecap': 'round' }, g);
      svg('path', { d: 'M 9 11 L -6 -8', stroke: c, 'stroke-width': 2, 'stroke-linecap': 'round' }, g);
      svg('path', { d: 'M -6 -8 C -11 -8 -12 -2 -10 1 L -4.5 -5.5 Z', fill: c, stroke: c, 'stroke-width': 1, 'stroke-linejoin': 'round' }, g);
    },
    // a horse's head, bridled
    cavalry(g, c, k) {
      svg('path', { d: 'M 7 11 L 6 3 C 6 -2 4.5 -6 1.5 -8.5 L 2.5 -12.5 L -0.5 -9.5 L -1.5 -12.5 L -3.5 -8.5 C -7 -7 -10 -3 -11 0.5 C -11.6 2.6 -10.4 4.4 -8.4 4.2 C -6.6 4 -5.6 2.8 -3.8 2 C -2.8 4.5 -3.2 8 -4.5 11 Z', fill: c, stroke: k, 'stroke-width': 0.8, 'stroke-linejoin': 'round' }, g);
      svg('circle', { cx: -3.4, cy: -4.2, r: 1.1, fill: k }, g);
      svg('path', { d: 'M -8.6 1.2 L -3.8 2 L 0.5 -6', stroke: k, 'stroke-width': 1, fill: 'none' }, g);
      svg('path', { d: 'M 1.5 -8.5 C 4 -5 5 -1 5 4', stroke: k, 'stroke-width': 1.6, fill: 'none', 'stroke-dasharray': '1.6 1.4' }, g);
    },
    // a swallow-tailed banner on its staff
    banner(g, c, k) {
      svg('path', { d: 'M -6 12 V -12', stroke: c, 'stroke-width': 2, 'stroke-linecap': 'round' }, g);
      svg('circle', { cx: -6, cy: -12.5, r: 1.8, fill: c }, g);
      svg('path', { d: 'M -5 -11 H 10 L 5 -5 L 10 1 H -5 Z', fill: c, stroke: k, 'stroke-width': 0.8, 'stroke-linejoin': 'round' }, g);
    },
    // a nasal helm
    helm(g, c, k) {
      svg('path', { d: 'M -9 5 C -9 -5 -4.5 -11 0 -12.5 C 4.5 -11 9 -5 9 5 Z', fill: c, stroke: k, 'stroke-width': 0.9 }, g);
      svg('rect', { x: -9.5, y: 2.5, width: 19, height: 3.6, fill: c, stroke: k, 'stroke-width': 0.9 }, g);
      svg('rect', { x: -1.3, y: 2.5, width: 2.6, height: 9, fill: c, stroke: k, 'stroke-width': 0.9 }, g);
      svg('path', { d: 'M 0 -12 V 2.5', stroke: k, 'stroke-width': 0.9 }, g);
    },
    anchor(g, c, k) {
      const a = svg('g', { stroke: c, 'stroke-width': 2.2, fill: 'none', 'stroke-linecap': 'round' }, g);
      svg('circle', { cx: 0, cy: -9, r: 2.6 }, a);
      svg('path', { d: 'M 0 -6.4 V 10 M -5.5 -3 H 5.5 M -9 3 Q -8 10 0 10.5 Q 8 10 9 3' }, a);
      svg('path', { d: 'M -9 3 l -2 2.5 M 9 3 l 2 2.5' }, a);
    },
    // the keys of Saint Peter, crossed
    keys(g, c, k) {
      const key = (rot) => {
        const kg = svg('g', { transform: `rotate(${rot})` }, g);
        svg('circle', { cx: 0, cy: 8, r: 3.6, fill: 'none', stroke: c, 'stroke-width': 2 }, kg);
        svg('path', { d: 'M 0 4.4 V -12 M 0 -12 h 4 v 2.4 h -2 v 2 h 2.4 v 2.4 h -4.4', stroke: c, 'stroke-width': 2, fill: 'none', 'stroke-linejoin': 'round' }, kg);
      };
      key(-38); key(38);
    },
    // the patriarchal cross
    cross2(g, c, k) {
      svg('path', { d: 'M -1.5 -12 h 3 v 3.5 h 4 v 2.6 h -4 v 3.4 h 6 v 2.8 h -6 V 12 h -3 V 0.3 h -6 v -2.8 h 6 v -3.4 h -4 v -2.6 h 4 Z', fill: c, stroke: k, 'stroke-width': 0.7 }, g);
    },
    flame(g, c, k) {
      svg('path', { d: 'M 0 12 C -7 12 -9 6 -7 1 C -6 -2 -3 -4 -3 -8 C 0 -6 1 -3 0.5 0 C 2 -1 3 -4 2.5 -7 C 7 -3 9 3 7 7 C 5.5 10.5 3 12 0 12 Z', fill: c, stroke: k, 'stroke-width': 0.8 }, g);
      svg('path', { d: 'M 0 11 C -3 11 -4 8 -3 5.5 C -2 3.5 0 3 0 1 C 2 3 3.5 6 2.6 8.5 C 2 10 1 11 0 11 Z', fill: k, opacity: 0.55 }, g);
    },
    // an open treasure chest, its coins spilling out
    chest(g, c, k) {
      svg('path', { d: 'M -11 -1 C -11 -9 -7 -12 0 -12 C 7 -12 11 -9 11 -1 Z', fill: c, stroke: k, 'stroke-width': 1, transform: 'rotate(-18 -11 -1)' }, g);
      svg('rect', { x: -11, y: -1, width: 22, height: 12, rx: 1.2, fill: c, stroke: k, 'stroke-width': 1 }, g);
      svg('path', { d: 'M -11 3 H 11 M -6 -1 V 11 M 6 -1 V 11', stroke: k, 'stroke-width': 1, fill: 'none' }, g);
      svg('rect', { x: -2, y: 1.5, width: 4, height: 4, rx: 0.8, fill: k }, g);
      const coin = (x, y, r) => { svg('circle', { cx: x, cy: y, r, fill: '#f0c94a', stroke: k, 'stroke-width': 0.9 }, g); svg('circle', { cx: x, cy: y, r: r * 0.45, fill: 'none', stroke: '#9a6d12', 'stroke-width': 0.6 }, g); };
      [[-5, -3, 3], [0, -4.5, 3], [5, -3, 3], [-2.5, -6.5, 2.6], [2.6, -7, 2.6], [10.5, 12, 2.6], [13, 8, 2.3]].forEach(([x, y, r]) => coin(x, y, r));
    },
    dome(g, c, k) {
      svg('path', { d: 'M -9 11 V 2 C -9 -5 -4 -8 0 -9 C 4 -8 9 -5 9 2 V 11 Z', fill: c, stroke: k, 'stroke-width': 0.9 }, g);
      svg('path', { d: 'M -3 11 V 5 C -3 3 3 3 3 5 V 11', fill: k, opacity: 0.6 }, g);
      svg('path', { d: 'M 0 -9 V -11.5', stroke: c, 'stroke-width': 1.4 }, g);
      svg('path', { d: 'M 1.6 -15.5 A 2.6 2.6 0 1 0 1.6 -11 A 2 2 0 1 1 1.6 -15.5 Z', fill: c }, g);
    },
    // the eight-pointed cross of the Amalfitan hospital of Saint John
    amalfi(g, c, k) {
      const arm = 'M 0 -1.5 L -6.2 -11 L 0 -7.4 L 6.2 -11 Z';
      [0, 90, 180, 270].forEach(r => svg('path', { d: arm, transform: `rotate(${r})`, fill: c, stroke: k, 'stroke-width': 0.6, 'stroke-linejoin': 'round' }, g));
    },
    church(g, c, k) {
      svg('path', { d: 'M -10 11 V 0 L -5 -5 L 0 0 V 11 Z M 0 11 V -2 L 4 -7 L 8 -2 V 11 Z', fill: c, stroke: k, 'stroke-width': 0.9, 'stroke-linejoin': 'round' }, g);
      svg('path', { d: 'M 4 -7 V -13 M 2 -11 H 6', stroke: c, 'stroke-width': 1.5 }, g);
      svg('path', { d: 'M -6.5 11 V 6 C -6.5 4 -3.5 4 -3.5 6 V 11 M 3 4 C 3 2.5 5 2.5 5 4 V 6.5 H 3 Z', fill: k, opacity: 0.6 }, g);
    },
    skull(g, c, k) {
      svg('path', { d: 'M 0 -11 C 7 -11 9.5 -6 9.5 -1.5 C 9.5 2.5 7 4 6 5 V 9 H -6 V 5 C -7 4 -9.5 2.5 -9.5 -1.5 C -9.5 -6 -7 -11 0 -11 Z', fill: c, stroke: k, 'stroke-width': 0.9 }, g);
      svg('circle', { cx: -3.6, cy: -1, r: 2.5, fill: k }, g); svg('circle', { cx: 3.6, cy: -1, r: 2.5, fill: k }, g);
      svg('path', { d: 'M 0 2 l -1.4 2.6 h 2.8 Z', fill: k }, g);
      svg('path', { d: 'M -3 9 V 6.5 M 0 9 V 6.5 M 3 9 V 6.5', stroke: k, 'stroke-width': 0.9 }, g);
    },
    tower(g, c, k) {
      svg('path', { d: 'M -6 9 V -3 H -7.5 V -9 H -4.5 V -6.5 H -1.5 V -9 H 1.5 V -6.5 H 4.5 V -9 H 7.5 V -3 H 6 V 9 Z', fill: c, stroke: k, 'stroke-width': 1, 'stroke-linejoin': 'round' }, g);
      svg('path', { d: 'M -2 9 V 4 C -2 2 2 2 2 4 V 9 Z', fill: k }, g);
    },
  };

  // A cardboard counter: shadow, ink edge, enamel field, a light bevel.
  function _chit(g, shape, w, h, col, opt = {}) {
    const r = opt.r != null ? opt.r : 4;
    const mk = (inset) => shape === 'disc'
      ? svg('circle', { r: w / 2 - inset })
      : shape === 'hex'
        ? svg('polygon', { points: Array.from({ length: 6 }, (_, i) => { const a = (-90 + 60 * i) * Math.PI / 180; return `${((w / 2 - inset) * Math.cos(a)).toFixed(1)},${((w / 2 - inset) * Math.sin(a)).toFixed(1)}`; }).join(' ') })
        : svg('rect', { x: -w / 2 + inset, y: -h / 2 + inset, width: w - 2 * inset, height: h - 2 * inset, rx: Math.max(1, r - inset * 0.5) });
    const s = mk(0); s.setAttribute('transform', 'translate(2,3)'); s.setAttribute('fill', 'rgba(20,12,4,.45)'); g.appendChild(s);
    const e = mk(0); e.setAttribute('fill', '#1d1308'); g.appendChild(e);              // the board's thickness
    const f = mk(1.6); f.setAttribute('fill', _enamel(g, col)); g.appendChild(f);
    const b = mk(3.4); b.setAttribute('fill', 'none'); b.setAttribute('stroke', opt.rim || 'rgba(255,248,225,.55)'); b.setAttribute('stroke-width', opt.rimW || 1.1); g.appendChild(b);
    return mk;
  }
  function _ink(hex) {
    const c = (hex || '#888').replace('#', '');
    const r = parseInt(c.slice(0, 2), 16), g = parseInt(c.slice(2, 4), 16), b = parseInt(c.slice(4, 6), 16);
    return (0.299 * r + 0.587 * g + 0.114 * b) > 150 ? '#1d1308' : '#fbf3dc';
  }
  function _badge(g, x, y, txt, fill, ink, fs = 11) {
    const w = Math.max(15, txt.length * fs * 0.62 + 7);
    svg('rect', { x: x - w / 2, y: y - 8, width: w, height: 16, rx: 8, fill, stroke: '#1d1308', 'stroke-width': 1.4 }, g);
    svg('text', { x, y: y + 4, 'text-anchor': 'middle', 'font-size': fs, 'font-weight': 800, fill: ink, 'font-family': SANS }, g).textContent = txt;
  }

  // One counter of the force pool, round like Here I Stand's and Tanto Monta's:
  // the power's colour as sky over a ploughed field, a soldier of the 1060s and
  // the value beside him. Regulars stand in colour with spear and kite shield;
  // mercenaries are black silhouettes with the Dane axe (hired swords, no
  // colours of their own, as TM draws its militia); cavalry, the Seljuks'
  // alone, ride as black silhouettes too. The higher
  // the value the finer the counter: kite shield from 2, pennant and gilt rim
  // from 4, cloak, crest and banner and a beaded rim at 6. Minor powers'
  // counters are 1 on one face and 2 or 4 on the other: never a 6.
  const _SKIN = '#e6c09a', _MAIL = '#9da6ae', _STEEL = '#c9d0d6', _WOOD = '#6b4423', _HOSE = '#4a3a2c', _HORSE = '#7a4a26', _SIL = '#15100a';
  function _armyField(g, col, R) {
    const root = _defsOf(g), key = 'af' + col.replace('#', '');
    if (!root._pipGrads[key]) {
      const sky = svg('linearGradient', { id: `pip-${key}-s`, x1: 0, y1: 0, x2: 0, y2: 1 }, root._pipDefs);
      svg('stop', { offset: '0%', 'stop-color': _mix(col, 0.55, '#fff8e6') }, sky);
      svg('stop', { offset: '100%', 'stop-color': _mix(col, 0.18, '#fff8e6') }, sky);
      const cp = svg('clipPath', { id: `pip-${key}-c` }, root._pipDefs);
      svg('circle', { r: R - 1.5 }, cp);
      root._pipGrads[key] = key;
    }
    const f = svg('g', { 'clip-path': `url(#pip-${key}-c)` }, g);
    svg('rect', { x: -R, y: -R, width: 2 * R, height: 2 * R, fill: `url(#pip-${key}-s)` }, f);
    // far hills, then the field with its furrows
    svg('path', { d: `M ${-R} 3 Q -10 -1.5 -3 1.6 Q 4 -2.2 10 1 Q 14 -0.6 ${R} 1.2 V ${R} H ${-R} Z`, fill: _mix(col, 0.35, '#8a7a55'), opacity: 0.55 }, f);
    svg('path', { d: `M ${-R} 4.2 Q 0 2.6 ${R} 4.6 V ${R} H ${-R} Z`, fill: _mix(col, 0.42, '#5a4524') }, f);
    svg('path', { d: `M ${-R} 7.5 Q 0 6 ${R} 8 M ${-R} 10.8 Q 0 9.4 ${R} 11.4 M ${-R} 14 Q 0 12.8 ${R} 14.8`, stroke: _mix(col, 0.6, '#2a1d0c'), 'stroke-width': 0.6, fill: 'none', opacity: 0.6 }, f);
    return f;
  }
  // A foot soldier, feet at y≈12, facing right. pal: colours; v: the value.
  function _footman(g, pal, v, axe) {
    const S = pal.sil, k = S ? _SIL : '#1d1308', sw = S ? 0.35 : 0.45, ln = S ? 'rgba(255,248,225,.35)' : k;
    const P = (d, fill, extra = {}) => svg('path', Object.assign({ d, fill, stroke: ln, 'stroke-width': sw, 'stroke-linejoin': 'round' }, extra), g);
    const c = (x) => S ? _SIL : x;
    if (v >= 6) P('M -3.3 -5.6 Q -6.6 0.5 -5.6 7.6 L 3.6 7.4 Q 4.6 0.5 3.3 -5.6 Z', c(pal.cloak));   // cloak
    // weapon behind the body: spear, or the long Dane axe
    svg('path', { d: axe ? 'M 4.1 -12.6 L 3.3 12' : 'M 5.3 -14.2 L 4.2 12', stroke: c(_WOOD), 'stroke-width': 1.05, 'stroke-linecap': 'round' }, g);
    if (axe) P('M 4.2 -12.8 Q 8.8 -14.6 9.2 -10 Q 8.9 -7.2 4.1 -9 Z', c(_STEEL));
    else P('M 5.6 -18 L 4.4 -14 L 6.4 -13.8 Z', c(_STEEL));
    if (v >= 6) P('M 5.25 -14 H 11.6 L 10 -11.7 L 11.6 -9.4 H 5.05 Z', c(pal.flag), { 'stroke-width': S ? sw : 0.5 });   // gonfanon
    else if (v >= 4) P('M 5.2 -13.4 L 10.2 -11.9 L 5.05 -10.4 Z', c(pal.flag));                                          // pennant
    // legs and shoes
    P('M -2.3 4 L -2.9 11.4 L -0.9 11.4 L -0.3 4.6 Z M 0.5 4 L 1.3 11.4 L 3.3 11.4 L 2.4 4 Z', c(_HOSE));
    P('M -3.4 11 H -0.6 V 12.3 H -3.6 Z M 1 11 H 4.2 L 4 12.3 H 1 Z', c('#2b1e12'));
    // hauberk to the knees, the tunic showing at the hem
    P('M -3.7 -5.3 Q 0 -6.5 3.7 -5.3 L 4.3 5.3 Q 0 6.5 -4.3 5.3 Z', c(_MAIL));
    if (!S) {
      svg('path', { d: 'M -3 -3 H 3 M -3.3 -0.5 H 3.4 M -3.6 2 H 3.7', stroke: '#6f7880', 'stroke-width': 0.35, 'stroke-dasharray': '0.6 0.5' }, g);
      P('M -4.2 3.8 Q 0 5 4.2 3.8 L 4.3 5.3 Q 0 6.5 -4.3 5.3 Z', pal.tunic);
    }
    // the arm on the haft, head and conical helmet with its nasal
    svg('path', { d: 'M 2.6 -4.6 L 4.6 -0.6', stroke: c(_MAIL), 'stroke-width': 1.7, 'stroke-linecap': 'round' }, g);
    svg('circle', { cx: 4.4, cy: 0, r: 0.85, fill: c(_SKIN) }, g);
    svg('circle', { cx: 0.2, cy: -8.3, r: 2.4, fill: c(_SKIN), stroke: ln, 'stroke-width': sw }, g);
    P('M -2.6 -8.2 Q -2.4 -12.6 0.3 -13.5 Q 2.8 -12.6 2.8 -8.2 Z', c(_STEEL));
    if (!S) svg('path', { d: 'M 1.2 -8.4 L 1.35 -6.3', stroke: '#59626a', 'stroke-width': 0.7 }, g);
    if (v >= 6) svg('path', { d: 'M 0.3 -13.5 Q 1.6 -15.6 4 -15', stroke: S ? _SIL : _GILT_L, 'stroke-width': 1.1, fill: 'none', 'stroke-linecap': 'round' }, g);   // crest
    // shield: round at 1 (and for the axemen), kite from 2
    if (axe || v < 2) {
      svg('circle', { cx: -4.3, cy: -0.6, r: 3.7, fill: c(pal.shield), stroke: ln, 'stroke-width': sw }, g);
      if (!S) { svg('circle', { cx: -4.3, cy: -0.6, r: 3.7, fill: 'none', stroke: pal.mark, 'stroke-width': 0.6, 'stroke-dasharray': '1.2 0.9' }, g); }
      svg('circle', { cx: -4.3, cy: -0.6, r: 0.9, fill: c(_STEEL), stroke: ln, 'stroke-width': sw }, g);
    } else {
      P('M -7 -5.2 Q -3.8 -6.2 -1.4 -4.8 Q -1.2 2.2 -4.4 8.8 Q -7.8 2.2 -7 -5.2 Z', pal.shield);
      if (!S) {
        svg('path', { d: 'M -4.3 -5.4 Q -4.2 2 -4.4 8.4 M -6.9 -1.4 Q -4.2 -2.2 -1.4 -1.4', stroke: pal.mark, 'stroke-width': 0.8, fill: 'none' }, g);
        svg('circle', { cx: -4.3, cy: -1.7, r: 0.75, fill: _GILT_L, stroke: k, 'stroke-width': 0.3 }, g);
      }
    }
  }
  // A horseman, the horse at a canter, couched lance and kite shield: a black
  // silhouette, like the mercenaries (only the Seljuks field cavalry).
  function _horseman(g, pal, v) {
    const S = pal.sil, k = S ? _SIL : '#1d1308', ln = S ? 'rgba(255,248,225,.35)' : k, sw = S ? 0.35 : 0.45;
    const c = (x) => S ? _SIL : x;
    const P = (d, fill, extra = {}) => svg('path', Object.assign({ d, fill, stroke: ln, 'stroke-width': sw, 'stroke-linejoin': 'round' }, extra), g);
    // tail and legs
    svg('path', { d: 'M -10.4 -0.6 Q -13.4 1.6 -12.8 6.4', stroke: c('#3a2412'), 'stroke-width': 1.5, fill: 'none', 'stroke-linecap': 'round' }, g);
    svg('path', { d: 'M -8.2 2.4 L -9.4 7.2 L -8.4 11.6 M -6.4 2.6 L -5.6 7 L -6.6 11.6 M 3.2 2.4 L 5.8 6.2 L 7.6 5.6 M 4.6 2 L 4.4 7 L 3.2 11.6', stroke: c(_HORSE), 'stroke-width': 1.45, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g);
    svg('path', { d: 'M -9.2 11.8 h 1.6 M -7.4 11.8 h 1.6 M 2.4 11.8 h 1.6 M 7.2 5.2 l 1.1 1.1', stroke: c('#22160c'), 'stroke-width': 1.2, 'stroke-linecap': 'round' }, g);
    // body, neck and head
    P('M -10.4 0.4 Q -10.4 -3.4 -5.6 -3.4 L 1.6 -3.4 Q 4.6 -3.6 6.2 -7.4 L 7.8 -10 Q 9.4 -10.6 10 -9 L 10.8 -6.6 Q 10.6 -5.4 9.3 -5.8 L 7.8 -5.4 Q 6.6 -1.2 5.2 1.2 Q 4 3.2 0 3.2 L -6.2 3.2 Q -10 3.2 -10.4 0.4 Z', c(_HORSE));
    if (!S) {
      svg('path', { d: 'M 6.3 -7.6 Q 7.2 -9.6 8.6 -10.2', stroke: '#3a2412', 'stroke-width': 1, fill: 'none' }, g);   // mane
      svg('circle', { cx: 9, cy: -8.2, r: 0.4, fill: k }, g);
    }
    if (v >= 4) {   // a caparison, its hem catching the light
      P('M -9.6 -3.2 L 3.2 -3.2 Q 5.2 0.6 4.6 4.8 L -10 4.8 Q -11.2 0.8 -9.6 -3.2 Z', c(pal.cloak));
      svg('path', { d: 'M -10 4.8 L 4.6 4.8', stroke: _GILT_L, 'stroke-width': 0.8 }, g);
    }
    // saddle, rider's leg, hauberk, head and helmet
    P('M -4.8 -3.6 Q -2.4 -5 0 -3.6 L -0.4 -2.4 L -4.4 -2.4 Z', c('#4a2c14'));
    svg('path', { d: 'M -2.4 -3.4 L -1.6 1.6 L 0.4 2.4', stroke: c(_MAIL), 'stroke-width': 1.5, fill: 'none', 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g);
    P('M -4.6 -3 Q -5 -7.4 -4 -10.4 L -0.6 -10.4 Q 0.2 -7.4 -0.2 -3 Z', c(_MAIL));
    svg('circle', { cx: -2.3, cy: -12.4, r: 1.95, fill: c(_SKIN), stroke: ln, 'stroke-width': sw }, g);
    P('M -4.4 -12.2 Q -4.2 -15.8 -2.1 -16.6 Q -0.1 -15.8 0 -12.2 Z', c(_STEEL));
    if (v >= 4) svg('path', { d: 'M -2.1 -16.6 Q -0.6 -18.6 1.8 -18', stroke: S ? _SIL : _GILT_L, 'stroke-width': 1.1, fill: 'none', 'stroke-linecap': 'round' }, g);   // crest
    // the couched lance, its pennants
    svg('path', { d: 'M -7.6 -5 L 12.4 -13.6', stroke: c(_WOOD), 'stroke-width': 1, 'stroke-linecap': 'round' }, g);
    P('M 12.2 -13.5 L 15 -14.9 L 13.1 -12.1 Z', c(_STEEL));
    if (v >= 2) P('M 9.6 -12.4 L 12.6 -15.8 L 10.8 -11.8 Z', c(pal.flag));
    if (v >= 4) P('M 7 -11.2 L 11.4 -16.6 L 11.8 -14 L 8.4 -10.6 Z', c(pal.flag));
    // the shield on the near side: round at 1, kite from 2
    if (v < 2) svg('circle', { cx: -3.8, cy: -6.4, r: 2.9, fill: c(pal.shield), stroke: ln, 'stroke-width': sw }, g);
    else P('M -6 -10 Q -3.2 -10.8 -1.6 -9.6 Q -1.6 -4.6 -3.8 -1.2 Q -6.4 -4.6 -6 -10 Z', c(pal.shield));
    if (!S) svg('path', { d: 'M -3.8 -10.2 Q -3.8 -5.6 -3.8 -1.6', stroke: pal.mark, 'stroke-width': 0.7 }, g);
  }
  function _drawTroopCounter(g, m, col) {
    const t = m.ttype, v = Number(m.count) || 1, R = 18;
    svg('circle', { r: R, cx: 2, cy: 3, fill: 'rgba(20,12,4,.45)' }, g);
    svg('circle', { r: R, fill: '#1d1308' }, g);                 // the board's thickness
    _armyField(g, col, R);
    const dark = _mix(col, 0.45, '#1d1206');
    const pal = { sil: t === 'M' || t === 'C', tunic: col, cloak: dark, flag: col, shield: col, mark: _ink(col) === '#1d1308' ? '#1d1308' : '#f7ecd0' };
    if (t === 'C') _horseman(svg('g', { transform: 'translate(-7.6,1.8) scale(0.82)' }, g), pal, v);
    else _footman(svg('g', { transform: 'translate(-6.4,0.4) scale(1.06)' }, g), pal, v, t === 'M');
    // the rim: ivory at 1, a double rule at 2, gilt at 4, gilt with pearls at 6
    if (v >= 4) {
      svg('circle', { r: R - 1.2, fill: 'none', stroke: _gilt(g), 'stroke-width': v >= 6 ? 2.4 : 1.8 }, g);
      if (v >= 6) svg('circle', { r: R - 1.2, fill: 'none', stroke: _PEARL, 'stroke-width': 1.1, 'stroke-dasharray': '0.01 2.6', 'stroke-linecap': 'round' }, g);
    } else {
      svg('circle', { r: R - 1.4, fill: 'none', stroke: 'rgba(255,248,225,.7)', 'stroke-width': 0.9 }, g);
      if (v >= 2) svg('circle', { r: R - 3, fill: 'none', stroke: 'rgba(255,248,225,.5)', 'stroke-width': 0.6 }, g);
    }
    // the value: dark on a pale halo, gilt from 4
    const gold = v >= 4;
    svg('text', { x: 9.6, y: 10.8, 'text-anchor': 'middle', 'font-size': v >= 6 ? 18 : 16, 'font-weight': 700, 'font-family': CAPS,
      fill: gold ? _gilt(g) : '#1d1308', stroke: gold ? '#1d1308' : '#fff8e6', 'stroke-width': gold ? 1.2 : 2.2, 'paint-order': 'stroke' }, g).textContent = String(v);
    if (t === 'M') svg('text', { x: -12.4, y: -6.6, 'text-anchor': 'middle', 'font-size': 4.6, 'font-weight': 800, fill: '#1d1308', opacity: 0.75, 'font-family': SANS }, g).textContent = 'M';
  }

  function _drawCounter(g, m, col, powers) {
    const ink = _ink(col);
    if (m.kind === 'troops' && m.denom) { _drawTroopCounter(g, m, col); return; }
    if (m.kind === 'troops') {
      _chit(g, 'sq', 34, 34, col);
      const icon = { R: 'regular', M: 'mercenary', C: 'cavalry' }[m.ttype] || 'regular';
      _ICONS[icon](svg('g', { transform: 'translate(-1,-2) scale(0.92)' }, g), ink, col);
      _badge(g, 12, 13, String(m.count), '#f4e9cc', '#1d1308');
      svg('text', { x: -11, y: -7, 'text-anchor': 'middle', 'font-size': 8, 'font-weight': 800, fill: ink, 'font-family': SANS, opacity: 0.85 }, g).textContent = m.ttype;
    } else if (m.kind === 'ship') {
      const w = 46, h = 28;
      if (m.loanedTo) {
        const borrow = powers[m.loanedTo] || '#8a8a8a';
        svg('rect', { x: -w / 2 - 4, y: -h / 2 - 4, width: w + 8, height: h + 8, rx: 7, fill: borrow, stroke: '#1d1308', 'stroke-width': 1.5 }, g);
      }
      _chit(g, 'sq', w, h, col, { r: 6 });
      const sg = svg('g', { transform: 'translate(-9,1) scale(0.62)' }, g);
      // a small longship, sail and dragon prow
      svg('path', { d: 'M -16 -2 C -14 6 -8 9 0 9 C 8 9 14 6 17 -3 L 13 1 C 8 3 -8 3 -13 1 Z', fill: ink, stroke: 'none' }, sg);
      svg('path', { d: 'M 17 -3 C 19 -7 21 -9 20 -12 l 3 1 z M -16 -2 C -18 -6 -16 -10 -13 -9', fill: 'none', stroke: ink, 'stroke-width': 2, 'stroke-linecap': 'round' }, sg);
      svg('path', { d: 'M 0 1 V -19', stroke: ink, 'stroke-width': 1.8 }, sg);
      svg('path', { d: 'M -9 -17 H 10 L 9 -4 Q 0 -1 -8 -4 Z', fill: ink, opacity: 0.9 }, sg);
      svg('path', { d: 'M -3 -17 L -3.4 -3 M 3.5 -17 L 3.4 -3', stroke: col, 'stroke-width': 1.6 }, sg);
      svg('text', { x: 12, y: 5, 'text-anchor': 'middle', 'font-size': 13, 'font-weight': 800, fill: ink, 'font-family': SANS }, g).textContent = `${m.count}`;
      svg('text', { x: 12, y: -6, 'text-anchor': 'middle', 'font-size': 6.5, 'font-weight': 700, fill: ink, 'font-family': SANS, opacity: 0.85 }, g).textContent = m.unit || 'SQ';
      if (m.greekFire) {
        // Greek Fire (PIP-046): a flame on a dark roundel at the counter's corner
        const fg = svg('g', { transform: `translate(${-w / 2},${-h / 2})` }, g);
        svg('title', {}, fg).textContent = 'Greek Fire: also hits on a 4';
        svg('circle', { r: 8, fill: '#2a1408', stroke: _GILT, 'stroke-width': 1.6 }, fg);
        svg('path', { d: 'M 0 6 C -4.5 6 -5.5 2.5 -4.2 -0.2 C -3.4 -2 -1.6 -3 -1.4 -6 C 0.8 -4.4 1.4 -2.4 1 -0.6 C 2 -1.2 2.6 -2.8 2.4 -4.4 C 5 -2 5.8 1.6 4.4 3.8 C 3.5 5.2 2 6 0 6 Z', fill: '#ff8a1f', stroke: '#ffd36b', 'stroke-width': 0.7 }, fg);
      }
    } else if (m.kind === 'leader' || m.kind === 'naval_leader') {
      const excom = !!m.excom;
      const lead = (excom && m.lead != null) ? Math.floor(m.lead / 2) : m.lead;
      const hasML = m.mil != null && m.lead != null, hasNav = m.naval != null;
      const religious = !hasML && !hasNav;
      const R = 21;
      svg('circle', { r: R, cx: 2, cy: 3, fill: 'rgba(20,12,4,.45)' }, g);
      svg('circle', { r: R, fill: _gilt(g), stroke: excom ? '#c0392b' : '#1d1308', 'stroke-width': excom ? 3 : 1.8 }, g);
      svg('circle', { r: R - 3.6, fill: _enamel(g, col), stroke: 'rgba(30,18,6,.7)', 'stroke-width': 1 }, g);
      const icon = religious ? (m.power === 'papacy' ? 'keys' : 'cross2') : (hasML ? 'helm' : 'anchor');
      _ICONS[icon](svg('g', { transform: `translate(0,${religious ? -3 : -4}) scale(${religious ? 0.78 : 0.62})`, opacity: religious ? 1 : 0.32 }, g), religious ? '#f2d98e' : ink, col);
      if (!religious) {
        const tcol = excom ? '#ffd2c8' : ink;
        const txt = (x, y, fs, s) => svg('text', { x, y, 'text-anchor': 'middle', 'font-size': fs, 'font-weight': 800, fill: tcol, stroke: excom ? '#8a1f15' : 'none', 'stroke-width': excom ? 2.4 : 0, 'paint-order': 'stroke', 'font-family': SANS }, g).textContent = s;
        const anc = (x, y, sc) => _ICONS.anchor(svg('g', { transform: `translate(${x},${y}) scale(${sc})` }, g), tcol, col);
        if (hasML && hasNav) { txt(0, -4.5, 11, `${m.mil}/${lead}`); anc(-4, 1.6, 0.26); txt(4, 4.8, 8.5, String(m.naval)); }
        else if (hasML) txt(0, 1.5, 13.5, `${m.mil}/${lead}`);
        else { anc(-4.5, -3, 0.42); txt(5.5, 2, 13, String(m.naval)); }
      }
      // the name on a ribbon across the lower rim
      const name = (m.name || '').split(' ')[0].slice(0, 11);
      const rw = Math.max(34, name.length * 5.4 + 12);
      svg('path', { d: `M ${-rw / 2 - 5} 9 L ${-rw / 2} 12.5 L ${-rw / 2 - 5} 16 L ${-rw / 2 + 2} 16 Z M ${rw / 2 + 5} 9 L ${rw / 2} 12.5 L ${rw / 2 + 5} 16 L ${rw / 2 - 2} 16 Z`, fill: '#a07a2c', stroke: '#1d1308', 'stroke-width': 0.8 }, g);
      svg('rect', { x: -rw / 2, y: 7, width: rw, height: 11, rx: 1.5, fill: '#f4e9cc', stroke: '#1d1308', 'stroke-width': 1 }, g);
      svg('text', { x: 0, y: 15.4, 'text-anchor': 'middle', 'font-size': 8.4, 'font-weight': 700, fill: excom ? '#a8231a' : '#1d1308', 'font-family': CAPS }, g).textContent = name.toUpperCase();
      if (m.roland) {
        // the Song of Roland marker (PIP-090) rides on William's counter: an olifant on a gilt roundel
        const rg = svg('g', { transform: `translate(${-R * 0.8},${-R * 0.8})` }, g);
        svg('title', {}, rg).textContent = 'Song of Roland: +4 dice in the next battle or assault';
        svg('circle', { r: 8.5, fill: '#7b1f1a', stroke: _GILT, 'stroke-width': 1.8 }, rg);
        svg('path', { d: 'M -5 2.5 Q -1 -4.5 5 -4 L 5 -1.6 Q 0 -1.8 -2.6 3.6 Z', fill: '#f2d98e', stroke: '#3a1a08', 'stroke-width': 0.6, 'stroke-linejoin': 'round' }, rg);
        svg('path', { d: 'M -5.2 2.4 L -3 4.4', stroke: '#f2d98e', 'stroke-width': 1.6, 'stroke-linecap': 'round' }, rg);
      }
    } else if (m.kind === 'antipope') {
      const R = 21;
      svg('circle', { r: R, cx: 2, cy: 3, fill: 'rgba(20,12,4,.45)' }, g);
      svg('circle', { r: R, fill: '#1d1308' }, g);
      svg('circle', { r: R - 1.8, fill: _enamel(g, col), stroke: '#e8c14f', 'stroke-width': 2.2, 'stroke-dasharray': '3 2.2' }, g);
      _ICONS.cross2(svg('g', { transform: 'translate(0,-3) scale(0.78)' }, g), '#f2d98e', '#1d1308');
      const rw = 52;
      svg('rect', { x: -rw / 2, y: 7, width: rw, height: 11, rx: 1.5, fill: '#1d1308', stroke: '#e8c14f', 'stroke-width': 1 }, g);
      svg('text', { x: 0, y: 15.4, 'text-anchor': 'middle', 'font-size': 8, 'font-weight': 700, fill: '#f2d98e', 'font-family': CAPS }, g).textContent = 'ANTIPOPE';
    } else if (m.kind === 'fortification') {
      _fortressGlyph(g, 20, '#8f8a82');   // stone grey: whoever holds the space uses it
    } else if (m.kind === 'control') {
      const sq = m.shape === 'square';
      _chit(g, sq ? 'sq' : 'hex', sq ? 30 : 36, sq ? 30 : 36, col, { r: 3 });
      _ICONS.banner(svg('g', { transform: 'translate(1,0) scale(0.66)' }, g), ink, col);
    } else {
      const SPEC = {
        unrest: ['#5c5c5c', 'flame'], plunder: [null, 'chest'], madrasa: ['#0a8a4a', 'dome'],
        cathedral: ['#b8312a', 'church'], plague: ['#3e3a36', 'skull'], hospital: ['#1d1a18', 'amalfi'],
      }[m.kind];
      if (!SPEC) return;
      const fill = SPEC[0] || col;
      _chit(g, 'sq', 26, 26, fill, { r: 4 });
      _ICONS[SPEC[1]](svg('g', { transform: `scale(${SPEC[1] === 'chest' ? 0.86 : 0.72})` }, g), _ink(fill), fill);
    }
  }

  // The fortress: two squares crossed, eight bastions, a keep at the heart.
  function _fortressGlyph(g, R, stone) {
    // octagram outline (union of two squares), 16 vertices
    const oct = (r) => {
      const out = [];
      for (let i = 0; i < 16; i++) {
        const a = (Math.PI / 8) * i - Math.PI / 2;
        const rad = i % 2 === 0 ? r * 1.0 : r * 0.765;
        out.push(`${(Math.cos(a) * rad).toFixed(2)},${(Math.sin(a) * rad).toFixed(2)}`);
      }
      return out.join(' ');
    };
    svg('polygon', { points: oct(R), transform: 'translate(2,3)', fill: 'rgba(20,12,4,.45)' }, g);
    svg('polygon', { points: oct(R), fill: _enamel(g, stone), stroke: '#1d1308', 'stroke-width': 2 }, g);
    svg('polygon', { points: oct(R - 3.2), fill: 'none', stroke: 'rgba(255,255,255,.4)', 'stroke-width': 1 }, g);
    svg('circle', { r: R * 0.52, fill: 'none', stroke: '#1d1308', 'stroke-width': 1.2 }, g);
    _ICONS.tower(svg('g', { transform: `scale(${R / 22})` }, g), '#e9e5dc', '#1d1308');
  }

  let _activeCleanup = null;   // tear down the previous board's window listeners

  function render(container, def, opts = {}) {
    if (_activeCleanup) { _activeCleanup(); _activeCleanup = null; }
    container.innerHTML = '';
    container.style.position = 'relative';
    _banners.length = 0;
    SYM = def.symbolScale || 1;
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

    // ── 1) the lands beyond the Empire, named in Latin as the scribes did ───
    const decoG = svg('g', { class: 'pip-lands', 'pointer-events': 'none' }, root);
    LANDS.forEach(([name, lon, lat, size, rot]) => {
      const [x, y] = proj([lon, lat]);
      const t = svg('text', {
        x, y, 'text-anchor': 'middle', fill: '#6a4626', 'fill-opacity': 0.5,
        'font-family': CAPS, 'font-size': size || 34, 'font-weight': 600, 'letter-spacing': (size || 34) * 0.42,
        transform: rot ? `rotate(${rot} ${x} ${y})` : '',
      }, decoG);
      t.textContent = name;
    });

    // ── 2) the sea: names in vector (crisp at any zoom) ──────────────────────
    const seaG = svg('g', { class: 'pip-seas' }, root);
    (def.seas || []).forEach(s => {
      if (!s.label) return;
      const t = svg('text', {
        x: s.label[0], y: s.label[1], 'text-anchor': 'middle',
        fill: '#efe2c2', 'fill-opacity': 0.92, stroke: 'rgba(14,26,40,.7)', 'stroke-width': 3, 'paint-order': 'stroke',
        'font-family': CAPS, 'font-size': 25, 'font-weight': 600, 'letter-spacing': 6,
        'pointer-events': 'none',
      }, seaG);
      t.textContent = s.name.toUpperCase();
    });

    // ── 3) the eight territories of the Empire: painted in the image; here
    // the name under its arms, and an invisible hover target with its title.
    const regionG = svg('g', { class: 'pip-regions' }, root);
    (def.regions || []).forEach(rg => {
      if (!rg.points) return;
      const poly = svg('polygon', { points: rg.points, fill: 'transparent', stroke: 'none' }, regionG);
      svg('title', {}, poly).textContent = rg.name;
      if (!rg.label) return;
      const [lx, ly] = rg.label;
      if (rg.arms) _drawArms(regionG, rg.id, rg.arms[0], rg.arms[1], 0.8);
      const t = svg('text', {
        x: lx, y: ly + 9, 'text-anchor': 'middle', fill: _shade(rg.color, 0.42),
        transform: rg.labelAngle ? `rotate(${rg.labelAngle} ${lx} ${ly})` : '',
        stroke: '#f3e6c6', 'stroke-width': 6, 'stroke-opacity': 0.85, 'paint-order': 'stroke', 'stroke-linejoin': 'round',
        'font-family': CAPS, 'font-size': 24, 'font-weight': 700, 'letter-spacing': 3,
        'pointer-events': 'none',
      }, regionG);
      t.textContent = rg.name.toUpperCase();
    });

    // ── 4) Edges (under cities). Dashed = pass. ──────────────────────────────
    const edgeG = svg('g', { class: 'pip-edges' }, root);
    (def.edges || []).forEach(e => {
      const a = byId[e.from], b = byId[e.to];
      if (!a || !b) return;
      const isPass = e.type === 'pass';
      const pts = [[a.x, a.y], ...(e.via || []), [b.x, b.y]].map(p => `${p[0]},${p[1]}`).join(' ');
      // A road is a continuous ink line with a gilt core; a pass is broken,
      // vermilion over ink. Both sit on a pale casing so they read over any
      // wash, relief or sea.
      const base = { points: pts, fill: 'none', 'stroke-linejoin': 'round', 'pointer-events': 'none' };
      svg('polyline', { ...base, stroke: '#f3e6c6', 'stroke-width': 10, 'stroke-linecap': 'round', opacity: 0.55 }, edgeG);
      let ln;
      if (isPass) {
        svg('polyline', { ...base, stroke: '#2a1a0e', 'stroke-width': 7, 'stroke-linecap': 'butt', 'stroke-dasharray': '15 8' }, edgeG);
        ln = svg('polyline', { ...base, 'pointer-events': 'stroke', stroke: '#c0392b', 'stroke-width': 3.4, 'stroke-linecap': 'butt', 'stroke-dasharray': '15 8' }, edgeG);
      } else {
        svg('polyline', { ...base, stroke: '#2a1a0e', 'stroke-width': 6.4, 'stroke-linecap': 'round' }, edgeG);
        ln = svg('polyline', { ...base, 'pointer-events': 'stroke', stroke: '#e3c477', 'stroke-width': 2.2, 'stroke-linecap': 'round' }, edgeG);
      }
      svg('title', {}, ln).textContent = isPass ? `${a.name} ↔ ${b.name} (pass)` : `${a.name} ↔ ${b.name}`;
    });

    // pointer-drag guard so panning doesn't fire spurious city clicks.
    let _downX = 0, _downY = 0, _moved = false;
    root.addEventListener('mousedown', e => { _downX = e.clientX; _downY = e.clientY; _moved = false; });
    root.addEventListener('mousemove', e => { if (Math.hypot(e.clientX - _downX, e.clientY - _downY) > 6) _moved = true; });
    const fireClick = (id) => { if (!_moved && typeof opts.onCityClick === 'function') opts.onCityClick(id); };

    // 3) Cities (on top).
    // an added fortress's stone ring lies under the spaces, so it never hides a name
    const fortG = svg('g', { class: 'pip-forts' }, root);
    const cityG = svg('g', { class: 'pip-cities' }, root);
    (def.cities || []).forEach(c => {
      const node = renderCity(cityG, c, def);
      node.style.cursor = 'pointer';
      node.addEventListener('click', () => fireClick(c.id));
    });

    // 3c) Sea zones: a transparent clickable hit area at each label (kept under
    // the cities layer so it never blocks a city click) so naval units can be
    // moved onto the open sea.
    // The whole sea zone is the target (its area read off the art, see
    // scripts/pip/pip_sea_areas.py); a circle at the label where none is known.
    (def.seas || []).forEach(s => {
      if (!s.label) return;
      const areas = (def.seaAreas || {})[s.id];
      const hit = areas && areas.length
        ? svg('path', { d: areas.map(p => 'M' + p.map(q => q.join(',')).join('L') + 'Z').join(''), fill: 'transparent', class: 'pip-sea-hit pip-sea-area' }, seaG)
        : svg('circle', { cx: s.label[0], cy: s.label[1], r: 62, fill: 'transparent', class: 'pip-sea-hit' }, seaG);
      svg('title', {}, hit).textContent = s.name;
      hit.style.cursor = 'pointer';
      hit.addEventListener('click', (ev) => { ev.stopPropagation(); fireClick(s.id); });
    });

    // 3b) Control / status markers stacked on their cities (toggleable layer).
    const markersG = svg('g', { class: 'pip-markers' }, root);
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
    const _STATUS_LABEL = { unrest: 'Unrest', plunder: 'Plunder', madrasa: 'Madrasa', cathedral: 'Cathedral', plague: 'Plague', hospital: 'Hospital of Saint John' };
    function _markerLabel(m) {
      if (m.kind === 'antipope') return 'Antipope';
      if (m.kind === 'troops') return `${m.count}${m.ttype} ${m.power}`;
      if (m.kind === 'ship') return `${m.count}${m.unit || 'SQ'} ship · ${m.power}${m.loanedTo ? ` (loaned to ${m.loanedTo})` : ''}${m.greekFire ? ' · Greek Fire (hits on 4+)' : ''}`;
      if (m.kind === 'leader' || m.kind === 'naval_leader') {
        const s = [];
        const lead = (m.excom && m.lead != null) ? Math.floor(m.lead / 2) : m.lead;
        if (m.mil != null && m.lead != null) s.push(`${m.mil}/${lead}`);
        if (m.naval != null) s.push(`${m.naval} Nav`);
        return `${m.name}${s.length ? ' (' + s.join(', ') + ')' : ''} · ${m.power}${m.excom ? ' · EXCOMMUNICATED' : ''}${m.roland ? ' · Song of Roland (+4 dice)' : ''}`;
      }
      if (m.kind === 'fortification') return 'Fortification';
      if (_STATUS_LABEL[m.kind]) return _STATUS_LABEL[m.kind] + (m.power ? ` · ${m.power}` : '');
      return `${m.power} control`;
    }
    function _drawOneMarker(g, m, col) { _drawCounter(g, m, col, def.powers); }
    const _LAND_ORDER = { fortification: -1, control: 0, troops: 1, leader: 2, antipope: 3 };
    const _NAVAL_ORDER = { ship: 0, naval_leader: 1 };
    const _STATUS_ORDER = { unrest: 0, plunder: 1, madrasa: 2, cathedral: 3, plague: 4, hospital: 5 };
    function _placeMarker(city, m, ax, ay) {
      // The antipope is an HRE leader: it takes the HRE colour when it has a
      // power, falling back to its own cardinal red if none is set.
      const col = m.kind === 'antipope'
        ? (def.powers[m.power] || ANTIPOPE_COLOR)
        : (def.powers[m.power] || DEFAULT_POWER_COLOR);
      const g = svg('g', { class: 'pip-marker', transform: `translate(${ax},${ay}) scale(${SYM})` }, markersG);
      g.style.cursor = 'pointer';
      _drawOneMarker(g, m, col);
      svg('title', {}, g).textContent = `${city.name} — ${_markerLabel(m)}`;
      g.addEventListener('click', (ev) => { ev.stopPropagation(); fireClick(city.id); });
    }
    // A troop stack the table has broken into counters (m.denoms, worked out
    // against the force pool by castle-app) is drawn one counter at a time.
    function _expandDenoms(ms) {
      const out = [];
      ms.forEach(m => {
        if (m.kind === 'troops' && Array.isArray(m.denoms) && m.denoms.length) m.denoms.forEach(v => out.push({ ...m, count: v, denom: true }));
        else out.push(m);
      });
      return out;
    }
    // Eight bastions round the space, in stone: the same star as a printed
    // fortress, drawn as an outline wide enough to clear a key's corners.
    function _fortressRing(city) {
      const R = city.shape === 'key' ? 37 : 33;
      const pts = [];
      for (let i = 0; i < 16; i++) {
        const rad = i % 2 === 0 ? R : R * 0.84, an = (Math.PI / 8) * i - Math.PI / 2;
        pts.push(`${(Math.cos(an) * rad).toFixed(2)},${(Math.sin(an) * rad).toFixed(2)}`);
      }
      const g = svg('g', { class: 'pip-marker pip-fort-ring', transform: `translate(${city.x},${city.y}) scale(${SYM})` }, fortG);
      g.style.cursor = 'pointer';
      svg('polygon', { points: pts.join(' '), fill: 'none', stroke: '#1d1308', 'stroke-width': 8, 'stroke-linejoin': 'round' }, g);
      svg('polygon', { points: pts.join(' '), fill: 'none', stroke: '#a39d92', 'stroke-width': 4.6, 'stroke-linejoin': 'round' }, g);
      svg('polygon', { points: pts.join(' '), fill: 'none', stroke: 'rgba(255,255,255,.45)', 'stroke-width': 1, 'stroke-linejoin': 'round', transform: 'scale(0.97)' }, g);
      svg('title', {}, g).textContent = `${city.name} — Fortification`;
      g.addEventListener('click', (ev) => { ev.stopPropagation(); fireClick(city.id); });
    }
    function drawMarkers(list) {
      markersG.innerHTML = '';
      fortG.innerHTML = '';
      const byCity = {};
      (list || []).forEach(m => { (byCity[m.city] = byCity[m.city] || []).push(m); });
      Object.entries(byCity).forEach(([cid, ms]) => {
        const city = locById[cid]; if (!city) return;
        const hbox = HOLDING_BOXES[cid];
        if (hbox) {                              // lay out in a grid inside the box
          const cols = hbox.cols, dx = hbox.dx * SYM, dy = hbox.dy * SYM, x0 = city.x - hbox.mx * SYM, y0 = city.y - hbox.my * SYM;
          _expandDenoms(ms).forEach((m, i) => _placeMarker(city, m, x0 + (i % cols) * dx, y0 + Math.floor(i / cols) * dy));
          return;
        }
        // land markers stack up/right at the city; ships/naval leaders at the
        // port; status badges sit in a row below the city.
        // An added fortress is a stone ring round the space, not a counter on it,
        // so the space and its control marker stay in view.
        if (ms.some(m => m.kind === 'fortification')) _fortressRing(city);
        const land = _expandDenoms(ms.filter(m => m.kind in _LAND_ORDER && m.kind !== 'fortification').sort((a, b) => _LAND_ORDER[a.kind] - _LAND_ORDER[b.kind]));
        const naval = ms.filter(m => m.kind in _NAVAL_ORDER).sort((a, b) => _NAVAL_ORDER[a.kind] - _NAVAL_ORDER[b.kind]);
        const status = ms.filter(m => m.kind in _STATUS_ORDER).sort((a, b) => _STATUS_ORDER[a.kind] - _STATUS_ORDER[b.kind]);
        // fanned up and to the right, so every counter keeps its corner (and
        // its count) in view under the one above it
        const st = (land.length > 8 ? 7 : 11) * SYM;
        land.forEach((m, i) => _placeMarker(city, m, city.x + i * st, city.y - i * (st - SYM)));
        if (naval.length) {
          const [opx, opy] = _firstPortOffset(city);
          naval.forEach((m, i) => _placeMarker(city, m, city.x + (opx + i * 11) * SYM, city.y + (opy - i * 10) * SYM));
        }
        // status markers sit on the space itself, at its lower left (as an
        // unrest marker is laid on the printed space), clear of the stack
        // that fans up and to the right and of the name below
        const rc = (city.shape === 'fortress' ? 29 : 22) * SYM;
        status.forEach((m, i) => _placeMarker(city, m, city.x - rc * 0.72 - i * 20 * SYM, city.y + rc * 0.72));
      });
    }
    drawMarkers(opts.markers || []);
    if (opts.showMarkers === false) { markersG.style.display = 'none'; fortG.style.display = 'none'; }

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
    _drawLongship(furn, -1560, -1290, 0.9);     // the North Sea, off Northumbria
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
      showMarkers: (show) => { markersG.style.display = fortG.style.display = show ? '' : 'none'; },
      focusCity: (id) => { const c = byId[id]; if (c) ctrl.centerOn(c.x, c.y); },
      cityById: (id) => byId[id],
    };
  }

  // ── Board furniture ─────────────────────────────────────────────────────────
  // An Ottonian frame: a dark border, gilt rules and a vermilion band strung
  // with pearls, as round the pages of the Reichenau books.
  function _drawFrame(g, x, y, w, h) {
    const f = svg('g', { fill: 'none' }, g);
    svg('rect', { x: x + 11, y: y + 11, width: w - 22, height: h - 22, stroke: '#24170d', 'stroke-width': 22 }, f);
    svg('rect', { x: x + 24.5, y: y + 24.5, width: w - 49, height: h - 49, stroke: '#c79a3a', 'stroke-width': 3 }, f);
    svg('rect', { x: x + 34, y: y + 34, width: w - 68, height: h - 68, stroke: '#8e2a1c', 'stroke-width': 14 }, f);
    svg('rect', { x: x + 42.5, y: y + 42.5, width: w - 85, height: h - 85, stroke: '#c79a3a', 'stroke-width': 2.2 }, f);
    svg('rect', { x: x + 46, y: y + 46, width: w - 92, height: h - 92, stroke: '#24170d', 'stroke-width': 1.2 }, f);
    // pearls, one path for the lot
    const r = 2.6, step = 17, d = [];
    const run = (x0, y0, x1, y1) => {
      const L = Math.hypot(x1 - x0, y1 - y0), n = Math.floor(L / step);
      for (let i = 0; i <= n; i++) {
        const px = x0 + (x1 - x0) * i / n, py = y0 + (y1 - y0) * i / n;
        d.push(`M ${(px - r).toFixed(1)} ${py.toFixed(1)} a ${r} ${r} 0 1 0 ${2 * r} 0 a ${r} ${r} 0 1 0 ${-2 * r} 0`);
      }
    };
    const i0 = 34 + 26;
    run(x + i0, y + 34, x + w - i0, y + 34); run(x + i0, y + h - 34, x + w - i0, y + h - 34);
    run(x + 34, y + i0, x + 34, y + h - i0); run(x + w - 34, y + i0, x + w - 34, y + h - i0);
    svg('path', { d: d.join(' '), fill: '#f4ead2', stroke: 'none' }, f);
    // gilt corner bosses with a cross
    [[x + 34, y + 34], [x + w - 34, y + 34], [x + w - 34, y + h - 34], [x + 34, y + h - 34]].forEach(([cx, cy]) => {
      svg('rect', { x: cx - 16, y: cy - 16, width: 32, height: 32, fill: '#c79a3a', stroke: '#24170d', 'stroke-width': 1.6 }, f);
      svg('rect', { x: cx - 10, y: cy - 10, width: 20, height: 20, fill: '#8e2a1c', stroke: '#24170d', 'stroke-width': 1 }, f);
      svg('path', { d: `M ${cx} ${cy - 7} V ${cy + 7} M ${cx - 7} ${cy} H ${cx + 7}`, stroke: '#f0d48a', 'stroke-width': 2.6 }, f);
    });
  }

  // ── Arms of the eight territories, drawn from simple pieces ───────────────
  // Heraldry proper begins in the 1130s, so these are the arms the lands came
  // to bear, not seals of 1053: a convention, as on any historical map.
  const _ARMS_SHIELD = 'M -30 -36 H 30 V -4 C 30 20 15 32 0 40 C -15 32 -30 20 -30 -4 Z';
  const _OR = '#d9a62a', _ARGENT = '#f4efe2', _GULES = '#b8312a', _AZURE = '#2f5aa8', _SABLE = '#1e1a16', _VERT = '#2f7d4c', _PURPURE = '#6d3f8f';
  let _armsSeq = 0;
  function _beast(g, col) {
    const L = svg('g', { fill: col, stroke: col, 'stroke-linecap': 'round', 'stroke-linejoin': 'round' }, g);
    return {
      L,
      limb: (d, w) => svg('path', { d, fill: 'none', 'stroke-width': w }, L),
      shape: (d) => svg('path', { d, 'stroke-width': 1.5 }, L),
      paw: (x, y, a, r = 5.5) => {
        svg('circle', { cx: x, cy: y, r, 'stroke-width': 0 }, L);
        for (let i = -1; i <= 1; i++) {
          const an = (a + i * 30) * Math.PI / 180;
          svg('path', { d: `M ${x + Math.cos(an) * r * 0.75} ${y + Math.sin(an) * r * 0.75} l ${Math.cos(an) * r * 1.1} ${Math.sin(an) * r * 1.1}`, fill: 'none', 'stroke-width': 2 }, L);
        }
      },
      tuft: (x, y, k) => svg('path', { d: `M ${x} ${y} q ${-2 * k} ${-6 * k} ${3 * k} ${-9 * k} q ${-k} ${4 * k} ${3 * k} ${5 * k} q ${2 * k} ${-4 * k} ${5 * k} ${-3 * k} q ${-3 * k} ${3 * k} ${-k} ${7 * k} z`, 'stroke-width': 1 }, L),
    };
  }
  // A lion rampant to dexter, in a 100 x 100 box
  function _lionRampant(g, col, ink, doubleTail) {
    const b = _beast(g, col);
    b.limb('M 66 72 C 92 70 94 50 82 40 C 72 32 80 20 88 18', 7); b.tuft(86, 22, 1.4);
    if (doubleTail) { b.limb('M 66 72 C 84 60 82 48 74 42 C 66 36 70 26 76 24', 6); b.tuft(74, 28, 1.2); }
    b.limb('M 60 66 C 66 74 64 84 70 92', 13);
    b.limb('M 50 70 C 42 78 34 80 30 90', 12);
    b.shape('M 28 30 C 36 22 52 24 56 36 C 58 44 56 50 60 56 C 68 64 68 76 58 78 C 48 80 44 72 42 64 C 40 56 34 52 30 46 C 26 40 24 34 28 30 Z');
    b.limb('M 34 36 C 26 32 22 26 16 22', 10);
    b.limb('M 38 48 C 30 50 24 52 18 50', 9);
    b.paw(15, 21, 215); b.paw(17, 50, 185); b.paw(71, 93, 20); b.paw(29, 91, 160);
    b.shape('M 22 18 L 20 8 L 27 12 L 28 2 L 34 9 L 39 1 L 41 10 L 48 6 L 46 15 L 54 15 L 49 21 L 56 26 L 47 27 L 49 35 L 41 31 L 37 38 L 33 30 L 26 33 L 26 26 Z');
    b.shape('M 30 13 C 24 10 16 11 12 15 L 19 17 L 12 21 C 16 25 24 26 31 24 Z');
    svg('circle', { cx: 25, cy: 14.5, r: 1.6, fill: ink }, g);
    svg('path', { d: 'M 13 18.6 l -6 1.4 l 5 1.8 z', fill: _GULES }, g);
  }
  // A lion passant to dexter, in a 100 x 60 box
  function _lionPassant(g, col, ink) {
    const b = _beast(g, col);
    b.limb('M 80 26 C 96 20 96 6 88 2 C 82 0 84 -6 90 -8', 6); b.tuft(90, -6, 1);
    b.shape('M 26 20 C 40 12 66 16 80 22 C 88 26 86 40 76 42 C 62 44 44 42 32 42 C 22 40 18 26 26 20 Z');
    b.limb('M 74 38 L 78 52', 9); b.limb('M 64 40 L 62 53', 9); b.limb('M 36 40 L 34 53', 9);
    b.limb('M 30 30 C 22 32 16 34 10 30', 8);
    b.paw(79, 54, 60, 4.6); b.paw(62, 55, 90, 4.6); b.paw(34, 55, 100, 4.6); b.paw(9, 29, 200, 4.6);
    b.shape('M 12 14 L 12 4 L 19 8 L 22 -1 L 27 7 L 33 2 L 34 11 L 41 10 L 37 17 L 43 22 L 35 24 L 34 32 L 27 28 L 21 33 L 18 25 L 12 24 Z');
    b.shape('M 20 11 C 14 8 6 9 2 13 L 9 15 L 2 19 C 6 23 14 24 21 22 Z');
    svg('circle', { cx: 15, cy: 12.5, r: 1.5, fill: ink }, g);
    svg('path', { d: 'M 3 16.6 l -6 1.4 l 5 1.8 z', fill: _GULES }, g);
  }
  function _drawArms(parent, id, x, y, s) {
    const g = svg('g', { class: 'pip-arms', transform: `translate(${x},${y}) scale(${s})`, 'pointer-events': 'none' }, parent);
    const cid = `pip-arms-clip-${++_armsSeq}`;
    svg('path', { d: _ARMS_SHIELD }, svg('clipPath', { id: cid }, svg('defs', {}, g)));
    svg('path', { d: _ARMS_SHIELD, transform: 'translate(2.5,3)', fill: 'rgba(40,24,10,.35)' }, g);
    const f = svg('g', { 'clip-path': `url(#${cid})` }, g);
    const field = (c) => svg('rect', { x: -32, y: -38, width: 64, height: 80, fill: c }, f);
    if (id === 'bavaria') {                       // lozengy argent and azure
      field(_ARGENT);
      const d = [];
      for (let j = -4; j <= 4; j++) for (let i = -4; i <= 4; i++) {
        const cx = i * 15, cy = j * 20;
        d.push(`M ${cx} ${cy - 10} L ${cx + 7.5} ${cy} L ${cx} ${cy + 10} L ${cx - 7.5} ${cy} Z`);
      }
      svg('path', { d: d.join(' '), fill: _AZURE, transform: 'rotate(-28)' }, f);
    } else if (id === 'franconia') {              // the rake: per fess dancetty gules and argent
      field(_ARGENT);
      svg('path', { d: 'M -32 -38 H 32 V 4 L 24 4 L 18 -12 L 12 4 L 6 4 L 0 -12 L -6 4 L -12 4 L -18 -12 L -24 4 L -32 4 Z', fill: _GULES }, f);
    } else if (id === 'saxony') {                 // barry or and sable, a crancelin vert
      for (let i = 0; i < 10; i++) svg('rect', { x: -32, y: -36 + i * 7.6, width: 64, height: 7.6, fill: i % 2 ? _SABLE : _OR }, f);
      const cr = svg('g', { fill: _VERT, stroke: '#15381f', 'stroke-width': 0.8 }, f);
      svg('path', { d: 'M -34 -30 C -10 -14 10 4 34 26 L 34 34 C 10 12 -10 -6 -34 -22 Z' }, cr);
      for (let t = 0; t < 6; t++) {
        const px = -24 + t * 10.5, py = -21 + t * 9.2 - t * t * 0.15;
        svg('path', { d: `M ${px} ${py} l -3 -7 l 3 2 l 3 -6 l 3 6 l 3 -2 l -3 7 Z`, transform: `rotate(40 ${px} ${py})` }, cr);
      }
    } else if (id === 'lotharingia') {            // the double cross of Lorraine
      field(_PURPURE);
      const c = svg('g', { fill: _OR, stroke: '#5a3a08', 'stroke-width': 0.8 }, f);
      svg('path', { d: 'M -4 -28 H 4 V -18 H 12 V -11 H 4 V -4 H 18 V 3 H 4 V 30 H -4 V 3 H -18 V -4 H -4 V -11 H -12 V -18 H -4 Z' }, c);
    } else if (id === 'swabia') {                 // or, three lions passant sable
      field(_OR);
      [[-19, -30, 0.38], [-19, -8, 0.38], [-15, 13, 0.3]].forEach(([tx, ty, sc]) =>
        _lionPassant(svg('g', { transform: `translate(${tx},${ty}) scale(${sc})` }, f), _SABLE, _OR));
    } else if (id === 'bohemia') {                // gules, a lion argent with two tails
      field(_GULES);
      _lionRampant(svg('g', { transform: 'translate(-27,-30) scale(0.5)' }, f), _ARGENT, _GULES, true);
    } else if (id === 'burgundy') {               // azure, billetty and a lion or
      field(_AZURE);
      const d = [];
      for (let j = 0; j < 9; j++) for (let i = 0; i < 7; i++) if (!((i + j) % 2)) d.push(`M ${-28 + i * 9} ${-33 + j * 8.5} h 3.4 v 5.4 h -3.4 Z`);
      svg('path', { d: d.join(' '), fill: _OR }, f);
      _lionRampant(svg('g', { transform: 'translate(-27,-30) scale(0.5)' }, f), _OR, _AZURE, false);
    } else if (id === 'italy') {                  // the crown of the Lombard kings
      field(_VERT);
      const c = svg('g', { fill: _OR, stroke: '#6b4a10', 'stroke-width': 1, transform: 'scale(1.05)' }, f);
      svg('path', { d: 'M -20 10 L -20 -2 L -14 -12 L -10 -2 L -4 -16 L 0 -4 L 4 -16 L 10 -2 L 14 -12 L 20 -2 L 20 10 Z' }, c);
      svg('rect', { x: -21, y: 4, width: 42, height: 9, rx: 1.5 }, c);
      [[-14, -12], [-4, -16], [4, -16], [14, -12]].forEach(([cx, cy]) => svg('circle', { cx, cy, r: 2.2 }, c));
      [-14, 0, 14].forEach(cx => svg('circle', { cx: cx * 1.05, cy: 8.9, r: 2.7, fill: _GULES }, f));
    }
    svg('path', { d: _ARMS_SHIELD, fill: 'none', stroke: '#2a1a0e', 'stroke-width': 2.4 }, g);
    svg('path', { d: 'M -26 -32 H 6 C -8 -24 -20 -10 -26 6 Z', fill: 'rgba(255,255,255,.10)' }, g);
  }

  // A Norman ship as the Bayeux embroiderers stitched it, c. 1070: striped
  // sail, strakes in their wools, shields along the gunwale, a dragon prow.
  function _drawLongship(parent, x, y, s) {
    const g = svg('g', { transform: `translate(${x},${y}) scale(${s})`, 'pointer-events': 'none' }, parent);
    const INKS = '#2a1a0e';
    // the sea under her, in the tapestry's stitched waves
    const wv = svg('g', { fill: 'none', stroke: '#d9c99c', 'stroke-width': 2.2, 'stroke-linecap': 'round', opacity: 0.8 }, g);
    for (let i = -6; i <= 5; i++) svg('path', { d: `M ${i * 22} 30 q 6 -8 12 0 q 5 6 10 0` }, wv);
    // sail: square, striped, bellied by the wind
    const sail = svg('g', { stroke: INKS, 'stroke-width': 1.6 }, g);
    const stripes = ['#a8382a', '#d9a62a', '#2f6e4a', '#d9a62a', '#a8382a', '#d9a62a', '#2f6e4a'];
    const sx0 = -50, sx1 = 54, top = -112, bot = -26;
    stripes.forEach((c, i) => {
      const a = sx0 + (sx1 - sx0) * i / stripes.length, b = sx0 + (sx1 - sx0) * (i + 1) / stripes.length;
      const bel = (u) => 10 * Math.sin(Math.PI * (u - sx0) / (sx1 - sx0));
      svg('path', { d: `M ${a} ${top} L ${b} ${top} L ${b + bel(b) * 0.4} ${bot + bel(b)} L ${a + bel(a) * 0.4} ${bot + bel(a)} Z`, fill: c, 'stroke-width': 0.8 }, sail);
    });
    svg('path', { d: `M ${sx0} ${top} L ${sx1} ${top} L ${sx1} ${bot} Q 2 ${bot + 16} ${sx0} ${bot} Z`, fill: 'none' }, sail);
    // mast, yard, stays
    svg('path', { d: 'M 2 -6 V -124 M -60 -112 H 64 M 2 -124 L 92 -26 M 2 -124 L -86 -22', stroke: INKS, 'stroke-width': 2.2, fill: 'none' }, g);
    svg('path', { d: 'M 2 -124 L 92 -26 M 2 -124 L -86 -22', stroke: INKS, 'stroke-width': 1, fill: 'none' }, g);
    // hull, in coloured strakes
    const hull = 'M -96 -38 C -92 -14 -80 14 -54 20 L 54 20 C 80 14 92 -14 98 -40 L 86 -10 C 60 -4 -60 -4 -84 -10 Z';
    const clip = 'pip-ship-clip';
    svg('path', { d: hull }, svg('clipPath', { id: clip }, svg('defs', {}, g)));
    const hg = svg('g', { 'clip-path': `url(#${clip})` }, g);
    ['#3b2a1a', '#a8382a', '#d9a62a', '#2f6e4a', '#3b2a1a'].forEach((c, i) =>
      svg('rect', { x: -110, y: -12 + i * 7, width: 220, height: 7.2, fill: c }, hg));
    svg('path', { d: hull, fill: 'none', stroke: INKS, 'stroke-width': 2.2 }, g);
    // shields along the gunwale
    for (let i = 0; i < 9; i++) {
      const cx = -56 + i * 14;
      svg('circle', { cx, cy: -9, r: 6.5, fill: i % 2 ? '#d9a62a' : '#a8382a', stroke: INKS, 'stroke-width': 1.3 }, g);
      svg('circle', { cx, cy: -9, r: 1.6, fill: INKS }, g);
    }
    // dragon at the prow, curl at the stern
    svg('path', { d: 'M 98 -40 C 104 -52 112 -62 108 -70 C 116 -70 124 -66 126 -60 L 118 -60 C 120 -56 116 -54 112 -56 C 106 -52 104 -46 102 -38 Z', fill: '#3b2a1a', stroke: INKS, 'stroke-width': 1.4 }, g);
    svg('circle', { cx: 113, cy: -65, r: 1.4, fill: '#f0d48a' }, g);
    svg('path', { d: 'M 110 -70 l 2 -8 l 3 7', fill: '#3b2a1a', stroke: INKS, 'stroke-width': 1 }, g);
    svg('path', { d: 'M -96 -38 C -100 -52 -96 -62 -86 -62 C -78 -62 -78 -52 -86 -52', fill: 'none', stroke: '#3b2a1a', 'stroke-width': 5, 'stroke-linecap': 'round' }, g);
    // steering oar
    svg('path', { d: 'M -78 -16 L -94 26', stroke: INKS, 'stroke-width': 3, 'stroke-linecap': 'round' }, g);
    svg('path', { d: 'M -96 22 l -4 12 l 8 -2 z', fill: '#3b2a1a', stroke: INKS, 'stroke-width': 1 }, g);
    return g;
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
    svg('text', { x: 0, y: -R * 1.1, 'text-anchor': 'middle', fill: '#8a1f15', stroke: HALO, 'stroke-width': 4, 'paint-order': 'stroke', 'font-family': CAPS, 'font-size': R * 0.26, 'font-weight': 700 }, rose).textContent = 'N';
  }

  // Title panel in the empty north-east, in the manner of an illuminated
  // incipit: vermilion ground, gilt rules and capitals.
  function _drawCartouche(g, cx, cy) {
    const c = svg('g', { transform: `translate(${cx},${cy})` }, g);
    const W = 620, H = 196;
    svg('rect', { x: -W / 2 + 7, y: -H / 2 + 9, width: W, height: H, rx: 4, fill: 'rgba(30,18,6,.35)' }, c);
    svg('rect', { x: -W / 2, y: -H / 2, width: W, height: H, rx: 4, fill: '#24170d' }, c);
    svg('rect', { x: -W / 2 + 7, y: -H / 2 + 7, width: W - 14, height: H - 14, fill: '#8e2a1c', stroke: '#c79a3a', 'stroke-width': 2.6 }, c);
    svg('rect', { x: -W / 2 + 16, y: -H / 2 + 16, width: W - 32, height: H - 32, fill: 'none', stroke: '#c79a3a', 'stroke-width': 1.2 }, c);
    const d = [];
    for (let x = -W / 2 + 30; x <= W / 2 - 30; x += 16) {
      [-H / 2 + 11.5, H / 2 - 11.5].forEach(y => d.push(`M ${x - 2} ${y} a 2 2 0 1 0 4 0 a 2 2 0 1 0 -4 0`));
    }
    svg('path', { d: d.join(' '), fill: '#f4ead2' }, c);
    svg('text', { x: 0, y: -H / 2 + 50, 'text-anchor': 'middle', fill: '#f0d48a', 'font-family': CAPS, 'font-size': 19, 'font-weight': 700, 'letter-spacing': 7 }, c).textContent = 'ANNO DOMINI MLIII · MXCIX';
    svg('text', { x: 0, y: 26, 'text-anchor': 'middle', fill: '#f6e7bf', stroke: '#3a1208', 'stroke-width': 1.4, 'paint-order': 'stroke', 'font-family': CAPS, 'font-size': 54, 'font-weight': 700, 'letter-spacing': 3 }, c).textContent = 'Primus Inter Pares';
    svg('text', { x: 0, y: H / 2 - 34, 'text-anchor': 'middle', fill: '#f0d48a', 'font-family': SERIF, 'font-size': 25, 'font-style': 'italic' }, c).textContent = 'Europa, Byzantium et Oriens';
  }

  // viewBox-based pan & zoom: mouse drag + wheel, one-finger drag + pinch on
  // touch. Returns { zoomAt, reset, cleanup }.
  function _enablePanZoom(root, vbStr) {
    const init = vbStr.split(/\s+/).map(Number);
    let vb = { x: init[0], y: init[1], w: init[2], h: init[3] };
    const home = { ...vb };
    const apply = () => root.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
    // the board is drawn whole and centred in its box ("meet"): a box of another shape (the full screen)
    // leaves room at two sides, and one screen pixel is the same number of units both ways
    const scale = () => { const r = root.getBoundingClientRect(), k = Math.max(vb.w / r.width, vb.h / r.height); return { r, sx: k, sy: k }; };
    const zoomAt = (cx, cy, factor) => {
      const { r, sx: k } = scale();
      const mx = vb.x + vb.w / 2 + (cx - r.left - r.width / 2) * k;
      const my = vb.y + vb.h / 2 + (cy - r.top - r.height / 2) * k;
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
      // the smallest view, of the board's own shape, that holds this part of it
      fit: (x0, y0, x1, y1) => {
        const w = Math.min(home.w, Math.max(x1 - x0, (y1 - y0) * home.w / home.h)), h = w * home.h / home.w;
        const at = (a, b, size, from, all) => Math.min(from + all - size, Math.max(from, (a + b - size) / 2));
        vb = { x: at(x0, x1, w, home.x, home.w), y: at(y0, y1, h, home.y, home.h), w, h }; apply();
      },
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
    // Full screen: the whole board section (the map with its place panel),
    // by the Fullscreen API where there is one, else filling the window
    // (iPhone Safari has no Fullscreen API for anything but video).
    const target = container.closest('[id$="-section"]') || container;
    // (a page laid out as a table, tm-shell.js, fills the screen whole: the map with its panel and the hand)
    mk('⤢', 'Full screen', () => (container.dataset.full === 'table' && window.castleTableMode ? window.castleTableMode() : _toggleFull(target)));
    container.appendChild(box);
    return box;
  }
  function _toggleFull(el) {
    const fs = document.fullscreenElement || document.webkitFullscreenElement;
    if (fs) { (document.exitFullscreen || document.webkitExitFullscreen).call(document); return; }
    if (el.classList.contains('map-max')) { _unmax(el); return; }
    const req = el.requestFullscreen || el.webkitRequestFullscreen;
    const max = () => { el.classList.add('map-max'); document.body.classList.add('map-max-on'); };
    if (!req) { max(); return; }
    try { const p = req.call(el); if (p && p.catch) p.catch(max); } catch (e) { max(); }
  }
  function _unmax(el) { el.classList.remove('map-max'); document.body.classList.remove('map-max-on'); }
  document.addEventListener('keydown', (e) => {
    if (e.key === 'Escape') document.querySelectorAll('.map-max').forEach(_unmax);
  });

  function _renderLegend() { /* legend removed — kept as no-op for back-compat */ }

  // pan/zoom and the zoom buttons are shared with the Tanto Monta board
  // One counter as a small inline SVG (panels, off-board boxes).
  function chip(m, powers, h = 30) {
    const col = m.kind === 'antipope' ? (powers[m.power] || ANTIPOPE_COLOR) : (powers[m.power] || DEFAULT_POWER_COLOR);
    const wide = m.kind === 'ship';
    const vb = wide ? '-28 -20 58 42' : '-25 -25 52 52';
    const root = document.createElementNS(SVGNS, 'svg');
    root.setAttribute('viewBox', vb);
    root.setAttribute('height', h); root.setAttribute('width', Math.round(h * (wide ? 58 / 42 : 1)));
    root.setAttribute('class', 'pip-chip');
    const g = svg('g', {}, root);
    if (m.kind === 'fortification') _fortressGlyph(g, 20, '#8f8a82'); else _drawCounter(g, m, col, powers);
    return root.outerHTML;
  }

  window.PipBoard = { render, chip, enablePanZoom: _enablePanZoom, addZoomControls: _addZoomControls };
})();
