#!/usr/bin/env python3
"""Change the years of the books in a ready ddc index without indexing again.

    patch_years.py KEPT.tsv PART_DIR... [--file f] [--tei] [--dry-run]

KEPT.tsv: find_duplicates.py --kept (archive.zip, BookId.fb2, year; 0: unknown). PART_DIR: a part of the index
(make_ddc_parts.py --file F: PART_DIR/F.con...). The year of a document is in two small files of ddc, both
are written anew next to the old ones and moved over them (the running ddc_daemon keeps the old ones open:
restart it after):
  F._bibl_date   uint32 per document: year<<16 | month<<8 | day (date2int of ddcTime.cpp): #asc_date,
                 #desc_date, count(...) #by[date/1]
  F._bibl        "<date> YYYY-00-00</date>" per document (the date_ of the hits; F._bibl_idx: the end offsets):
                 the year is changed in place, the length stays
The documents are in the order of F._con_files (the paths of the TEI files: <archive>/<BookId>.xml.gz). The
books of the index must be the books of KEPT.tsv: only the years can change this way, not the set of books.
--tei: change <date id="first"> in the TEI files too (a later ddc_index gives the same years).
"""
import argparse
import gzip
import os
import re
import struct
import sys

DATE = re.compile(rb"<date> (-?\d{4})-00-00</date>")
TEI_DATE = re.compile(rb'<date id="first">(\d{4})-00-00</date>')


def load_kept(path):
    res = {}
    for line in open(path, encoding="utf-8"):
        f = line.rstrip("\n").split("\t")
        if len(f) >= 3:
            res[int(f[1].split(".")[0])] = int(f[2])
    return res


def patch_tei(path, year):
    with gzip.open(path) as f:
        data = f.read()
    new, n = TEI_DATE.subn(b'<date id="first">%04d-00-00</date>' % year, data, count=1)
    if n != 1:
        raise ValueError("no <date id=\"first\"> in %s" % path)
    tmp = path + ".tmp"
    with gzip.open(tmp, "wb") as f:
        f.write(new)
    os.replace(tmp, path)


def patch_part(d, name, kept, a):
    base = os.path.join(d, name)
    files = [l.rstrip("\n") for l in open(base + "._con_files", encoding="utf-8")]
    files = [f for f in files if f]
    with open(base + "._bibl_idx", "rb") as f:
        ends = struct.unpack("<%dQ" % (len(files)), f.read())
    with open(base + "._bibl", "rb") as f:
        bibl = bytearray(f.read())
    with open(base + "._bibl_date", "rb") as f:
        dates = list(struct.unpack("<%dI" % len(files), f.read()))
    if ends[-1] != len(bibl):
        raise ValueError("%s._bibl_idx does not fit %s._bibl" % (base, base))
    changed = []
    for i, path in enumerate(files):
        bid = int(os.path.basename(path).split(".")[0])
        if bid not in kept:
            raise ValueError("%s: book %d is not in KEPT.tsv (the set of books changed: index again)" % (base, bid))
        start = ends[i - 1] if i else 0
        m = DATE.search(bibl, start, ends[i])
        if not m:
            raise ValueError("%s: no <date> in the record of %s" % (base, path))
        old = int(m.group(1))
        if (dates[i] >> 16) != old:
            raise ValueError("%s: %s: %d in _bibl, %d in _bibl_date" % (base, path, old, dates[i] >> 16))
        new = kept[bid]
        if new == old:
            continue
        bibl[m.start(1):m.end(1)] = b"%04d" % new
        dates[i] = (new & 0xffff) << 16
        changed.append((path, old, new))
    if changed and not a.dry_run:
        for suffix, data in (("._bibl", bytes(bibl)), ("._bibl_date", struct.pack("<%dI" % len(dates), *dates))):
            with open(base + suffix + ".new", "wb") as f:
                f.write(data)
        for suffix in ("._bibl", "._bibl_date"):
            os.replace(base + suffix + ".new", base + suffix)
        if a.tei:
            for path, _, new in changed:
                patch_tei(path, new)
    return len(files), changed


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("kept")
    ap.add_argument("parts", nargs="+")
    ap.add_argument("--file", default="f", help="the file name of the index in the parts")
    ap.add_argument("--tei", action="store_true", help="change the date in the TEI files too")
    ap.add_argument("--dry-run", action="store_true", help="only count the changes")
    ap.add_argument("--changes", help="write the changes here: path, old year, new year")
    a = ap.parse_args()
    kept = load_kept(a.kept)
    out = open(a.changes, "w", encoding="utf-8") if a.changes else None
    total = total_changed = 0
    for d in a.parts:
        n, changed = patch_part(d, a.file, kept, a)
        total += n
        total_changed += len(changed)
        print("%s: %d documents, %d years changed" % (d, n, len(changed)), file=sys.stderr)
        if out:
            for path, old, new in changed:
                out.write("%s\t%d\t%d\n" % (path, old, new))
    print("%d documents, %d years changed%s" % (total, total_changed, " (dry run)" if a.dry_run else ""),
          file=sys.stderr)


if __name__ == "__main__":
    main()
