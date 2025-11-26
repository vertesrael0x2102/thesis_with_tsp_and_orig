import numpy as np

# =====================================================================
# CRITICAL NUMPY 2.0 COMPATIBILITY PATCH (MOVED TO TOP)
# This MUST run immediately after 'import numpy' and before other libraries
# to fix the `np.float_` AttributeError for networkx/osmnx.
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
import ast 

# --- CONFIGURATION ---
SCRIPT_CWD = Path.cwd()
NETWORK_DATA_DIR = SCRIPT_CWD / "OUTPUT_GEOJSON" 
POLES_FILE = NETWORK_DATA_DIR / "meter_poles_snapped_FINAL.geojson"
TSP_RESULTS_FILE = NETWORK_DATA_DIR / "tsp_optimization_results.csv"
GRAPH_FILE = NETWORK_DATA_DIR / "merged_graph_final.graphml"

OUTPUT_SUMMARY_FILE = "optimization_savings_summary.csv"
WEIGHT_KEY = 'travel_time' 


def load_graph():
    """Helper function to load graph and fix CRS once."""
    if not GRAPH_FILE.exists():
        print(f"🚨 ERROR: Missing GraphML file at {GRAPH_FILE.name}")
        return None
    
    G = ox.load_graphml(GRAPH_FILE)
    
    # CRITICAL CRS FIX: Force the graph CRS
    try:
        if G.graph['crs'] != 'epsg:32651':
             G.graph['crs'] = 'epsg:32651'
    except KeyError:
        G.graph['crs'] = 'epsg:32651'
         
    return G

def calculate_original_route_cost(G):
    """Calculates the total cost (travel_time) of the original route (POLE_ID order) for each block."""
    print("--- Calculating Original Route Cost (Road Network) ---")
    
    if not POLES_FILE.exists():
        print(f"🚨 ERROR: Missing Meter Poles file at {POLES_FILE.name}.")
        return None

    try:
        poles_gdf = gpd.read_file(POLES_FILE)
    except Exception as e:
        print(f"❌ Error reading poles GeoJSON: {e}")
        return None

    # 1. Sort poles by Block and POLE_ID (The existing traversal order)
    poles_gdf['BLOCK'] = poles_gdf['BLOCK'].astype(str)
    poles_gdf['POLE_ID_NUM'] = pd.to_numeric(poles_gdf['POLE_ID'], errors='coerce')
    poles_gdf = poles_gdf.sort_values(by=['BLOCK', 'POLE_ID_NUM']).reset_index(drop=True)
    
    original_costs = []
    
    # 2. Group by Block and calculate the road network cost
    for block, group in poles_gdf.groupby('BLOCK'):
        
        node_path = [int(n) for n in group['nearest_node_id'].tolist()]
        
        if len(node_path) < 2: 
            original_costs.append({'BLOCK': block, 'Original_Cost': 0.0})
            continue
        
        total_original_cost = 0.0

        # Calculate the total cost for the route sequence
        for i in range(len(node_path) - 1):
            try:
                origin = node_path[i]
                destination = node_path[i+1]
                
                # Find the shortest path cost (time) between the two original pole stops
                path_cost = nx.shortest_path_length(G, origin, destination, weight=WEIGHT_KEY)
                total_original_cost += path_cost
                
            except nx.NetworkXNoPath:
                # If no path, we break and note this block is impossible/incomplete
                total_original_cost = np.nan
                print(f"⚠️ Warning: No road path found for original segment in Block {block}. Cost marked NaN.")
                break 

        original_costs.append({'BLOCK': block, 'Original_Cost': total_original_cost})
        
    return pd.DataFrame(original_costs)

def generate_savings_summary():
    """Combines original cost, optimized cost, and calculates savings."""
    G = load_graph()
    if G is None: return

    # 1. Calculate Original Costs
    original_df = calculate_original_route_cost(G)
    if original_df is None: return

    # 2. Load Optimized Costs
    if not TSP_RESULTS_FILE.exists():
        print(f"🚨 ERROR: Missing TSP results CSV at {TSP_RESULTS_FILE.name}")
        return
    
    results_df = pd.read_csv(TSP_RESULTS_FILE)
    
    optimized_df = results_df[['BLOCK', 'Total_Value', 'Unit', 'Weight_Type']].copy()
    optimized_df.rename(columns={'Total_Value': 'Optimized_Cost'}, inplace=True)
    optimized_df['BLOCK'] = optimized_df['BLOCK'].astype(str)

    # 3. Merge dataframes
    summary_df = pd.merge(original_df, optimized_df, on='BLOCK', how='inner')

    # 4. Calculate savings
    summary_df['Time_Saved_s'] = summary_df['Original_Cost'] - summary_df['Optimized_Cost']
    
    # Calculate Savings Percentage, handle division by zero
    summary_df['Savings_Percent'] = np.where(
        summary_df['Original_Cost'] > 0,
        (summary_df['Time_Saved_s'] / summary_df['Original_Cost']) * 100,
        0
    )
    
    # 5. Clean up and format
    summary_df.rename(columns={
        'Original_Cost': 'Original_Time_s',
        'Optimized_Cost': 'Optimized_Time_s'
    }, inplace=True)
    
    # Format to two decimal places
    summary_df['Original_Time_s'] = summary_df['Original_Time_s'].round(2)
    summary_df['Optimized_Time_s'] = summary_df['Optimized_Time_s'].round(2)
    summary_df['Time_Saved_s'] = summary_df['Time_Saved_s'].round(2)
    summary_df['Savings_Percent'] = summary_df['Savings_Percent'].round(2)
    
    final_cols = ['BLOCK', 'Original_Time_s', 'Optimized_Time_s', 'Time_Saved_s', 'Savings_Percent', 'Unit', 'Weight_Type']
    summary_df = summary_df[final_cols]

    # 6. Export and Display
    summary_df.to_csv(OUTPUT_SUMMARY_FILE, index=False)
    print(f"\n✨ COMPLETE: Optimization summary saved to '{OUTPUT_SUMMARY_FILE}'")
    
    # FIX: Using to_string() instead of to_markdown() to avoid the tabulate dependency error
    print("\nOptimization Savings Summary:")
    print(summary_df.to_string(index=False)) 
    
    return summary_df

if __name__ == "__main__":
    generate_savings_summary()