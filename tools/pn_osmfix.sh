#!/bin/bash
# Complete the relations that cross the edge of the Piemonte extract (Lago Maggiore) with the full relation from the
# OSM API, then merge into the extract.  usage: tools/pn_osmfix.sh in.pbf out.pbf "Lago Maggiore" ...
in=$1; out=$2; shift 2
UA="piemonte-nord-3d/1.0 (personal 3D viewer; github.com/lennygr)"
files=()
for q in "$@"; do
  id=$(curl -s -m 60 -A "$UA" "https://nominatim.openstreetmap.org/search?q=$(echo "$q" | sed 's/ /%20/g')&format=json&limit=8" | \
       python3 -c "import json,sys;r=[x for x in json.load(sys.stdin) if x.get('osm_type')=='relation'];r.sort(key=lambda x: x.get('class')!='natural');print(r[0]['osm_id'] if r else '')")
  echo "$q -> relation $id"; [ -n "$id" ] || continue
  f=/tmp/fix_$id.osm
  curl -s -m 300 -A "$UA" -w "api %{http_code} %{size_download}\n" -o "$f" "https://api.openstreetmap.org/api/0.6/relation/$id/full" && [ -s "$f" ] && \
    osmium sort "$f" -o "$f.pbf" --overwrite && files+=("$f.pbf") && ls -la "$f"
  sleep 2
done
if [ ${#files[@]} -gt 0 ]; then osmium merge "$in" "${files[@]}" -o "$out" --overwrite; else cp "$in" "$out"; fi
ls -la "$out"
