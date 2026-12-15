#!/usr/bin/env python3
"""Test hsolve on DECODE ciphers whose transcriptions include the answer.

Many solved DECODE transcriptions carry the decipherment inline, as <PLAINTEXT LANG ...>
tags next to the cipher lines. This removes those tags from the solver's input, runs
the solver in the tags' language, and compares its output with them line by line
(similarity = 1 - edit distance / length, so 1.0 is a perfect match). The same
comparison against random text in that language gives the chance level.

Usage:
  uv run --with numpy -- python -I src/eval_decode.py --parse-only
  uv run --with numpy -- python -I src/eval_decode.py [--records 141,2] [--limit N] [--maxtok 3000]
"""
import argparse
import json
import random
import subprocess
import sys
import time
from collections import Counter, defaultdict
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import transcription as tr  # noqa: E402

DATA = ROOT / "data" / "decode"
LM = ROOT / "data" / "lm"
BIN = ROOT / "solver" / "target" / "release" / "hsolve"
OUT = DATA / "eval"
LANGS = {"IT": "it", "FR": "fr", "ES": "es", "SP": "es", "LA": "la", "LAT": "la", "DE": "de", "GE": "de",
         "EN": "en", "NL": "nl", "PT": "pt"}
BASE = json.loads((LM / "baselines.json").read_text())["langs"]


def lev(a, b):
    if len(a) < len(b):
        a, b = b, a
    if not b:
        return len(a)
    B = np.frombuffer(b.encode("ascii"), dtype=np.uint8)
    idx = np.arange(len(B) + 1, dtype=np.int32)
    prev = idx.copy()
    for i, ca in enumerate(a.encode("ascii"), 1):
        cur = np.empty_like(prev)
        cur[0] = i
        cur[1:] = np.minimum(prev[1:] + 1, prev[:-1] + (B != ca))
        prev = np.minimum.accumulate(cur - idx) + idx
    return int(prev[-1])


def similarity(pairs):
    num = den = 0
    for out, truth in pairs:
        if truth:
            num += lev(out, truth)
            den += max(len(out), len(truth))
    return (1 - num / den) if den else None


def load_records():
    idx = json.loads((DATA / "docs" / "index.json").read_text())
    ids = json.loads((DATA / "candidate-ids.json").read_text())
    groups = {k: {str(x) for x in v} for k, v in ids.items() if isinstance(v, list)}
    group_of = {r: g for g, rs in groups.items() for r in rs}
    docs = defaultdict(list)
    for doc_id, v in idx.items():
        if v["category"] == "transc" and (v.get("filetype") or "").lower() in ("txt", "text/plain"):
            docs[v["record_id"]].append((int(doc_id), v))
    recs = {}
    for rec, lst in docs.items():
        toks, plain, clear, tags, dotted, styles = [], [], [], Counter(), False, set()
        for _, v in sorted(lst, key=lambda x: x[0]):
            p = tr.parse((DATA / "docs" / v["file"]).read_bytes().decode("utf-8", "replace"))
            off = len(toks)
            toks += p["tokens"]
            plain += [(i + off, l, t) for i, l, t in p["plain"]]
            clear += [(i + off, l, t) for i, l, t in p["clear"]]
            tags.update(p["tags"])
            dotted |= p["dotted"]
            styles.add(p["style"])
        recs[rec] = {"group": group_of.get(rec, "?"), "tokens": toks, "plain": plain, "clear": clear,
                     "tags": tags, "dotted": dotted, "style": "+".join(sorted(styles))}
    return recs


def segments(r, n, mode):
    """Pair each inline answer with the cipher tokens it belongs to: the tokens after it
    up to the next tag ("before"), or the tokens before it back to the previous tag."""
    merged = []
    for i, lang, text in r["plain"]:
        if merged and merged[-1][0] == i:
            merged[-1] = (i, merged[-1][1], merged[-1][2] + " " + text)
        else:
            merged.append((i, lang, text))
    pos = sorted({i for i, _, _ in r["plain"]} | {i for i, _, _ in r["clear"]} | {0, len(r["tokens"])})
    segs = []
    for i, _, text in merged:
        if mode == "before":
            a, b = i, next((p for p in pos if p > i), len(r["tokens"]))
        else:
            a, b = max((p for p in pos if p < i), default=0), i
        if b <= n and b > a:
            segs.append((a, b, tr.letters(text)))
    return segs


def language(r):
    c = Counter()
    for _, lang, text in r["plain"]:
        c[lang] += len(tr.letters(text))
    return c.most_common(1)[0][0] if c else None


def parse_only(recs):
    by_group = defaultdict(Counter)
    langs, ratio, nk, il, examples = Counter(), Counter(), Counter(), 0, []
    for rec, r in recs.items():
        g = r["group"]
        n = len(r["tokens"])
        k = len({t for t in r["tokens"] if t is not None})
        T = sum(len(tr.letters(t)) for _, _, t in r["plain"])
        by_group[g]["records"] += 1
        by_group[g]["with inline answer (>=50 letters)"] += T >= 50
        by_group[g]["dotted numbers"] += r["dotted"]
        if T >= 50 and g != "nonDecrypted":
            langs[language(r)] += 1
            q = T / max(1, n)
            ratio["<0.4" if q < 0.4 else "0.4-0.7" if q < 0.7 else "0.7-1.3" if q < 1.3 else ">1.3"] += 1
            if 0.7 <= q < 1.3:
                nk["<3" if n / k < 3 else "3-5" if n / k < 5 else "5-10" if n / k < 10 else ">=10"] += 1
        if g == "nonDecrypted" and T >= 50:
            examples.append((rec, n, T, language(r)))
    for g, c in by_group.items():
        print(g, dict(c))
    print("answer language codes (solved/partly):", langs.most_common())
    print("answer letters per cipher symbol:", dict(ratio))
    print("  of those near 1 (one symbol per letter), symbol uses per distinct symbol:", dict(nk))
    print("unsolved records that still have inline answers:", examples[:15])


