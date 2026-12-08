#!/bin/bash
# runs inside the dev chroot: builds Mercury's own KWin effects against the image's libkwin
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends kwin-dev cmake extra-cmake-modules g++ make qt6-base-dev qt6-declarative-dev >/dev/null
for e in ${@:-mercuryfall mercurylamp}; do
  rm -rf /work/fxbuild-$e; mkdir -p /work/fxbuild-$e; cd /work/fxbuild-$e
  cmake -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr /repo/rootfs/kwin-effects/$e >/dev/null
  make -j8 2>&1 | grep -E "error|Error|warning: unused|Built target" | head -40
  ls -la /work/fxbuild-$e/bin/$e.so && cp /work/fxbuild-$e/bin/$e.so /repo/rootfs/kwin-effects/$e.so && echo BUILT_OK $e
done
