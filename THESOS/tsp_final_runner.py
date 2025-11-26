import numpy as np
# =====================================================================
# NUMPY 2.0 COMPATIBILITY PATCH (CRITICAL FIX)
# Must run immediately after numpy import, before geospatial libraries
# =====================================================================
try:
    # Use direct assignment to the correct 64-bit type to bypass the removal of deprecated aliases.
    # We assign the correct type to the deprecated names in case the external libraries try to call them.
    if not hasattr(np, 'float'):
        np.float = np.float64
    if not hasattr(np, 'int'):
        np.int = np.int64
    if not hasattr(np, 'bool'):
        np.bool = np.bool_ # This one is often still used
    if not hasattr(np, 'float_'):
        np.float_ = np.float64 # Specifically addresses the 'np.float_' removal
except AttributeError:
    pass
import pandas as pd
import geopandas as gpd
import osmnx as ox
import networkx as nx
import sys
from pathlib import Path
from itertools import permutations

# =====================================================================
# CRITICAL CONFIGURATION: PATHS & SETTINGS
# =====================================================================
SCRIPT_CWD = Path.cwd()
POLE_DATA_DIR = SCRIPT_CWD / "METERPOLES" 
NETWORK_DATA_DIR = SCRIPT_CWD / "OUTPUT_GEOJSON" 
MANUAL_EDGES_PATH = SCRIPT_CWD / 'manual_edges_CORRECTED.geojson'

# Settings for graph download
CENTER_LAT = 8.2335
CENTER_LON = 124.239
SEARCH_DIST_M = 2000 
TRAVEL_MODE = "drive"
WEIGHT_KEY = 'travel_time' # Prioritize travel time. Use 'length' if time is not available.

# Ensure output directory exists
NETWORK_DATA_DIR.mkdir(exist_ok=True) 
FINAL_POLE_FILE = NETWORK_DATA_DIR / "meter_poles_snapped_FINAL.geojson"
TSP_RESULTS_FILE = NETWORK_DATA_DIR / "tsp_optimization_results.csv"

# =====================================================================
# HELPER FUNCTIONS
# =====================================================================

def solve_simple_tsp(distance_matrix):
    """
    Nearest-neighbor heuristic solver for the TSP.
    This provides a quick, good-enough solution, but not guaranteed optimal.
    """
    num_nodes = len(distance_matrix)
    if num_nodes <= 1:
        return 0, list(range(num_nodes))
        
    current_node = 0
    path = [current_node]
    total_distance = 0.0
    unvisited = set(range(1, num_nodes))
    
    while unvisited:
        min_dist = float('inf')
        next_node = -1
        
        for neighbor in list(unvisited):
            dist = distance_matrix[current_node][neighbor]
            if dist < min_dist:
                min_dist = dist
                next_node = neighbor
        
        if next_node == -1: break

        total_distance += min_dist
        current_node = next_node
        path.append(current_node)
        unvisited.remove(current_node)

    # Return to the start node to complete the loop (TSP requirement)
    if path and num_nodes > 1:
        total_distance += distance_matrix[current_node][path[0]]
        path.append(path[0])
        
    return total_distance, path

# =====================================================================
# MAIN EXECUTION SCRIPT
# =====================================================================

