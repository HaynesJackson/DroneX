/* DroneX map-grid interaction. Visual selection is independent of controller task state. */
(function (root) {
  'use strict';
  const L = root.L;
  const normal = { color: '#61748a', weight: 0.65, opacity: 0.65, fillColor: '#94a3b8', fillOpacity: 0.006 };
  const selectedStyle = { color: '#2563eb', weight: 2.4, opacity: 1, fillColor: '#2563eb', fillOpacity: 0.17 };
  const investigatingStyle = { color: '#d48a2d', weight: 3, opacity: 1, fillColor: '#f59e0b', fillOpacity: 0.24 };
  const targetStyle = { color: '#1d4ed8', weight: 2, opacity: 1, fillColor: '#3b82f6', fillOpacity: 0.25 };
  const priorityStyle = { color: '#d97706', weight: 1.8, opacity: 1, fillColor: '#f59e0b', fillOpacity: 0.24 };
  const excludedStyle = { color: '#dc2626', weight: 1.8, opacity: 1, fillColor: '#ef4444', fillOpacity: 0.24 };
  const completedStyle = { color: '#15803d', weight: 1, opacity: 0.9, fillColor: '#22c55e', fillOpacity: 0.58 };
  const blockedStyle = { color: '#334155', weight: 1.5, opacity: 0.95, dashArray: '4 2', fillColor: '#64748b', fillOpacity: 0.42 };
  // Zero-probability cells are neutral grey, distinct from completed and blocked cells.
  const outsideStyle = { color: '#6b7280', weight: 0.65, opacity: 0.7, fillColor: '#9ca3af', fillOpacity: 0.4 };
  const areaOutlineStyle = { color: '#7c3aed', weight: 3, opacity: 0.95, interactive: false };

  // ratio is min/max-scaled across the remaining cells. Hue 60 = yellow, 0 = red.
  function probabilityStyle(ratio) {
    const hue = Math.round(60 * (1 - Math.min(Math.max(ratio, 0), 1)));
    const fill = 'hsl(' + hue + ', 85%, 45%)';
    return { color: fill, weight: 0.6, opacity: 0.7, fillColor: fill, fillOpacity: 0.35 };
  }

  // Set of "row:col" keys with probability > 0, or null if the grid shape is wrong.
  function plausibleKeys(probabilities, rows, cols) {
    if (!Array.isArray(probabilities) || probabilities.length !== rows) return null;
    const keys = new Set();
    for (let row = 0; row < rows; row++) {
      const values = probabilities[row];
      if (!Array.isArray(values) || values.length !== cols) return null;
      for (let col = 0; col < cols; col++) {
        if (Number.isFinite(values[col]) && values[col] > 0) keys.add(row + ':' + col);
      }
    }
    return keys;
  }

  // Plausible cells plus zero cells fully enclosed by them (e.g. a lake), so the outline skips holes.
  function withHolesFilled(keys, rows, cols) {
    const outside = new Set();
    const queue = [];
    for (let row = 0; row < rows; row++) {
      for (let col = 0; col < cols; col++) {
        const id = row + ':' + col;
        if ((row === 0 || col === 0 || row === rows - 1 || col === cols - 1) && !keys.has(id)) {
          outside.add(id); queue.push([row, col]);
        }
      }
    }
    while (queue.length) {
      const [row, col] = queue.pop();
      for (const [r, c] of [[row - 1, col], [row + 1, col], [row, col - 1], [row, col + 1]]) {
        const id = r + ':' + c;
        if (r < 0 || c < 0 || r >= rows || c >= cols || keys.has(id) || outside.has(id)) continue;
        outside.add(id); queue.push([r, c]);
      }
    }
    const filled = new Set();
    for (let row = 0; row < rows; row++) {
      for (let col = 0; col < cols; col++) {
        if (!outside.has(row + ':' + col)) filled.add(row + ':' + col);
      }
    }
    return filled;
  }

  // Edges between plausible and non-plausible cells. corners = [SW, SE, NE, NW] (row 0 = south).
  function boundarySegments(keys, cornersFor) {
    const segments = [];
    for (const id of keys) {
      const [row, col] = id.split(':').map(Number);
      const c = cornersFor(row, col);
      if (!c) continue;
      if (!keys.has((row - 1) + ':' + col)) segments.push([c[0], c[1]]);
      if (!keys.has(row + ':' + (col + 1))) segments.push([c[1], c[2]]);
      if (!keys.has((row + 1) + ':' + col)) segments.push([c[2], c[3]]);
      if (!keys.has(row + ':' + (col - 1))) segments.push([c[3], c[0]]);
    }
    return segments;
  }

  async function mount(map) {
    const group = L.layerGroup().addTo(map);
    const blockedLayer = L.layerGroup().addTo(group);
    const canvas = L.canvas({ padding: 0.3 });
    const cells = new Map();
    let selected = null;
    let investigating = null;
    let searchTarget = null;
    let priorityOrder = new Map();
    let excluded = new Set();
    let blocked = new Set();
    let completed = new Set();
    let guidanceSignature = '';
    let latestGuidanceState = {};
    let visible = true;
    let probabilityVisible = true;
    let geometry = null;
    let destroyed = false;
    let plausible = null;          // null = no accepted mission, so no probability shading
    let latestProbabilities = null;
    let remainingTotal = 0;
    let remainingMinimum = 0;
    let remainingMaximum = 0;
    // Own pane above the cells; pointer-events off so clicks reach the cells below.
    const areaPane = map.createPane('dronexSearchArea');
    areaPane.style.zIndex = 450;
    areaPane.style.pointerEvents = 'none';
    const areaLayer = L.layerGroup().addTo(map);

    const key = (row, col) => row + ':' + col;
    function cellAt(center) {
      if (!geometry || !Array.isArray(center) || center.length !== 2 ||
          !center.every(Number.isFinite)) return null;
      const col = Math.floor((center[0] - geometry.origin_x) / geometry.cell_size);
      const row = Math.floor((center[1] - geometry.origin_y) / geometry.cell_size);
      if (row < 0 || row >= geometry.num_rows || col < 0 || col >= geometry.num_cols) return null;
      return key(row, col);
    }
    function styleFor(id) {
      if (id === investigating) return investigatingStyle;
      if (id === selected) return selectedStyle;
      if (id === searchTarget) return targetStyle;
      if (excluded.has(id)) return excludedStyle;
      if (blocked.has(id)) return blockedStyle;
      if (completed.has(id)) return completedStyle;
      if (priorityOrder.has(id)) return priorityStyle;
      if (plausible) {
        if (!plausible.has(id)) return outsideStyle;
        if (!probabilityVisible) return normal;
        const [row, col] = id.split(':').map(Number);
        const normalized = latestProbabilities[row][col] / remainingTotal;
        const ratio = remainingMaximum === remainingMinimum ? 1
          : (normalized - remainingMinimum) / (remainingMaximum - remainingMinimum);
        return probabilityStyle(ratio);
      }
      return normal;
    }
    function drawBlockedMarkers() {
      blockedLayer.clearLayers();
      for (const id of blocked) {
        const cell = cells.get(id)?.cell;
        if (!cell || !Array.isArray(cell.corners_wgs84)) continue;
        const corners = cell.corners_wgs84;
        const markerStyle = {
          color: '#ffffff', weight: 6, opacity: 0.95, lineCap: 'round',
          interactive: false, bubblingMouseEvents: false
        };
        const crossStyle = {
          ...markerStyle, color: '#dc2626', weight: 4, pane: 'overlayPane'
        };
        L.polyline([corners[0], corners[2]], markerStyle).addTo(blockedLayer);
        L.polyline([corners[1], corners[3]], markerStyle).addTo(blockedLayer);
        L.polyline([corners[0], corners[2]], crossStyle).addTo(blockedLayer);
        L.polyline([corners[1], corners[3]], crossStyle).addTo(blockedLayer);
      }
    }
    function recalculateRemainingScale() {
      const values = [];
      remainingTotal = 0;
      if (!plausible || !latestProbabilities) {
        remainingMinimum = remainingMaximum = 0;
        return;
      }
      for (const id of plausible) {
        if (completed.has(id) || excluded.has(id) || blocked.has(id)) continue;
        const [row, col] = id.split(':').map(Number);
        const probability = latestProbabilities[row][col];
        if (!Number.isFinite(probability) || probability <= 0) continue;
        values.push(probability);
        remainingTotal += probability;
      }
      if (!remainingTotal || !values.length) {
        remainingMinimum = remainingMaximum = 0;
        return;
      }
      let minimum = Infinity;
      let maximum = 0;
      for (const probability of values) {
        minimum = Math.min(minimum, probability);
        maximum = Math.max(maximum, probability);
      }
      remainingMinimum = minimum / remainingTotal;
      remainingMaximum = maximum / remainingTotal;
    }
    function setPlausibleArea(probabilities) {
      latestProbabilities = probabilities || null;
      if (!geometry || !cells.size) return;   // applied once the grid finishes loading
      plausible = probabilities
        ? plausibleKeys(probabilities, geometry.num_rows, geometry.num_cols) : null;
      if (probabilities && !plausible) console.warn('Probability map does not match the grid.');
      recalculateRemainingScale();
      areaLayer.clearLayers();
      if (plausible && plausible.size) {
        const segments = boundarySegments(
          withHolesFilled(plausible, geometry.num_rows, geometry.num_cols),
          (row, col) => cells.get(key(row, col))?.cell.corners_wgs84);
        L.polyline(segments, {...areaOutlineStyle, pane: 'dronexSearchArea'}).addTo(areaLayer);
      }
      for (const [id, cell] of cells) cell.polygon.setStyle(styleFor(id));
    }
    function onSearchArea(event) {
      setPlausibleArea(event.detail?.probabilities);
    }
    root.addEventListener('dronex-search-area', onSearchArea);
    function drawStyles(previousSelection, previousInvestigation) {
      const affected = new Set([previousSelection, previousInvestigation, selected, investigating]);
      for (const id of affected) {
        if (!id || !cells.has(id)) continue;
        cells.get(id).polygon.setStyle(styleFor(id));
      }
      if (selected && cells.has(selected)) cells.get(selected).polygon.bringToFront();
      if (investigating && cells.has(investigating)) cells.get(investigating).polygon.bringToFront();
    }
    function updateGuidance(state) {
      latestGuidanceState = state || {};
      const priorities = Array.isArray(state.prioritized_cells) ? state.prioritized_cells : [];
      const exclusions = Array.isArray(state.excluded_cells) ? state.excluded_cells : [];
      const completions = Array.isArray(state.completed_cells) ? state.completed_cells : [];
      const blockedCells = Array.isArray(state.blocked_cells) ? state.blocked_cells : [];
      const target = Array.isArray(state.search_target_cell) ? key(...state.search_target_cell) : null;
      const signature = JSON.stringify([priorities, exclusions, completions, blockedCells, target]);
      if (signature === guidanceSignature) return;
      guidanceSignature = signature;
      priorityOrder = new Map(priorities
        .filter(cell => Array.isArray(cell) && cell.length === 2)
        .map((cell, index) => [key(cell[0], cell[1]), index + 1]));
      excluded = new Set(exclusions
        .filter(cell => Array.isArray(cell) && cell.length === 2)
        .map(cell => key(cell[0], cell[1])));
      blocked = new Set(blockedCells
        .filter(cell => Array.isArray(cell) && cell.length === 2)
        .map(cell => key(cell[0], cell[1])));
      completed = new Set(completions
        .filter(cell => Array.isArray(cell) && cell.length === 2)
        .map(cell => key(cell[0], cell[1])));
      searchTarget = target;
      recalculateRemainingScale();
      drawBlockedMarkers();
      for (const [id, cell] of cells) {
        cell.polygon.setStyle(styleFor(id));
      }
      if (selected && cells.has(selected)) cells.get(selected).polygon.bringToFront();
      if (investigating && cells.has(investigating)) cells.get(investigating).polygon.bringToFront();
      if (searchTarget && cells.has(searchTarget)) cells.get(searchTarget).polygon.bringToFront();
    }
    function setInvestigation(center, isFresh) {
      const next = isFresh ? cellAt(center) : null;
      if (next === investigating) return;
      const previous = investigating;
      investigating = next;
      drawStyles(selected, previous);
      root.dispatchEvent(new CustomEvent('dronex-grid-active', {
        detail: { cell: investigating && cells.has(investigating) ? cells.get(investigating).cell : null }
      }));
    }
    function onTelemetry(event) {
      const detail = event.detail || {};
      const t = detail.telemetry;
      updateGuidance(t || {});
      setInvestigation(t && t.current_task === 'investigate' &&
        t.mission_state === 'investigating' ? t.active_investigation_center : null,
        Boolean(detail.connected));
    }
    root.addEventListener('dronex-telemetry', onTelemetry);

    const Control = L.Control.extend({
      options: { position: 'topright' },
      onAdd() {
        const outer = L.DomUtil.create('div', 'leaflet-bar');
        const toggle = document.createElement('button');
        toggle.type = 'button';
        toggle.className = 'dronex-grid-toggle';
        toggle.textContent = 'Hide grid';
        toggle.setAttribute('aria-label', 'Toggle ten-meter grid');
        toggle.setAttribute('aria-pressed', 'true');
        outer.appendChild(toggle);
        L.DomEvent.disableClickPropagation(outer);
        L.DomEvent.disableScrollPropagation(outer);
        toggle.addEventListener('click', () => {
          visible = !visible;
          if (visible) group.addTo(map);
          else map.removeLayer(group);
          toggle.textContent = visible ? 'Hide grid' : 'Show grid';
          toggle.setAttribute('aria-pressed', String(visible));
        });
        const heatmapToggle = document.createElement('button');
        heatmapToggle.type = 'button';
        heatmapToggle.className = 'dronex-grid-toggle';
        heatmapToggle.textContent = 'Hide heatmap';
        heatmapToggle.setAttribute('aria-label', 'Toggle probability heatmap');
        heatmapToggle.setAttribute('aria-pressed', 'true');
        outer.appendChild(heatmapToggle);
        heatmapToggle.addEventListener('click', () => {
          probabilityVisible = !probabilityVisible;
          heatmapToggle.textContent = probabilityVisible ? 'Hide heatmap' : 'Show heatmap';
          heatmapToggle.setAttribute('aria-pressed', String(probabilityVisible));
          for (const [id, cell] of cells) cell.polygon.setStyle(styleFor(id));
        });
        return outer;
      }
    });
    const control = new Control().addTo(map);
    try {
      const response = await fetch('/grid_cells', {cache:'no-store'});
      if (!response.ok) throw Error('Grid endpoint returned ' + response.status);
      geometry = await response.json();
      if (!Array.isArray(geometry.cells) ||
          geometry.cells.length !== geometry.num_rows * geometry.num_cols ||
          !(geometry.cell_size > 0)) throw Error('Invalid grid geometry');
      const first = geometry.cells.find(c => c.row === 0 && c.col === 0);
      if (!first || !Array.isArray(first.center_local) || first.center_local.length !== 2) {
        throw Error('Grid origin cell unavailable');
      }
      // The existing endpoint returns centers, not origin coordinates.
      geometry.origin_x = first.center_local[0] - geometry.cell_size / 2;
      geometry.origin_y = first.center_local[1] - geometry.cell_size / 2;
      if (destroyed) return {destroy() {}};
      for (const cell of geometry.cells) {
        if (!Number.isInteger(cell.row) || !Number.isInteger(cell.col) ||
            !Array.isArray(cell.corners_wgs84) || cell.corners_wgs84.length !== 4 ||
            !Array.isArray(cell.center_local) || cell.center_local.length !== 2) {
          throw Error('Malformed cell geometry');
        }
        const polygon = L.polygon(cell.corners_wgs84, {...normal, renderer:canvas, interactive:true}).addTo(group);
        const id = key(cell.row,cell.col);
        cells.set(id, {polygon,cell});
        polygon.on('click', () => {
          if (!visible) return;
          const previous = selected;
          selected = id;
          drawStyles(previous, investigating);
          root.dispatchEvent(new CustomEvent('dronex-grid-select', {detail:cell}));
        });
      }
      guidanceSignature = '';
      updateGuidance(latestGuidanceState);
      drawBlockedMarkers();
      setPlausibleArea(latestProbabilities);
      root.dispatchEvent(new CustomEvent('dronex-grid-ready', {
        detail:{rows:geometry.num_rows,cols:geometry.num_cols,size:geometry.cell_size}
      }));
    } catch (error) {
      console.error('DroneX grid unavailable:', error);
      root.dispatchEvent(new CustomEvent('dronex-grid-error', {detail:error.message}));
      group.remove();control.remove();
    }
    return {
      getSelectedCell: () => selected && cells.get(selected)?.cell,
      destroy() {
        destroyed = true;
        root.removeEventListener('dronex-telemetry', onTelemetry);
        root.removeEventListener('dronex-search-area', onSearchArea);
        group.remove(); areaLayer.remove(); control.remove();
      }
    };
  }
  root.DroneXGrid = {mount, plausibleKeys, withHolesFilled, boundarySegments, probabilityStyle};
  if (typeof module !== 'undefined') module.exports = root.DroneXGrid;
})(globalThis);
