# Security

LibreWispr listens to your microphone, notices every key press and pastes into other apps, so security problems matter here.

**Please report them privately**, not in a public issue: open the [Security tab](https://github.com/librewispr-org/librewispr-app/security) and choose
**Report a vulnerability**, or go [straight to the form](https://github.com/librewispr-org/librewispr-app/security/advisories/new). Only you and the maintainers can see it. Say what you found, how to
make it happen, and which version and system you used. Please leave out private dictations and API keys.

Fixes go into the next release, so please check first that the problem is still there in the [latest one](https://github.com/librewispr-org/librewispr-app/releases/latest).

## Good to know

- [Sync](docs/sync.md) is new and hasn't been independently audited. Its design and its known limits are [written down](docs/sync-protocol.md), and a hole in it is exactly what we'd like to hear about.
- What LibreWispr stores, sends and hears is described in [Privacy](docs/privacy.md). If the app does anything else, that's a security problem, so please report it.
- LibreWispr installs a new version only after a click, and only if it's signed with the project's own key. [How that works](docs/install.md#new-versions). A way around that is exactly what we'd like to hear about.
- History and API keys aren't encrypted on disk. That is a known limit, explained on the same page along with ways to keep keys elsewhere.
- Problems in a model, or in a program such as Ollama, are best reported to the project that makes it.
