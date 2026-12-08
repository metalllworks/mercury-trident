#!/bin/bash
# Darling's GUI packages are built for Ubuntu 24.04 and link FFmpeg 6 (libavcodec60, libavformat60, libavutil58,
# libswresample4) and libjpeg8. Debian 13 ships FFmpeg 7 and libjpeg62. This builds those exact library versions from
# their official sources and packages them under the names Darling depends on, next to Debian's own (different file names,
# so nothing else on the system changes). Output: vendor/darling/compat/*.deb
set -euo pipefail
REPO="$(cd "$(dirname "$0")/.." && pwd)"; W=${MERCURY_WORK:-/work}/compat; OUT="$REPO/vendor/darling/compat"
FF=n6.1.6; JT=3.2.1; LIB=usr/lib/x86_64-linux-gnu
mkdir -p "$W" "$OUT"; cd "$W"
command -v cmake >/dev/null && command -v pkg-config >/dev/null || sudo apt-get install -y -q cmake pkg-config nasm >/dev/null
[ -d ffmpeg ] || { gh api "repos/FFmpeg/FFmpeg/tarball/$FF" > ffmpeg.tgz; mkdir ffmpeg; tar -xzf ffmpeg.tgz -C ffmpeg --strip-components=1; }
if [ ! -f ffmpeg/libavcodec/libavcodec.so.60 ]; then
  cd ffmpeg
  ./configure --prefix=/usr --libdir=/$LIB --enable-shared --disable-static --disable-programs --disable-doc --disable-avdevice --disable-postproc --disable-avfilter \
    --enable-pic --disable-debug >/dev/null
  make -j"$(nproc)" >/dev/null; cd ..
fi
[ -d libjpeg-turbo ] || { gh release download "$JT" -R libjpeg-turbo/libjpeg-turbo -p "libjpeg-turbo-$JT.tar.gz" -O jt.tgz; mkdir libjpeg-turbo; tar -xzf jt.tgz -C libjpeg-turbo --strip-components=1; }
if [ ! -f libjpeg-turbo/build/libjpeg.so.8 ]; then
  cmake -S libjpeg-turbo -B libjpeg-turbo/build -DWITH_JPEG8=1 -DENABLE_STATIC=0 -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr >/dev/null
  cmake --build libjpeg-turbo/build -j"$(nproc)" >/dev/null
fi
pkg() {   # pkg <name> <version> <files...>: a minimal .deb holding those libraries
  local n=$1 v=$2; shift 2; local d="$W/pkg/$n"; rm -rf "$d"; mkdir -p "$d/DEBIAN" "$d/$LIB"
  for f in "$@"; do cp -a "$f"* "$d/$LIB/"; done
  find "$d/$LIB" -name '*.so' -delete   # runtime files only
  printf 'Package: %s\nVersion: %s\nArchitecture: amd64\nMaintainer: Mercury <noreply@mercury>\nPriority: optional\nSection: libs\nDepends: libc6\nDescription: %s for Darling (built from official source)\n' "$n" "$v" "$n" > "$d/DEBIAN/control"
  dpkg-deb --root-owner-group -b "$d" "$OUT/${n}_${v#*:}_amd64.deb" >/dev/null
}
F=ffmpeg; V="7:6.1.6-mercury1"
pkg libavutil58 "$V" $F/libavutil/libavutil.so.58
pkg libswresample4 "$V" $F/libswresample/libswresample.so.4
pkg libavcodec60 "$V" $F/libavcodec/libavcodec.so.60
pkg libavformat60 "$V" $F/libavformat/libavformat.so.60
pkg libjpeg8 "8c-mercury1" libjpeg-turbo/build/libjpeg.so.8
ls -la "$OUT"
