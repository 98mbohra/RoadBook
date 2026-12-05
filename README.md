# Road Storyteller (RoadBook)

Short spoken stories about places you're about to drive past. A pipeline builds a trip ahead of time: route, places, old-newspaper finds, chosen stops, written stories and narration. A single static web page then plays the stories in the car from GPS, and works offline once loaded.

First trip: **Wellington → Auckland via SH1** (`trips/wlg-akl`). It has 36 stops, about one every 15 minutes over roughly 9 hours of driving.

## Using the player (iPhone)

1. Open the GitHub Pages URL in Safari: `https://98mbohra.github.io/RoadBook/`.
2. Wait for **Offline ready**. Every story and audio file is now on the phone.
3. Optional: Share → **Add to Home Screen**.
4. In the car: mount the phone, tap **Start drive**, and allow location. The screen stays on.
5. As you approach a stop you hear a ~15 s hook. Tap the big **More** button, or say "more" where speech recognition is available, for the 1–2 minute story.
6. **Simulate drive** replays the whole route at speed, for testing at a desk.

Played stops are remembered on the phone. **☰ → Forget what's been played** clears them.

## Building a trip

```
pip install -r requirements.txt          # plus ffmpeg
python pipeline/route.py trips/wlg-akl              # OSRM route from trip.json waypoints (or a GPX)
python pipeline/candidates.py trips/wlg-akl --enrich # Wikidata places within corridor_m + Wikipedia signals
python pipeline/score.py trips/wlg-akl              # cheap interestingness score -> shortlist.tsv
python pipeline/papers.py trips/wlg-akl             # Papers Past (DigitalNZ API) odd stories per town
#   ratings.json / papers_picks.json are hand ratings (1-10) of the shortlist and newspaper finds
python pipeline/select_stops.py trips/wlg-akl       # best item per ~spacing_min of driving
#   stories_*.json are the written hooks and stories, keyed like selected.json
python pipeline/make_stops.py trips/wlg-akl         # merge -> stops.json
python pipeline/tts.py trips/wlg-akl                # Kokoro narration -> docs/trips/<trip>/audio
python pipeline/build_player.py trips/wlg-akl       # -> docs/trips/<trip>/trip.json
```

Helpers: `pipeline/wp_text.py "Title"` prints a Wikipedia article's plain text, and `pipeline/pp_text.py <id>` prints a Papers Past article's text.

The DigitalNZ API key is read from the `DIGITALNZ_KEY` environment variable when present. Never commit it.

## Sources, licences and care

- **Wikipedia / Wikidata.** Stories based on Wikipedia text are CC BY-SA 4.0; each stop links to its article. Wikidata is CC0.
- **Papers Past** (National Library of New Zealand), via the **DigitalNZ** API. The newspaper items used are pre-1925 and marked "no known copyright restrictions"; each stop links to its article.
- **Heritage New Zealand List.** List numbers come from Wikidata, and stops link to their list entry.
- **Routing:** OSRM public demo server (OpenStreetMap data © OpenStreetMap contributors, ODbL).
- **Voice:** Kokoro-82M (Apache 2.0), voice `bf_emma`. Te reo Māori words are spoken from rule-based phonemes, not English spelling. Overrides go in `pipeline/pronunciations.json`.
- **Accuracy.** Stories use only facts from the linked sources. Anything uncertain is flagged (⚑) in the player's list.
- **Māori stories** (✦) are retold from English-language sources. Each carries a note saying which iwi or Te Ara sources it has *not* yet been checked against. Where possible, prefer sanctioned sources (iwi, Te Ara, Heritage NZ) before sharing more widely.
