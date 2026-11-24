#!/usr/bin/env bash
# Build the server package for activate.sh from one committed revision.
# Usage (from the repository root): ml/night_event_corpus/deploy/package.sh OUTDIR [REVISION]
# The package contains no secrets. The operator adds settings.env and secrets/llm-key.
set -euo pipefail
out="${1:?Usage: package.sh OUTDIR [REVISION]}"
rev="$(git rev-parse --verify "${2:-HEAD}^{commit}")"
[ ! -e "$out" ] || { echo "Refusing to overwrite $out"; exit 1; }
umask 077
mkdir -p "$out/code" "$out/secrets"
# Only ml/ is mounted into the worker; nothing from the running application.
git archive "$rev" ml | tar -x -C "$out/code"
for file in activate.sh control.sh collector.sh compose.yaml grants.sql settings.env.example; do
 git show "$rev:ml/night_event_corpus/deploy/$file" > "$out/$file"
done
chmod 700 "$out/activate.sh" "$out/control.sh"
git show "$rev:services/go-api/config/sources.yaml" > "$out/sources.yaml"
git show "$rev:data/news-ml-snapshot/news.csv" > "$out/snapshot.csv"
echo "$rev" > "$out/REVISION"
echo "PACKAGE_READY $out revision=$rev"
echo 'Next: copy settings.env.example to settings.env, fill it, put the key in secrets/llm-key.'
