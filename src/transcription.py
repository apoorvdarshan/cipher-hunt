"""Parse DECODE transcription files into cipher tokens and inline answers.

DECODE transcriptions (DECRYPT project guidelines) look like this (made-up example):

  #CATALOG NAME: Example Archive, vol. 12       header and comment lines start with '#'
  <CLEARTEXT FR A Paris le 3 mai>               text that was never enciphered
  <PLAINTEXT FR le roi est parti hier>          decipherment of the nearby cipher line
  3 1 4 1 5 9 2 6 5 3 5 8 9 7 9                 cipher symbols, separated by spaces
  <SPACE> <RETURN> <CATCHWORD ...>              other markup, ignored

A '?' after a symbol marks an uncertain reading (the symbol is kept); '?' or '_' alone
is an unreadable symbol. Numbers are written three ways, and each becomes one token:
  "12.305.77.48,261.48.9,"       numbers joined by dots and commas
  "2 0 8 . 6 3 . 1 5 1"          one digit per token, numbers separated by "." (208 63 151);
  "4 5 2  1 9 0 7"               or by double spaces (452 1907); a line break or tag also
                                  ends a number
  "512 86 340 77"                whole numbers separated by spaces
"""
import re
import unicodedata

ALPHA = "ABCDEFGHIKLMNOPQRSTUWXYZ"
_ALPHA_SET = set(ALPHA)
_SPECIAL = {"Æ": "AE", "Œ": "OE", "ß": "SS", "Ø": "O", "Ł": "L", "Ð": "D", "Þ": "TH"}
_TAG = re.compile(r"<\s*([A-Za-z_]+)\b([^<>]*)>")
_DOTTED = re.compile(r"\d+(?:[.,;:]\d+)+[.,;:]?")
_UNREADABLE = {"?", "??", "???", "_", "__", "*", "...", "…"}
PLAIN_TAGS = {"PLAINTEXT", "PAINTEXT", "PLAIN"}
CLEAR_TAGS = {"CLEARTEXT", "CLEAR"}
UNREADABLE_TAGS = {"IL", "ILLEGIBLE", "UNREADABLE"}


def letters(text):
    """Reduce text to the solver's 24-letter alphabet (as in build_lm.py)."""
    t = text.upper()
    for k, v in _SPECIAL.items():
        t = t.replace(k, v)
    t = unicodedata.normalize("NFD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = t.replace("J", "I").replace("V", "U")
    return "".join(ch for ch in t if ch in _ALPHA_SET)


_DIGITISH = re.compile(r"\d[\d_^~/+']*\??$")
_SEPS = {".", ",", "-", ";", ":"}


def _items(chunk):
    """Whitespace tokens, plus "nl" for line breaks and "sep" for runs of 2+ spaces."""
    out = []
    lines = chunk.split("\n")
    for j, line in enumerate(lines):
        for part in re.split(r"( {2,}|\t+)", line):
            if not part:
                continue
            if part.isspace():
                out.append(("sep", None))
            else:
                out += [("tok", x) for x in part.split()]
        if j < len(lines) - 1:
            out.append(("nl", None))
    return out


def _split(chunk, dotted):
    out = []
    for t in chunk.split():
        if dotted and _DOTTED.fullmatch(t):
            out += [x for x in re.split(r"[.,;:]", t) if x]
            continue
        core = t.rstrip("?")
        out.append(None if (t in _UNREADABLE or not core or core in _UNREADABLE) else core)
    return out


def parse(text):
    """Return {"tokens": [symbol name or None], "plain": [(token index, LANG, text)],
    "clear": [(token index, LANG, text)], "style": str, "tags": {name: count}}."""
    lines = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    body = "\n".join(l for l in lines if not l.lstrip().startswith("#"))
    items, pos = [], 0
    for m in _TAG.finditer(body):
        items += _items(body[pos:m.start()])
        items.append(("tag", m))
        pos = m.end()
    items += _items(body[pos:])
    toks = [x for k, x in items if k == "tok"]
    dotted = bool(toks) and sum(1 for x in toks if _DOTTED.fullmatch(x)) > 0.3 * len(toks)
    nonsep = [x for x in toks if x not in _SEPS]
    n_dots = sum(1 for x in toks if x == ".")
    n_gaps = sum(1 for k, _ in items if k == "sep")
    digitish = bool(nonsep) and sum(1 for x in nonsep if _DIGITISH.match(x)) >= 0.8 * len(nonsep)
    spaced = not dotted and digitish and (n_dots >= 0.1 * len(toks) or n_gaps >= 0.1 * len(toks))
    style = "dotted" if dotted else "spaced-digits" if spaced else "plain"
    tokens, plain, clear, tags = [], [], [], {}
    group, bad = [], False

    def flush():
        nonlocal group, bad
        if group:
            tokens.append(None if bad else "".join(g.rstrip("?") for g in group))
        group, bad = [], False

    for kind, x in items:
        if kind == "tag":
            flush()
            name = x.group(1).upper()
            tags[name] = tags.get(name, 0) + 1
            lang, _, rest = x.group(2).strip().partition(" ")
            if name in PLAIN_TAGS:
                plain.append((len(tokens), lang.upper(), rest))
            elif name in CLEAR_TAGS:
                clear.append((len(tokens), lang.upper(), rest))
            elif name in UNREADABLE_TAGS:
                tokens.append(None)
        elif not spaced:
            if kind == "tok":
                tokens += _split(x, dotted)
        elif kind in ("nl", "sep") or x in _SEPS:
            flush()
        elif _DIGITISH.match(x):
            group.append(x)
        elif x in _UNREADABLE:
            group.append("?")
            bad = True
        else:
            flush()
            tokens += _split(x, False)
    flush()
    return {"tokens": tokens, "plain": plain, "clear": clear, "style": style, "dotted": dotted, "tags": tags}
