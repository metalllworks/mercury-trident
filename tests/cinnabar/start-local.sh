#!/bin/bash
# Local Cinnabar stand-in: builder VM Postgres (db cbl) + PostgREST on :3000, tunnelled to the host, + cbproxy on :8770.
# Test pages at http://localhost:8770/. Never touches the production Supabase project.
set -e; cd "$(dirname "$0")/../.."
bash build/builder-vm.sh ssh true 2>/dev/null || bash build/builder-vm.sh start >/dev/null
bash build/builder-vm.sh ssh 'systemctl start postgresql; cd /work && printf "db-uri = \"postgres://authenticator:pw@127.0.0.1/cbl\"\ndb-schemas = \"public\"\ndb-anon-role = \"anon\"\njwt-secret = \"local-test-secret-local-test-secret-123\"\nserver-port = 3000\nserver-host = \"127.0.0.1\"\n" > pgrst.conf; pkill postgrest || true; nohup ./postgrest pgrst.conf > pgrst.log 2>&1 & sleep 3; tail -1 pgrst.log'
pkill -f "ssh.*-L 3000:127.0.0.1:3000" || true
ssh -q -i .builder/id -p 2223 -o StrictHostKeyChecking=no -o UserKnownHostsFile=/dev/null -f -N -L 3000:127.0.0.1:3000 root@127.0.0.1
pkill -f tests/cinnabar/cbproxy.py || true
nohup python3 tests/cinnabar/cbproxy.py vendor/quicksilver/cinnabar/web > out/cbproxy.log 2>&1 &
sleep 1; curl -s -o /dev/null -w "cinnabar local: %{http_code}\n" http://127.0.0.1:8770/index.html
