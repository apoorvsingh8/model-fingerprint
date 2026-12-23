#!/bin/sh
set -eu
cd "$(dirname "$0")"
node --test tests/*.test.mjs
python3 -B -m unittest discover -s eval
if [ "${WITH_PLAYGROUND:-0}" = 1 ]; then
  python3 -B build/playground.py
else
  for path in dist/explore.html dist/encoders; do
    if [ -e "$path" ] || [ -L "$path" ]; then
      printf 'Playground disabled but stale output exists: %s\n' "$path" >&2
      exit 1
    fi
  done
fi
mkdir -p dist
cp site/template_probe.py site/template-reference.json dist/
cp site/*.css site/*.svg site/*.woff2 site/*.txt site/LICENSE data/reference.json dist/
for file in site/*.mjs site/index.html; do
  name=$(basename "$file" .mjs)
  case "$name" in index.html) ;; *) name="$name.js";; esac
  if [ "$name" = index.html ] && [ "${WITH_PLAYGROUND:-0}" = 1 ]; then
    sed -e 's/\.mjs/.js/g' -e 's|<!--PLAYGROUND_LINK-->|<p><a href="./explore.html">Try the tokenizer playground →</a></p>|g' "$file" > "dist/$name"
  else
    sed 's/\.mjs/.js/g' "$file" > "dist/$name"
  fi
done
if [ "${WITH_PLAYGROUND:-0}" = 1 ]; then
  sed 's/\.mjs/.js/g' site/explore.html > dist/explore.html
fi
mkdir -p dist/docs
cp site/docs/index.html site/docs/guide.js site/docs/guide.css data/sources.json dist/docs/
chmod -R a+rX dist
du -sh dist

python3 - <<'CHECK'
from pathlib import Path
import gzip
import os
terms = os.getenv("PUBLIC_EXCLUSIONS", "").splitlines()
for path in Path("dist").rglob("*"):
    if path.is_file() and path.suffix != ".woff2":
        if path.suffix == ".gz":
            with gzip.open(path, "rt", encoding="utf-8") as stream:
                text = stream.read().casefold()
        else:
            text = path.read_text().casefold()
        if any(term and term.casefold() in text for term in terms):
            raise SystemExit("Private wording detected in " + str(path))
CHECK
