#!/usr/bin/env python3
"""The metadata and a text fingerprint of fb2 books, the input of find_duplicates.py.

    fb2_meta.py FB2_DIR OUTPUT.jsonl [-j N]

FB2_DIR: <archive>/<BookId>.fb2.gz (extract_selected.py). One json line per book:
  id, arc            BookId, the archive name
  authors, title     title-info (the INPX has better authors, find_duplicates.py takes them from there)
  lang, src_lang, translators, seq, src_title, src_authors
  date               title-info/date (by the fb2 rules the date of writing, often the year of the edition
                     or of the fb2 file instead), doc_date: document-info/date (the fb2 file), pub_year:
                     publish-info/year (the edition), src_date: src-title-info/date, pub_name, isbn, publisher
  body_dates         the years of the <date> elements in the bodies (the dates of poems, of chapters)
  end_years          the years in the last 300 characters of the text ("1925 г.", "Москва, 1936")
  words              the number of words of the bodies without the notes
  sample             the hashes of the word 5-shingles with hash % MOD == 0 (a consistent sample:
                     the Jaccard similarity and the containment of two books are estimated on it)
  bottom             the BOTTOM smallest shingle hashes (the Jaccard similarity of small books)
Existing output is appended to: the books already in OUTPUT are skipped.
"""
import argparse
import gzip
import heapq
import json
import os
import re
import sys
import time
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fb2tei  # noqa: E402

MOD = 1024
BOTTOM = 64
MASK = (1 << 63) - 1
WORD = re.compile(r"\w+")


YEAR = re.compile(r"(?<!\d)(1[0-9]\d\d|20[0-3]\d)(?!\d)")


def text_of(el, out, dates):
    for body in el.findall("body"):
        if body.get("name") in ("notes", "comments", "footnotes"):
            continue
        for t in body.itertext():
            out.append(t)
        for d in body.iter("date"):
            dates += [int(y) for y in YEAR.findall(" ".join(x for x in (d.get("value"), "".join(d.itertext())) if x))]


def person(el):
    parts = [fb2tei.norm(el.findtext(t) or "") for t in ("last-name", "first-name", "middle-name")]
    s = " ".join(p for p in parts if p)
    return s or fb2tei.norm(el.findtext("nickname") or "")


def date_of(el):
    if el is None:
        return ""
    return fb2tei.norm(" ".join(x for x in (el.get("value"), el.text) if x))


def meta(root):
    fb2tei.strip_namespaces(root)
    ti = root.find("description/title-info")
    si = root.find("description/src-title-info")
    di = root.find("description/document-info")
    pi = root.find("description/publish-info")
    m = {}
    if ti is not None:
        m["authors"] = [a for a in map(person, ti.findall("author")) if a]
        m["title"] = fb2tei.norm(ti.findtext("book-title") or "")
        m["date"] = date_of(ti.find("date"))
        m["lang"] = fb2tei.norm(ti.findtext("lang") or "")
        m["src_lang"] = fb2tei.norm(ti.findtext("src-lang") or "")
        m["translators"] = [a for a in map(person, ti.findall("translator")) if a]
        m["seq"] = [s.get("name", "") for s in ti.findall("sequence")]
    if si is not None:
        m["src_title"] = fb2tei.norm(si.findtext("book-title") or "")
        m["src_authors"] = [a for a in map(person, si.findall("author")) if a]
        m["src_date"] = date_of(si.find("date"))
    if di is not None:
        m["doc_date"] = date_of(di.find("date"))
        m["program"] = fb2tei.norm(di.findtext("program-used") or "")[:80]
    if pi is not None:
        m["pub_year"] = fb2tei.norm(pi.findtext("year") or "")
        m["pub_name"] = fb2tei.norm(pi.findtext("book-name") or "")[:200]
        m["publisher"] = fb2tei.norm(pi.findtext("publisher") or "")[:100]
        m["isbn"] = fb2tei.norm(pi.findtext("isbn") or "")
    return m


def process(path):
    try:
        root = fb2tei.parse(fb2tei.read_input(path))
        m = meta(root)
        parts, dates = [], []
        text_of(root, parts, dates)
        text = " ".join(parts)
        m["body_dates"] = sorted(set(dates))
        m["end_years"] = [int(y) for y in YEAR.findall(text[-300:])]
        words = WORD.findall(text.lower())
        hs = list(map(hash, words))
        sh = {h & MASK for h in map(hash, zip(hs, hs[1:], hs[2:], hs[3:], hs[4:]))}
        m["words"] = len(words)
        m["sample"] = sorted(h for h in sh if h % MOD == 0)
        m["bottom"] = heapq.nsmallest(BOTTOM, sh)
        return path, m, None
    except Exception as e:  # noqa: BLE001
        return path, None, "%s: %s" % (type(e).__name__, e)


def main():
    if os.environ.get("PYTHONHASHSEED") != "0":  # str hashes must be the same in all runs
        os.environ["PYTHONHASHSEED"] = "0"
        os.execv(sys.executable, [sys.executable] + sys.argv)
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fb2_dir")
    ap.add_argument("output")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    done = set()
    if os.path.exists(a.output):
        for line in open(a.output, encoding="utf-8"):
            try:
                d = json.loads(line)
            except ValueError:
                continue
            done.add((d["arc"], d["id"]))
    jobs = []
    for d, _, names in os.walk(a.fb2_dir):
        arc = os.path.basename(d)
        for n in names:
            if n.endswith(".fb2.gz") and n.split(".")[0].isdigit() and (arc, int(n.split(".")[0])) not in done:
                jobs.append(os.path.join(d, n))
    jobs.sort()
    print("%d books to do, %d done" % (len(jobs), len(done)), file=sys.stderr)
    start = time.time()
    errors = 0
    with Pool(a.jobs) as p, open(a.output, "a", encoding="utf-8") as out:
        for i, (path, m, err) in enumerate(p.imap_unordered(process, jobs, chunksize=8), 1):
            if err:
                errors += 1
                print("ERROR %s %s" % (path, err), file=sys.stderr)
            else:
                m["id"] = int(os.path.basename(path).split(".")[0])
                m["arc"] = os.path.basename(os.path.dirname(path))
                out.write(json.dumps(m, ensure_ascii=False) + "\n")
            if i % 2000 == 0 or i == len(jobs):
                el = time.time() - start
                print("%d/%d, %d errors, %.0f s, eta %.0f s" % (i, len(jobs), errors, el, el / i * (len(jobs) - i)),
                      file=sys.stderr, flush=True)


if __name__ == "__main__":
    main()
