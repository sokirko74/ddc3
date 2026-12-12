#!/usr/bin/env python3
"""Convert FictionBook (fb2, fb2.gz) files into the TEI.2-like xml that ddc indexes
(the format of the Moshkov library xml, see create_xml.pl), in UTF-8.

    fb2tei.py INPUT OUTPUT [-j N] [--gzip]

INPUT is an .fb2/.fb2.gz file or a directory (searched recursively); OUTPUT is
the xml file or the output directory, where the input tree is mirrored
(Sorted_Books/2005/100196.fb2.gz -> OUTPUT/2005/100196.xml).
With --gzip the output is x.xml.gz (ddc_index reads .gz corpus files).
With --drop-paragraphs TSV (flibusta/boilerplate.py: the first column is paragraph_key) the paragraphs of the
list (the notices of publishers and pirate channels repeated in many books) are left out.
With --years TSV (archive TAB BookId.fb2 TAB year: the kept books of flibusta/find_duplicates.py) only the
books of the list are converted with the year of the list (<date id="first">YEAR-00-00</date>; 0: unknown,
0000-00-00) instead of the date of the fb2.
With --drop-editorial the sections (any depth) and the bodies with the titles of an editorial apparatus are
left out, if together they have less than a half of the words of the book (else it is a book of comments):
Примечания, Комментарии, От издательства / редакции / редактора / составителя / переводчика, Предисловие
переводчика / редактора / к русскому изданию, Об авторе, Выходные данные, Указатель имен,
Библиография, Литература, Иллюстрации, Содержание... (EDITORIAL; not "Примечание автора", not a bare
"Предисловие" or "Послесловие": often the author's). In the books of 1900-1995 such sections have 5 times more
words of word_years.tsv later than the book (интернет, комсомол...) than the rest of the text.
With --drop-old-notes N the footnote bodies (<body name="notes|comments|footnotes">) of a book older than its
edition by more than N years (the year of --years, the edition: publish-info/year, else document-info/date)
are left out: the comments of the editors of a reprint; the notes of the books of their time are kept.
Existing output files are skipped, so an interrupted run can be restarted.
Files that cannot be parsed are listed in OUTPUT/fb2tei.errors.
"""

import argparse
import gzip
import hashlib
import html.entities
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from multiprocessing import Pool
from xml.sax.saxutils import escape

INDENT = "     "
NOTES_SEPARATOR = "------------"
INVALID_XML_CHARS = re.compile("[\x00-\x08\x0b\x0c\x0e-\x1f￾￿]")
SPACES = re.compile(r"\s+")
ENTITY = re.compile(r"&([A-Za-z][A-Za-z0-9]*);")
XML_DECL = re.compile(r"^\s*<\?xml[^>]*\?>")
ENCODING_DECL = re.compile(rb"""^\s*<\?xml[^>]*encoding\s*=\s*["']([^"']+)["']""")
XML_ENTITIES = {"amp", "lt", "gt", "quot", "apos"}


def local(tag):
    return tag.rsplit("}", 1)[-1] if isinstance(tag, str) else ""


def strip_namespaces(root):
    for el in root.iter():
        el.tag = local(el.tag)
        for k in list(el.attrib):
            if "}" in k:
                el.attrib[local(k)] = el.attrib.pop(k)


def replace_entity(m):
    name = m.group(1)
    if name in XML_ENTITIES:
        return m.group(0)
    ch = html.entities.name2codepoint.get(name)
    return chr(ch) if ch else " "


def parse(data):
    try:
        return ET.fromstring(data)
    except ET.ParseError:
        pass
    # second attempt: decode by hand, drop control chars and html entities
    m = ENCODING_DECL.match(data[:200])
    enc = m.group(1).decode("ascii", "replace") if m else "utf-8"
    try:
        text = data.decode(enc, "replace")
    except LookupError:
        text = data.decode("utf-8", "replace")
    text = XML_DECL.sub("", text, count=1)
    text = INVALID_XML_CHARS.sub("", text)
    text = ENTITY.sub(replace_entity, text)
    return ET.fromstring(text)


# a stress mark "´" read as cp1251 is "ґ" (Цветаева: "чтоґ", "воґроны"): after a vowel or alone it is dropped
STRESS_AS_GHE = re.compile(r"(?<=[аеёиоуыэюяАЕЁИОУЫЭЮЯ])ґ|(?<!\w)ґ(?!\w)")


