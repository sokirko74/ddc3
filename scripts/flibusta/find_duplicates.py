#!/usr/bin/env python3
"""Find the duplicate books of the Flibusta corpus by their text and choose a plausible year of creation
(= of the first edition) for every book.

    find_duplicates.py OUTPUT.tsv --meta META.jsonl... --inpx INPX [--rates RATE_COUNTS]
                       [--books BOOKS.tsv] [--persons PERSONS.jsonl] [--works WORKS.jsonl] [--kept KEPT.tsv]

META.jsonl   fb2_meta.py: the fb2 metadata and the shingle samples of the books
INPX         the authors, the titles and the series of the books
RATE_COUNTS  lib.librate.sql.gz or BookId TAB the number of ratings (the kept copy of a group is the most
             rated one)
BOOKS        only the books of this list (archive.zip TAB BookId.fb2), else all the books of META
PERSONS      ruwiki_extract.py: the persons of ruwiki: the years of birth and death of the authors
WORKS        ruwiki_extract.py: the works with a year in ruwiki

Two books are duplicates if their texts are near the same: the Jaccard similarity of the word 5-shingles
>= --jaccard (0.4) and each text is >= --mutual (0.6) in the other one (other editions, other OCR, revised
texts; different translations share almost no 5-shingles and are not duplicates). Else a book whose text is
>= --contained (0.8) in a bigger book (a story in a collection, a volume of an omnibus) is inside it. If the
bigger book is covered by the books inside it >= --cover (0.85), it is dropped ("parts": the separate books
have better titles, authors and years), else the books inside are dropped ("in"; not with --keep-contained).
Dropped first (not kept, not in the groups of duplicates): the books of --exclude (dictionaries: "excluded")
and by --text-checks (text_checks.py): the pre-1918 orthography (>= --old-share of the words with ѣ, a
final ъ or і before a vowel: "old"), Ukrainian or Belarusian (>= --ukr-share of the words with і, ї, є, ґ, ў:
"ukr_bel"), OCR errors (>= --unknown-share of the lower case words not in the vocabulary: "ocr", off by
default: only Петрушевская's linguistic tales are above 30%), almost no Russian text (< --min-words Cyrillic
words: maps, pictures, English: "empty").
The groups of duplicates are joined transitively; the kept copy is the one with most ratings, then the
longest one.

The year of a book: the earliest plausible year of all the copies of its group from the first source that
has one, in this order (the share of the years within 2 years of ruwiki on the books with a ruwiki year:
fantlab 92%, date 84%, text 61%):
  wiki       the year of the work in ruwiki (title + author's last name)
  fantlab    the year of the work on fantlab.ru (--fantlab: the cache of fantlab_years.py; an author's surname, the
             title, the type of the work fits the size of the book: not a short story for a novel)
  date       title-info/date of the fb2 (by the rules the date of writing), src_date: src-title-info/date,
             (the text of the element if the value is a time stamp: ficbook.net writes value="1869-01-01 00:00:00")
  title      a year in the title: "Стихотворения (1912)", "Стихотворения 1824-1873" (one tier); not with the
             words of a period: "Террористическая война 1878-1881 гг.", "в 1945–1985 годах"
  text       the <date> elements of the text (poems, chapters), the years in the end of the text (only
             for the authors with known lifetimes)
  file       document-info/date (the fb2 file, >= 2000) of a self-published book (no publisher, ISBN, edition
             year), not a translation, no author in ruwiki: the texts of the network (author.today...)
  pub        publish-info/year (the edition) when nothing else is known and the authors were alive
0 (unknown) if nothing is plausible: fb2tei.py --years writes 0000-00-00 then, not the date of the fb2.
A year is implausible before the age of 12 of the authors or after the death of all of them (ruwiki; the
co-authors without an article, often illustrators or compilers, are not counted), before 1700 if no author
has a known birth (but wiki and fantlab), before the words of word_years.tsv in the text (--word-years,
--word-hits: word_years.py scan; but wiki and fantlab; not for the translations; if all the authors are in
ruwiki and dead, not the words after the death: a modern apparatus of an old book; not the words of kind ref:
Изд-во АН СССР):
the year Y of the latest words such that the words of Y or later are >= 2 different ones or >= 5 times in
the main text (not in the footnotes), then the earliest year is Y - --word-margin,
after the year of the fb2 file (document-info/date) or of the edition (publish-info/year).
Years of the dates equal to the date of the fb2 file are used only for books without a publisher
(self-published texts: the date of the file is the date of writing).

KEPT.tsv: archive.zip, BookId.fb2, year (0: unknown) of the kept books: the input of fb2tei.py --years and
make_ddc_parts.py --selected.
OUTPUT.tsv: BookId, archive, keep|dup|in, the kept BookId, similarity, year, year source,
the old fb2 date (as fb2tei.py takes it), authors, title.
"""
import argparse
import collections
import csv
import os
import json
import re
import sys
import zipfile

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fantlab_years import query_of as fantlab_query  # noqa: E402

