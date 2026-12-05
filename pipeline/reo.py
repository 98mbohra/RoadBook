import re, unicodedata
V = {'a':'a','e':'e','i':'i','o':'o','u':'u','ā':'aː','ē':'eː','ī':'iː','ō':'oː','ū':'uː'}
C = {'h':'h','k':'k','m':'m','n':'n','p':'p','r':'ɾ','t':'t','w':'w'}
DIPH_IPA = {'ai':'aɪ','au':'aʊ','ou':'oʊ','ei':'eɪ','oi':'ɔɪ'}
DIPH = {'ai','ae','ao','au','oi','oe','ou','ei','eu','iu'}
def syllables(word):
    w = unicodedata.normalize('NFC', word.lower())
    s, i = [], 0
    while i < len(w):
        onset = ''
        if w.startswith('wh', i): onset, i = 'f', i+2
        elif w.startswith('ng', i): onset, i = 'ŋ', i+2
        elif w[i] in C: onset, i = C[w[i]], i+1
        if i >= len(w) or w[i] not in V: i += 1; continue
        v = w[i]; i += 1
        nuc, heavy = V[v], len(V[v]) > 1
        if v in 'aeiou' and i < len(w) and w[i] in 'aeiou' and (v + w[i]) in DIPH:
            nuc, heavy = DIPH_IPA.get(v + w[i], V[v] + V[w[i]]), True; i += 1
        s.append((onset + nuc, heavy))
    return s
def reo_ipa(word):
    s = syllables(word)
    if not s: return ''
    k = next((j for j, (_, h) in enumerate(s) if h), 0)
    return ''.join(('ˈ' if j == k else '') + p for j, (p, _) in enumerate(s))
def speak_phonemes(k, text, lang='en-gb'):
    """Text with Māori words in {braces}: English part via espeak, Māori via rules."""
    out = []
    for part in re.split(r'(\{[^}]+\})', text):
        if part.startswith('{'):
            out.append(' '.join(reo_ipa(w) for w in part[1:-1].split()))
        elif part.strip():
            lead = ' ' if part[0] == ' ' else ''
            ph = k.tokenizer.phonemize(part, lang)
            out.append(lead + ph + (' ' if part[-1] == ' ' else ''))
    return ''.join(out).replace('  ', ' ')
