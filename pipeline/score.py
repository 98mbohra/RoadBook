"""Stage 3a: cheap interestingness score; writes shortlist.txt for hand rating (1-10).

  python pipeline/score.py trips/wlg-akl [N]
Outputs scored.json (all, sorted by score) and shortlist.tsv (top N, one line each) for rating.
Ratings go in ratings.json: {"Q123": [8, "why"], ...}
"""
import json, math, os, re, sys

BOOST = {  # regex over categories/description/types -> points
    r"disaster|accident|crash|derail|collapse|explosion|fire of|tragedy": 4,
    r"earthquake|eruption|lahar|volcan|geotherm|hot spring|tsunami|flood": 3,
    r"battle|massacre|siege|\bpā\b|\bpa\b|fortif|redoubt|stockade|invasion|new zealand wars": 3,
    r"murder|crime|prison|gaol|execution|hanging|ghost|haunted|mystery|legend|myth": 3,
    r"filming location|film location|films shot|set in": 3,
    r"shipwreck|lighthouse|tunnel|viaduct|bridge|spiral": 2,
    r"category 1|historic place|heritage|listed": 2,
    r"museum|monument|cemetery|meeting house|marae|whare|observatory": 1,
    r"war memorial|cenotaph|memorial gate|church|cathedral|chapel": 0.3,
    r"largest|longest|highest|first|oldest|only|world": 1,
    r"novelty|roadside attraction|giant|big things": 3,
}
PENALTY = {
    r"\b(street|road|highway|motorway|expressway|intersection|interchange)\b": -4,
    r"school|kindergarten|college\b": -3,
    r"statistical area|census|electorate|ward\b|constituency|mesh block|suburb of": -4,
    r"\bfarm\b|sports ground|stadium|golf|racecourse|shopping|supermarket|company|business|retail": -2,
    r"radio station|television station|transmitter|weather station": -3,
    r"stream|creek|tributary|drain": -2,
}


def text_of(v):
    return " | ".join([v.get("label", ""), v.get("desc", ""), " ".join(v.get("types", [])),
                       " ".join(v.get("categories", [])), " ".join(v.get("heritage", []))]).lower()


def score(v):
    if v.get("disambiguation"):
        return -99, []
    s, why = 0.0, []
    if v.get("title"):
        s += 2 + 1.2 * math.log10(1 + v.get("views60", 0)) + 1.0 * math.log10(1 + v.get("length", 0) / 1000)
    s += 1.5 * math.log10(1 + v.get("sitelinks", 0))
    if v.get("hnz") or v.get("heritage"):
        s += 2; why.append("heritage")
    t = text_of(v)
    for pat, pts in list(BOOST.items()) + list(PENALTY.items()):
        if re.search(pat, t):
            s += pts; why.append(f"{pat.split('|')[0].strip(chr(92)+'b()')}{pts:+g}")
    if v.get("landmark") or v.get("side") == "far":
        s += 1
    if v["offset_m"] > 1500 and not v.get("landmark"):
        s -= 0.5  # further from road: harder to point at
    return round(s, 2), why


def main(trip_dir, per_slot=8):
    cfg = json.load(open(os.path.join(trip_dir, "trip.json")))
    slot_s = cfg.get("spacing_min", 12) * 60
    c = json.load(open(os.path.join(trip_dir, "candidates.json")))
    for v in c:
        v["score"], v["why"] = score(v)
    c.sort(key=lambda v: -v["score"])
    json.dump(c, open(os.path.join(trip_dir, "scored.json"), "w"), ensure_ascii=False, indent=0)
    # shortlist: the best few in every slot of driving time, so quiet rural stretches get candidates too
    taken, short = {}, []
    for v in c:
        slot = v["along_s"] // slot_s
        if v["score"] > 0 and taken.get(slot, 0) < per_slot:
            taken[slot] = taken.get(slot, 0) + 1
            short.append(v)
    short.sort(key=lambda v: v["along_s"])
    with open(os.path.join(trip_dir, "shortlist.tsv"), "w") as f:
        for v in short:
            cats = "; ".join(x for x in v.get("categories", []) if not re.search(r"articles|pages|wikidata|coordinates", x, re.I))[:160]
            f.write("\t".join(str(x) for x in [v["qid"] or v.get("title"), v["score"], f"{v['along_m']//1000}km",
                    v["side"], f"{v['offset_m']}m", v.get("label") or v.get("title"), v.get("desc", "")[:80],
                    ",".join(v.get("types", []))[:60], v.get("views60", 0), cats]) + "\n")
    print(f"scored {len(c)}; shortlist {len(short)} ({per_slot} per {slot_s // 60}-min slot) -> shortlist.tsv")


if __name__ == "__main__":
    main(sys.argv[1], int(sys.argv[2]) if len(sys.argv) > 2 else 8)
