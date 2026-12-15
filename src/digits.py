#!/usr/bin/env python3
"""Digit ciphers: letters written as one or two digits with no separators.

In a "prefix" scheme (like a straddling checkerboard) some digits are prefixes that
combine with the next digit into one two-digit code, and every other digit is a code
by itself. Given the prefix set, the digit stream splits into codes unambiguously.

  fit: for DECODE records with inline answers, find the prefix set whose split gives
       as many codes per line as the answer has letters.
  table: stronger test. On lines where the split gives exactly as many codes as the
       answer has letters, pair them up; with the right prefix set each code keeps
       standing for the same letter ("consistency" near 1).
"""
import itertools
import json
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "src"))
import eval_decode as ev  # noqa: E402
import transcription as tr  # noqa: E402


def digits_of(tokens):
    """Keep only the digits of each token ('0^.' -> '0', '51' -> '5','1'); drop the rest."""
    out = []
    for t in tokens:
        if t is None:
            continue
        out += [ch for ch in t if ch.isdigit()]
    return out


def is_digit_cipher(tokens, share=0.9):
    real = [t for t in tokens if t is not None]
    return bool(real) and sum(1 for t in real if len(t) == 1 and t.isdigit()) >= share * len(real)


def split(ds, prefixes):
    out, i = [], 0
    while i < len(ds):
        if ds[i] in prefixes and i + 1 < len(ds):
            out.append(ds[i] + ds[i + 1])
            i += 2
        else:
            out.append(ds[i])
            i += 1
    return out


def prefix_sets(max_size=4):
    for s in range(0, max_size + 1):
        for c in itertools.combinations("0123456789", s):
            yield frozenset(c)


def fit(recs):
    rows = []
    for rec, r in sorted(recs.items(), key=lambda kv: int(kv[0])):
        if r["group"] == "nonDecrypted" or not r["plain"] or not is_digit_cipher(r["tokens"]):
            continue
        segs = ev.segments(r, len(r["tokens"]), "before")
        pairs = [(digits_of(r["tokens"][a:b]), len(t)) for a, b, t in segs if t]
        total = sum(n for _, n in pairs)
        if total < 50:
            continue
        scores = []
        for P in prefix_sets():
            err = sum(abs(len(split(ds, P)) - n) for ds, n in pairs) / total
            scores.append((err, P))
        scores.sort(key=lambda x: x[0])
        (e1, p1), (e2, p2) = scores[0], scores[1]
        rows.append((rec, ev.language(r), total, round(e1, 3), "".join(sorted(p1)), round(e2, 3), "".join(sorted(p2))))
    good = [x for x in rows if x[3] <= 0.15]
    print(f"digit ciphers with answers: {len(rows)}; prefix split fits within 15%: {len(good)}")
    print("best prefix sets:", Counter(x[4] for x in good).most_common(10))
    print("languages (fitting):", Counter(x[1] for x in good).most_common(), "| (not fitting):", Counter(x[1] for x in rows if x[3] > 0.15).most_common())
    print("record, lang, answer letters, error, prefixes | runner-up error, prefixes")
    for x in rows[:40]:
        print(" ", x)


def table(recs, max_digits=1500):
    rows = []
    for rec, r in sorted(recs.items(), key=lambda kv: int(kv[0])):
        if r["group"] == "nonDecrypted" or not r["plain"] or not is_digit_cipher(r["tokens"]):
            continue
        segs = ev.segments(r, len(r["tokens"]), "before")
        pairs, used = [], 0
        for a, b, t in segs:
            ds = digits_of(r["tokens"][a:b])
            if t and ds:
                pairs.append((ds, t))
                used += len(ds)
                if used >= max_digits:
                    break
        if sum(len(t) for _, t in pairs) < 50:
            continue
        scored = []
        for P in prefix_sets():
            counts, lines = {}, 0
            for ds, t in pairs:
                codes = split(ds, P)
                if len(codes) != len(t):
                    continue
                lines += 1
                for c, l in zip(codes, t):
                    counts.setdefault(c, Counter())[l] += 1
            n = sum(sum(c.values()) for c in counts.values())
            if n < 40:
                continue
            cons = sum(c.most_common(1)[0][1] for c in counts.values()) / n
            scored.append((cons, lines / len(pairs), n, P, counts))
        if not scored:
            rows.append((rec, ev.language(r), None))
            continue
        scored.sort(key=lambda x: -x[0])
        best, second = scored[0], scored[1] if len(scored) > 1 else None
        rows.append((rec, ev.language(r), best, second))
    ok = [x for x in rows if x[2] and x[2][0] >= 0.85]
    print(f"digit ciphers tested: {len(rows)}; a prefix split gives a consistent code table (>=85%): {len(ok)}")
    print("their languages:", Counter(x[1] for x in ok).most_common(), "| prefix sets:", Counter("".join(sorted(x[2][3])) for x in ok).most_common(8))
    print("record, lang, consistency, share of lines matching, pairs, prefixes | runner-up consistency, prefixes")
    for x in rows[:45]:
        if not x[2]:
            print(" ", x[0], x[1], "no prefix set gives matching lines")
            continue
        b, s = x[2], x[3]
        print(f"  {x[0]} {x[1]} {b[0]:.2f} {b[1]:.2f} {b[2]} {''.join(sorted(b[3])) or '-'} | " + (f"{s[0]:.2f} {''.join(sorted(s[3])) or '-'}" if s else ""))
    if ok:
        b = ok[0][2]
        print(f"example table, record {ok[0][0]} ({ok[0][1]}), prefixes {''.join(sorted(b[3]))}:",
              {c: "".join(l for l, _ in cnt.most_common(2)) for c, cnt in sorted(b[4].items())})


if __name__ == "__main__":
    recs = ev.load_records()
    {"fit": fit, "table": table}[sys.argv[1]](recs)