"""Stage 1: build route.json from a GPX file, a list of waypoints, or OSRM.

  python pipeline/route.py trips/wlg-akl            # uses trips/wlg-akl/trip.json
Trip config keys: "gpx": "file.gpx"  OR  "waypoints": ["Wellington", "Levin", ...]
Waypoints may be place names (looked up on Wikipedia) or "lat,lon".
"""
import json, os, sys, xml.etree.ElementTree as ET
from common import get_json, haversine

OSRM = "https://router.project-osrm.org/route/v1/driving/"
WP = "https://en.wikipedia.org/w/api.php"


def is_latlon(name):
    return "," in name and all(p.strip().lstrip("-").replace(".", "").isdigit() for p in name.split(","))


def geocode(names, strict=True):
    """Resolve waypoint names in one batched Wikipedia request."""
    titles = [n for n in names if not is_latlon(n)]
    found = {}
    if titles:
        q = get_json(WP, {"action": "query", "format": "json", "formatversion": 2, "prop": "coordinates", "colimit": "max", "coprimary": "primary",
                          "redirects": 1, "titles": "|".join(titles)})["query"]
        alias = {}
        for m in q.get("normalized", []) + q.get("redirects", []):
            alias[m["to"]] = alias.get(m["from"], m["from"])
        for page in q["pages"]:
            if "coordinates" in page:
                c = page["coordinates"][0]
                found[alias.get(page["title"], page["title"])] = (page["title"], c["lat"], c["lon"])
    out = []
    for n in names:
        if is_latlon(n):
            lat, lon = map(float, n.split(","))
            out.append({"name": n, "lat": lat, "lon": lon})
        elif n in found:
            t, lat, lon = found[n]
            out.append({"name": n, "title": t, "lat": lat, "lon": lon})
        elif not strict:
            print(f"  (could not locate {n!r})")
        else:
            raise SystemExit(f"Could not locate waypoint {n!r}; give 'lat,lon' or an exact Wikipedia title")
    return out


def from_osrm(waypoints):
    coords = ";".join(f"{w['lon']},{w['lat']}" for w in waypoints)
    r = get_json(OSRM + coords, {"overview": "full", "geometries": "geojson",
                                 "annotations": "distance,duration", "steps": "false"}, min_interval=1.5)
    if r.get("code") != "Ok":
        raise SystemExit(f"OSRM error: {r}")
    route = r["routes"][0]
    line = route["geometry"]["coordinates"]
    seg_d, seg_t = [], []
    for leg in route["legs"]:
        seg_d += leg["annotation"]["distance"]
        seg_t += leg["annotation"]["duration"]
    # legs share their joining vertex; geometry has len(segments)+1 points
    assert len(line) == len(seg_d) + 1, (len(line), len(seg_d))
    pts, d, t = [], 0.0, 0.0
    for i, (lon, lat) in enumerate(line):
        if i:
            d += seg_d[i - 1]; t += seg_t[i - 1]
        pts.append([round(lat, 6), round(lon, 6), round(d), round(t)])
    return pts


def from_gpx(path):
    root = ET.parse(path).getroot()
    pts = [(float(e.get("lat")), float(e.get("lon"))) for e in root.iter()
           if e.tag.split("}")[-1] in ("trkpt", "rtept")]
    out, d = [], 0.0
    for i, p in enumerate(pts):
        if i:
            d += haversine(pts[i - 1], p)
        out.append([round(p[0], 6), round(p[1], 6), round(d), round(d / (80 / 3.6))])  # assume 80 km/h
    return out


def thin(pts, min_gap=25):
    """Drop points closer than min_gap metres along the route (keeps last)."""
    out = [pts[0]]
    for p in pts[1:-1]:
        if p[2] - out[-1][2] >= min_gap:
            out.append(p)
    out.append(pts[-1])
    return out


def main(trip_dir):
    cfg = json.load(open(os.path.join(trip_dir, "trip.json")))
    if cfg.get("gpx"):
        pts, wps = from_gpx(os.path.join(trip_dir, cfg["gpx"])), []
    else:
        wps = geocode(cfg["waypoints"])
        pts = from_osrm(wps)
    pts = thin(pts)
    route = {"name": cfg.get("name", ""), "waypoints": wps, "distance_m": pts[-1][2],
             "duration_s": pts[-1][3], "points": pts}
    json.dump(route, open(os.path.join(trip_dir, "route.json"), "w"), separators=(",", ":"))
    print(f"{route['name']}: {len(pts)} points, {pts[-1][2]/1000:.0f} km, {pts[-1][3]/3600:.1f} h")
    for w in wps:
        print(f"  {w['name']:<12} {w['lat']:.4f},{w['lon']:.4f}  ({w.get('title','')})")


if __name__ == "__main__":
    main(sys.argv[1])
