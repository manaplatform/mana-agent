#!/bin/sh
set -eu

if [ -n "${APPDIR:-}" ]; then
  app_dir=$APPDIR
else
  case $0 in
    */*) app_dir=$(CDPATH= cd -- "${0%/*}" && pwd -P) ;;
    *) app_dir=$(pwd -P) ;;
  esac
fi

export LD_LIBRARY_PATH="$app_dir/usr/lib${LD_LIBRARY_PATH:+:$LD_LIBRARY_PATH}"
export XDG_DATA_DIRS="$app_dir/usr/share:${XDG_DATA_DIRS:-/usr/local/share:/usr/share}"
exec "$app_dir/mana-agent-desktop" "$@"
