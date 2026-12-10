#!/usr/bin/env python3
"""The words of word_years.tsv (not in the Russian texts before a year) in the books: the check of the years of
the books and of the table itself.

    word_years.py scan FB2_DIR TABLE.tsv HITS.tsv [--books IDS] [-j N]
    word_years.py report TABLE.tsv HITS.tsv DEDUP.tsv [--meta META.jsonl] [--margin 5] [--min-count 2]
                         [--sources wiki,fantlab] [--examples 5]

scan: HITS.tsv: BookId, main, notes: the word forms of the patterns of TABLE.tsv found in the book as
"form:count,form:count"; main: the text of the book, notes: the bodies of the footnotes (<body
name="notes|comments|footnotes">). IDS: only these books (the first column: BookId or BookId.fb2). The forms,
not the patterns, are kept: a pattern made narrower or deleted needs no new scan (a new one does).
report: the forms are matched with the patterns of TABLE.tsv. For every pattern: the books with the word in
the main text, in the notes, and the "early" books: kept in DEDUP.tsv (find_duplicates.py), the year from
SOURCES (wiki and fantlab: checked by the title and the author) < the year of the word - MARGIN, not
translations (META: fb2_meta.py; a modern translation of an old book has modern words) with >= MIN_COUNT
occurrences of the words of the table: a pattern with many early books has a wrong year or an old meaning.
Then the books with an early year (of any source) by the source of the year, with examples.
"""
import argparse
import collections
import csv
import gzip
import html
import json
import os
import re
import sys
from multiprocessing import Pool

ENCODING = re.compile(rb"""^\s*<\?xml[^>]*encoding\s*=\s*["']([^"']+)["']""")
BINARY = re.compile(r"<binary[^>]*>.*?</binary>", re.S)
DESCRIPTION = re.compile(r"<description>.*?</description>", re.S)
NOTES_BODY = re.compile(r"""<body[^>]*name\s*=\s*["'](?:notes|comments|footnotes)["']""")
TAG = re.compile(r"<[^>]*>")
WORD = re.compile(r"[а-я]+")
TABLE = None       # [(line, regex, year, kind)]
BY_PREFIX = None   # the first 2 letters of a word -> [(line, compiled pattern)]


def load_table(path):
    res = []
    for n, line in enumerate(open(path, encoding="utf-8"), 1):
        if line.startswith("#") or not line.strip():
            continue
        f = line.rstrip("\n").split("\t")
        res.append((n, f[0], int(f[1]), f[2] if len(f) > 2 else ""))
    return res


def init(path):
    """the patterns by the first 2 letters of their alternatives (each alternative starts with 2 letters): a word
    is checked only against a few patterns (one regex of all of them is slow: ~0.1 ms per word)"""
    global TABLE, BY_PREFIX
    TABLE = load_table(path)
    BY_PREFIX = collections.defaultdict(list)
    for n, p, _, _ in TABLE:
        rx = re.compile(p.replace(r"\w", "[а-я]"))
        for alt in p.split("|"):
            if not re.match(r"^[а-я]{2}", alt):
                raise ValueError("line %d: an alternative must start with 2 letters: %s" % (n, alt))
            if (n, rx) not in BY_PREFIX[alt[:2]]:
                BY_PREFIX[alt[:2]].append((n, rx))


def pattern_of(word):
    """the line of the pattern of a lower case word (ё -> е) or None"""
    for n, rx in BY_PREFIX.get(word[:2], ()):
        if rx.fullmatch(word):
            return n
    return None


def forms(text):
    """the forms of the patterns in a text: "form:count,..." """
    c = collections.Counter(WORD.findall(text.lower().replace("ё", "е")))
    return ",".join("%s:%d" % (w, k) for w, k in sorted(c.items()) if pattern_of(w))


def scan(path):
    try:
        data = gzip.open(path).read()
        m = ENCODING.match(data[:200])
        enc = m.group(1).decode("ascii", "replace") if m else "utf-8"
        try:
            text = data.decode(enc, "replace")
        except LookupError:
            text = data.decode("utf-8", "replace")
        text = DESCRIPTION.sub(" ", BINARY.sub(" ", text))
        m = NOTES_BODY.search(text)
        main, notes = (text[:m.start()], text[m.start():]) if m else (text, "")
        return path, forms(html.unescape(TAG.sub(" ", main))), forms(html.unescape(TAG.sub(" ", notes)))
    except Exception as e:  # noqa: BLE001
        print("ERROR %s %s" % (path, e), file=sys.stderr)
        return path, "", ""


