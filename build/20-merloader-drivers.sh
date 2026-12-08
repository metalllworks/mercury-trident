#!/bin/bash
# Builds the EDK2 (BSD-2-Clause-Patent) mouse drivers Merloader ships in \EFI\mercury\drivers.
set -euo pipefail
W=${MERCURY_WORK:-/work}/edk2; OUT=${MERCURY_WORK:-/work}/out/efi-drivers; TAG=edk2-stable202505
export DEBIAN_FRONTEND=noninteractive
apt-get install -y -qq --no-install-recommends uuid-dev nasm iasl git python3-setuptools g++ >/dev/null
mkdir -p "$W" "$OUT"; cd "$W"
[ -d edk2 ] || git clone -q --depth 1 --branch "$TAG" https://github.com/tianocore/edk2.git
cd edk2
git submodule update -q --init --depth 1 BaseTools/Source/C/BrotliCompress/brotli MdeModulePkg/Library/BrotliCustomDecompressLib/brotli CryptoPkg/Library/OpensslLib/openssl MdePkg/Library/MipiSysTLib/mipisyst MdePkg/Library/BaseFdtLib/libfdt 2>/dev/null || true
export PYTHON_COMMAND=python3
make -s -C BaseTools/Source/C -j"$(nproc)" >/dev/null 2>&1
set +u; . ./edksetup.sh >/dev/null; set -u
for m in Bus/Usb/UsbMouseDxe/UsbMouseDxe Bus/Usb/UsbMouseAbsolutePointerDxe/UsbMouseAbsolutePointerDxe Bus/Isa/Ps2MouseDxe/Ps2MouseDxe; do
  build -q -p MdeModulePkg/MdeModulePkg.dsc -m MdeModulePkg/$m.inf -a X64 -t GCC5 -b RELEASE -n "$(nproc)"
done
find Build/MdeModule/RELEASE_GCC5/X64 -maxdepth 1 -name '*Mouse*Dxe.efi' -exec cp {} "$OUT"/ \;
cp License.txt "$OUT"/EDK2-LICENSE.txt
ls -la "$OUT"
