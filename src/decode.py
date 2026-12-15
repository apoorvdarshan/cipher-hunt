#!/usr/bin/env python3
"""DECODE (de-crypt.org) client: list documents and download them one at a time.

Logs in with the account stored in Bitwarden (never printed) through the PHPMaker
API (POST api/login returns a JWT that lasts 10 minutes), lists documents with
api/list/Documents, and downloads each file through the URL that api/view/Documents/ID
returns. Requests are sequential with a pause between them, also across processes (a file lock
in data/decode/.fetch.lock), so several agents can fetch without hitting the server at once.

Files go to data/decode/docs/<record_id>/<doc_id>__<name>, with metadata in
data/decode/docs/index.json. DECODE's terms: research use only; the material may not
be redistributed or published without permission from the holding archives; cite
DECODE and the archival shelfmarks in publications. data/ stays out of git.

  python3 -I src/decode.py list  --bw-item ID
  python3 -I src/decode.py fetch --bw-item ID [--groups nonDecrypted,...] [--categories transc] [--docs 1,2] [--limit N]
"""
import argparse
import fcntl
import json
import re
import subprocess
import time
import urllib.error
import urllib.parse
import urllib.request
from collections import Counter
from pathlib import Path

BASE = "https://de-crypt.org/decrypt-web/"
UA = "cipher-hunt research client (historical cryptology)"
DATA = Path(__file__).resolve().parent.parent / "data" / "decode"
LOCK = DATA / ".fetch.lock"  # shared by every process, so requests stay one at a time


class Client:
    def __init__(self, bw_item, pause=1.0):
        self.bw_item = bw_item
        self.pause = pause
        self.token = None
        self.token_time = 0.0
        self.last = 0.0

    def _open(self, req):
        DATA.mkdir(parents=True, exist_ok=True)
        with open(LOCK, "a+") as lf:
            fcntl.flock(lf, fcntl.LOCK_EX)  # several agents may run this at once
            lf.seek(0)
            try:
                last = float(lf.read().strip() or 0)
            except ValueError:
                last = 0.0
            wait = self.pause - (time.time() - max(last, self.last))
            if wait > 0:
                time.sleep(wait)
            try:
                with urllib.request.urlopen(req, timeout=120) as r:
                    return r.read()
            finally:
                self.last = time.time()
                lf.seek(0)
                lf.truncate()
                lf.write(str(self.last))
                lf.flush()

    def login(self):
        out = subprocess.run(["bw", "get", "item", self.bw_item], capture_output=True, text=True, check=True).stdout
        login = json.loads(out)["login"]
        data = urllib.parse.urlencode({"username": login["username"], "password": login["password"]}).encode()
        self.token = json.loads(self._open(urllib.request.Request(BASE + "api/login", data=data, headers={"User-Agent": UA})))["JWT"]
        self.token_time = time.time()

    def get(self, url, retries=4):
        if not url.startswith(BASE):
            url = BASE + url
        for attempt in range(retries):
            if not self.token or time.time() - self.token_time > 480:
                self.login()
            req = urllib.request.Request(url, headers={"User-Agent": UA, "X-Authorization": "Bearer " + self.token})
            try:
                return self._open(req)
            except urllib.error.HTTPError as e:
                last = attempt + 1 == retries
                if e.code == 401 and not last:
                    self.token = None
                    continue
                if (e.code == 429 or e.code >= 500) and not last:
                    time.sleep(10 * (attempt + 1))
                    continue
                raise
            except (urllib.error.URLError, TimeoutError):
                if attempt + 1 == retries:
                    raise
                time.sleep(10 * (attempt + 1))


def list_documents(c):
    docs, start = [], 1
    while True:
        j = json.loads(c.get(f"api/list/Documents?start={start}&recperpage=500"))
        batch = j.get("documents") or []
        docs += batch
        if not batch or len(docs) >= int(j.get("totalRecordCount") or 0):
            return docs
        start += len(batch)