YEAR = re.compile(r"(?<!\d)(1[0-9]\d\d|20[0-3]\d)(?!\d)")
TITLE_YEAR = re.compile(r"[(\[]\s*(1[5-9]\d\d|20[0-2]\d)\s*(?:[-–—]\s*(?:1[5-9]\d\d|20[0-2]\d)\s*)?[)\]]"
                        r"|(?<!\d)(1[5-9]\d\d|20[0-2]\d)\s*[-–—]\s*(?:1[5-9]\d\d|20[0-2]\d)(?!\d)")
PERIOD = re.compile(r"(?<!\w)(гг|годах|годы|годов|году)(?!\w)", re.I)  # a period in the title, not a date
NOW = 2026
UNKNOWN_FLOOR = 1700  # the earliest year of an unknown author (but wiki and fantlab): not "1014" (a typo)
WORD_MIN_PATTERNS = 2  # the words of word_years.tsv: so many different ones (one may be a quote or a typo)
WORD_MIN_COUNT = 5     # ... or one so many times


def year_of(s):
    m = YEAR.search(s or "")
    return int(m.group(1)) if m else None


STAMP = re.compile(r"^\S+ \d\d:\d\d:\d\d\s+(\S.*)$")  # fb2_meta.py: "<value> <text>" of a date element


def fb2_year(s):
    """the year of an fb2 date (fb2_meta.py: the value and the text): the text when the value is a time stamp
    of a program (ficbook.net: value="1869-01-01 00:00:00", the text 2019-08-12 08:18:51)"""
    m = STAMP.match(s or "")
    return year_of(m.group(1)) or year_of(s) if m else year_of(s)


def name_key(s):
    s = re.sub(r"\s*\([^)]*\)\s*$", "", s.replace("ё", "е").replace("Ё", "Е"))
    return re.sub(r"\s+", " ", s).strip().lower()


def title_key(s):
    s = s.lower().replace("ё", "е")
    s = re.sub(r"\[[^\]]*\]|\([^)]*\)", " ", s)
    return " ".join(re.findall(r"\w+", s))


def load_meta(paths, books=None):
    meta = {}
    for p in paths:
        for line in open(p, encoding="utf-8"):
            d = json.loads(line)
            if books is not None and d["id"] not in books:
                continue
            d["sample"] = set(d["sample"])
            meta[d["id"]] = d
    return meta


def load_inpx(path, ids):
    res = {}
    z = zipfile.ZipFile(path)
    for n in z.namelist():
        if not n.endswith(".inp"):
            continue
        for line in z.read(n).decode("utf-8", "replace").split("\n"):
            f = line.split("\x04")
            if len(f) < 12 or not f[7].isdigit() or int(f[7]) not in ids:
                continue
            authors = []
            for a in f[0].strip(":").split(":"):
                p = [x.strip() for x in a.split(",")]
                if p and p[0]:
                    authors.append((p[0], " ".join(x for x in p[1:] if x)))
            res[int(f[7])] = {"authors": authors, "title": f[2], "series": f[3], "genre": f[1]}
    return res


