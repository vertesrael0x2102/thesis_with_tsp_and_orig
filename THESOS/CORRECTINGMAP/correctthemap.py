import json
import math
import os

MANUAL_EDGES_PATH = 'CORRECTINGMAP/manual_edges.geojson'
CORRECTED_OUTPUT_PATH = 'manual_edges_CORRECTED.geojson'

# --- Haversine Formula for Distance Calculation ---
def haversine(lat1, lon1, lat2, lon2):
    """
    Calculate the distance between two points on Earth using the Haversine formula.
    Returns distance in meters.
    """
    R = 6371000  # Radius of Earth in meters
    
    lat1_rad = math.radians(lat1)
    lon1_rad = math.radians(lon1)
    lat2_rad = math.radians(lat2)
    lon2_rad = math.radians(lon2)
    
    dlat = lat2_rad - lat1_rad
    dlon = lon2_rad - lon1_rad
    
    a = math.sin(dlat / 2)**2 + math.cos(lat1_rad) * math.cos(lat2_rad) * math.sin(dlon / 2)**2
    c = 2 * math.atan2(math.sqrt(a), math.sqrt(1 - a))
    
    return R * c

# --- Script to Load, Process, and Save ---

# 1. Load the manual edges file
try:
    with open(MANUAL_EDGES_PATH, 'r') as f:
        manual_data = json.load(f)
except FileNotFoundError:
    print(f"Error: File not found at {MANUAL_EDGES_PATH}")
    exit()

print(f"Loaded {len(manual_data['features'])} manual road segments.")

# 2. Process and correct each feature
base_osmid = 999999900  # Starting large ID to avoid conflicts

for i, feature in enumerate(manual_data['features']):
    coordinates = feature['geometry']['coordinates']
    
    # We only need the start and end point for distance calculation
    # Coordinates are stored as [longitude, latitude]
    start_lon, start_lat = coordinates[0]
    end_lon, end_lat = coordinates[-1]
    
    # Calculate the geodesic distance (length) in meters
    length_m = haversine(start_lat, start_lon, end_lat, end_lon)
    
    # Assign the required properties
    feature['properties']['length'] = round(length_m, 2)
    feature['properties']['osmid'] = base_osmid + i + 1
    feature['properties']['highway'] = "manual_connector"
    
print("Successfully calculated length and added osmid to all segments.")

# 3. Save the corrected data
with open(CORRECTED_OUTPUT_PATH, 'w') as f:
    json.dump(manual_data, f, indent=2)

print(f"Corrected data saved to: {CORRECTED_OUTPUT_PATH}")
print("-" * 50)
print("The next step is to merge this corrected file with your main network.")