import numpy as np
# =====================================================================
# NUMPY 2.0 COMPATIBILITY PATCH (SAFETY FIX)
# =====================================================================
try:
    if not hasattr(np, 'float'):
        np.float = np.float64
    if not hasattr(np, 'int'):
        np.int = np.int64
    if not hasattr(np, 'bool'):
        np.bool = np.bool_
    if not hasattr(np, 'float_'):
        np.float_ = np.float64 
except AttributeError:
    pass
# =====================================================================

import pandas as pd
import geopandas as gpd
import osmnx as ox
import networkx as nx
from pathlib import Path
import sys
import ast 

# --- CONFIGURATION ---
SCRIPT_CWD = Path.cwd()
NETWORK_DATA_DIR = SCRIPT_CWD / "OUTPUT_GEOJSON" 
POLES_FILE = NETWORK_DATA_DIR / "meter_poles_snapped_FINAL.geojson"
TSP_RESULTS_FILE = NETWORK_DATA_DIR / "tsp_optimization_results.csv"

# OUTPUT FILE (Single GeoJSON containing all pole data and both ranks)
RANKED_POLES_OUTPUT_FILE = NETWORK_DATA_DIR / "meter_poles_final_with_ranks.geojson"

def export_ranked_poles_for_visualization():
    print("--- 1. Loading Data ---")
    if not POLES_FILE.exists() or not TSP_RESULTS_FILE.exists():
        print("🚨 ERROR: Missing required data files.")
        return

    # Load data
    poles_gdf = gpd.read_file(POLES_FILE)
    results_df = pd.read_csv(TSP_RESULTS_FILE)
    
    # Initialize new columns
    poles_gdf['ORIGINAL_RANK'] = None
    poles_gdf['OPTIMIZED_RANK'] = None
    
    # Ensure node paths are parsed as lists
    try:
        results_df['Optimized_Node_Path'] = results_df['Optimized_Node_Path'].apply(ast.literal_eval)
    except Exception:
        print("❌ Error parsing optimized node paths. Check format.")
        return

    print("--- 2. Assigning Original and Optimized Ranks ---")
    
    # --- A. Assign ORIGINAL_RANK (based on POLE_ID) ---
    # The POLE_ID is the original traversal sequence.
    poles_gdf['ORIGINAL_RANK'] = poles_gdf['POLE_ID'].astype(str)
    
    # --- B. Assign OPTIMIZED_RANK (based on TSP Result) ---
    
    for index, row in results_df.iterrows():
        block = str(row['BLOCK'])
        optimized_path_nodes = row['Optimized_Node_Path']
        
        rank = 1
        
        # Iterate through the sequence of nodes in the optimized path
        for node_id in optimized_path_nodes:
            # Find the pole(s) matching this node and block
            matching_poles = poles_gdf[
                (poles_gdf['nearest_node_id'] == node_id) & 
                (poles_gdf['BLOCK'].astype(str) == block)
            ]
            
            if not matching_poles.empty:
                # Find the index of the pole that hasn't been ranked yet
                unranked_indices = matching_poles.index[poles_gdf.loc[matching_poles.index, 'OPTIMIZED_RANK'].isnull()]
                
                if not unranked_indices.empty:
                    # Assign the rank to the first unranked pole found
                    pole_index_to_update = unranked_indices[0] 
                    poles_gdf.loc[pole_index_to_update, 'OPTIMIZED_RANK'] = rank
                    rank += 1
    
    # --- 3. Clean up and export ---
    
    # Fill remaining None with empty string and convert ranks to string format
    poles_gdf['OPTIMIZED_RANK'] = poles_gdf['OPTIMIZED_RANK'].fillna(0).astype(int).astype(str).replace('0', '')
    
    # Set the CRS to WGS84 before exporting
    if poles_gdf.crs is None or poles_gdf.crs.to_string() != 'EPSG:4326':
         poles_gdf = poles_gdf.to_crs("EPSG:4326")
         
    poles_gdf.to_file(RANKED_POLES_OUTPUT_FILE, driver='GeoJSON')
    
    print(f"\n✨ COMPLETE: Poles with both ranks saved to '{RANKED_POLES_OUTPUT_FILE.name}'")

if __name__ == "__main__":
    export_ranked_poles_for_visualization()