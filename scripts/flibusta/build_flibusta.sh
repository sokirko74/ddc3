#!/bin/bash
## Build the ddc index of Flibusta from scratch, on the host with the torrent archives (migalka).
##
## Usage: build_flibusta.sh STEP...    (or "all": every step in this order)
##
##   check     the tools, the archives, the INPX, the free space
##   download  lib.librate.sql.gz (the user ratings, not in the torrent) from $SQL_URL; if the site does not
##             answer from this host, download it elsewhere and copy it to $LIBRATE
##   ruwiki    ruwiki_extract.py: the persons and the dated literary works of the ruwiki CirrusSearch dump
##             $RUWIKI_DUMP -> $WORK/persons.jsonl, $WORK/works.jsonl (~1 hour; skipped if they exist)
##   select    the live Russian fb2 books with >= $MIN_RATES ratings (select_books.py) and the books of the
##             authors with a ruwiki article as a writer, scholar... of Russia/USSR (select_ruwiki_authors.py)
##             -> $WORK/books.tsv (archive.zip, BookId.fb2)
##   extract   extract_selected.py: the books from the zip archives -> $WORK/fb2/<archive>/<BookId>.fb2.gz
##             (restartable; the books already extracted in $SEED_FB2 are hard-linked first)
##   meta      fb2_meta.py: the fb2 metadata and the text fingerprints -> $WORK/meta.jsonl (restartable)
##   checks    text_checks.py: the shares of the words of every book in the pre-1918 orthography (ѣ, final ъ),
##             in Ukrainian or Belarusian (і, ї, є, ґ, ў), not in $VOCAB (OCR errors) -> $WORK/text_checks.tsv;
##             dedup drops the books with >= $OLD_SHARE, $UKR_SHARE, $UNKNOWN_SHARE of such words
##             ($VOCAB: the words >= 3 times in ruwiki or >= 30 times in Flibusta, from the word frequencies
##             of the earlier ddc indices)
##             (and the books of excluded_books.tsv: dictionaries chosen by hand)
##   words     word_years.py scan: the words of word_years.tsv (интернет 1990, колхоз 1918...: not in the texts
##             before) in the main text and in the footnotes of the selected books -> $WORK/word_hits.tsv (~1.5 h);
##             dedup takes no earlier years (but ruwiki, fantlab) for the books with them
##   boiler    boilerplate.py: the notices repeated in many books (publishers, ЛитРес, pirate channels: "Цокольный
##             этаж", "Сайт заблокирован в России... VPN") -> $WORK/boilerplate.tsv; convert leaves them out
##   dedup     find_duplicates.py: the duplicates (the same text: other editions, other OCR; a book inside
##             a bigger one) and the year of creation of every book (the earliest plausible year of all the
##             copies: ruwiki, fantlab.ru ($FANTLAB), the fb2 dates, the lifetime of the authors) -> $WORK/dedup.tsv (all books,
##             why dropped, the year and its source), $WORK/kept.tsv (archive.zip, BookId.fb2, year)
##   convert   fb2tei.py --years: the kept books -> TEI xml.gz in $TEI with the years of kept.tsv, without the
##             sections of an editorial apparatus (--drop-editorial: Примечания, Комментарии, От редакции, Об
##             авторе, Библиография...) and the footnotes of the books older than their edition by > $OLD_NOTES
##             years (--drop-old-notes: the comments of a reprint)
##   split     make_ddc_parts.py: $PARTS parts of about equal size, the layout of the Moshkov index:
##             $DDC_DIR/01 .. $DDC_DIR/NN, in each of them $FILE.con, $FILE.opt (#include of
##             $DDC_DIR/flibusta.opt, a copy of $OPT) and the index $FILE._*
##   index     ddc_index of the parts, $INDEX_JOBS at a time (logs: $DDC_DIR/NN/index.log)
##   config    print the lines for ddc_local_corpora.cfg / ddc_server.cfg of the daemon in $DAEMON_DIR
##             (corpora ${NAME}01.. on ports $PORT+1 ..); the configs are not changed by this script
##
## Not in "all":
##   years     after a change of the year rules of find_duplicates.py: dedup again, then patch_years.py writes
##             the new years into the ready index (and the TEI files) without indexing again (minutes); the
##             set of the kept books must stay the same (else: convert split index); restart the daemon after
##
## The settings below can be overridden from the environment, e.g. PARTS=4 ./build_flibusta.sh split index
## Numbers of 2026-12: ~133000 books with >= 3 ratings + ~74000 books of ruwiki authors.

set -euo pipefail

