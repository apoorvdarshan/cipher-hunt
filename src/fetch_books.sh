#!/bin/bash
# Download the picked Gutenberg books from the pglaf mirror, politely (1 s apart).
# Usage: fetch_books.sh picked.json OUTDIR
set -u
picked="$1"; out="$2"
python3 -I -c 'import json,sys; d=json.load(open(sys.argv[1])); [print(l, b["id"]) for l,bs in d.items() for b in bs]' "$picked" |
while read -r lang id; do
  mkdir -p "$out/$lang"
  dest="$out/$lang/$id.txt"
  [ -s "$dest" ] && continue
  d=$(echo "$id" | sed 's/.$//' | sed 's/./&\//g')
  ok=0
  for f in "$id-0.txt" "$id.txt" "$id-8.txt"; do
    if curl -s --fail --max-time 60 -o "$dest" "https://gutenberg.pglaf.org/$d$id/$f"; then
      # latin-1 files: convert to utf-8
      if [ "$f" = "$id-8.txt" ]; then iconv -f latin1 -t utf-8 "$dest" > "$dest.u" && mv "$dest.u" "$dest"; fi
      ok=1; break
    fi
    rm -f "$dest"
    sleep 1
  done
  echo "$lang $id $([ $ok = 1 ] && echo ok || echo MISSING)"
  sleep 1
done
echo "--- sizes"; du -sh "$out"/* 2>/dev/null