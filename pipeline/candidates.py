"""Stage 2: every geotagged place near the route, with cheap interestingness signals.

  python pipeline/candidates.py trips/wlg-akl     -> candidates.json
Sources: Wikidata (incl. Heritage NZ list numbers, P3728) and English Wikipedia geosearch.
"""
import json, math, os, sys
from urllib.parse import unquote, quote
from common import get_json, RouteIndex

SPARQL = "https://query.wikidata.org/sparql"
WP = "https://en.wikipedia.org/w/api.php"
LANDMARK_M = 25000  # big visible features (volcanoes, mountains, lakes) may be this far away

Q_NEAR = """
SELECT ?item ?coord ?label ?label_mi ?desc ?article ?sl
  (GROUP_CONCAT(DISTINCT ?tl; separator="|") AS ?types)
  (GROUP_CONCAT(DISTINCT ?hl; separator="|") AS ?heritage) (SAMPLE(?hnz0) AS ?hnz)
WHERE {
  SERVICE wikibase:box { ?item wdt:P625 ?coord .
    bd:serviceParam wikibase:cornerSouthWest "Point(%(w)f %(s)f)"^^geo:wktLiteral .
    bd:serviceParam wikibase:cornerNorthEast "Point(%(e)f %(n)f)"^^geo:wktLiteral . }
  %(extra)s
  ?item wikibase:sitelinks ?sl .
  OPTIONAL { ?item rdfs:label ?label FILTER(LANG(?label) = "en") }
  OPTIONAL { ?item rdfs:label ?label_mi FILTER(LANG(?label_mi) = "mi") }
  OPTIONAL { ?item schema:description ?desc FILTER(LANG(?desc) = "en") }
  OPTIONAL { ?article schema:about ?item ; schema:isPartOf <https://en.wikipedia.org/> . }
  OPTIONAL { ?item wdt:P31 ?t . ?t rdfs:label ?tl FILTER(LANG(?tl) = "en") }
  OPTIONAL { ?item wdt:P1435 ?h . ?h rdfs:label ?hl FILTER(LANG(?hl) = "en") }
  OPTIONAL { ?item wdt:P3728 ?hnz0 }
} GROUP BY ?item ?coord ?label ?label_mi ?desc ?article ?sl
"""
# volcano, mountain, lake, waterfall, mountain range, crater lake, national park
LANDMARK_FILTER = """?item wdt:P31/wdt:P279? ?cls .
  VALUES ?cls { wd:Q8072 wd:Q8502 wd:Q23397 wd:Q34038 wd:Q46831 wd:Q204324 wd:Q46169 }"""


def chunks(points, length_m, buf_m):
    """Bounding boxes covering consecutive stretches of route, padded by buf_m."""
    out, start = [], 0
    for i, p in enumerate(points):
        if p[2] - points[start][2] >= length_m or i == len(points) - 1:
            seg = points[start:i + 1]
            lat_c = sum(q[0] for q in seg) / len(seg)
            dlat = buf_m / 111320
            dlon = buf_m / (111320 * math.cos(math.radians(lat_c)))
            out.append({"s": min(q[0] for q in seg) - dlat, "n": max(q[0] for q in seg) + dlat,
                        "w": min(q[1] for q in seg) - dlon, "e": max(q[1] for q in seg) + dlon})
            start = i
    return out


