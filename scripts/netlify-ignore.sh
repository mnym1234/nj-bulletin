#!/usr/bin/env bash
# Netlify: 0 = cancel build; 1 = continue. Be conservative on errors.
continue_build() { printf 'Netlify build: continue (%s)\n' "$1"; exit 1; }

[[ ${CONTEXT:-} == production ]] || continue_build 'not production'
old=${CACHED_COMMIT_REF:-}
new=${COMMIT_REF:-}
is_sha() { [[ $1 =~ ^([0-9a-f]{40}|[0-9a-f]{64})$ ]]; }
is_sha "$old" && is_sha "$new" || continue_build 'missing or invalid commit refs'
[[ $old != "$new" ]] || continue_build 'cold or equal commit refs'
repo="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd -P)" || continue_build 'checkout path'
head="$(git -C "$repo" rev-parse --verify HEAD 2>/dev/null)" || continue_build 'cannot read checkout'
[[ $head == "$new" ]] || continue_build 'unexpected checkout ref'
git -C "$repo" merge-base --is-ancestor "$old" "$new" 2>/dev/null || continue_build 'prior commit unavailable or not an ancestor'

tmp=$(mktemp "${TMPDIR:-/tmp}/njb-ignore.XXXXXXXX") || continue_build 'cannot allocate diff'
trap 'rm -f -- "$tmp"' EXIT
git -C "$repo" diff --name-status --no-renames --no-ext-diff --ignore-submodules=none -z "$old" "$new" -- >"$tmp" 2>/dev/null ||
  continue_build 'cannot read diff'
seen=0
while IFS= read -r -d '' mode; do
  IFS= read -r -d '' path || continue_build 'incomplete diff'
  [[ $mode == M ]] || continue_build 'file added, removed or replaced'
  case "$path" in
    news.json|news.backup.json|health.json) ;;
    *) continue_build 'non-data change' ;;
  esac
  for ref in "$old" "$new"; do
    info="$(git -C "$repo" ls-tree "$ref" -- "$path" 2>/dev/null)" || continue_build 'cannot verify file type'
    [[ $info == '100644 blob '* ]] || continue_build 'data file is not a regular non-executable blob'
  done
  seen=1
done <"$tmp"
(( seen )) || continue_build 'empty diff'
printf '%s\n' 'Netlify build: skip (only generated data modified; app reads GitHub data directly)'
exit 0
