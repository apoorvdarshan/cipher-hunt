#!/usr/bin/env python3
"""Read the Pallotto letters (Vatican Library, Barb.lat 6956 and 6960, 1628-1629) with
the key that Norbert Biermann and Thomas Bosback recovered in March 2018 for Barb.lat
6956/1 (DECODE record 215, merged key document 1508).

The cipher: the digits 1 and 8 are nulls that mark word breaks; letters and common
syllables are two-digit codes; names and frequent words are three-digit codes (200-999).
Each word between nulls is split into 2- and 3-digit codes by dynamic programming
(fewest unknown codes first). Two checks:
  validate  compare with DECODE's deciphered texts for records 215-225 (same key)
  apply     decode every Barb.lat letter; report the share of known codes and the share
            of decoded words found in an Italian word list built from the 16th-18th
            century Italian books in data/corpora/it (DECODE reports ~77% for the
            letters this key already solved, with its own word list)

Usage: uv run --with numpy -- python -I src/pallotto.py validate|apply [--prefer fewer|more]
"""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import eval_decode as ev  # noqa: E402
import transcription as tr  # noqa: E402

DATA = ROOT / "data" / "decode"
KEY_DOC = "1508"
NULLS = {"1", "8"}


def load_key(path):
    key = {}
    for line in Path(path).read_bytes().decode("utf-8", "replace").splitlines():
        parts = line.strip().split(None, 1)
        if len(parts) < 2 or parts[0].startswith("#") or not parts[0].isdigit():
            continue
        val = re.sub(r"\(.*?\)", "", parts[1]).split("|")[0].split(",")[0].strip()
        if re.fullmatch(r"[a-z]/[a-z]", val):
            val = val[0]
        key[parts[0]] = val
    return key


def digit_stream(tokens):
    out = []
    for t in tokens:
        if t is None:
            out.append("?")
            continue
        first = t.split("/")[0]
        ds = [c for c in first if c.isdigit()]
        out += ds if ds else ["?"]
    return out


def parse_word(w, key, prefer):
    n = len(w)
    best = [None] * (n + 1)
    best[0] = (0, 0, ())
    sign = 1 if prefer == "fewer" else -1
    for i in range(n):
        if best[i] is None:
            continue
        unk, cnt, path = best[i]
        for L in (1, 2, 3):
            if i + L > n:
                continue
            code = w[i:i + L]
            known = L > 1 and "?" not in code and code in key and key[code] != "null"
            cand = (unk + (0 if known else (3 if L == 1 else 1)), cnt + sign, path + (code,))
            j = i + L
            if best[j] is None or cand[:2] < best[j][:2]:
                best[j] = cand
    return best[n][2]


def decode(tokens, key, prefer="fewer"):
    words, cur = [], []
    for d in digit_stream(tokens):
        if d in NULLS:
            if cur:
                words.append("".join(cur))
            cur = []
        else:
            cur.append(d)
    if cur:
        words.append("".join(cur))
    out, known, total = [], 0, 0
    for w in words:
        codes = parse_word(w, key, prefer)
        parts = []
        for c in codes:
            total += 1
            if len(c) > 1 and "?" not in c and c in key:
                known += 1
                parts.append(key[c])
            else:
                parts.append(f"[{c}]")
        out.append("".join(parts) if all(len(p) and not p.startswith("[") for p in parts) and all(" " not in p for p in parts) else " ".join(parts) if any(" " in p for p in parts) else "".join(parts))
    return out, known, total


def vocabulary():
    c = Counter()
    for p in sorted((ROOT / "data" / "corpora" / "it").glob("*.txt")):
        for w in re.findall(r"[^\W\d_]+", p.read_text(errors="replace")):
            c[tr.letters(w)] += 1
    return {w for w, n in c.items() if n >= 2 and w}


def word_hits(words, vocab, key_words):
    hits = total = 0
    for w in words:
        total += 1
        if "[" in w:
            continue
        lw = tr.letters(w)
        if lw in vocab or w in key_words:
            hits += 1
    return hits / max(1, total)


def validate(args):
    recs = ev.load_records()
    key = load_key(DATA / "docs" / json.loads((DATA / "docs" / "index.json").read_text())[KEY_DOC]["file"])
    idx = json.loads((DATA / "docs" / "index.json").read_text())
    print(f"key: {len(key)} codes ({sum(1 for c in key if len(c) == 2)} two-digit, {sum(1 for c in key if len(c) == 3)} three-digit)")
    for rec in ("215", "216", "217", "218", "220", "221", "222", "224", "225"):
        dec = [v for k, v in idx.items() if v["record_id"] == rec and v["category"] == "dec"]
        if not dec or rec not in recs:
            continue
        ref = dec[0]
        ref_text = "\n".join(l for l in (DATA / "docs" / ref["file"]).read_bytes().decode("utf-8", "replace").splitlines() if not l.startswith("#"))
        res = {}
        for prefer in ("fewer", "more"):
            words, known, total = decode(recs[rec]["tokens"], key, prefer)
            mine = tr.letters(" ".join(w for w in words if "[" not in w))
            theirs = tr.letters(re.sub(r"\d+", " ", ref_text))
            sim = ev.similarity([(mine[:4000], theirs[:4000])])
            res[prefer] = (round(sim, 3), round(known / max(1, total), 3))
        print(rec, "similarity to DECODE's deciphered text / share of codes known:", res)
    words, _, _ = decode(recs["215"]["tokens"], key, args.prefer)
    print("record 215, my reading:", " ".join(words[:40]))
    print("record 215, DECODE's:  ", " ".join(l for l in (DATA / "docs" / idx["1505"]["file"]).read_bytes().decode("utf-8", "replace").splitlines() if not l.startswith("#"))[:300])


def apply(args):
    recs = ev.load_records()
    idx = json.loads((DATA / "docs" / "index.json").read_text())
    key = load_key(DATA / "docs" / idx[KEY_DOC]["file"])
    key_words = {v for c, v in key.items() if len(c) == 3}
    meta = {str(m["id"]): m for m in json.loads((DATA / "candidates-meta.json").read_text())}
    vocab = vocabulary()
    out_dir = DATA / "pallotto"
    out_dir.mkdir(exist_ok=True)
    rows = []
    for rec, m in sorted(meta.items(), key=lambda kv: int(kv[0])):
        if "Barb.lat" not in (m.get("name") or "") or rec not in recs:
            continue
        words, known, total = decode(recs[rec]["tokens"], key, args.prefer)
        hit = word_hits(words, vocab, key_words)
        (out_dir / f"{rec}.txt").write_text(f"# {m['name']} ({m.get('year')}), DECODE record {rec}, status {m['group']}\n"
                                            f"# decoded with the Barb.lat 6956/1 key; [nnn] = code not in the key\n\n" + " ".join(words) + "\n")
        rows.append((rec, m["name"], m.get("year"), m["group"], total, round(known / max(1, total), 3), round(hit, 3), " ".join(words[:14])[:110]))
    json.dump(rows, open(out_dir / "summary.json", "w"), indent=1)
    print("record, name, year, status, codes, share of codes known, share of words in Italian word list, start")
    for r in rows:
        print(" ", r)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["validate", "apply"])
    ap.add_argument("--prefer", default="fewer", choices=["fewer", "more"])
    a = ap.parse_args()
    {"validate": validate, "apply": apply}[a.cmd](a)