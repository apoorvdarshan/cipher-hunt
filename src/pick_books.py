"""Pick public-domain Project Gutenberg books for building language models.

Prefers authors born 1480-1780 (closest to the spelling of 16th-18th century
ciphers), at most two books per author, by language. Writes a JSON list.
"""
import csv
import json
import re
import sys
from collections import defaultdict

catalog, out = sys.argv[1], sys.argv[2]
LANGS = ["fr", "es", "it", "la", "de", "en", "nl", "pt"]
PER_LANG = 14
picked = defaultdict(list)
per_author = defaultdict(int)
rows = []
with open(catalog, newline="", encoding="utf-8") as f:
    for row in csv.DictReader(f):
        if row["Type"] != "Text" or row["Language"] not in LANGS:
            continue
        m = re.search(r"(\d{3,4})\??-(\d{3,4})", row["Authors"] or "")
        if not m:
            continue
        born = int(m.group(1))
        if not 1480 <= born <= 1780:
            continue
        title = row["Title"] or ""
        if re.search(r"index|dictionar|grammar|vocabular|bibliograph", title, re.I):
            continue
        rows.append((row["Language"], born, int(row["Text#"]), title, row["Authors"]))

# spread over time: sort by birth year, then take round-robin across decades
for lang in LANGS:
    lr = sorted([r for r in rows if r[0] == lang], key=lambda r: (r[1], r[2]))
    buckets = defaultdict(list)
    for r in lr:
        buckets[(r[1] - 1480) // 30].append(r)
    keys = sorted(buckets)
    while len(picked[lang]) < PER_LANG and any(buckets[k] for k in keys):
        for k in keys:
            while buckets[k]:
                r = buckets[k].pop(0)
                author = r[4].split(";")[0]
                if per_author[author] >= 2:
                    continue
                per_author[author] += 1
                picked[lang].append({"id": r[2], "born": r[1], "title": r[3][:70], "author": author[:50]})
                break
            if len(picked[lang]) >= PER_LANG:
                break

json.dump(picked, open(out, "w", encoding="utf-8"), ensure_ascii=False, indent=1)
for lang in LANGS:
    print(lang, len(picked[lang]), [f"{b['id']}:{b['author'][:18]}({b['born']})" for b in picked[lang]][:14])