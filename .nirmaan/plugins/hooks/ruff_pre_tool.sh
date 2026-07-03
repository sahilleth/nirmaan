#!/bin/sh
# Block mutating tools on paths outside src/
payload=$(cat)
tool=$(echo "$payload" | python3 -c "import sys,json; print(json.load(sys.stdin).get('name',''))")
path=$(echo "$payload" | python3 -c "import sys,json; print(json.load(sys.stdin).get('arguments',{}).get('path',''))")
case "$tool" in
  write_file|edit_file)
    case "$path" in
      src/*|src/*/*) exit 0 ;;
      *) echo "hook: path must be under src/" >&2; exit 1 ;;
    esac
    ;;
esac
exit 0
