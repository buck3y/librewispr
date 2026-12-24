# Your own sync server

This gets a server running that keeps Sotto [the same on all your devices](sync.md). You need to be able to type commands on a Linux computer. You don't need to know Docker.

The server is small. It stores sealed envelopes that it can't open, and nothing else. It's new and hasn't been independently audited yet.

**You need**

- A computer that's always on, with [Docker](https://docs.docker.com/engine/install/): a Raspberry Pi with a 64-bit system, an old laptop, or a rented server. Half a gigabyte of memory is enough.
- One of these:
  - a domain name that points to it, and ports 80 and 443 open. That's the way below.
  - no domain and no open ports, but [Tailscale](https://tailscale.com) on all your devices. Go to [Only with Tailscale](#only-with-tailscale).
  - a web server or proxy that you already have. Go to [Behind nginx or Traefik](#behind-nginx-or-traefik).

## From nothing to working

### 1. Point a name at your server

At the place where you bought your domain, add an `A` record for a name such as `sync.example.com`, with your server's public address. At home, also let your router pass ports 80 and 443 on to the server.

### 2. Start it

On the server:

```sh
mkdir sotto-sync && cd sotto-sync
curl -O https://raw.githubusercontent.com/buck3y/sotto/main/server/compose.yaml
echo "SOTTO_DOMAIN=sync.example.com" > .env
docker compose up -d
```

Put your own name in the third line. The first start takes a few minutes, because Docker builds the server from its source. [Caddy](https://caddyserver.com) is started with it, and gets a certificate for HTTPS by itself.

Now open `https://sync.example.com` in a browser. It should say "Sotto sync server".

### 3. Make an invitation

```sh
docker compose exec sync sotto-server invite
```

It prints a link that works once. Nobody can make an account on your server without one.

### 4. Connect Sotto

In Sotto, open **Settings**, find **Devices**, choose **Set up**, and paste the link. Write down the 12 words that it shows. Then use **Connect another device** for the rest. [More about that](sync.md#add-another-device)

Now [set up backups](#backups). It's one more line.

## Only with Tailscale

[Tailscale](https://tailscale.com) connects your devices with each other as if they were on one network. Nothing is open to the internet, and you need no domain. All your devices need Tailscale, also the phone.

1. In Tailscale's [admin page](https://login.tailscale.com/admin/dns), switch on **MagicDNS** and **HTTPS Certificates**.
2. On the server, find its full name. It looks like `pi.tail1234.ts.net`:

   ```sh
   tailscale status --json | grep -m1 DNSName
   ```

3. Start the server with that name, without the dot at the end:

   ```sh
   mkdir sotto-sync && cd sotto-sync
   curl -o compose.yaml https://raw.githubusercontent.com/buck3y/sotto/main/server/compose.local.yaml
   echo "SOTTO_DOMAIN=pi.tail1234.ts.net" > .env
   docker compose up -d
   sudo tailscale serve --bg 8000
   ```

4. Open `https://pi.tail1234.ts.net` on a device with Tailscale. It should say "Sotto sync server". Then go on with [the invitation](#3-make-an-invitation).

Names of machines with a certificate appear in a [public list](https://certificate.transparency.dev), as for every website. So give the machine a name that says nothing about you.

## Behind nginx or Traefik

Use the compose file without Caddy. The server then listens on `127.0.0.1:8000`, where only programs on the same computer reach it:

```sh
mkdir sotto-sync && cd sotto-sync
curl -o compose.yaml https://raw.githubusercontent.com/buck3y/sotto/main/server/compose.local.yaml
echo "SOTTO_DOMAIN=sync.example.com" > .env
docker compose up -d
```

Whatever you use, it has to do three things: speak HTTPS, pass on the host name, and set `X-Forwarded-For` to the visitor's address. Logging in fails without the host name, because each device signs which server it's talking to.

**nginx**

```nginx
server {
    listen 443 ssl;
    server_name sync.example.com;
    ssl_certificate     /etc/letsencrypt/live/sync.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/sync.example.com/privkey.pem;
    access_log off;
    client_max_body_size 10m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
    }
}
```

**Caddy that you already run**, in its `Caddyfile`:

```
sync.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

**Traefik.** Save this as `compose.override.yaml` next to `compose.yaml`. Change the three names that belong to your set-up: the network that Traefik uses, its entry point and its certificate resolver.

```yaml
services:
  sync:
    ports: !reset []
    networks: [traefik]
    labels:
      traefik.enable: true
      traefik.http.routers.sotto.rule: Host(`${SOTTO_DOMAIN}`)
      traefik.http.routers.sotto.entrypoints: websecure
      traefik.http.routers.sotto.tls.certresolver: letsencrypt
      traefik.http.services.sotto.loadbalancer.server.port: 8000

networks:
  traefik:
    external: true
```

## Backups

Your devices all have a full copy, so a broken server isn't the end. A backup still saves you from joining all devices again.

```sh
docker compose exec -T sync sotto-server backup - > sotto-backup.db
```

It works while the server runs. The file is as sealed as the server's own data: whoever finds it sees no more than the server does.

Every night at four, keeping one for each day of the week: run `crontab -e` and add this, with your own folder.

```
0 4 * * * cd $HOME/sotto-sync && mkdir -p backups && docker compose exec -T sync sotto-server backup - > backups/new 2> /dev/null && mv backups/new backups/$(date +\%a).db
```

Copy that folder to another computer now and then. And try a backup before you need it. This only looks, and changes nothing:

```sh
docker compose run --rm -T sync check - < sotto-backup.db
```

**To restore one:**

```sh
docker compose stop sync
docker compose run --rm -T sync restore - < sotto-backup.db
docker compose start sync
```

Afterwards, open Sotto on the device that you've used most lately. The devices notice that the server is behind, put back what is missing, and tell you so. That includes devices that you have removed since: until one of yours has synced, the removed one could log in again. It still can't read anything newer.

## Updates

```sh
docker compose pull --ignore-buildable
docker compose build --pull
docker compose up -d
```

Your data stays. Make a backup first, as before every update.

## Move to another server

1. On the old one, make a [backup](#backups), then stop it with `docker compose down`.
2. On the new one, follow [step 2](#2-start-it), and restore the backup there.
3. If the name stays the same, let it point to the new server. That's all.
4. If the name changes: on each device, open **Settings > Devices > More**, and enter the new address under **The server has moved**. Or run `sotto sync address https://new.example.com`.

## A phone or laptop is lost

There's nothing to do on the server. Remove the device in Sotto, on any of your other devices. [What to do, step by step](sync.md#a-device-is-lost-or-stolen)

## Others on your server

Make an [invitation](#3-make-an-invitation) for each person. Everyone has an account of their own. You can't read theirs and they can't see yours.

```sh
docker compose exec sync sotto-server accounts          # their numbers, devices and sizes. That's all the server knows
docker compose exec sync sotto-server remove NUMBER     # deletes one, with everything in it
docker compose exec sync sotto-server invite --days 1   # an invitation that ends tomorrow
```

Each account may use 500 MB, which is years of dictating. To change that, add a line such as `SOTTO_ACCOUNT_MB=100` to `.env` and run `docker compose up -d`.

## What the server writes down

Only what's in [these tables](../server/sotto_server/store.py): sealed envelopes, public keys and counters. It keeps no log of who asks for what, and addresses are only held in memory for a few minutes, to slow down anyone who asks too often. Your proxy may keep a log of its own. The examples above don't.

## If it doesn't work

| | |
| --- | --- |
| Is it running? | `docker compose ps` should say "healthy" behind `sync` |
| What does it say? | `docker compose logs sync`, and `docker compose logs caddy` for trouble with the certificate |
| No certificate | The name has to point to this server, and ports 80 and 443 have to be reachable from outside. `curl -I http://sync.example.com` from another network shows whether they are |
| "didn't accept this device's signature" | Your proxy doesn't pass on the host name. See the nginx example |
| "Use an address that starts with https://" | Sotto uses plain `http://` only for addresses inside a home or Tailscale network, such as `http://192.168.1.5:8000`. There, others on the same network could see when you sync, but not what |
| See each request | Add `SOTTO_LOG_REQUESTS: 1` under `environment` in `compose.yaml` and run `docker compose up -d`. It never shows who asked |

## Without Docker

The server is a small Python program. With [uv](https://docs.astral.sh/uv/):

```sh
git clone https://github.com/buck3y/sotto && cd sotto/server
export SOTTO_DATA=$HOME/sotto-sync-data SOTTO_HOST=127.0.0.1 SOTTO_BEHIND_PROXY=1 SOTTO_URL=https://sync.example.com
uv run --no-project --with-requirements requirements.txt python -m sotto_server invite
uv run --no-project --with-requirements requirements.txt python -m sotto_server
```

Its source is in [`server/`](../server), under the AGPL.
