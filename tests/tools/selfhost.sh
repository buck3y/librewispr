#!/usr/bin/env bash
# Does what docs/self-hosting.md says, in containers on this computer: set-up, two devices, backup, restore, update, moving, other proxies.
# selfhost.sh FOLDER [REF]   Works in a new folder inside FOLDER. With REF, Docker builds the server from that branch on GitHub, as in the guide,
# otherwise from this folder. Needs Docker, uv and curl. Its containers are called sotto-synctest… and go away at the end. Ports: 127.0.0.1:28000 to 28446.
set -euo pipefail
here=$(cd "$(dirname "$0")/../.." && pwd); mkdir -p "$1"; work=$(mktemp -d "$(cd "$1" && pwd)/selfhost-XXXXXX"); ref=${2:-}
py=("$here/.venv/bin/python" "$here/tests/tools/selfhost.py"); export TMPDIR=$work
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
clean() {
  for p in sotto-synctest sotto-synctest-new; do docker compose -p $p -f "$work/empty.yaml" down -v --remove-orphans > /dev/null 2>&1 || true; done
  docker rm -f sotto-synctest-proxy > /dev/null 2>&1 || true
  docker network rm sotto-synctest-traefik > /dev/null 2>&1 || true
  docker image rm sotto-synctest-sync sotto-synctest-new-sync > /dev/null 2>&1 || true
  docker volume rm sotto-synctest_data sotto-synctest_certificates sotto-synctest-new_data > /dev/null 2>&1 || true
}
mkdir "$work/devices"; echo "services: {none: {image: scratch}}" > "$work/empty.yaml"
clean; trap clean EXIT

# The only differences from the guide: a name that needs no DNS, ports of our own, and where the source comes from.
differ() {  # differ NAME HTTP HTTPS LOCAL
  { echo "name: $1"; echo "services:"; echo "  sync:"
    if [ -n "$ref" ]; then echo "    build: !override https://github.com/buck3y/sotto.git#$ref:server"; else echo "    build: !override $here/server"; fi
    if [ -n "$4" ]; then echo "    ports: !override [\"127.0.0.1:$4:8000\"]"; fi
    if [ -n "$2" ]; then printf '  caddy:\n    ports: !override ["127.0.0.1:%s:80", "127.0.0.1:%s:443"]\n' "$2" "$3"; fi; } > differ.yaml
}
up() { curl -sf --retry 30 --retry-all-errors --retry-delay 1 "$1"; echo; }
export COMPOSE_FILE=compose.yaml:differ.yaml

say "From nothing to working"
cd "$work"; begun=$SECONDS
mkdir sotto-sync && cd sotto-sync
cp "$here/server/compose.yaml" .                      # curl -O https://raw.githubusercontent.com/buck3y/sotto/main/server/compose.yaml
echo "SOTTO_DOMAIN=localhost" > .env
differ sotto-synctest 28080 28443 ""
docker compose up -d --quiet-pull 2>&1 | tail -4
for _ in $(seq 60); do docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$work/root.crt" > /dev/null 2>&1 && break; sleep 0.5; done
export SSL_CERT_FILE=$work/root.crt                   # a real domain gets a certificate that everybody trusts
up https://localhost:28443 | tee page.txt; grep -q "Sotto sync server" page.txt
echo "after $((SECONDS - begun)) seconds"
docker compose ps --format '{{.Service}} {{.Status}}'
docker compose exec sync sotto-server invite | tee invitation.txt
"${py[@]}" setup "$work/devices" "$(grep -o 'sotto:setup.*' invitation.txt | tr -d '\r' | sed 's/localhost/localhost%3A28443/')"
id=$(docker compose ps -q sync)
[ "$(docker inspect -f '{{.HostConfig.Memory}} {{.Config.User}} {{.HostConfig.ReadonlyRootfs}}' "$id")" = "536870912 10001:10001 true" ]
docker compose exec sync sh -c '[ "$(id -u)" = 10001 ] && ! touch /app/x 2> /dev/null && touch /data/x && rm /data/x && echo "not root, and can write to /data only"'

say "Ten thousand dictations, with 512 MB"
"${py[@]}" many "$work/devices"
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' "$id"
docker compose logs sync --no-log-prefix > sync.log; cat sync.log; [ "$(wc -l < sync.log)" = 1 ]
echo "lines with an address in the log of caddy: $(docker compose logs caddy --no-log-prefix 2>&1 | grep -c remote_ip || true)"

say "Backup, and a look at it"
docker compose exec -T sync sotto-server backup - > sotto-backup.db
docker compose run --rm -T sync check - < sotto-backup.db
(line=$(grep -m1 '^0 4 ' "$here/docs/self-hosting.md" | cut -d' ' -f6- | sed 's/\\%/%/g'); HOME=$work sh -c "$line"); ls backups