def norm(s):
    return SPACES.sub(" ", STRESS_AS_GHE.sub("", INVALID_XML_CHARS.sub("", s))).strip()


def inline_text(el):
    """Text of a paragraph-like element with all inline markup removed."""
    return norm("".join(el.itertext()))


def paragraph_key(text):
    """The key of a paragraph for --drop-paragraphs: md5 of its lower case words (16 hex digits)."""
    words = re.findall(r"\w+", text.lower().replace("ё", "е"))
    return hashlib.md5(" ".join(words).encode("utf-8")).hexdigest()[:16]


DROP = set()  # --drop-paragraphs: the keys of the paragraphs left out (loaded in every worker)


# the titles of an editorial apparatus (lower case, ё -> е, only letters, digits and single spaces; an optional
# number before): --drop-editorial. The first ones may go on ("Комментарии к роману"), the ambiguous ones are
# whole titles ("Литература", not "Литература и революция"; "Содержание", not "Содержание и форма")
EDITORIAL = re.compile(
    r"^(?:[ivxlc\d]+ )?(?:"
    r"(?:комментари\w*|примечани(?!\w* автора)\w*|от издател\w*|от издательств\w*|от редакци\w*|"
    r"от редактор\w*|от составител\w*|от переводчик\w*|"
    r"предисловие (?:переводчика|редактора|редакции|составителя|издателя|к русскому изданию)|"
    r"(?:коротко )?об автор\w*|сведения об автор\w*|выходные данные|"
    r"список (?:сокращений|литературы|иллюстраций|источников)|указатель (?:имен|собственных|литературы)\w*|"
    r"библиографи\w*|использованн\w* литератур\w*|историческая справка|хроника жизни|летопись жизни|"
    r"основные даты|даты жизни)(?: .*)?"
    r"|info|литература|источники|источники и литература|литература и источники|указатель|указатели|"
    r"вклейка|вклейки|иллюстрации|фотографии|содержание|оглавление|глоссарий|словарь|"
    r"словарь (?:\w+ )?терминов|словарь имен|благодарности|благодарность)$")
DROP_EDITORIAL = False
NOTE_BODIES = ("notes", "comments", "footnotes")


def title_key(el):
    """the normalized title of a section or a body (EDITORIAL)"""
    t = el.find("title")
    if t is None:
        return ""
    s = " ".join(inline_text(p) for p in t.findall("p")).lower().replace("ё", "е")
    return " ".join(re.sub(r"[^а-яa-z0-9 ]+", " ", s).split())


BOOK_WORDS = 0    # the words of the main bodies of the book being converted (editorial)
WORD_RE = re.compile(r"\w+")


def words_of(el):
    return len(WORD_RE.findall(" ".join(el.itertext())))


def editorial(el):
    """a section or a body of an editorial apparatus by the title; none in a book where they have the most of
    the words (BOOK_WORDS = 0): a section with the whole text ("Комментарий к Федеральному закону...",
    "Содержание" around the chapters), a book of comments (Адамович, "Комментарии")"""
    return (DROP_EDITORIAL and bool(EDITORIAL.match(title_key(el)))
            and words_of(el) * 2 < BOOK_WORDS)


def editorial_words(el):
    """the words of the outermost editorial sections in el"""
    if el.tag == "section" and EDITORIAL.match(title_key(el)):
        return words_of(el)
    return sum(editorial_words(c) for c in el if c.tag == "section" or c.tag == "body")


def init_worker(drop_paragraphs, drop_editorial, old_notes):
    """the options in a worker (Python 3.14: forkserver, the globals of the parent are not inherited)"""
    global DROP_EDITORIAL, OLD_NOTES
    load_drop(drop_paragraphs)
    DROP_EDITORIAL = drop_editorial
    OLD_NOTES = old_notes


def load_drop(path):
    global DROP
    if path:
        with open(path, encoding="utf-8") as f:
            DROP = {line.split("\t", 1)[0] for line in f if line.strip() and not line.startswith("#")}


