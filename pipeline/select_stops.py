"""Stage 5: spacing - keep the best item per ~spacing_min minutes of driving.

  python pipeline/select_stops.py trips/wlg-akl
Inputs: scored.json, ratings.json ({key: [rating 1-10, note]}), papers_picks.json ({key: [rating, dnz_id, note]})
Output: selected.json (in route order), printed as a table for review.
"""
import json, os, sys


def main(trip_dir):
    cfg = json.load(open(os.path.join(trip_dir, "trip.json")))
    spacing = cfg.get("spacing_min", 12) * 60
    min_gap = cfg.get('min_gap_frac', 0.6) * spacing
    scored = json.load(open(os.path.join(trip_dir, "scored.json")))
    ratings = json.load(open(os.path.join(trip_dir, "ratings.json")))
    papers = json.load(open(os.path.join(trip_dir, "papers.json")))
    pp_picks = json.load(open(os.path.join(trip_dir, "papers_picks.json")))
    pool = []
    by_key = {(v.get("qid") or v.get("title")): v for v in scored}
    for v in scored:
        key = v.get("qid") or v.get("title")
        if key in ratings:
            rating, note, *anchor = ratings[key]
            at = by_key.get(anchor[0]) if anchor else None     # optional: tell the story at another site
            pos = {k: at[k] for k in ("along_m", "along_s", "side", "offset_m", "lat", "lon")} if at else {}
            pool.append(dict(v, key=key, kind="place", rating=rating, note=note, **pos))
    by_town = {t["name"]: t for t in papers}
    for town, (rating, dnz_id, note, *anchor) in pp_picks.items():
        t = by_town[town]
        story = next(s for s in t["stories"] if s["dnz_id"] == dnz_id)
        at = by_key.get(anchor[0]) if anchor else None     # optional: place the story at a specific site
        pool.append({"key": f"pp:{dnz_id}", "kind": "paperspast", "label": town, "rating": rating, "note": note,
                     "along_m": (at or t)["along_m"], "along_s": at["along_s"] if at else None,
                     "side": at.get("side", "") if at else "", "offset_m": at["offset_m"] if at else 0,
                     "lat": (at or t)["lat"], "lon": (at or t)["lon"], "paper": story})
    # papers stories sit at their town; take time-along from the nearest scored place
    for p in pool:
        if p["along_s"] is None:
            near = min(scored, key=lambda v: abs(v["along_m"] - p["along_m"]))
            p["along_s"], p["side"], p["offset_m"] = near["along_s"], near.get("side", ""), 0
    pool.sort(key=lambda p: (-p["rating"], -p.get("score", 0)))
    chosen = []
    for p in pool:
        if all(abs(p["along_s"] - c["along_s"]) >= min_gap for c in chosen):
            chosen.append(p)
    chosen.sort(key=lambda p: p["along_s"])
    json.dump(chosen, open(os.path.join(trip_dir, "selected.json"), "w"), ensure_ascii=False, indent=1)
    last = 0
    for c in chosen:
        gap = (c["along_s"] - last) / 60
        last = c["along_s"]
        print(f"{c['along_s']/60:5.0f} min (+{gap:3.0f})  {c['along_m']/1000:4.0f} km  {c['rating']:>2}  "
              f"{c['kind']:<10} {c['label'][:38]:<38} {c['note'][:60]}")
    total = scored and max(v["along_s"] for v in scored) / 60
    print(f"{len(chosen)} stops over {total:.0f} min; target ~{total / (spacing / 60):.0f}")


if __name__ == "__main__":
    main(sys.argv[1])
