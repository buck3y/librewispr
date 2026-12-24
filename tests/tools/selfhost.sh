#!/usr/bin/env bash
# Follows docs/self-hosting.md, in containers on this computer. It runs the commands as they are in the guide, taken out of it, with two real devices.
# selfhost.sh FOLDER [BRANCH]   Works in a new folder inside FOLDER. With BRANCH, the source comes from GitHub, as in the guide, otherwise from here.
# Needs Docker, curl and openssl. Its containers are called sotto-synctest… and go away at the end. It uses the ports 28000 and 28080 to 28446 on 127.0.0.1.
set -euo pipefail
here=$(cd "$(dirname "$0")/../.." && pwd); mkdir -p "$1"; work=$(mktemp -d "$(cd "$1" && pwd)/selfhost-XXXXXX"); branch=${2:-}; page=$here/docs/self-hosting.md
export TMPDIR=$work
devices() { "$here/.venv/bin/python" "$here/tests/tools/selfhost.py" "$1" "$work/devices" "${@:2}"; }
say() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
clean() {
  docker rm -f sotto-synctest-proxy > /dev/null 2>&1 || true
  for p in sotto-synctest sotto-synctest-new; do docker compose -p $p -f "$work/empty.yaml" --profile '*' down --remove-orphans > /dev/null 2>&1 || true; done
  docker volume rm sotto-synctest_data sotto-synctest_certificates sotto-synctest-new_data > /dev/null 2>&1 || true
  docker network rm sotto-synctest-traefik > /dev/null 2>&1 || true
  docker image rm sotto-synctest-sync sotto-synctest-new-sync > /dev/null 2>&1 || true
}
mkdir "$work/devices"; echo "services: {none: {image: scratch}}" > "$work/empty.yaml"
clean; trap clean EXIT

guide() {  # guide "TEXT" [N]: the Nth block of code after the first line that begins with TEXT
  awk -v from="$1" -v n="${2:-1}" 'index($0, from) == 1 {on = 1} on && /^ *```/ {k++; next} on && k == 2 * n - 1 {sub(/^   /, ""); print} on && k >= 2 * n {exit}' "$page"
}
real() {  # what has to differ on this computer: the name, the folder, and where the source comes from
  if [ -n "$branch" ]; then sed "s#archive/main.tar.gz#archive/refs/heads/$branch.tar.gz#; s#librewispr-main/#sotto-$branch/#"; else sed "s#^curl -L https://github.com.*#cp -R '$here/server/.' .#"; fi |
    sed "s#sync.example.com#localhost#g; s#pi.tail1234.ts.net#localhost#g; s#~/sotto-sync#$work/$folder#g; s#^sudo tailscale#echo not here: tailscale#"
}
run() { real > "$work/commands"; echo; sed 's/^/$ /' "$work/commands"; bash -euo pipefail "$work/commands"; }
up() { curl -sf --retry 30 --retry-all-errors --retry-delay 1 "$1"; echo; }

export COMPOSE_PROJECT_NAME=sotto-synctest COMPOSE_FILE=compose.yaml:ports.yaml SOTTO_LISTEN=127.0.0.1:28000
folder=sotto-sync; mkdir "$work/$folder"
printf 'services:\n  caddy:\n    ports: !override ["127.0.0.1:28080:80", "127.0.0.1:28443:443"]\n' > "$work/$folder/ports.yaml"

say "The short way"
begun=$SECONDS
guide "### 2. Start it" | run
cd "$work/$folder"
for _ in $(seq 60); do docker compose cp caddy:/data/caddy/pki/authorities/local/root.crt "$work/root.crt" > /dev/null 2>&1 && break; sleep 0.5; done
export SSL_CERT_FILE=$work/root.crt                   # "localhost" gets a certificate from Caddy itself. A real name gets one that everybody trusts
up https://localhost:28443 | tee page.txt; grep -q "LibreWispr sync server" page.txt
echo "after $((SECONDS - begun)) seconds"
docker compose ps --format '{{.Service}} {{.Status}}'
guide "### 3. Make an invitation" | run | tee invitation.txt
devices setup "$(grep -o 'sotto:setup.*' invitation.txt | tr -d '\r' | sed 's/localhost/localhost%3A28443/')"
id=$(docker compose ps -q sync)
[ "$(docker inspect -f '{{.HostConfig.Memory}} {{.Config.User}} {{.HostConfig.ReadonlyRootfs}}' "$id")" = "536870912 10001:10001 true" ]
docker compose exec -T sync sh -c '[ "$(id -u)" = 10001 ] && ! touch /app/x 2> /dev/null && touch /data/x && rm /data/x && echo "not root, and can write to /data only"'

say "Ten thousand dictations, with 512 MB"
devices many
docker stats --no-stream --format '{{.Name}} {{.MemUsage}}' "$id"
docker compose logs sync --no-log-prefix > sync.log; cat sync.log; [ "$(wc -l < sync.log)" = 1 ]
[ "$(docker compose logs caddy --no-log-prefix 2>&1 | grep -c remote_ip || true)" = 0 ] && echo "no addresses in the logs"

