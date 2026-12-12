"""Benchmark the solver on synthetic ciphers: length, symbol count, missing words,
and whether the language is identified when it is not given.

Usage: bench.py PROJECT_ROOT
"""
import json
import os
import random
import subprocess
import sys
from collections import Counter

ROOT = sys.argv[1]
LM = os.path.join(ROOT, "data", "lm")
BIN = os.path.join(ROOT, "solver", "target", "release", "hsolve")
TMP = os.path.join(ROOT, "data", "synth")
os.makedirs(TMP, exist_ok=True)
BASE = json.load(open(os.path.join(LM, "baselines.json")))["langs"]
LANGS = sorted(BASE)


def make(lang, length, k, seed, nomen_rate):
    rng = random.Random(seed)
    text = open(os.path.join(LM, f"{lang}.heldout.txt")).read()
    start = rng.randrange(0, len(text) - length * 2)
    src = text[start : start + int(length * 1.3)]
    freq = Counter(src)
    letters = sorted(freq, key=lambda c: -freq[c])
    alloc = {c: 1 for c in letters}
    for _ in range(max(0, k - len(letters))):
        c = max(letters, key=lambda c: freq[c] / alloc[c])
        alloc[c] += 1
    ids = list(range(sum(alloc.values())))
    rng.shuffle(ids)
    hom, j = {}, 0
    for c in letters:
        hom[c] = ids[j : j + alloc[c]]
        j += alloc[c]
    ct, truth, i, nxt = [], [], 0, len(ids)
    while i < len(src) and len(ct) < length:
        if nomen_rate and rng.random() < nomen_rate:
            ct.append(-1)  # a code for a whole word: unknown to the solver
            truth.append("?")
            i += rng.randint(2, 8)
            continue
        ct.append(rng.choice(hom[src[i]]))
        truth.append(src[i])
        i += 1
    # remap ids to 0..k-1 (dense)
    used = {t: n for n, t in enumerate(sorted(set(t for t in ct if t >= 0)))}
    ct = [used[t] if t >= 0 else -1 for t in ct]
    return ct, "".join(truth)


def solve(ct, lang, restarts=20, iters=1000000):
    path = os.path.join(TMP, "bench.cipher")
    open(path, "w").write(" ".join(map(str, ct)))
    out = subprocess.run([BIN, "--lm", os.path.join(LM, f"{lang}.nglm"), "--cipher", path, "--restarts", str(restarts),
                          "--iters", str(iters), "--threads", "10"], capture_output=True, text=True, check=True).stdout
    return json.loads(out)


def z(lang, ngram):
    b = BASE[lang]
    return (ngram - b["random"]) / (b["real"] - b["random"])


def acc(truth, pt):
    pairs = [(a, b) for a, b in zip(truth, pt) if a != "?"]
    return sum(a == b for a, b in pairs) / max(1, len(pairs))


print("== length / symbols / missing words (language given)")
for lang, length, k, nomen in [("fr", 200, 45, 0), ("fr", 300, 60, 0), ("es", 300, 60, 0.05), ("it", 400, 80, 0.05),
                                ("la", 400, 60, 0), ("de", 400, 60, 0), ("fr", 600, 120, 0.08), ("nl", 500, 70, 0.05)]:
    res = []
    for seed in (1, 2):
        ct, truth = make(lang, length, k, seed, nomen)
        r = solve(ct, lang)
        res.append(f"{acc(truth, r['best']['plaintext']):.0%} z={z(lang, r['best']['ngram']):.2f} agree={r['runs'][1]['agree']:.2f}")
    print(f"{lang} N={length} K={k} words-as-codes={nomen:.0%}: " + " | ".join(res))

print("== language identification (solve with every language, pick highest z)")
for lang in ["fr", "es", "it", "la", "de", "pt"]:
    ct, truth = make(lang, 400, 60, 11, 0.03)
    scores = {}
    for cand in LANGS:
        r = solve(ct, cand, restarts=10, iters=600000)
        scores[cand] = z(cand, r["best"]["ngram"])
    ranked = sorted(scores.items(), key=lambda x: -x[1])
    print(f"true={lang}: " + " ".join(f"{l}={s:.2f}" for l, s in ranked[:4]))