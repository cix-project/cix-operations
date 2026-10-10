#!/bin/sh
# GNU tar/libarchive external program filter for an installed CIX binary.
set -eu

memory=${CIX_TAR_MEMORY:-512MiB}
if [ "${1-}" = '--cix' ]; then
  if [ "$#" -lt 2 ]; then
    printf '%s\n' 'cix-tar-filter: --cix requires an absolute executable path' >&2
    exit 64
  fi
  cix_bin=$2
  shift 2
elif [ -n "${CIX_TAR_CIX:-}" ]; then
  cix_bin=$CIX_TAR_CIX
else
  # libarchive 3.7.2 spawns program filters with an empty environment.  Its
  # public program API supplies this script as an absolute argv[0], so a CIX
  # binary installed beside it is a deterministic, PATH-free fallback.
  case "$0" in
    /*)
      script_dir=${0%/*}
      test -n "$script_dir" || script_dir=/
      cix_bin=$script_dir/cix
      ;;
    *)
      printf '%s\n' 'cix-tar-filter: require --cix ABS or CIX_TAR_CIX' >&2
      exit 64
      ;;
  esac
fi
# Explicit operands survive libarchive's null child environment.
memory_set=0
output_set=0
max_output=''
while [ "$#" -gt 0 ]; do
  case "$1" in
    --memory|--max-output)
      option=$1
      if [ "$#" -lt 2 ]; then
        printf '%s\n' "cix-tar-filter: $option requires a value" >&2
        exit 64
      fi
      case "$2" in
        ''|-*) printf '%s\n' "cix-tar-filter: $option requires a value" >&2; exit 64 ;;
      esac
      if [ "$option" = '--memory' ]; then
        if [ "$memory_set" -eq 1 ]; then
          printf '%s\n' 'cix-tar-filter: duplicate --memory' >&2
          exit 64
        fi
        memory=$2
        memory_set=1
      else
        if [ "$output_set" -eq 1 ]; then
          printf '%s\n' 'cix-tar-filter: duplicate --max-output' >&2
          exit 64
        fi
        max_output=$2
        output_set=1
      fi
      shift 2
      ;;
    *) break ;;
  esac
done
if [ "$#" -gt 1 ]; then
  printf '%s\n' 'cix-tar-filter: expected at most one mode argument' >&2
  exit 64
fi
case "$cix_bin" in
  /*) ;;
  *) printf '%s\n' 'cix-tar-filter: CIX_TAR_CIX must be an absolute path' >&2; exit 64 ;;
esac
if [ ! -x "$cix_bin" ]; then
  printf '%s\n' 'cix-tar-filter: CIX_TAR_CIX is not executable' >&2
  exit 66
fi
mode=${1-}
case "$mode" in
  ''|--encode|-d|--decode) ;;
  *)
    printf '%s\n' 'cix-tar-filter: expected no argument, -d, --encode, or --decode' >&2
    exit 64
    ;;
esac
set -- --threads 1 --memory "$memory"
if [ "$output_set" -eq 1 ]; then
  set -- "$@" --max-output "$max_output"
fi
set -- "$@" -c -
case "$mode" in
  -d|--decode) set -- -d "$@" ;;
esac
exec "$cix_bin" "$@"