def do_scan(a):
    books = None
    if a.books:
        books = {l.split("\t")[0].split(".")[0].strip() for l in open(a.books, encoding="utf-8")}
    paths = sorted(os.path.join(d, n) for d, _, ns in os.walk(a.fb2_dir) for n in ns
                   if n.endswith(".fb2.gz") and n.split(".")[0].isdigit()
                   and (books is None or n.split(".")[0] in books))
    print("%d books" % len(paths), file=sys.stderr)
    with Pool(a.jobs, initializer=init, initargs=(a.table,)) as p, \
            open(a.hits + ".tmp", "w", encoding="utf-8") as out:
        out.write("BookId\tmain\tnotes\n")
        for i, (path, main, notes) in enumerate(p.imap_unordered(scan, paths, chunksize=16), 1):
            out.write("%s\t%s\t%s\n" % (os.path.basename(path).split(".")[0], main, notes))
            if i % 10000 == 0:
                print("%d/%d" % (i, len(paths)), file=sys.stderr, flush=True)
    os.replace(a.hits + ".tmp", a.hits)


def read_hits(s):
    """the counts of the patterns of the current table: {line: count}"""
    c = collections.Counter()
    for x in s.split(","):
        if x:
            w, k = x.rsplit(":", 1)
            n = pattern_of(w)
            if n:
                c[n] += int(k)
    return c


def load_translations(path):
    """the BookIds of the translations by fb2_meta.py (src-title-info, a foreign src-lang, translators)"""
    res = set()
    for line in open(path, encoding="utf-8"):
        d = json.loads(line)
        if d.get("src_lang") not in (None, "", "ru") or d.get("src_title") or d.get("src_authors") \
                or d.get("translators"):
            res.add(str(d["id"]))
    return res


def do_report(a):
    init(a.table)
    year_of = {n: y for n, _, y, _ in TABLE}
    sources = set(a.sources.split(","))
    books = {}
    for r in csv.DictReader(open(a.dedup, encoding="utf-8"), delimiter="\t"):
        if r["status"] == "keep":
            books[r["BookId"]] = (int(r["year"]), r["year_source"], r["authors"][:30], r["title"][:50])
    translated = load_translations(a.meta) if a.meta else set()
    found = collections.defaultdict(list)        # pattern -> [(book year, BookId, count)]: trusted years
    total = collections.Counter()
    in_notes = collections.Counter()
    early = {}                                   # BookId -> {pattern: count}: any source, >= min count
    for r in csv.DictReader(open(a.hits, encoding="utf-8"), delimiter="\t"):
        bid = r["BookId"]
        b = books.get(bid)
        if not b:
            continue
        main, notes = read_hits(r["main"]), read_hits(r["notes"] or "")
        for n in notes:
            in_notes[n] += 1
        for n in main:
            total[n] += 1
        if bid in translated or not b[0]:
            continue
        bad = {n: c for n, c in main.items() if b[0] < year_of[n] - a.margin}
        if sum(bad.values()) < a.min_count:
            continue
        early[bid] = bad
        if b[1] in sources:
            for n, c in bad.items():
                found[n].append((b[0], bid, c))
    print("# %d translations left out; early: < the year of the word - %d, >= %d occurrences of the words"
          % (len(translated), a.margin, a.min_count))
    print("# pattern\tyear\tbooks\tin notes\tearly books of %s\texamples" % a.sources)
    for n, p, y, _ in sorted(TABLE, key=lambda t: -len(found[t[0]])):
        ex = sorted(found[n])[:a.examples]
        print("%s\t%d\t%d\t%d\t%d\t%s" % (p, y, total[n], in_notes[n], len(found[n]), "; ".join(
            "%d %s %s %s (%d)" % (by, bid, books[bid][2], books[bid][3], c) for by, bid, c in ex)))
    print()
    srcs = collections.Counter(books[b][1] for b in early)
    print("# %d books (not translations) with an early year by the source of the year: %s"
          % (len(early), dict(srcs.most_common())))
    words = {n: p.split("|")[0].replace(r"\w*", "") for n, p, _, _ in TABLE}
    for src in [s for s, _ in srcs.most_common()]:
        lst = sorted((b for b in early if books[b][1] == src), key=lambda b: -sum(early[b].values()))
        print("## %s: %d books, the most words first" % (src or "none", len(lst)))
        for b in lst[:a.examples]:
            print("%d\t%s\t%s\t%s\t%s" % (books[b][0], b, books[b][2], books[b][3], ", ".join(
                "%s %d" % (words[n], c) for n, c in sorted(early[b].items(), key=lambda x: -x[1])[:6])))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("fb2_dir")
    s.add_argument("table")
    s.add_argument("hits")
    s.add_argument("--books")
    s.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    r = sub.add_parser("report")
    r.add_argument("table")
    r.add_argument("hits")
    r.add_argument("dedup")
    r.add_argument("--meta", help="fb2_meta.py: leave the translations out")
    r.add_argument("--margin", type=int, default=5)
    r.add_argument("--min-count", type=int, default=2,
                   help="an early book has so many occurrences of the words (one is often a modern comment)")
    r.add_argument("--sources", default="wiki,fantlab")
    r.add_argument("--examples", type=int, default=5)
    a = ap.parse_args()
    if a.cmd == "scan":
        do_scan(a)
    else:
        do_report(a)


if __name__ == "__main__":
    main()