class Writer:
    def __init__(self):
        self.lines = []

    def blank(self):
        if self.lines and self.lines[-1] != "":
            self.lines.append("")

    def line(self, s, indent=INDENT):
        if s:
            self.lines.append(indent + s)

    def block(self, el):
        tag = el.tag
        if tag in ("p", "subtitle", "text-author"):
            s = inline_text(el)
            if not (DROP and paragraph_key(s) in DROP):
                self.line(s)
        elif tag == "v":
            self.line(inline_text(el), indent="")
        elif tag == "empty-line":
            self.blank()
        elif tag == "title":
            self.blank()
            for c in el:
                if c.tag == "p":
                    self.line(inline_text(c), indent="        ")
            self.blank()
        elif tag in ("poem", "stanza"):
            self.blank()
            for c in el:
                self.block(c)
            self.blank()
        elif tag == "table":
            for tr in el.iter("tr"):
                self.line(" | ".join(inline_text(td) for td in tr))
        elif tag in ("image", "binary"):
            pass
        else:  # section, epigraph, cite, annotation, date and unknown containers
            if tag == "date":
                self.line(inline_text(el))
                return
            if tag == "section" and editorial(el):
                return
            if tag in ("section", "epigraph", "cite"):
                self.blank()
            for c in el:
                self.block(c)

    def text(self):
        while self.lines and self.lines[-1] == "":
            self.lines.pop()
        return "\n".join(self.lines)


def person_name(el):
    parts = [norm(el.findtext(t) or "") for t in ("first-name", "middle-name", "last-name")]
    name = " ".join(p for p in parts if p)
    return name or norm(el.findtext("nickname") or "")


# YYYY[-MM[-DD]]; in "1984-1987" the month is not "19": the month and the day are not followed by a digit
DATE_RE = re.compile(r"(?<!\d)(\d{4})(?!\d)(?:-(\d{1,2})(?!\d)(?:-(\d{1,2})(?!\d))?)?")


def get_date(root):
    for path in ("description/title-info/date", "description/publish-info/year",
                 "description/src-title-info/date"):
        el = root.find(path)
        if el is None:
            continue
        for s in (el.get("value"), el.text):
            m = DATE_RE.search(s or "")
            if m and 1000 <= int(m.group(1)) <= 2100:
                month, day = int(m.group(2) or 0), int(m.group(3) or 0)
                if not 1 <= month <= 12:
                    month = day = 0
                elif not 1 <= day <= 31:
                    day = 0
                return "%s-%02d-%02d" % (m.group(1), month, day)
    return "0000-00-00"


YEARS = {}  # --years: file name -> year (filled in main, the workers get the years in the jobs)


def edition_year(root):
    """publish-info/year, else the year of document-info/date (the fb2 file)"""
    for path in ("description/publish-info/year", "description/document-info/date"):
        el = root.find(path)
        if el is not None:
            for s in (el.text, el.get("value")):
                m = DATE_RE.search(s or "")
                if m and 1500 <= int(m.group(1)) <= 2100:
                    return int(m.group(1))
    return None


OLD_NOTES = None  # --drop-old-notes: the years between the book and its edition


def convert(root, year=None):
    strip_namespaces(root)
    ti = root.find("description/title-info")
    if ti is None:
        ti = ET.Element("title-info")
    authors = [a for a in (person_name(x) for x in ti.findall("author")) if a]
    author = ", ".join(authors)
    title = norm(ti.findtext("book-title") or "")
    bibl = ". ".join(s for s in (author, title) if s)

    global BOOK_WORDS
    if DROP_EDITORIAL:
        bodies = [b for b in root.findall("body") if b.get("name") not in NOTE_BODIES]
        BOOK_WORDS = sum(words_of(b) for b in bodies)
        drop = sum(words_of(b) if i and EDITORIAL.match(title_key(b)) else editorial_words(b)
                   for i, b in enumerate(bodies))
        if drop * 2 >= BOOK_WORDS:
            BOOK_WORDS = 0
    main, notes = Writer(), Writer()
    edition = edition_year(root) if OLD_NOTES is not None and year else None
    drop_notes = edition is not None and edition - year > OLD_NOTES
    for i, body in enumerate(root.findall("body")):
        if body.get("name") in NOTE_BODIES:
            if not drop_notes:
                notes.block(body)
        elif i == 0 or not editorial(body):  # the title of the first body is the title of the book
            main.block(body)
    text = main.text()
    notes_text = notes.text()
    if notes_text:
        text += "\n\n" + NOTES_SEPARATOR + "\n" + notes_text + "\n" + NOTES_SEPARATOR

    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<TEI.2><teiHeader><fileDesc><sourceDesc id="orig"><bibl>%s</bibl>\n'
            '<date id="first">%s</date>\n'
            '<author>%s</author>\n'
            '</sourceDesc></fileDesc></teiHeader>\n'
            '<text><body>\n%s\n</body></text></TEI.2>\n'
            % (escape(bibl), "%04d-00-00" % year if year is not None else get_date(root), escape(author), escape(text)))