def wikidata(route, corridor):
    rows = []
    for extra, length, buf in (("", 15000, corridor + 300), (LANDMARK_FILTER, 60000, LANDMARK_M)):
        boxes = chunks(route["points"], length, buf)
        for b in boxes:
            q = Q_NEAR % dict(b, extra=extra)
            r = get_json(SPARQL, {"query": q, "format": "json"}, min_interval=1.0)
            for x in r["results"]["bindings"]:
                v = {k: x[k]["value"] for k in x}
                lon, lat = map(float, v["coord"].removeprefix("Point(").rstrip(")").split())
                rows.append({
                    "qid": v["item"].rsplit("/", 1)[1], "lat": lat, "lon": lon,
                    "label": v.get("label") or v.get("label_mi") or "", "label_mi": v.get("label_mi", ""),
                    "desc": v.get("desc", ""), "sitelinks": int(v["sl"]),
                    "title_wd": v["article"].rsplit("/wiki/", 1)[1].replace("_", " ") if "article" in v else "",
                    "types": [t for t in v.get("types", "").split("|") if t],
                    "heritage": [t for t in v.get("heritage", "").split("|") if t],
                    "hnz": v.get("hnz", ""), "landmark": bool(extra),
                })
                rows[-1]["title"] = unquote(rows[-1]["title_wd"])
        print(f"  wikidata {'landmarks' if extra else 'corridor'}: {len(boxes)} boxes, {len(rows)} rows so far")
    return rows


def geosearch(route, corridor):
    """English Wikipedia articles with coordinates (catches events, e.g. disasters)."""
    step = 7000
    radius = min(10000, int(math.hypot(corridor, step / 2)) + 200)
    rows, next_d = [], 0
    for p in route["points"]:
        if p[2] < next_d:
            continue
        next_d = p[2] + step
        r = get_json(WP, {"action": "query", "format": "json", "list": "geosearch", "gscoord": f"{p[0]}|{p[1]}",
                          "gsradius": radius, "gslimit": 500, "gsprimary": "primary"})
        for g in r["query"]["geosearch"]:
            rows.append({"title": g["title"], "lat": g["lat"], "lon": g["lon"]})
    print(f"  wikipedia geosearch: {len(rows)} rows")
    return rows


def wp_pages(titles, params):
    """Batched Wikipedia query (50 titles/request) following 'continue'; returns {title: page}."""
    pages = {}
    for i in range(0, len(titles), 50):
        base = dict(params, action="query", format="json", formatversion=2, redirects=1,
                    titles="|".join(titles[i:i + 50]))
        cont = {}
        while True:
            r = get_json(WP, dict(base, **cont))
            q = r.get("query", {})
            alias = {}
            for m in q.get("normalized", []) + q.get("redirects", []):
                alias[m["to"]] = alias.get(m["from"], m["from"])
            for pg in q.get("pages", []):
                key = alias.get(pg["title"], pg["title"])
                cur = pages.setdefault(key, {})
                for k, v in pg.items():
                    if isinstance(v, list):
                        cur.setdefault(k, []).extend(v)
                    elif isinstance(v, dict):
                        cur.setdefault(k, {}).update(v)
                    else:
                        cur[k] = v
            if "continue" not in r:
                break
            cont = r["continue"]
    return pages