def run_solver(ids, lang, restarts, iters, threads):
    OUT.mkdir(parents=True, exist_ok=True)
    path = OUT / "current.cipher"
    path.write_text(" ".join(map(str, ids)))
    t = time.time()
    out = subprocess.run([str(BIN), "--lm", str(LM / f"{lang}.nglm"), "--cipher", str(path), "--restarts", str(restarts),
                          "--iters", str(iters), "--threads", str(threads)], capture_output=True, text=True, check=True).stdout
    res = json.loads(out)
    res["seconds"] = round(time.time() - t, 1)
    return res


def evaluate(rec, r, args, rng, held):
    code = language(r)
    lang = LANGS.get((code or "")[:3]) or LANGS.get((code or "")[:2])
    toks = r["tokens"][: args.maxtok]
    n = len(toks)
    names = {}
    ids = [-1 if t is None else names.setdefault(t, len(names)) for t in toks]
    base = {"record": rec, "group": r["group"], "code": code, "lang": lang, "tokens": n, "distinct": len(names)}
    if not lang:
        return {**base, "skip": "language without a model"}
    if len(names) < 2:
        return {**base, "skip": "no cipher symbols"}
    segs = {m: segments(r, n, m) for m in ("before", "after")}
    if sum(len(s[2]) for s in segs["before"]) < 50:
        return {**base, "skip": "inline answer too short"}
    res = run_solver(ids, lang, args.restarts, args.iters, args.threads)
    pt = res["best"]["plaintext"]
    sims = {}
    for m, ss in segs.items():
        sims[m] = similarity([(pt[a:b].replace("?", ""), t) for a, b, t in ss])
    mode = max(sims, key=lambda m: sims[m] or 0)
    pairs = [(pt[a:b].replace("?", ""), t) for a, b, t in segs[mode]]
    h = held[lang]
    chance = similarity([(h[(s := rng.randrange(0, len(h) - len(o) - 1)): s + len(o)], t) for o, t in pairs])
    b = BASE[lang]
    out_txt = "".join(o for o, _ in pairs)
    truth_txt = "".join(t for _, t in pairs)
    return {**base, "answer_letters": len(truth_txt), "similarity": round(sims[mode], 3), "chance": round(chance, 3),
            "alignment": mode, "z": round((res["best"]["ngram"] - b["random"]) / (b["real"] - b["random"]), 3),
            "agree": round(res["runs"][1]["agree"], 3) if len(res["runs"]) > 1 else None, "seconds": res["seconds"],
            "solver": out_txt[:150], "answer": truth_txt[:150]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--parse-only", action="store_true")
    ap.add_argument("--records", help="comma-separated record ids")
    ap.add_argument("--groups", default="decryptedWithTranscription,partiallyDecrypted")
    ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--ratio", help="lo,hi: keep records whose answer has this many letters per cipher symbol")
    ap.add_argument("--maxtok", type=int, default=3000)
    ap.add_argument("--restarts", type=int, default=10)
    ap.add_argument("--iters", type=int, default=1000000)
    ap.add_argument("--threads", type=int, default=10)
    ap.add_argument("--out", default=str(OUT / "results.jsonl"))
    args = ap.parse_args()
    recs = load_records()
    if args.parse_only:
        return parse_only(recs)
    rng = random.Random(1)
    held = {l: (LM / f"{l}.heldout.txt").read_text() for l in set(LANGS.values())}
    if args.records:
        todo = args.records.split(",")
    else:
        groups = set(args.groups.split(","))
        todo = sorted((k for k, r in recs.items() if r["group"] in groups and r["plain"]), key=int)
    if args.ratio:
        lo, hi = map(float, args.ratio.split(","))
        q = lambda r: sum(len(tr.letters(t)) for _, _, t in r["plain"]) / max(1, len(r["tokens"]))
        todo = [k for k in todo if k in recs and lo <= q(recs[k]) < hi]
    if args.limit:
        todo = todo[: args.limit]
    done = set()
    outp = Path(args.out)
    outp.parent.mkdir(parents=True, exist_ok=True)
    if outp.exists():
        done = {json.loads(l)["record"] for l in outp.read_text().splitlines() if l.strip()}
    for rec in todo:
        if rec in done or rec not in recs:
            continue
        try:
            row = evaluate(rec, recs[rec], args, rng, held)
        except subprocess.CalledProcessError as e:
            row = {"record": rec, "skip": f"solver error: {e.stderr[-200:] if e.stderr else e.returncode}"}
        with outp.open("a") as fh:
            fh.write(json.dumps(row) + "\n")
        brief = {k: row.get(k) for k in ("record", "lang", "tokens", "distinct", "answer_letters", "similarity", "chance", "agree", "seconds", "skip") if row.get(k) is not None}
        print(json.dumps(brief), flush=True)


if __name__ == "__main__":
    main()