say "Backups"
guide "## Backups" 1 | run
guide "## Backups" 2 | sed 's/^0 4 \* \* \* //; s/\\%/%/g' | run; ls backups
guide "**Is a backup any good?**" | run
devices change                                       # something changes after the backup
if docker compose run --rm -T sync restore - < sotto-backup.db; then exit 1; else echo "refused while it runs, as it should be"; fi
guide "**Restore one:**" | run
up https://localhost:28443/health
devices healed

say "Updates"
guide "## Updates" | run
up https://localhost:28443/health
devices same

say "Others on the server"
guide "## Others on your server" | grep -v remove | run
echo "SOTTO_ACCOUNT_MB=100" >> .env; docker compose up -d
[ "$(docker compose exec -T sync printenv SOTTO_ACCOUNT_MB)" = 100 ]

say "Move to another server, set up as for Tailscale, with another address"
docker compose exec -T sync sotto-server backup - > sotto-backup.db
docker compose down
export COMPOSE_PROJECT_NAME=sotto-synctest-new COMPOSE_FILE=compose.yaml; folder=new-sync
guide "3. Start the server with that name" | run
cd "$work/$folder"; cp ../sotto-sync/sotto-backup.db .
[ "$(docker compose ps -q | wc -l)" = 1 ]            # without Caddy
guide "**Restore one:**" | run
up http://127.0.0.1:28000/health
devices move http://127.0.0.1:28000

openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:prime256v1 -nodes -days 2 -subj /CN=localhost -addext "subjectAltName=DNS:localhost" -keyout "$work/key.pem" -out "$work/cert.pem" 2> /dev/null
chmod 644 "$work/key.pem"; export SSL_CERT_FILE=$work/cert.pem
proxy=(docker run -d --name sotto-synctest-proxy --memory 128m -v "$work/cert.pem:/tls/cert.pem:ro" -v "$work/key.pem:/tls/key.pem:ro")
try() { up "$1/health" || { docker logs sotto-synctest-proxy; exit 1; }; devices move "$1"; docker rm -f sotto-synctest-proxy > /dev/null; }

say "nginx"
guide "**nginx**" | sed 's/listen 443/listen 127.0.0.1:28444/; s/server_name .*/server_name localhost;/; s#/etc/letsencrypt.*fullchain.pem#/tls/cert.pem#; s#/etc/letsencrypt.*privkey.pem#/tls/key.pem#; s/:8000/:28000/' | tee "$work/nginx.conf"
"${proxy[@]}" --network host -v "$work/nginx.conf:/etc/nginx/conf.d/default.conf:ro" nginx:alpine > /dev/null
try https://localhost:28444

say "Caddy"
{ printf '{\n    admin off\n    auto_https disable_redirects\n}\n'; guide "**Caddy**" | sed 's/^sync.example.com {/https:\/\/localhost:28445 {\n    tls \/tls\/cert.pem \/tls\/key.pem/; s/:8000/:28000/'; } | tee "$work/Caddyfile"
"${proxy[@]}" --network host -v "$work/Caddyfile:/etc/caddy/Caddyfile:ro" caddy:2-alpine > /dev/null
try https://localhost:28445

say "Traefik"
docker network create sotto-synctest-traefik > /dev/null
guide "**Traefik**" | sed 's/TRAEFIK_NETWORK=.*/TRAEFIK_NETWORK=sotto-synctest-traefik/' | tee -a .env
unset COMPOSE_FILE; docker compose up -d
printf 'tls: {certificates: [{certFile: /tls/cert.pem, keyFile: /tls/key.pem}]}\n' > "$work/tls.yaml"
"${proxy[@]}" --network sotto-synctest-traefik -p 127.0.0.1:28446:443 -v /var/run/docker.sock:/var/run/docker.sock:ro -v "$work/tls.yaml:/tls.yaml:ro" traefik:v3 \
  --entrypoints.websecure.address=:443 --providers.docker=true --providers.docker.exposedbydefault=false \
  '--providers.docker.constraints=Label(`com.docker.compose.project`,`sotto-synctest-new`)' --providers.file.filename=/tls.yaml \
  --certificatesresolvers.letsencrypt.acme.tlschallenge=true --certificatesresolvers.letsencrypt.acme.storage=/acme.json > /dev/null
try https://localhost:28446

say "Removing an account"
number=$(docker compose exec -T sync sotto-server accounts | awk 'NR == 1 {print $1}')
guide "## Others on your server" | grep remove | sed "s/NUMBER/$number/" | run
[ "$(docker compose exec -T sync sotto-server accounts)" = "0 accounts" ]

if command -v uv > /dev/null; then
  say "Without Docker"
  docker compose down
  unset SSL_CERT_FILE  # uv talks to the real internet here
  { guide "## Without Docker" | sed "s#\$HOME/sotto-sync-data#$work/plain#; s#^export #export SOTTO_PORT=28000 #; \$s/\$/ \&/"; echo 'server=$!; for _ in $(seq 60); do uv run --no-project --with-requirements requirements.txt python -m sotto_server health && break; sleep 0.5; done; kill $server'; } | run
fi
say "All of it works"
