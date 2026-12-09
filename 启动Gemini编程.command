#!/bin/zsh
cd "$(dirname "$0")" || exit 1
if (( $# == 0 )); then
  set -- --session ses_e37ed032dffezh81L5q6KkALuN
fi
exec "$HOME/Library/Python/3.13/bin/uv" run python scripts/opencode_project.py "$@"
