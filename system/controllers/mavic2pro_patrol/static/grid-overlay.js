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
  const completedStyle = { color: '#64748b', weight: 0.55, opacity: 0.5, fillColor: '#64748b', fillOpacity: 0.04 };

  async function mount(map) {
    const group = L.layerGroup().addTo(map);
    const canvas = L.canvas({ padding: 0.3 });
    const cells = new Map();
    let selected = null;
    let investigating = null;
    let searchTarget = null;
    let priorityOrder = new Map();
    let excluded = new Set();
    let completed = new Set();
    let guidanceSignature = '';
    let latestGuidanceState = {};
    let visible = true;
    let geometry = null;
    let destroyed = false;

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
      if (priorityOrder.has(id)) return priorityStyle;
      if (completed.has(id)) return completedStyle;
      return normal;
    }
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
      const target = Array.isArray(state.search_target_cell) ? key(...state.search_target_cell) : null;
      const signature = JSON.stringify([priorities, exclusions, completions, target]);
      if (signature === guidanceSignature) return;
      guidanceSignature = signature;
      priorityOrder = new Map(priorities
        .filter(cell => Array.isArray(cell) && cell.length === 2)
        .map((cell, index) => [key(cell[0], cell[1]), index + 1]));
      excluded = new Set(exclusions
        .filter(cell => Array.isArray(cell) && cell.length === 2)
        .map(cell => key(cell[0], cell[1])));
      completed = new Set(completions
        .filter(cell => Array.isArray(cell) && cell.length === 2)
        .map(cell => key(cell[0], cell[1])));
      searchTarget = target;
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
      destroy() { destroyed = true; root.removeEventListener('dronex-telemetry', onTelemetry); group.remove();control.remove(); }
    };
  }
  root.DroneXGrid = {mount};
})(window);
