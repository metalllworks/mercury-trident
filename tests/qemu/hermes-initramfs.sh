#!/bin/bash
# Builds a tiny initramfs that boots Hermes straight into the MSI conformance test. Runs in the builder.
set -e
OUT=/work/hermes-test; rm -rf $OUT; mkdir -p $OUT/root/{bin,proc,sys,dev,tmp}
DEBIAN_FRONTEND=noninteractive apt-get install -y -qq --no-install-recommends busybox-static >/dev/null 2>&1
cp /bin/busybox $OUT/root/bin/; for a in sh sleep mount setsid su echo cat poweroff reboot ls chmod; do ln -sf busybox $OUT/root/bin/$a; done
gcc -static -O1 -I/repo/hermes/overlay/include/uapi -o $OUT/root/bin/msi_test /repo/hermes/tests/msi_test.c
cat > $OUT/root/init <<'I'
#!/bin/sh
export PATH=/bin
mount -t proc proc /proc; mount -t sysfs sys /sys; mount -t devtmpfs dev /dev
exec </dev/ttyS0 >/dev/ttyS0 2>&1
echo "=== boot mode and kernel"; cat /proc/hermes/version; cat /proc/hermes/stats
echo "=== MSI test as root"; msi_test; echo "ROOT_RC=$?"
echo "=== MSI test as an unprivileged user"; chmod 755 /bin/msi_test
busybox setuidgid 1000 2>/dev/null; setsid sh -c 'exec busybox su -s /bin/sh nobody -c msi_test' 2>/dev/null || true
cat > /tmp/drop.sh <<'D'
D
/bin/droptest; echo "USER_RC=$?"
echo "=== event log"; cat /proc/hermes/log | tail -12
echo "=== interface"; head -5 /proc/hermes/interface; grep -c . /proc/hermes/interface
if grep -q crashtest /proc/cmdline; then echo "=== crashing on purpose"; sleep 2; echo c > /proc/sysrq-trigger; fi
echo ALL_DONE; poweroff -f
I
chmod +x $OUT/root/init
cat > $OUT/droptest.c <<'C'
#include <unistd.h>
#include <stdio.h>
#include <sys/wait.h>
int main(void){ pid_t p=fork(); if(!p){ setgid(65534); setuid(65534); execl("/bin/msi_test","msi_test",(char*)0); _exit(99);} int s; waitpid(p,&s,0); return WEXITSTATUS(s); }
C
gcc -static -O1 -o $OUT/root/bin/droptest $OUT/droptest.c
sed -i "/setuidgid/d; /cat > \/tmp\/drop.sh/d; /^D$/d" $OUT/root/init
(cd $OUT/root && find . | cpio -o -H newc --quiet | gzip -1) > /repo/out/kernel/hermes-test.cpio.gz; ls -la /repo/out/kernel/hermes-test.cpio.gz | cut -c24-
