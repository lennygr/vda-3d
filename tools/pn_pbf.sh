#!/bin/bash
# OpenStreetMap extract of Piemonte: openstreetmap.fr (Piemonte only), else Geofabrik Nord-Ovest. Aborts stalled transfers.
# usage: tools/pn_pbf.sh out.pbf
out=$1
for u in https://download.openstreetmap.fr/extracts/europe/italy/piemonte-latest.osm.pbf https://download.geofabrik.de/europe/italy/nord-ovest-latest.osm.pbf; do
  for t in 1 2 3; do
    curl -sfL -m 1500 --speed-limit 200000 --speed-time 90 -o "$out" "$u" && [ -s "$out" ] && { ls -la "$out"; echo "from $u"; exit 0; }
    echo "retry $t $u"; sleep 20
  done
done
echo "OSM extract download failed"; exit 1
