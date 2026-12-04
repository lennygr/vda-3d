#!/usr/bin/env bash
# usage: overpass.sh <name> <query-file>  -> writes data/osm/<name>.json.gz
set -u
name=$1; qf=$2
eps=(https://overpass-api.de/api/interpreter https://overpass.private.coffee/api/interpreter https://overpass.kumi.systems/api/interpreter https://maps.mail.ru/osm/tools/overpass/api/interpreter)
mkdir -p data/osm
for i in $(seq 0 15); do
  ep=${eps[$((i % ${#eps[@]}))]}
  code=$(curl -s -A "vda-3d/1.0 (github.com/lennygr/vda-3d)" -o /tmp/$name.json -w '%{http_code}' --data-urlencode "data@$qf" "$ep")
  if [ "$code" = "200" ] && head -c 300 /tmp/$name.json | grep -q '"elements"'; then
    gzip -9 -c /tmp/$name.json > data/osm/$name.json.gz; echo "$name ok from $ep: $(stat -c %s /tmp/$name.json) bytes"; exit 0
  fi
  echo "$name attempt $i $ep -> $code"; sleep $(( 20 + i * 15 ))
done
exit 1
