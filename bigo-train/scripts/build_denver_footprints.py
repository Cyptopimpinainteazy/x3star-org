import json, math, sys, urllib.request
from shapely.geometry import shape

BASE = "https://services2.arcgis.com/cFEFS0EWrhfDeVw9/ArcGIS/rest/services/Denver_footprint_select_buff2/FeatureServer/0/query"
LON0, LAT0 = -104.9903, 39.7392          # downtown centre: 1 unit = 1 metre
MX = 111320 * math.cos(math.radians(LAT0))
MZ = 110574

def page(offset):
    q = f"where=1%3D1&outFields=BUILDING_I,BLDG_HEIGH,BLDG_TYPE&returnGeometry=true&outSR=4326&f=geojson&resultOffset={offset}&resultRecordCount=2000"
    with urllib.request.urlopen(f"{BASE}?{q}", timeout=120) as r:
        return json.load(r)

feats, offset = [], 0
while True:
    d = page(offset)
    batch = d["features"]
    feats += batch
    if not d.get("properties", {}).get("exceededTransferLimit") or not batch:
        break
    offset += len(batch)
print("features", len(feats))

out = []
for f in feats:
    g = f.get("geometry")
    if not g:
        continue
    from shapely.ops import transform
    geom = transform(lambda x, y: ((x - LON0) * MX, -(y - LAT0) * MZ), shape(g))   # metres first
    geom = geom.simplify(0.4, preserve_topology=True)
    polys = [geom] if geom.geom_type == "Polygon" else list(getattr(geom, "geoms", []))
    h = f["properties"].get("BLDG_HEIGH") or 0
    for p in polys:
        if p.geom_type != "Polygon" or p.area < 6:
            continue
        ring = [[round(x, 1), round(y, 1)] for x, y in p.exterior.coords[:-1]]
        if len(ring) < 3:
            continue
        out.append({"id": f["properties"].get("BUILDING_I"), "h": float(h), "r": ring})

json.dump({"origin": {"lat": LAT0, "lon": LON0}, "buildings": out}, open(sys.argv[1] if len(sys.argv) > 1 else "denver-buildings.json", "w"), separators=(",", ":"))
print("buildings", len(out))
