# Sotto for Android

A keyboard you talk to. Hold the button, say it, let go, and clean text lands at the cursor, in any app. Everything happens on the phone.

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="pictures/dark.webp">
  <img src="pictures/light.webp" width="100%" alt="Five screens: the Home page with a searchable history, the keyboard while listening and after typing a sentence into another app, the dictionary, and the speech models.">
</picture>

This is a first version. It has been tested on emulators with Android 9, 15 and 17, not yet on a real phone.

| | |
| --- | --- |
| Needs | Android 9 or later, and a 64-bit phone |
| Size | 30 MB (the debug build is 84 MB), plus the speech model you choose (108 to 663 MB) |
| Memory while in use | About 300 MB with the small model, and up to 1.2 GB with the large ones. Given back after five minutes without use |
| Uses the internet | To download a model, when you tap Download. And to look for a new version once a day, if you turn that on |

## Try it

Take `sotto-android-debug` from the latest run of the [Android workflow](../.github/workflows/android.yml), unzip it, copy the APK to the phone and open it.
Android asks whether you trust the place it came from. Then the app takes you through four steps: microphone, keyboard, speech model, and a box to try it in.

After that, switch to the Sotto keyboard whenever you'd rather talk. **Hold** the button to talk, or **tap** it for hands-free. Slide onto the cross, or press it,
to throw a dictation away.

## What it does

- Turns speech into text on the phone with [sherpa-onnx](https://github.com/k2-fsa/sherpa-onnx), using the same models as the desktop app. Long speech is cut at
  pauses and worked on while you are still talking.
- Drops "um" and repeated words, and writes numbers the way you'd type them: "eighty dollars by three thirty pm" becomes "$80 by 3:30 PM". In English only; other languages stay
  as they are.
- With a second model, takes in your corrections: "Friday, no wait, Thursday" becomes "Thursday". It is optional, and offered on phones with 6 GB of memory or more.
- Types out snippets: say "my calendar link" and get the link.
- Knows your names and terms, learns from your corrections, and picks up unusual words you keep using.
- Takes your words and snippets over from another app, and gives them back: paste a list, choose a CSV, or share a file to Sotto.
- Keeps a history on the phone, with search, copy and delete.
- Keeps the sound when something goes wrong, so you can try again: from the keyboard at once, or from the history tomorrow.

## Keep the keyboard you love

Sotto is also a voice input that other keyboards can open with their own microphone key. It listens at once, stops after a pause (or when you tap), types the text, and goes back
to your keyboard by itself.

| Keyboard | Its microphone key |
| --- | --- |
| [HeliBoard](https://github.com/Helium314/HeliBoard) | Opens Sotto. If you don't see the key, turn on "Voice input" under Settings, Toolbar |
| [FlorisBoard](https://florisboard.org) | Opens Sotto |
| [AnySoftKeyboard](https://anysoftkeyboard.github.io), [Unexpected Keyboard](https://github.com/Julow/Unexpected-Keyboard), Android's own open-source keyboard | Open Android's voice input, which Sotto is |
| Gboard, Samsung Keyboard | Only their maker's own voice typing. Switch keyboards instead, with the button at the bottom of the screen |

If another voice typing opens instead of Sotto, turn that one off in Android's list of keyboards. "Google voice typing" is there on many phones, and Android prefers it.

## Privacy

- No account, no analytics, no crash reports, no Google Play Services.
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
PHONE=emulator-5554 tools/phone.sh models   # the two large models too: downloads more than a gigabyte
```

### How fast it is

Measured with the emulator on a laptop, which says little about a phone: a sentence of five seconds was in the text field about half a second after letting
go with the small model (over a second when the laptop was busy), and the large ones took about 1.3 seconds. Loading a model takes 2 to 3 seconds and starts as soon as the keyboard opens.

### Where things are

| | |
| --- | --- |
| `core/` | Plain Kotlin, nothing from Android: clean-up, dictionary, cutting at pauses, the list of models, downloading and unpacking |
| `app/…/Keyboard.kt`, `Panel.kt` | The keyboard and what it looks like |
| `app/…/Dictation.kt` | From pressing the button to text in the field, and what happens when something goes wrong |
| `app/…/Writer.kt`, `app/src/main/cpp/` | The clean-up model, in another process: [llama.cpp](https://github.com/ggml-org/llama.cpp), and a small writer on top of it |
| `app/…/SpeechService.kt` | The speech model, in a process of its own: it gives its memory back after five minutes without use, and can't take the keyboard down with it |
| `app/…/ui/` | The app's own screens |
| `tools/parity.py` | Writes down what the desktop app's Python answers to about a thousand questions, which the Kotlin tests then have to match |

After changing `sotto/text.py`, `learn.py`, `audio.py` or `localstt.py`, run `uv run python android/tools/parity.py` and port the change. The workflow checks this.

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
- Styles for each app, editing by voice, long recordings and learning from notes.
- Keys for letters. It is meant to sit next to your usual keyboard, and the key at the bottom left takes you back to that one.
- Languages other than English for the app's own words.
- Signed releases.