def main(trip_dir, enrich=False, geo=False):
    """Default: Wikidata only (fast). --enrich adds Wikipedia signals; --geo adds Wikipedia geosearch.
    Wikipedia rate-limits shared cloud addresses hard, so those parts go slowly and resume from cache."""
    cfg = json.load(open(os.path.join(trip_dir, "trip.json")))
    route = json.load(open(os.path.join(trip_dir, "route.json")))
    corridor = cfg.get("corridor_m", 3000)
    path = os.path.join(trip_dir, "candidates.json")
    ix = RouteIndex(route)
    places = {}

    def add(row):
        p = ix.project(row["lat"], row["lon"]) or project_far(ix, row["lat"], row["lon"])
        limit = LANDMARK_M if row.get("landmark") else corridor
        if p is None or p["offset_m"] > limit:
            return
        if p["offset_m"] > corridor and (not row.get("title") or row.get("sitelinks", 0) < 5):
            return  # distant features only if notable (named hills by the hundred otherwise)
        key = row.get("qid") or "wp:" + row["title"]
        cur = places.get(key)
        if cur is None or p["offset_m"] < cur["offset_m"]:
            places[key] = dict(cur or {}, **row, **p)

    for row in wikidata(route, corridor):
        add(row)
    if geo:
        by_title = {v["title"] for v in places.values() if v.get("title")}
        for row in geosearch(route, corridor):
            if row["title"] not in by_title:
                add(row)
    print(f"  {len(places)} places within corridor")
    if enrich:
        # batches keyed on the form first fetched (keeps earlier cached requests valid), then a small
        # extra pass for titles that Wikidata gave URL-encoded (apostrophes, macrons)
        raw = sorted({v.get("title_wd") or v["title"] for v in places.values() if v.get("title")})
        fixed = sorted({v["title"] for v in places.values() if v.get("title") and v.get("title_wd") not in (None, v["title"])})
        p_info = {"prop": "info|pageprops", "ppprop": "wikibase_item|disambiguation"}
        p_cats = {"prop": "categories", "clshow": "!hidden", "cllimit": "max"}
        info, cats = wp_pages(raw, p_info), wp_pages(raw, p_cats)
        info.update(wp_pages(fixed, p_info))
        cats.update(wp_pages(fixed, p_cats))
        for v in places.values():
            t = v.get("title")
            if not t:
                continue
            pi, pc = info.get(t, {}), cats.get(t, {})
            v["length"] = pi.get("length", 0)
            v["categories"] = [c["title"].removeprefix("Category:") for c in pc.get("categories", [])]
            v["disambiguation"] = "disambiguation" in pi.get("pageprops", {})
            v["qid"] = v.get("qid") or pi.get("pageprops", {}).get("wikibase_item", "")
            v["label"] = v.get("label") or t
    out = sorted(places.values(), key=lambda v: v["along_m"])
    json.dump(out, open(path, "w"), ensure_ascii=False, indent=0)
    n_art = sum(1 for v in out if v.get("title"))
    n_her = sum(1 for v in out if v.get("hnz") or v.get("heritage"))
    n_lm = sum(1 for v in out if v.get("landmark"))
    print(f"wrote {len(out)} candidates ({n_art} with English Wikipedia articles, {n_her} heritage-listed, "
          f"{n_lm} distant landmarks){' + Wikipedia signals' if enrich else ''}")


def pageviews(trip_dir, keys):
    """Monthly page views (last 12 months) for a shortlist only - one request per article."""
    path = os.path.join(trip_dir, "candidates.json")
    cands = json.load(open(path))
    for v in cands:
        if (v.get("qid") or v.get("title")) in keys and v.get("title"):
            t = v["title"].replace(" ", "_")
            try:
                r = get_json("https://wikimedia.org/api/rest_v1/metrics/pageviews/per-article/en.wikipedia/"
                             f"all-access/user/{quote(t, safe='')}/monthly/20251201/20261130")
                v["views_year"] = sum(i["views"] for i in r.get("items", []))
            except Exception as e:
                print("   pageviews failed:", t, e)
    json.dump(cands, open(path, "w"), ensure_ascii=False, indent=0)


def project_far(ix, lat, lon):
    """Projection for points beyond the index grid (big landmarks): brute force over route."""
    best = None
    for i in range(0, len(ix.pts) - 1, 5):
        a = ix.pts[i]
        d = math.hypot((lon - a[1]) * ix.kx, (lat - a[0]) * ix.ky)
        if best is None or d < best[0]:
            best = (d, i)
    d, i = best
    a, b = ix.pts[i], ix.pts[min(i + 5, len(ix.pts) - 1)]
    dx, dy = (b[1] - a[1]) * ix.kx, (b[0] - a[0]) * ix.ky
    cross = dx * ((lat - a[0]) * ix.ky) - dy * ((lon - a[1]) * ix.kx)
    return {"offset_m": round(d), "along_m": a[2], "along_s": a[3], "side": "left" if cross > 0 else "right"}


if __name__ == "__main__":
    main(sys.argv[1], enrich="--enrich" in sys.argv, geo="--geo" in sys.argv)
