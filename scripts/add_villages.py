import geopandas as gpd

VILLAGES = "data/village.geojson"          # path to your village layer (needs a NAME column)
DISTRICT = "data/kollam"              # change per district

vil = gpd.read_file(VILLAGES)[["NAME", "geometry"]].rename(columns={"NAME": "village"})
q   = gpd.read_file(f"{DISTRICT}/quarries.geojson")
p   = gpd.read_file(f"{DISTRICT}/pairs.geojson")

# work in a metric CRS (UTM 43N) so distances are in metres
vil_m = vil.to_crs(32643)
q_m   = q.to_crs(32643)

# one point inside each quarry polygon
pts = q_m.copy()
pts["geometry"] = q_m.geometry.representative_point()

# 1) village that contains the point
j = gpd.sjoin(pts[["quarry_uid", "geometry"]], vil_m, how="left", predicate="within")
j = j[~j.index.duplicated(keep="first")]
q["village"] = j["village"]

# 2) fallback: nearest village within 2 km, if the point was not inside any polygon
missing = q["village"].isna()
if missing.any():
    n = gpd.sjoin_nearest(pts.loc[missing, ["quarry_uid", "geometry"]], vil_m,
                          how="left", max_distance=2000)
    n = n[~n.index.duplicated(keep="first")]
    q.loc[missing, "village"] = n["village"]

q["village"] = q["village"].fillna("")
print("quarries without a village:", (q["village"] == "").sum(), "of", len(q))

# also put the names on each pair
m = dict(zip(q["quarry_uid"].astype(str), q["village"]))
p["upper_village"] = p["upper_uid"].astype(str).map(m).fillna("")
p["lower_village"] = p["lower_uid"].astype(str).map(m).fillna("")

q.to_file(f"{DISTRICT}/quarries.geojson", driver="GeoJSON")
p.to_file(f"{DISTRICT}/pairs.geojson", driver="GeoJSON")
print("done")