def candidate_groups():
    ids = json.loads((DATA / "candidate-ids.json").read_text())
    return {k: {str(x) for x in v} for k, v in ids.items() if isinstance(v, list)}


def cmd_list(args):
    docs = list_documents(Client(args.bw_item, args.pause))
    DATA.mkdir(parents=True, exist_ok=True)
    (DATA / "documents.json").write_text(json.dumps(docs, indent=1))
    print(f"{len(docs)} documents; categories: {dict(Counter(d.get('category') for d in docs).most_common())}")
    for group, recs in candidate_groups().items():
        mine = [d for d in docs if str(d.get("record_id")) in recs]
        with_doc = {str(d.get("record_id")) for d in mine}
        print(f"{group}: {len(recs)} records ({len(with_doc)} with documents), {len(mine)} docs: {dict(Counter(d.get('category') for d in mine).most_common())}")


def cmd_fetch(args):
    c = Client(args.bw_item, args.pause)
    docs = json.loads((DATA / "documents.json").read_text())
    if args.docs:
        want = set(args.docs.split(","))
        sel = [d for d in docs if str(d["id"]) in want]
    else:
        groups = candidate_groups()
        recs = set().union(*(groups[g] for g in args.groups.split(",")))
        cats = set(args.categories.split(","))
        sel = [d for d in docs if str(d.get("record_id")) in recs and d.get("category") in cats]
    sel.sort(key=lambda d: int(d["id"]))
    if args.limit:
        sel = sel[: args.limit]
    out = DATA / "docs"
    out.mkdir(parents=True, exist_ok=True)
    index_path = out / "index.json"
    index = json.loads(index_path.read_text()) if index_path.exists() else {}
    new = skipped = failed = 0
    for n, d in enumerate(sel, 1):
        key = str(d["id"])
        if key in index and (out / index[key]["file"]).exists():
            skipped += 1
            continue
        try:
            v = json.loads(c.get(f"api/view/Documents/{key}"))["documents"]
            path = v.get("path") or {}
            url = path.get("url") or ""
            if not url.startswith(BASE + "api/file/"):
                raise ValueError("no file link on de-crypt.org for this document")
            body = c.get(url)
            name = re.sub(r"[^A-Za-z0-9._-]", "_", path.get("name") or "file")[:120]
            rel = f"{d['record_id']}/{key}__{name}"
            (out / str(d["record_id"])).mkdir(exist_ok=True)
            (out / rel).write_bytes(body)
            index[key] = {"record_id": str(d["record_id"]), "title": v.get("title"), "category": v.get("category"),
                          "filetype": v.get("filetype"), "size": v.get("size"), "name": path.get("name"), "file": rel}
            new += 1
        except Exception as e:
            failed += 1
            print(f"doc {key}: {type(e).__name__}: {str(e)[:150]}", flush=True)
        if n % 25 == 0:
            index_path.write_text(json.dumps(index, indent=1))
            print(f"{n}/{len(sel)} (new {new}, skipped {skipped}, failed {failed})", flush=True)
    index_path.write_text(json.dumps(index, indent=1))
    print(f"done: {len(sel)} selected, new {new}, skipped {skipped}, failed {failed}")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("list", "fetch"):
        p = sub.add_parser(name)
        p.add_argument("--bw-item", required=True, help="Bitwarden item id holding the DECODE login")
        p.add_argument("--pause", type=float, default=1.0, help="seconds between requests")
        if name == "fetch":
            p.add_argument("--groups", default="nonDecrypted,partiallyDecrypted,decryptedWithTranscription")
            p.add_argument("--categories", default="transc")
            p.add_argument("--docs", help="comma-separated document ids (overrides groups/categories)")
            p.add_argument("--limit", type=int, default=0)
    args = ap.parse_args()
    {"list": cmd_list, "fetch": cmd_fetch}[args.cmd](args)


if __name__ == "__main__":
    main()