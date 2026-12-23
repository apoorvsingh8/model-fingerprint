#!/bin/sh
set -eu
cd "$(dirname "$0")"
node --test tests/*.test.mjs
python3 -B -m unittest discover -s eval
mkdir -p dist
cp site/template_probe.py site/template-reference.json dist/
cp site/*.css site/*.svg site/*.woff2 site/*.txt site/LICENSE data/reference.json dist/
for file in site/*.mjs site/index.html; do
  name=$(basename "$file" .mjs)
  case "$name" in index.html) ;; *) name="$name.js";; esac
  sed 's/\.mjs/.js/g' "$file" > "dist/$name"
done
mkdir -p dist/docs
cp site/docs/index.html site/docs/guide.js site/docs/guide.css data/sources.json dist/docs/
chmod -R a+rX dist
du -sh dist

python3 - <<'CHECK'
from pathlib import Path
import os
terms = os.getenv("PUBLIC_EXCLUSIONS", "").splitlines()
for path in Path("dist").rglob("*"):
    if path.is_file() and path.suffix != ".woff2":
        text = path.read_text().casefold()
        if any(term and term.casefold() in text for term in terms):
            raise SystemExit("Private wording detected in " + str(path))
CHECK
