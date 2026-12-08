#!/bin/bash
# Boots a throwaway Debian 13 KVM VM with the repo shared over 9p. All privileged build work runs in there,
# so the host needs no root: only qemu, curl, mtools/mkfs.vfat. Usage: builder-vm.sh {start|ssh ...|stop}
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"; W="$ROOT/.builder"; mkdir -p "$W"
IMG_URL=https://cloud.debian.org/images/cloud/trixie/latest/debian-13-genericcloud-amd64.qcow2
PORT=${MERCURY_SSH_PORT:-2223}; MEM=${MERCURY_MEM:-10G}; CPUS=${MERCURY_CPUS:-$(nproc)}
SSHO=(-q -i "$W/id" -p "$PORT" -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -o ConnectTimeout=5 -o ServerAliveInterval=30)
case "${1:-start}" in
start)
  [ -f "$W/base.qcow2" ] || curl -fL -o "$W/base.qcow2" "$IMG_URL"
  [ -f "$W/id" ] || ssh-keygen -q -t ed25519 -N '' -f "$W/id"
  [ -f "$W/disk.qcow2" ] || cp "$W/base.qcow2" "$W/disk.qcow2"
  [ -f "$W/work.img" ] || truncate -s 150G "$W/work.img"
  cat > "$W/user-data" <<UD
#cloud-config
users:
  - name: root
    ssh_authorized_keys: [ "$(cat "$W/id.pub")" ]
disable_root: false
ssh_pwauth: false
mounts:
  - [ repo, /repo, 9p, "trans=virtio,version=9p2000.L,msize=1048576,cache=mmap", "0", "0" ]
bootcmd:
  - [ sh, -c, "blkid /dev/vdc || mkfs.ext4 -q -L work /dev/vdc; mkdir -p /work; mount /dev/vdc /work || true" ]
UD
  echo "instance-id: mercury-builder" > "$W/meta-data"
  rm -f "$W/seed.img"; truncate -s 2M "$W/seed.img"; /usr/sbin/mkfs.vfat -n CIDATA "$W/seed.img" >/dev/null
  mcopy -i "$W/seed.img" "$W/user-data" "$W/meta-data" ::
  qemu-system-x86_64 -enable-kvm -cpu host -smp "$CPUS" -m "$MEM" -display none -daemonize \
    -pidfile "$W/pid" -serial "file:$W/serial.log" \
    -drive file="$W/disk.qcow2",if=virtio,cache=unsafe,discard=unmap -drive file="$W/seed.img",if=virtio,format=raw,readonly=on \
    -drive file="$W/work.img",if=virtio,format=raw,cache=unsafe,discard=unmap \
    -netdev user,id=n0,hostfwd=tcp:127.0.0.1:$PORT-:22 -device virtio-net-pci,netdev=n0 \
    -virtfs local,path="$ROOT",mount_tag=repo,security_model=none,id=repo
  for i in $(seq 90); do ssh "${SSHO[@]}" root@127.0.0.1 true 2>/dev/null && { echo builder up; exit 0; }; sleep 3; done
  echo "builder did not come up; see $W/serial.log" >&2; exit 1 ;;
ssh) shift; exec ssh "${SSHO[@]}" root@127.0.0.1 "$@" ;;
stop) ssh "${SSHO[@]}" root@127.0.0.1 poweroff || true ;;
esac
