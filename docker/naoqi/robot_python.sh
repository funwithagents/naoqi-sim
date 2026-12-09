#!/bin/sh
# Lays out the Python packages of a robot's system (robot-python-<version>.txt) into a site-packages
# folder, in a build stage (specs/container/container.md, "Robot software in the image"): each file
# downloaded, checked against its SHA-256, and a wheel unpacked whole or the listed paths of a source
# archive copied. Needs curl, unzip and tar.
#   robot_python.sh <table> <site-packages>
set -eu
table=$1
out=$2
mkdir -p "$out" /tmp/robot-python
grep -v '^#' "$table" | grep -v '^$' | while read -r dist robot taken sha url what; do
  file=/tmp/robot-python/${url##*/}
  curl -fsSL -o "$file" "$url"
  echo "$sha  $file" | sha256sum -c - >/dev/null
  case "$what" in
    \*) unzip -q -o "$file" -d "$out" ;;
    *)
      dir=/tmp/robot-python/src
      rm -rf "$dir" && mkdir -p "$dir"
      case "$file" in
        *.zip) unzip -q "$file" -d "$dir" ;;
        *) tar -xzf "$file" -C "$dir" ;;
      esac
      for path in $what; do cp -r "$dir/$path" "$out/"; done
      ;;
  esac
  echo "$dist $taken (the robot's $robot)"
done
# what a source archive brings and an interpreter does not need: tests and C sources
find "$out" -name '*.c' -delete