def load_persons(path, keys):
    """name key -> [(birth, death, is a writer)]"""
    res = collections.defaultdict(list)
    for line in open(path, encoding="utf-8"):
        d = json.loads(line)
        names = [t for t in [d["title"]] + d["redirects"] if t and "," in t]
        ks = {name_key(t) for t in names} & keys
        if not ks:
            continue
        birth = death = None
        for c in d["categories"]:
            m = re.match(r"(Родившиеся|Умершие) в (\d{3,4}) году", c)
            if m:
                if m.group(1) == "Родившиеся":
                    birth = int(m.group(2))
                else:
                    death = int(m.group(2))
        writer = any(re.match(r"(Писател|Поэт|Прозаик|Драматург|Публицист)", c) for c in d["categories"])
        for k in ks:
            res[k].append((birth, death, writer))
    return res


def author_life(persons, author):
    cands = persons.get(name_key("%s, %s" % author), [])
    if len(cands) > 1:
        cands = [c for c in cands if c[2]] or cands
    if len(cands) != 1:
        return None, None
    return cands[0][0], cands[0][1]


def load_works(path):
    """title key -> [(min year, the author field and categories, the opening (the case kept: names), title)]"""
    res = collections.defaultdict(list)
    for line in open(path, encoding="utf-8"):
        w = json.loads(line)
        ys = w.get("written") or w.get("years") or w.get("published") or []
        ys = [y for y in ys if 800 <= y <= NOW]
        if not ys:
            continue
        who = " ".join([w.get("author", "")] + w["authors_cat"]).replace("ё", "е")
        opening = w["opening"].replace("ё", "е")
        for t in [w["title"]] + w["redirects"]:
            k = title_key(t)
            if k:
                res[k].append((min(ys), who, opening, w["title"]))
    return res


MIN_SAMPLE = 8       # the sampled shingles for the Jaccard similarity (else the bottom-k sketches)
MIN_CONTAINED = 3    # ... for the containment of a small book (all of them must be in the bigger one)


def similarity(a, b):
    """(Jaccard, the containment of a in b, the containment of b in a)"""
    sa, sb = a["sample"], b["sample"]
    i = len(sa & sb)
    ca = i / len(sa) if len(sa) >= MIN_CONTAINED else 0.0
    cb = i / len(sb) if len(sb) >= MIN_CONTAINED else 0.0
    if len(sa) >= MIN_SAMPLE and len(sb) >= MIN_SAMPLE:
        return i / len(sa | sb), ca, cb
    # small texts: the bottom-k sketches
    ba, bb = set(a["bottom"]), set(b["bottom"])
    k = min(len(ba), len(bb), 64)
    if k < 8:
        return 0.0, ca, cb
    union = sorted(ba | bb)[:k]
    i = sum(1 for h in union if h in ba and h in bb)
    return i / k, ca, cb


def candidate_pairs(meta, max_df):
    index = collections.defaultdict(list)
    for bid, d in meta.items():
        for h in d["sample"]:
            index[h].append(bid)
        if len(d["sample"]) < MIN_SAMPLE:
            for h in d["bottom"][:16]:
                index[("b", h)].append(bid)
    pairs = collections.Counter()
    skipped = 0
    for lst in index.values():
        if len(lst) < 2:
            continue
        if len(lst) > max_df:
            skipped += 1
            continue
        lst.sort()
        for i in range(len(lst)):
            for j in range(i + 1, len(lst)):
                pairs[lst[i], lst[j]] += 1
    print("%d shingle hashes, %d too frequent; %d candidate pairs" % (len(index), skipped, len(pairs)), file=sys.stderr)
    return pairs


