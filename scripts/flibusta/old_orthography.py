#!/usr/bin/env python3
"""The share of the pre-1918 orthography in fb2 books: the input of find_duplicates.py --old-orthography.

    old_orthography.py FB2_DIR OUTPUT.tsv [-j N]

FB2_DIR: <archive>/<BookId>.fb2.gz. OUTPUT.tsv: BookId, words, old words, the share of old words, where an old
word has ѣ or ends with ъ (домъ); і is not a sign: it is a letter of Ukrainian and Belarusian (the books about
Ukraine with quotes would be taken). The text is the whole file without the tags (no xml parsing: fast).
"""
import argparse
import gzip
import html
import os
import re
import sys
from multiprocessing import Pool

ENCODING = re.compile(rb"""^\s*<\?xml[^>]*encoding\s*=\s*["']([^"']+)["']""")
BINARY = re.compile(r"<binary[^>]*>.*?</binary>", re.S)
DESCRIPTION = re.compile(r"<description>.*?</description>", re.S)
TAG = re.compile(r"<[^>]*>")
WORD = re.compile(r"[а-яёѣіѳѵ]+")
OLD = re.compile(r"ѣ|ъ$")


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
        text = html.unescape(TAG.sub(" ", text)).lower()
        words = WORD.findall(text)
        old = sum(1 for w in words if OLD.search(w))
        return path, len(words), old
    except Exception as e:  # noqa: BLE001
        print("ERROR %s %s" % (path, e), file=sys.stderr)
        return path, 0, 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fb2_dir")
    ap.add_argument("output")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    paths = sorted(os.path.join(d, n) for d, _, ns in os.walk(a.fb2_dir) for n in ns
                   if n.endswith(".fb2.gz") and n.split(".")[0].isdigit())
    print("%d books" % len(paths), file=sys.stderr)
    with Pool(a.jobs) as p, open(a.output + ".tmp", "w", encoding="utf-8") as out:
        for i, (path, n, old) in enumerate(p.imap_unordered(scan, paths, chunksize=16), 1):
            out.write("%s\t%d\t%d\t%.4f\n" % (os.path.basename(path).split(".")[0], n, old, old / n if n else 0))
            if i % 10000 == 0:
                print("%d/%d" % (i, len(paths)), file=sys.stderr, flush=True)
    os.replace(a.output + ".tmp", a.output)


if __name__ == "__main__":
    main()
