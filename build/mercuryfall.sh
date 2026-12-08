#!/bin/bash
# runs inside the dev chroot
set -e
export DEBIAN_FRONTEND=noninteractive
apt-get update -qq
apt-get install -y -qq --no-install-recommends kwin-dev cmake extra-cmake-modules g++ make qt6-base-dev qt6-declarative-dev >/dev/null
rm -rf /work/mfbuild; mkdir -p /work/mfbuild; cd /work/mfbuild
cmake -DCMAKE_BUILD_TYPE=Release -DCMAKE_INSTALL_PREFIX=/usr /repo/rootfs/kwin-effects/mercuryfall
make -j8 2>&1 | tail -30
ls -la /work/mfbuild/bin/mercuryfall.so && cp /work/mfbuild/bin/mercuryfall.so /repo/rootfs/kwin-effects/mercuryfall.so && echo BUILT_OK
