"""Build 5-gram letter language models (NGLM files) from Gutenberg books.

Usage: build_lm.py CORPORA_DIR OUT_DIR

Text is reduced to a 24-letter alphabet (J->I, V->U, accents removed, no spaces),
as most 16th-18th century ciphers ignore word breaks and do not tell I/J or U/V
apart. The last 5% of each book is held out to measure how real text scores.
"""
import json
import math
import os
import re
import sys
import unicodedata

import numpy as np

CORPORA, OUT = sys.argv[1], sys.argv[2]
ALPHA = "ABCDEFGHIKLMNOPQRSTUWXYZ"
N = 5
A = len(ALPHA)
IDX = {c: i for i, c in enumerate(ALPHA)}
SPECIAL = {"Æ": "AE", "Œ": "OE", "ß": "SS", "Ø": "O", "Ł": "L", "Ð": "D", "Þ": "TH"}
FLOOR_COUNT = 0.2

os.makedirs(OUT, exist_ok=True)


def strip_gutenberg(t):
    s = re.search(r"\*\*\*\s*START OF (THE|THIS) PROJECT GUTENBERG[^\n]*\n", t, re.I)
    e = re.search(r"\*\*\*\s*END OF (THE|THIS) PROJECT GUTENBERG", t, re.I)
    if s:
        t = t[s.end():]
        if e:
            e = re.search(r"\*\*\*\s*END OF (THE|THIS) PROJECT GUTENBERG", t, re.I)
    if e:
        t = t[: e.start()]
    return t


def letters(t):
    t = t.upper()
    for k, v in SPECIAL.items():
        t = t.replace(k, v)
    t = unicodedata.normalize("NFD", t)
    t = "".join(ch for ch in t if not unicodedata.combining(ch))
    t = t.replace("J", "I").replace("V", "U")
    return np.frombuffer("".join(ch for ch in t if ch in IDX).encode("ascii"), dtype=np.uint8)


LUT = np.full(256, 255, dtype=np.uint8)
for c, i in IDX.items():
    LUT[ord(c)] = i


def grams(arr):
    if len(arr) < N:
        return np.zeros(0, dtype=np.int64)
    idx = np.zeros(len(arr) - N + 1, dtype=np.int64)
    for j in range(N):
        idx = idx * A + arr[j : len(arr) - N + 1 + j].astype(np.int64)
    return idx


baselines = {}
for lang in sorted(os.listdir(CORPORA)):
    d = os.path.join(CORPORA, lang)
    if not os.path.isdir(d):
        continue
    train, held = [], []
    for f in sorted(os.listdir(d)):
        if not f.endswith(".txt"):
            continue
        raw = open(os.path.join(d, f), encoding="utf-8", errors="replace").read()
        arr = LUT[letters(strip_gutenberg(raw))]
        if len(arr) < 5000:
            continue
        cut = int(len(arr) * 0.95)
        train.append(arr[:cut])
        held.append(arr[cut:])
    counts = np.zeros(A**N, dtype=np.float64)
    uni = np.zeros(A, dtype=np.float64)
    for arr in train:
        counts += np.bincount(grams(arr), minlength=A**N)
        uni += np.bincount(arr, minlength=A)
    total = counts.sum()
    logp = np.where(counts > 0, np.log(np.maximum(counts, 1e-9) / total), math.log(FLOOR_COUNT / total)).astype(np.float32)
    unip = (uni / uni.sum()).astype(np.float32)
    path = os.path.join(OUT, f"{lang}.nglm")
    with open(path, "wb") as fh:
        fh.write(b"NGLM" + bytes([N, A]) + ALPHA.encode("ascii"))
        fh.write(unip.astype("<f4").tobytes())
        fh.write(logp.astype("<f4").tobytes())
    # baselines: real held-out text vs random text with the same letter frequencies
    hcat = np.concatenate(held)
    real = float(logp[grams(hcat)].mean())
    rng = np.random.default_rng(0)
    rnd = rng.choice(A, size=200000, p=unip.astype(np.float64) / unip.sum()).astype(np.uint8)
    rand = float(logp[grams(rnd)].mean())
    open(os.path.join(OUT, f"{lang}.heldout.txt"), "w").write("".join(ALPHA[i] for i in hcat))
    baselines[lang] = {"train_letters": int(sum(len(a) for a in train)), "heldout_letters": int(len(hcat)),
                       "distinct_5grams": int((counts > 0).sum()), "real": real, "random": rand}
    print(lang, baselines[lang])

json.dump({"alphabet": ALPHA, "n": N, "langs": baselines}, open(os.path.join(OUT, "baselines.json"), "w"), indent=1)