class UnionFind:
    def __init__(self):
        self.p = {}

    def find(self, x):
        p = self.p
        p.setdefault(x, x)
        while p[x] != x:
            p[x] = p[p[x]]
            x = p[x]
        return x

    def union(self, a, b):
        a, b = self.find(a), self.find(b)
        if a != b:
            self.p[max(a, b)] = min(a, b)


# fantlab.ru work types: never the year of the book (reviews, comics, magazines...), or only for a small book
FANTLAB_NEVER = {"review", "interview", "comix", "manga", "graphicnovel", "magazine", "newspaper", "antology",
                 "anthology series", "bibliography", "bibliography article", "artbook", "excerpt", "encyclopedy"}
FANTLAB_SMALL = {"shortstory", "microstory", "short", "poem", "sketch", "article", "essay", "piece", "reportage"}
FANTLAB_SMALL_WORDS = 30000


# the order of the sources of the year (after wiki, before pub); in a tier the earliest year
YEAR_TIERS = [("fantlab",), ("date", "src_date", "title"), ("text",), ("file",)]


def load_word_hits(table, hits):
    """BookId -> [(year of the word, pattern, count)]: the words of word_years.tsv (not of kind ref) in the main
    text of the books (word_years.py scan; not in the footnotes)"""
    import word_years
    word_years.init(table)
    info = {n: (y, kind) for n, _, y, kind in word_years.TABLE}
    res = {}
    for r in csv.DictReader(open(hits, encoding="utf-8"), delimiter="\t"):
        c = collections.Counter()
        for x in r["main"].split(","):
            if x:
                w, k = x.rsplit(":", 1)
                n = word_years.pattern_of(w)
                if n and info[n][1] != "ref":
                    c[n] += int(k)
        if c:
            res[int(r["BookId"])] = [(info[n][0], n, k) for n, k in c.items()]
    print("%d books with the words of %s" % (len(res), table), file=sys.stderr)
    return res


def load_fantlab(path):
    """the query (fantlab_years.query_of) -> the matches of fantlab_years.py"""
    res = {}
    for line in open(path, encoding="utf-8"):
        try:
            d = json.loads(line)
        except ValueError:
            continue
        res[d["q"]] = d["matches"]
    return res


def fantlab_years(fantlab, info, d):
    """the years of the works of fantlab.ru with the title of the book, an author's surname, a fitting type"""
    q = fantlab_query(info["title"])
    lasts = [a[0].lower().replace("ё", "е") for a in info["authors"] if len(a[0]) > 2]
    tk = title_key(q)
    res = []
    for m in fantlab.get(q, []):
        y = m.get("year")
        if not y or m.get("type") in FANTLAB_NEVER:
            continue
        if m.get("type") in FANTLAB_SMALL and d.get("words", 0) > FANTLAB_SMALL_WORDS:
            continue
        who = ((m.get("authors") or "") + " " + (m.get("authors_orig") or "")).lower().replace("ё", "е")
        if not any(l in who for l in lasts):
            continue
        titles = [m.get("rusname") or "", m.get("name") or ""] + re.split(r"[;/]", m.get("altname") or "")
        if any(title_key(t) == tk for t in titles if t.strip()):
            res.append(int(y))
    return res


def words_year(words):
    """the year Y of the latest words of word_years.tsv [(year, pattern, count)] such that the words of the year Y
    or later are >= WORD_MIN_PATTERNS different ones or >= WORD_MIN_COUNT times; None"""
    patterns, n = set(), 0
    for y, p, c in sorted(words, reverse=True):
        patterns.add(p)
        n += c
        if len(patterns) >= WORD_MIN_PATTERNS or n >= WORD_MIN_COUNT:
            return y
    return None


