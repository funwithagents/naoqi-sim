#!/bin/sh
# The C extensions of a robot's system that PyPI has no wheel for, from this base's Ubuntu (specs/container/
# container.md, "Robot software in the image"), in the `native` stage: the Ubuntu packages are installed
# there, their modules copied out to /tmp/robot-python-native/{site-packages,lib-dynload}, and the Ubuntu
# packages of the libraries they link listed in /tmp/robot-python-native/libraries for the final stage to
# install. Ubuntu's own interpreter stays in this stage.
#   robot_python_native.sh <ubuntu package>... -- <module path>...
# A module path is a dist-packages entry (numpy, Crypto, pycurl.so, cv2.so) or lib-dynload/<module>.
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
    lib-dynload/*)
      name=${path#lib-dynload/}
      cp /usr/lib/python2.7/lib-dynload/"$name".x86_64-linux-gnu.so "$out/lib-dynload/$name.so" ;;
    *) cp -r /usr/lib/python2.7/dist-packages/"$path" "$out/site-packages/" ;;
  esac
done
# The libraries they link that the suite does not ship (it has OpenCV, for one: the robot's), as the
# Ubuntu packages that hold them, through the alternatives' links (BLAS, LAPACK): but the C library, the
# compiler's and Python's own, which the image has or must not take.
find "$out" -name '*.so' -exec env LD_LIBRARY_PATH=/opt/naoqi/lib ldd {} \; \
  | awk '$3 ~ /^\// && $3 !~ /^\/opt\/naoqi\// {print $3}' | sort -u \
  | xargs -r readlink -f | xargs -r dpkg -S 2>/dev/null | cut -d: -f1 | sort -u \
  | grep -v -E '^(libc6|libgcc1|libstdc\+\+6|libpython2\.7.*|python2\.7.*)$' > "$out/libraries" || true
cat "$out/libraries"
