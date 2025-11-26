import json
import os
import sys

# Define the paths. Ensure 'manual_edges_CORRECTED.geojson' is in the current directory.
MANUAL_EDGES_PATH = 'manual_edges_CORRECTED.geojson'
NETWORK_EDGES_PATH = 'OUTPUT_GEOJSON/road_network_edges.geojson'
OUTPUT_NETWORK_PATH = 'OUTPUT_GEOJSON/road_network_edges_UPDATED.geojson' 

print("--- Starting Road Network Merge ---")

# 1. Load the main road network file
try:
    with open(NETWORK_EDGES_PATH, 'r') as f:
        network_data = json.load(f)
    print(f"Loaded original network with {len(network_data.get('features', []))} features.")
except FileNotFoundError:
    print(f"CRITICAL ERROR: Main network file not found at {NETWORK_EDGES_PATH}")
    sys.exit(1)

# 2. Load the corrected manual edges file
try:
    with open(MANUAL_EDGES_PATH, 'r') as f:
        manual_data = json.load(f)
    print(f"Loaded manual edges with {len(manual_data.get('features', []))} features.")
except FileNotFoundError:
    print(f"CRITICAL ERROR: Corrected manual edges file not found at {MANUAL_EDGES_PATH}")
    sys.exit(1)

# 3. Merge the features
# We extend the main network's features list with the new manual features
network_data['features'].extend(manual_data['features'])

print(f"Total features after merge: {len(network_data['features'])}")

# 4. Save the combined data to the new file
os.makedirs(os.path.dirname(OUTPUT_NETWORK_PATH), exist_ok=True)
with open(OUTPUT_NETWORK_PATH, 'w') as f:
    json.dump(network_data, f, indent=2)

print(f"\n✅ Merge successful. The complete road network is saved as: {OUTPUT_NETWORK_PATH}")