def book_years(d, info, persons, fantlab=None, words=(), word_margin=5):
    """[(year, source)] the plausible creation years of one copy, the bounds, the edition year;
    words: the words of word_years.tsv in the main text [(year of the word, pattern, count)]"""
    lives = [author_life(persons, a) for a in info["authors"]] if persons else []
    # the co-authors without an article are often illustrators or compilers: only the known ones count
    known = [x for x in lives if x[0] or x[1]]
    births = [b for b, _ in known if b]
    deaths = [x for _, x in known if x]
    lo = min(births) + 12 if births else 1000
    hi = life_hi = max(deaths) if deaths and len(deaths) == len(known) else NOW
    doc = fb2_year(d.get("doc_date"))
    pub = year_of(d.get("pub_year"))
    for ub in (doc, pub):
        if ub and lo <= ub < hi:
            hi = ub
    res = []
    date = d.get("date") or ""
    y = fb2_year(date)
    self_published = not (d.get("publisher") or d.get("isbn") or pub)
    if y and (date.split()[:1] != (d.get("doc_date") or "").split()[:1] or self_published):
        res.append((y, "date"))
    y = year_of(d.get("src_date"))
    if y:
        res.append((y, "src_date"))
    for t in (info["title"], d.get("title") or ""):
        m = TITLE_YEAR.search(t)
        if m and not PERIOD.search(t):
            res.append((int(m.group(1) or m.group(2)), "title"))
    # the dates of poems and chapters; the years at the end of the text, only for the authors with known
    # lifetimes (else a year of the plot or of a modern edition could be taken)
    res += [(y, "text") for y in d.get("body_dates", [])]
    if births:
        res += [(y, "text") for y in d.get("end_years", [])]
    if fantlab:
        res += [(y, "fantlab") for y in fantlab_years(fantlab, info, d)]
    # self-published (no publisher, ISBN, edition year), not translated, no author in ruwiki: the year of the fb2
    # file is about the year of writing (author.today and the like; within 2 years of fantlab or ruwiki for 81%
    # of such books, for 14% if an author was born before 1960: old books scanned later); before 2000 the dates
    # of the files are wrong
    if self_published and not known and doc and doc >= 2000 and not (d.get("src_lang") or d.get("src_title")):
        res.append((doc, "file"))
    # the sources but wiki and fantlab (checked by the title and the author) are not trusted for an early year
    # of an unknown author or before the words of word_years.tsv in the text; not for a translation (a modern
    # translation of an old work has modern words); if all the authors are in ruwiki and dead, not the words after
    # the death (a comment or a foreword: Пушкин, Гончаров); the comments of the words before the death take
    # the year of some collections (Ленин, Том 17 of 1909 with колхоз): rather no year than a wrong one
    floor = lo if births else UNKNOWN_FLOOR
    # (not the books with translators: the magazines and the anthologies have translations among their texts)
    translated = d.get("src_lang") not in (None, "", "ru") or d.get("src_title") or d.get("src_authors")
    limit = max(x[1] for x in lives) if lives and all(x[1] for x in lives) else NOW
    if words and not translated:
        wy = words_year([w for w in words if w[0] <= limit])
        if wy:
            floor = max(floor, wy - word_margin)
    res = [(y, s) for y, s in res if lo <= y <= hi and (s == "fantlab" or y >= floor)]
    if pub and not floor <= pub <= life_hi:  # an edition after the death of the authors
        pub = None
    return res, lo, hi, pub


def surname_re(last):
    """a surname with a capital letter and the inflection (Чехов: Чехова, Толстой: Толстого, Гоголь: Гоголя),
    not a common word in the article (Русских: "русских писателей"); the last word (де Бальзак: Бальзак), the
    rest in any case (ДиКамилло: Дикамилло)"""
    last = last.replace("ё", "е").split()[-1]
    stem = last[:-1] if len(last) > 4 and last[-1] in "аяйьоеи" else last
    return re.compile(r"(?<!\w)%s(?i:%s)\w{0,3}(?!\w)" % (re.escape(stem[:1].upper()), re.escape(stem[1:])))


def first_name_re(first):
    """the first name of an author in an article (Антон: Антона), None for an initial or no name"""
    w = (first.split() or [""])[0].replace("ё", "е")
    if len(w) < 3 or w.endswith("."):
        return None
    stem = w[:-1] if len(w) > 4 and w[-1] in "аяйьоеи" else w
    return re.compile(r"(?<!\w)%s(?i:%s)" % (re.escape(stem[:1].upper()), re.escape(stem[1:])))


