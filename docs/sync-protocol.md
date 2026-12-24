# How sync works inside

For people who want to check it, or write another app that speaks it. If you only want to use it, read [Sync](sync.md) or [Your own server](self-hosting.md).

**This design is new and has not been independently audited.** If you find a hole, please [report it privately](../SECURITY.md).

## In short

- Every device has its own keys. The first device makes the account's **content key**. Devices pass it to each other, locked for one device at a time. The server never gets it.
- Everything that syncs is an **item**: one word, one snippet, one dictation. Each is sealed by itself in an **envelope** and gets a random id.
- Who belongs to the account is written in a **register**: numbered pages, each signed by a device that was on the page before. The server stores them and can't write one.
- Removing a device writes a page with a new content key that the removed device doesn't get.
- Devices sign short **receipts** of what they have seen, so they can tell when a server shows them different things.
- All cryptography is [libsodium](https://doc.libsodium.org)'s. Nothing here is a new cipher, only a way of putting known ones together. That is also where mistakes are most likely.

## What each party can and can't get

| | Can | Can't |
| --- | --- | --- |
| **A curious server**, or someone who copies its disk or backups | See what is listed below | Read or change any item, or find out names of devices or what kind of thing an item is |
| **A hacked or hostile server** | All of that, and refuse, delete, delay, or hide new things from some of your devices (see "What can't be noticed"), or tell a device that it was removed when it wasn't (see [Requests](#requests)) | Read items, make up items, swap or mix them, bring back an old version of something a device has seen, add a device, or keep a removed device's key in use on a device that knows about the removal |
| **Someone on the network** | With HTTPS: see that you use this server, when, and how much. Without: also what the server sees, and disturb it | Read or change items. Take over the joining of a device, if you compare the numbers |
| **A stolen laptop, unlocked or without disk encryption** | Everything on it, as with every app, and everything that syncs until you remove it | Read anything written after it was removed. Get the recovery phrase: it isn't stored on any device |
| **A lost phone, locked** | Nothing, as long as the phone's own encryption holds | |
| **Someone with your recovery phrase and your server's address** | Everything. It's a spare key | Anything written after you made a new phrase |

**What the server sees:** a random account number; how many devices, their public keys, and when one joined or left; how many items, their ids, how often each one changes, and their size, rounded up; when each device talks to it, and from which network address. Someone who watches for long can guess when you
work and how much you dictate. The server program doesn't write times or addresses down, but whoever runs it could.

**Not protected:** a device with malware on it, what a device keeps in its own files (LibreWispr's database and keys are readable by your user account), and the moment a text leaves LibreWispr. A device that was removed keeps what it already had.

## Keys

| Key | Made by | Kept | For |
| --- | --- | --- | --- |
| Device: Ed25519 and X25519 pairs | Each device | On that device only | Signing pages and receipts, logging in; receiving the content key |
| Content key, numbered 1, 2, 3… (32 random bytes). The number is called the **epoch** | The device that sets up, or that removes another | On every device | Sealing items |
| Recovery phrase: 16 random bytes, as 12 words ([BIP 39](https://github.com/bitcoin/bips/blob/master/bip-0039.mediawiki), English) | The device that sets up | On paper only | An Ed25519 and an X25519 pair worked out from it. It acts as a device that is never switched on |

The server recognises devices by their public Ed25519 key. From that, nobody can work out a private key, and signing keys and content keys have nothing to do with each other.

Notation: `H` is BLAKE2b with 32 bytes of output (`crypto_generichash`). `kdf(key, n, label)` is `crypto_kdf_derive_from_key` with 32 bytes of output and an 8-letter label. `u64` is 8 bytes, highest first. `‖` joins bytes. Labels in quotes that start with "sotto " end with a zero byte.
In JSON, bytes are base64url without padding, and anything that isn't written exactly that way is refused. Versions, epochs and the like are whole numbers below 2⁵². Signatures are always over the bytes as sent, so nobody has to agree on how to write JSON.

```
phrase:   master = H("sotto recovery 1" ‖ 16 bytes)
          Ed25519 pair from seed kdf(master, 1, "sottorec")    (crypto_sign_seed_keypair)
          X25519 pair from seed  kdf(master, 2, "sottorec")    (crypto_box_seed_keypair)
content:  item key = kdf(content key, 1, "sottosyn")
          past key = kdf(content key, 2, "sottosyn")
```

## Items and envelopes

An item is JSON: `{"kind": "snippet", "data": {"trigger": "…", "text": "…"}, "seen": {"rJfFDzvT": 2}}`, or `{"kind": "snippet", "gone": true, "seen": …}` once deleted. [`seen`](#whose-changes-are-in-it) says whose changes are in it. The JSON is padded (a byte `0x80`, then zeros) to 256 bytes, or, when longer, to the next [Padmé](https://lbarman.ch/blog/padme/) size, which adds at most 12%. The `0x80` counts, so 255 bytes of JSON still fit into the smallest size. With it, an item may have 2,000,000 bytes before the zeros.

An item counts as [damaged](#noticing-a-server-that-misbehaves), even if it opens, when `seen` is missing or has something else in it than whole numbers from 0 up, or when its kind or one of the kind's fields is missing.

```
envelope = 0x01 ‖ nonce ‖ XChaCha20-Poly1305(item key, nonce, padded JSON, bound)
nonce    = 24 random bytes
bound    = "sotto item 1" ‖ account (16 bytes) ‖ id (16 bytes) ‖ version (u64) ‖ epoch (u64)
mark     = H(envelope)
```

The server gets `id`, `version`, `epoch` and the envelope. An envelope under another id, version, epoch or account doesn't open. The kind is inside, so it's bound too, and the server doesn't learn it. Ids are random. Two devices that add the same word at the same moment
make two items, and the devices tidy that up: the one with the lower id stays, with what was in both, and the other one is deleted. An item that was never sent just takes the id of the one that is on the server. (Ids worked out from the word would avoid this, but would let a removed device and the server test guesses together.)

| Kind | `data` | The same thing if |
| --- | --- | --- |
| `word` | `word`, `sounds` (what it gets misheard as, with commas), `source` (`you`, `fixed`, `notes` or `used`), `uses`, `near` (`{word: count}`) | `word` |
| `heard` | `heard`, `typed`, `n`: this was heard, that was meant, so often. Below zero: the correction was undone | `heard` and `typed` |
| `ignored` | `word`, in lower case: deleted by the user, so don't learn it again | `word` |
| `habit` | What this person writes instead of what they say: `said` and `typed` (`<1>` stands for any number, the same one on both sides), `kinds` (of text it belongs to, as in `style`), `fixed` (in how many corrections it was seen) | `said` and `typed` |
| `unwanted` | `said`, `typed`: a habit that the user deleted, so don't learn it again. `(earlier dictations)` and an empty `typed`: don't show earlier corrections to the clean-up model | `said` and `typed` |
| `snippet` | `trigger`, `text` | `trigger` |
| `style` | `category` (`chat`, `work`, `email`, `prompts`, `other`, or `notes` for written notes), `style` (`formal`, `casual`…), `note` (the user's own wishes). No item means that nothing was changed from the default | `category` |
| `history` | `ts` (seconds since 1970), `raw` (as heard), `text`, `app`, `words`, `speech_s`, `latency_ms`, `polished` (0 or 1), `folder` (of the project, or empty), `device` (where it was said) | `ts` and `raw` |
| `note` | A recording: `started`, `title`, `seconds`, `kind` (`lecture`, `meeting`, `talk`), `written` (Markdown), `private` (1: never for agents), `parts` (`[number, second, raw, text, clock]`), `slides` (`[number, second, text, clock]`), `device`. `clock` is when it was said, in seconds since 1970, or 0 | `started` |
| `speakers` | Who speaks in a recording: `started` (the recording's), `voices` (`[number of the part, who]`, with `you`, `call`, or `s1`, `s2`… for voices that were told apart), `names` (`{"s1": "Priya"}`, as typed by the user), `device`. In `written`, they are always "Speaker 1", and apps fill in the names. It can arrive before its recording | `started` |
| `device` | `id` (its public signing key), `name` | `id` |

`ts` and `started` tell things apart, so they have to keep every digit: they are 64-bit floating point numbers, and an app writes them so that exactly the same number is read again.

An app leaves kinds alone that it doesn't know. It would lose fields that it doesn't know as soon as it changes the item, so something new needs a new kind.

**What isn't sent:**

- A dictation without `text`, because it couldn't be transcribed yet. A recording without `parts`. `speakers` with fewer than two different voices.
- A recording that is still running, and who speaks in it. Both go when it's done.
- The sound, and the pictures of slides. A slide without text stays out of `slides`.
- **`uses` and `near`, more often than once an hour.** They change with every dictation, and the server could count how many of your words you just used. So if nothing else has changed in words that the server already has, all of them wait and go together. When something else changes in a word, its counts go along.

**Things that are too old for one device.** If someone keeps dictations or recordings only for some days, what was made on that device is deleted everywhere after that time. What came from others is only put away there: nothing is sent, the device still remembers its version, mark and `seen`, and doesn't show newer versions either.

A change names the version that it replaces (`over`), which is the one that the server has now. Its own version is one higher than that, or than the highest that this device has ever seen of the item, if that's more. The two differ after a backup was restored: if the device has seen version 7, and the server has 2 again, the change is version 8 and replaces 2.
The server refuses a change if `over` isn't what it has, and the device then fetches the other change and [merges](#when-two-devices-change-the-same-thing). The epoch has to be the current one.

## The register

```
body  = {"v": 1, "account": …, "n": 3, "before": H(body of page 2), "epoch": 2,
         "devices": [{"sign": …, "box": …, "key": …}, …],
         "ways": [{"kind": "phrase", "sign": …, "box": …, "key": …}],
         "past": …, "seq": 812, "inventory": …}
page  = {"body": …, "by": who signed, "sig": Ed25519("sotto page 1" ‖ body), "proofs": {way: Ed25519("sotto way 1" ‖ body)}}
```

- `key` is the current content key, locked for that one device with `crypto_box_seal`.
- `ways` are other ways in. Today that's the phrase. An app keeps kinds that it doesn't know, and locks new keys for them too.
- `past` holds the earlier content keys, locked with the current one: `nonce ‖ XChaCha20-Poly1305(past key, nonce, JSON list, "sotto past 1" ‖ account ‖ epoch (u64))`. The list has them as base64url, the oldest first. So a new device can read everything, and a removed one gains nothing. In epoch 1 there are none, and `past` is empty.
- `seq` is the number of the newest change on the server at that moment.
- `inventory` is the hash of the list of everything on the server at that moment: `id ‖ version (u64) ‖ mark` for each item, sorted by id. The list goes to the server along with the page. It holds nothing that the server doesn't know.
- Page 1 has epoch 1 and `seq` 0, `before` and `past` are empty, and `inventory` is the hash of an empty list, `H` of nothing.
- A page has room for 100 devices and ways together, and its body for 100,000 bytes.

A device accepts the next page only if all of this is true:

1. It's signed by a device or a way in on the page before.
2. Account, number and `before` fit, and the epoch is the same or one higher.
3. If a device or a way in is gone, the epoch is one higher. A device that stays keeps its keys.
4. Each new way in has signed too (`proofs`).

Where the first page comes from: the first device made it. A joining device gets the hash of the newest page from the device that lets it in. Someone with the phrase trusts the page that carries a proof by that phrase, and checks every page after it.

**Two next pages.** When a backup of the server is restored, its register is shorter than what some devices have. A device that logs in compares: if the server only forgot the newest pages, the device puts them back. If another device has written a different page there first,
that one counts, as long as whoever signed it is still trusted by this device. The device takes over the server's register, and does its own changes once more in a new page on top of it, before it sends anything else: it removes again what it had removed, with a new key, and lets in again whom it had let in.
A new phrase can't be put back that way, because that needs the words. The one that it replaced is taken away all the same, and the device asks for a new one. If the other page was signed by a device or a phrase that this one had taken away, that may be a thief: then sync stops, and has to be set up again.

**A new phrase** is shown to the user first. Only when they say that they've written it down does the app write the page that puts it in the place of the old one. If the server's answer gets lost, or the app is closed just then, nobody knows which of the two works until the register can be read again.
So the app remembers the new phrase's public key, never the words, and tells the user as soon as it knows. The other way round, a lost answer would leave them with an old phrase that no longer works and a new one that nobody has seen.

**Items under an older key** are accepted only if they are on the newest page's inventory with the same version and mark. Otherwise a removed device and a hostile server could write "old" items together. A joining device also checks that nothing on the inventory is missing, and says so if the server shows another list than the one that the page has the hash of, or none.
A device that reads a new page seals again what it had sent before and doesn't find on the inventory, because the others may not trust the old key any more. That happens when a server was restored from a backup, or held back a page for a while.

## Noticing a server that misbehaves

Each device remembers the highest version and the mark of every item, also of deleted ones.

- **An older version comes back**, or items vanish: refused. The device puts back what it knows and tells you, because a restored backup looks the same. If the server no longer has the last receipt that a device left, it has gone back too, and the device looks at everything again.
- **A damaged or invented envelope**: doesn't open, so it's ignored, reported, and replaced if the device has the item. If that was an older state of it, a device with a newer one notices by [`seen`](#whose-changes-are-in-it).
- **Different things for different devices**: after syncing, a device leaves a receipt, `{"v": 1, "account", "device", "page", "page_hash", "seq", "inventory", "at"}`, signed with "sotto receipt 1". It leaves one when something changed, and otherwise every hour. `at` is in seconds since 1970, and `inventory` is the hash of the same kind of list as on a page, with everything that the device has seen from the server: also what is deleted, put away, or of a kind that it doesn't know or has switched off. A device that is at the same point compares. If the inventories differ, it fetches everything again. If they still differ, or the page hashes do, it says so.
  A receipt that mentions something newer than what the server says it has gives the server away too.

- **A new device or a new phrase**, signed by one of yours but not by you: every other device tells you when it hears of it.

**What can't be noticed:**

- That the server *holds back* news. To your phone, a laptop whose changes are hidden looks like a laptop that is switched off. "Last synced" next to each device comes from its signed receipt, so an old time there is the sign to look for.
- For the same reason: a server working together with a thief can hide from your other devices that you removed the stolen one. They'd go on using the old key until they hear of it. Look at the list of devices on each device after removing one.
- With only the phrase, that the server shows an account as it was some time ago. A joining device knows how things stood when it was let in.
- That a server keeps old envelopes that you asked it to replace or delete.

## Letting a device in

The server passes notes between the two devices in a **room**, which is gone after 10 minutes. Its code is 8 characters out of `0123456789ABCDEFGHJKMNPQRSTVWXYZ`, and people see it with a dash: `K7QM-2XPD`. However someone types it, small letters, dashes and spaces don't matter, O is read as 0, and I and L as 1.
What goes to the server and into `s` is the code in capitals, without the dash. The device that's already in is A, the new one is B.

```
B → A   commit = H("sotto join commit 1" ‖ b_public)          b, a: X25519 pairs made for this only
A → B   a_public
B → A   b_public                                              A checks it against commit
both    s      = H(key = link key or none; "sotto join 1" ‖ room ‖ a_public ‖ b_public ‖ X25519(a, b))
        number = first 8 bytes of kdf(s, 1, "sottojoi"), highest first, mod 1 000 000
people  compare the number on both screens and say on both that it matches
B → A   name, system and public keys of the new device        locked with kdf(s, 2, "sottojoi")
A       adds a page to the register
A → B   account, page number and page hash                    locked with kdf(s, 3, "sottojoi")
```

The number always has six digits, such as `006001`. The last two notes are `nonce ‖ XChaCha20-Poly1305` with "sotto join message 1" bound to them. Inside is JSON: `{"name", "system", "sign", "box"}`, where `system` is `linux`, `windows`, `macos` or `android`, and then `{"account", "page", "page_hash"}`. Because of the commitment, someone in between has one chance in a million per try, and a failed try shows as different numbers.

With the QR code or link there's also a random **link key** of 32 bytes, which goes from screen to camera and not through the server. A server in between then can't get in even if nobody looks at the numbers. The device that shows the code decides which of the two ways is used, so the server can't
choose the weaker one.

## Logging in

The server sends 32 random bytes. The device signs `"sotto login 1" ‖ those bytes ‖ the server's host name`, and gets a token that works for a day. The host name stops one server from using your login at another. The server checks that the device is on the newest page.

The host name is the one in the `Host` header of the request, in lower case, without the port and without the brackets of an IPv6 address. A name with other letters than a to z is there in its `xn--` form (IDNA 2008, where `ß` isn't `ss`): for `https://müller.example:8443` the device signs `xn--mller-kva.example`.

**Addresses** start with `https://`. An app takes `http://` only for what can't be on the internet: `localhost` and names that end in `.localhost` or `.local`, this computer (127.0.0.0/8, ::1), private networks (such as 10.0.0.0/8, 172.16.0.0/12, 192.168.0.0/16, 169.254.0.0/16, fc00::/7 and fe80::/10), and 100.64.0.0/10, which Tailscale uses.

## Requests

JSON in both directions. A `POST` always has an object as its body, if only `{}`. A request may have 9 MB. Only `POST /v1/pages` may have 40 MB, because the inventory comes along: that's enough for 500,000 things. Everything except the first three needs `Authorization: Bearer <token>`. A refusal has another status than 200 and `{"error": …}`.

| | Send | Get |
| --- | --- | --- |
| `POST /v1/accounts` | `invitation`, `page` (the first) | |
| `POST /v1/challenge` | `{}` | `challenge` |
| `POST /v1/login` | `device`, `challenge`, `sig` | `token`, `account` |
| `GET /v1/items?after=N` | | `items` (`id`, `version`, `epoch`, `seq`, `envelope`) in order of `seq`, at most 500, `more` (true: ask again after the last one), and how things stand: `seq`, `page`, `receipts` |
| `POST /v1/items` | `items` (`id`, `version`, `over`, `epoch`, `envelope`), at most 500, with at most 2,100,000 bytes in an envelope. `over` is the version it replaces, 0 for none | `done` (`id`, `seq`), `behind` (`id`, `version`: what the server has instead), `seq` |
| `GET /v1/pages?after=N` | | `pages`, at most 200, and the number of the newest: `page` |
| `POST /v1/pages` | `page`, `list` (the inventory), `seq` (has to be the newest that the server has, or it answers `changed`). `list` is null if you don't have it, as when you put back a page that isn't the newest | |
| `GET /v1/inventory` | | `page`, `list`: of the newest page. 0 and empty if the server has no list for it |
| `POST /v1/receipt` | `body`, `sig` | |
| `POST /v1/rooms` | `{}` | `room` |
| `GET /v1/room?room=…`, `POST /v1/room` | `room`, `name`, `note`. Names: `commit`, `there` (A's key), `new` (B's key), `hello`, `welcome`, `no` (stop, an empty note). Notes are base64url, and each name can be used once. Needs no token | `notes` (`{name: note}`) |
| `DELETE /v1/account` | | |

`error` is one of: `log in` (get a new token), `unknown` or `removed` (this device), `signature` (with the host name that the server compared, as `host`), `invitation`, `changed` (someone else wrote a page, so look again), `page` (the epoch isn't the current one), `full` (with the limit for each account in MB, as `mb`), `too big`, `room`, `taken`, `slow down`, `busy`, `not understood`, `server trouble`.

**`removed` and `unknown` are only the server's word.** Nothing signed comes with them, so a server that lies can stop a device from syncing, which it could anyway. An app must not delete anything because of them. If it offers to take away what came from the other devices, it asks first. The desktop app leaves everything where it is.

One round: ask for items after the last `seq` you have. If `page` is higher than yours, read the pages first, and the inventory. Open and apply the items, send your own, and sign a receipt if something changed. Links look like `sotto:setup?server=…&invite=…` and `sotto:join?server=…&room=…&key=…`.

## Whose changes are in it

The version only gives changes an order. It doesn't say what a device knew when it made one: after a backup was restored, or if the server held something back, a device can go on from an older state, and its version is higher all the same.
So each item says what is in it: `seen` counts, for each device that ever changed it, how many of its changes went into this content. A device is named by the first 8 characters of its public signing key. Whoever changes or deletes something, or merges two changes, adds one to its own number.
Sending the same content once more, because the server lost it or there's a new key, adds nothing.

A device that gets another envelope compares the numbers in it with those it has. A name that's missing counts as 0.

| | |
| --- | --- |
| None is lower | It knows everything that is here, so it counts. Changes that weren't sent yet are merged with it |
| Some are lower, none is higher | An older state. The device keeps its own, and sends that again |
| Some are lower, some are higher | Neither knew of the other. They are merged, and the highest of each number is kept |

This works whatever the server does, because it can't change what is in an envelope.

## When two devices change the same thing

Items are compared field by field with what both devices last had. If only one side changed a field, that change counts. Two devices that never agreed on anything, because both added the same word, or because [neither knew of the other's change](#whose-changes-are-in-it), have nothing to compare with. Then every field counts as changed on both sides.

If both changed a field, it depends. "The first" is the one that reached the server first, so for a device that merges it's always what comes from the server.

| | |
| --- | --- |
| Words: how they get misheard | Both lists together, the first's in front |
| Counts: `uses` of a word, `n` of a correction | Added up: what each side has added since they last agreed. If they never did, the one that is further from zero |
| `near` | The larger count for each word, and of these only the 30 largest |
| Habits: `kinds`, the kinds of text one belongs to, and `fixed`, how often it was seen | All the kinds together, and the higher number |
| Where a word came from: `source` | The one that is worth more: `you`, then `fixed`, `notes`, `used` |
| A snippet's text | The first keeps its place. The other is kept next to it, with the device's name behind its trigger: `sig (Laptop)` |
| A corrected dictation | The first keeps its place. The other is kept as one of its own, with a `ts` that is 0.001 higher |
| Your own wishes for a style, written notes of a recording | Both, the first on top, with an empty line between them. If one contains the other, only the longer one |
| A recording's title | Both, the first in front, with a slash |
| Whether a recording is private | Private, if one of them says so |
| `parts` and `slides` of a recording, `voices` of its speakers | Those of both, in the order of their numbers. If both have the same number, the first's |
| The names of its speakers | Those of both. If both named the same speaker, the first's |
| Formal or casual, and every other field | The first's |
| Deleted here, changed there | A change made by a person stays, and a recording that stays keeps who said what. Changed counts (`uses`, `near`) don't bring a word back, and nothing brings back a habit, because only LibreWispr itself changes those |

## Choices, and why

- **XChaCha20-Poly1305** has nonces long enough to be random without counting, on every device, for ever.
- **One content key, not one per item.** Everyone in the account may read everything, so more keys would add work and no safety.
- **Items aren't signed by device.** Whoever has the current content key can write. That's your own devices.
- **BLAKE2b, not SHA-2**, because libsodium's own functions are built on it.
- **Joining compares numbers** instead of using a password protocol (PAKE), because libsodium has none and this needs only X25519 and a hash.
- **Not Signal's or MLS's protocol.** They also protect old messages if a key leaks later. A new device here has to read everything old, so that protection would be given up at once.

## Test vectors

[sync-vectors.json](sync-vectors.json) has fixed keys, nonces and results for every step above, examples of two devices changing the same thing, of codes and addresses as people type them, and things that must be refused. `tests/test_sealed.py` checks this app against it. An app in another language should pass the same file.

## Later: accounts

Nothing here is built or planned for a date. It only shows that the format leaves room, so that it doesn't have to change for it.

- **Signing in with a password**, the way password managers do it. The content key stays random. The app would add a second way in, `{"kind": "password", …}`, whose random 16 bytes are kept on the server, locked with a key made from the password by Argon2id. Its settings and salt are stored next to it, so they can be
  raised later. The result is split with `kdf`: one part unlocks, the other proves to the server that you know the password. The server stores only a slow hash of the proof, and neither part can be worked out from the other. Apps from today would keep that way in without understanding it, and give it each new key.
- **What that costs.** With pairing, the server's data is useless without a device or a 128-bit phrase. With a password, whoever holds the server's data can try passwords for as long as they like. Argon2id makes each guess slow, but doesn't save a weak password. So it must be a choice, never something that's switched on for you, and
  taking it away has to change the content key, like removing a device.
- **Many accounts on one server.** Already so: everything the server stores belongs to an account number, a login is for one account, and size limits count per account.
- **Deleting an account** removes its rows and overwrites them in the file. Backups made earlier still have the sealed copies until they are thrown away, and whoever runs a server has to say for how long that is.
- **Export.** Every device has everything in readable form, and `GET /v1/items` and `/v1/pages` give any device all that the server has. So nobody can be locked in.
- **No single server or user in the format.** No item, page or receipt names a server or a person. Moving to another server changes an address, nothing else.
