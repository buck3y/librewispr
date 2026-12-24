# Your own sync server

This gets a small server running that keeps LibreWispr [the same on all your devices](sync.md). It takes about five minutes if Docker is there already. You need to be able to type commands, and nothing else: each one is on this page.

The server stores sealed envelopes that it can't open. It uses very little: 25 MB of memory with ten thousand dictations on it. It's new, and it hasn't been independently audited yet.

It only carries text between your devices. To let one strong computer turn speech into text for the others, see [Use this computer's models from elsewhere](serve.md).

## Which way suits you?

| You have | Go to |
| --- | --- |
| A rented server, or a home server that can be reached from the internet, and a domain name | [The short way](#the-short-way) |
| A Raspberry Pi or home server, and you don't want to open anything to the internet | [Only with Tailscale](#only-with-tailscale) |
| A NAS from Synology or QNAP | [On a NAS](#on-a-nas) |
| nginx, Caddy or Traefik running already | [Behind your own proxy](#behind-your-own-proxy) |

They're all the same server, so you can change your mind later.

**Docker first.** If `docker compose version` prints a version, you have it. If not, this installs it on Debian, Ubuntu and Raspberry Pi OS. On other systems, see [Docker's own guide](https://docs.docker.com/engine/install/).

```sh
curl -fsSL https://get.docker.com | sudo sh
sudo usermod -aG docker $USER    # then log out and in again
```

**On a Raspberry Pi**, use the 64-bit system: `uname -m` should say `aarch64`. A Pi 3 or newer is fine. Memory cards wear out, so [set up backups](#backups).

## The short way

### 1. Point a name at your server

Where you bought your domain, add an `A` record for a name such as `sync.example.com`, with your server's public address.

Ports 80 and 443 have to reach the server. On a rented one, check its firewall. At home, let your router pass both on to it. Some internet providers don't give you an address of your own, and then this can't work. Take the [Tailscale way](#only-with-tailscale) instead.

### 2. Start it

Put your own name in the third line.

```sh
mkdir -p ~/sotto-sync && cd ~/sotto-sync
curl -L https://github.com/librewispr-org/librewispr-app/archive/main.tar.gz | tar xz --strip-components=2 librewispr-app-main/server
echo "SOTTO_DOMAIN=sync.example.com" > .env
echo "COMPOSE_PROFILES=caddy" >> .env
docker compose up -d
```

The second line fetches the server's source, a dozen small files that you can read. The last one builds it and starts it, together with [Caddy](https://caddyserver.com), which gets a certificate for HTTPS and renews it by itself. The first time takes a minute or two.

Now open `https://sync.example.com` in a browser. It should say "LibreWispr sync server".

### 3. Make an invitation

```sh
docker compose exec sync sotto-server invite
```

It prints a link that works once. Nobody can make an account on your server without one.

### 4. Connect LibreWispr

In LibreWispr, open **Settings**, find **Devices**, choose **Set up**, and paste the link. Write down the 12 words that it shows. Then use **Connect another device** for the others. [More about that](sync.md#add-another-device)

Now [set up backups](#backups). It's one line.

## Only with Tailscale

[Tailscale](https://tailscale.com) connects your devices with each other as if they were in one room. Nothing is open to the internet, and you need no domain. Every device that syncs needs Tailscale, also your phone.

1. Install Tailscale on the server and on your devices. In its [admin page](https://login.tailscale.com/admin/dns), switch on **MagicDNS** and **HTTPS Certificates**.
2. Find the server's full name. It looks like `pi.tail1234.ts.net`:

   ```sh
   tailscale status --json | grep -m1 DNSName
   ```

3. Start the server with that name, without the dot at the end:

   ```sh
   mkdir -p ~/sotto-sync && cd ~/sotto-sync
   curl -L https://github.com/librewispr-org/librewispr-app/archive/main.tar.gz | tar xz --strip-components=2 librewispr-app-main/server
   echo "SOTTO_DOMAIN=pi.tail1234.ts.net" > .env
   docker compose up -d
   sudo tailscale serve --bg 8000
   ```

4. Open `https://pi.tail1234.ts.net` on a device that has Tailscale. It should say "LibreWispr sync server". Then go on with [the invitation](#3-make-an-invitation).

The names of computers with a certificate appear in a [public list](https://certificate.transparency.dev), as every website's name does. So give the server a name that says nothing about you.

## On a NAS

A NAS already uses ports 80 and 443 for its own pages, so let its built-in reverse proxy do the HTTPS part. These steps follow what the makers and others have written. **We haven't tried them on a NAS ourselves**, so please [tell us](https://github.com/librewispr-org/librewispr-app/issues) how it goes.

1. Install **Container Manager** (Synology, DSM 7.2 or later) or **Container Station** (QNAP, QTS 5 or later) from the app centre. Switch on SSH in the control panel.
2. Log in with SSH, become administrator with `sudo -i`, and go to a folder for containers. On Synology that's `/volume1/docker`, on QNAP `/share/Container`. Then:

   ```sh
   mkdir -p sotto-sync && cd sotto-sync
   curl -L https://github.com/librewispr-org/librewispr-app/archive/main.tar.gz | tar xz --strip-components=2 librewispr-app-main/server
   echo "SOTTO_DOMAIN=sync.example.com" > .env
   docker compose up -d
   ```

   If it doesn't know `docker compose`, write `docker-compose` with a hyphen, here and everywhere else on this page.
3. Make a rule in the reverse proxy. From: HTTPS, your name, port 443. To: HTTP, `localhost`, port 8000.
   - **Synology:** Control Panel > Login Portal > Advanced > Reverse Proxy > Create. You get the certificate under Control Panel > Security > Certificate. Choose it for this name in the settings there.
   - **QNAP:** Control Panel > Network & File Services > Network Access > Reverse Proxy > Add.
4. Go on with [the invitation](#3-make-an-invitation).

Tailscale has apps for both kinds of NAS too, if you'd rather not open anything.

## Behind your own proxy

Do [step 2](#2-start-it) without the line about `COMPOSE_PROFILES`. The server then listens on `127.0.0.1:8000`, where only programs on the same computer reach it. If something else uses that port, add `SOTTO_LISTEN=127.0.0.1:8123` to `.env`.

Your proxy has to do three things: speak HTTPS, pass on the host name, and set `X-Forwarded-For` to the visitor's address. Without the host name nobody can log in, because each device signs which server it's talking to.

**nginx**

```nginx
server {
    listen 443 ssl;
    server_name sync.example.com;
    ssl_certificate     /etc/letsencrypt/live/sync.example.com/fullchain.pem;
    ssl_certificate_key /etc/letsencrypt/live/sync.example.com/privkey.pem;
    access_log off;
    client_max_body_size 40m;

    location / {
        proxy_pass http://127.0.0.1:8000;
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-For $remote_addr;
    }
}
```

**Caddy**

```
sync.example.com {
    reverse_proxy 127.0.0.1:8000
}
```

**Traefik** in Docker: add these lines to `.env`, with the names from your own set-up, and run `docker compose up -d` again.

```
COMPOSE_FILE=compose.yaml:compose.traefik.yaml
TRAEFIK_NETWORK=traefik
TRAEFIK_ENTRYPOINT=websecure
TRAEFIK_RESOLVER=letsencrypt
```

## Backups

Each of your devices has a full copy, so a broken server isn't the end. A backup saves you from setting everything up again. All commands from here on belong in the server's folder, `~/sotto-sync`.

```sh
docker compose exec -T sync sotto-server backup - > sotto-backup.db
```

It works while the server runs. The file is as sealed as the server itself: whoever finds it sees no more than the server does.

**Every night**, keeping one for each day of the week: run `crontab -e` and add this line.

```
0 4 * * * cd ~/sotto-sync && mkdir -p backups && docker compose exec -T sync sotto-server backup - > backups/new 2> /dev/null && mv backups/new backups/$(date +\%a).db
```

A backup on the same disk doesn't help when the disk breaks, so copy that folder somewhere else now and then.

**Is a backup any good?** This only looks, and changes nothing:

```sh
docker compose run --rm -T sync check - < sotto-backup.db
```

**Restore one:**

```sh
docker compose stop sync
docker compose run --rm -T sync restore - < sotto-backup.db
docker compose start sync
```

Then open LibreWispr on the device that you've used most lately. Your devices notice that the server is behind, put back what's missing, and tell you so. That includes devices that you've removed since the backup: until one of yours has synced, a removed one could log in again. It still can't read anything newer.

## Updates

```sh
docker compose exec -T sync sotto-server backup - > before-update.db
curl -L https://github.com/librewispr-org/librewispr-app/archive/main.tar.gz | tar xz --strip-components=2 librewispr-app-main/server
docker compose build --pull
docker compose pull --ignore-buildable
docker compose up -d
```

Your data and your `.env` stay as they are. While it restarts, for a few seconds, devices just wait and try again.

## Move to another server

1. On the old one, make a [backup](#backups), then stop it with `docker compose down`.
2. On the new one, start the server as above, and restore the backup there.
3. If the name stays the same, let it point to the new server. That's all.
4. If the name changes: on each device, open **Settings > Devices > More**, and enter the new address under **The server has moved**. Or run `librewispr sync address https://new.example.com`.

## A phone or laptop is lost

There's nothing to do on the server. Remove the device in LibreWispr, on any of your other devices. [What to do, step by step](sync.md#a-device-is-lost-or-stolen)

## Others on your server

Make an [invitation](#3-make-an-invitation) for each person. Everyone has an account of their own. You can't read theirs, and they can't see yours.

```sh
docker compose exec sync sotto-server accounts          # their numbers, devices and sizes. That's all the server knows
docker compose exec sync sotto-server remove NUMBER     # deletes one, with everything in it
docker compose exec sync sotto-server invite --days 1   # an invitation that ends tomorrow
```

Each account may use 500 MB, which is years of dictating. To change that, add `SOTTO_ACCOUNT_MB=100` to `.env` and run `docker compose up -d`.

## Take it away again

`docker compose down` stops the server and keeps the data. **`docker compose down -v` also deletes the data.** After that, delete the folder. LibreWispr on your devices goes on as before, without sync.

## What the server writes down

Only what's in [these tables](../server/sotto_server/store.py): sealed envelopes, public keys and counters. It keeps no log of who asks for what. Network addresses are only held in memory for a few minutes, to slow down anyone who asks too often. Your proxy may keep a log of its own. The examples above don't.

## If it doesn't work

| | |
| --- | --- |
| Is it running? | `docker compose ps` should say "healthy" behind `sync` |
| What does it say? | `docker compose logs sync`, and `docker compose logs caddy` for trouble with the certificate |
| No certificate | The name has to point to this server, and ports 80 and 443 have to be reachable from outside. Try `curl -I http://sync.example.com` from another network, such as your phone's |
| "port is already allocated" | Another web server uses port 80 or 443. Use it as the [proxy](#behind-your-own-proxy) |
| "permission denied" from Docker | Log out and in again after `usermod`, or put `sudo` in front |
| "didn't accept this device's signature" | Your proxy doesn't pass on the host name. See the nginx example |
| "Use an address that starts with https://" | LibreWispr uses plain `http://` only for addresses inside a home or Tailscale network, such as `http://192.168.1.5:8000`. Others on that network could then see when you sync, but not what |
| You want to see each request | Add `SOTTO_LOG_REQUESTS: 1` under `environment` in `compose.yaml` and run `docker compose up -d`. It never shows who asked |

## Without Docker

The server is a small Python program. With [uv](https://docs.astral.sh/uv/), in its folder:

```sh
export SOTTO_DATA=$HOME/sotto-sync-data SOTTO_HOST=127.0.0.1 SOTTO_BEHIND_PROXY=1 SOTTO_URL=https://sync.example.com
uv run --no-project --with-requirements requirements.txt python -m sotto_server invite
uv run --no-project --with-requirements requirements.txt python -m sotto_server
```

Its source is in [`server/`](../server), under the AGPL.
