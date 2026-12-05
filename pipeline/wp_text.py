"""Fetch plain-text Wikipedia articles (cached) for story writing; prints them trimmed.

  python pipeline/wp_text.py "Title one" "Title two" ...   (CHARS=4000 to change length)
"""
import os, re, sys
from common import get_json

WP = "https://en.wikipedia.org/w/api.php"


def article(title):
    r = get_json(WP, {"action": "query", "format": "json", "formatversion": 2, "prop": "extracts|info",
                      "inprop": "url", "explaintext": 1, "exsectionformat": "plain", "redirects": 1,
                      "titles": title})
    pg = r["query"]["pages"][0]
    text = pg.get("extract", "")
    # drop reference-ish tail sections
    text = re.split(r"\n(See also|References|Notes|External links|Further reading|Bibliography)\n", text)[0]
    return pg.get("title", title), pg.get("fullurl", ""), text


if __name__ == "__main__":
    n = int(os.environ.get("CHARS", "3500"))
    for t in sys.argv[1:]:
        title, url, text = article(t)
        print(f"=== {title} | {url} | {len(text.split())} words")
        print(re.sub(r"\n{2,}", "\n", text)[:n])
