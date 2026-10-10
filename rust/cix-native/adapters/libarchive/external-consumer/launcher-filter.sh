#!/bin/sh
set -eu
[ "$#" -eq 3 ] && [ "$1" = --cix ] || exit 64
case "$2" in /*) ;; *) exit 64;; esac
[ -x "$2" ] || exit 66
case "$3" in
 --encode) exec "$2" --threads 1 --memory 512MiB -c - ;;
 --decode) exec "$2" -d --threads 1 --memory 512MiB -c - ;;
 *) exit 64;;
esac
