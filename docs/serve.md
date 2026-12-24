# Use this computer's models from elsewhere

`librewispr serve` puts the models you've downloaded behind the API that OpenAI made common. Two things get easy:

- **One strong computer listens for the others.** Your desktop does the work, and your thin laptop gets the text.
- **Other programs use your own models.** Anything with a field for an "OpenAI-compatible" address and a key can use them, instead of a paid service.

```sh
librewispr serve              # for programs on this computer
librewispr serve --lan        # for other computers in your network too, with a key
```

It prints the address, the key and the models it has:

```
Address:  http://192.168.1.20:8645/v1
API key:  sotto-3q…
Models:   cohere, parakeet-en, text-edit-2b
```

No models on that computer yet? `librewispr serve --get parakeet-en --get text-edit-2b` downloads them first. A model leaves memory when nobody has used it for a while, and comes back with the next question.

## Another computer with LibreWispr

On the **Models** page choose **My own server**, for speech, for clean-up or for both. Enter the address, the key and the name of a model, then press **Run a test**. Download a small model on the laptop as well: LibreWispr uses
that one by itself when the server is out of reach, for example on a train.

## Any other program

| It asks for | Enter |
| --- | --- |
| Base URL, API base or endpoint | The address, with `/v1` at the end |
| API key | The key. On the same computer without `--lan` there is none, so enter anything |
| Model | A name from the list. For speech, a name that LibreWispr doesn't know, such as `whisper-1`, gets you the first one |

```sh
curl http://127.0.0.1:8645/v1/audio/transcriptions -F file=@meeting.m4a -F model=cohere
```

| Path | What it does |
| --- | --- |
| `/v1/audio/transcriptions` | Sound or video to text, in nearly any format and of any length up to 200 MB. `response_format` can be `json`, `text` or `verbose_json`, which has times |
| `/v1/chat/completions` | The clean-up model, and the notes models if you have them. Streaming works |
| `/v1/models` | What there is |
| `/health` | For monitoring. Needs no key |

It gives you what the speech model heard. Your dictionary and clean-up belong to the LibreWispr you dictate into, so they aren't applied here.

## Is it safe?

- Nothing that's sent is stored or logged.
- Without `--lan` only programs on that computer reach it, and web pages in your browser are turned away.
- With `--lan` everybody needs the key. It's kept in LibreWispr's data folder, in `serve.key`. Delete that file to get a new one, or set `SOTTO_SERVE_KEY` to choose your own.
- **The connection isn't encrypted.** That's fine at home. For anywhere else, put it behind Tailscale, WireGuard or a web server with HTTPS, and don't open the port to the internet.

## Start it with the computer (Linux)

Save this as `~/.config/systemd/user/sotto-serve.service`, then run `systemctl --user enable --now sotto-serve` and, so that it runs without you logging in, `loginctl enable-linger`.

```ini
[Unit]
Description=LibreWispr's models for my other computers

[Service]
ExecStart=/usr/bin/sotto serve --lan
Restart=on-failure

[Install]
WantedBy=default.target
```
