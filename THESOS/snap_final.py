import pandas as pd
import geopandas as gpd
import osmnx as ox
import sys
import json
from pathlib import Path
import os 

# =====================================================================
# CRITICAL CONFIGURATION: PATHS (DYNAMICALLY SET)
# =====================================================================
# This script assumes you run it from the THESOS folder.
SCRIPT_CWD = Path.cwd() 

POLE_DATA_DIR = SCRIPT_CWD / "METERPOLES" 
NETWORK_DATA_DIR = SCRIPT_CWD / "OUTPUT_GEOJSON" 

# --- Define all file paths ---
# manual_edges_CORRECTED.geojson is expected in the THESOS folder
MANUAL_EDGES_PATH = SCRIPT_CWD / 'manual_edges_CORRECTED.geojson'
NETWORK_DATA_DIR.mkdir(exist_ok=True) 
NETWORK_EDGES_PATH = NETWORK_DATA_DIR / 'road_network_edges.geojson' 
NODE_FILE = NETWORK_DATA_DIR / 'road_network_nodes.geojson' 
FINAL_POLE_FILE = NETWORK_DATA_DIR / "meter_poles_snapped_FINAL.geojson"

# =====================================================================
# SECTION 1: LOAD & PREPARE POLE DATA 
# =====================================================================
print("--- SECTION 1: Loading and Consolidating Meter Poles ---")
print(f"Checking Pole Data in: {POLE_DATA_DIR.name}")

data_frames = []
files_found = 0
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
        files_found += 1
    except Exception as e:
        print(f"❌ Error reading file {full_path.name}: {e}")
        continue
    
if files_found == 0:
    print("\n🚨 CRITICAL ERROR: NO METER POLE DATA WAS SUCCESSFULLY LOADED.")
    sys.exit(1)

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
print(f"✅ Successfully prepared {len(poles_gdf)} meter poles from {files_found} files.")
print("-" * 50)


# =====================================================================
# SECTION 2: DOWNLOAD ROAD NETWORK AND EXPORT BASE FILES
# =====================================================================
print("--- SECTION 2: Downloading and Saving Base Road Network ---")

center_lat = poles_gdf['latitude'].mean()
center_lon = poles_gdf['longitude'].mean()
search_dist_m = 2000

print(f"⬇️ Downloading driving network centered at ({center_lat:.4f}, {center_lon:.4f}) with a {search_dist_m}m radius...")

G = ox.graph_from_point(
    (center_lat, center_lon), 
    dist=search_dist_m, 
    network_type="drive"
)

# Project the graph for accurate metric measurements
G_proj_base = ox.project_graph(G) 

# Convert the projected graph to GeoDataFrames
gdf_nodes_proj, gdf_edges_proj = ox.graph_to_gdfs(G_proj_base)

# Reproject GeoDataFrames back to WGS 84 (EPSG:4326) for GeoJSON export
gdf_nodes_save = gdf_nodes_proj.to_crs(epsg=4326)
gdf_edges_save = gdf_edges_proj.to_crs(epsg=4326)

# Export base files (This ensures the necessary files exist for the next run, even if we use in-memory GDFs)
gdf_nodes_save.to_file(NODE_FILE, driver='GeoJSON', encoding="utf-8")
gdf_edges_save.to_file(NETWORK_EDGES_PATH, driver='GeoJSON', encoding="utf-8")
print(f"✅ Downloaded and saved base network with {G.number_of_nodes()} intersections and {G.number_of_edges()} segments to OUTPUT_GEOJSON.")
print("-" * 50)


# =====================================================================
# SECTION 3: MERGE MANUAL EDGES AND FINAL GRAPH CONSTRUCTION (NETWORKX FIX)
# =====================================================================
print("--- SECTION 3: Merging Manual Edges and Building Final Graph ---")

