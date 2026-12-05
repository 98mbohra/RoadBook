"""Stage 4a: Papers Past (via DigitalNZ) - odd or human old news stories for each town on the route.

  python pipeline/papers.py trips/wlg-akl         -> papers.json (shortlist per town, for hand picking)
Requires the DigitalNZ key to be sent as the Authentication-Token header (the proxy injects it here;
elsewhere set DIGITALNZ_KEY).
"""
import json, os, re, sys, unicodedata
from common import get_json

API = "https://api.digitalnz.org/v3/records.json"
ODD = ("strange curious extraordinary remarkable mysterious sensational eccentric ghost runaway thrilling "
       "narrow escape adventure bizarre weird freak novel peculiar unusual amazing astonishing hermit "
       "eloped elopement lost found buried treasure wager bet giant monster record").split()
SKIP_TITLE = re.compile(r"advertisement|^page \d|telegram|news in brief|local and general|general news|"
                        r"personal|shipping|tenders|notices|sporting|football|cricket|racing|trotting|"
                        r"meetings|stock|markets|parliament|latest|cable|wireless|items|notes\b|"
                        r"correspondence|letters", re.I)
TOWN_TYPES = re.compile(r"^(town|village|city|big city|largest city|capital city|settlement|locality|borough|human settlement|town in new zealand|rural settlement|hamlet|unincorporated community)$", re.I)


def fold(s):
    """Old newspapers have no macrons: Taupō -> taupo."""
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()


def town_name(label):
    return re.sub(r",.*$", "", label).strip()


def towns_on_route(cands, corridor):
    seen, out = set(), []
    for v in sorted(cands, key=lambda v: v["along_m"]):
        if v["offset_m"] > corridor or not any(TOWN_TYPES.search(t) for t in v.get("types", [])):
            continue
        name = town_name(v.get("label") or v.get("title", ""))
        if len(name) < 3 or fold(name) in seen:
            continue
        seen.add(fold(name))
        out.append({"name": name, "qid": v.get("qid"), "along_m": v["along_m"], "views60": v.get("views60", 0),
                    "lat": v["lat"], "lon": v["lon"]})
    return out


def search(q, page=1, per_page=60):
    headers = {}
    if os.environ.get("DIGITALNZ_KEY"):
        headers["Authentication-Token"] = os.environ["DIGITALNZ_KEY"]
    return get_json(API, {"text": q, "and[primary_collection][]": "Papers Past", "per_page": per_page,
                          "page": page, "fields": "id,title,date,publisher,landing_url,usage,rights,fulltext"},
                    headers=headers, min_interval=0.4)["search"]["results"]


def excerpt(text, word, width=450):
    i = text.find(word)
    if i < 0:
        return text[:width * 2]
    return text[max(0, i - width): i + width]


def judge(rec, town, context):
    title = rec.get("title", "")
    head = re.sub(r"\s*\([^()]*\d{4}\)\s*$", "", title)  # strip "(Paper, date)"
    if SKIP_TITLE.search(head):
        return None
    text = (rec.get("fulltext") or "").lower()
    w = fold(town)
    n_town = len(re.findall(r"\b%s\b" % re.escape(w), text))
    in_title = w in fold(head)
    ctx = sorted({c for c in context if re.search(r"\b%s\b" % re.escape(c), text)})
    local_paper = any(c in fold(" ".join(rec.get("publisher", []))) for c in context + [w])
    # duplicate-name guard: need evidence this is OUR town, not the English one or a surname
    if not (in_title or ctx or local_paper) or n_town == 0:
        return None
    odd = [o for o in ODD if re.search(r"\b%s" % o, text)]
    odd_t = [o for o in ODD if re.search(r"\b%s" % o, head.lower())]
    words = len(text.split())
    s = 3 * len(odd_t) + min(len(odd), 4) + (2 if in_title else 0) + min(n_town, 3) + min(len(ctx), 2) \
        + (1 if local_paper else 0) - (2 if words < 80 else 0) - (2 if words > 2500 else 0)
    return {"score": s, "title": title, "date": (rec.get("date") or [""])[0][:10], "url": rec.get("landing_url"),
            "publisher": rec.get("publisher"), "usage": rec.get("usage"), "rights": rec.get("rights"),
            "dnz_id": rec["id"], "context": ctx, "odd": odd, "words": words, "excerpt": excerpt(text, w)}


def main(trip_dir, only=None):
    cfg = json.load(open(os.path.join(trip_dir, "trip.json")))
    src = os.path.join(trip_dir, "candidates.json")
    if not os.path.exists(src) or os.path.exists(os.path.join(trip_dir, "candidates.wikidata.json")):
        src = os.path.join(trip_dir, "candidates.wikidata.json")
    cands = json.load(open(src))
    towns = towns_on_route(cands, cfg.get("corridor_m", 3000))
    region = [fold(x) for x in cfg.get("region_terms", [])]
    out = []
    for i, t in enumerate(towns):
        if only and fold(t["name"]) not in only:
            continue
        near = [fold(o["name"]) for o in towns if o is not t and abs(o["along_m"] - t["along_m"]) < 60000]
        context = sorted(set(near + region) - {fold(t["name"])})
        q = '"%s" AND (%s)' % (fold(t["name"]), " OR ".join('"%s"' % o if " " in o else o for o in ODD))
        hits, seen = [], set()
        for page in (1, 2):
            for rec in search(q, page):
                j = judge(rec, t["name"], context)
                if j and j["dnz_id"] not in seen:
                    seen.add(j["dnz_id"]); hits.append(j)
        if len(hits) < 5 and near:
            # ambiguous or rare name: ask for articles that also name a neighbouring place
            q2 = '"%s" AND (%s)' % (fold(t["name"]), " OR ".join('"%s"' % c for c in near[:8]))
            for rec in search(q2, 1):
                j = judge(rec, t["name"], context)
                if j and j["dnz_id"] not in seen:
                    seen.add(j["dnz_id"]); hits.append(j)
        hits.sort(key=lambda h: -h["score"])
        out.append(dict(t, context=context, stories=hits[:10]))
        print(f"{t['along_m']//1000:4d} km  {t['name']:<22} {len(hits):3d} kept   "
              + (hits[0]["title"][:70] if hits else "-"))
    json.dump(out, open(os.path.join(trip_dir, "papers.json"), "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1], set(fold(a) for a in sys.argv[2:]) or None)
