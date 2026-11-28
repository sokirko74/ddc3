#!/bin/bash
## Index more Flibusta books as extra ddc parts, everything on the host with the archives (migalka).
##
## Usage: build_flibusta_extra.sh STEP...    (or "all": every step in this order)
##
##   check     the tools (7z, python3, ddc_index), the list, the archives and the free space
##   extract   extract_selected.py: the books of $LIST from the zip archives as $WORK/fb2/<archive>/<BookId>.fb2.gz
##             (PPMd, read with 7z; restartable: existing files are skipped)
##   convert   fb2tei.py --gzip: fb2 -> TEI.2 xml in $WORK/tei (restartable)
##   split     make_ddc_parts.py: $PARTS subcorpora $NAME1..$NAMEn of about equal size in $DDC_DIR
##   index     ddc_index of the parts, $INDEX_JOBS at a time (logs in $DDC_DIR/<part>/index.log)
##   config    print the lines to add to ddc_local_corpora.cfg and ddc_server.cfg of the running daemon
##             (ports $PORT+1 .. $PORT+$PARTS); the configs are not changed by this script
##
## The default list: the books (ru, fb2, not in the MIN_RATES=3 corpus) of authors with a Russian Wikipedia article
## as a writer, scholar, journalist, politician... of Russia, the Russian Empire or the USSR and no foreign namesake
## writer (select_ruwiki_authors.py; 2026-11-29: 74218 books of 10507 authors, 33 GB of fb2; 17954 books of
## authors who died before 1960). Columns: archive.zip, BookId.fb2, the Wikipedia article, died<1960 or not.
##
## All settings can be overridden from the environment, e.g. PARTS=2 INDEX_JOBS=1 ./build_flibusta_extra.sh index

set -euo pipefail

SCRIPTS=$(cd "$(dirname "$0")" && pwd)
DDC3_ROOT=$(cd "$SCRIPTS/../.." && pwd)

LIST=${LIST:-/mnt/sdb/flibusta/selected_ruwiki_authors.tsv}
ARCHIVES=${ARCHIVES:-/mnt/sdb/flibusta/Flibusta.FB2/fb2.Flibusta.Net}   # fb2-*.zip
WORK=${WORK:-/mnt/sdb/flibusta/extra}                                  # fb2 and tei of the extra books
DDC_DIR=${DDC_DIR:-$HOME/aot_ddc_corpus/flibusta/ddc_extra}            # the index of the extra parts
NAME=${NAME:-extra}
PARTS=${PARTS:-4}
PORT=${PORT:-17012}                         # the parts get PORT+1 .. PORT+PARTS (17013 ..)
DAEMON_DIR=${DAEMON_DIR:-$HOME/aot_ddc_corpus}   # where ddc_local_corpora.cfg of the running daemon is
EXTRACT_JOBS=${EXTRACT_JOBS:-2}
CONVERT_JOBS=${CONVERT_JOBS:-3}
INDEX_JOBS=${INDEX_JOBS:-2}                 # ~1-2 GB of memory per ddc_index; the daemon keeps ~9 GB
BIN=${BIN:-$DDC3_ROOT/build/src}
OPT=${OPT:-$SCRIPTS/flibusta.opt}
export DDC3=${DDC3:-$DDC3_ROOT}

log() { echo "== $(date '+%F %T') $*" >&2; }

step_check() {
    local ok=1
    command -v 7z > /dev/null || { echo "no 7z: sudo apt install 7zip (or p7zip-full)" >&2; ok=0; }
    command -v python3 > /dev/null || { echo "no python3" >&2; ok=0; }
    [ -x "$BIN/ddc_index/ddc_index" ] || { echo "no $BIN/ddc_index/ddc_index" >&2; ok=0; }
    [ -s "$LIST" ] || { echo "no list $LIST" >&2; ok=0; }
    [ -d "$ARCHIVES" ] || { echo "no archives $ARCHIVES" >&2; ok=0; }
    [ -f "$OPT" ] || { echo "no $OPT" >&2; ok=0; }
    log "books in the list: $(wc -l < "$LIST"), archives: $(cut -f1 "$LIST" | sort -u | wc -l)"
    mkdir -p "$WORK" "$DDC_DIR"
    df -h "$WORK" "$DDC_DIR" >&2
    log "need about 35 GB for fb2 + 25 GB for tei in $WORK, about 50 GB for the index in $DDC_DIR"
    [ "$ok" = 1 ]
}

step_extract() {
    log "extract $LIST from $ARCHIVES into $WORK/fb2 (log: $WORK/extract.log)"
    python3 "$SCRIPTS/extract_selected.py" "$LIST" "$ARCHIVES" "$WORK/fb2" -j "$EXTRACT_JOBS" > "$WORK/extract.log" 2>&1
    tail -1 "$WORK/extract.log" >&2
    echo "errors: $(grep -c ^ERROR "$WORK/extract.log" || true)" >&2
}

step_convert() {
    log "fb2 -> TEI xml.gz in $WORK/tei (log: $WORK/convert.log)"
    python3 "$DDC3_ROOT/scripts/fb2tei.py" --gzip -j "$CONVERT_JOBS" "$WORK/fb2" "$WORK/tei" > "$WORK/convert.log" 2>&1
    tail -2 "$WORK/convert.log" >&2
}

step_split() {
    log "split into $PARTS parts ${NAME}1..${NAME}$PARTS in $DDC_DIR"
    python3 "$SCRIPTS/make_ddc_parts.py" "$WORK/tei" "$DDC_DIR" "$OPT" \
        --parts "$PARTS" --name "$NAME" --port "$PORT" --selected "$LIST"
}

step_index() {
    log "index $PARTS parts, $INDEX_JOBS at a time"
    local i failed="$DDC_DIR/failed_parts"
    rm -f "$failed"
    for i in $(seq 1 "$PARTS"); do
        while [ "$(jobs -rp | wc -l)" -ge "$INDEX_JOBS" ]; do wait -n || true; done
        ( cd "$DDC_DIR/$NAME$i" && "$BIN/ddc_index/ddc_index" "$NAME$i.con" > index.log 2>&1 \
            && log "$NAME$i done" || echo "$NAME$i failed, see $DDC_DIR/$NAME$i/index.log" | tee -a "$failed" >&2 ) &
    done
    wait
    [ ! -s "$failed" ]
}

step_config() {
    local i
    echo "# add to $DAEMON_DIR/ddc_local_corpora.cfg:"
    for i in $(seq 1 "$PARTS"); do
        printf '%s%d\t127.0.0.1\t%d\t%s/%s%d/%s%d.con\n' "$NAME" "$i" $((PORT + i)) "$DDC_DIR" "$NAME" "$i" "$NAME" "$i"
    done
    echo "# add to $DAEMON_DIR/ddc_server.cfg:"
    for i in $(seq 1 "$PARTS"); do
        printf '%s%d\t127.0.0.1\t%d\n' "$NAME" "$i" $((PORT + i))
    done
    echo "# then restart the daemon in $DAEMON_DIR:"
    echo "#   $BIN/ddc_daemon/ddc_daemon restart -l ddc_local_corpora.cfg -s ddc_server.cfg"
}

[ $# -gt 0 ] || { sed -n 's/^## \{0,1\}//p' "$0"; exit 1; }
[ "$1" = all ] && set -- check extract convert split index config
for s in "$@"; do
    declare -F "step_$s" > /dev/null || { echo "unknown step: $s" >&2; exit 1; }
    "step_$s"
done
