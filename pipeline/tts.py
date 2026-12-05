"""Stage 7: narrate hooks and stories with Kokoro (open-weight TTS), te reo Māori words spoken from phonemes.

  python pipeline/tts.py trips/wlg-akl [stop_id ...]   -> docs/trips/<trip>/audio/<id>_hook.mp3, _story.mp3
"""
import json, os, re, subprocess, sys, unicodedata
import numpy as np
from reo import reo_ipa

HERE = os.path.dirname(os.path.abspath(__file__))
MODELS = os.path.join(HERE, "..", ".cache", "models")
URL = "https://github.com/thewh1teagle/kokoro-onnx/releases/download/model-files-v1.0/"
VOICE, LANG, SPEED = "bf_emma", "en-gb", 1.0
COMMON_REO = set("""pā marae iwi hapū whare waka maunga awa roto wai tapu taonga kōrero rangatira pākehā haka hāngi
kai kauri rimu tōtara kererū tūī moa mana whenua tangata atua taniwha tohunga ariki wairua whakapapa karakia pōwhiri
waiata mauri utu mere patu whānau tamariki kuia kaumātua aotearoa māori rātā rata mānuka manuka kauri hine tama tōtara totara rimu
kiekie tihi tūpuna kūmara kumara rohe kaitiaki ara arawa toa taupo""".split())
PARTICLES = {"te", "ngā", "nga", "o", "a", "i", "ki", "ā", "ō", "nui", "iti", "e"}   # reo only beside reo words
NOT_REO = {"Nieuwe", "Europe"}
ENGLISH = set("""were here more home time take make made side tone mine wine whine hate rate note wore pure cure
tune whom whim kite hike mike poke tore tame name mane ware mere""".split()) - COMMON_REO
PHONOTACTIC = re.compile(r"^(?:(?:wh|ng|[hkmnprtw])?[aeiouāēīōū])+$", re.I)


def models():
    os.makedirs(MODELS, exist_ok=True)
    for f, src in (("kokoro.onnx", "kokoro-v1.0.int8.onnx"), ("voices.bin", "voices-v1.0.bin")):
        p = os.path.join(MODELS, f)
        if not os.path.exists(p):
            subprocess.run(["curl", "-sSL", "-o", p, URL + src], check=True)
    from kokoro_onnx import Kokoro
    return Kokoro(os.path.join(MODELS, "kokoro.onnx"), os.path.join(MODELS, "voices.bin"))


def english_words():
    try:
        from english_words import get_english_words_set
        return get_english_words_set(["web2", "gcide"], lower=True)
    except Exception:
        return set()


def gazetteer(trip_dir):
    """Māori-looking place-name words from this trip's own place list (capitalised, te reo phonotactics)."""
    words, eng = set(), english_words() | ENGLISH
    for f in ("candidates.wikidata.json", "candidates.json"):
        p = os.path.join(trip_dir, f)
        if os.path.exists(p):
            for v in json.load(open(p)):
                for lab in (v.get("label", ""), v.get("label_mi", "")):
                    for w in re.findall(r"[A-ZĀĒĪŌŪ][a-zāēīōū]+", lab):
                        if len(w) >= 4 and PHONOTACTIC.match(w) and w.lower() not in eng and w not in NOT_REO:
                            words.add(w)
            break
    return words


ONES = "zero one two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen seventeen eighteen nineteen".split()
TENS = "_ _ twenty thirty forty fifty sixty seventy eighty ninety".split()


