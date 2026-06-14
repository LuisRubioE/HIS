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
  const SEA_STROKE = 'rgba(70,130,180,.5)';

  function svg(tag, attrs, parent) {
    const n = document.createElementNS(SVGNS, tag);
    for (const k in attrs) n.setAttribute(k, attrs[k]);
    if (parent) parent.appendChild(n);
    return n;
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
    const r = 15;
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

    // Ports: small blue markers offset around the city, tooltip = sea zone.
    (city.ports || []).forEach((p, i) => {
      const angle = -Math.PI / 4 + i * (Math.PI / 4);
      const px = Math.cos(angle) * (r + 7), py = Math.sin(angle) * (r + 7);
      const port = svg('circle', {
        cx: px, cy: py, r: 4.5, fill: '#2980b9', stroke: '#fff', 'stroke-width': 1,
        class: 'pip-port',
      }, node);
      const sea = (def.seaZones || []).find(s => s.id === p.sea);
      svg('title', {}, port).textContent = `Port → ${sea ? sea.name : p.sea}`;
    });

    // Label: inside the box for a region, below the shape for a city.
    const label = svg('text', isRegion
      ? { x: 0, y: 5, 'text-anchor': 'middle', class: 'pip-city-label', fill: '#ffffff', 'font-size': 14, 'font-weight': 700 }
      : { x: 0, y: r + 18, 'text-anchor': 'middle', class: 'pip-city-label', fill: '#e8e8e8', 'font-size': 13, 'font-weight': 600 },
    node);
    label.textContent = city.name;
    svg('title', {}, node).textContent = city.name;
    return node;
  }

  function render(container, def) {
    container.innerHTML = '';
    const vb = def.viewBox || '0 0 1200 800';
    const root = svg('svg', {
      class: 'pip-board-svg', viewBox: vb, preserveAspectRatio: 'xMidYMid meet',
      width: '100%', style: 'display:block;background:#0e1320;border-radius:8px;cursor:grab',
    }, container);

    const byId = Object.fromEntries((def.cities || []).map(c => [c.id, c]));

    // 1) Sea zones (background).
    const seaG = svg('g', { class: 'pip-seas' }, root);
    (def.seaZones || []).forEach(s => {
      if (s.points) {
        const poly = svg('polygon', { points: s.points, fill: SEA_FILL, stroke: SEA_STROKE, 'stroke-width': 1.5, 'stroke-dasharray': '6 4' }, seaG);
        svg('title', {}, poly).textContent = s.name;
      }
      if (s.label) {
        const t = svg('text', {
          x: s.label[0], y: s.label[1], 'text-anchor': 'middle',
          fill: 'rgba(150,190,230,.85)', 'font-size': 16, 'font-style': 'italic', 'font-weight': 600,
        }, seaG);
        t.textContent = s.name;
      }
    });

    // 2) Edges (under cities). Dashed = pass.
    const edgeG = svg('g', { class: 'pip-edges' }, root);
    (def.edges || []).forEach(e => {
      const a = byId[e.from], b = byId[e.to];
      if (!a || !b) return;
      const isPass = e.type === 'pass';
      const ln = svg('line', {
        x1: a.x, y1: a.y, x2: b.x, y2: b.y,
        stroke: isPass ? '#caa45a' : '#6b7280',
        'stroke-width': isPass ? 3 : 3.5,
        'stroke-linecap': 'round',
      }, edgeG);
      if (isPass) ln.setAttribute('stroke-dasharray', '9 7');
      svg('title', {}, ln).textContent = isPass ? `${a.name} ↔ ${b.name} (pass)` : `${a.name} ↔ ${b.name}`;
    });

    // 3) Cities (on top).
    const cityG = svg('g', { class: 'pip-cities' }, root);
    (def.cities || []).forEach(c => renderCity(cityG, c, def));

    _enablePanZoom(root, vb);
    _renderLegend(container, def);
    return root;
  }

  // Simple viewBox-based pan (drag) and zoom (wheel).
  function _enablePanZoom(root, vbStr) {
    const init = vbStr.split(/\s+/).map(Number);
    let vb = { x: init[0], y: init[1], w: init[2], h: init[3] };
    const apply = () => root.setAttribute('viewBox', `${vb.x} ${vb.y} ${vb.w} ${vb.h}`);
    let drag = null;
    root.addEventListener('mousedown', (e) => { drag = { x: e.clientX, y: e.clientY, vx: vb.x, vy: vb.y }; root.style.cursor = 'grabbing'; });
    window.addEventListener('mouseup', () => { drag = null; root.style.cursor = 'grab'; });
    window.addEventListener('mousemove', (e) => {
      if (!drag) return;
      const rect = root.getBoundingClientRect();
      const sx = vb.w / rect.width, sy = vb.h / rect.height;
      vb.x = drag.vx - (e.clientX - drag.x) * sx;
      vb.y = drag.vy - (e.clientY - drag.y) * sy;
      apply();
    });
    root.addEventListener('wheel', (e) => {
      e.preventDefault();
      const rect = root.getBoundingClientRect();
      const mx = vb.x + (e.clientX - rect.left) / rect.width * vb.w;
      const my = vb.y + (e.clientY - rect.top) / rect.height * vb.h;
      const factor = e.deltaY < 0 ? 0.88 : 1.14;
      vb.w *= factor; vb.h *= factor;
      vb.x = mx - (mx - vb.x) * factor;
      vb.y = my - (my - vb.y) * factor;
      apply();
    }, { passive: false });
  }

  function _renderLegend(container, def) {
    const legend = document.createElement('div');
    legend.className = 'pip-legend';
    const swatches = Object.entries(def.powers || {}).map(([id, color]) =>
      `<span class="pip-legend-item"><span class="pip-swatch" style="background:${color}"></span>${id}</span>`
    ).join('');
    legend.innerHTML = `
      <div class="pip-legend-row">${swatches}</div>
      <div class="pip-legend-row pip-legend-shapes">
        <span class="pip-legend-item">● space</span>
        <span class="pip-legend-item">■ key</span>
        <span class="pip-legend-item">★ fortress</span>
        <span class="pip-legend-item">— road</span>
        <span class="pip-legend-item">- - pass</span>
        <span class="pip-legend-item" style="color:#2980b9">● port</span>
      </div>`;
    container.appendChild(legend);
  }

  window.PipBoard = { render };
})();