PARTS=${PARTS:-8}                                       # the number of the index parts (ddc_daemon leaves)
MIN_RATES=${MIN_RATES:-3}                               # a book with so many user ratings is taken
OLD_SHARE=${OLD_SHARE:-0.05}                            # a book with so many words in the old orthography is dropped
UKR_SHARE=${UKR_SHARE:-0.25}                            # ... with so many Ukrainian or Belarusian words
UNKNOWN_SHARE=${UNKNOWN_SHARE:-1}                       # ... with so many OCR errors (1: no check)
LANG_CODE=${LANG_CODE:-ru}
FLIBUSTA=${FLIBUSTA:-/mnt/sdb/flibusta}
ARCHIVES=${ARCHIVES:-$FLIBUSTA/Flibusta.FB2/fb2.Flibusta.Net}   # the torrent: fb2-*.zip
INPX=${INPX:-$FLIBUSTA/Flibusta.FB2/flibusta_fb2_local.inpx}    # the torrent: the index of the archives
RUWIKI_DUMP=${RUWIKI_DUMP:-/mnt/sdb/ruwiki/ruwiki-20251229-cirrussearch-content.json.gz}
SQL_URL=${SQL_URL:-https://flibusta.site/sql}
WORK=${WORK:-$FLIBUSTA/build}                           # lists, fb2, tei (~70 + 40 GB)
LIBRATE=${LIBRATE:-$WORK/lib.librate.sql.gz}
FANTLAB=${FANTLAB:-$WORK/fantlab/cache_all.jsonl}       # fantlab_years.py: the years of fantlab.ru (a copy: /mnt/sdb/Yandex.Disk/AOT.RU/flibusta)
VOCAB=${VOCAB:-$WORK/ru_vocab.txt}                      # the vocabulary of the OCR check
SEED_FB2=${SEED_FB2:-"$FLIBUSTA/selected $FLIBUSTA/extra/fb2"}   # earlier extractions (the same file system)
TEI=${TEI:-$WORK/tei}                                   # the TEI files of the index (~40 GB)
DDC_DIR=${DDC_DIR:-$HOME/aot_ddc_corpus/flibusta/ddc}   # the index (~120 GB); a new build next to the running
                                                        # one: TEI=$WORK/tei2 DDC_DIR=...ddc2, then the configs
OLD_NOTES=${OLD_NOTES:-10}                              # convert: no footnotes if the edition is so much later
FILE=${FILE:-f}                                         # the file names in all the parts: f.con, f.opt, f._*
NAME=${NAME:-flibusta}                                  # the corpora in the daemon configs: flibusta01 ..
PORT=${PORT:-17020}                                     # the parts get PORT+1 .. PORT+PARTS
DAEMON_DIR=${DAEMON_DIR:-$HOME/aot_ddc_corpus}          # where the configs of the running daemon are
JOBS=${JOBS:-3}                                         # extract, meta, convert
INDEX_JOBS=${INDEX_JOBS:-2}                             # ~2.5 GB of memory per ddc_index; 3 with the daemon (10 GB) on
                                                        # the same host (15 GB) swapped the daemon out: no answers
SCRIPTS=$(cd "$(dirname "$0")" && pwd)
DDC3_ROOT=$(cd "$SCRIPTS/../.." && pwd)
BIN=${BIN:-$DDC3_ROOT/build/src}
OPT=${OPT:-$SCRIPTS/flibusta.opt}
export DDC3=${DDC3:-$DDC3_ROOT}

log() { echo "== $(date '+%F %T') $*" >&2; }

step_check() {
    local ok=1
    command -v 7z > /dev/null || { echo "no 7z: sudo apt install 7zip (or p7zip-full)" >&2; ok=0; }
    command -v python3 > /dev/null || { echo "no python3" >&2; ok=0; }
    [ -x "$BIN/ddc_index/ddc_index" ] || { echo "no $BIN/ddc_index/ddc_index" >&2; ok=0; }
    [ -d "$ARCHIVES" ] || { echo "no archives $ARCHIVES" >&2; ok=0; }
    [ -f "$INPX" ] || { echo "no $INPX" >&2; ok=0; }
    [ -f "$RUWIKI_DUMP" ] || [ -s "$WORK/persons.jsonl" ] || { echo "no $RUWIKI_DUMP" >&2; ok=0; }
    [ -s "$LIBRATE" ] || echo "no $LIBRATE yet: run the step download" >&2
    mkdir -p "$WORK" "$DDC_DIR"
    df -h "$WORK" "$DDC_DIR" >&2
    [ "$ok" = 1 ]
}

step_download() {
    mkdir -p "$WORK"
    log "download $SQL_URL/lib.librate.sql.gz"
    # the server is slow and drops connections: resume and retry
    curl -sS -f -A 'Mozilla/5.0' --retry 10 --retry-all-errors -C - -o "$LIBRATE.part" "$SQL_URL/lib.librate.sql.gz" \
        && gzip -t "$LIBRATE.part" && mv "$LIBRATE.part" "$LIBRATE" \
        || { echo "cannot download: download $SQL_URL/lib.librate.sql.gz elsewhere and copy it to $(hostname):$LIBRATE" >&2; exit 1; }
}

step_ruwiki() {
    mkdir -p "$WORK"
    if [ -s "$WORK/persons.jsonl" ] && [ -s "$WORK/works.jsonl" ]; then
        log "ruwiki: $WORK/persons.jsonl and works.jsonl exist"
        return
    fi
    log "ruwiki: $RUWIKI_DUMP -> $WORK/persons.jsonl, works.jsonl"
    python3 "$SCRIPTS/ruwiki_extract.py" "$RUWIKI_DUMP" "$WORK/persons.jsonl.tmp" "$WORK/works.jsonl.tmp"
    mv "$WORK/persons.jsonl.tmp" "$WORK/persons.jsonl"
    mv "$WORK/works.jsonl.tmp" "$WORK/works.jsonl"
}

step_select() {
    [ -s "$LIBRATE" ] || { echo "no $LIBRATE: run the step download" >&2; exit 1; }
    python3 "$SCRIPTS/select_books.py" "$LIBRATE" "$INPX" "$WORK/rated.tsv" --min-rates "$MIN_RATES" --lang "$LANG_CODE"
    python3 "$SCRIPTS/select_ruwiki_authors.py" "$WORK/persons.jsonl" "$INPX" "$WORK/rated.tsv" "$WORK/ruwiki_authors.tsv" >&2
    cut -f1,2 "$WORK/rated.tsv" "$WORK/ruwiki_authors.tsv" | sort -u > "$WORK/books.tsv"
    log "$(wc -l < "$WORK/rated.tsv") rated + $(wc -l < "$WORK/ruwiki_authors.tsv") of ruwiki authors = $(wc -l < "$WORK/books.tsv") books"
}

step_extract() {
    local d
    mkdir -p "$WORK/fb2"
    for d in $SEED_FB2; do
        [ -d "$d" ] || continue
        log "hard links of $d"
        cp -aln "$d/." "$WORK/fb2/"
    done
    log "extract $WORK/books.tsv into $WORK/fb2 (log: $WORK/extract.log)"
    python3 "$SCRIPTS/extract_selected.py" "$WORK/books.tsv" "$ARCHIVES" "$WORK/fb2" -j "$JOBS" > "$WORK/extract.log" 2>&1
    tail -1 "$WORK/extract.log" >&2
    echo "errors: $(grep -c ^ERROR "$WORK/extract.log" || true)" >&2
}

step_meta() {
    log "fb2 metadata and fingerprints -> $WORK/meta.jsonl (log: $WORK/meta.log)"
    python3 "$SCRIPTS/fb2_meta.py" "$WORK/fb2" "$WORK/meta.jsonl" -j "$JOBS" 2> "$WORK/meta.log"
    tail -1 "$WORK/meta.log" >&2
}

step_checks() {
    log "text checks -> $WORK/text_checks.tsv"
    python3 "$SCRIPTS/text_checks.py" "$WORK/fb2" "$WORK/text_checks.tsv" --vocab "$VOCAB" -j "$JOBS"
}

step_words() {
    log "the words of word_years.tsv in the books -> $WORK/word_hits.tsv"
    python3 "$SCRIPTS/word_years.py" scan "$WORK/fb2" "$SCRIPTS/word_years.tsv" "$WORK/word_hits.tsv" \
        --books <(cut -f2 "$WORK/books.tsv") -j "$JOBS"
}

step_boiler() {
    log "repeated notices -> $WORK/boilerplate.tsv (log: $WORK/boiler.log)"
    python3 "$SCRIPTS/boilerplate.py" "$WORK/fb2" "$WORK/boilerplate.tsv" -j "$JOBS" 2> "$WORK/boiler.log"
    tail -1 "$WORK/boiler.log" >&2
}

step_dedup() {
    log "duplicates and years -> $WORK/dedup.tsv, $WORK/kept.tsv"
    # only the books of books.tsv (fb2 may have more books from SEED_FB2)
    python3 "$SCRIPTS/find_duplicates.py" "$WORK/dedup.tsv" --meta "$WORK/meta.jsonl" --books "$WORK/books.tsv" \
        --inpx "$INPX" --rates "$LIBRATE" --persons "$WORK/persons.jsonl" --works "$WORK/works.jsonl" \
        --fantlab "$FANTLAB" \
        --exclude "$SCRIPTS/excluded_books.tsv" --text-checks "$WORK/text_checks.tsv" \
        --word-years "$SCRIPTS/word_years.tsv" --word-hits "$WORK/word_hits.tsv" \
        --old-share "$OLD_SHARE" --ukr-share "$UKR_SHARE" --unknown-share "$UNKNOWN_SHARE" --kept "$WORK/kept.tsv"
}

step_convert() {
    log "fb2 -> TEI xml.gz in $TEI (log: $WORK/convert.log)"
    python3 "$DDC3_ROOT/scripts/fb2tei.py" --gzip -j "$JOBS" --years "$WORK/kept.tsv" \
        --drop-paragraphs "$WORK/boilerplate.tsv" --drop-editorial --drop-old-notes "$OLD_NOTES" \
        "$WORK/fb2" "$TEI" > "$WORK/convert.log" 2>&1
    tail -2 "$WORK/convert.log" >&2
}

step_split() {
    log "split into $PARTS parts in $DDC_DIR"
    mkdir -p "$DDC_DIR"
    cp "$OPT" "$DDC_DIR/flibusta.opt"
    python3 "$SCRIPTS/make_ddc_parts.py" "$TEI" "$DDC_DIR" "$DDC_DIR/flibusta.opt" \
        --parts "$PARTS" --file "$FILE" --name "$NAME" --port "$PORT" --selected "$WORK/kept.tsv"
}

step_index() {
    log "index $PARTS parts, $INDEX_JOBS at a time"
    local i d failed="$DDC_DIR/failed_parts"
    rm -f "$failed"
    for i in $(seq 1 "$PARTS"); do
        d=$(printf '%02d' "$i")
        while [ "$(jobs -rp | wc -l)" -ge "$INDEX_JOBS" ]; do wait -n || true; done
        ( cd "$DDC_DIR/$d" && "$BIN/ddc_index/ddc_index" "$FILE.con" > index.log 2>&1 \
            && log "$d done" || echo "$d failed, see $DDC_DIR/$d/index.log" | tee -a "$failed" >&2 ) &
    done
    wait
    [ ! -s "$failed" ]
}

step_config() {
    local i d
    echo "# in $DAEMON_DIR/ddc_local_corpora.cfg (instead of the old Flibusta parts):"
    for i in $(seq 1 "$PARTS"); do
        d=$(printf '%02d' "$i")
        printf '%s%s\t127.0.0.1\t%d\t%s/%s/%s.con\n' "$NAME" "$d" $((PORT + i)) "$DDC_DIR" "$d" "$FILE"
    done
    echo "# in $DAEMON_DIR/ddc_server.cfg:"
    for i in $(seq 1 "$PARTS"); do
        printf '%s%02d\t127.0.0.1\t%d\n' "$NAME" "$i" $((PORT + i))
    done
    echo "# then restart the daemon in $DAEMON_DIR:"
    echo "#   $BIN/ddc_daemon/ddc_daemon restart -l ddc_local_corpora.cfg -s ddc_server.cfg"
}

step_years() {
    local old="$WORK/kept.tsv.$(date +%Y%m%d%H%M)"
    cp -p "$WORK/kept.tsv" "$old"
    cp -p "$WORK/dedup.tsv" "$WORK/dedup.tsv.${old##*.}"
    step_dedup
    if ! cmp -s <(cut -f1,2 "$old" | sort) <(cut -f1,2 "$WORK/kept.tsv" | sort); then
        echo "the kept books changed (not only the years): run convert split index; old lists: $old" >&2
        return 1
    fi
    log "the new years -> the index in $DDC_DIR (changes: $WORK/years_changes.tsv)"
    python3 "$SCRIPTS/patch_years.py" "$WORK/kept.tsv" "$DDC_DIR"/[0-9][0-9] --file "$FILE" --tei \
        --changes "$WORK/years_changes.tsv"
    echo "# restart the daemon: sudo systemctl restart aot-ru-ddc (or ddc_daemon restart in $DAEMON_DIR)"
}

[ $# -gt 0 ] || { sed -n 's/^## \{0,1\}//p' "$0"; exit 1; }
[ "$1" = all ] && set -- check download ruwiki select extract meta checks words boiler dedup convert split index config
for s in "$@"; do
    declare -F "step_$s" > /dev/null || { echo "unknown step: $s" >&2; exit 1; }
    "step_$s"
done