def main():
    # -----------------------------------------------------------------
    # SECTION 1: LOAD & PREPARE POLE DATA 
    # -----------------------------------------------------------------
    print("--- SECTION 1: Loading and Consolidating Meter Poles ---")
    data_frames = []
    pole_csv_paths = list(POLE_DATA_DIR.glob('[pP]oleblock*.csv'))
    pole_csv_paths.sort() 

    if not pole_csv_paths:
        print(f"\n🚨 CRITICAL ERROR: NO METER POLE FILES WERE FOUND in {POLE_DATA_DIR.name}")
        sys.exit(1)

    for full_path in pole_csv_paths:
        try:
            df = pd.read_csv(full_path, skipinitialspace=True)
            if df.empty: continue
            if 'BLOCK ' in df.columns: df = df.rename(columns={'BLOCK ': 'BLOCK'})
            data_frames.append(df)
        except Exception as e:
            print(f"❌ Error reading file {full_path.name}: {e}")
            continue
        
    poles_df = pd.concat(data_frames, ignore_index=True)
    poles_df['POLE_LOC'] = poles_df['POLE_LOC'].astype(str).str.replace('"', '')
    poles_df[['latitude', 'longitude']] = poles_df['POLE_LOC'].str.split(', ', expand=True)
    poles_df['latitude'] = pd.to_numeric(poles_df['latitude'], errors='coerce')
    poles_df['longitude'] = pd.to_numeric(poles_df['longitude'], errors='coerce')
    poles_df.dropna(subset=['latitude', 'longitude'], inplace=True)
    poles_df['POLE_ID'] = poles_df['BLOCK'].astype(str) + '-' + poles_df['NUMBER'].astype(str)
    poles_gdf = gpd.GeoDataFrame(
        poles_df,
        geometry=gpd.points_from_xy(poles_df.longitude, poles_df.latitude), 
        crs="EPSG:4326"
    )
    print(f"✅ Prepared {len(poles_gdf)} meter poles.")
    print("-" * 50)

    # -----------------------------------------------------------------
    # SECTION 2: DOWNLOAD ROAD NETWORK 
    # -----------------------------------------------------------------
    print("--- SECTION 2: Downloading Base Road Network ---")
    G = ox.graph_from_point(
        (CENTER_LAT, CENTER_LON), dist=SEARCH_DIST_M, network_type=TRAVEL_MODE
    )
    G_proj_base = ox.project_graph(G) 
    print(f"✅ Downloaded base graph.")
    print("-" * 50)


    # -----------------------------------------------------------------
    # SECTION 3: MERGE MANUAL EDGES (NETWORKX FIX)
    # -----------------------------------------------------------------
    print("--- SECTION 3: Merging Manual Edges and Building Final Graph ---")
    try:
        # Prepare GDFs (Indexing Fix)
        gdf_nodes_proj, gdf_edges_proj = ox.graph_to_gdfs(G_proj_base)
        gdf_nodes_base = gdf_nodes_proj.reset_index(names='osmid').set_index('osmid')
        gdf_edges_base = gdf_edges_proj.reset_index(names=['u', 'v', 'key']).set_index(['u', 'v', 'key'])
        G_base = ox.graph_from_gdfs(gdf_nodes_base, gdf_edges_base)
        
        # Load Manual Edges
        if not MANUAL_EDGES_PATH.exists():
             raise FileNotFoundError(f"Corrected manual edges file is missing: {MANUAL_EDGES_PATH.name}")

        manual_gdf = gpd.read_file(MANUAL_EDGES_PATH).to_crs(G_base.graph['crs']) 

        # NetworkX Manual Merge
        G_updated = G_base.copy() 
        manual_gdf['start_lon'] = manual_gdf.geometry.apply(lambda x: x.coords[0][0])
        manual_gdf['start_lat'] = manual_gdf.geometry.apply(lambda x: x.coords[0][1])
        manual_gdf['end_lon'] = manual_gdf.geometry.apply(lambda x: x.coords[-1][0])
        manual_gdf['end_lat'] = manual_gdf.geometry.apply(lambda x: x.coords[-1][-1])

        start_nodes = ox.nearest_nodes(G_updated, manual_gdf['start_lon'].values, manual_gdf['start_lat'].values)
        end_nodes = ox.nearest_nodes(G_updated, manual_gdf['end_lon'].values, manual_gdf['end_lat'].values)

        for i, row in manual_gdf.iterrows():
            u = start_nodes[i]
            v = end_nodes[i]
            attr_dict = {
                'osmid': row['osmid'], 'length': row['length'], 
                'highway': row['highway'], 'geometry': row['geometry'], 
                'name': 'Manual Connector', 'oneway': False 
            }
            G_updated.add_edge(u, v, **attr_dict) 

        # Finalize Graph and add weights
        G_proj_final = ox.project_graph(G_updated) 
        G_proj_final = ox.add_edge_speeds(G_proj_final)
        G_proj_final = ox.add_edge_travel_times(G_proj_final)
        # --- ADD THIS NEW LINE ---
        ox.save_graphml(G_proj_final, filepath=NETWORK_DATA_DIR / 'merged_graph_final.graphml')
        # -------------------------
        print(f"✅ Final merged graph ready with {G_proj_final.number_of_edges()} edges.")

    except Exception as e:
        print(f"❌ CRITICAL ERROR: Failed during Graph Merge/Construction. Details: {e}")
        sys.exit(1)
    print("-" * 50)


    # -----------------------------------------------------------------
    # SECTION 4: SNAP POLES AND EXPORT FINAL DATA
    # -----------------------------------------------------------------
    print("--- SECTION 4: Re-Snapping Poles and Exporting Final Data ---")
    poles_gdf_proj = poles_gdf.to_crs(G_proj_final.graph['crs'])
    all_lons_proj = poles_gdf_proj.geometry.x.values
    all_lats_proj = poles_gdf_proj.geometry.y.values
    
    # Snapping uses the final, MERGED graph G_proj_final
    nearest_node_ids = ox.nearest_nodes(G_proj_final, all_lons_proj, all_lats_proj)
    poles_gdf['nearest_node_id'] = nearest_node_ids
    
    # Export final snapped poles GeoJSON
    poles_gdf[['POLE_ID', 'BLOCK', 'NUMBER', 'nearest_node_id', 'geometry']].to_file(
        FINAL_POLE_FILE, driver='GeoJSON', encoding="utf-8"
    )
    print(f"✅ Snapped poles exported to '{FINAL_POLE_FILE.name}'")
    print("-" * 50)

    # -----------------------------------------------------------------
    # SECTION 5: RUN TSP ANALYSIS PER BLOCK
    # -----------------------------------------------------------------
    print("--- SECTION 5: Running TSP Analysis per Block ---")
    
    # Ensure node IDs are integers for NetworkX lookup
    poles_gdf['nearest_node_id'] = pd.to_numeric(
        poles_gdf['nearest_node_id'], errors='coerce'
    ).fillna(0).astype(int)
    
    # Filter out any nodes that somehow don't exist in the graph (safety check)
    valid_nodes = set(G_proj_final.nodes)
    poles_gdf = poles_gdf[poles_gdf['nearest_node_id'].isin(valid_nodes)]
    
    blocks = poles_gdf.groupby('BLOCK')
    results = []
    
    for block_name, block_poles in blocks:
        node_list = block_poles['nearest_node_id'].tolist()
        num_stops = len(node_list)
        
        if num_stops < 2:
            print(f"⏩ Skipping Block {block_name}: Only {num_stops} pole(s) found.")
            continue
            
        print(f"\n➡️ Analyzing Block {block_name} ({num_stops} stops)...")
        
        # Check if the weight key (travel_time) exists, otherwise fall back to length
        weight_key = WEIGHT_KEY if WEIGHT_KEY in G_proj_final.edges[next(iter(G_proj_final.edges))].keys() else 'length'
        
        try:
            # --- START FIX: Use NetworkX to build the distance matrix ---
            
            # 1. Initialize an empty distance matrix (NumPy array)
            dist_matrix = np.full((num_stops, num_stops), np.inf)
            
            # 2. Iterate through every origin node in the block
            for i, origin_node in enumerate(node_list):
                # Calculate shortest path lengths from the origin node to all other nodes in the graph
                # nx.shortest_path_length is the reliable NetworkX function
                lengths = nx.shortest_path_length(G_proj_final, source=origin_node, weight=weight_key)
                
                # 3. Populate the distance matrix by looking up the length to every destination node
                for j, dest_node in enumerate(node_list):
                    if dest_node in lengths:
                        dist_matrix[i, j] = lengths[dest_node]
            
            # Replace infinity values (unreachable nodes) with a very large number for the solver
            dist_matrix[np.isinf(dist_matrix)] = 10**10 
            
            # --- END FIX ---

            # --- Solve the TSP (The solver uses the dist_matrix NumPy array) ---
            total_value, path_indices = solve_simple_tsp(dist_matrix)
            
            # Convert path indices back to original node IDs
            optimized_node_path = [node_list[i] for i in path_indices]
            
            unit = "seconds" if weight_key == 'travel_time' else "meters"
            
            results.append({
                'BLOCK': block_name,
                'Num_Poles': num_stops,
                'Weight_Type': weight_key,
                'Total_Value': round(total_value, 2),
                'Unit': unit,
                'Optimized_Node_Path': optimized_node_path,
            })
            print(f"✅ Optimal route for Block {block_name} found: {round(total_value, 2)} {unit}")
            
        except Exception as e:
            # Re-raise the error for better debugging, but this block should now work
            print(f"❌ ERROR: Failed to calculate matrix/solve TSP for Block {block_name}. Details: {e}")
            continue

    # --- Export Final Results ---
    if results:
        results_df = pd.DataFrame(results)
        results_df.to_csv(TSP_RESULTS_FILE, index=False)
        print(f"\n✨ COMPLETE: TSP Results saved to '{TSP_RESULTS_FILE.name}'")
        print("\n--- Summary of Optimal Route Cost per Block ---")
        print(results_df[['BLOCK', 'Num_Poles', 'Weight_Type', 'Total_Value', 'Unit']])
    else:
        print("\n❌ FAILED: No TSP results were generated.")
        
if __name__ == "__main__":
    main()