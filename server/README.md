# LibreWispr sync server

Keeps [LibreWispr](https://github.com/librewispr-org/librewispr-app) the same on all of a person's devices, without being able to read any of it. The devices seal everything before they send it. The server stores sealed envelopes, public keys and counters, and nothing else.

**[How to run it](../docs/self-hosting.md)** · [How the protocol works](../docs/sync-protocol.md) · New, and not independently audited yet

| File | |
| --- | --- |
| `sotto_server/api.py` | What the server answers |
| `sotto_server/store.py` | The tables: everything it keeps |
| `sotto_server/__main__.py` | The commands: `invite`, `accounts`, `remove`, `backup`, `check`, `restore` |
| `compose.yaml` | How to run it with Docker, with or without Caddy for HTTPS |
| `compose.traefik.yaml` | The same behind Traefik |

It needs Python 3.11 or later, [PyNaCl](https://pynacl.readthedocs.io) to check signatures and [waitress](https://docs.pylonsproject.org/projects/waitress) to speak HTTP. `sotto-server help` lists the commands and settings.
The tests are in [`../tests`](../tests): `uv run pytest tests/test_sync_server.py tests/test_sync_hostile.py`.

## Licence

This folder is under the [GNU Affero General Public License](LICENSE), version 3 or later. **The rest of the repository is under the GNU GPL**, version 3 or later. In short: if you run a changed version of this server for others, you have to offer them its source.
