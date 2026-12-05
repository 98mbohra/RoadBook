"""Stage 6: package a trip for the player: docs/trips/<trip>/trip.json (+ audio already in docs/trips/<trip>/audio).

  python pipeline/build_player.py trips/wlg-akl [stops.json]
"""
import json, os, sys

def thin(points, gap=150):
    out = [points[0]]
    for p in points[1:-1]:
        if p[2] - out[-1][2] >= gap:
            out.append(p)
    return out + [points[-1]]

def main(trip_dir, stops_file=None):
    trip_id = os.path.basename(os.path.normpath(trip_dir))
    cfg = json.load(open(os.path.join(trip_dir, "trip.json")))
    route = json.load(open(os.path.join(trip_dir, "route.json")))
    stops = json.load(open(stops_file or os.path.join(trip_dir, "stops.json")))
    out_dir = os.path.join(os.path.dirname(__file__), "..", "docs", "trips", trip_id)
    os.makedirs(out_dir, exist_ok=True)
    for s in stops:
        for k in ("hook_audio", "story_audio"):
            if s.get(k) and not os.path.exists(os.path.join(out_dir, s[k])):
                print(f"  warning: {s['id']} {k} missing -> phone voice fallback"); s[k] = ""
    data = {"name": cfg.get("name", trip_id), "route": [[p[0], p[1], p[2], p[3]] for p in thin(route["points"])],
            "stops": sorted(stops, key=lambda s: s["along_m"])}
    json.dump(data, open(os.path.join(out_dir, "trip.json"), "w"), ensure_ascii=False, separators=(",", ":"))
    print(f"docs/trips/{trip_id}/trip.json: {len(data['route'])} route points, {len(stops)} stops")

if __name__ == "__main__":
    main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else None)
