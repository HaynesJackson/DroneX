

## Extract terrin data 
1. Build our own grid abstraction of the terrain (10 m cells), and extract the forest, water, trail from Webots. 
2. Saved to terrain_grid.json 


## Accessibility Map
1.  Trail: 1
2.  Grass: 1.5
3.  Forest: 3
4.  Water: Impassable

## Travel budget (how far the person could have walked): 
    budget = walking speed (by age group) × mobility factor × weather factor × minutes since last seen

## Reachable area (Cheapest walking cost from LKP to each cell): 
1. Starting from LKP, Dijkstra (networkx) finds the cheapest walking cost to every cell within the budget from the reachable area. 
2. LKP thats off the map or in water is rejected. 

## Probability map:
1. Each reachable cell gets a weight (1-(cost/budget)), so cells that are easier to reach are has higher probability. 
2. Weights are normalized to add up to 1. 
3. Unreachable cells are 0. 

## Display 
Each none zero cell is converted into Lat/Lon rectangle (pyproj) for the frontend to draw on Leaflet map. 



## Running pipeline: 
Operator submits valid mission (POST /mission). The map generated and stored on the drone, and the frontend gets it from GET /probability_map. 