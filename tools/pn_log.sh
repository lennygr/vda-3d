#!/bin/bash
# Copy a folder to branch piemonte-log (sub-folder dst), retrying when several jobs push at once.
# usage: tools/pn_log.sh <srcdir> <dst>   (run from the checked-out workspace; srcdir must be outside it or is copied first)
set -u
src=$(mktemp -d); cp -r "$1"/. "$src"/ 2>/dev/null || true; dst=$2
git config user.name "github-actions[bot]"; git config user.email "41898283+github-actions[bot]@users.noreply.github.com"
for i in 1 2 3 4 5 6; do
  if git fetch -q --depth 1 origin piemonte-log 2>/dev/null; then git checkout -q -f -B piemonte-log FETCH_HEAD
  else git checkout -q --orphan piemonte-log; git rm -rq --cached . >/dev/null 2>&1 || true; fi
  git clean -fdxq >/dev/null 2>&1
  rm -rf "$dst"; mkdir -p "$dst"; cp -r "$src"/. "$dst"/
  find "$dst" -size +40M -delete
  git add -A "$dst" && git commit -qm "log $dst ${GITHUB_SHA::7}" >/dev/null 2>&1
  git push -q origin HEAD:piemonte-log 2>/dev/null && { echo "log pushed to $dst"; exit 0; }
  sleep $((5 + RANDOM % 20))
done
echo "log push failed"; exit 0
