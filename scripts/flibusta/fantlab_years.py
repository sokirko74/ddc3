#!/usr/bin/env python3
"""Look up the books in the search of fantlab.ru (the years of the first publication of the works) and keep
the answers in a cache: the input of find_duplicates.py --fantlab.

    fantlab_years.py BOOKS.tsv CACHE.jsonl [--delay 2]

BOOKS.tsv: BookId TAB authors TAB title [TAB ...], in the order of the queries (the most rated books first).
CACHE.jsonl: one line per query: {"q": the query, "ids": [BookId...], "matches": [{work_id, rusname, name,
altname, year, type, authors}...]}. It is only appended to (each line is flushed and synced) and the queries
already in it are skipped, so the script can be stopped (kill) and restarted at any time.

The query is the title without the brackets and the volume prefixes ("Том 5. Взвихрённая Русь" ->
"Взвихрённая Русь", "Кодекс Охотника #01" -> "Кодекс Охотника", "Атлант расправил плечи. Книга 1" -> "Атлант
расправил плечи"). api.fantlab.ru is an open but unofficial API: one query per --delay seconds; on errors
(a ban, the site is down) the script waits longer and longer (up to 30 minutes) and goes on.
"""
import argparse
import json
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

API = "https://api.fantlab.ru/search-works.json"
USER_AGENT = "ddc-corpus-research/1.0"
FIELDS = {"work_id": "work_id", "rusname": "rusname", "name": "name", "altname": "altname", "year": "year",
          "name_eng": "type", "all_autor_rusname": "authors", "all_autor_name": "authors_orig"}
VOLUME = re.compile(r"^(?:(?:Том|Книга|Часть|Т\.|Кн\.)\s*[\dIVXLC]+[.:]?\s*)+", re.I)
VOLUME_END = re.compile(r"(?:[.,:]?\s*(?:#\s*\d+|(?:Том|Книга|Часть|Т\.|Кн\.)\s*[\dIVXLC]+))+\s*$", re.I)


def query_of(title):
    t = re.sub(r"\s*\[[^\]]*\]|\s*\([^)]*\)", "", title)
    t = VOLUME_END.sub("", VOLUME.sub("", t)).strip(" .-–—")
    return t or title.strip()


def fetch(q):
    url = API + "?" + urllib.parse.urlencode({"q": q})
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    return [{v: m.get(k) for k, v in FIELDS.items()} for m in (d.get("matches") or [])[:20]]


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("books")
    ap.add_argument("cache")
    ap.add_argument("--delay", type=float, default=2.0)
    a = ap.parse_args()

    done = set()
    if os.path.exists(a.cache):
        for line in open(a.cache, encoding="utf-8"):
            try:
                done.add(json.loads(line)["q"])
            except (ValueError, KeyError):
                pass  # a line cut by a kill
    queries = {}  # query -> [BookId], in the order of BOOKS.tsv
    for line in open(a.books, encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 3 and f[2].strip():
            queries.setdefault(query_of(f[2]), []).append(int(f[0]))
    todo = [(q, ids) for q, ids in queries.items() if q not in done]
    print("%d queries, %d in the cache, %d to do (~%.1f h)"
          % (len(queries), len(queries) - len(todo), len(todo), len(todo) * (a.delay + 0.5) / 3600), flush=True)
    start = time.time()
    with open(a.cache, "a", encoding="utf-8") as out:
        for n, (q, ids) in enumerate(todo, 1):
            wait = 60
            while True:
                try:
                    matches = fetch(q)
                    break
                except (urllib.error.URLError, OSError, ValueError) as e:
                    print("%s error on %r: %s; waiting %d s" % (time.strftime("%F %T"), q, e, wait), flush=True)
                    time.sleep(wait)
                    wait = min(wait * 2, 1800)
            out.write(json.dumps({"q": q, "ids": ids, "matches": matches}, ensure_ascii=False) + "\n")
            out.flush()
            os.fsync(out.fileno())
            if n % 500 == 0 or n == len(todo):
                el = time.time() - start
                print("%s %d/%d, eta %.1f h" % (time.strftime("%F %T"), n, len(todo), el / n * (len(todo) - n) / 3600),
                      flush=True)
            time.sleep(a.delay)


if __name__ == "__main__":
    sys.exit(main())
