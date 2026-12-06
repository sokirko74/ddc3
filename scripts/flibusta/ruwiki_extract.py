#!/usr/bin/env python3
"""The persons and the literary works of the Russian Wikipedia: the input of select_ruwiki_authors.py and
find_duplicates.py.

    ruwiki_extract.py CIRRUS_CONTENT.json.gz PERSONS.jsonl WORKS.jsonl

PERSONS.jsonl: the articles of the category "Персоналии по алфавиту": title, redirects, categories.

WORKS.jsonl: an article is a work if it has a category "<genre> <year> года" (Романы 1866 года, Повести 1836 года,
Пьесы 1904 года, Литературные произведения 1840 года...) or the infobox "Литературное произведение".
Fields: title, redirects, years (from the categories), written / published (the infobox fields
"Дата написания", "Дата первой публикации"), author (the infobox field, the wiki markup removed),
authors_cat (the categories "Произведения <author>", "Романы <author>"...), opening (the first 300 chars).
"""
import gzip
import json
import re
import sys

GENRE = (r"(Романы|Повести|Рассказы|Пьесы|Поэмы|Стихотворения|Сказки|Литературные произведения|Произведения|"
         r"Книги|Очерки|Эссе|Новеллы|Басни|Комедии|Трагедии|Драмы|Мемуары|Сборники рассказов|Сборники стихов|"
         r"Фантастические романы|Фантастические повести|Фантастические рассказы|Детективные романы|"
         r"Исторические романы|Романы-антиутопии|Литература|Поэтические сборники|Публицистика|Циклы произведений)")
CAT_YEAR = re.compile(r"^" + GENRE + r"(?: [^\d]+)? (\d{3,4}) года$")
CAT_AUTHOR = re.compile(r"^(?:Произведения|Романы|Повести|Рассказы|Пьесы|Поэмы|Стихотворения|Сказки|Книги|Очерки|"
                        r"Сочинения|Литературные произведения) (?!по |на |\d)(.+)$")
FIELD = re.compile(r"(?i)\|\s*(Автор|Дата написания|Дата первой публикации|Год написания|Год издания|"
                   r"Дата выхода|Год первой публикации)\s*=\s*([^|\n}]*(?:\[\[[^\]]*\]\][^|\n}]*)*)")
YEAR = re.compile(r"(?<!\d)(\d{3,4})(?!\d)")
LINK = re.compile(r"\[\[(?:[^|\]]*\|)?([^\]]*)\]\]")
MARKUP = re.compile(r"\{\{[^}]*\}\}|<[^>]*>|'''?")
NEEDLE = ("года", "Литературное произведение", "Персоналии по алфавиту")


def clean(s):
    return re.sub(r"\s+", " ", MARKUP.sub(" ", LINK.sub(r"\1", s))).strip()


def years(s):
    return [int(y) for y in YEAR.findall(s) if 800 <= int(y) <= 2030]


def main():
    src, persons, works = sys.argv[1:4]
    needles = [json.dumps(n)[1:-1].encode() for n in NEEDLE]
    needles[0] += b'"'  # the end of a category "... года"
    n = np = 0
    with gzip.open(src, "rb") as f, open(persons, "w", encoding="utf-8") as pout, \
            open(works, "w", encoding="utf-8") as out:
        for line in f:
            if not any(x in line for x in needles):
                continue
            d = json.loads(line)
            if d.get("namespace") not in (0, "0"):
                continue
            cats = d.get("category") or []
            redirects = [r["title"] for r in d.get("redirect") or [] if r.get("namespace") in (0, "0")]
            if "Персоналии по алфавиту" in cats:
                pout.write(json.dumps({"title": d["title"], "redirects": redirects, "categories": cats},
                                      ensure_ascii=False) + "\n")
                np += 1
                continue
            ys = sorted({int(m.group(2)) for c in cats for m in [CAT_YEAR.match(c)] if m})
            infobox = "Шаблон:Литературное произведение" in (d.get("template") or [])
            if not ys and not infobox:
                continue
            w = {"title": d["title"], "redirects": redirects,
                 "years": ys, "authors_cat": sorted({m.group(1) for c in cats for m in [CAT_AUTHOR.match(c)] if m}),
                 "opening": (d.get("opening_text") or "")[:300]}
            if infobox:
                for k, v in FIELD.findall(d.get("source_text") or ""):
                    k = k.capitalize()
                    if k == "Автор":
                        w["author"] = clean(v)[:200]
                    elif k in ("Дата написания", "Год написания"):
                        w.setdefault("written", years(clean(v)))
                    else:
                        w.setdefault("published", years(clean(v)))
            out.write(json.dumps(w, ensure_ascii=False) + "\n")
            n += 1
    print(np, "persons,", n, "works", file=sys.stderr)


if __name__ == "__main__":
    main()
