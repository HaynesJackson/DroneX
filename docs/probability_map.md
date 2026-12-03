

## Terrain grid
1. `map_supervisor` reads the Webots floor dimensions and terrain features.
2. It divides the terrain into 10 m cells and labels each cell as grass, forest, water, or trail.
3. The row-major labels and grid bounds are saved to `terrain_grid.json` beside the map supervisor controller. Row 0 is the southernmost row.


## Accessibility Map
1.  Trail: 1
2.  Grass: 1.5
3.  Forest: 3
4.  Water: Impassable

## Travel budget (how far the person could have walked): 
    budget = walking speed (by age group) × mobility factor × weather factor × minutes since last seen

## Reachable area (Cheapest walking cost from LKP to each cell): 
1. Starting from LKP, Dijkstra (networkx) finds the cheapest walking cost to every cell within the budget. -> reachable area. 
2. LKP thats off the map or in water is rejected. 

## Probability map:
1. Each reachable cell gets a weight (1-(cost/budget)), so cells that are easier to reach are has higher probability. 
2. Weights are normalized to add up to 1. 
3. Unreachable cells are 0. 

## Display
Each nonzero-probability cell is converted into a latitude/longitude rectangle (pyproj) for the frontend to draw on Leaflet.

### Plausible search area on the UI map (PBI #144)
The plausible search area is every cell with probability > 0. The Operator UI shows it on the 10 m grid overlay (`static/grid-overlay.js`):

- Uncompleted searchable cells are shaded from yellow (lowest remaining likelihood) to red (highest). The UI divides each cell's probability by the sum of probabilities for all remaining searchable cells, then maps the minimum and maximum normalized values to yellow and red.
- When controller state reports a cell completed, that cell turns green and is removed from the remaining total and the yellow-to-red scale is recalculated for the cells still searchable.
- Excluded cells are omitted from the remaining total (not factored into the red-yellow scale) and have a distinct red color and outline. Blocked cells are omitted from the total, and display a red X. Cells with zero probability (outside the searh area and inaccessible like water) are grey.
- A purple outline follows the outer edge of the plausible cells. Zero cells fully enclosed by the area (such as a lake) are not outlined; they remain grey. Everything is built from the same `corners_wgs84` as `GET /grid_cells` so it lines up with the terrain and the grid.
- The outline sits in its own Leaflet pane with pointer events turned off, so cell selection and guidance clicks still reach the cells. It stays visible when the grid is hidden; the shading hides with the grid.
- The legend under the map explains the likelihood scale and the other cell styles. The Leaflet `Hide heatmap` control turns probability colors off while leaving completed and other status styles visible; `Hide grid` hides all cells.

When to update: the UI fetches `GET /probability_map` right after `POST /mission` is accepted. The 5 s `GET /mission` poll also refetches when the accepted mission changes (for example, another browser submitted one), and clears the overlay when the state is `idle`. Controller `/state` telemetry supplies completed, excluded, blocked, prioritized and target cells. Whenever that progress changes, the UI recalculates the remaining total and redraws the heatmap. Each probability-map fetch replaces the previous area, so no boundary from an earlier mission stays on the map.

## Cell center waypoints
After the first valid probability map is built, the system calculates one center point for every terrain cell, including cells that are unreachable or water. It keeps two row-major matrices with the same indices as `labels` and `probabilities`:

- `cell_waypoints_local`: `[x, y]` in Webots ENU meters, calculated from the grid origin and cell size. `robot.cell_waypoints` provides this form to flight navigation.
- `cell_waypoints_wgs84`: `[latitude, longitude]`, transformed from each local center using the map reference. `robot.cell_waypoints_wgs84` provides this form to geographic clients.

Both matrices are saved in `terrain_grid.json` the first time they are needed, then reused by later probability map builds. The `GET /cell_waypoints` endpoint returns both coordinate forms, their axis order, and the grid dimensions after a valid mission has been accepted; it returns 404 before then.


## Running pipeline: 
Operator submits a valid mission (`POST /mission`). The probability map is generated and stored on the drone, and the frontend gets it from `GET /probability_map`. The cell center waypoints are calculated and persisted during the first successful map build; refresh requests only return the stored data.
