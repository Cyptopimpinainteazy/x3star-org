import json, math, sys
from shapely.geometry import shape
from shapely.ops import transform

SRC = "/mnt/user-data/uploads/ODC_PROP_BUILDINGOUTLINES_A_-8442354176706690185.geojson"
LON0, LAT0 = -104.9903, 39.7392          # downtown centre: 1 unit = 1 metre
MX = 111320 * math.cos(math.radians(LAT0))
MZ = 110574
S, N, W, E = 39.62, 39.755, -105.06, -104.955   # Englewood (south) to downtown (north)

def to_m(x, y):
    return ((x - LON0) * MX, -(y - LAT0) * MZ)

d = json.load(open(SRC))
out = []
for f in d["features"]:
    g = f.get("geometry")
    if not g:
        continue
    geom = shape(g)
    c = geom.centroid
    if not (W <= c.x <= E and S <= c.y <= N):
        continue
    m = transform(to_m, geom)
    if m.area < 15:                       # sheds and slivers
        continue
    r = m.minimum_rotated_rectangle
    xs, ys = r.exterior.coords.xy
    pts = list(zip(xs, ys))[:4]
    e1 = (pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
    e2 = (pts[2][0] - pts[1][0], pts[2][1] - pts[1][1])
    l1, l2 = math.hypot(*e1), math.hypot(*e2)
    if l1 >= l2:
        w, dd, ang = l1, l2, math.atan2(e1[1], e1[0])
    else:
        w, dd, ang = l2, l1, math.atan2(e2[1], e2[0])
    cx = sum(p[0] for p in pts) / 4
    cz = sum(p[1] for p in pts) / 4
    ft = f["properties"].get("BLDG_HEIGH") or 0
    h = max(6.0, ft * 0.3048)
    out.append([round(cx, 1), round(cz, 1), round(w, 1), round(dd, 1), round(ang, 3), round(h, 1)])

json.dump({"origin": {"lat": LAT0, "lon": LON0}, "fields": ["x", "z", "w", "d", "angle", "h"], "buildings": out},
          open(sys.argv[1], "w"), separators=(",", ":"))
print("buildings", len(out))
