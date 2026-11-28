#!/usr/bin/env python3
"""Build the ddc subcorpora of the Russian Wikipedia from its plain text.

    make_ruwiki_parts.py TEXT OUTPUT_DIR OPT_FILE [--parts 4] [--name part] [--port 50400] [--min-words 20]

TEXT is one article per line, `title<TAB>text` (ruwiki_corpus.py of RML/Source/nlp_base/ru_wiktionary_merger
from the CirrusSearch dump `ruwiki-<date>-cirrussearch-content.json.gz`). An article with fewer than
--min-words Cyrillic words is skipped (stubs of one sentence, empty pages).

Two million articles are not written as files: each part is one uncompressed tar archive
OUTPUT_DIR/<name>K/<name>K.tar whose members are TEI.2 documents, one per article (ddc_index reads each member
of a .tar as a document of its own, see doc/ddc_input_format.md); the title is the bibl of the header.
The articles go to the part with the least text so far.

OUTPUT_DIR/<name>K/<name>K.con (the tar) and <name>K.opt (a copy of OPT_FILE); OUTPUT_DIR/ddc_local_corpora.cfg
(leaves on 127.0.0.1:PORT+K), ddc_server.cfg (root on 127.0.0.1:PORT) and ddc_xml.cfg, as make_ddc_parts.py.
Index each part with "ddc_index <name>K.con" in its directory.
"""
import argparse
import io
import os
import re
import shutil
import sys
import tarfile
from xml.sax.saxutils import escape

CYRILLIC_WORD = re.compile(r"[а-яёА-ЯЁ]+")
# ddc uses the control characters 0x01-0x08 itself; XML 1.0 forbids the others but tab, newline, return
CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f]")


def tei(title: str, text: str) -> bytes:
    title = escape(CONTROL.sub(" ", title))
    text = escape(CONTROL.sub(" ", text))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<TEI.2><teiHeader><fileDesc><sourceDesc id="orig">'
            f'<bibl>{title}</bibl></sourceDesc></fileDesc></teiHeader>'
            f'<text><body><p>{text}</p></body></text></TEI.2>\n').encode("utf-8")


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("text")
    ap.add_argument("output_dir")
    ap.add_argument("opt_file")
    ap.add_argument("--parts", type=int, default=4)
    ap.add_argument("--name", default="part")
    ap.add_argument("--port", type=int, default=50400)
    ap.add_argument("--min-words", type=int, default=20)
    a = ap.parse_args()

    out = os.path.abspath(a.output_dir)
    os.makedirs(out, exist_ok=True)
    names = ["%s%d" % (a.name, i + 1) for i in range(a.parts)]
    tars = []
    for name in names:
        os.makedirs(os.path.join(out, name), exist_ok=True)
        tars.append(tarfile.open(os.path.join(out, name, name + ".tar"), "w", format=tarfile.GNU_FORMAT))
    sizes = [0] * a.parts
    counts = [0] * a.parts
    skipped = 0
    with open(a.text, encoding="utf-8") as f:
        for number, line in enumerate(f, 1):
            title, _, text = line.rstrip("\n").partition("\t")
            if len(CYRILLIC_WORD.findall(text)) < a.min_words:
                skipped += 1
                continue
            data = tei(title, text)
            i = min(range(a.parts), key=lambda k: sizes[k])
            info = tarfile.TarInfo("%08d.xml" % number)
            info.size = len(data)
            tars[i].addfile(info, io.BytesIO(data))
            sizes[i] += len(data)
            counts[i] += 1
            if number % 200000 == 0:
                print(number, "articles", file=sys.stderr, flush=True)
    for t in tars:
        t.close()

    local = ["//CorpusName\tIP\tPORT\tLocalName"]
    server = ["//CorpusName\tIP\tPORT", "server:root\t127.0.0.1\t%d" % a.port]
    for i, name in enumerate(names):
        d = os.path.join(out, name)
        with open(os.path.join(d, name + ".con"), "w", encoding="utf-8") as f:
            f.write(os.path.join(d, name + ".tar") + "\n")
        shutil.copy(a.opt_file, os.path.join(d, name + ".opt"))
        port = a.port + i + 1
        local.append("%s\t127.0.0.1\t%d\t%s/%s.con" % (name, port, name, name))
        server.append("%s\t127.0.0.1\t%d" % (name, port))
        print("%s: %d articles, %d MB" % (name, counts[i], sizes[i] // 2**20))
    for fn, lines in (("ddc_local_corpora.cfg", local), ("ddc_server.cfg", server),
                      ("ddc_xml.cfg", ["//CorpusName\tIP\tPORT", "server\t127.0.0.1\t%d" % a.port])):
        with open(os.path.join(out, fn), "w", encoding="utf-8") as f:
            f.write("\n".join(lines) + "\n")
    print("skipped (fewer than %d Cyrillic words): %d" % (a.min_words, skipped))


if __name__ == "__main__":
    main()
