/* DroneX map-grid interaction. Visual selection is independent of controller task state. */
(function (root) {
  'use strict';
  const L = root.L;
  const normal = { color: '#61748a', weight: 0.65, opacity: 0.65, fillOpacity: 0.006 };
  const selectedStyle = { color: '#2563eb', weight: 2.4, opacity: 1, fillColor: '#2563eb', fillOpacity: 0.17 };
  const investigatingStyle = { color: '#d48a2d', weight: 3, opacity: 1, fillColor: '#f59e0b', fillOpacity: 0.24 };

  async function mount(map) {
    const group = L.layerGroup().addTo(map);
    const canvas = L.canvas({ padding: 0.3 });
    const cells = new Map();
    let selected = null;
    let investigating = null;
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
    function drawStyles(previousSelection, previousInvestigation) {
      const affected = new Set([previousSelection, previousInvestigation, selected, investigating]);
      for (const id of affected) {
        if (!id || !cells.has(id)) continue;
        cells.get(id).polygon.setStyle(id === investigating ? investigatingStyle :
          id === selected ? selectedStyle : normal);
      }
      if (selected && cells.has(selected)) cells.get(selected).polygon.bringToFront();
      if (investigating && cells.has(investigating)) cells.get(investigating).polygon.bringToFront();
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
