"""Stage 6a: merge selected stops with written stories -> stops.json for narration and the player.

  python pipeline/make_stops.py trips/wlg-akl
Stories live in stories_*.json in the trip folder, keyed like selected.json ('pp:<id>' or a Wikidata QID).
Hooks may start with {approach}, filled from the stop's side and distance from the road.
"""
import glob, json, os, re, sys

LICENCE = {"pp": "Papers Past, National Library of NZ: no known copyright restrictions",
           "wp": "Wikipedia, CC BY-SA 4.0", "hnz": "Heritage New Zealand List entry"}


def approach(stop):
    off, side = stop.get("offset_m", 0), stop.get("side", "")
    if off < 400 or side not in ("left", "right"):
        return "Coming up"
    if off > 4000:
        return f"Look out to your {side}"
    return f"Coming up on your {side}"


def main(trip_dir):
    sel = json.load(open(os.path.join(trip_dir, "selected.json")))
    stories = {}
    for f in sorted(glob.glob(os.path.join(trip_dir, "stories_*.json"))):
        stories.update(json.load(open(f)))
    old = {}
    p = os.path.join(trip_dir, "stops.json")
    if os.path.exists(p):
        old = {s["key"]: s for s in json.load(open(p))}
    stops, missing = [], []
    for s in sel:
        st = stories.get(s["key"])
        if not st:
            missing.append(f"{s['key']} {s['label']} ({s['along_m']//1000} km)")
            continue
        sid = re.sub(r"[^a-z0-9]+", "-", (st["name"]).lower()).strip("-")[:40] + "-" + re.sub(r"\W", "", s["key"])[-8:]
        srcs = []
        for src in st["sources"]:
            kind = "pp" if "paperspast" in src["url"] else "hnz" if "heritage.org.nz" in src["url"] else "wp"
            srcs.append(dict(src, licence=src.get("licence", LICENCE[kind])))
        stop = {"id": sid, "key": s["key"], "name": st["name"], "lat": s["lat"], "lon": s["lon"],
                "along_m": s["along_m"], "along_s": s["along_s"], "side": s.get("side", ""),
                "offset_m": s.get("offset_m", 0), "kind": s["kind"],
                "hook_text": st["hook"].replace("{approach}", approach(s)), "story_text": st["story"],
                "sources": srcs, "flags": st.get("flags", []), "maori": bool(st.get("maori_note")),
                "maori_note": st.get("maori_note", "")}
        prev = old.get(s["key"], {})
        for k in ("hook_audio", "story_audio"):   # keep audio paths; tts.py re-renders if text changed
            if prev.get(k):
                stop[k] = prev[k]
        stops.append(stop)
    json.dump(stops, open(p, "w"), ensure_ascii=False, indent=1)
    print(f"{len(stops)} stops written; {len(missing)} selected without a story yet")
    for m in missing:
        print("   needs story:", m)


if __name__ == "__main__":
    main(sys.argv[1])
