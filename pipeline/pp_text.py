"""Print Papers Past article text for given DigitalNZ ids (from cached search results, else the API)."""
import glob, json, os, sys, textwrap
from common import get_json, CACHE

def index():
    idx = {}
    for f in glob.glob(os.path.join(CACHE, "*", "*.json")):
        try:
            d = json.load(open(f))
        except Exception:
            continue
        s = d.get("search") if isinstance(d, dict) else None
        for r in (s.get("results", []) if isinstance(s, dict) else []):
            if "fulltext" in r:
                idx[r["id"]] = r
    return idx

if __name__ == "__main__":
    limit = int(os.environ.get("CHARS", "1800"))
    idx = index()
    for a in sys.argv[1:]:
        i = int(a)
        r = idx.get(i) or get_json(f"https://api.digitalnz.org/v3/records/{i}.json")["record"]
        t = r.get("fulltext") or ""
        print(f"=== {i} {r['title']} | {r.get('landing_url')} | {len(t.split())} words")
        print(textwrap.fill(t[:limit], 160))
