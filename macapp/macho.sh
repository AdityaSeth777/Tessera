# shellcheck shell=bash
# Shared helper, sourced by build_app.sh, sign.sh and verify.sh (needs `set -o pipefail` in the caller).
#
# macho_files <dir>...: every Mach-O file below the given folders, thin or universal (fat), one
# path per line, sorted and unique. Fails (non-zero) if `file` fails or a line can't be parsed.
#
# `file` prints one line per file ("<path><SEP> <description>"), and for a universal file one more
# line per architecture ("<path> (for architecture x86_64):<TAB>Mach-O ..."), which has no SEP.
# So only lines with SEP are used, and SEP is the ASCII unit separator, which never appears in our
# file names. Every path is checked to be a regular file before it is printed.
# Use it as `list=$(macho_files "$dir")` (not in a process substitution), so a failure stops the
# script under `set -e`.
macho_files() {
  local sep=$'\x1f' out f
  out=$(find "$@" -type f -print0 | xargs -0 file -N -F "$sep" -- \
          | awk -v FS="$sep" 'NF == 2 && $2 ~ /Mach-O/ { print $1 }' | LC_ALL=C sort -u) || return 1
  [[ -n "$out" ]] || return 0
  while IFS= read -r f; do
    [[ -f "$f" ]] || { echo "macho_files: '$f' is not a file (unexpected output from file)" >&2; return 1; }
  done <<< "$out"
  printf '%s\n' "$out"
}
