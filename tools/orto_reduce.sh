#!/bin/bash
# Ortofoto 2024: download one sheet at a time, resample (0.5 m, or the given resolution) on a grid aligned to the terrain (-tap),
# keep only the reduced GeoTIFF (RGBA, WebP 92) and delete zip and extracted files at once.
# One download in flight per job (the next one downloads while the previous sheet is processed).
# usage: orto_reduce.sh "<ids>" outdir [resolution, default 0.5]
set -u
ids=$1; out=$2; RES=${3:-0.5}; mkdir -p "$out" /tmp/dl /tmp/ex
URL=https://geoprodotti.regione.vda.it/download/ORTO2024_ED50_005/ORTO2024_ED50_005_
dl() { curl -sf --retry 8 --retry-delay 20 --retry-all-errors --connect-timeout 30 -m 1200 -o /tmp/dl/$1.zip $URL$1.zip || { rm -f /tmp/dl/$1.zip; return 1; }; }
proc() {
  local id=$1 z=/tmp/dl/$1.zip
  for try in 1 2; do
    [ -s $z ] || dl $id || continue
    rm -rf /tmp/ex/$id; mkdir -p /tmp/ex/$id
    if unzip -q -o $z '*.TIF' '*.TFW' -d /tmp/ex/$id && rm -f $z && \
       gdalwarp -q -overwrite -multi -wo NUM_THREADS=ALL_CPUS -tr $RES $RES -tap -r average \
         -co TILED=YES -co COMPRESS=WEBP -co WEBP_LEVEL=92 /tmp/ex/$id/*.TIF $out/$id.tif && gdalinfo $out/$id.tif >/dev/null; then
      rm -rf /tmp/ex/$id; echo "ok $id $(stat -c %s $out/$id.tif)"; return 0
    fi
    echo "retry $id"; rm -rf /tmp/ex/$id $z $out/$id.tif
  done
  echo "ERR $id" | tee -a $out/errors.txt; return 1
}
prev=""
for id in $ids; do
  dl $id & pid=$!
  [ -n "$prev" ] && proc $prev
  wait $pid
  prev=$id
done
[ -n "$prev" ] && proc $prev
ls $out/*.tif | wc -l; du -sh $out
