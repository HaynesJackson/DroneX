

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

## Cell center waypoints
After the first valid probability map is built, the system calculates one center point for every terrain cell, including cells that are unreachable or water. The point for `[row][col]` is `[origin_x + (col + 0.5) * cell_size, origin_y + (row + 0.5) * cell_size]`, in Webots world meters. The resulting `cell_waypoints` matrix uses the same row/column indexing as `labels` and `probabilities`.

The matrix is saved in `terrain_grid.json` the first time it is needed, then reused by later probability map builds. A mission submission places it on `robot.cell_waypoints` for controller navigation code. `GET /cell_waypoints` returns the matrix and grid metadata after a valid mission has been accepted; it returns 404 before then.



## Running pipeline: 
Operator submits a valid mission (`POST /mission`). The probability map is generated and stored on the drone, and the frontend gets it from `GET /probability_map`. The cell center waypoints are calculated and persisted during the first successful map build; refresh requests only return the stored data.
