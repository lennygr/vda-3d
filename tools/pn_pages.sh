#!/bin/bash
# Publish Piemonte Nord 3D on GitHub Pages once these public repositories exist (and the session can push to them):
#   lennygr/piemonte-nord-3d       <- branch piemonte-sito of lennygr/vda-3d (viewer, terrain, world)
#   lennygr/piemonte-nord-3d-orto  <- photos levels 0-8 + orto.json   (branch piemonte-orto)
#   lennygr/piemonte-nord-3d-orto2 <- photos level 9                  (branch piemonte-orto)
# Each site stays under the 1 GB Pages limit. Then turn on Pages (main, /root) in each repository.
# usage: tools/pn_pages.sh <workdir>
set -euo pipefail
W=${1:-/tmp/pn-pages}; U=https://github.com/lennygr
mkdir -p "$W" && cd "$W"
rm -rf sito orto-all orto orto2 && git clone -q --depth 1 --branch piemonte-sito "$U/vda-3d" sito
git clone -q --depth 1 --branch piemonte-orto "$U/vda-3d" orto-all
# site: point the viewer at the photo site
sed -i 's|<title>Nord del Piemonte 3D</title>|<title>Nord del Piemonte 3D</title>\n<meta name="pn-orto" content="https://lennygr.github.io/piemonte-nord-3d-orto/">|' sito/index.html
mkdir -p orto orto2
(cd orto-all && cp -r 0 1 2 3 4 5 6 7 8 README.md .nojekyll ../orto/ && cp -r 9 README.md .nojekyll ../orto2/)
python3 - <<'P'
import json
m = json.load(open('orto-all/orto.json')); m['base'] = {'9': 'https://lennygr.github.io/piemonte-nord-3d-orto2/'}
json.dump(m, open('orto/orto.json', 'w'), separators=(',', ':'))
P
for pair in "sito:piemonte-nord-3d" "orto:piemonte-nord-3d-orto" "orto2:piemonte-nord-3d-orto2"; do
  d=${pair%%:*}; r=${pair##*:}
  echo "$d -> $r ($(du -sm $d | cut -f1) MB)"
  (cd $d && rm -rf .git && git init -q -b main && git add -A && git commit -qm "Nord del Piemonte 3D" && \
   git -c push.negotiate=true push -q -f "$U/$r" main)
done
echo "fatto: attiva Pages (main, /root) nei tre repository; sito: https://lennygr.github.io/piemonte-nord-3d/"
