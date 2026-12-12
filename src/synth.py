"""Make a synthetic homophonic cipher from held-out text.

Usage: synth.py HELDOUT_FILE LENGTH SYMBOLS SEED OUTBASE
Writes OUTBASE.cipher (token ids) and OUTBASE.truth (the plaintext).
"""
import random
import sys
from collections import Counter

src, length, k, seed, base = sys.argv[1], int(sys.argv[2]), int(sys.argv[3]), int(sys.argv[4]), sys.argv[5]
rng = random.Random(seed)
text = open(src).read()
start = rng.randrange(0, len(text) - length - 1)
pt = text[start : start + length]
freq = Counter(pt)
letters = sorted(freq, key=lambda c: -freq[c])
# homophones per letter proportional to frequency, at least one each
alloc = {c: 1 for c in letters}
extra = k - len(letters)
for _ in range(max(0, extra)):
    c = max(letters, key=lambda c: freq[c] / alloc[c])
    alloc[c] += 1
ids = list(range(sum(alloc.values())))
rng.shuffle(ids)
hom, j = {}, 0
for c in letters:
    hom[c] = ids[j : j + alloc[c]]
    j += alloc[c]
ct = [rng.choice(hom[c]) for c in pt]
open(base + ".cipher", "w").write(" ".join(map(str, ct)) + "\n")
open(base + ".truth", "w").write(pt)