NAME_BEFORE = re.compile(r"(?<!\w)[A-ZА-ЯЁ][\w-]*\.?\s*$")  # a first name or an initial before a surname


def in_opening(last, first, opening):
    """a surname in the opening of an article as a name: after a first name or an initial ("Антона Павловича
    Чехова", "Дж. Р. Р. Толкина"), or with the first name of the author somewhere in it; not "«Русских
    ведомостях»" for the author Алекс Русских"""
    for m in last.finditer(opening):
        if NAME_BEFORE.search(opening[max(0, m.start() - 30):m.start()]):
            return True
        if first is not None and first.search(opening):
            return True
    return False


def wiki_year(works, info, d):
    """the year of a ruwiki work with the title of the book: an author's surname in the author field or the
    categories of the article, or as a name in its opening"""
    names = [(surname_re(a[0]), first_name_re(a[1])) for a in info["authors"]
             if a[0].split() and len(a[0].split()[-1]) > 2]
    for t in (info["title"], d.get("title") or ""):
        for y, who, opening, wt in works.get(title_key(t), []):
            if any(last.search(who) or in_opening(last, first, opening) for last, first in names):
                return y, wt
    return None, None


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("output")
    ap.add_argument("--meta", nargs="+", required=True)
    ap.add_argument("--inpx", required=True)
    ap.add_argument("--rates")
    ap.add_argument("--books")
    ap.add_argument("--exclude", help="drop the books of this list (BookId TAB reason ...; # comments)")
    ap.add_argument("--text-checks", help="text_checks.py: drop the books in the old orthography, Ukrainian...")
    ap.add_argument("--old-share", type=float, default=0.05, help="the share of the words with ѣ, a final ъ")
    ap.add_argument("--ukr-share", type=float, default=0.25, help="the share of the words with і, ї, є, ґ, ў")
    ap.add_argument("--min-words", type=int, default=20, help="drop the books with fewer Cyrillic words")
    ap.add_argument("--unknown-share", type=float, default=1.0,
                    help="the share of the unknown lower case words (OCR errors); 1: no check")
    ap.add_argument("--word-years", help="word_years.tsv: the words not in the texts before a year")
    ap.add_argument("--word-hits", help="word_years.py scan: the words of --word-years in the books")
    ap.add_argument("--word-margin", type=int, default=5,
                    help="the earliest year of a book: the year of its words (--word-years) - so many years")
    ap.add_argument("--persons")
    ap.add_argument("--works")
    ap.add_argument("--fantlab", help="the cache of fantlab_years.py")
    ap.add_argument("--jaccard", type=float, default=0.4)
    ap.add_argument("--mutual", type=float, default=0.6,
                    help="duplicates: each text is in the other one at least so much")
    ap.add_argument("--small-jaccard", type=float, default=0.5,
                    help="duplicates among the small books (too few sampled shingles for the containment)")
    ap.add_argument("--contained", type=float, default=0.8)
    ap.add_argument("--cover", type=float, default=0.85,
                    help="drop a book covered so much by the books inside it (a collection of separate books)")
    ap.add_argument("--keep-contained", dest="drop_contained", action="store_false",
                    help="do not drop the books contained in bigger ones")
    ap.add_argument("--max-df", type=int, default=50, help="skip the shingle hashes of more books (boilerplate)")
    ap.add_argument("--kept", help="write the kept books with their years here")
    ap.add_argument("--pairs", help="write the similar pairs here (for checking the thresholds)")
    a = ap.parse_args()

    books = None
    if a.books:
        books = {int(l.split("\t")[1].split(".")[0]) for l in open(a.books, encoding="utf-8")}
    meta = load_meta(a.meta, books)
    print("%d books" % len(meta), file=sys.stderr)
    inpx = load_inpx(a.inpx, set(meta))
    old_books = {}  # BookId -> (status, meta): the books in the old orthography or excluded by hand,
    # they are not kept and not in the groups of duplicates
    if a.exclude:
        for line in open(a.exclude, encoding="utf-8"):
            f = line.split("\t")
            if not line.startswith("#") and f[0].strip().isdigit() and int(f[0]) in meta:
                old_books[int(f[0])] = ("excluded", meta.pop(int(f[0])))
        print("%d books excluded by hand" % len(old_books), file=sys.stderr)
    if a.text_checks:
        for r in csv.DictReader(open(a.text_checks, encoding="utf-8"), delimiter="\t"):
            b = int(r["BookId"])
            if b not in meta:
                continue
            if float(r["words"]) < a.min_words:
                old_books[b] = ("empty", meta.pop(b))
                continue
            for status, col, limit in (("old", "old", a.old_share), ("ukr_bel", "ukr_bel", a.ukr_share),
                                       ("ocr", "unknown", a.unknown_share)):
                if float(r[col]) >= limit:
                    old_books[b] = (status, meta.pop(b))
                    break
        c = collections.Counter(x[0] for x in old_books.values())
        print("dropped by the text checks: %s" % dict(c), file=sys.stderr)
    for bid, d in meta.items():
        inpx.setdefault(bid, {"authors": [tuple((x.split(" ", 1) + [""])[:2]) for x in d.get("authors", [])],
                              "title": d.get("title", ""), "series": "", "genre": ""})
    rates = {}
    if a.rates and a.rates.endswith(".sql.gz"):
        import select_books
        rates = select_books.rate_counts(a.rates)
    elif a.rates:
        for line in open(a.rates):
            k, v = line.split()
            rates[int(k)] = int(v)
    persons = {}
    if a.persons:
        keys = {name_key("%s, %s" % x) for i in inpx.values() for x in i["authors"]}
        persons = load_persons(a.persons, keys)
        print("%d of %d authors in ruwiki" % (len(persons), len(keys)), file=sys.stderr)
    works = load_works(a.works) if a.works else {}
    fantlab = load_fantlab(a.fantlab) if a.fantlab else {}
    book_words = load_word_hits(a.word_years, a.word_hits) if a.word_years and a.word_hits else {}

    pairs = candidate_pairs(meta, a.max_df)
    uf = UnionFind()
    containers = collections.defaultdict(list)  # small BookId -> [(containment, big BookId)]
    parts_of = collections.defaultdict(list)    # big BookId -> [small BookId]
    sims = {}
    pf = open(a.pairs, "w", encoding="utf-8") if a.pairs else None
    for (x, y), n in pairs.items():
        if n < 2 and (len(meta[x]["sample"]) >= MIN_SAMPLE and len(meta[y]["sample"]) >= MIN_SAMPLE):
            continue
        j, cx, cy = similarity(meta[x], meta[y])
        if pf and (j >= 0.1 or max(cx, cy) >= 0.3):
            pf.write("%d\t%d\t%.3f\t%.3f\t%.3f\t%d\t%d\t%s\t%s\n" % (
                x, y, j, cx, cy, meta[x]["words"], meta[y]["words"], inpx[x]["title"], inpx[y]["title"]))
        small, big, c, cb = (x, y, cx, cy) if meta[x]["words"] < meta[y]["words"] else (y, x, cy, cx)
        sampled = len(meta[x]["sample"]) >= MIN_SAMPLE and len(meta[y]["sample"]) >= MIN_SAMPLE
        if sampled and j >= a.jaccard and min(c, cb) >= a.mutual:
            same = True  # the same text, maybe another edition or a revision
        elif c >= a.contained and cb < a.mutual and len(meta[small]["sample"]) >= MIN_CONTAINED:
            containers[small].append((c, big))
            parts_of[big].append(small)
            continue
        else:
            same = not sampled and j >= a.small_jaccard
        if same:
            uf.union(x, y)
            sims[x] = max(sims.get(x, 0), j)
            sims[y] = max(sims.get(y, 0), j)
    if pf:
        pf.close()

    groups = collections.defaultdict(list)
    for bid in meta:
        groups[uf.find(bid)].append(bid)
    keep = {}
    for g in groups.values():
        best = max(g, key=lambda b: (rates.get(b, 0), meta[b]["words"]))
        for b in g:
            keep[b] = best

    # a collection (an omnibus, an anthology) covered by the separate books is dropped, the books with their own
    # titles, authors and years are kept; else the books inside a kept bigger book are dropped
    covered = {}
    for big, smalls in parts_of.items():
        u = set().union(*(meta[x]["sample"] for x in smalls))
        sb = meta[big]["sample"]
        if sb and len(sb & u) / len(sb) >= a.cover:
            covered[big] = max(smalls, key=lambda x: meta[x]["words"])

    def alive(b):
        return keep[b] == b and b not in covered

    stats = collections.Counter()
    kept_out = open(a.kept, "w", encoding="utf-8") if a.kept else None
    with open(a.output, "w", encoding="utf-8") as out:
        out.write("BookId\tarchive\tstatus\tkept\tsimilarity\tyear\tyear_source\told_date\tauthors\ttitle\n")
        for root, g in sorted(groups.items()):
            cands, los, his, pubs, wiki = [], [], [], [], None
            # the words of the scanned copies (word_years.py scans the kept ones) count for all the copies
            words = [w for b in g for w in book_words.get(b, [])]
            for b in g:
                c, lo, hi, pub = book_years(meta[b], inpx[b], persons, fantlab, words, a.word_margin)
                cands += c
                los.append(lo)
                his.append(hi)
                if pub:
                    pubs.append(pub)
                if works and wiki is None:
                    wy, wt = wiki_year(works, inpx[b], meta[b])
                    if wy and (lo <= wy <= max(his) + 30):
                        wiki = (wy, "wiki")
            lo = max(los)
            tiers = [[c for c in cands if c[1] in tier] for tier in YEAR_TIERS]
            tiers = [t for t in tiers if t]
            if wiki:
                year = wiki
            elif tiers:
                year = min(tiers[0])
            else:
                pubs = [p for p in pubs if p >= lo]
                year = (min(pubs), "pub") if pubs else (0, "")
            for b in sorted(g):
                d = meta[b]
                status = "keep" if keep[b] == b else "dup"
                kept = keep[b]
                sim = sims.get(b, 0) if len(g) > 1 else 0
                if status == "keep" and b in covered:
                    status, kept = "parts", covered[b]
                elif status == "keep" and a.drop_contained:
                    alive_containers = [x for x in containers.get(b, []) if alive(x[1])]
                    if alive_containers:
                        sim, kept = max(alive_containers)
                        status = "in"
                stats[status] += 1
                if kept_out and status == "keep":
                    kept_out.write("%s.zip\t%d.fb2\t%d\n" % (d["arc"], b, year[0]))
                stats["year:" + (year[1] or "none")] += 1
                old = year_of(d.get("date")) or year_of(d.get("pub_year")) or year_of(d.get("src_date")) or 0
                out.write("%d\t%s\t%s\t%d\t%.2f\t%d\t%s\t%d\t%s\t%s\n" % (
                    b, d["arc"], status, kept, sim, year[0], year[1], old,
                    "; ".join(" ".join(x).strip() for x in inpx[b]["authors"]), inpx[b]["title"]))
        for b, (status, d) in sorted(old_books.items()):
            stats[status] += 1
            out.write("%d\t%s\t%s\t0\t0\t0\t\t0\t%s\t%s\n" % (
                b, d["arc"], status, "; ".join(" ".join(x).strip() for x in inpx[b]["authors"]), inpx[b]["title"]))
    if kept_out:
        kept_out.close()
    for k, v in sorted(stats.items()):
        print("%s\t%d" % (k, v), file=sys.stderr)


if __name__ == "__main__":
    main()
