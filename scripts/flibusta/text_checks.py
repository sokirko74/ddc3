#!/usr/bin/env python3
"""The language checks of fb2 books: the input of find_duplicates.py --text-checks.

    text_checks.py FB2_DIR OUTPUT.tsv [--vocab VOCAB.txt] [--books IDS] [-j N]

FB2_DIR: <archive>/<BookId>.fb2.gz. OUTPUT.tsv: BookId, words (Cyrillic) and the shares of the words:
  old        the pre-1918 orthography: ѣ, a final ъ (домъ) or і before a vowel (россіи, сіе: the texts with ѣ and
             ъ replaced, but і kept); not і alone, a letter of Ukrainian and Belarusian too
  ukr_bel    Ukrainian or Belarusian: і, ї, є, ґ, ў (the books in these languages, marked as Russian, have 28-36%
             such words; the Russian books with Ukrainian quotes up to 20%)
  unknown    not in VOCAB (one word per line, lower case: the words frequent in ruwiki and Flibusta), only the
             words of 2+ letters written in lower case (not the names) without ѣ, і...: OCR errors, glued
             and broken words ("сказалаона", "авствуйте"); 0 without --vocab
  modern     the number (not a share) of the words of the computer age: интернет, компьютер, смартфон...: a book
             with them is not from before ~1970 (find_duplicates.py drops such early years of the fb2 dates and
             the texts: a fanfic dated 1869, a modern history book dated by the years in its title)
IDS: only these books (the first column of a file: BookId or BookId.fb2), e.g. the kept books with early years.
The text is the whole file without the description and the tags (no xml parsing: fast).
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
WORD = re.compile(r"[а-яёѣіѳѵїєґўА-ЯЁѢІѲѴЇЄҐЎ]+")
OLD = re.compile(r"ѣ|ъ$|і[аеёиоуыэюяй]")
UKR_BEL = re.compile(r"[іїєґў]")
RUSSIAN_LOWER = re.compile(r"^[а-яё]{2,}$")  # a lower case word: not a name
MODERN = re.compile(r"^(?:интернет|компьютер|смартфон|ноутбук|мобильник|онлайн|айфон|ютуб|фейсбук|твиттер|"
                    r"инстаграм|вконтакт|вайфа|блогер|флешк|геймер|эсэмэс|имейл|гугл)")
VOCAB = None


def load_vocab(path):
    global VOCAB
    if path:
        with open(path, encoding="utf-8") as f:
            VOCAB = {w.strip() for w in f}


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
        text = html.unescape(TAG.sub(" ", text))
        cased = WORD.findall(text)
        words = [w.lower() for w in cased]
        old = sum(1 for w in words if OLD.search(w))
        ukr = sum(1 for w in words if UKR_BEL.search(w))
        modern = sum(1 for w in words if MODERN.match(w))
        unknown = 0
        if VOCAB is not None:
            unknown = sum(1 for w in cased if RUSSIAN_LOWER.match(w) and w not in VOCAB)
        return path, len(words), old, ukr, unknown, modern
    except Exception as e:  # noqa: BLE001
        print("ERROR %s %s" % (path, e), file=sys.stderr)
        return path, 0, 0, 0, 0, 0


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("fb2_dir")
    ap.add_argument("output")
    ap.add_argument("--vocab")
    ap.add_argument("--books", help="only the books of this list (the first column: BookId or BookId.fb2)")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    a = ap.parse_args()
    books = None
    if a.books:
        books = {l.split("\t")[0].split(".")[0].strip() for l in open(a.books, encoding="utf-8")}
    paths = sorted(os.path.join(d, n) for d, _, ns in os.walk(a.fb2_dir) for n in ns
                   if n.endswith(".fb2.gz") and n.split(".")[0].isdigit()
                   and (books is None or n.split(".")[0] in books))
    print("%d books" % len(paths), file=sys.stderr)
    with Pool(a.jobs, initializer=load_vocab, initargs=(a.vocab,)) as p, \
            open(a.output + ".tmp", "w", encoding="utf-8") as out:
        out.write("BookId\twords\told\tukr_bel\tunknown\tmodern\n")
        for i, (path, n, old, ukr, unknown, modern) in enumerate(p.imap_unordered(scan, paths, chunksize=16), 1):
            n1 = max(n, 1)
            out.write("%s\t%d\t%.4f\t%.4f\t%.4f\t%d\n"
                      % (os.path.basename(path).split(".")[0], n, old / n1, ukr / n1, unknown / n1, modern))
            if i % 10000 == 0:
                print("%d/%d" % (i, len(paths)), file=sys.stderr, flush=True)
    os.replace(a.output + ".tmp", a.output)


if __name__ == "__main__":
    main()
