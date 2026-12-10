#!/bin/sh
# The Python packages of a robot's system that robot packages import, from this base's Ubuntu (specs/
# container/container.md, "Robot software in the image"), in the `native` stage: the Ubuntu packages are
# installed there, their modules copied out to /tmp/robot-python-native/{site-packages,lib-dynload}, and
# the Ubuntu packages of the libraries they link that the suite lacks listed in
# /tmp/robot-python-native/libraries, for the final stage to install. Ubuntu's own interpreter stays in
# this stage.
#   robot_python.sh <ubuntu package>... -- <module path>...
# A module path is a dist-packages entry (numpy, dateutil, PIL, cv2.so, six.py), lib-dynload/<module>, or
# a wheel where Ubuntu's version is too far from the robot's, as <url>#sha256=<hash> (downloaded, checked,
# unpacked whole: it carries its own libraries; curl and unzip among the Ubuntu packages then).
# With PIL come its old top-level names (`import Image`), as a robot's pil_compat gives them.
set -eu
packages=""
while [ "$1" != "--" ]; do packages="$packages $1"; shift; done
shift
apt-get update
# shellcheck disable=SC2086
DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends $packages
out=/tmp/robot-python-native
mkdir -p "$out/site-packages" "$out/lib-dynload"
for path in "$@"; do
  case "$path" in
    https://*)
      url=${path%%#sha256=*}
      sha=${path##*#sha256=}
      wheel=/tmp/${url##*/}
      curl -fsSL -o "$wheel" "$url"
      echo "$sha  $wheel" | sha256sum -c - >/dev/null
      unzip -q -o "$wheel" -d "$out/site-packages" ;;
    lib-dynload/*)
      name=${path#lib-dynload/}
      cp /usr/lib/python2.7/lib-dynload/"$name".x86_64-linux-gnu.so "$out/lib-dynload/$name.so" ;;
    *) cp -r /usr/lib/python2.7/dist-packages/"$path" "$out/site-packages/" ;;
  esac
done
# Debian's own suffix on C modules (Ubuntu 16.04: multiarray.x86_64-linux-gnu.so), which only Debian's
# interpreter looks for: the suite's finds them by their plain name
find "$out" -name '*.x86_64-linux-gnu.so' | while read -r so; do mv "$so" "${so%.x86_64-linux-gnu.so}.so"; done
if [ -d "$out/site-packages/PIL" ]; then
  for module in "$out"/site-packages/PIL/Image*.py; do
    name=$(basename "$module" .py)
    echo "from PIL.$name import *" > "$out/site-packages/$name.py"
  done
fi
# The libraries they link that the suite does not ship (it has OpenCV, for one), as the Ubuntu packages
# that hold them, through the alternatives' links (BLAS, LAPACK): but the C library, the compiler's and
# Python's own, which the image has or must not take.
find "$out" -name '*.so' -exec env LD_LIBRARY_PATH=/opt/naoqi/lib ldd {} \; \
  | awk '$3 ~ /^\// && $3 !~ /^\/opt\/naoqi\// {print $3}' | sort -u \
  | xargs -r readlink -f | xargs -r dpkg -S 2>/dev/null | cut -d: -f1 | sort -u \
  | grep -v -E '^(libc6|libgcc1|libstdc\+\+6|libpython2\.7.*|python2\.7.*)$' > "$out/libraries" || true
cat "$out/libraries"
