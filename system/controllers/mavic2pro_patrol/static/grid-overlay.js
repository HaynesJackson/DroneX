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
  const transparent = {stroke:false, opacity:0, fillOpacity:0};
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

  // Grid IDs follow grid_cells.py: column letters followed by 1-based row.
  function cellLabel(row, col) {
    if (!Number.isInteger(row) || row < 0 || !Number.isInteger(col) || col < 0) return '';
    let name = '';
    for (let n = col + 1; n > 0; n = Math.floor((n - 1) / 26)) {
      name = String.fromCharCode(65 + (n - 1) % 26) + name;
    }
    return name + (row + 1);
  }

  function inRectangle(point, a, b) {
    return point.x >= Math.min(a.x, b.x) && point.x <= Math.max(a.x, b.x) &&
      point.y >= Math.min(a.y, b.y) && point.y <= Math.max(a.y, b.y);
  }

  function inPolygon(point, corners) {
    let inside = false;
    for (let i = 0, j = corners.length - 1; i < corners.length; j = i++) {
      const a = corners[i], b = corners[j];
      if ((a.y > point.y) !== (b.y > point.y) &&
          point.x < (b.x - a.x) * (point.y - a.y) / (b.y - a.y) + a.x) inside = !inside;
    }
    return inside;
  }

  function mount(map) {
    const group = L.layerGroup().addTo(map);
    const cellLayer = L.layerGroup().addTo(group);
    const blockedLayer = L.layerGroup().addTo(group);
    const batchLayer = L.layerGroup().addTo(group);
    const batchPane = map.createPane('dronexBatchSelection');
    batchPane.style.zIndex = 455;
    batchPane.style.pointerEvents = 'none';
    const investigationLayer = L.layerGroup().addTo(map);
    const batch = new Set();
    const container = map.getContainer();
    let gesture = null;
    let selectMode = false;
    let restoreMap = [];
    let investigationKey = '';
    let run = null;
    const rectangle = document.createElement('div');
    rectangle.className = 'fs-drag-preview';
    rectangle.hidden = true;
    container.appendChild(rectangle);
    function renderBatch() {
      batchLayer.clearLayers();
      for (const id of batch) {
        L.polygon(cells.get(id).cell.corners_wgs84, {
          color: '#2563eb', weight: 3, fill: false, interactive: false, pane: 'dronexBatchSelection'
        }).addTo(batchLayer);
      }
      const picked = [...batch].map(id => cells.get(id).cell)
        .sort((a, b) => a.row - b.row || a.col - b.col);
      root.dispatchEvent(new CustomEvent('dronex-batch-selection', {detail: picked}));
    }
    function clearBatch() {
      if (!batch.size) return;
      batch.clear();
      renderBatch();
    }
    function cancelGesture() {
      if (gesture && container.hasPointerCapture?.(gesture.id)) container.releasePointerCapture(gesture.id);
      gesture = null;
      rectangle.hidden = true;
    }
    function setSelectMode(on) {
      if (on === selectMode) return;
      selectMode = on && visible && !report;
      container.classList.toggle('fs-area-selecting', selectMode);
      if (selectMode) {
        restoreMap = [map.dragging, map.boxZoom].filter(handler => handler?.enabled());
        for (const handler of restoreMap) handler.disable();
      } else {
        cancelGesture();
        for (const handler of restoreMap) handler.enable();
        restoreMap = [];
      }
    }
    function down(event) {
      if (!selectMode || gesture || event.button !== 0 || event.shiftKey ||
          event.target.closest('.leaflet-control, .leaflet-marker-icon, .leaflet-popup')) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      const point = map.mouseEventToContainerPoint(event);
      gesture = {start: point, id: event.pointerId};
      container.setPointerCapture?.(event.pointerId);
    }
    function move(event) {
      if (!gesture || event.pointerId !== gesture.id) return;
      event.preventDefault();
      const point = map.mouseEventToContainerPoint(event);
      const start = gesture.start;
      rectangle.hidden = false;
      Object.assign(rectangle.style, {
        left: Math.min(point.x, start.x) + 'px', top: Math.min(point.y, start.y) + 'px',
        width: Math.abs(point.x - start.x) + 'px', height: Math.abs(point.y - start.y) + 'px',
      });
    }
    function toggleCell(id) {
      if (batch.has(id)) batch.delete(id);
      else batch.add(id);
    }
    function up(event) {
      if (!gesture || event.pointerId !== gesture.id) return;
      event.preventDefault();
      event.stopImmediatePropagation();
      const end = map.mouseEventToContainerPoint(event);
      const start = gesture.start;
      cancelGesture();
      if (Math.hypot(end.x - start.x, end.y - start.y) < 5) {
        for (const [id, {cell}] of cells) {
          if (inPolygon(end, cell.corners_wgs84.map(point => map.latLngToContainerPoint(point)))) {
            toggleCell(id);
            break;
          }
        }
      } else {
        for (const [id, {cell, polygon}] of cells) {
          const center = map.latLngToContainerPoint(cell.center_wgs84 || polygon.getBounds().getCenter());
          if (inRectangle(center, start, end)) batch.add(id);
        }
      }
      renderBatch();
    }
    const pointerHandlers = {pointerdown: down, pointermove: move, pointerup: up,
      pointercancel: cancelGesture, lostpointercapture: cancelGesture};
    for (const [name, listener] of Object.entries(pointerHandlers)) container.addEventListener(name, listener, true);
    map.on('zoomstart', cancelGesture);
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
    let heatmapToggle = null;
    let report = false;
    let liveHeatmapVisible = true;
    let latestLiveProbabilities = null;
    let geometry = null;
    let liveGeometry = null;
    let archived = false;
    let archivedGeometry = null;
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
    // Explicitly restore stroke and dash defaults on every redraw: Leaflet merges styles.
    function styleFor(id) {
      return {stroke:true, dashArray:null, ...cellStyleFor(id)};
    }
    function cellStyleFor(id) {
      const base = visible ? normal : transparent;
      if (id === investigating) return visible ? investigatingStyle : transparent;
      if (id === selected) return visible ? selectedStyle : transparent;
      if (id === searchTarget) return visible ? targetStyle : transparent;
      if (excluded.has(id)) return visible ? excludedStyle : transparent;
      if (blocked.has(id)) return visible ? blockedStyle : transparent;
      if (completed.has(id)) return visible ? completedStyle : transparent;
      if (priorityOrder.has(id)) return visible ? priorityStyle : transparent;
      if (plausible) {
        if (!plausible.has(id)) return visible ? outsideStyle : transparent;
        if (!probabilityVisible) return base;
        const [row, col] = id.split(':').map(Number);
        const normalized = latestProbabilities[row][col] / remainingTotal;
        const ratio = remainingMaximum === remainingMinimum ? 1
          : (normalized - remainingMinimum) / (remainingMaximum - remainingMinimum);
        const style = probabilityStyle(ratio);
        return visible ? style : {...style, stroke:false, opacity:0};
      }
      return base;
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
      latestLiveProbabilities = event.detail?.probabilities;
      if (!report) setPlausibleArea(latestLiveProbabilities);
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
      if (report) return;
      const detail = event.detail || {};
      const t = detail.telemetry;
      if ((t?.run_id ?? null) !== run) {
        run = t?.run_id ?? null;
        clearBatch();
        setSelectMode(false);
        const previous = selected;
        selected = null;
        drawStyles(previous, investigating);
      }
      if (!detail.connected || t?.detection_pending || t?.current_task === 'return_home' ||
          !['searching', 'investigating'].includes(t?.mission_state)) setSelectMode(false);
      updateGuidance(t || {});
      const active = detail.connected && t?.current_task === 'investigate' &&
        t.mission_state === 'investigating' ? t.investigation : null;
      setInvestigation(active?.center_local, !!active);
      const signature = JSON.stringify(active || null);
      if (signature === investigationKey) return;
      investigationKey = signature;
      investigationLayer.clearLayers();
      const point = active?.center_wgs84;
      if (Array.isArray(point) && point.length === 2 && point.every(Number.isFinite) &&
          Number.isFinite(active.radius) && active.radius > 0) {
        L.circle(point, {radius: active.radius, color: '#956019', dashArray: '6 5',
          fillOpacity: .13, interactive: false, className: 'dronex-investigation-radius'}).addTo(investigationLayer);
        L.circleMarker(point, {radius: 5, color: '#956019', fillOpacity: 1,
          className: 'dronex-investigation-center'}).bindTooltip('Active investigation center').addTo(investigationLayer);
      }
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
          if (visible) {
            blockedLayer.addTo(group);
            batchLayer.addTo(group);
          } else {
            group.removeLayer(blockedLayer);
            group.removeLayer(batchLayer);
            setSelectMode(false);
            clearBatch();
            root.dispatchEvent(new CustomEvent('dronex-cancel-batch'));
          }
          renderVisibility();
          toggle.textContent = visible ? 'Hide grid' : 'Show grid';
          toggle.setAttribute('aria-pressed', String(visible));
        });
        heatmapToggle = document.createElement('button');
        heatmapToggle.type = 'button';
        heatmapToggle.className = 'dronex-grid-toggle';
        heatmapToggle.textContent = 'Hide heatmap';
        heatmapToggle.setAttribute('aria-label', 'Toggle probability heatmap');
        heatmapToggle.setAttribute('aria-pressed', 'true');
        outer.appendChild(heatmapToggle);
        heatmapToggle.addEventListener('click', () => {
          setHeatmap(!probabilityVisible);
          if (!report) liveHeatmapVisible = probabilityVisible;
        });
        return outer;
      }
    });
    function setHeatmap(on) {
      probabilityVisible = on;
      if (heatmapToggle) {
        heatmapToggle.textContent = on ? 'Hide heatmap' : 'Show heatmap';
        heatmapToggle.setAttribute('aria-pressed', String(on));
      }
      renderVisibility();
    }

    function renderVisibility() {
      if (visible || probabilityVisible) group.addTo(map);
      else map.removeLayer(group);
      for (const [id, cell] of cells) cell.polygon.setStyle({dashArray:null, ...styleFor(id)});
    }

    const control = new Control().addTo(map);
    function normalizeGeometry(data) {
      if (!Array.isArray(data?.cells) ||
          data.cells.length !== data.num_rows * data.num_cols ||
          !(data.cell_size > 0)) throw Error('Invalid grid geometry');
      const first = data.cells.find(c => c.row === 0 && c.col === 0);
      if (!first || !Array.isArray(first.center_local) || !first.center_local.every(Number.isFinite) ||
          first.center_local.length !== 2) {
        throw Error('Grid origin cell unavailable');
      }
      for (const cell of data.cells) {
        if (!Number.isInteger(cell.row) || !Number.isInteger(cell.col) ||
            !Array.isArray(cell.corners_wgs84) || cell.corners_wgs84.length !== 4 ||
            !cell.corners_wgs84.every(point => Array.isArray(point) && point.length === 2 && point.every(Number.isFinite)) ||
            !Array.isArray(cell.center_local) || cell.center_local.length !== 2) {
          throw Error('Malformed cell geometry');
        }
      }
      // Both report and live geometry record cell centers.
      return {...data, origin_x: first.center_local[0] - data.cell_size / 2,
        origin_y: first.center_local[1] - data.cell_size / 2};
    }
    function useGeometry(data) {
      if (geometry === data) return;
      geometry = data;
      cellLayer.clearLayers();
      blockedLayer.clearLayers();
      areaLayer.clearLayers();
      cells.clear();
      plausible = null;
      for (const cell of geometry?.cells || []) {
        const polygon = L.polygon(cell.corners_wgs84, {...normal, renderer:canvas, interactive:true}).addTo(cellLayer);
        const id = key(cell.row,cell.col);
        cells.set(id, {polygon,cell});
        polygon.on('click', () => {
          if (!visible || report || selectMode) return;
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
      if (geometry && !archived) root.dispatchEvent(new CustomEvent('dronex-grid-ready', {
        detail:{rows:geometry.num_rows,cols:geometry.num_cols,size:geometry.cell_size}
      }));
    }
    let geometryRequest = null;
    async function loadLiveGeometry() {
      if (geometryRequest) return;
      const request = geometryRequest = new AbortController();
      const timeout = setTimeout(() => request.abort(), 5000);
      try {
        const response = await fetch('/grid_cells', {cache:'no-store', signal:request.signal});
        if (!response.ok) throw Error('Grid endpoint returned ' + response.status);
        liveGeometry = normalizeGeometry(await response.json());
        if (!destroyed && !archived) useGeometry(liveGeometry);
      } catch (error) {
        if (!destroyed) {
          console.error('DroneX grid unavailable:', error);
          root.dispatchEvent(new CustomEvent('dronex-grid-error', {detail:error.message}));
        }
      } finally {
        clearTimeout(timeout);
        geometryRequest = null;
      }
    }
    loadLiveGeometry();
    return {
      getSelectedCell: () => selected && cells.get(selected)?.cell,
      setSelectMode,
      clearBatch,
      toggleBatchLabel(label) {
        if (!visible || report || !selectMode) return false;
        for (const [id, {cell}] of cells) {
          if (cellLabel(cell.row, cell.col) !== label) continue;
          toggleCell(id);
          renderBatch();
          return true;
        }
        return false;
      },
      locate(row, col) {
        const point = cells.get(key(row, col))?.cell.center_wgs84;
        const polygon = cells.get(key(row, col))?.polygon;
        if (polygon) map.panTo(point || polygon.getBounds().getCenter());
      },
      showResults(enabled, snapshot, archiveRun) {
        if (!enabled && !report) return;
        archiveRun = archiveRun || false;
        const archiveChanged = archiveRun !== archived;
        if (enabled !== report || archiveChanged) setHeatmap(enabled ? false : liveHeatmapVisible);
        archived = archiveRun || false;
        report = enabled;
        setSelectMode(false);
        clearBatch();
        investigationLayer.clearLayers();
        investigationKey = '';
        const previouslySelected = selected;
        const previouslyInvestigating = investigating;
        selected = null;
        setInvestigation(null, false);
        if (archiveChanged || (archived && archivedGeometry !== snapshot?.grid)) {
          archivedGeometry = archived ? snapshot?.grid : null;
          let nextGeometry = archived ? null : liveGeometry;
          if (archivedGeometry) {
            try { nextGeometry = normalizeGeometry(archivedGeometry); }
            catch (error) { console.warn('Archived grid unavailable:', error); }
          }
          useGeometry(nextGeometry);
          if (!archived && !liveGeometry) loadLiveGeometry();
        }
        updateGuidance(enabled ? (snapshot || {}) : {});
        drawStyles(previouslySelected, previouslyInvestigating);
        setPlausibleArea(enabled ? snapshot?.probabilities : latestLiveProbabilities);
        if (heatmapToggle) heatmapToggle.disabled = enabled && !plausible;
      },
      destroy() {
        destroyed = true;
        geometryRequest?.abort();
        root.removeEventListener('dronex-telemetry', onTelemetry);
        root.removeEventListener('dronex-search-area', onSearchArea);
        setSelectMode(false);
        for (const [name, listener] of Object.entries(pointerHandlers)) container.removeEventListener(name, listener, true);
        map.off('zoomstart', cancelGesture);
        rectangle.remove();
        investigationLayer.remove();
        group.remove(); areaLayer.remove(); control.remove();
      }
    };
  }
  root.DroneXGrid = {mount, cellLabel, inRectangle, plausibleKeys, withHolesFilled, boundarySegments, probabilityStyle};
  if (typeof module !== 'undefined') module.exports = root.DroneXGrid;
})(globalThis);
