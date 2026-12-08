#!/bin/bash
# Runs Mercury's unit tests as an unprivileged user. Used by the builder VM and CI.
id tester >/dev/null 2>&1 || useradd -m tester
rm -rf /tmp/mt; cp -r /repo/mercury /tmp/mt; chown -R tester /tmp/mt
cd /tmp/mt && su tester -c "PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s tests 2>&1"
