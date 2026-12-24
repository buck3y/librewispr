# Sotto for Android

A keyboard you talk to. Hold the button, say it, let go, and clean text lands at the cursor, in any app. Everything happens on the phone.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="pictures/dark.webp">
  <img src="pictures/light.webp" width="100%" alt="Five screens: the Home page with a searchable history, the keyboard while listening and after typing a finished sentence into another app, the dictionary, and the snippets.">
</picture>

This is a first version. It has been tested on emulators with Android 9, 15 and 17, not yet on a real phone.

| | |
| --- | --- |
| Needs | Android 9 or later, and a 64-bit phone |
| Size | 42 MB (the debug build is about 100 MB), plus the speech model you choose (108 to 663 MB), and 529 MB if you want the clean-up model |
| Memory while in use | About 300 MB with the small speech model, and up to 1.2 GB with the large ones. The clean-up model adds 230 MB (or 720 MB on phones with 8 GB, for twice the speed), and Android can use the memory its file is read into for other things. All of it is given back after a few minutes without use |
| Uses the internet | To download a model, when you tap Download. To look for a new version once a day, if you turn that on. And to [sync](#the-same-words-on-all-your-devices), if you connect your other devices |

## Try it

Take `sotto-android-debug` from the latest run of the [Android workflow](../.github/workflows/android.yml), unzip it, copy the APK to the phone and open it.
Android asks whether you trust the place it came from. Then the app takes you through its set-up: microphone, keyboard, speech model, the clean-up model if the phone has the memory for it, and a box to try it in.

After that, switch to the Sotto keyboard whenever you'd rather talk. **Hold** the button to talk, or **tap** it for hands-free. Slide onto the cross, or press it,
to throw a dictation away.

## What it does

- Turns speech into text on the phone with [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), using the same models as the desktop app. Long speech is cut at
  pauses and worked on while you are still talking.
- Drops "um" and what people say to get going, and writes numbers the way you'd type them: "eighty dollars by three thirty pm" becomes "$80 by 3:30 PM". These rules only act where
  nothing else can be meant, so "two eighty milligram pills" stays as it was said. In English only; other languages stay as they are.
- With a second model, takes in your corrections: "Friday, no wait, Thursday" becomes "Thursday". It is optional, and offered on phones with 6 GB of memory or more. If it takes
  longer than about three seconds, leaves something out or writes a number that nobody said, you get the text from the rules instead.
- In terminals and AI chats, writes the names of common tools the way they are written: "cube control" becomes kubectl.
- Types out snippets: say "my calendar link" and get the link.
- Knows your names and terms, learns from your corrections, and picks up unusual words you keep using.
- Takes your words and snippets over from another app, and gives them back: paste a list, choose a CSV, or share a file to Sotto.
- Keeps a history on the phone, with search, copy and delete.
- Keeps the sound when something goes wrong, so you can try again: from the keyboard at once, or from the history tomorrow.

## The same words on all your devices

The phone can join the devices that your desktop Sotto [syncs](../docs/sync.md) with, through a server of your own. Set that up on a computer first. Then:

1. On the computer: **Settings > Devices > Connect another device**. It shows a QR code.
2. On the phone: **Settings > Your other devices > Connect > Scan the code**. Or type it in.
3. Both show a number. If it's the same, say yes on both.

<img src="pictures/devices.webp" width="100%" alt="Comparing the number, a history with a dictation from the laptop, a recording to read, and the list of devices.">

| | |
| --- | --- |
| Words with what Sotto has learned, snippets, and the style for each kind of app | Always, in both directions, a few seconds after a change |
| History | A switch, off at first. What you say on the phone is on the laptop, marked with the phone's name, and the other way round |
| Recordings | A switch, off at first. The notes and the transcript of what you recorded on a computer, to read on the phone. What is private there is marked private here |
| Sound, pictures of slides, models and other settings | Never |

The phone looks for news when you open Sotto or its keyboard, once a minute while the app is open, and at most once an hour in the background, on Wi-Fi only unless you allow more. Nothing keeps it awake.

When the phone leaves, its keys and everything that came from the others go from it. What you said, added or changed on the phone stays. If the phone was removed on another device, it hears that from the server, and only has its word
for it. So it asks before it takes anything away.

**This is new, and nobody outside the project has audited it.** Everything is locked on the phone, with [libsodium](https://doc.libsodium.org), and the server never gets the key.
[How it works, and what it doesn't protect](../docs/sync-protocol.md)

- The keys are in a file that is locked with a key from Android's keystore, which never leaves the phone. They aren't in backups.
- It uses https. Plain http only works for a server in your home or a private network such as Tailscale.
- Since Android 17 the phone asks whether Sotto may reach devices in your home network. Only a server in your home needs that.
- The camera is on only while you scan. The code has a key in it, so Sotto reads it itself and doesn't accept such links from other apps.

## Keep the keyboard you love

Sotto is also a voice input that other keyboards can open with their own microphone key. It listens at once, stops after a pause (or when you tap), types the text, and goes back
to your keyboard by itself.

| Keyboard | Its microphone key |
| --- | --- |
| [HeliBoard](https://github.com/Helium314/HeliBoard) | Opens Sotto. If you don't see the key, turn on "Voice input" under Settings, Toolbar |
| [FlorisBoard](https://florisboard.org) | Opens Sotto |
| [Unexpected Keyboard](https://github.com/Julow/Unexpected-Keyboard) | Opens Sotto: swipe from Enter to the top left. The first time it asks which voice input to use |
| Android's own open-source keyboard | Opens Sotto |
| [AnySoftKeyboard](https://anysoftkeyboard.github.io) | Is said to open Android's voice input too. Not tried yet |
| Gboard, Samsung Keyboard | Only their maker's own voice typing. Switch keyboards instead, with the button at the bottom of the screen |

If another voice typing opens instead of Sotto, turn that one off in Android's list of keyboards. "Google voice typing" is there on many phones, and Android prefers it.

## Privacy

- No account, no analytics, no crash reports, no Google Play Services.
- **Without sync, nothing you say or write ever leaves the phone.** The permission for the internet is there to download models, to look for a new version if you turn that on, and to sync if you connect your other devices.
- With sync, your words, snippets and styles go to the server that you chose, and your history and recordings only if you switch them on. All of it is locked before it leaves the phone. The server can see when the phone syncs, from
  which network address, and roughly how much, but not what.
- The microphone is on only between pressing the button and letting go (or stopping), and goes off when you close the keyboard, choose another text field or
  the screen goes dark.
- It never listens in password fields. Fields that ask keyboards to remember nothing, such as those in private browser tabs, leave no trace in the history or the dictionary.
- Text goes straight into the text field, never through the clipboard.
- History, dictionary, settings and models are in the app's own storage, which other apps can't read. They are left out of Android's cloud backup and of transfers to a new phone.
- The sound of a dictation is on disk while you talk, in case the phone stops halfway, and is deleted once it has become text. With history off it is never written to disk.

## Build

You need a JDK (17 or later) and the Android SDK. Gradle fetches the rest.

```sh
cd android
./gradlew :app:assembleDebug          # app/build/outputs/apk/debug/app-debug.apk
./gradlew :core:test :app:lintDebug   # everything that doesn't need a phone
```

With an emulator running, this installs the app afresh and goes through it like a new user: the set-up with a real download, dictating into another app, every way
to lose a dictation, and a picture of every screen in light and dark (in `build/pictures`). The tests play `tests/data/speech.wav` in place of the microphone.

```sh
./gradlew :app:assembleDebug :app:assembleDebugAndroidTest
PHONE=emulator-5554 tools/phone.sh          # about ten minutes
PHONE=emulator-5554 tools/phone.sh models   # the two large speech models: downloads more than a gigabyte
PHONE=emulator-5554 tools/phone.sh writer   # the clean-up model: another half
PHONE=emulator-5554 tools/keyboards.sh      # the microphone keys of three other keyboards
PHONE=emulator-5554 tools/phone.sh devices  # syncs with a real desktop Sotto and a real server on your computer, both thrown away afterwards
```

Sync itself is tested without a phone, against the desktop app and the server as they are: joining, changes on both sides, servers that lose, hold back or invent things, and stories in which three devices do anything in any order.

```sh
./gradlew :core:puppet && uv run pytest tools/sync_test.py
```

The build compiles two libraries from source, [llama.cpp](https://github.com/ggml-org/llama.cpp) and libsodium. Gradle fetches both and checks them against the hashes in `gradle/verification-metadata.xml`. libsodium uses its own `configure`, so you need a Linux or
macOS computer with `make`.

### How fast it is

Not measured on a phone yet. What there is instead:

| | |
| --- | --- |
| Listening to a sentence of five seconds, in the emulator on a laptop | About half a second with the small speech model, 1.3 seconds with the large ones |
| Taking in the corrections, on four Arm cores like the fast ones in phones from 2022 on | 0.4 seconds for a usual sentence, 1.4 for the longest of the 30 test cases |
| The same without the extra memory, as on phones with 6 GB | 0.7 seconds, and 2.8 for the longest |

29 of the desktop app's 30 test cases for clean-up come out right, the same as on the desktop with this model. Loading takes one to three seconds and starts as soon as the keyboard opens.
`tools/writer.py` measures the clean-up on any computer.

### Where things are

| | |
| --- | --- |
| `core/` | Plain Kotlin, nothing from Android: clean-up, dictionary, history, cutting at pauses, the list of models, downloading and unpacking |
| `core/…/sync/` | Sync, after the desktop app's `sealed.py`, `sync.py`, `items.py` and `kept.py`. `Sealed.kt` has all of the cryptography, on top of `core/src/main/cpp/sodium.c`, a thin bridge to libsodium |
| `app/…/Devices.kt`, `KeyVault.kt` | When the phone syncs, and where it keeps the keys |
| `app/…/Keyboard.kt`, `Panel.kt` | The keyboard and what it looks like |
| `app/…/Dictation.kt` | From pressing the button to text in the field, and what happens when something goes wrong |
| `app/…/Writer.kt`, `app/src/main/cpp/` | The clean-up model, in another process: [llama.cpp](https://github.com/ggml-org/llama.cpp), and a small writer on top of it |
| `app/…/SpeechService.kt` | The speech model, in a process of its own: it gives its memory back after five minutes without use, and can't take the keyboard down with it |
| `app/…/ui/` | The app's own screens |
| `tools/parity.py` | Writes down what the desktop app's Python answers to nearly nine thousand questions, among them every sentence in its own tests. The Kotlin tests have to match them, on a computer and on Android |

After changing `sotto/text.py`, `numbers.py`, `jargon.py`, `bring.py`, `learn.py`, `audio.py`, `localstt.py` or `locallm.py`, run `uv run python android/tools/parity.py` and port the change. The workflow checks this.

### Name and ID

The display name is in `app/src/main/res/values/name.xml`. The application ID and version are in `gradle.properties`. To Android, a different ID is a different
app, so settle on it before the first release.

## Before it can be released

Builds are signed with a debug key, which is only good for testing: every computer has its own, so an update from another computer won't install over it.
A release needs a key that only the owner holds:

1. Make it once, on your own computer: `keytool -genkeypair -v -keystore sotto-release.jks -keyalg RSA -keysize 4096 -validity 10000 -alias sotto`
2. Keep the file and its password somewhere safe, with a copy, and never in this repository. If you lose it, nobody can update the app under the same ID again.
3. Build with `./gradlew :app:assembleRelease`, then `zipalign -p 4` and `apksigner sign --ks sotto-release.jks` the result.

Name the file `sotto-android-0.2.0.apk`, with the version from `gradle.properties`, and attach it to a release on GitHub. The app looks for that name when somebody has turned on
"Tell me about new versions". It can be the same release as the desktop app's.

For Google Play you also need a developer account, a page about privacy, and Google's form about data. F-Droid builds and signs apps itself, but it wants sherpa-onnx
built from source too, instead of the ready-made library used here.

## What's missing

- **A test on a real phone.** The microphone with a real voice, speed, battery, heat, Bluetooth headsets and other makers' versions of Android are all untested.
- Editing by voice, making long recordings, and learning from notes.
- Setting up sync on the phone, a new recovery phrase, and getting back in with one. That needs a computer.
- Keys for letters. It is meant to sit next to your usual keyboard, and the key at the bottom left takes you back to that one.
- Languages other than English for the app's own words.
- Signed releases.
