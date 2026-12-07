#!/usr/bin/env python3
"""The notices repeated in many books (publishers, ЛитРес, pirate channels: "Цокольный этаж", "Сайт заблокирован
в России... VPN", "наградите автора лайком"): the input of fb2tei.py --drop-paragraphs.

    boilerplate.py FB2_DIR OUTPUT.tsv [--min-books 20] [--min-books-notice 5] [-j N]

Only the first and the last --edge (30) paragraphs of a book are looked at: the notices are there, and the
whole books would need too much memory. A paragraph (<p>, >= 60 characters, compared by its lower case words)
is in the list if it is in >= --min-books books, or in >= --min-books-notice books and looks like a notice
(©, права, издательство, ЛитРес, Telegram, VPN, скачать, http...). The paragraphs repeated in a few books
without such words are text (the editions of a book not joined by find_duplicates.py) and are kept.
OUTPUT.tsv: paragraph_key (fb2tei.py), the number of books, the start of the text (80 characters).
"""
import argparse
import collections
import os
import re
import sys
from multiprocessing import Pool

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), ".."))
import fb2tei  # noqa: E402

NOTICE = re.compile(r"©|прав[аоы]|издательств|литрес|litres|telegram|телеграм|vpn|скача|http|www|\.ru\b|\.com\b|"
                    r"лайк|донат|подписк|наград|ознакомлен|удалит|файл|копирован|воспроизвед|цокольн|\bбот|канал|"
                    r"сайт|предоставлен|электронн", re.I)
EDGE = 30


def paragraphs(path):
    root = fb2tei.parse(fb2tei.read_input(path))
    fb2tei.strip_namespaces(root)
    ps = [fb2tei.inline_text(p) for body in root.findall("body") for p in body.iter("p")]
    return ps if len(ps) <= 2 * EDGE else ps[:EDGE] + ps[-EDGE:]


def chunk(paths):
    df, text = collections.Counter(), {}
    for path in paths:
        try:
            keys = {}
            for s in paragraphs(path):
                # >= 3 words: not the invisible watermarks of zero width characters (the key of no words would
                # drop "* * *" and the other paragraphs without words); 8 bytes and 80 characters: ~10 million
                # paragraphs in the memory
                if len(s) >= 60 and len(re.findall(r"\w+", s)) >= 3:
                    keys.setdefault(bytes.fromhex(fb2tei.paragraph_key(s)), s)
            for k, s in keys.items():
                df[k] += 1
                if k not in text:
                    text[k] = s[:80].encode("utf-8")
        except Exception as e:  # noqa: BLE001
            print("ERROR %s %s" % (path, e), file=sys.stderr)
    return df, text


def main():
    global EDGE
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fb2_dir")
    ap.add_argument("output")
    ap.add_argument("--min-books", type=int, default=20)
    ap.add_argument("--min-books-notice", type=int, default=5)
    ap.add_argument("--edge", type=int, default=EDGE)
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    EDGE = a.edge
    paths = sorted(os.path.join(d, n) for d, _, ns in os.walk(a.fb2_dir) for n in ns
                   if n.endswith(".fb2.gz") and n.split(".")[0].isdigit())
    n = max(a.jobs * 16, 1)
    chunks = [paths[i::n] for i in range(n)]
    print("%d books" % len(paths), file=sys.stderr)
    df, text = collections.Counter(), {}
    with Pool(a.jobs) as p:
        for i, (d, t) in enumerate(p.imap_unordered(chunk, chunks), 1):
            df.update(d)
            for k, s in t.items():
                if k not in text:
                    text[k] = s
            print("%d/%d chunks" % (i, len(chunks)), file=sys.stderr, flush=True)
    rows = [(c, k) for k, c in df.items()
            if c >= a.min_books or (c >= a.min_books_notice and NOTICE.search(text[k].decode("utf-8", "replace")))]
    rows.sort(reverse=True)
    with open(a.output + ".tmp", "w", encoding="utf-8") as out:
        for c, k in rows:
            s = re.sub(r"\s+", " ", text[k].decode("utf-8", "replace"))
            out.write("%s\t%d\t%s\n" % (k.hex(), c, s))
    os.replace(a.output + ".tmp", a.output)
    print("%d paragraphs in the list, %d occurrences" % (len(rows), sum(c for c, _ in rows)), file=sys.stderr)


if __name__ == "__main__":
    main()
