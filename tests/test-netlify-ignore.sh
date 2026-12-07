#!/usr/bin/env bash
set -euo pipefail
source_root="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)"
repo=$(mktemp -d "${TMPDIR:-/tmp}/njb-deploy-test.XXXXXXXX")
trap 'rm -rf -- "$repo"' EXIT
git init -q -b main "$repo"
cd "$repo"
git config user.name 'NJ Bulletin test'
git config user.email 'test@example.invalid'
git config core.filemode true
mkdir scripts
cp "$source_root/scripts/netlify-ignore.sh" scripts/
cp "$source_root/netlify.toml" .
printf 'known good HTML\n' > index.html
for name in news.json news.backup.json health.json; do printf '%s\n' '{}' >"$name"; done
add_commit() { git add --all; git commit -qm "$1"; git rev-parse HEAD; }
check() {
  local expected=$1 context=$2 old=$3 new=$4 label=$5 status=0 output
  output=$(CONTEXT="$context" CACHED_COMMIT_REF="$old" COMMIT_REF="$new" bash scripts/netlify-ignore.sh) || status=$?
  [[ $status == "$expected" ]] || { printf 'FAIL: %s expected %s got %s\n%s\n' "$label" "$expected" "$status" "$output"; exit 1; }
  printf 'PASS: %s\n' "$label"
}
before=$(add_commit Initial)
check 1 production "$before" "$before" 'cold or equal refs continue'
check 1 production '' "$before" 'missing prior ref continues'
printf '%s\n' '{"a":1}' > news.json
one=$(add_commit 'Update news')
check 0 production "$before" "$one" 'news-only push skips production'
check 1 deploy-preview "$before" "$one" 'deploy preview always runs'
check 1 branch-deploy "$before" "$one" 'branch deploy always runs'
check 1 '' "$before" "$one" 'no build context continues'
check 1 production "$(printf '%040d' 5)" "$one" 'unknown cached hash continues'
check 1 production --not-a-ref "$one" 'untrusted ref rejected'
printf '%s\n' '{"b":1}' > health.json
printf '%s\n' '{"c":1}' > news.backup.json
all=$(add_commit 'Update health and backup')
check 0 production "$before" "$all" 'changes across multiple data-only commits skip'
check 1 production "$before" "$one" 'unexpected checkout ref continues'
printf 'regression HTML\n' > index.html
printf '%s\n' '{"a":2}' > news.json
bad=$(add_commit 'Code plus data changed')
check 1 production "$all" "$bad" 'code plus data continues'
check 1 production "$before" "$bad" 'cumulative code change continues after data skips'
git revert --no-edit "$bad" >/dev/null
restored=$(git rev-parse HEAD)
git diff --quiet "$all" "$restored" -- index.html news.json
check 1 production "$bad" "$restored" 'tested Git revert restores good fixture and remains deployable'
chmod +x news.json
execmode=$(add_commit 'Unexpected file mode')
check 1 production "$restored" "$execmode" 'executable data mode change continues'
git rm -q health.json
removed=$(add_commit 'Unexpected removal')
check 1 production "$execmode" "$removed" 'data removal continues'
printf '%s\n' '{"new":1}' > health.json
added=$(add_commit 'New health file')
check 1 production "$removed" "$added" 'initial version of data file continues'
printf '%s\n' unknown > $'news.json\nother'
odd=$(add_commit 'Unexpected path')
check 1 production "$added" "$odd" 'unexpected path containing newline continues'
git switch -q --detach "$before"
printf 'unrelated history\n' > unknown
fork=$(add_commit 'Divergent branch')
check 1 production "$odd" "$fork" 'non-ancestor continues'
