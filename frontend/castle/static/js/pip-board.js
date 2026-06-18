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
      if (sea && sea.label) {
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
    const label = svg('text', {
      x: 0, y: labelY, 'text-anchor': 'middle', class: 'pip-city-label',
      fill: isRegion ? '#ffffff' : '#e8e8e8',
      'font-size': isRegion ? 14 : 13, 'font-weight': isRegion ? 700 : 600,
    }, node);
    label.textContent = city.name;
    svg('title', {}, node).textContent = city.name;
    return node;
  }

  let _activeCleanup = null;   // tear down the previous board's window listeners

  function render(container, def) {
    if (_activeCleanup) { _activeCleanup(); _activeCleanup = null; }
    container.innerHTML = '';
    container.style.position = 'relative';
    const vb = def.viewBox || '0 0 1200 800';
    const root = svg('svg', {
      class: 'pip-board-svg', viewBox: vb, preserveAspectRatio: 'xMidYMid meet',
      width: '100%', style: 'display:block;background:#0e1320;border-radius:8px;cursor:grab',
    }, container);

    const byId = Object.fromEntries((def.cities || []).map(c => [c.id, c]));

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

    // 3) Cities (on top).
    const cityG = svg('g', { class: 'pip-cities' }, root);
    (def.cities || []).forEach(c => renderCity(cityG, c, def));

    const ctrl = _enablePanZoom(root, vb);
    _activeCleanup = ctrl.cleanup;
    _addZoomControls(container, root, ctrl);
    return root;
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
    root.addEventListener('touchstart', onTStart, { passive: false });
    root.addEventListener('touchmove', onTMove, { passive: false });
    root.addEventListener('touchend', onTEnd);

    return {
      zoomAt, reset: () => { vb = { ...home }; apply(); },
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
