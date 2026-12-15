#!/usr/bin/env python3
"""DECODE (de-crypt.org) images: index every image, then download the images of chosen records.

The image list cannot be filtered by record, so `index` walks api/list/Images once and keeps
id, name, record and file name of every image in data/decode/images.json. `fetch` then
downloads the images of the records asked for, one at a time, through the same client as
src/decode.py (one request at a time across processes, with a pause between requests).

Files go to data/decode/img/<record_id>/<image_id>__<name>. Same terms as the documents:
research use only, nothing here may be redistributed; data/ stays out of git.

  python3 -I src/decode_images.py index --bw-item ID
  python3 -I src/decode_images.py fetch --bw-item ID --records 4369,4370 [--log FILE]
  python3 -I src/decode_images.py have  [--records 4369,4370]
"""
import argparse
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from decode import BASE, DATA, Client  # noqa: E402

INDEX = DATA / "images.json"
OUT = DATA / "img"
PAGE = 500


def rows_of(j):
    if isinstance(j.get("images"), list):
        return j["images"]
    for v in j.values():
        if isinstance(v, list):
            return v
    return []


def slim(im):
    p = im.get("path") or {}
    return {"id": str(im.get("id")), "record_id": str(im.get("record_id")), "name": im.get("name"),
            "file": p.get("name") if isinstance(p, dict) else None}


def cmd_probe(args):
    c = Client(args.bw_item, args.pause)
    t = time.time()
    j = json.loads(c.get("api/list/Images?start=1&recperpage=3"))
    rows = rows_of(j)
    print("keys:", sorted(j.keys()), "| total:", j.get("totalRecordCount"), "| rows:", len(rows), f"| {time.time() - t:.1f}s")
    if rows:
        print("row keys:", sorted(rows[0].keys()))
        print("sample:", slim(rows[0]))


def cmd_index(args):
    c = Client(args.bw_item, args.pause)
    old = json.loads(INDEX.read_text()) if INDEX.exists() else []
    seen = {r["id"]: r for r in old}
    start, total = 1, None
    while True:
        t = time.time()
        j = json.loads(c.get(f"api/list/Images?order=id&ordertype=ASC&start={start}&recperpage={PAGE}"))
        rows = rows_of(j)
        total = int(j.get("totalRecordCount") or 0)
        for im in rows:
            s = slim(im)
            seen[s["id"]] = s
        print(f"start {start}: {len(rows)} rows, {len(seen)} of {total} indexed, {time.time() - t:.1f}s", flush=True)
        if not rows or start + len(rows) > total:
            break
        start += len(rows)
        if start % (PAGE * 10) == 1:
            INDEX.write_text(json.dumps(sorted(seen.values(), key=lambda r: int(r["id"]))))
    INDEX.write_text(json.dumps(sorted(seen.values(), key=lambda r: int(r["id"]))))
    print(f"done: {len(seen)} images in {INDEX}")


def images_of(records):
    idx = json.loads(INDEX.read_text())
    want = [str(r) for r in records]
    out = []
    for rec in want:
        ims = sorted((r for r in idx if r["record_id"] == rec), key=lambda r: (r.get("name") or "", int(r["id"])))
        out += ims
    return out


def local_file(im):
    d = OUT / im["record_id"]
    if d.exists():
        for f in d.iterdir():
            if f.name.startswith(im["id"] + "__") and f.stat().st_size > 1000:
                return f
    return None


def cmd_fetch(args):
    c = Client(args.bw_item, args.pause)
    log = open(args.log, "a") if args.log else sys.stdout

    def say(*a):
        log.write(time.strftime("%H:%M:%S ") + " ".join(str(x) for x in a) + "\n")
        log.flush()

    ims = images_of(args.records.split(","))
    say(f"{len(ims)} images for records {args.records}")
    new = have = failed = 0
    for im in ims:
        if local_file(im):
            have += 1
            continue
        t = time.time()
        try:
            v = json.loads(c.get(f"api/view/Images/{im['id']}")).get("images") or {}
            p = v.get("path") or {}
            url = p.get("url") or ""
            if not url.startswith(BASE + "api/file/"):
                raise ValueError("no file link for this image")
            body = c.get(url)
            name = re.sub(r"[^A-Za-z0-9._-]", "_", p.get("name") or im.get("name") or "image")[:120]
            d = OUT / im["record_id"]
            d.mkdir(parents=True, exist_ok=True)
            (d / f"{im['id']}__{name}").write_bytes(body)
            new += 1
            say(f"saved R{im['record_id']} image {im['id']} {name} {len(body)} bytes {time.time() - t:.0f}s")
        except Exception as e:  # keep going: one bad image must not stop the rest
            failed += 1
            say(f"FAILED R{im['record_id']} image {im['id']}: {type(e).__name__}: {str(e)[:120]}")
    say(f"done: new {new}, already here {have}, failed {failed}")


def cmd_have(args):
    recs = args.records.split(",") if args.records else sorted((p.name for p in OUT.iterdir() if p.is_dir()), key=int) if OUT.exists() else []
    for rec in recs:
        d = OUT / rec
        files = sorted(f.name for f in d.iterdir()) if d.exists() else []
        print(f"R{rec}: {len(files)} file(s)" + ("" if not files else " " + " ".join(files)))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("probe", "index", "fetch", "have"):
        p = sub.add_parser(name)
        if name != "have":
            p.add_argument("--bw-item", required=True, help="Bitwarden item id holding the DECODE login")
            p.add_argument("--pause", type=float, default=1.0, help="seconds between requests")
        if name in ("fetch", "have"):
            p.add_argument("--records", required=(name == "fetch"), help="comma-separated record ids")
        if name == "fetch":
            p.add_argument("--log", help="append progress to this file instead of printing it")
    args = ap.parse_args()
    {"probe": cmd_probe, "index": cmd_index, "fetch": cmd_fetch, "have": cmd_have}[args.cmd](args)


if __name__ == "__main__":
    main()