def two_digits(n):
    return ONES[n] if n < 20 else TENS[n // 10] + ("" if n % 10 == 0 else "-" + ONES[n % 10])


def year_words(m):
    y = int(m.group(0))
    hi, lo = divmod(y, 100)
    if lo == 0:
        return two_digits(hi) + " hundred"
    return two_digits(hi) + " " + ("oh " + ONES[lo] if lo < 10 else two_digits(lo))


def speak_numbers(text):
    """Years as people say them: 1922 -> nineteen twenty-two, 1905 -> nineteen oh five."""
    return re.sub(r"(?<![\d.])(?<!\d,)1[6-9]\d\d(?!\d)(?!,\d)", year_words, text)


class Narrator:
    def __init__(self, trip_dir):
        self.k = models()
        self.over = {k: v for k, v in json.load(open(os.path.join(HERE, "pronunciations.json"))).items() if k[0] != "_"}
        self.gaz = gazetteer(trip_dir)
        self.eng = english_words() | ENGLISH

    def is_reo(self, w):
        bare = w.strip(".,;:!?'\"()—-")
        if bare in self.over:         # hand-checked pronunciations (te reo or any other language)
            return True
        if not bare or bare in NOT_REO:
            return False
        if bare.lower() in COMMON_REO:
            return True
        if re.search(r"[āēīōū]", bare.lower()) and PHONOTACTIC.match(bare):
            return True
        if bare in self.gaz:
            return True
        # any other capitalised name that can only be te reo (e.g. Kurangaituku, Whakarewarewa)
        return bare[0].isupper() and len(bare) >= 5 and bool(PHONOTACTIC.match(bare)) and bare.lower() not in self.eng

    def token_is_reo(self, core):
        parts = [p for p in core.split("-") if p]
        if not parts:
            return False
        if len(parts) > 1:   # Tama-te-kapua, Ō-hine-puhiawe: one reo part and all parts reo-shaped
            return any(self.is_reo(p) for p in parts) and all(PHONOTACTIC.match(p) for p in parts)
        return self.is_reo(parts[0])

    def reo_flags(self, cores):
        flags = [self.token_is_reo(c) for c in cores]
        for _ in range(2):   # particles take their neighbours' language: "Te Kōhatu o Hatupatu"
            for i, c in enumerate(cores):
                if flags[i] or c.lower() not in PARTICLES:
                    continue
                nxt = i + 1 < len(cores) and flags[i + 1]
                prv = i > 0 and flags[i - 1]
                if c.lower() in ("te", "ngā", "nga", "ki"):
                    flags[i] = nxt
                elif c.lower() in ("nui", "iti"):
                    flags[i] = prv
                else:
                    flags[i] = nxt and prv
        return flags

    def phonemes(self, sentence):
        """English via espeak (Kokoro's own), te reo words via rules or overrides."""
        out, eng = [], []

        def flush():
            if eng:
                out.append(self.k.tokenizer.phonemize(" ".join(eng), LANG)); eng.clear()

        toks = []
        for tok in sentence.split():
            m = re.match(r"^([\"'(]*)(.*?)([.,;:!?'\")—-]*)$", tok)
            pre, core, post = m.groups()
            poss = re.search(r"['’]s$", core)          # Hatupatu's -> Hatupatu + z
            toks.append((tok, pre, core[:-2] if poss else core, post, bool(poss)))
        flags = self.reo_flags([t[2] for t in toks])
        for (tok, pre, core, post, poss), reo in zip(toks, flags):
            parts = core.split("-") if "-" in core else [core]
            if core and reo:
                flush()
                ipa = " ".join(self.over.get(p, reo_ipa(p)) for p in parts if p) + ("z" if poss else "")
                if core.lower() in PARTICLES:          # te, o, a ... unstressed
                    ipa = ipa.replace("ˈ", "")
                out.append(ipa + (post if post in (",", ".", "?", "!", ";", ":") else ""))
            else:
                eng.append(tok)
        flush()
        return " ".join(out)

    def say(self, text, path):
        text = speak_numbers(text)
        sents = [s for s in re.split(r"(?<=[.!?…])\s+", text.strip()) if s]
        chunks, sr = [], 24000
        for s in sents:
            ph = self.phonemes(s)
            a, sr = self.k.create(ph, voice=VOICE, speed=SPEED, is_phonemes=True)
            chunks += [a, np.zeros(int(sr * 0.28), dtype=np.float32)]
        audio = np.concatenate(chunks) if chunks else np.zeros(sr, dtype=np.float32)
        raw = (np.clip(audio, -1, 1) * 32767).astype("<i2").tobytes()
        subprocess.run(["ffmpeg", "-loglevel", "error", "-y", "-f", "s16le", "-ar", str(sr), "-ac", "1", "-i", "-",
                        "-af", "loudnorm=I=-16:TP=-1.5", "-ar", "24000", "-b:a", "48k", path], input=raw, check=True)
        return len(audio) / sr


def main(trip_dir, only=()):
    trip_id = os.path.basename(os.path.normpath(trip_dir))
    stops = json.load(open(os.path.join(trip_dir, "stops.json")))
    out = os.path.join(HERE, "..", "docs", "trips", trip_id, "audio")
    os.makedirs(out, exist_ok=True)
    n = Narrator(trip_dir)
    for s in stops:
        if only and s["id"] not in only:
            continue
        for part in ("hook", "story"):
            text = s.get(part + "_text")
            if not text:
                continue
            fn = f"{s['id']}_{part}.mp3"
            stamp = os.path.join(out, fn + ".txt")   # re-render only when the text changes
            if os.path.exists(stamp) and open(stamp).read() == text and os.path.exists(os.path.join(out, fn)):
                s[part + "_audio"] = "audio/" + fn
                continue
            secs = n.say(text, os.path.join(out, fn))
            open(stamp, "w").write(text)
            s[part + "_audio"] = "audio/" + fn
            print(f"  {fn}: {secs:.0f}s")
    json.dump(stops, open(os.path.join(trip_dir, "stops.json"), "w"), ensure_ascii=False, indent=1)


if __name__ == "__main__":
    main(sys.argv[1], set(sys.argv[2:]))