def read_input(path):
    if path.endswith(".gz"):
        with gzip.open(path, "rb") as f:
            return f.read()
    with open(path, "rb") as f:
        return f.read()


def output_name(path, in_root, out_root, compress):
    rel = os.path.relpath(path, in_root)
    for ext in (".fb2.gz", ".fb2"):
        if rel.endswith(ext):
            rel = rel[: -len(ext)]
            break
    return os.path.join(out_root, rel + (".xml.gz" if compress else ".xml"))


def process(job):
    src, dst, year = job
    try:
        xml = convert(parse(read_input(src)), year)
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        tmp = dst + ".tmp"
        data = xml.encode("utf-8")
        if dst.endswith(".gz"):
            data = gzip.compress(data, compresslevel=6, mtime=0)
        with open(tmp, "wb") as f:
            f.write(data)
        os.replace(tmp, dst)
        return src, None
    except Exception as e:  # noqa: BLE001 -- one bad book must not stop the run
        return src, "%s: %s" % (type(e).__name__, e)


def book_name(path):
    n = os.path.basename(path)
    for ext in (".fb2.gz", ".fb2"):
        if n.endswith(ext):
            return n[: -len(ext)]
    return n


def find_inputs(in_root):
    for dirpath, dirnames, filenames in os.walk(in_root):
        dirnames.sort()
        for fn in sorted(filenames):
            if fn.endswith(".fb2") or fn.endswith(".fb2.gz"):
                yield os.path.join(dirpath, fn)


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("input")
    ap.add_argument("output")
    ap.add_argument("-j", "--jobs", type=int, default=os.cpu_count())
    ap.add_argument("--gzip", action="store_true", help="write gzip-compressed x.xml.gz")
    ap.add_argument("--drop-paragraphs", help="leave out the paragraphs of this list (boilerplate.py)")
    ap.add_argument("--years", help="convert only the books of this list (archive, BookId.fb2, year), with these years")
    ap.add_argument("--drop-editorial", action="store_true",
                    help="leave out the sections of an editorial apparatus (EDITORIAL: Примечания, Комментарии...)")
    ap.add_argument("--drop-old-notes", type=int, metavar="N",
                    help="leave out the footnotes of a book older than its edition by > N years (needs --years)")
    args = ap.parse_args()
    if args.years:
        with open(args.years, encoding="utf-8") as f:
            for line in f:
                p = line.rstrip("\n").split("\t")
                if len(p) >= 3 and p[2].isdigit():
                    YEARS[book_name(p[1])] = int(p[2])

    settings = (args.drop_paragraphs, args.drop_editorial, args.drop_old_notes)
    init_worker(*settings)
    if os.path.isfile(args.input):
        src, err = process((args.input, args.output, YEARS.get(book_name(args.input))))
        if err:
            sys.exit("%s: %s" % (src, err))
        return

    jobs = [(s, d, YEARS.get(book_name(s))) for s in find_inputs(args.input)
            if not args.years or book_name(s) in YEARS
            for d in [output_name(s, args.input, args.output, args.gzip)] if not os.path.exists(d)]
    print("%d files to convert" % len(jobs), file=sys.stderr)
    os.makedirs(args.output, exist_ok=True)
    errors = 0
    start = time.time()
    with Pool(args.jobs, initializer=init_worker, initargs=settings) as pool, \
            open(os.path.join(args.output, "fb2tei.errors"), "a", encoding="utf-8") as errf:
        for i, (src, err) in enumerate(pool.imap_unordered(process, jobs, chunksize=16), 1):
            if err:
                errors += 1
                errf.write("%s\t%s\n" % (src, err))
                errf.flush()
            if i % 1000 == 0 or i == len(jobs):
                el = time.time() - start
                print("%d/%d done, %d errors, %.0f s, eta %.0f s"
                      % (i, len(jobs), errors, el, el / i * (len(jobs) - i)), file=sys.stderr)


if __name__ == "__main__":
    main()
