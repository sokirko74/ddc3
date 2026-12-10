#!/usr/bin/env python3
"""The sections of the books and the words of word_years.tsv in them that are later than the year of the book:
which sections are a modern apparatus of an old text (forewords, comments, notes) by their titles.

    sections.py scan FB2_DIR KEPT.tsv TABLE.tsv SECTIONS.tsv [--max-year 1995] [--margin 5] [-j N]
    sections.py report SECTIONS.tsv [--min-units 20] [--top 200]

scan: the kept books (find_duplicates.py --kept: archive, BookId.fb2, year) with 0 < year < MAX_YEAR. A unit
is a section of a main body (depth 1), a section inside it (depth 2), the text of a body outside its sections
(the title "(body)"), a whole notes body (<body name="notes|comments|footnotes">, the title "(notes)") or a
whole other body after the first one. SECTIONS.tsv: BookId, year, body, depth, the number of the unit among the
units of its depth, their number, the first word of the unit in the book, the words of the book, the words of
the unit, late: the forms of the words of TABLE.tsv (not of kind ref) later than the year + MARGIN
("form:count,..."), the title.
report: by the normalized title (lower case, no digits and punctuation): the units, the books, the words, the
units with late words, the late words per million words, the share of the units in the last third of the book.
"""
import argparse
import collections
import csv
import os
import re
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import fb2tei       # noqa: E402
import word_years   # noqa: E402

WORD = re.compile(r"[а-яёa-z]+", re.I)
RU_WORD = re.compile(r"[а-я]+")
NOTE_BODIES = ("notes", "comments", "footnotes")
YEAR_OF = {}      # the line of a pattern -> its year (not the patterns of kind ref)
MARGIN = 5


def init(table, margin):
    global YEAR_OF, MARGIN
    word_years.init(table)
    YEAR_OF = {n: y for n, _, y, kind in word_years.TABLE if kind != "ref"}
    MARGIN = margin


def text_of(el):
    w = fb2tei.Writer()
    w.block(el)
    return w.text()


def title_of(el):
    t = el.find("title")
    if t is None:
        return ""
    return fb2tei.norm(" ".join(fb2tei.inline_text(p) for p in t.findall("p")))


def late_forms(text, year):
    c = collections.Counter()
    for w in RU_WORD.findall(text.lower().replace("ё", "е")):
        n = word_years.pattern_of(w)
        if n in YEAR_OF and YEAR_OF[n] > year + MARGIN:
            c[w] += 1
    return ",".join("%s:%d" % kv for kv in sorted(c.items()))


def units(root):
    """[(body, depth, title, text)] in the order of the book"""
    res = []
    for bi, body in enumerate(root.findall("body")):
        name = body.get("name") or ""
        if name in NOTE_BODIES:
            res.append((bi, 0, "(notes)", text_of(body)))
            continue
        if bi > 0 and not body.findall("section"):
            res.append((bi, 0, title_of(body) or "(body %s)" % name, text_of(body)))
            continue
        outside = [c for c in body if c.tag != "section"]
        if outside:
            res.append((bi, 0, "(body)", "\n".join(text_of(c) for c in outside)))
        for s in body.findall("section"):
            res.append((bi, 1, title_of(s), text_of(s)))
            for s2 in s.findall("section"):
                res.append((bi, 2, title_of(s2), text_of(s2)))
    return res


def scan(job):
    path, year = job
    bid = os.path.basename(path).split(".")[0]
    try:
        root = fb2tei.parse(fb2tei.read_input(path))
        fb2tei.strip_namespaces(root)
        us = units(root)
    except Exception as e:  # noqa: BLE001
        print("ERROR %s %s" % (path, e), file=sys.stderr)
        return []
    total = sum(len(WORD.findall(t)) for _, d, _, t in us if d < 2)
    by_depth = collections.Counter(d for _, d, _, _ in us)
    rows, pos, k = [], 0, collections.Counter()
    for body, depth, title, text in us:
        n = len(WORD.findall(text))
        rows.append((bid, year, body, depth, k[depth], by_depth[depth], pos, total, n, late_forms(text, year),
                     title.replace("\t", " ")[:200]))
        k[depth] += 1
        if depth < 2:
            pos += n
    return rows


def do_scan(a):
    years = {}
    for line in open(a.kept, encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 3 and 0 < int(f[2]) < a.max_year:
            years[f[1].split(".")[0]] = int(f[2])
    jobs = sorted((os.path.join(d, n), years[n.split(".")[0]]) for d, _, ns in os.walk(a.fb2_dir) for n in ns
                  if n.endswith(".fb2.gz") and n.split(".")[0] in years)
    print("%d books" % len(jobs), file=sys.stderr)
    with Pool(a.jobs, initializer=init, initargs=(a.table, a.margin)) as p, \
            open(a.output + ".tmp", "w", encoding="utf-8") as out:
        out.write("BookId\tyear\tbody\tdepth\tunit\tunits\tstart\tbook_words\twords\tlate\ttitle\n")
        for i, rows in enumerate(p.imap_unordered(scan, jobs, chunksize=8), 1):
            for r in rows:
                out.write("%s\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%d\t%s\t%s\n" % r)
            if i % 10000 == 0:
                print("%d/%d" % (i, len(jobs)), file=sys.stderr, flush=True)
    os.replace(a.output + ".tmp", a.output)


def title_key(t):
    if t.startswith("("):
        return t
    t = re.sub(r"[^а-яa-z ]+", " ", t.lower().replace("ё", "е"))
    return " ".join(t.split())[:60] or "(no title)"


def do_report(a):
    st = collections.defaultdict(lambda: [0, set(), 0, 0, 0, 0])  # units, books, words, late units, late, at end
    all_words = all_late = 0
    for r in csv.DictReader(open(a.sections, encoding="utf-8"), delimiter="\t", quoting=csv.QUOTE_NONE):
        if r["depth"] == "2":
            continue
        n = int(r["words"])
        late = sum(int(x.split(":")[1]) for x in r["late"].split(",") if x)
        s = st[title_key(r["title"])]
        s[0] += 1
        s[1].add(r["BookId"])
        s[2] += n
        s[3] += late > 0
        s[4] += late
        bw = int(r["book_words"]) or 1
        s[5] += int(r["start"]) >= bw * 2 / 3
        all_words += n
        all_late += late
    print("# all: %d words, %d late words, %.1f per million" % (all_words, all_late, all_late * 1e6 / max(all_words, 1)))
    print("title\tunits\tbooks\twords\tlate_units\tlate_per_million\tat_end")
    rows = [(k, v) for k, v in st.items() if v[0] >= a.min_units]
    rows.sort(key=lambda kv: -kv[1][4] * 1e6 / max(kv[1][2], 1))
    for k, v in rows[:a.top]:
        print("%s\t%d\t%d\t%d\t%d\t%.1f\t%.2f" % (k, v[0], len(v[1]), v[2], v[3], v[4] * 1e6 / max(v[2], 1),
                                                 v[5] / v[0]))


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("scan")
    s.add_argument("fb2_dir")
    s.add_argument("kept")
    s.add_argument("table")
    s.add_argument("output")
    s.add_argument("--max-year", type=int, default=1995)
    s.add_argument("--margin", type=int, default=5)
    s.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    r = sub.add_parser("report")
    r.add_argument("sections")
    r.add_argument("--min-units", type=int, default=20)
    r.add_argument("--top", type=int, default=200)
    a = ap.parse_args()
    do_scan(a) if a.cmd == "scan" else do_report(a)


if __name__ == "__main__":
    main()