say "Something changes, then the backup is restored"
"${py[@]}" change "$work/devices"
if docker compose run --rm -T sync restore - < sotto-backup.db; then exit 1; else echo "refused while it runs, as it should be"; fi
docker compose stop sync 2>&1 | tail -1
docker compose run --rm -T sync restore - < sotto-backup.db
docker compose start sync 2>&1 | tail -1
up https://localhost:28443/health
"${py[@]}" healed "$work/devices"

say "Update"
docker compose pull --ignore-buildable 2>&1 | tail -1
docker compose build --pull 2>&1 | tail -1
docker compose up -d 2>&1 | tail -2
up https://localhost:28443/health
"${py[@]}" same "$work/devices"
docker compose exec sync sotto-server accounts
docker compose exec sync sotto-server invite --days 1 | head -1
echo "SOTTO_ACCOUNT_MB=100" >> .env && docker compose up -d 2>&1 | tail -1
[ "$(docker compose exec sync printenv SOTTO_ACCOUNT_MB | tr -d '\r')" = 100 ]

say "Move to another server, with another address"
docker compose exec -T sync sotto-server backup - > sotto-backup.db
docker compose down 2>&1 | tail -1
cd "$work"; mkdir new-sync && cd new-sync
cp "$here/server/compose.local.yaml" compose.yaml; echo "SOTTO_DOMAIN=localhost" > .env; differ sotto-synctest-new "" "" 28000
docker compose up -d 2>&1 | tail -1
docker compose stop sync 2>&1 | tail -1; docker compose run --rm -T sync restore - < ../sotto-sync/sotto-backup.db; docker compose start sync 2>&1 | tail -1
up http://127.0.0.1:28000/health
"${py[@]}" move "$work/devices" http://127.0.0.1:28000

# The other proxies, with the examples taken out of the guide.
part() { awk -v what="$1" 'index($0, what) {found = 1} found && /^```/ {n++; next} found && n == 1 {print} n == 2 {exit}' "$here/docs/self-hosting.md"; }
openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 2 -subj /CN=localhost -addext "subjectAltName=DNS:localhost" -keyout "$work/key.pem" -out "$work/cert.pem" 2> /dev/null
chmod 644 "$work/key.pem"; export SSL_CERT_FILE=$work/cert.pem
proxy=(docker run -d --name sotto-synctest-proxy --memory 128m -v "$work/cert.pem:/tls/cert.pem:ro" -v "$work/key.pem:/tls/key.pem:ro")
try() { up "$1/health" || { docker logs sotto-synctest-proxy; exit 1; }; "${py[@]}" move "$work/devices" "$1"; docker rm -f sotto-synctest-proxy > /dev/null; }

say "nginx"
part '**nginx**' | sed 's/listen 443/listen 127.0.0.1:28444/; s/server_name .*/server_name localhost;/; s#/etc/letsencrypt.*fullchain.pem#/tls/cert.pem#; s#/etc/letsencrypt.*privkey.pem#/tls/key.pem#; s/:8000/:28000/' | tee "$work/nginx.conf"
"${proxy[@]}" --network host -v "$work/nginx.conf:/etc/nginx/conf.d/default.conf:ro" nginx:alpine > /dev/null
try https://localhost:28444

say "Caddy that already runs"
{ printf '{\n    admin off\n    auto_https disable_redirects\n}\n'; part '**Caddy that' | sed 's/^sync.example.com {/https:\/\/localhost:28445 {\n    tls \/tls\/cert.pem \/tls\/key.pem/; s/:8000/:28000/'; } | tee "$work/Caddyfile"
"${proxy[@]}" --network host -v "$work/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2-alpine > /dev/null
try https://localhost:28445

say "Traefik"
docker network create sotto-synctest-traefik > /dev/null
part '**Traefik.**' > compose.override.yaml; cat compose.override.yaml
printf 'networks: {traefik: {name: sotto-synctest-traefik}}\n' > network.yaml
export COMPOSE_FILE=compose.yaml:differ.yaml:compose.override.yaml:network.yaml
docker compose up -d 2>&1 | tail -1
printf 'tls: {certificates: [{certFile: /tls/cert.pem, keyFile: /tls/key.pem}]}\n' > "$work/tls.yaml"
"${proxy[@]}" --network sotto-synctest-traefik -p 127.0.0.1:28446:443 -v /var/run/docker.sock:/var/run/docker.sock:ro -v "$work/tls.yaml:/tls.yaml:ro" traefik:v3 \
  --entrypoints.websecure.address=:443 --providers.docker=true --providers.docker.exposedbydefault=false --providers.docker.network=sotto-synctest-traefik \
  '--providers.docker.constraints=Label(`com.docker.compose.project`,`sotto-synctest-new`)' --providers.file.filename=/tls.yaml \
  --certificatesresolvers.letsencrypt.acme.tlschallenge=true --certificatesresolvers.letsencrypt.acme.storage=/acme.json > /dev/null
try https://localhost:28446

say "Removing an account"
number=$(docker compose exec -T sync sotto-server accounts | awk 'NR == 1 {print $1}')
docker compose exec sync sotto-server remove "$number"
docker compose exec sync sotto-server accounts
say "All of it works"