try:
    # 1. Prepare the GeoDataFrames for graph construction from in-memory objects (Indexing Fix)
    print("Preparing base graph GeoDataFrames by fixing indexing and data types...")
    
    # Nodes: osmid is the index. Reset index to turn it into a column.
    gdf_nodes_base = gdf_nodes_proj.reset_index(names='osmid') 
    
    # Edges: (u, v, key) is the multi-index. Reset index to turn them into columns.
    gdf_edges_base = gdf_edges_proj.reset_index(names=['u', 'v', 'key'])
    
    # Apply type casting to ensure the critical columns are integers
    gdf_nodes_base['osmid'] = pd.to_numeric(gdf_nodes_base['osmid'], errors='coerce').fillna(0).astype(int)
    gdf_edges_base['u'] = pd.to_numeric(gdf_edges_base['u'], errors='coerce').fillna(0).astype(int)
    gdf_edges_base['v'] = pd.to_numeric(gdf_edges_base['v'], errors='coerce').fillna(0).astype(int)
    gdf_edges_base['key'] = pd.to_numeric(gdf_edges_base['key'], errors='coerce').fillna(0).astype(int)
    
    # Set the required indices for OSMnx
    gdf_nodes_base = gdf_nodes_base.drop_duplicates(subset=['osmid']).set_index('osmid')
    gdf_edges_base = gdf_edges_base.drop_duplicates(subset=['u', 'v', 'key']).set_index(['u', 'v', 'key'])
    
    # Build the base graph from the prepared GeoDataFrames
    G_base = ox.graph_from_gdfs(gdf_nodes_base, gdf_edges_base)
    
    # 2. Load Manual Edges and Prepare for NetworkX Manual Merge
    print("Loading and preparing corrected manual edges for NetworkX manual merge...")
    
    if not MANUAL_EDGES_PATH.exists():
         raise FileNotFoundError(f"Corrected manual edges file is missing: {MANUAL_EDGES_PATH.name}")

    manual_gdf = gpd.read_file(MANUAL_EDGES_PATH)
    manual_gdf = manual_gdf.to_crs(G_base.graph['crs']) # Ensure CRS match

    # --- START OF NETWORKX MANUAL MERGE LOGIC ---
    
    # G_updated starts as a copy of G_base
    G_updated = G_base.copy() 
    
    # Find nearest existing node for start/end points to connect manual lines
    manual_gdf['start_lon'] = manual_gdf.geometry.apply(lambda x: x.coords[0][0])
    manual_gdf['start_lat'] = manual_gdf.geometry.apply(lambda x: x.coords[0][1])
    manual_gdf['end_lon'] = manual_gdf.geometry.apply(lambda x: x.coords[-1][0])
    manual_gdf['end_lat'] = manual_gdf.geometry.apply(lambda x: x.coords[-1][-1])

    # Find the nearest existing node in G_updated for the start and end points
    start_nodes = ox.nearest_nodes(G_updated, manual_gdf['start_lon'].values, manual_gdf['start_lat'].values)
    end_nodes = ox.nearest_nodes(G_updated, manual_gdf['end_lon'].values, manual_gdf['end_lat'].values)

    # Manually add edges one by one using NetworkX's G.add_edge()
    for i, row in manual_gdf.iterrows():
        u = start_nodes[i]
        v = end_nodes[i]
        
        # Prepare attributes dictionary
        attr_dict = {
            'osmid': row['osmid'], 
            'length': row['length'], 
            'highway': row['highway'],
            'geometry': row['geometry'], # Include geometry
            'name': 'Manual Connector',
            'oneway': False 
        }
        
        # Use G.add_edge() which is guaranteed to exist in NetworkX/OSMnx
        # For a MultiGraph (which G_updated is), G.add_edge(u, v, **attr) automatically assigns a key.
        G_updated.add_edge(u, v, **attr_dict) 

    # --- END OF NETWORKX MANUAL MERGE LOGIC ---
    
    # Final projection and processing for accurate snapping
    G_proj_final = ox.project_graph(G_updated) 
    G_proj_final = ox.add_edge_speeds(G_proj_final)
    G_proj_final = ox.add_edge_travel_times(G_proj_final)
    
    print(f"✅ Final graph built with {G_proj_final.number_of_edges()} segments (including manual edges).")

except FileNotFoundError as e:
    print(f"❌ CRITICAL ERROR: FILE NOT FOUND: {e}")
    sys.exit(1)
except Exception as e:
    print(f"❌ CRITICAL ERROR: Failed during Graph Merge/Construction step. Details: {e}")
    sys.exit(1)
print("-" * 50)


# =====================================================================
# SECTION 4: RE-SNAP POLES AND EXPORT FINAL DATA
# =====================================================================
print("--- SECTION 4: Re-Snapping Poles and Exporting Final Data ---")

try:
    # 1. Reproject and snap poles to the UPDATED graph
    poles_gdf_proj = poles_gdf.to_crs(G_proj_final.graph['crs'])
    all_lons_proj = poles_gdf_proj.geometry.x.values
    all_lats_proj = poles_gdf_proj.geometry.y.values
    
    # Snapping relies on the final, merged graph G_proj_final
    nearest_node_ids = ox.nearest_nodes(G_proj_final, all_lons_proj, all_lats_proj)
    poles_gdf['nearest_node_id'] = nearest_node_ids

    print(f"✅ Successfully re-snapped {len(poles_gdf)} poles to the nearest road intersection in the UPDATED network.")
    
    # 2. Export final snapped poles GeoJSON
    poles_gdf[['POLE_ID', 'BLOCK', 'NUMBER', 'nearest_node_id', 'geometry']].to_file(
        FINAL_POLE_FILE, 
        driver='GeoJSON',
        encoding="utf-8"
    )

    print(f"💾 Exported final snapped meter poles to '{FINAL_POLE_FILE.name}'")
except Exception as e:
    print(f"❌ CRITICAL ERROR: Failed during snapping/export step. Details: {e}")
    sys.exit(1)

print("\n✨ COMPLETE: Your data is now fully prepared for TSP optimization!")