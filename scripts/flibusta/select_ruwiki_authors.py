#!/usr/bin/env python3
"""The Flibusta books (ru, fb2, not deleted, not in SELECTED) whose author has a Russian Wikipedia article as a writer
(or a scholar, journalist, politician...) of Russia, the Russian Empire or the USSR and no foreign namesake writer.

    select_ruwiki_authors.py PERSONS.jsonl INPX SELECTED.tsv OUTPUT.tsv

PERSONS.jsonl (ruwiki_extract.py): the articles of the category "Персоналии по алфавиту" of the CirrusSearch dump
of ruwiki (title, redirects, categories). An author of the INPX ("Суханов,Николай,Николаевич") is looked up as "Суханов, Николай
Николаевич" among the titles without the disambiguation in parentheses and the redirects. A person is a writer of
Russia if a category of a profession has the country ("Публицисты России", "Экономисты СССР"); a namesake writer of
another country ("Писатели США": Азимов) excludes the name, namesakes of other professions (a hockey player) do not.
OUTPUT.tsv: archive.zip, BookId.fb2, the article, "died<1960" if all matched persons died before 1960.
"""
import json, re, sys, zipfile
from collections import defaultdict, Counter
PROF = r'(Писател|Поэт|Прозаик|Публицист|Мемуарист|Журналист|Историк|Учёные|Философ|Литературовед|Литературные критики|Критик|Драматург|Переводчик|Сценарист|Революционер|Политик|Дипломат|Экономист|Филолог|Лингвист|Богослов|Педагог|Географ|Путешественник|Военачальник|Эссеист|Детские писатели|Фольклорист|Этнограф|Краевед|Искусствовед|Музыковед|Биолог|Физик|Химик|Математик|Психолог|Социолог|Юрист|Врач|Архитектор|Художник|Композитор|Актёр|Режиссёр)'
RU = re.compile(r'(России|СССР|Российской империи|РСФСР|Русского царства)\b')
FOREIGN = re.compile(r' (США|Великобритании|Германии|Франции|Израиля|Канады|Польши|Украины|Белоруссии|Латвии|Литвы|Эстонии|Казахстана|Австрии|Италии|Испании|Чехии|Японии|Китая|Австралии|Швеции|Нидерландов|Бельгии|Швейцарии|Болгарии|Венгрии|Румынии|Сербии|Грузии|Армении|Азербайджана|Молдавии|Узбекистана|Аргентины|Бразилии|Мексики|Индии|Ирландии|Норвегии|Дании|Финляндии|Шотландии|Англии)\b')
def key(s): return re.sub(r'\s+', ' ', re.sub(r'\s*\([^)]*\)\s*$', '', s.replace('ё', 'е'))).strip().lower()
persons, inpx, selected, output = sys.argv[1:5]
index = defaultdict(list)
for l in open(persons, encoding='utf-8'):
    d = json.loads(l)
    prof = [c for c in d['categories'] if re.match('^' + PROF, c) and 'по алфавиту' not in c]
    ruw = any(RU.search(c) for c in prof)
    forw = any(FOREIGN.search(c) for c in prof) and not ruw
    died = next((int(m.group(1)) for c in d['categories'] for m in [re.match(r'Умершие в (\d{3,4}) году', c)] if m), None)
    for t in [d['title']] + d['redirects']:
        if t and ',' in t: index[key(t)].append((d['title'], ruw, forw, died))
sel = set(l.split('\t')[1].split('.')[0] for l in open(selected))
z = zipfile.ZipFile(inpx)
c = Counter(); size = Counter(); out = []
for n in z.namelist():
    if not n.endswith('.inp'): continue
    for line in z.read(n).decode('utf-8', 'replace').split('\n'):
        f = line.split('\x04')
        if len(f) < 12 or f[11] != 'ru' or f[8] == '1' or f[9] != 'fb2' or f[7] in sel: continue
        ok = None
        for a in f[0].strip(':').split(':'):
            p = a.split(',')
            if len(p) < 2 or not p[0] or not p[1]: continue
            cands = index.get(key(p[0] + ', ' + ' '.join(x for x in p[1:] if x)), [])
            good = [x for x in cands if x[1]]
            if good and not any(x[2] for x in cands): ok = good; break
        if not ok: continue
        died = [x[3] for x in ok]
        k = 'died<1960' if all(died) and max(died) < 1960 else 'later or unknown'
        c[k] += 1; size[k] += int(f[6] or 0)
        out.append((n.replace('.inp', '.zip'), f[7] + '.' + f[9], ok[0][0], k))
for k in c: print(c[k], k, size[k] // 2**30, 'GB')
with open(output, 'w') as o:
    for x in out: o.write('\t'.join(x) + '\n')
au = Counter(x[2] for x in out)
print(len(out), 'books', len(au), 'authors'); print(au.most_common(10))
print('Азимов' in ' '.join(au), [x for x in out if x[1] == '169024.fb2'])
