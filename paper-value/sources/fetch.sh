#!/bin/sh
# Download the sources listed in sources.tsv into sources/pdf/ (ignored by git).
# A file already present is skipped. A download that is not a PDF (or HTML, for the one HTML source) is removed
# and reported, since some hosts answer an automated request with an error page.
# Usage: sh sources/fetch.sh
set -u
here=$(cd "$(dirname "$0")" && pwd)
out="$here/pdf"
mkdir -p "$out"
ok=0; skipped=0; failed=0
tail -n +2 "$here/sources.tsv" | while IFS="$(printf '\t')" read -r file url; do
  [ -n "$file" ] || continue
  if [ -s "$out/$file" ]; then echo "have  $file"; continue; fi
  curl -sSL --max-time 90 -A "Mozilla/5.0 (research-fetch)" -o "$out/$file" "$url" 2>/dev/null
  kind=$(file -b "$out/$file" 2>/dev/null | cut -c1-4)
  case "$file" in
    *.html) want="HTML" ;;
    *)      want="PDF " ;;
  esac
  if [ "$kind" = "$want" ]; then echo "ok    $file"; else echo "FAIL  $file  ($url)"; rm -f "$out/$file"; fi
done
